"""
Lógica de negocio de la cuenta corriente.

Toda regla de cobro vive acá (antes estaba repartida entre cobros.js y la
vista, y los importes los decidía el navegador):
  - qué cuotas se pueden pagar (orden consecutivo, más vieja primero)
  - cuánto vale cada una (saldo de la cuota; si quedó en $0, valor vigente)
  - recargo por mes atrasado (manual, lo activa quien cobra)
  - reparto de un pago menor al total (de la más vieja a la más nueva)
  - anulación de pagos
  - generación mensual de cuotas y marcado de vencidas
Constantes en ctacte/constantes.py.
"""
from datetime import date, datetime, time
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from carreras.models import CarreraCursada
from valores.models import Valor
from ctacte.models import Cuota, MesPago, Pago, PagoDetalle
from ctacte.constantes import (
    MES_INSCRIPCION, MESES_CUOTA, MESES_VALIDOS,
    ESTADO_PAGADA, ESTADO_PENDIENTE, ESTADO_VENCIDA, ESTADO_PARCIAL, ESTADOS_DEUDA,
    CONCEPTO_RECARGO, clave_orden, fecha_referencia, esta_vencida, concepto_de_mes, nombre_mes,
)

CENTAVO = Decimal("0.01")
ID_ESTADO_CURSADA_ACTIVA = 1


class ErrorCobro(Exception):
    """Error de validación de un cobro: el mensaje se muestra tal cual al usuario."""


