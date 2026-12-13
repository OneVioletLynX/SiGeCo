from calendar import monthrange
from datetime import datetime, date, timedelta
from django.db.models import Sum, Count, Avg, F, Min
from django.utils import timezone
from alumnos.models import Alumno
from carreras.models import CarreraCursada, Carrera
from carreras import estados
from ctacte.constantes import CONCEPTO_CUOTA, CONCEPTO_RECARGO, ESTADOS_DEUDA, ESTADO_PAGADA, nombre_mes
from ctacte.constantes import fecha_vencimiento as vencimiento_de
from ctacte.models import Cuota, Pago, PagoDetalle
from ctacte.services import importe_texto, q_sin_historica, q_vencidas
from valores.models import Valor

MES_INICIO_CICLO = 3  # Marzo: primer mes de cuota del ciclo lectivo
MESES_CORTOS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def _porcentaje(valor):
    """99,59 % — formato de porcentajes del sistema."""
    return f"{valor:.2f}".replace(".", ",") + " %"


def _rango_del_mes(anio, mes):
    """
    (inicio, fin_exclusivo) como datetimes aware en la zona local, para filtrar
    con `fecha_pago__gte`/`__lt`. Los lookups `__month`/`__date` con USE_TZ
    dependen de las tablas de zona horaria de MySQL (REP-06), que no están
    cargadas: no se usan en el módulo.
    """
    _, ultimo_dia = monthrange(anio, mes)
    inicio = timezone.make_aware(datetime(anio, mes, 1))
    fin = timezone.make_aware(datetime(anio, mes, ultimo_dia)) + timedelta(days=1)
    return inicio, fin


