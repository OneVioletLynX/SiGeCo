from datetime import date, datetime, timedelta
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.db import transaction
from django.db.models import Sum, Q, Count
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.decorators import api_view
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from backend.permissions import TienePermisoRol
from datetime import date as fecha_hoy


from alumnos.models import Alumno
from carreras.models import CarreraCursada
from .models import MesPago, MetodoPago, Pago, PagoDetalle, Cuota
from auditoria.models import registrar
from .serializers import (
    MesPagoSerializer,
    MetodoPagoSerializer,
    PagoReadSerializer,
    PagoWriteSerializer,
    PagoDetalleSerializer,
    PagoDetalleLiteSerializer,
)
from . import services
from .constantes import ESTADOS_DEUDA, ESTADO_PAGADA, CONCEPTO_RECARGO, clave_orden, nombre_mes


# --- FRONTEND ---

def home_ctacte(request):
    return render(request, "ctacte/home.html")


# --- API ROOT ---

@api_view(['GET'])
def ctacte_api_root(request):
    return Response({
        'meses':          request.build_absolute_uri(reverse('ctacte:mespago-list')),
        'metodos-pagos':  request.build_absolute_uri(reverse('ctacte:metodopago-list')),
        'pagos':          request.build_absolute_uri(reverse('ctacte:pago-list')),
        'pagos-detalle':  request.build_absolute_uri(reverse('ctacte:pagodetalle-list')),
        'registrar-pago': request.build_absolute_uri(reverse('ctacte:registrar-pago')),
        'pendientes':     request.build_absolute_uri(reverse('ctacte:ctacte-pendientes')),
    })


# -------- Helpers --------

def _usuario_nombre(request):
    u = getattr(request, "user", None)
    if not u or not getattr(u, "id", None):
        return None
    nombre = f"{getattr(u, 'nombre', '')} {getattr(u, 'apellido', '')}".strip()
    return nombre or getattr(u, "username", None)


def _int(valor, defecto, minimo=None, maximo=None):
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return defecto
    if minimo is not None:
        n = max(n, minimo)
    if maximo is not None:
        n = min(n, maximo)
    return n


def _rango_fechas(desde, hasta):
    """Rango de datetimes aware (evita el bug de __date con MySQL sin tablas
    de zona horaria — mismo patrón que auditoria/views.py)."""
    inicio = fin = None
    try:
        if desde:
            d = date.fromisoformat(desde)
            inicio = timezone.make_aware(datetime(d.year, d.month, d.day))
        if hasta:
            h = date.fromisoformat(hasta)
            fin = timezone.make_aware(datetime(h.year, h.month, h.day)) + timedelta(days=1)
    except ValueError:
        pass
    return inicio, fin


# -------- Catálogos (solo lectura: los usa la UI, no se editan desde la API) --------

class MesPagoListCreate(APIView):
    def get(self, request):
        objs = MesPago.objects.all().order_by('id_mes')
        return Response(MesPagoSerializer(objs, many=True).data)


class MesPagoDetail(APIView):
    def get(self, request, pk):
        obj = get_object_or_404(MesPago, pk=pk)
        return Response(MesPagoSerializer(obj).data)


class MetodoPagoListCreate(APIView):
    def get(self, request):
        objs = MetodoPago.objects.all().order_by('id_metodo_pago')
        return Response(MetodoPagoSerializer(objs, many=True).data)


class MetodoPagoDetail(APIView):
    def get(self, request, pk):
        obj = get_object_or_404(MetodoPago, pk=pk)
        return Response(MetodoPagoSerializer(obj).data)


# -------- Pagos --------
#
# GET /ctacte/pagos/?alumno=&metodo=&carrera=&search=&fecha_desde=&fecha_hasta=
#                   &incluir_anulados=1&limit=&offset=&ordering=
# Respuesta: {total, importe_total, resultados: [...]}
# (antes devolvía un array plano cortado por `limit`, sin total — el listado
# nunca podía mostrar más de 200 cobros de los 26.248 que hay)

