import csv
import io
from datetime import date, datetime, timedelta
from urllib.parse import quote

from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from alumnos.models import Alumno
from auditoria.models import registrar
from .models import MetodoPago, Pago, PagoDetalle, Cuota, MesPago
from .serializers import MetodoPagoSerializer, PagoReadSerializer
from . import services
from . import constantes
from .constantes import (
    ESTADOS_DEUDA, ESTADO_PAGADA, CONCEPTO_RECARGO, meses_cuota, DIAS_ANULACION, DIAS_FECHA_ATRAS,
    clave_orden, fecha_vencimiento, nombre_mes, vencimiento_de,
)
from backend.parametros import id_de


# -------- Helpers --------

def _usuario_nombre(request):
    return services.nombre_usuario(getattr(request, "user", None))


def _solo_admin(request):
    """Respuesta 403 si quien llama no es ADMIN (None si puede seguir)."""
    if services.es_admin(getattr(request, "user", None)):
        return None
    return Response({"error": "Solo un administrador puede hacer esto."}, status=status.HTTP_403_FORBIDDEN)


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


def _q_registrado_el(dia):
    """Pagos cargados ese día. Los anteriores a `fecha_registro` no la
    tienen: para esos vale la fecha de pago."""
    inicio = timezone.make_aware(datetime(dia.year, dia.month, dia.day))
    fin = inicio + timedelta(days=1)
    return (
        Q(fecha_registro__gte=inicio, fecha_registro__lt=fin)
        | Q(fecha_registro__isnull=True, fecha_pago__gte=inicio, fecha_pago__lt=fin)
    )


def _q_registrado_entre(desde, hasta):
    """Pagos cargados entre esos dos días, inclusive (mismo criterio que
    `_q_registrado_el`)."""
    inicio = timezone.make_aware(datetime(desde.year, desde.month, desde.day))
    fin = timezone.make_aware(datetime(hasta.year, hasta.month, hasta.day)) + timedelta(days=1)
    return (
        Q(fecha_registro__gte=inicio, fecha_registro__lt=fin)
        | Q(fecha_registro__isnull=True, fecha_pago__gte=inicio, fecha_pago__lt=fin)
    )


def _csv(nombre, encabezado, filas):
    """CSV con BOM y ';' como separador para que Excel en es-AR lo abra bien
    (sigeco.md, Sesión 13)."""
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=';')
    w.writerow(encabezado)
    for fila in filas:
        w.writerow(fila)
    resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return resp


def _importe_csv(valor):
    return f"{valor:.2f}".replace(".", ",")


# -------- Métodos de pago --------
#
# GET  /ctacte/metodos-pagos/          → los activos (?todos=1: también los dados de baja)
# POST /ctacte/metodos-pagos/          {descripcion}            (solo ADMIN)
# PUT  /ctacte/metodos-pagos/<id>/     {descripcion?, activo?}  (solo ADMIN)
# No se borran: un método con pagos se da de baja y deja de ofrecerse.

class MetodoPagoListCreate(APIView):
    def get(self, request):
        objs = MetodoPago.objects.all().order_by('descripcion')
        if request.query_params.get('todos') != '1':
            objs = objs.filter(activo=True)
        return Response(MetodoPagoSerializer(objs, many=True).data)

    def post(self, request):
        rechazo = _solo_admin(request)
        if rechazo:
            return rechazo
        descripcion = " ".join(str(request.data.get("descripcion") or "").split())
        error = _validar_metodo(descripcion)
        if error:
            return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)
        metodo = MetodoPago.objects.create(descripcion=descripcion)
        registrar(request, 'ALTA', 'metodo de pago', f"Alta de método de pago: {descripcion}", metodo.pk)
        return Response(MetodoPagoSerializer(metodo).data, status=status.HTTP_201_CREATED)


def _validar_metodo(descripcion, excluir_pk=None):
    if len(descripcion) < 3:
        return "El nombre del método tiene que tener al menos 3 letras."
    if len(descripcion) > 30:
        return "El nombre del método no puede tener más de 30 caracteres."
    repetido = MetodoPago.objects.filter(descripcion__iexact=descripcion)
    if excluir_pk:
        repetido = repetido.exclude(pk=excluir_pk)
    if repetido.exists():
        return "Ya existe un método de pago con ese nombre."
    return None


