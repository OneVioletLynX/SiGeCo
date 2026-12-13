from datetime import date

from django.shortcuts import render, get_object_or_404
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from django.db.models import Q, Count
from . import estados, historial

from backend.permissions import SoloAdminModifica, TienePermisoRol

from .models import Carrera, Estado, CarreraCursada
from .serializers import CarreraSerializer, EstadoSerializer, CarrerasCursadasSerializer
from auditoria.models import registrar
from ctacte.constantes import CONCEPTO_CUOTA, CONCEPTO_INSCRIPCION, CONCEPTO_RECARGO
from backend.parametros import id_de


# ============================================================================
# 1. VISTAS DE CARRERA
# ============================================================================

def _precalcular(carreras):
    """Valores vigentes y contadores de alumnos de todas las carreras en 2
    queries (antes el serializer hacía ~8 queries por carrera)."""
    from valores.models import Valor
    from django.utils import timezone
    from .serializers import clave_concepto
    ids = [c.id_carrera for c in carreras]
    hoy = timezone.localdate()
    valores = {}
    programados = {}
    for v in (Valor.objects.filter(id_carrera_id__in=ids)
              .select_related("id_concepto").order_by("id_carrera_id", "-fecha_inicio", "-id_valor")):
        if v.fecha_inicio > hoy:      # CAR-20: programado, todavía no rige
            programados.setdefault(v.id_carrera_id, {})[clave_concepto(v.id_concepto.descripcion)] = {
                "importe": str(v.importe), "desde": v.fecha_inicio.isoformat()}
            continue
        clave = (v.id_carrera_id, v.id_concepto_id)
        valores.setdefault(clave, v.importe)          # el primero es el vigente
    contadores = {}
    for fila in (CarreraCursada.objects.filter(carrera_id__in=ids)
                 .values("carrera_id", "id_estado__descripcion").annotate(n=Count("id"))):
        cid, n = fila["carrera_id"], fila["n"]
        contadores[(cid, (fila["id_estado__descripcion"] or "").lower())] = n
        contadores[(cid, None)] = contadores.get((cid, None), 0) + n
    return {"valores": valores, "contadores": contadores, "programados": programados}



def _registrar_precios(request, serializer, carrera):
    """ADM-13/26: un cambio de precio queda como registro propio ("precio"),
    con el antes y el después, para poder filtrarlo en Auditoría."""
    cambios = getattr(serializer, "cambios_precio", None)
    if cambios:
        registrar(request, 'MODIFICACION', 'precio',
                  f"Precios de {carrera.descripcion}: " + "; ".join(cambios), carrera.pk)

CAMPOS_AUDITADOS = {
    "descripcion": "nombre", "color": "color", "estado": "estado", "recargo_tipo": "tipo de recargo",
    "duracion": "duración", "titulo": "título", "modalidad": "modalidad",
}


def _foto(carrera):
    foto = {campo: getattr(carrera, campo, None) for campo in CAMPOS_AUDITADOS}
    foto["estado"] = carrera.id_estado.descripcion if carrera.id_estado_id else None
    return foto


def _registrar_modificacion(request, carrera, antes, accion='MODIFICACION', etiqueta='Modificación'):
    """La auditoría dice qué cambió (antes → después), como la de alumnos.
    Si no cambió ningún dato no se registra una modificación (antes decía
    "Modificación" igual); los precios tienen su propio registro "precio"."""
    despues = _foto(carrera)
    mostrar = lambda v: "—" if v in (None, "") else str(v)
    cambios = [f"{nombre}: {mostrar(antes[c])} → {mostrar(despues[c])}"
               for c, nombre in CAMPOS_AUDITADOS.items()
               if mostrar(antes[c]) != mostrar(despues[c])]
    if not cambios and accion == 'MODIFICACION':
        return
    detalle = "; ".join(cambios) if cambios else "sin cambios en los datos"
    registrar(request, accion, 'carrera',
              f"{etiqueta} de carrera: {carrera.descripcion} ({detalle})"[:500], carrera.pk)