ORDEN_PAGOS = {
    'fecha': 'fecha_pago', 'importe': 'importe_total',
    'alumno': 'id_alumno__apellido', 'metodo': 'id_metodo_pago__descripcion',
}


def _con_detalles_anulados(pagos):
    """Los detalles de un pago anulado no salen por el manager por defecto
    (que excluye anulados): se adjuntan a mano para mostrarlos."""
    for p in pagos:
        if p.anulado:
            p._detalles_todos = list(PagoDetalle.todos.filter(pago=p).select_related("carrera", "mes"))
    return pagos


class PagoListCreate(APIView):
    def get(self, request):
        qp = request.query_params
        base = Pago.todos if qp.get('incluir_anulados') == '1' else Pago.objects
        pagos = base.all().select_related("id_alumno", "id_metodo_pago")

        if qp.get('alumno'):
            pagos = pagos.filter(id_alumno_id=qp.get('alumno'))
        if qp.get('metodo'):
            pagos = pagos.filter(id_metodo_pago_id=qp.get('metodo'))
        if qp.get('carrera'):
            pagos = pagos.filter(detalles__carrera_id=qp.get('carrera')).distinct()
        buscar = (qp.get('search') or '').strip()
        if buscar:
            pagos = pagos.filter(
                Q(id_alumno__apellido__icontains=buscar) | Q(id_alumno__nombre__icontains=buscar)
                | Q(id_alumno__dni__icontains=buscar) | Q(nro_comprobante__icontains=buscar)
            )
        inicio, fin = _rango_fechas(qp.get('fecha_desde'), qp.get('fecha_hasta'))
        if inicio:
            pagos = pagos.filter(fecha_pago__gte=inicio)
        if fin:
            pagos = pagos.filter(fecha_pago__lt=fin)

        total = pagos.count()
        importe_total = pagos.filter(anulado=False).aggregate(t=Sum('importe_total'))['t'] or 0

        ordering = (qp.get('ordering') or '').strip()
        campo = ORDEN_PAGOS.get(ordering.lstrip('-'))
        if campo:
            signo = '-' if ordering.startswith('-') else ''
            pagos = pagos.order_by(f"{signo}{campo}", f"{signo}id_pago")
        else:
            pagos = pagos.order_by('-fecha_pago', '-id_pago')

        if qp.get('formato') == 'csv':
            return _pagos_csv(pagos)

        limit = _int(qp.get('limit'), 20, 1, 100)
        offset = _int(qp.get('offset'), 0, 0)
        pagina = _con_detalles_anulados(list(
            pagos[offset:offset + limit].prefetch_related("detalles__carrera", "detalles__mes")
        ))
        return Response({
            "total": total,
            "importe_total": float(importe_total),
            "resultados": PagoReadSerializer(pagina, many=True).data,
        })


def _pagos_csv(pagos):
    """CSV de todos los cobros filtrados (no solo la página visible). Con BOM
    y ';' como separador para que Excel en es-AR lo abra bien (sigeco.md, Sesión 13)."""
    import csv
    import io
    from django.http import HttpResponse

    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=';')
    w.writerow(["N.º pago", "Fecha", "Alumno", "DNI", "Método", "N.º comprobante",
                "Cuotas", "Importe", "Estado", "Motivo anulación", "Registrado por"])
    detalles = {}
    for d in PagoDetalle.todos.filter(pago__in=pagos).select_related("mes").order_by("anio_pago", "mes_id"):
        if d.id_concepto_id == CONCEPTO_RECARGO:
            continue
        detalles.setdefault(d.pago_id, []).append(f"{nombre_mes(d.mes_id, d.mes.descripcion)} {d.anio_pago}")
    for p in pagos.iterator(chunk_size=2000):
        fecha = timezone.localtime(p.fecha_pago).strftime("%d/%m/%Y %H:%M") if p.fecha_pago else ""
        w.writerow([
            p.id_pago, fecha, f"{p.id_alumno.apellido}, {p.id_alumno.nombre}", p.id_alumno.dni or "",
            p.id_metodo_pago.descripcion, p.nro_comprobante or "",
            ", ".join(detalles.get(p.id_pago, [])),
            f"{p.importe_total:.2f}".replace(".", ","),
            "Anulado" if p.anulado else "Vigente", p.motivo_anulacion or "", p.registrado_por or "",
        ])
    resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="cobros.csv"'
    return resp