class MetodoPagoDetail(APIView):
    def get(self, request, pk):
        return Response(MetodoPagoSerializer(get_object_or_404(MetodoPago, pk=pk)).data)

    def put(self, request, pk):
        rechazo = _solo_admin(request)
        if rechazo:
            return rechazo
        metodo = get_object_or_404(MetodoPago, pk=pk)
        cambios = []
        if "descripcion" in request.data:
            descripcion = " ".join(str(request.data.get("descripcion") or "").split())
            error = _validar_metodo(descripcion, excluir_pk=metodo.pk)
            if error:
                return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)
            if descripcion != metodo.descripcion:
                cambios.append(f"nombre «{metodo.descripcion}» → «{descripcion}»")
                metodo.descripcion = descripcion
        if "activo" in request.data:
            activo = bool(request.data.get("activo"))
            if not activo and metodo.activo and MetodoPago.objects.filter(activo=True).count() <= 1:
                return Response({"error": "Tiene que quedar al menos un método de pago activo."},
                                status=status.HTTP_400_BAD_REQUEST)
            if activo != metodo.activo:
                cambios.append("dado de alta" if activo else "dado de baja")
                metodo.activo = activo
        if cambios:
            metodo.save()
            registrar(request, 'MODIFICACION', 'metodo de pago',
                      f"Método de pago {metodo.descripcion}: {', '.join(cambios)}", metodo.pk)
        return Response(MetodoPagoSerializer(metodo).data)


# -------- Pagos --------
#
# GET /ctacte/pagos/?alumno=&metodo=&carrera=&cobrador=&search=&fecha_desde=&fecha_hasta=
#                   &incluir_anulados=1&limit=&offset=&ordering=&formato=csv
# Respuesta: {total, importe_total, resultados: [...]}