def _dec(valor):
    return Decimal(str(valor)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Valores vigentes
# ---------------------------------------------------------------------------

def valor_vigente(carrera_id, concepto_id, fecha=None):
    """Importe vigente de un concepto para una carrera a una fecha.
    Si no hay ninguno con fecha_inicio <= fecha, usa el más antiguo cargado
    (mismo criterio de fallback que /api/valores/vigente/)."""
    fecha = fecha or date.today()
    qs = Valor.objects.filter(id_carrera_id=carrera_id, id_concepto_id=concepto_id)
    valor = qs.filter(fecha_inicio__lte=fecha).order_by("-fecha_inicio", "-id_valor").first() \
        or qs.order_by("fecha_inicio", "id_valor").first()
    return _dec(valor.importe) if valor else Decimal("0")


# ---------------------------------------------------------------------------
# Cuotas adeudadas
# ---------------------------------------------------------------------------

def cuotas_adeudadas(alumno_id, carrera_id):
    """Cuotas con deuda (pendiente/vencida/parcial) de una cursada, de la
    más vieja a la más nueva. Es el orden en que se tienen que pagar."""
    cuotas = list(
        Cuota.objects
        .filter(alumno_id=alumno_id, carrera_id=carrera_id, estado_id__in=ESTADOS_DEUDA)
        .select_related("mes")
    )
    cuotas.sort(key=lambda c: clave_orden(c.anio, c.mes_id))
    return cuotas


def importe_adeudado(cuota):
    """Lo que falta pagar de una cuota. Si la cuota se generó en $0 (carrera
    sin precio al momento de generarla) se toma el valor vigente de su mes."""
    importe = _dec(cuota.importe)
    if importe <= 0:
        importe = valor_vigente(cuota.carrera_id, concepto_de_mes(cuota.mes_id),
                                fecha_referencia(cuota.anio, cuota.mes_id))
    return max(importe - _dec(cuota.importe_pagado), Decimal("0")), importe


# ---------------------------------------------------------------------------
# Cotizar (sin guardar nada) — la usa el modal antes de confirmar
# ---------------------------------------------------------------------------

def cotizar(alumno_id, carrera_id, seleccion, con_recargo=False, hoy=None):
    """
    seleccion: lista de {"mes": id_mes, "anio": año} elegidos en pantalla.
    Valida el orden consecutivo (tienen que ser las N cuotas adeudadas más
    viejas) y devuelve el detalle de importes. Lanza ErrorCobro si no es válido.
    """
    hoy = hoy or date.today()

    if not CarreraCursada.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id).exists():
        raise ErrorCobro("El alumno no cursa esa carrera.")
    if not seleccion:
        raise ErrorCobro("Seleccioná al menos una cuota.")

    pedidas = set()
    for item in seleccion:
        try:
            clave = (int(item["anio"]), int(item["mes"]))
        except (KeyError, TypeError, ValueError):
            raise ErrorCobro("Cada cuota debe indicar mes y año.")
        if clave[1] not in MESES_VALIDOS:
            raise ErrorCobro(f"Mes inválido: {clave[1]}.")
        if clave in pedidas:
            raise ErrorCobro("Hay una cuota repetida en la selección.")
        pedidas.add(clave)

    adeudadas = cuotas_adeudadas(alumno_id, carrera_id)
    primeras = adeudadas[:len(pedidas)]
    if len(primeras) < len(pedidas) or {(c.anio, c.mes_id) for c in primeras} != pedidas:
        raise ErrorCobro(
            "Las cuotas se pagan en orden: primero la más vieja adeudada "
            "(incluido el saldo de una cuota pagada en parte)."
        )

    recargo_vigente = valor_vigente(carrera_id, CONCEPTO_RECARGO, hoy)
    recargo_unitario = recargo_vigente if con_recargo else Decimal("0")

    items = []
    for c in primeras:
        if c.mes_id != MES_INSCRIPCION and (c.anio, c.mes_id) > (hoy.year, hoy.month):
            raise ErrorCobro(f"No se pueden pagar meses futuros ({nombre_mes(c.mes_id, c.mes.descripcion)} {c.anio}).")
        saldo, total_cuota = importe_adeudado(c)
        if saldo <= 0:
            raise ErrorCobro(
                f"{nombre_mes(c.mes_id, c.mes.descripcion)} {c.anio}: la carrera no tiene precio "
                "cargado para ese período. Cargalo desde Carreras → Editar."
            )
        atrasada = esta_vencida(c.anio, c.mes_id, hoy)
        recargo = recargo_unitario if (con_recargo and atrasada) else Decimal("0")
        items.append({
            "cuota": c,
            "mes": c.mes_id,
            "anio": c.anio,
            "descripcion": nombre_mes(c.mes_id, c.mes.descripcion),
            "importe_cuota": total_cuota,
            "ya_pagado": _dec(c.importe_pagado),
            "saldo": saldo,
            "atrasada": atrasada,
            "recargo": recargo,
        })

    total_cuotas = sum((i["saldo"] for i in items), Decimal("0"))
    total_recargos = sum((i["recargo"] for i in items), Decimal("0"))
    return {
        "items": items,
        "total_cuotas": total_cuotas,
        "total_recargos": total_recargos,
        "total": total_cuotas + total_recargos,
        "recargo_vigente": recargo_vigente,
        "hay_atrasadas": any(i["atrasada"] for i in items),
    }


def cotizacion_a_json(cot):
    return {
        "items": [{
            "mes": i["mes"], "anio": i["anio"], "descripcion": i["descripcion"],
            "importe_cuota": float(i["importe_cuota"]), "ya_pagado": float(i["ya_pagado"]),
            "saldo": float(i["saldo"]), "atrasada": i["atrasada"], "recargo": float(i["recargo"]),
        } for i in cot["items"]],
        "total_cuotas": float(cot["total_cuotas"]),
        "total_recargos": float(cot["total_recargos"]),
        "total": float(cot["total"]),
        "recargo_vigente": float(cot["recargo_vigente"]),
        "hay_atrasadas": cot["hay_atrasadas"],
    }


# ---------------------------------------------------------------------------
# Registrar pago
# ---------------------------------------------------------------------------

def _fecha_pago(fecha_str, ahora):
    """Fecha del pago: hoy (con la hora actual) o un día anterior elegido."""
    if not fecha_str:
        return ahora
    try:
        fecha = date.fromisoformat(str(fecha_str))
    except ValueError:
        raise ErrorCobro("Fecha de pago inválida.")
    hoy = timezone.localdate()
    if fecha > hoy:
        raise ErrorCobro("La fecha de pago no puede ser futura.")
    if fecha == hoy:
        return ahora
    return timezone.make_aware(datetime.combine(fecha, time(12, 0)))