class PagoDetail(APIView):
    """Solo lectura. Un pago no se edita ni se borra: se anula
    (POST /ctacte/pagos/<id>/anular/), para conservar el rastro contable."""
    def get(self, request, pk):
        obj = get_object_or_404(Pago.todos, pk=pk)
        _con_detalles_anulados([obj])
        return Response(PagoReadSerializer(obj).data)


class AnularPago(APIView):
    """POST /ctacte/pagos/<id>/anular/  {motivo}"""

    def post(self, request, pk):
        pago = get_object_or_404(Pago.todos, pk=pk)
        try:
            services.anular_pago(pago, request.data.get("motivo"), _usuario_nombre(request))
        except services.ErrorCobro as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        alumno = pago.id_alumno
        registrar(
            request, 'BAJA', 'cobro',
            f"Anulación de cobro #{pago.id_pago} (${pago.importe_total:,.0f}) — "
            f"{alumno.apellido}, {alumno.nombre}. Motivo: {pago.motivo_anulacion}",
            pago.id_pago,
        )
        _con_detalles_anulados([pago])
        return Response(PagoReadSerializer(pago).data)


# -------- PagoDetalle (solo lectura) --------

class PagoDetalleListCreate(APIView):
    def get(self, request):
        objs = PagoDetalle.objects.all().order_by('-id_detalle')[:500]
        return Response(PagoDetalleLiteSerializer(objs, many=True).data)


class PagoDetalleDetail(APIView):
    def get(self, request, pk):
        obj = get_object_or_404(PagoDetalle, pk=pk)
        return Response(PagoDetalleLiteSerializer(obj).data)


# -------- Cotizar / Registrar pago --------
#
# Body (ambos endpoints):
# {
#   "id_alumno": 1, "id_carrera": 5,
#   "cuotas": [{"mes": 13, "anio": 2026}, {"mes": 3, "anio": 2026}],
#   "recargo": false,
#   // solo registrar:
#   "id_metodo_pago": 1, "importe": 150000 (opcional; menor = pago parcial),
#   "fecha_pago": "2026-09-28" (opcional), "nro_comprobante": "...", "observacion": "..."
# }
# Los importes los calcula el backend (antes los mandaba el navegador).

class CotizarPago(APIView):
    def post(self, request):
        d = request.data
        try:
            cot = services.cotizar(d.get("id_alumno"), d.get("id_carrera"),
                                   d.get("cuotas") or [], bool(d.get("recargo")))
        except services.ErrorCobro as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(services.cotizacion_a_json(cot))


