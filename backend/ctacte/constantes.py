"""
Constantes de la cuenta corriente — ÚNICA fuente de verdad.

Catálogo real de `ctacte_mespago` (el que usan los 26.248 pagos históricos):
    1 = Enero … 12 = Diciembre   (meses calendario, id_mes == número de mes)
    13 = Inscripcion
Antes el código asumía otra numeración (1 = Inscripción, 2 = Marzo … 11 =
Diciembre), lo que impedía cobrar Diciembre y guardaba las inscripciones
nuevas como "Enero" (ver sigeco.md, análisis Cobros + Carreras 2026-09-29).
"""
from datetime import date

# ---- Meses ----
MES_INSCRIPCION = 13
# Ciclo lectivo que se cobra: Marzo a Diciembre. Enero/Febrero existen en los
# datos históricos (se muestran y se pueden cobrar si quedaron impagos), pero
# no se generan cuotas nuevas para esos meses.
MESES_CUOTA = tuple(range(3, 13))
MESES_VALIDOS = tuple(range(1, 14))

# ---- Estados de cuota (ctacte_estado_cuota) ----
ESTADO_PAGADA = 1
ESTADO_PENDIENTE = 2
ESTADO_VENCIDA = 3
ESTADO_PARCIAL = 4          # creado por la migración 0004
ESTADOS_DEUDA = (ESTADO_PENDIENTE, ESTADO_VENCIDA, ESTADO_PARCIAL)

# ---- Conceptos (valores_concepto) ----
CONCEPTO_CUOTA = 1
CONCEPTO_RECARGO = 2
CONCEPTO_INSCRIPCION = 4

# ---- Vencimiento ----
DIA_VENCIMIENTO = 10        # la cuota de cada mes vence el día 10


def orden_mes(id_mes):
    """Posición del mes dentro del año: la inscripción va antes que Enero."""
    return 0 if id_mes == MES_INSCRIPCION else id_mes


def clave_orden(anio, id_mes):
    """Clave para ordenar cuotas cronológicamente (año, posición del mes)."""
    return (int(anio), orden_mes(int(id_mes)))


def fecha_referencia(anio, id_mes):
    """Primer día del mes de la cuota (la inscripción toma el 1/1 del año)."""
    return date(int(anio), 1 if id_mes == MES_INSCRIPCION else int(id_mes), 1)


def fecha_vencimiento(anio, id_mes):
    """Vencimiento de la cuota: día 10 de su mes. La inscripción no vence."""
    if id_mes == MES_INSCRIPCION:
        return None
    return date(int(anio), int(id_mes), DIA_VENCIMIENTO)


def esta_vencida(anio, id_mes, hoy=None):
    venc = fecha_vencimiento(anio, id_mes)
    return bool(venc and (hoy or date.today()) > venc)


def concepto_de_mes(id_mes):
    return CONCEPTO_INSCRIPCION if id_mes == MES_INSCRIPCION else CONCEPTO_CUOTA


def nombre_mes(id_mes, descripcion_db=None):
    if id_mes == MES_INSCRIPCION:
        return "Inscripción"
    return descripcion_db or str(id_mes)