@transaction.atomic
def registrar_pago(*, alumno, carrera_id, metodo, seleccion, con_recargo=False,
                   importe=None, fecha_pago=None, nro_comprobante=None,
                   observacion=None, usuario_nombre=None):
    """
    Registra un cobro. Si `importe` es menor al total, se reparte de la cuota
    más vieja a la más nueva: las que se cubren quedan Pagadas, la última que
    alcance queda Parcial (con saldo) y las siguientes NO entran en el pago.
    Los recargos se cobran completos (el importe tiene que cubrirlos).
    """
    cot = cotizar(alumno.id_alumno, carrera_id, seleccion, con_recargo)

    total = cot["total"]
    if importe in (None, ""):
        importe = total
    try:
        importe = _dec(importe)
    except Exception:
        raise ErrorCobro("Importe inválido.")
    if importe <= 0:
        raise ErrorCobro("El importe tiene que ser mayor a $0.")
    if importe > total:
        raise ErrorCobro(f"El importe no puede superar el total adeudado seleccionado (${total:,.2f}).")

    disponible = importe - cot["total_recargos"]
    if disponible < 0:
        raise ErrorCobro("El importe no alcanza a cubrir los recargos.")

    # Reparto de la cuota más vieja a la más nueva
    aplicaciones = []
    for item in cot["items"]:
        if disponible <= 0:
            break
        aplicado = min(item["saldo"], disponible)
        disponible -= aplicado
        aplicaciones.append((item, aplicado))
    if not aplicaciones:
        raise ErrorCobro("El importe no alcanza para ninguna cuota.")

    # Los recargos solo de las cuotas que efectivamente entran en el pago
    recargos = sum((it["recargo"] for it, _ in aplicaciones), Decimal("0"))
    importe_total = sum((a for _, a in aplicaciones), Decimal("0")) + recargos

    ahora = timezone.now()
    pago = Pago.objects.create(
        id_alumno=alumno,
        id_metodo_pago=metodo,
        fecha_pago=_fecha_pago(fecha_pago, ahora),
        importe_total=importe_total,
        nro_comprobante=(nro_comprobante or "").strip() or None,
        observacion=(observacion or "").strip() or None,
        registrado_por=usuario_nombre,
    )

    for item, aplicado in aplicaciones:
        c = item["cuota"]
        PagoDetalle.objects.create(
            pago=pago, carrera_id=carrera_id, mes_id=c.mes_id, anio_pago=c.anio,
            id_concepto_id=concepto_de_mes(c.mes_id), importe=aplicado,
        )
        if item["recargo"] > 0:
            PagoDetalle.objects.create(
                pago=pago, carrera_id=carrera_id, mes_id=c.mes_id, anio_pago=c.anio,
                id_concepto_id=CONCEPTO_RECARGO, importe=item["recargo"],
            )
        if _dec(c.importe) <= 0:
            c.importe = item["importe_cuota"]   # la cuota se había generado en $0
        c.importe_pagado = _dec(c.importe_pagado) + aplicado
        c.estado_id = ESTADO_PAGADA if c.importe_pagado >= _dec(c.importe) else ESTADO_PARCIAL
        c.save(update_fields=["importe", "importe_pagado", "estado"])

    parcial = any(a < it["saldo"] for it, a in aplicaciones)
    excluidas = len(cot["items"]) - len(aplicaciones)
    return pago, {"parcial": parcial, "cuotas_no_incluidas": excluidas}


# ---------------------------------------------------------------------------
# Anular pago
# ---------------------------------------------------------------------------

def _estado_sin_pago(cuota, hoy):
    if cuota.importe_pagado > 0:
        return ESTADO_PARCIAL
    return ESTADO_VENCIDA if esta_vencida(cuota.anio, cuota.mes_id, hoy) else ESTADO_PENDIENTE