ORDEN_PAGOS = {
    'fecha': 'fecha_pago', 'importe': 'importe_total',
    'alumno': 'id_alumno__apellido', 'metodo': 'id_metodo_pago__descripcion',
    'recibo': 'nro_recibo', 'cobrador': 'registrado_por',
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
            pagos = pagos.filter(id_alumno_id=id_de(qp.get('alumno'), 'alumno'))
        if qp.get('metodo'):
            pagos = pagos.filter(id_metodo_pago_id=id_de(qp.get('metodo'), 'metodo'))
        if qp.get('carrera'):
            pagos = pagos.filter(detalles__carrera_id=id_de(qp.get('carrera'), 'carrera')).distinct()
        if qp.get('cobrador'):
            pagos = pagos.filter(registrado_por=qp.get('cobrador'))
        buscar = (qp.get('search') or '').strip()
        if buscar:
            filtro = (
                Q(id_alumno__apellido__icontains=buscar) | Q(id_alumno__nombre__icontains=buscar)
                | Q(id_alumno__dni__icontains=buscar) | Q(nro_comprobante__icontains=buscar)
            )
            if buscar.isdigit():
                filtro |= Q(nro_recibo=int(buscar))
            pagos = pagos.filter(filtro)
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
    """CSV de todos los cobros filtrados (no solo la página visible)."""
    detalles, carreras = {}, {}
    for d in (PagoDetalle.todos.filter(pago__in=pagos).select_related("mes", "carrera")
              .order_by("anio_pago", "mes_id")):
        carreras.setdefault(d.pago_id, d.carrera.descripcion)
        if d.id_concepto_id == CONCEPTO_RECARGO:
            continue
        detalles.setdefault(d.pago_id, []).append(f"{nombre_mes(d.mes_id, d.mes.descripcion)} {d.anio_pago}")

    def filas():
        for p in pagos.iterator(chunk_size=2000):
            fecha = timezone.localtime(p.fecha_pago).strftime("%d/%m/%Y %H:%M") if p.fecha_pago else ""
            yield [
                p.nro_recibo or "", p.id_pago, fecha, f"{p.id_alumno.apellido}, {p.id_alumno.nombre}",
                p.id_alumno.dni or "", carreras.get(p.id_pago, ""),
                p.id_metodo_pago.descripcion, p.nro_comprobante or "",
                ", ".join(detalles.get(p.id_pago, [])),
                _importe_csv(p.importe_total),
                "Anulado" if p.anulado else "Vigente", p.motivo_anulacion or "", p.registrado_por or "",
            ]

    return _csv("cobros.csv", [
        "N.º recibo", "N.º interno", "Fecha", "Alumno", "DNI", "Carrera", "Método", "N.º comprobante",
        "Cuotas", "Importe", "Estado", "Motivo anulación", "Registrado por",
    ], filas())


class Cobradores(APIView):
    """GET /ctacte/cobradores/ — nombres de quienes registraron cobros
    (para el filtro "Cobrado por" del listado y de la caja)."""
    def get(self, request):
        nombres = (Pago.todos.exclude(registrado_por__isnull=True).exclude(registrado_por="")
                   .values_list("registrado_por", flat=True).distinct().order_by("registrado_por"))
        return Response(list(nombres))


class PagoDetail(APIView):
    """Solo lectura. Un pago no se edita ni se borra: se anula
    (POST /ctacte/pagos/<id>/anular/), para conservar el rastro contable."""
    def get(self, request, pk):
        obj = get_object_or_404(Pago.todos, pk=pk)
        _con_detalles_anulados([obj])
        data = PagoReadSerializer(obj).data
        puede, motivo = services.puede_anular(obj, request.user)
        data["puede_anular"] = puede
        data["motivo_no_anular"] = motivo
        return Response(data)


class AnularPago(APIView):
    """POST /ctacte/pagos/<id>/anular/  {motivo}"""

    def post(self, request, pk):
        pago = get_object_or_404(Pago.todos, pk=pk)
        try:
            services.anular_pago(pago, request.data.get("motivo"), usuario=request.user)
        except services.ErrorCobro as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        alumno = pago.id_alumno
        registrar(
            request, 'ANULACION', 'cobro',
            f"Anulación de cobro {_referencia(pago)} ({services.importe_texto(pago.importe_total)}) — "
            f"{alumno.apellido}, {alumno.nombre}. Motivo: {pago.motivo_anulacion}"[:500],
            pago.id_pago,
        )
        _con_detalles_anulados([pago])
        data = PagoReadSerializer(pago).data
        data["avisos"] = getattr(pago, "avisos_anulacion", [])
        return Response(data)


def _referencia(pago):
    return f"recibo N.º {pago.nro_recibo:08d}" if pago.nro_recibo else f"#{pago.id_pago}"


# -------- Enviar el comprobante --------
#
# POST /ctacte/pagos/<id>/enviar/  {canal: "correo" | "whatsapp"}
# correo: lo manda el sistema al correo del alumno.
# whatsapp: devuelve el enlace wa.me con el texto, para abrirlo desde el
#           WhatsApp de quien cobra (mismo criterio que Mensajería).
# Los dos respetan la lista de destinatarios permitidos de Mensajería.

def _nombre_instituto():
    try:
        from config.models import ConfigInstituto
        return ConfigInstituto.get().nombre
    except Exception:
        return "Instituto"      # sin configuración cargada


def _texto_comprobante(pago, detalles):
    alumno = pago.id_alumno
    instituto = _nombre_instituto()
    fecha = timezone.localtime(pago.fecha_pago).strftime("%d/%m/%Y") if pago.fecha_pago else ""
    lineas = [
        f"{instituto} — Comprobante de pago",
        f"Recibo N.º {pago.nro_recibo:08d}" if pago.nro_recibo else f"Pago N.º {pago.id_pago}",
        f"Fecha: {fecha}",
        f"Alumno: {alumno.apellido}, {alumno.nombre}",
        "",
    ]
    for d in detalles:
        concepto = "Recargo" if d.id_concepto_id == CONCEPTO_RECARGO else nombre_mes(d.mes_id, d.mes.descripcion)
        etiqueta = f"Recargo {nombre_mes(d.mes_id, d.mes.descripcion)}" if concepto == "Recargo" else concepto
        lineas.append(f"{etiqueta} {d.anio_pago} ({d.carrera.descripcion}): {services.importe_texto(d.importe)}")
    lineas += [
        "",
        f"Total: {services.importe_texto(pago.importe_total)}",
        f"Método de pago: {pago.id_metodo_pago.descripcion}",
    ]
    if pago.anulado:
        lineas.append("ESTE PAGO FUE ANULADO.")
    return "\n".join(lineas)


class EnviarComprobante(APIView):
    def post(self, request, pk):
        from mensajes import lista_blanca
        from mensajes.enviar_correo import enviar_correo
        from mensajes.enviar_whatsapp import formatear_numero_argentina

        pago = get_object_or_404(Pago.todos.select_related("id_alumno", "id_metodo_pago"), pk=pk)
        alumno = pago.id_alumno
        detalles = list(PagoDetalle.todos.filter(pago=pago).select_related("mes", "carrera")
                        .order_by("anio_pago", "mes_id", "id_concepto_id"))
        texto = _texto_comprobante(pago, detalles)
        canal = request.data.get("canal")

        if canal == "correo":
            if not alumno.email:
                return Response({"error": "El alumno no tiene un correo cargado."}, status=status.HTTP_400_BAD_REQUEST)
            ok, error = enviar_correo(alumno.email, f"Comprobante de pago — {_referencia(pago)}", texto)
            if not ok:
                return Response({"error": f"No se pudo enviar el correo. {error}"}, status=status.HTTP_400_BAD_REQUEST)
            registrar(request, 'MODIFICACION', 'cobro',
                      f"Comprobante {_referencia(pago)} enviado por correo a {alumno.apellido}, {alumno.nombre}",
                      pago.id_pago)
            return Response({"ok": True, "destinatario": alumno.email})

        if canal == "whatsapp":
            numero = formatear_numero_argentina(alumno.prefijo, alumno.telefono)
            if not numero:
                return Response({"error": "El alumno no tiene un teléfono completo (código de área y número)."},
                                status=status.HTTP_400_BAD_REQUEST)
            if not lista_blanca.numero_permitido(numero):
                return Response({"error": lista_blanca.MOTIVO_BLOQUEO}, status=status.HTTP_400_BAD_REQUEST)
            return Response({
                "ok": True, "destinatario": numero,
                "url": f"https://wa.me/{numero.lstrip('+')}?text={quote(texto)}",
            })

        return Response({"error": "Elegí por dónde enviarlo: correo o WhatsApp."}, status=status.HTTP_400_BAD_REQUEST)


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
            cot = services.cotizar(id_de(d.get("id_alumno"), "id_alumno"), id_de(d.get("id_carrera"), "id_carrera"),
                                   d.get("cuotas") or [], bool(d.get("recargo")),
                                   usar_saldo=bool(d.get("usar_saldo")))
        except services.ErrorCobro as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        data = services.cotizacion_a_json(cot)
        minima = services.fecha_minima_pago(request.user)
        data["fecha_minima"] = minima.isoformat() if minima else None
        return Response(data)


class RegistrarPago(APIView):

    def post(self, request):
        d = request.data
        alumno = Alumno.objects.filter(pk=id_de(d.get("id_alumno"), "id_alumno")).first()
        if not alumno:
            return Response({"error": "Alumno inexistente."}, status=status.HTTP_400_BAD_REQUEST)
        metodo = MetodoPago.objects.filter(pk=id_de(d.get("id_metodo_pago"), "id_metodo_pago")).first()
        if not metodo:
            return Response({"error": "Seleccioná un método de pago."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            pago, info = services.registrar_pago(
                alumno=alumno,
                carrera_id=id_de(d.get("id_carrera"), "id_carrera"),
                metodo=metodo,
                seleccion=d.get("cuotas") or [],
                con_recargo=bool(d.get("recargo")),
                importe=d.get("importe"),
                fecha_pago=d.get("fecha_pago"),
                nro_comprobante=d.get("nro_comprobante"),
                observacion=d.get("observacion"),
                usuario=request.user,
                usar_saldo=bool(d.get("usar_saldo")),
                dejar_a_favor=bool(d.get("dejar_a_favor")),
            )
        except services.ErrorCobro as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        notas = []
        if info["parcial"]:
            notas.append("parcial")
        if info["recargo_no_cobrado"] > 0:
            notas.append(f"sin cobrar recargo de {services.importe_texto(info['recargo_no_cobrado'])}")
        if info["saldo_usado"] > 0:
            notas.append(f"usó {services.importe_texto(info['saldo_usado'])} de saldo a favor")
        if info["saldo_a_favor_nuevo"] > 0:
            notas.append(f"dejó {services.importe_texto(info['saldo_a_favor_nuevo'])} a favor")
        registrar(
            request, 'COBRO', 'cobro',
            f"Cobro {_referencia(pago)} por {services.importe_texto(pago.importe_total)}"
            f"{' (' + ', '.join(notas) + ')' if notas else ''} — {alumno.apellido}, {alumno.nombre}",
            pago.id_pago,
        )
        data = PagoReadSerializer(pago).data
        data.update(info)
        return Response(data, status=status.HTTP_201_CREATED)


# -------- Cuenta corriente de un alumno --------
#
# GET /ctacte/pendientes/?alumno=<id>
# Todas las cuotas del alumno (todas sus carreras) agrupadas por año, con
# saldo, vencimiento y pagos aplicados. `carreras` trae año de ingreso y
# estado de cada cursada.

def cuenta_corriente(alumno, hoy=None, incluir_adelantos=False):
    """Estructura de la cuenta de un alumno. La usan la pantalla de Nuevo
    Cobro (por la API, con los meses que se pueden pagar por adelantado) y
    el estado de cuenta en PDF (sin ellos)."""
    hoy = hoy or date.today()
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
            "nro_recibo": p.nro_recibo,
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
        venc = vencimiento_de(c)
        meses_por_anio.setdefault(str(c.anio), []).append({
            "id_mes": c.mes_id,
            "descripcion": nombre_mes(c.mes_id, c.mes.descripcion),
            "orden": clave_orden(c.anio, c.mes_id)[1],
            "carrera": c.carrera_id,
            "estado": c.estado.descripcion.lower(),
            "pagado": c.estado_id == ESTADO_PAGADA,
            "vencimiento": venc.strftime("%d/%m/%Y") if venc else None,
            "vencida": bool(venc and hoy > venc and c.estado_id != ESTADO_PAGADA),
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

    if incluir_adelantos:
        # COB-21: meses que faltan del ciclo en curso, para pagar por adelantado
        for cc in alumno.carreras_cursadas.all():
            for c in services.cuotas_adelantables(alumno.id_alumno, cc.carrera_id, hoy):
                meses_por_anio.setdefault(str(c.anio), []).append({
                    "id_mes": c.mes_id, "descripcion": nombre_mes(c.mes_id, c.mes.descripcion),
                    "orden": clave_orden(c.anio, c.mes_id)[1], "carrera": c.carrera_id,
                    "estado": "adelanto", "adelanto": True, "pagado": False,
                    "vencimiento": fecha_vencimiento(c.anio, c.mes_id).strftime("%d/%m/%Y"), "vencida": False,
                    "importe": float(c.importe), "importe_pagado": 0.0, "saldo": float(c.importe),
                    "recargo_pagado": 0, "pagos": [], "id_pago": None, "fecha_pago": None, "metodo": None,
                })

    a_favor = services.saldos_a_favor(alumno.pk)
    carreras = [{
        "id_carrera": cc.carrera_id,
        "descripcion": cc.carrera.descripcion,
        "color": cc.carrera.color,
        "anio_ingreso": cc.anio_ingreso,
        "estado": cc.id_estado.descripcion,
        "saldo_a_favor": float(a_favor.get(cc.carrera_id, 0)),     # COB-25
    } for cc in alumno.carreras_cursadas.select_related("carrera", "id_estado")]

    return {"alumno": alumno.id_alumno, "carreras": carreras, "meses": meses_por_anio}


class MesesPendientes(APIView):

    def get(self, request):
        alumno_id = id_de(request.query_params.get("alumno"), "alumno")
        if not alumno_id:
            return Response({"error": "Falta el parámetro alumno"}, status=400)
        alumno = get_object_or_404(Alumno, pk=alumno_id)
        return Response(cuenta_corriente(alumno, incluir_adelantos=True))


# -------- Deudores --------
#
# GET /ctacte/deudores/?search=&carrera=&solo_vencidas=1&ordering=&limit=&offset=&formato=csv
# Alumnos con al menos una cuota adeudada (por defecto, de mayor a menor
# deuda), con carreras, cuota más vieja, antigüedad y datos de contacto.

ORDEN_DEUDORES = {'deuda': 'deuda', 'alumno': 'alumno__apellido', 'cuotas': 'cuotas'}


def _telefono(prefijo, telefono):
    if not telefono:
        return ""
    return f"{prefijo} {telefono}" if prefijo else str(telefono)


def _detalle_deudores(alumno_ids, cuotas_base, hoy):
    """Por alumno: carreras con deuda, cuota adeudada más vieja y días de
    atraso de esa cuota."""
    info = {}
    filas = cuotas_base.filter(alumno_id__in=alumno_ids).values_list(
        "alumno_id", "carrera__descripcion", "anio", "mes_id", "mes__descripcion", "vencimiento")
    for alumno_id, carrera, anio, mes_id, mes_desc, propio in filas:
        d = info.setdefault(alumno_id, {"carreras": set(), "mas_vieja": None})
        d["carreras"].add(carrera)
        clave = clave_orden(anio, mes_id)
        if d["mas_vieja"] is None or clave < d["mas_vieja"][0]:
            d["mas_vieja"] = (clave, anio, mes_id, mes_desc, propio)
    salida = {}
    for alumno_id, d in info.items():
        _, anio, mes_id, mes_desc, propio = d["mas_vieja"]
        venc = propio or fecha_vencimiento(anio, mes_id)
        salida[alumno_id] = {
            "carreras": sorted(d["carreras"]),
            "desde": f"{nombre_mes(mes_id, mes_desc)} {anio}",
            "dias_atraso": max((hoy - venc).days, 0) if venc else 0,
        }
    return salida


class Deudores(APIView):
    def get(self, request):
        qp = request.query_params
        hoy = date.today()
        cuotas = Cuota.objects.filter(estado_id__in=ESTADOS_DEUDA)
        if qp.get('incluir_historica') != '1':
            cuotas = cuotas.filter(services.q_sin_historica())
        if qp.get('carrera'):
            cuotas = cuotas.filter(carrera_id=id_de(qp.get('carrera'), 'carrera'))
        if qp.get('solo_vencidas') == '1':
            cuotas = cuotas.filter(services.q_vencidas(hoy))
        buscar = (qp.get('search') or '').strip()
        if buscar:
            cuotas = cuotas.filter(
                Q(alumno__apellido__icontains=buscar) | Q(alumno__nombre__icontains=buscar)
                | Q(alumno__dni__icontains=buscar)
            )
        filas = (
            cuotas.values('alumno_id', 'alumno__apellido', 'alumno__nombre', 'alumno__dni',
                          'alumno__prefijo', 'alumno__telefono', 'alumno__email')
            .annotate(cuotas=Count('id_cuota'), deuda=Sum(F('importe') - F('importe_pagado')),
                      vencidas=Count('id_cuota', filter=services.q_vencidas(hoy)))
        )
        ordering = (qp.get('ordering') or '').strip()
        campo = ORDEN_DEUDORES.get(ordering.lstrip('-'))
        if campo:
            signo = '-' if ordering.startswith('-') else ''
            filas = filas.order_by(f"{signo}{campo}", 'alumno__apellido', 'alumno__nombre')
        else:
            filas = filas.order_by('-deuda', 'alumno__apellido', 'alumno__nombre')

        resumen = cuotas.aggregate(deuda=Sum(F('importe') - F('importe_pagado')), cuotas=Count('id_cuota'))

        def armar(pagina):
            detalle = _detalle_deudores([f['alumno_id'] for f in pagina], cuotas, hoy)
            for f in pagina:
                extra = detalle.get(f['alumno_id'], {"carreras": [], "desde": "", "dias_atraso": 0})
                yield {
                    "id_alumno": f['alumno_id'],
                    "apellido": f['alumno__apellido'],
                    "nombre": f['alumno__nombre'],
                    "dni": f['alumno__dni'],
                    "telefono": _telefono(f['alumno__prefijo'], f['alumno__telefono']),
                    "email": f['alumno__email'] or "",
                    "carreras": extra["carreras"],
                    "cuotas": f['cuotas'],
                    "vencidas": f['vencidas'],
                    "desde": extra["desde"],
                    "dias_atraso": extra["dias_atraso"],
                    "deuda": float(f['deuda'] or 0),
                }

        if qp.get('formato') == 'csv':
            return _csv("deudores.csv", [
                "Alumno", "DNI", "Carreras", "Cuotas adeudadas", "Vencidas", "Debe desde",
                "Días de atraso", "Deuda", "Teléfono", "Correo",
            ], ([
                f"{d['apellido']}, {d['nombre']}", d['dni'] or "", " / ".join(d['carreras']), d['cuotas'],
                d['vencidas'], d['desde'], d['dias_atraso'], _importe_csv(d['deuda']), d['telefono'], d['email'],
            ] for d in armar(list(filas))))

        total = filas.count()
        limit = _int(qp.get('limit'), 20, 1, 100)
        offset = _int(qp.get('offset'), 0, 0)
        return Response({
            "total": total,
            "deuda_total": float(resumen['deuda'] or 0),
            "cuotas_total": resumen['cuotas'] or 0,
            "resultados": list(armar(list(filas[offset:offset + limit]))),
        })


# -------- Generación de cuotas --------

class EstadoCuotas(APIView):
    """
    GET /ctacte/estado-cuotas/
    Meses del ciclo del año en curso con cuántas cuotas tienen generadas, los
    que faltan generar y la última corrida de la tarea automática.
    """
    def get(self, request):
        estado = services.estado_generacion()
        ultima = estado["ultima_ejecucion"]
        estado["ultima_ejecucion"] = timezone.localtime(ultima).strftime("%d/%m/%Y %H:%M") if ultima else None
        # La tarea corre una vez por día: si pasaron más de dos sin correr, avisar
        estado["tarea_atrasada"] = bool(ultima and (timezone.now() - ultima) > timedelta(days=2))
        return Response(estado)


class GenerarCuotasMes(APIView):
    """
    POST /ctacte/generar-cuotas/   {anio?, mes?}
    Genera a mano las cuotas de un mes (además de la generación automática
    diaria de ctacte.apps) y marca las vencidas. Sin parámetros, el mes
    actual. Con `mes`, un mes anterior del año en curso que haya quedado sin
    generar (servidor apagado todo ese mes).
    """

    def post(self, request):
        hoy = date.today()
        anio = _int(request.data.get("anio"), hoy.year)
        mes = _int(request.data.get("mes"), hoy.month)
        if anio != hoy.year or mes > hoy.month:
            return Response({"error": "Solo se pueden generar cuotas del año en curso, hasta el mes actual."},
                            status=status.HTTP_400_BAD_REQUEST)

        resultado = services.generar_cuotas_mes(anio=anio, mes=mes)
        vencidas = services.marcar_vencidas(hoy)

        if "motivo" in resultado:
            return Response({"warning": resultado["motivo"], "vencidas": vencidas}, status=200)

        if resultado["generadas"]:
            mes_desc = MesPago.objects.filter(id_mes=mes).values_list("descripcion", flat=True).first() or mes
            registrar(request, 'ALTA', 'cuotas',
                      f"Generación manual de cuotas de {mes_desc} {anio}: {resultado['generadas']} cuotas")
        return Response({
            "generadas": resultado["generadas"],
            "vencidas": vencidas,
            "mes": mes,
            "anio": anio,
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
        # Vencimiento de las cuotas del mes (día configurado): Inicio avisa cuántas
        # quedan sin pagar antes y después de esa fecha.
        vencimiento = fecha_vencimiento(hoy.year, hoy.month)
        # Las vencidas se cuentan cuota por cuota: la primera cuota de quien se
        # inscribió pasado el vencimiento tiene uno propio (el del mes siguiente).
        cuotas_vencidas = cuotas.exclude(estado_id=ESTADO_PAGADA).filter(services.q_vencidas(hoy)).count()

        return Response({
            "mes":               mes_obj.descripcion if mes_obj else "—",
            "mes_id":            hoy.month,
            "anio":              hoy.year,
            "es_mes_de_cuota":   hoy.month in meses_cuota(),
            "ya_generadas":      cuotas_total > 0,
            # Sin nadie cursando (instalación nueva) no falta generar nada
            "hay_cursadas":      services.cursadas_del_mes(hoy.year, hoy.month).exists(),
            "cuotas_total":      cuotas_total,
            "cuotas_pagadas":    cuotas_pagadas,
            "cuotas_pendientes": cuotas_total - cuotas_pagadas,
            "cuotas_vencidas":   cuotas_vencidas,
            "vencimiento":       vencimiento.isoformat(),
            "vencidas":          hoy > vencimiento,
            "proximo_vencimiento": constantes.proximo_vencimiento(hoy).isoformat(),
            "dia_vencimiento":   constantes.dia_vencimiento(),
            "ciclo":             constantes.texto_ciclo(),
        })


# -------- Resumen del día y caja --------

class ResumenCobrosHoy(APIView):
    """
    GET /ctacte/resumen-hoy/
    Cobros cargados hoy (sin anulados), recaudado, y alumnos con deuda
    separados en: con alguna cuota vencida / solo con cuotas todavía sin vencer.
    """

    def get(self, request):
        hoy = timezone.localdate()
        pagos_hoy = Pago.objects.filter(_q_registrado_el(hoy))
        cantidad = pagos_hoy.count()
        total = pagos_hoy.aggregate(total=Sum('importe_total'))['total'] or 0
        # Lo cobrado en el mes en curso (Inicio), con el mismo criterio de
        # fecha que la caja: el día en que se cargó el cobro.
        pagos_mes = Pago.objects.filter(_q_registrado_entre(hoy.replace(day=1), hoy))
        mes = pagos_mes.aggregate(total=Sum('importe_total'), cantidad=Count('id_pago'))

        adeudadas = Cuota.objects.filter(services.q_sin_historica(), estado_id__in=ESTADOS_DEUDA)
        deudores = adeudadas.values('alumno_id').distinct().count()
        con_vencidas = adeudadas.filter(services.q_vencidas(date.today())).values('alumno_id').distinct().count()

        return Response({
            "cobros_hoy":        cantidad,
            "recaudado_hoy":     float(total),
            "cobros_mes":        mes['cantidad'] or 0,
            "recaudado_mes":     float(mes['total'] or 0),
            "deudores":          deudores,
            "deudores_vencidos": con_vencidas,
            "deudores_al_dia":   deudores - con_vencidas,
            "dias_fecha_atras":  DIAS_FECHA_ATRAS,
            "dias_anulacion":    DIAS_ANULACION,
        })


class Caja(APIView):
    """
    GET /ctacte/caja/?fecha=AAAA-MM-DD&cobrador=
    Caja de un día: los cobros cargados ese día (por quién y con qué método),
    totales por método y por persona, y las anulaciones hechas ese día.
    """

    def get(self, request):
        qp = request.query_params
        try:
            dia = date.fromisoformat(qp.get("fecha")) if qp.get("fecha") else timezone.localdate()
        except ValueError:
            return Response({"error": "Fecha inválida."}, status=status.HTTP_400_BAD_REQUEST)
        cobrador = (qp.get("cobrador") or "").strip()

        del_dia = Pago.todos.filter(_q_registrado_el(dia)).select_related("id_alumno", "id_metodo_pago")
        cobradores = sorted({p for p in del_dia.values_list("registrado_por", flat=True) if p})
        if cobrador:
            del_dia = del_dia.filter(registrado_por=cobrador)
        pagos = list(del_dia.order_by("fecha_registro", "fecha_pago", "id_pago"))

        vigentes = [p for p in pagos if not p.anulado]
        por_metodo, por_cobrador = {}, {}
        for p in vigentes:
            m = por_metodo.setdefault(p.id_metodo_pago.descripcion, {"cantidad": 0, "total": 0})
            m["cantidad"] += 1
            m["total"] += p.importe_total
            c = por_cobrador.setdefault(p.registrado_por or "Sin registrar", {"cantidad": 0, "total": 0})
            c["cantidad"] += 1
            c["total"] += p.importe_total

        # Anulaciones hechas ese día (de pagos de cualquier fecha)
        inicio = timezone.make_aware(datetime(dia.year, dia.month, dia.day))
        anuladas = Pago.todos.filter(anulado=True, fecha_anulacion__gte=inicio,
                                     fecha_anulacion__lt=inicio + timedelta(days=1)).select_related("id_alumno")
        if cobrador:
            anuladas = anuladas.filter(anulado_por=cobrador)

        def fila(p):
            momento = p.fecha_registro or p.fecha_pago
            fecha_pago = timezone.localtime(p.fecha_pago).date() if p.fecha_pago else None
            return {
                "id_pago": p.id_pago,
                "nro_recibo": p.nro_recibo,
                "hora": timezone.localtime(momento).strftime("%H:%M") if momento else "",
                "alumno": f"{p.id_alumno.apellido}, {p.id_alumno.nombre}",
                "id_alumno": p.id_alumno_id,
                "metodo": p.id_metodo_pago.descripcion,
                "nro_comprobante": p.nro_comprobante or "",
                "importe": float(p.importe_total),
                "registrado_por": p.registrado_por or "",
                "anulado": p.anulado,
                # Pago cargado hoy pero fechado otro día
                "fecha_pago": fecha_pago.strftime("%d/%m/%Y") if fecha_pago and fecha_pago != dia else None,
            }

        return Response({
            "fecha": dia.isoformat(),
            "cobrador": cobrador,
            "cobradores": cobradores,
            "cantidad": len(vigentes),
            "total": float(sum((p.importe_total for p in vigentes), 0)),
            "por_metodo": [{"metodo": k, "cantidad": v["cantidad"], "total": float(v["total"])}
                           for k, v in sorted(por_metodo.items())],
            "por_cobrador": [{"cobrador": k, "cantidad": v["cantidad"], "total": float(v["total"])}
                             for k, v in sorted(por_cobrador.items())],
            "pagos": [fila(p) for p in pagos],
            "anulaciones": [{
                "id_pago": p.id_pago,
                "nro_recibo": p.nro_recibo,
                "alumno": f"{p.id_alumno.apellido}, {p.id_alumno.nombre}",
                "importe": float(p.importe_total),
                "motivo": p.motivo_anulacion or "",
                "anulado_por": p.anulado_por or "",
            } for p in anuladas.order_by("fecha_anulacion")],
        })


# -------- Parámetros de cobro (COB-23) --------

class ParametrosCobroAPI(APIView):
    """Vencimiento, ciclo lectivo y deuda histórica. Los lee cualquier
    usuario logueado (Inicio y Cobros muestran el día de vencimiento); los
    cambia solo ADMIN, desde Administración → Configuración."""

    def get(self, request):
        p = constantes.parametros()
        return Response({**p, "dia_vencimiento_maximo": constantes.DIA_VENCIMIENTO_MAXIMO})

    def put(self, request):
        rechazo = _solo_admin(request)
        if rechazo:
            return rechazo
        from .models import ParametrosCobro
        datos = {}
        try:
            datos["dia_vencimiento"] = int(request.data.get("dia_vencimiento"))
            datos["mes_inicio_ciclo"] = int(request.data.get("mes_inicio_ciclo"))
            datos["mes_fin_ciclo"] = int(request.data.get("mes_fin_ciclo"))
            historica = request.data.get("anio_deuda_historica")
            datos["anio_deuda_historica"] = int(historica) if historica not in (None, "") else None
        except (TypeError, ValueError):
            return Response({"error": "Completá los datos con números."}, status=status.HTTP_400_BAD_REQUEST)
        if not 1 <= datos["dia_vencimiento"] <= constantes.DIA_VENCIMIENTO_MAXIMO:
            return Response({"error": f"El día de vencimiento va del 1 al {constantes.DIA_VENCIMIENTO_MAXIMO} (así existe en todos los meses)."},
                            status=status.HTTP_400_BAD_REQUEST)
        if not (1 <= datos["mes_inicio_ciclo"] <= 12 and 1 <= datos["mes_fin_ciclo"] <= 12):
            return Response({"error": "Los meses del ciclo van del 1 (enero) al 12 (diciembre)."}, status=status.HTTP_400_BAD_REQUEST)
        if datos["mes_inicio_ciclo"] > datos["mes_fin_ciclo"]:
            return Response({"error": "El ciclo tiene que empezar antes de terminar (dentro del mismo año)."},
                            status=status.HTTP_400_BAD_REQUEST)
        h = datos["anio_deuda_historica"]
        if h is not None and not 1990 <= h <= date.today().year - 1:
            return Response({"error": "El año de la deuda histórica tiene que ser anterior al actual."},
                            status=status.HTTP_400_BAD_REQUEST)
        anterior = constantes.parametros()
        fila, _ = ParametrosCobro.objects.get_or_create(pk=1)
        for k, v in datos.items():
            setattr(fila, k, v)
        fila.save()
        cambios = ", ".join(f"{k}: {anterior.get(k)} → {v}" for k, v in datos.items() if anterior.get(k) != v)
        registrar(request, 'MODIFICACION', 'config', f"Parámetros de cobro: {cambios or 'sin cambios'}")
        return Response({**constantes.parametros(), "mensaje": "Parámetros de cobro guardados."})