class RegistrarPago(APIView):

    def post(self, request):
        d = request.data
        alumno = Alumno.objects.filter(pk=d.get("id_alumno")).first()
        if not alumno:
            return Response({"error": "Alumno inexistente."}, status=status.HTTP_400_BAD_REQUEST)
        metodo = MetodoPago.objects.filter(pk=d.get("id_metodo_pago")).first()
        if not metodo:
            return Response({"error": "Seleccioná un método de pago."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            pago, info = services.registrar_pago(
                alumno=alumno,
                carrera_id=d.get("id_carrera"),
                metodo=metodo,
                seleccion=d.get("cuotas") or [],
                con_recargo=bool(d.get("recargo")),
                importe=d.get("importe"),
                fecha_pago=d.get("fecha_pago"),
                nro_comprobante=d.get("nro_comprobante"),
                observacion=d.get("observacion"),
                usuario_nombre=_usuario_nombre(request),
            )
        except services.ErrorCobro as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        registrar(
            request, 'COBRO', 'cobro',
            f"Cobro ${pago.importe_total:,.0f}{' (parcial)' if info['parcial'] else ''} — "
            f"{alumno.apellido}, {alumno.nombre}",
            pago.id_pago,
        )
        data = PagoReadSerializer(pago).data
        data.update(info)
        return Response(data, status=status.HTTP_201_CREATED)


# -------- Cuenta corriente de un alumno --------
#
# GET /ctacte/pendientes/?alumno=<id>
# Todas las cuotas del alumno (todas sus carreras) agrupadas por año, con
# saldo y pagos aplicados. `carreras` trae año de ingreso y estado de cada cursada.

class MesesPendientes(APIView):

    def get(self, request):
        alumno_id = request.query_params.get("alumno")
        if not alumno_id:
            return Response({"error": "Falta el parámetro alumno"}, status=400)
        alumno = get_object_or_404(Alumno, pk=alumno_id)

        cuotas = list(Cuota.objects.filter(alumno=alumno).select_related("mes", "estado"))
        cuotas.sort(key=lambda c: (c.carrera_id, clave_orden(c.anio, c.mes_id)))

        # Pagos vigentes aplicados a cada cuota (puede haber varios: parcial + saldo)
        pagos_por_cuota = {}
        recargo_por_cuota = {}
        detalles = (
            PagoDetalle.objects.filter(pago__id_alumno=alumno)
            .select_related("pago", "pago__id_metodo_pago")
            .order_by("pago__fecha_pago", "pago_id")
        )
        for det in detalles:
            clave = (det.carrera_id, det.mes_id, det.anio_pago)
            if det.id_concepto_id == CONCEPTO_RECARGO:
                recargo_por_cuota[clave] = recargo_por_cuota.get(clave, 0) + float(det.importe)
                continue
            p = det.pago
            fecha = timezone.localtime(p.fecha_pago).strftime("%d/%m/%Y") if p.fecha_pago else None
            pagos_por_cuota.setdefault(clave, []).append({
                "id_pago": p.id_pago,
                "fecha_pago": fecha,
                "metodo": p.id_metodo_pago.descripcion if p.id_metodo_pago else None,
                "importe": float(det.importe),
            })

        meses_por_anio = {}
        for c in cuotas:
            clave = (c.carrera_id, c.mes_id, c.anio)
            pagos = pagos_por_cuota.get(clave, [])
            if c.estado_id == ESTADO_PAGADA:
                saldo, total = 0, c.importe
            else:
                saldo, total = services.importe_adeudado(c)
            ultimo = pagos[-1] if pagos else {}
            meses_por_anio.setdefault(str(c.anio), []).append({
                "id_mes": c.mes_id,
                "descripcion": nombre_mes(c.mes_id, c.mes.descripcion),
                "orden": clave_orden(c.anio, c.mes_id)[1],
                "carrera": c.carrera_id,
                "estado": c.estado.descripcion.lower(),
                "pagado": c.estado_id == ESTADO_PAGADA,
                "importe": float(total),
                "importe_pagado": float(c.importe_pagado),
                "saldo": float(saldo),
                "recargo_pagado": recargo_por_cuota.get(clave, 0),
                "pagos": pagos,
                # Último pago aplicado (para agrupar filas e imprimir/anular)
                "id_pago": ultimo.get("id_pago"),
                "fecha_pago": ultimo.get("fecha_pago"),
                "metodo": ultimo.get("metodo"),
            })

        carreras = [{
            "id_carrera": cc.carrera_id,
            "descripcion": cc.carrera.descripcion,
            "color": cc.carrera.color,
            "anio_ingreso": cc.anio_ingreso,
            "estado": cc.id_estado.descripcion,
        } for cc in alumno.carreras_cursadas.select_related("carrera", "id_estado")]

        return Response({
            "alumno": alumno.id_alumno,
            "carreras": carreras,
            "meses": meses_por_anio,
        })


# -------- Deudores (filtro de "Nuevo Cobro") --------
#
# GET /ctacte/deudores/?search=&limit=&offset=
# Alumnos con al menos una cuota adeudada, de mayor a menor deuda.

class Deudores(APIView):
    def get(self, request):
        qp = request.query_params
        cuotas = Cuota.objects.filter(estado_id__in=ESTADOS_DEUDA)
        buscar = (qp.get('search') or '').strip()
        if buscar:
            cuotas = cuotas.filter(
                Q(alumno__apellido__icontains=buscar) | Q(alumno__nombre__icontains=buscar)
                | Q(alumno__dni__icontains=buscar)
            )
        filas = (
            cuotas.values('alumno_id', 'alumno__apellido', 'alumno__nombre', 'alumno__dni')
            .annotate(cuotas=Count('id_cuota'), deuda=Sum('importe') - Sum('importe_pagado'))
            .order_by('-deuda', 'alumno__apellido')
        )
        total = filas.count()
        limit = _int(qp.get('limit'), 20, 1, 100)
        offset = _int(qp.get('offset'), 0, 0)
        return Response({
            "total": total,
            "resultados": [{
                "id_alumno": f['alumno_id'],
                "apellido": f['alumno__apellido'],
                "nombre": f['alumno__nombre'],
                "dni": f['alumno__dni'],
                "cuotas": f['cuotas'],
                "deuda": float(f['deuda'] or 0),
            } for f in filas[offset:offset + limit]],
        })


class GenerarCuotasMes(APIView):
    """
    POST /ctacte/generar-cuotas/
    Genera a mano las cuotas del mes actual (además de la generación
    automática diaria de ctacte.apps) y marca las vencidas.
    """

    def post(self, request):
        hoy = date.today()
        resultado = services.generar_cuotas_mes(anio=hoy.year, mes=hoy.month)
        vencidas = services.marcar_vencidas(hoy)

        if "motivo" in resultado:
            return Response({"warning": resultado["motivo"], "vencidas": vencidas}, status=200)

        return Response({
            "generadas": resultado["generadas"],
            "vencidas": vencidas,
            "mes": hoy.month,
            "anio": hoy.year,
        }, status=200)


class ResumenMesActual(APIView):
    """
    GET /ctacte/resumen-mes/
    Resumen del estado de las cuotas del mes actual (id_mes = mes calendario).
    """

    def get(self, request):
        hoy = date.today()
        mes_obj = MesPago.objects.filter(id_mes=hoy.month).first()

        cuotas = Cuota.objects.filter(mes=mes_obj, anio=hoy.year) if mes_obj else Cuota.objects.none()
        cuotas_total = cuotas.count()
        cuotas_pagadas = cuotas.filter(estado_id=ESTADO_PAGADA).count()

        return Response({
            "mes":               mes_obj.descripcion if mes_obj else "—",
            "mes_id":            hoy.month,
            "anio":              hoy.year,
            "ya_generadas":      cuotas_total > 0,
            "cuotas_total":      cuotas_total,
            "cuotas_pagadas":    cuotas_pagadas,
            "cuotas_pendientes": cuotas_total - cuotas_pagadas,
        })


class ResumenCobrosHoy(APIView):
    """
    GET /ctacte/resumen-hoy/
    Cobros registrados hoy (sin anulados), recaudado y alumnos con deuda.
    """

    def get(self, request):
        hoy = timezone.localdate()
        inicio = timezone.make_aware(datetime(hoy.year, hoy.month, hoy.day))
        fin = inicio + timedelta(days=1)

        pagos_hoy = Pago.objects.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin)
        cantidad = pagos_hoy.count()
        total = pagos_hoy.aggregate(total=Sum('importe_total'))['total'] or 0

        deudores = Cuota.objects.filter(estado_id__in=ESTADOS_DEUDA).values('alumno_id').distinct().count()

        return Response({
            "cobros_hoy":     cantidad,
            "recaudado_hoy":  float(total),
            "deudores":       deudores,
        })