@transaction.atomic
def anular_pago(pago, motivo, usuario_nombre=None):
    """Anula un pago (no lo borra): revierte lo aplicado a cada cuota y deja
    constancia de motivo, usuario y fecha. Los recargos no afectan cuotas."""
    if pago.anulado:
        raise ErrorCobro("El pago ya está anulado.")
    motivo = (motivo or "").strip()
    if len(motivo) < 3:
        raise ErrorCobro("Indicá el motivo de la anulación.")

    hoy = timezone.localdate()
    for det in PagoDetalle.todos.filter(pago=pago).exclude(id_concepto_id=CONCEPTO_RECARGO):
        cuota = Cuota.objects.filter(
            alumno_id=pago.id_alumno_id, carrera_id=det.carrera_id,
            mes_id=det.mes_id, anio=det.anio_pago,
        ).first()
        if not cuota:
            continue
        cuota.importe_pagado = max(_dec(cuota.importe_pagado) - _dec(det.importe), Decimal("0"))
        cuota.estado_id = _estado_sin_pago(cuota, hoy)
        cuota.save(update_fields=["importe_pagado", "estado"])

    pago.anulado = True
    pago.motivo_anulacion = motivo
    pago.fecha_anulacion = timezone.now()
    pago.anulado_por = usuario_nombre
    pago.save(update_fields=["anulado", "motivo_anulacion", "fecha_anulacion", "anulado_por"])
    return pago


# ---------------------------------------------------------------------------
# Generación mensual de cuotas y vencimientos
# ---------------------------------------------------------------------------

def generar_cuotas_mes(anio=None, mes=None):
    """
    Genera las cuotas del mes para todas las cursadas activas. Idempotente
    (get_or_create). Solo meses del ciclo (Marzo-Diciembre).
    """
    hoy = date.today()
    anio = anio or hoy.year
    mes = mes or hoy.month

    if mes not in MESES_CUOTA:
        return {"generadas": 0, "motivo": f"{nombre_mes(mes, MesPago.objects.filter(id_mes=mes).values_list('descripcion', flat=True).first())} no es un mes del ciclo lectivo (Marzo a Diciembre)."}

    mes_obj = MesPago.objects.filter(id_mes=mes).first()
    if not mes_obj:
        return {"generadas": 0, "motivo": f"Mes con id={mes} no está configurado en MesPago."}

    # Solo importa el estado de la CURSADA: una carrera dada de baja no admite
    # alumnos nuevos, pero los que ya la cursan siguen generando cuotas (lo que
    # promete el modal de baja de Carreras) salvo que se los inactive también.
    cursadas = CarreraCursada.objects.filter(
        id_estado_id=ID_ESTADO_CURSADA_ACTIVA,
    ).select_related("alumno", "carrera")

    precios = {}
    generadas = 0
    for cc in cursadas:
        if cc.carrera_id not in precios:
            precios[cc.carrera_id] = valor_vigente(cc.carrera_id, concepto_de_mes(mes), date(anio, mes, 1))
        _, creada = Cuota.objects.get_or_create(
            alumno=cc.alumno, carrera=cc.carrera, mes=mes_obj, anio=anio,
            defaults={"estado_id": ESTADO_PENDIENTE, "importe": precios[cc.carrera_id]},
        )
        if creada:
            generadas += 1

    return {"generadas": generadas}


def marcar_vencidas(hoy=None):
    """Pasa a 'Vencida' las cuotas Pendientes cuyo vencimiento (día 10 de su
    mes) ya pasó. Las Parciales conservan su estado (ya muestran el saldo)."""
    hoy = hoy or date.today()
    marcadas = 0
    for c in Cuota.objects.filter(estado_id=ESTADO_PENDIENTE).exclude(mes_id=MES_INSCRIPCION).only("anio", "mes"):
        if esta_vencida(c.anio, c.mes_id, hoy):
            Cuota.objects.filter(pk=c.pk).update(estado_id=ESTADO_VENCIDA)
            marcadas += 1
    return marcadas


def tarea_diaria(hoy=None):
    """Lo que corre una vez por día el hilo de ctacte.apps: genera las cuotas
    del mes (si es del ciclo) y marca las vencidas."""
    hoy = hoy or date.today()
    resultado = {"generadas": 0, "vencidas": 0}
    if hoy.month in MESES_CUOTA:
        resultado["generadas"] = generar_cuotas_mes(hoy.year, hoy.month).get("generadas", 0)
    resultado["vencidas"] = marcar_vencidas(hoy)
    return resultado