class CarreraListCreate(APIView):

    def get(self, request):
        carreras = Carrera.objects.select_related("id_estado").order_by("descripcion")
        # ?activas=1 → solo carreras activas (selectores de inscripción: una
        # carrera dada de baja no admite alumnos nuevos)
        if request.query_params.get("activas") == "1":
            carreras = carreras.filter(id_estado_id=estados.ACTIVO)
        # ?search=texto → por nombre (lo usa el buscador de carreras de Mensajería;
        # sin esto devolvía siempre todas y ofrecía las primeras, no la buscada)
        search = (request.query_params.get("search") or "").strip()
        if search:
            carreras = carreras.filter(descripcion__icontains=search)
        carreras = list(carreras)
        serializer = CarreraSerializer(carreras, many=True, context={"precalculado": _precalcular(carreras)})
        return Response(serializer.data)

    def post(self, request):
        rechazo = rechazo_precios(request)
        if rechazo:
            return rechazo
        serializer = CarreraSerializer(data=request.data, context={"request": request})
        if serializer.is_valid():
            carrera = serializer.save()
            registrar(request, 'ALTA', 'carrera',
                      f"Alta de carrera: {carrera.descripcion}",
                      carrera.id_carrera)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


CAMPOS_PRECIO = ("inscripcion", "cuota", "recargo")


def rechazo_precios(request, carrera=None):
    """ADM-24: el Coordinador no cambia precios. El formulario manda siempre
    los tres importes: se rechaza solo si alguno es distinto del vigente (o
    si trae fecha de un precio programado o cambia el tipo de recargo)."""
    if getattr(request.user, 'rol', None) != 'COORDINADOR':
        return None
    from decimal import Decimal, InvalidOperation
    actuales = CarreraSerializer(carrera).data if carrera else {}
    for campo in CAMPOS_PRECIO:
        if request.data.get(campo) in (None, ""):
            continue
        try:
            nuevo = Decimal(str(request.data.get(campo)))
        except InvalidOperation:
            continue
        vigente = actuales.get(f"{campo}_vigente")
        if vigente is None or Decimal(str(vigente)) != nuevo:
            return Response({"error": "Los precios los cambia Administración o Secretaría."}, status=status.HTTP_403_FORBIDDEN)
    if request.data.get("desde") or (carrera and request.data.get("recargo_tipo")
                                     and request.data.get("recargo_tipo") != carrera.recargo_tipo):
        return Response({"error": "Los precios los cambia Administración o Secretaría."}, status=status.HTTP_403_FORBIDDEN)
    return None