def _rango_de_fechas(fecha_desde, fecha_hasta):
    """Igual que _rango_del_mes pero para un rango arbitrario de fechas (date)."""
    inicio = timezone.make_aware(datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + timedelta(days=1)
    return inicio, fin


def hoy_local():
    """Fecha de hoy en la zona local (REP-07). Los tests la reemplazan."""
    return timezone.localdate()


def _fecha_local(valor):
    """Fecha (date) en la zona local de un datetime guardado en UTC (REP-07)."""
    if isinstance(valor, datetime):
        return timezone.localtime(valor).date() if timezone.is_aware(valor) else valor.date()
    return valor


def _cuotas_vencidas_del_ciclo(anio, mes_hasta):
    """Cuántos meses de cuota ya vencieron este año (ciclo Marzo-Diciembre)."""
    if mes_hasta < MES_INICIO_CICLO:
        return 0
    return min(mes_hasta, 12) - MES_INICIO_CICLO + 1


def _variacion_pct(actual, anterior):
    """% de variación de `actual` respecto a `anterior`. None si no hay base de comparación."""
    if not anterior:
        return None
    return round((float(actual) - float(anterior)) / float(anterior) * 100, 1)


def _cuotas_en_mora(hoy=None, carrera_id=None):
    """Cuotas reales con saldo cuyo vencimiento ya pasó: la misma regla que usa
    Cobros en la pantalla de Deudores (con "solo vencidas")."""
    cuotas = Cuota.objects.filter(q_vencidas(hoy), q_sin_historica(), estado_id__in=ESTADOS_DEUDA)
    if carrera_id:
        cuotas = cuotas.filter(carrera_id=carrera_id)
    return cuotas


def valores_cuota_vigentes(hasta=None):
    """{id_carrera: importe de la cuota vigente} en una sola consulta (antes era una por carrera)."""
    qs = Valor.objects.filter(id_concepto_id=CONCEPTO_CUOTA)
    if hasta:
        qs = qs.filter(fecha_inicio__lte=hasta)
    vigentes = {}
    for carrera_id, importe in qs.order_by('id_carrera_id', '-fecha_inicio', '-id_valor').values_list('id_carrera_id', 'importe'):
        vigentes.setdefault(carrera_id, float(importe or 0))
    return vigentes


_SALDO = F('importe') - F('importe_pagado')


#=====================================================
#                       KPIS
#=====================================================
def get_kpis_cont():
    """Indicadores del año en curso. No dependen de los filtros de la pestaña:
    la pantalla los agrupa aparte, con el título "Este año"."""
    hoy = hoy_local()
    mes_actual = hoy.month
    anio_actual = hoy.year

    # Ingresos del mes (+ comparación interanual: mismo mes, año anterior)
    inicio_mes, fin_mes = _rango_del_mes(anio_actual, mes_actual)
    ingresos_mes = Pago.objects.filter(fecha_pago__gte=inicio_mes, fecha_pago__lt=fin_mes).aggregate(total=Sum('importe_total'))['total'] or 0

    inicio_mes_ant, fin_mes_ant = _rango_del_mes(anio_actual - 1, mes_actual)
    ingresos_mes_anio_anterior = Pago.objects.filter(fecha_pago__gte=inicio_mes_ant, fecha_pago__lt=fin_mes_ant).aggregate(total=Sum('importe_total'))['total'] or 0

    # Ingresos del año (+ comparación interanual: año anterior completo)
    ingresos_anio = Pago.objects.filter(fecha_pago__year=anio_actual).aggregate(total=Sum('importe_total'))['total'] or 0
    ingresos_anio_anterior = Pago.objects.filter(fecha_pago__year=anio_actual - 1).aggregate(total=Sum('importe_total'))['total'] or 0

    # Sobre las cuotas reales: de las cuotas de este año que ya vencieron,
    # cuántas están pagadas por completo y cuántas siguen con saldo.
    vencidas_del_anio = Cuota.objects.filter(q_vencidas(hoy), anio=anio_actual)
    total_cuotas_esperadas = vencidas_del_anio.count()
    cuotas_cobradas = vencidas_del_anio.filter(estado_id=ESTADO_PAGADA).count()
    cuotas_pendientes = total_cuotas_esperadas - cuotas_cobradas
    tasa_morosidad = (cuotas_pendientes / total_cuotas_esperadas * 100) if total_cuotas_esperadas else 0

    # Alumnos con alguna carrera activa sin ninguna cuota vencida con saldo
    alumnos_activos = Alumno.objects.filter(carreras_cursadas__id_estado_id=estados.ACTIVO).distinct()
    cant_alumnos = alumnos_activos.count()
    activos_en_mora = alumnos_activos.filter(pk__in=_cuotas_en_mora(hoy).values('alumno_id')).count()
    alumnos_al_dia = cant_alumnos - activos_en_mora
    porcentaje_alumnos_al_dia = (alumnos_al_dia / cant_alumnos * 100) if cant_alumnos else 0

    # Promedio de los cobros de este año (el histórico mezclaba pesos de 2007)
    ticket_promedio = Pago.objects.filter(fecha_pago__year=anio_actual).aggregate(prom=Avg('importe_total'))['prom'] or 0

    return {
        "kpis": {
            "ingresos_mes": importe_texto(ingresos_mes),
            "ingresos_mes_variacion": _variacion_pct(ingresos_mes, ingresos_mes_anio_anterior),
            "ingresos_anio": importe_texto(ingresos_anio),
            "ingresos_anio_variacion": _variacion_pct(ingresos_anio, ingresos_anio_anterior),
            "cuotas_cobradas": cuotas_cobradas,
            "cuotas_estimadas_anio": total_cuotas_esperadas,
            "tasa_morosidad": _porcentaje(tasa_morosidad),
            "alumnos_al_dia": _porcentaje(porcentaje_alumnos_al_dia),
            "ticket_promedio": importe_texto(ticket_promedio),
        }
    }


#=====================================================
#                       CHARTS
#=====================================================
def _meses_del_rango(fecha_desde, fecha_hasta):
    meses = []
    cursor = date(fecha_desde.year, fecha_desde.month, 1)
    fin = date(fecha_hasta.year, fecha_hasta.month, 1)
    while cursor <= fin:
        meses.append((cursor.year, cursor.month))
        cursor = date(cursor.year + (cursor.month == 12), (cursor.month % 12) + 1, 1)
    return meses


def get_charts_cont(fecha_desde=None, fecha_hasta=None, carrera_id=None):
    """
    Gráficos de la pestaña Contabilidad. Los filtros (período y carrera) se
    aplican a todos (REP-41): ingresos, medios de pago, deuda, morosos y demora.
    Sin período: desde marzo del año en curso hasta hoy. La deuda y los morosos
    son siempre "a hoy" (lo vencido con saldo); el período no los cambia.
    """
    hoy = hoy_local()
    anio_actual = hoy.year
    if not (fecha_desde and fecha_hasta):
        fecha_desde = date(anio_actual, min(MES_INICIO_CICLO, hoy.month), 1)
        fecha_hasta = hoy
    meses_rango = _meses_del_rango(fecha_desde, fecha_hasta)
    inicio, fin = _rango_de_fechas(fecha_desde, fecha_hasta)
    etiquetas = [MESES_CORTOS[m - 1] if a == anio_actual else f"{MESES_CORTOS[m - 1]} {a}" for a, m in meses_rango]
    indice_mes = {am: i for i, am in enumerate(meses_rango)}

    # --- Ingresos por mes: una consulta, se agrupa en Python por mes local ---
    ingresos = [0.0] * len(meses_rango)
    if carrera_id:
        filas = PagoDetalle.objects.filter(pago__fecha_pago__gte=inicio, pago__fecha_pago__lt=fin, carrera_id=carrera_id) \
            .values_list('pago__fecha_pago', 'importe')
    else:
        filas = Pago.objects.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin).values_list('fecha_pago', 'importe_total')
    for fecha_pago, importe in filas:
        f = _fecha_local(fecha_pago)
        i = indice_mes.get((f.year, f.month))
        if i is not None:
            ingresos[i] += float(importe or 0)
    ingresos = [round(v, 2) for v in ingresos]

    # --- Medios de pago del período (una consulta) ---
    pagos = Pago.objects.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin)
    if carrera_id:
        pagos = pagos.filter(detalles__carrera_id=carrera_id).distinct()
    medios = [
        {"value": fila['cantidad'], "name": fila['id_metodo_pago__descripcion'] or 'No especificado'}
        for fila in pagos.values('id_metodo_pago__descripcion').annotate(cantidad=Count('id_pago', distinct=True)).order_by('-cantidad')
    ]

    # --- Deuda por carrera, morosos y proyección ---
    cuotas_a_pagar_este_anio = _cuotas_vencidas_del_ciclo(anio_actual, hoy.month)
    cuotas_restantes_ciclo = max((12 - MES_INICIO_CICLO + 1) - cuotas_a_pagar_este_anio, 0)
    carreras = list(Carrera.objects.filter(pk=carrera_id) if carrera_id else Carrera.objects.order_by('descripcion'))
    en_mora = _cuotas_en_mora(hoy, carrera_id)

    mora_por_carrera = {
        fila['carrera_id']: fila
        for fila in en_mora.values('carrera_id').annotate(deuda=Sum(_SALDO), alumnos=Count('alumno_id', distinct=True))
    }
    activos_por_carrera = dict(
        CarreraCursada.objects.filter(id_estado_id=estados.ACTIVO).values('carrera_id')
        .annotate(cant=Count('alumno_id', distinct=True)).values_list('carrera_id', 'cant')
    )
    valor_cuota = valores_cuota_vigentes()

    nombres_carreras, deuda_data = [], []
    proyeccion_ingresos = 0
    for carrera in carreras:
        mora = mora_por_carrera.get(carrera.pk)
        # Solo las carreras con deuda: las demás ocupaban el gráfico con barras en cero
        if mora and mora['alumnos']:
            nombres_carreras.append(carrera.descripcion)
            deuda_data.append(round(float(mora['deuda'] or 0) / mora['alumnos'], 2))
        proyeccion_ingresos += activos_por_carrera.get(carrera.pk, 0) * valor_cuota.get(carrera.pk, 0) * cuotas_restantes_ciclo

    # Top morosos: una fila por alumno y carrera, con cuántas cuotas debe y desde cuándo
    filas_morosos = list(
        en_mora.values('alumno_id', 'alumno__nombre', 'alumno__apellido', 'carrera_id', 'carrera__descripcion')
        .annotate(deuda=Sum(_SALDO), cuotas=Count('id_cuota'))
        .order_by('-deuda', 'alumno__apellido', 'alumno__nombre')[:15]
    )
    # La primera cuota adeudada de cada uno, en una sola consulta
    primera = {}
    for alumno_id, carrera, anio, mes_id, mes_desc in (
        en_mora.filter(alumno_id__in=[f['alumno_id'] for f in filas_morosos])
        .order_by('anio', 'mes_id').values_list('alumno_id', 'carrera_id', 'anio', 'mes_id', 'mes__descripcion')
    ):
        primera.setdefault((alumno_id, carrera), f"{nombre_mes(mes_id, mes_desc)} {anio}")
    top_morosos = [{
        "id_alumno": fila['alumno_id'],
        "alumno": f"{fila['alumno__apellido']}, {fila['alumno__nombre']}",
        "carrera": fila['carrera__descripcion'],
        "cuotas": fila['cuotas'],
        "desde": primera.get((fila['alumno_id'], fila['carrera_id']), ""),
        "deuda": float(fila['deuda'] or 0),
    } for fila in filas_morosos]

    # --- Demora promedio en pagar (días después del vencimiento), por mes del pago ---
    # Excluye la inscripción (mes 13: no tiene un vencimiento comparable) y el
    # recargo (es un renglón aparte de la misma cuota).
    detalles = PagoDetalle.objects.filter(
        pago__fecha_pago__gte=inicio, pago__fecha_pago__lt=fin, mes__id_mes__lte=12,
    ).exclude(id_concepto_id=CONCEPTO_RECARGO)
    if carrera_id:
        detalles = detalles.filter(carrera_id=carrera_id)
    dias = [0] * len(meses_rango)
    cantidad = [0] * len(meses_rango)
    for fecha_pago, anio_cuota, mes_cuota in detalles.values_list('pago__fecha_pago', 'anio_pago', 'mes_id'):
        if not fecha_pago:
            continue
        f = _fecha_local(fecha_pago)
        i = indice_mes.get((f.year, f.month))
        if i is None:
            continue
        dias[i] += max((f - vencimiento_de(anio_cuota, mes_cuota)).days, 0)
        cantidad[i] += 1
    demora = [round(d / c, 1) if c else 0 for d, c in zip(dias, cantidad)]

    return {
        "meses_ingresos": etiquetas,
        "ingresos_mensuales": ingresos,
        "medios_pago": medios,
        "carreras": nombres_carreras,
        "deuda_promedio": deuda_data,
        "meses_demora": etiquetas,
        "demora_mensual": demora,
        "top_morosos": top_morosos,
        "proyeccion_ingresos": importe_texto(proyeccion_ingresos),
        "cuotas_restantes_ciclo": cuotas_restantes_ciclo,
        "periodo": {"desde": fecha_desde.isoformat(), "hasta": fecha_hasta.isoformat()},
    }


def get_lista_carreras():
    """Para poblar el filtro de carrera del tab Contabilidad."""
    return list(Carrera.objects.order_by('descripcion').values('id_carrera', 'descripcion'))
