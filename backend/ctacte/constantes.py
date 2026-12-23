"""
Constantes de la cuenta corriente — ÚNICA fuente de verdad.

Catálogo real de `ctacte_mespago` (el que usan los 26.248 pagos históricos):
    1 = Enero … 12 = Diciembre   (meses calendario, id_mes == número de mes)
    13 = Inscripcion
Antes el código asumía otra numeración (1 = Inscripción, 2 = Marzo … 11 =
Diciembre), lo que impedía cobrar Diciembre y guardaba las inscripciones
nuevas como "Enero" (ver sigeco.md, análisis Cobros + Carreras 2026-09-29).
"""
import time
from datetime import date, timedelta

# ---- Meses ----
MES_INSCRIPCION = 13
# Ciclo lectivo que se cobra: por defecto Marzo a Diciembre, configurable
# (ParametrosCobro; usar meses_cuota()). Los meses fuera del ciclo existen en
# los datos históricos (se muestran y se pueden cobrar si quedaron impagos),
# pero no se generan cuotas nuevas para ellos.
MESES_CUOTA = tuple(range(3, 13))     # valor por defecto; usar meses_cuota()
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
DIA_VENCIMIENTO = 10        # valor por defecto; usar dia_vencimiento()
DIA_VENCIMIENTO_MAXIMO = 28  # para que exista en todos los meses

# ---- Límites para quien cobra (el rol ADMIN no los tiene) ----
# Cuántos días hacia atrás se puede fechar un pago, y hasta cuántos días
# después de registrado se puede anular. Evita que se alteren meses cerrados.
DIAS_FECHA_ATRAS = 30
DIAS_ANULACION = 30

# ---- Claves de ctacte.Numerador / ctacte.EstadoTarea ----
NUMERADOR_RECIBO = "recibo"
TAREA_CUOTAS = "cuotas_diarias"


# ---- Parámetros configurables (ctacte.ParametrosCobro) ----
_POR_DEFECTO = {
    "dia_vencimiento": DIA_VENCIMIENTO,
    "mes_inicio_ciclo": MESES_CUOTA[0],
    "mes_fin_ciclo": MESES_CUOTA[-1],
    "anio_deuda_historica": 2012,
}
_cache = {"valores": None, "leido": 0.0}
_DURACION_CACHE = 60     # segundos: se leen a cada rato en bucles de cuotas


def invalidar_parametros():
    _cache["valores"] = None


def parametros():
    """Parámetros de cobro vigentes (dict). Si la tabla no se puede leer
    (base sin migrar), los valores por defecto."""
    if _cache["valores"] is not None and time.monotonic() - _cache["leido"] < _DURACION_CACHE:
        return _cache["valores"]
    valores = dict(_POR_DEFECTO)
    try:
        from django.apps import apps
        modelo = apps.get_model("ctacte", "ParametrosCobro")
        fila = modelo.objects.filter(pk=1).values(*_POR_DEFECTO.keys()).first()
        if fila:
            valores.update(fila)
    except Exception:
        pass
    _cache.update(valores=valores, leido=time.monotonic())
    return valores


def dia_vencimiento():
    return parametros()["dia_vencimiento"]


def meses_cuota():
    p = parametros()
    return tuple(range(p["mes_inicio_ciclo"], p["mes_fin_ciclo"] + 1))


def anio_deuda_historica():
    return parametros()["anio_deuda_historica"]


_NOMBRES_MES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def texto_ciclo():
    """'de marzo a diciembre' (para mostrar)."""
    p = parametros()
    return f"de {_NOMBRES_MES[p['mes_inicio_ciclo'] - 1]} a {_NOMBRES_MES[p['mes_fin_ciclo'] - 1]}"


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
    """Vencimiento de la cuota: el día configurado de su mes (10 por
    defecto); si cae sábado o domingo, pasa al lunes. La inscripción no
    vence."""
    if int(id_mes) == MES_INSCRIPCION:
        return None
    venc = date(int(anio), int(id_mes), dia_vencimiento())
    if venc.weekday() >= 5:
        venc += timedelta(days=7 - venc.weekday())
    return venc


def proximo_vencimiento(hoy):
    """Vencimiento del próximo mes del ciclo, después del mes en curso (en
    diciembre, el del primer mes del ciclo siguiente)."""
    ciclo = meses_cuota()
    siguiente = next((m for m in ciclo if m > hoy.month), None)
    return fecha_vencimiento(hoy.year, siguiente) if siguiente else fecha_vencimiento(hoy.year + 1, ciclo[0])


def esta_vencida(anio, id_mes, hoy=None):
    venc = fecha_vencimiento(anio, id_mes)
    return bool(venc and (hoy or date.today()) > venc)


def vencimiento_de(cuota):
    """Vencimiento de una cuota ya generada: el propio si lo tiene (primera
    cuota de quien se inscribió pasado el vencimiento) o el de su mes."""
    propio = getattr(cuota, "vencimiento", None)
    return propio or fecha_vencimiento(cuota.anio, cuota.mes_id)


def cuota_vencida(cuota, hoy=None):
    venc = vencimiento_de(cuota)
    return bool(venc and (hoy or date.today()) > venc)


def vencimiento_primera_cuota(anio, id_mes, inscripcion):
    """Decisión del 2026-12-11: si la inscripción es posterior al vencimiento
    de su mes, esa cuota vence el mismo día del mes siguiente (con el corrimiento
    al lunes). Devuelve None cuando corresponde el vencimiento normal."""
    venc = fecha_vencimiento(anio, id_mes)
    if not venc or not inscripcion or inscripcion <= venc:
        return None
    anio_sig, mes_sig = (int(anio) + 1, 1) if int(id_mes) == 12 else (int(anio), int(id_mes) + 1)
    return fecha_vencimiento(anio_sig, mes_sig)


def concepto_de_mes(id_mes):
    return CONCEPTO_INSCRIPCION if id_mes == MES_INSCRIPCION else CONCEPTO_CUOTA


def nombre_mes(id_mes, descripcion_db=None):
    if id_mes == MES_INSCRIPCION:
        return "Inscripción"
    return descripcion_db or str(id_mes)