class AumentoMasivo(APIView):
    """CAR-22: aplica un porcentaje a los precios de varias carreras de una vez.
    Body: carreras [ids], porcentaje (0,01 a 300), conceptos (de "inscripcion",
    "cuota", "recargo"; el recargo solo en carreras con recargo fijo), redondeo
    (1, 10, 100 o 1000 pesos, hacia arriba), desde (opcional, hoy o futura) y
    confirmar. Sin confirmar devuelve la vista previa y no graba nada. Usa el
    mismo camino que editar una carrera: reemplaza lo programado, deja el autor
    y re-tarifa las cuotas no pagadas si rige desde hoy. Solo ADMIN y SECRETARIA."""

    CONCEPTOS = {"inscripcion": CONCEPTO_INSCRIPCION, "cuota": CONCEPTO_CUOTA, "recargo": CONCEPTO_RECARGO}

    def post(self, request):
        from decimal import Decimal, InvalidOperation, ROUND_CEILING
        from django.utils import timezone
        from valores.models import Concepto
        from ctacte.models import Cuota
        from ctacte.services import ESTADOS_DEUDA, q_sin_historica, actualizar_cuotas_al_precio_vigente

        if getattr(request.user, 'rol', None) not in ('ADMIN', 'SECRETARIA'):
            return Response({"error": "Los precios los cambia Administración o Secretaría."},
                            status=status.HTTP_403_FORBIDDEN)
        errores = {}
        ids = request.data.get("carreras") or []
        if not isinstance(ids, list) or not ids:
            errores["carreras"] = "Elegí al menos una carrera."
        try:
            porcentaje = Decimal(str(request.data.get("porcentaje")))
            if not (Decimal("0.01") <= porcentaje <= Decimal("300")):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            errores["porcentaje"] = "Ingresá un porcentaje entre 0,01 y 300."
        conceptos = request.data.get("conceptos") or ["inscripcion", "cuota"]
        if not isinstance(conceptos, list) or not conceptos or any(not isinstance(c, str) or c not in self.CONCEPTOS for c in conceptos):
            errores["conceptos"] = "Elegí qué precios aumentar: inscripción, cuota o recargo."
        try:
            redondeo = Decimal(str(request.data.get("redondeo") or 1))
            if redondeo not in (1, 10, 100, 1000):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            errores["redondeo"] = "El redondeo es a 1, 10, 100 o 1000 pesos."
        hoy = timezone.localdate()
        desde = hoy
        if request.data.get("desde"):
            try:
                desde = date.fromisoformat(str(request.data["desde"]))
            except ValueError:
                errores["desde"] = "Fecha inválida."
            else:
                if desde < hoy:
                    errores["desde"] = "Un precio nuevo rige desde hoy o desde una fecha futura."
        carreras = list(Carrera.objects.filter(pk__in=[i for i in ids if str(i).isdigit()]).order_by("descripcion"))             if isinstance(ids, list) else []
        if ids and len(carreras) != len(set(map(str, ids))):
            errores["carreras"] = "Alguna carrera no existe."
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)

        def nuevo_importe(actual):
            bruto = Decimal(actual) * (1 + porcentaje / 100)
            return ((bruto / redondeo).to_integral_value(rounding=ROUND_CEILING) * redondeo).quantize(Decimal("0.01"))

        detalle = []
        for carrera in carreras:
            actuales = CarreraSerializer(carrera).data
            fila = {"id_carrera": carrera.pk, "carrera": carrera.descripcion, "cambios": {},
                    "reemplaza_programado": bool(actuales.get("programados"))}
            for c in conceptos:
                vigente = actuales.get(f"{c}_vigente")
                if vigente in (None, "") or Decimal(str(vigente)) <= 0:
                    continue
                if c == "recargo" and carrera.recargo_tipo == Carrera.RECARGO_PORCENTAJE:
                    continue        # un recargo en % ya sigue a la cuota
                fila["cambios"][c] = {"antes": str(Decimal(str(vigente)).quantize(Decimal("0.01"))),
                                      "despues": str(nuevo_importe(vigente))}
            fila["cuotas_afectadas"] = Cuota.objects.filter(
                carrera_id=carrera.pk, estado_id__in=ESTADOS_DEUDA).filter(q_sin_historica()).count()                 if ({"cuota", "inscripcion"} & set(fila["cambios"])) and desde == hoy else 0
            detalle.append(fila)

        if not request.data.get("confirmar"):
            return Response({"vista_previa": True, "desde": desde.isoformat(), "carreras": detalle})

        conceptos_bd = {c: Concepto.objects.filter(pk=pk).first() for c, pk in self.CONCEPTOS.items()}
        ayudante = CarreraSerializer(context={"request": request})
        a_retarifar = []
        with transaction.atomic():
            for carrera, fila in zip(carreras, detalle):
                cambio_cuotas = False
                for c, valores in fila["cambios"].items():
                    hubo = ayudante._actualizar_valor_si_cambio(carrera, conceptos_bd[c], Decimal(valores["despues"]), desde)
                    cambio_cuotas |= hubo and c != "recargo"
                if fila["cambios"]:
                    registrar(request, "MODIFICACION", "precio",
                              f"Aumento masivo de {porcentaje} % en {carrera.descripcion} desde {desde:%d/%m/%Y}: " +
                              ", ".join(f"{c} {v['antes']} → {v['despues']}" for c, v in fila["cambios"].items()),
                              entidad_id=carrera.pk)
                if cambio_cuotas and desde <= hoy:
                    a_retarifar.append(carrera.pk)
            transaction.on_commit(lambda: [actualizar_cuotas_al_precio_vigente(carrera_id=pk) for pk in a_retarifar])
        return Response({"vista_previa": False, "desde": desde.isoformat(), "carreras": detalle,
                         "mensaje": f"Se aumentaron {sum(1 for f in detalle if f['cambios'])} carreras."})


class CarreraDetail(APIView):

    def get(self, request, pk):
        carrera    = get_object_or_404(Carrera, pk=pk)
        serializer = CarreraSerializer(carrera)
        data = dict(serializer.data)
        if request.query_params.get("inactivos") == "1":
            # CAR-26: alumnos inactivos de la carrera, para elegir a quién reactivar
            data["alumnos_inactivos"] = [{
                "id_alumno": cc.alumno_id, "apellido": cc.alumno.apellido, "nombre": cc.alumno.nombre,
                "dni": cc.alumno.dni, "anio_ingreso": cc.anio_ingreso,
            } for cc in CarreraCursada.objects.filter(carrera=carrera, id_estado_id=estados.INACTIVO)
                .select_related("alumno").order_by("alumno__apellido", "alumno__nombre")]
        return Response(data)

    def put(self, request, pk):
        carrera    = get_object_or_404(Carrera, pk=pk)
        rechazo = rechazo_precios(request, carrera)
        if rechazo:
            return rechazo
        antes = _foto(carrera)
        serializer = CarreraSerializer(carrera, data=request.data, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            _registrar_modificacion(request, carrera, antes)
            _registrar_precios(request, serializer, carrera)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, pk):
        carrera    = get_object_or_404(Carrera, pk=pk)
        rechazo = rechazo_precios(request, carrera)
        if rechazo:
            return rechazo
        estaba_inactiva = carrera.id_estado_id == estados.INACTIVO
        antes = _foto(carrera)
        serializer = CarreraSerializer(carrera, data=request.data, partial=True, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            # CAR-03: el estado puede llegar como número o como texto ("2")
            es_baja = estados.como_estado(request.data.get('id_estado')) == estados.INACTIVO
            if es_baja:
                _registrar_modificacion(request, carrera, antes, 'BAJA', 'Baja')
            else:
                _registrar_modificacion(request, carrera, antes)
            _registrar_precios(request, serializer, carrera)

            inactivados = 0
            if es_baja and request.data.get('inactivar_alumnos'):
                qs = CarreraCursada.objects.filter(carrera=carrera, id_estado_id=estados.ACTIVO)
                ids_cursadas = list(qs.values_list("pk", flat=True))
                inactivados = qs.update(id_estado_id=estados.INACTIVO)
                historial.registrar_masivo(ids_cursadas, estados.ACTIVO, estados.INACTIVO)

            # CAR-26: al reactivar, quien reactiva elige a qué alumnos inactivos
            # de la carrera vuelve a activar (el sistema no sabe cuáles quedaron
            # inactivos por la baja de la carrera y cuáles por la suya).
            reactivados = 0
            elegidos = request.data.get('reactivar_alumnos') or []
            if (estaba_inactiva and estados.como_estado(request.data.get('id_estado')) == estados.ACTIVO
                    and isinstance(elegidos, list) and elegidos):
                ids = [int(x) for x in elegidos if str(x).isdigit()]
                qs = CarreraCursada.objects.filter(
                    carrera=carrera, id_estado_id=estados.INACTIVO, alumno_id__in=ids)
                ids_cursadas = list(qs.values_list("pk", flat=True))
                reactivados = qs.update(id_estado_id=estados.ACTIVO)
                historial.registrar_masivo(ids_cursadas, estados.INACTIVO, estados.ACTIVO)
                if reactivados:
                    registrar(request, 'MODIFICACION', 'carrera',
                              f"Reactivación de carrera: {carrera.descripcion}, {reactivados} alumno(s) reactivados", pk)

            data = dict(serializer.data)
            data["alumnos_inactivados"] = inactivados
            data["alumnos_reactivados"] = reactivados
            return Response(data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        """Borrado físico solo para carreras sin ningún dato asociado (cargadas
        por error). Antes borraba en cascada todas sus cursadas y cuotas, o
        tiraba un 500 si tenía pagos. Con datos, se da de baja (PATCH)."""
        from ctacte.models import Cuota, PagoDetalle
        carrera = get_object_or_404(Carrera, pk=pk)
        if (CarreraCursada.objects.filter(carrera=carrera).exists()
                or Cuota.objects.filter(carrera=carrera).exists()
                or PagoDetalle.todos.filter(carrera=carrera).exists()):
            return Response(
                {"error": "La carrera tiene alumnos, cuotas o pagos asociados: no se puede eliminar, solo dar de baja."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = carrera.descripcion
        with transaction.atomic():
            carrera.valores.all().delete()   # sus precios cargados
            carrera.delete()
        registrar(request, 'BAJA', 'carrera', f"Eliminación de carrera: {nombre}", pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ============================================================================
# 2. VISTAS DE ESTADO
# ============================================================================

# Estado es una tabla compartida (estado de la carrera y de cada cursada) y
# varias búsquedas comparan por su texto ("Activo"): leer lo puede cualquier
# usuario logueado (filtro de Reportes > Listado de alumnos), crear y cambiar
# solo ADMIN, y queda en la auditoría.
PERMISOS_CATALOGO = [IsAuthenticated, TienePermisoRol, SoloAdminModifica]


class EstadoListCreate(APIView):
    permission_classes = PERMISOS_CATALOGO

    def get(self, request):
        catalogo   = Estado.objects.all().order_by('id_estado')
        serializer = EstadoSerializer(catalogo, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = EstadoSerializer(data=request.data)
        if serializer.is_valid():
            estado = serializer.save()
            registrar(request, 'ALTA', 'estado',
                      f"Alta de estado: {estado.descripcion}", estado.id_estado)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class EstadoDetail(APIView):
    permission_classes = PERMISOS_CATALOGO

    def get(self, request, pk):
        estado     = get_object_or_404(Estado, pk=pk)
        serializer = EstadoSerializer(estado)
        return Response(serializer.data)

    def put(self, request, pk):
        estado     = get_object_or_404(Estado, pk=pk)
        anterior   = estado.descripcion
        serializer = EstadoSerializer(estado, data=request.data)
        if serializer.is_valid():
            serializer.save()
            registrar(request, 'MODIFICACION', 'estado',
                      f"Modificación de estado: {anterior} -> {estado.descripcion}", pk)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # Sin DELETE a propósito: `Estado` es una tabla compartida entre Carrera y
    # CarreraCursada (el estado de la carrera en sí Y el estado de cada
    # alumno cursándola). Borrar un estado en uso arrastraría en cascada
    # todas las carreras y cursadas que lo referencian — nada de la UI llama
    # a este endpoint, así que se saca directamente en vez de dejarlo
    # expuesto sin ninguna protección.


# ============================================================================
# 3. VISTAS DE CURSADAS
# ============================================================================

class CarreraCursadasListCreate(APIView):
    def get(self, request):
        # CAR-09: antes devolvía las 1.200+ cursadas del sistema. Ninguna
        # pantalla lo usa; queda para consultas puntuales, con filtro.
        alumno  = id_de(request.query_params.get('alumno'), 'alumno')
        carrera = id_de(request.query_params.get('carrera'), 'carrera')
        if not (alumno or carrera):
            return Response({"error": "Indicá alumno o carrera."}, status=status.HTTP_400_BAD_REQUEST)
        qs = CarreraCursada.objects.select_related('alumno', 'carrera', 'id_estado').order_by('alumno_id')
        if alumno:
            qs = qs.filter(alumno_id=alumno)
        if carrera:
            qs = qs.filter(carrera_id=carrera)
        serializer = CarrerasCursadasSerializer(qs, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = CarrerasCursadasSerializer(data=request.data)
        if serializer.is_valid():
            cc = serializer.save()
            registrar(request, 'MODIFICACION', 'alumno',
                      f"Carrera agregada: {cc.carrera.descripcion} — {cc.alumno.apellido}, {cc.alumno.nombre}",
                      cc.alumno_id)
            data = dict(serializer.data)
            aviso = aviso_inscripcion(cc)
            if aviso:
                data["aviso"] = aviso
            return Response(data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


def aviso_inscripcion(cursada):
    """CAR-07: si la cuota de inscripción no se generó (o quedó en $0 porque
    la carrera no tiene precio), un texto para mostrar en pantalla."""
    from ctacte.models import Cuota
    from ctacte.constantes import MES_INSCRIPCION
    cuota = Cuota.objects.filter(alumno_id=cursada.alumno_id, carrera_id=cursada.carrera_id,
                                 mes_id=MES_INSCRIPCION, anio=cursada.anio_ingreso).first()
    if not cuota:
        return ("No se pudo generar la cuota de inscripción. Revisá que la carrera tenga precio "
                "de inscripción y avisale al administrador (el detalle quedó en el registro del servidor).")
    if cuota.importe <= 0:
        return "La carrera no tiene precio de inscripción: la cuota quedó en $ 0 hasta que se cargue en Carreras."
    return None


class CambioEstadoCursadas(APIView):
    """ALU-20 / 22 / 24: egresar, dar de baja (motivo y fecha), pasar de
    ingresante a activo o reactivar, de a una cursada o en masa.
    Body: estado (1 activo, 2 baja, 4 egreso), y `cursadas` [{alumno_id,
    carrera_id}] o `filtro` {carrera_id, estado_actual, anio_ingreso};
    motivo_id (obligatorio en la baja), fecha (hasta hoy; por defecto hoy) y
    confirmar. Sin confirmar devuelve la vista previa: qué cursadas cambian,
    cuáles no y por qué, y cuántas cuotas no vencidas se borran."""

    TOPE = 3000

    def post(self, request):
        from . import cambio_estado as ce
        errores = {}
        destino = estados.como_estado(request.data.get("estado"))
        if destino not in ce.DESDE:
            errores["estado"] = "Elegí egresar, dar de baja o pasar a activo."
        motivo = None
        if destino == estados.INACTIVO:
            motivo = ce.motivo_valido(request.data.get("motivo_id"))
            if not motivo:
                errores["motivo_id"] = "Elegí el motivo de la baja."
        hoy = date.today()
        fecha = hoy
        if request.data.get("fecha"):
            try:
                fecha = date.fromisoformat(str(request.data["fecha"]))
            except ValueError:
                errores["fecha"] = "Fecha inválida."
            else:
                if fecha > hoy or fecha.year < 2000:
                    errores["fecha"] = "La fecha no puede ser futura."
        pares = request.data.get("cursadas")
        filtro = request.data.get("filtro")
        if pares:
            if not isinstance(pares, list) or len(pares) > self.TOPE:
                errores["cursadas"] = "Lista de cursadas inválida."
                cursadas = []
            else:
                q = Q(pk__in=[])
                for p in pares:
                    try:
                        q |= Q(alumno_id=int(p["alumno_id"]), carrera_id=int(p["carrera_id"]))
                    except (TypeError, ValueError, KeyError):
                        errores["cursadas"] = "Lista de cursadas inválida."
                        break
                cursadas = list(CarreraCursada.objects.filter(q).select_related("alumno", "carrera", "id_estado")
                                .order_by("alumno__apellido", "alumno__nombre")) if "cursadas" not in errores else []
        elif isinstance(filtro, dict) and (filtro.get("carrera_id") or filtro.get("estado_actual")):
            cursadas = list(ce.cursadas_por_filtro(id_de(filtro.get("carrera_id"), "carrera_id"),
                                                   id_de(filtro.get("estado_actual"), "estado_actual"),
                                                   id_de(filtro.get("anio_ingreso"), "anio_ingreso"))[:self.TOPE + 1])
            if len(cursadas) > self.TOPE:
                errores["filtro"] = f"Son más de {self.TOPE} cursadas: acotá el filtro."
        else:
            errores["cursadas"] = "Elegí a quién cambiar (alumnos o un filtro por carrera o estado)."
            cursadas = []
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        if not cursadas:
            return Response({"cursadas": "No hay cursadas con ese criterio."}, status=status.HTTP_400_BAD_REQUEST)

        filas = ce.evaluar(cursadas, destino)
        aplicables = [f for f in filas if not f["no_aplica"]]
        resumen = {
            "estado": destino, "estado_nombre": ce.NOMBRES[destino], "fecha": fecha.isoformat(),
            "total": len(filas), "aplicables": len(aplicables),
            "cuotas_a_borrar": sum(len(f["cuotas"]) for f in aplicables),
            "inscripciones_a_borrar": sum(f["inscripciones"] for f in aplicables),
            "detalle": [{
                "alumno_id": f["cursada"].alumno_id, "carrera_id": f["cursada"].carrera_id,
                "alumno": f"{f['cursada'].alumno.apellido}, {f['cursada'].alumno.nombre}",
                "carrera": f["cursada"].carrera.descripcion,
                "estado_actual": ce.NOMBRES.get(f["cursada"].id_estado_id, f["cursada"].id_estado.descripcion),
                "no_aplica": f["no_aplica"], "cuotas_a_borrar": len(f["cuotas"]),
            } for f in filas[:500]],
        }
        if not request.data.get("confirmar"):
            return Response({**resumen, "vista_previa": True})
        if not aplicables:
            return Response({"error": "Ninguna de las cursadas elegidas puede pasar a ese estado."},
                            status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            cambiadas, borradas = ce.aplicar(filas, destino, fecha, motivo)
            accion = 'BAJA' if destino == estados.INACTIVO else 'MODIFICACION'
            texto = {estados.INACTIVO: f"Baja ({motivo}) desde el {fecha:%d/%m/%Y}",
                     estados.FINALIZADO: f"Egreso el {fecha:%d/%m/%Y}",
                     estados.ACTIVO: "Pasa a activo"}[destino]
            for f in aplicables:
                cc = f["cursada"]
                registrar(request, accion, 'alumno',
                          f"{texto} en {cc.carrera.descripcion}: {cc.alumno.apellido}, {cc.alumno.nombre}"
                          f" ({len(f['cuotas'])} cuota/s no vencida/s borrada/s)", cc.alumno_id)
        return Response({**resumen, "vista_previa": False, "cambiadas": cambiadas, "cuotas_borradas": borradas,
                         "mensaje": f"{cambiadas} cursada(s) pasaron a {ce.NOMBRES[destino].lower()}"
                                    + (f"; se borraron {borradas} cuota(s) no vencida(s)." if borradas else ".")})


class MotivoBajaListCreate(APIView):
    """ALU-22: motivos de baja. Leer: cualquiera con Alumnos; crear y editar: ADMIN."""
    permission_classes = PERMISOS_CATALOGO

    def get(self, request):
        from .models import MotivoBaja
        qs = MotivoBaja.objects.all()
        if request.query_params.get("todos") != "1":
            qs = qs.filter(activo=True)
        return Response([{"id": m.pk, "descripcion": m.descripcion, "activo": m.activo,
                          "en_uso": m.cursadas.exists()} for m in qs])

    def post(self, request):
        from .models import MotivoBaja
        texto = str(request.data.get("descripcion") or "").strip()
        if not texto or len(texto) > 60:
            return Response({"descripcion": "Escribí el motivo (hasta 60 caracteres)."}, status=400)
        if MotivoBaja.objects.filter(descripcion__iexact=texto).exists():
            return Response({"descripcion": "Ese motivo ya existe."}, status=400)
        m = MotivoBaja.objects.create(descripcion=texto)
        registrar(request, 'ALTA', 'motivo de baja', f"Alta de motivo de baja: {texto}", m.pk)
        return Response({"id": m.pk, "descripcion": m.descripcion, "activo": True, "en_uso": False}, status=201)


class MotivoBajaDetail(APIView):
    """Renombrar o activar/desactivar. Uno en uso no se borra: se desactiva."""
    permission_classes = PERMISOS_CATALOGO

    def patch(self, request, pk):
        from .models import MotivoBaja
        m = get_object_or_404(MotivoBaja, pk=pk)
        if "descripcion" in request.data:
            texto = str(request.data.get("descripcion") or "").strip()
            if not texto or len(texto) > 60:
                return Response({"descripcion": "Escribí el motivo (hasta 60 caracteres)."}, status=400)
            if MotivoBaja.objects.filter(descripcion__iexact=texto).exclude(pk=pk).exists():
                return Response({"descripcion": "Ese motivo ya existe."}, status=400)
            m.descripcion = texto
        if "activo" in request.data:
            m.activo = bool(request.data.get("activo"))
        m.save()
        registrar(request, 'MODIFICACION', 'motivo de baja',
                  f"Motivo de baja: {m.descripcion} ({'activo' if m.activo else 'inactivo'})", m.pk)
        return Response({"id": m.pk, "descripcion": m.descripcion, "activo": m.activo, "en_uso": m.cursadas.exists()})

    def delete(self, request, pk):
        from .models import MotivoBaja
        m = get_object_or_404(MotivoBaja, pk=pk)
        if m.cursadas.exists():
            return Response({"error": "El motivo está en uso: desactivalo en lugar de borrarlo."}, status=409)
        registrar(request, 'BAJA', 'motivo de baja', f"Motivo de baja borrado: {m.descripcion}", m.pk)
        m.delete()
        return Response(status=204)


class CarreraCursadasDetail(APIView):
    # Sin PUT (CAR-10): cambiaba estado o año de ingreso sin auditoría y sin
    # ajustar las cuotas, y ninguna pantalla lo usaba. El estado se cambia con
    # la baja/reactivación del alumno y quitando la carrera. PATCH solo cambia
    # la beca (COB-22).
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def patch(self, request, alumno_id, carrera_id):
        """Beca por porcentaje de la cursada (COB-22). La cambian ADMIN y
        SECRETARIA (el Coordinador no cambia precios, ADM-24). Las cuotas no
        pagadas pasan al precio con la beca nueva."""
        from decimal import Decimal, InvalidOperation
        from ctacte.services import actualizar_cuotas_al_precio_vigente
        if getattr(request.user, 'rol', None) not in ('ADMIN', 'SECRETARIA'):
            return Response({"error": "Las becas las cambia Administración o Secretaría."}, status=status.HTTP_403_FORBIDDEN)
        obj = self.get_object(alumno_id, carrera_id)
        try:
            beca = Decimal(str(request.data.get("beca_porcentaje", "")).replace(",", ".") or "0")
        except InvalidOperation:
            return Response({"error": "La beca tiene que ser un número."}, status=status.HTTP_400_BAD_REQUEST)
        if not Decimal("0") <= beca <= Decimal("100"):
            return Response({"error": "La beca va de 0 a 100 %."}, status=status.HTTP_400_BAD_REQUEST)
        anterior = obj.beca_porcentaje
        obj.beca_porcentaje = beca
        obj.save(update_fields=["beca_porcentaje"])
        cambiadas = actualizar_cuotas_al_precio_vigente(alumno_id=alumno_id, carrera_id=carrera_id)
        registrar(request, 'MODIFICACION', 'alumno',
                  f"Beca en {obj.carrera.descripcion}: {anterior} % → {beca} % — {obj.alumno.apellido}, {obj.alumno.nombre}",
                  alumno_id)
        return Response({"beca_porcentaje": str(beca), "cuotas_actualizadas": cambiadas,
                         "mensaje": f"Beca guardada. {cambiadas} cuota(s) sin pagar pasaron al precio nuevo."})

    def get_object(self, alumno_id, carrera_id):
        return get_object_or_404(CarreraCursada, alumno_id=alumno_id, carrera_id=carrera_id)

    def get(self, request, alumno_id, carrera_id):
        obj        = self.get_object(alumno_id, carrera_id)
        serializer = CarrerasCursadasSerializer(obj)
        return Response(serializer.data)

    def delete(self, request, alumno_id, carrera_id):
        """
        Quitar una carrera a un alumno (decisión del usuario, 2026-09-29: "mixto").
          - Sin pagos de esa carrera (carga por error): se elimina la cursada
            y todas sus cuotas.
          - Con pagos: la cursada pasa a "Eliminado" (id 3; historial intacto)
            y se eliminan sus cuotas Pendientes todavía no vencidas; las
            vencidas y las parciales quedan como deuda. Se usa "Eliminado" y no
            "Inactivo" porque Inactivo es lo que pone la baja del alumno, y su
            reactivación (Inactivo → Activo) revivía la carrera quitada.
        """
        from ctacte.models import Cuota, PagoDetalle
        from .cambio_estado import cuotas_a_futuro, inscripcion_impaga

        obj = self.get_object(alumno_id, carrera_id)
        alumno, carrera = obj.alumno, obj.carrera
        etiqueta = f"{carrera.descripcion} — {alumno.apellido}, {alumno.nombre}"

        tiene_pagos = PagoDetalle.objects.filter(
            pago__id_alumno_id=alumno_id, carrera_id=carrera_id
        ).exists()

        with transaction.atomic():
            cuotas = Cuota.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id)
            if not tiene_pagos:
                borradas = cuotas.count()
                cuotas.delete()
                obj.delete()
                registrar(request, 'BAJA', 'alumno',
                          f"Carrera quitada (eliminada, sin pagos): {etiqueta}", alumno_id)
                return Response({
                    "resultado": "eliminada",
                    "mensaje": f"Se quitó {carrera.descripcion}. No tenía pagos: se eliminó junto con {borradas} cuota(s).",
                })

            a_borrar = cuotas_a_futuro(alumno_id, carrera_id) + inscripcion_impaga(alumno_id, carrera_id)
            Cuota.objects.filter(pk__in=a_borrar).delete()
            obj.id_estado_id = estados.ELIMINADO
            obj.save(update_fields=["id_estado"])
            registrar(request, 'BAJA', 'alumno',
                      f"Carrera dada de baja (tiene pagos): {etiqueta}", alumno_id)
            return Response({
                "resultado": "baja",
                "mensaje": (f"{carrera.descripcion} tiene pagos registrados: quedó dada de baja en el "
                            f"historial del alumno y se anularon {len(a_borrar)} cuota(s) pendiente(s) a futuro "
                            "(con la inscripción, si no estaba paga). "
                            "La deuda vencida, si hay, se mantiene."),
            })
