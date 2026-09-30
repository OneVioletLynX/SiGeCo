from calendar import monthrange
from datetime import datetime, date, timedelta
from django.db.models import Sum, Count, Avg, Q
from django.utils import timezone
from alumnos.models import Alumno
from carreras.models import CarreraCursada, Estado, Carrera
from ctacte.models import Pago, PagoDetalle, MetodoPago
from valores.models import Valor

MES_INICIO_CICLO = 3  # Marzo: primer mes de cuota del ciclo lectivo


def _rango_del_mes(anio, mes):
    """
    Devuelve (inicio, fin_exclusivo) como datetimes aware en la zona local, para
    filtrar `fecha_pago__gte`/`__lt` en vez de `fecha_pago__month=...`. El lookup
    `__month` (y `__date`) con USE_TZ=True depende de las tablas de zona horaria
    de MySQL (mysql_tzinfo_to_sql), que no están cargadas en este entorno y hacen
    que `__month` no matchee nada (mismo bug ya encontrado y corregido en
    mensajes/ y en administrativo_service.py). `__year` no sufre esto porque
    Django lo optimiza a un rango de fechas en vez de un EXTRACT+CONVERT_TZ.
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


#=====================================================
#                       KPIS
#=====================================================
def get_kpis_cont():
    hoy = datetime.today()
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

    #===========================
    #    CUOTAS COBRADAS / MOROSIDAD
    #===========================
    cuotas_cobradas = PagoDetalle.objects.filter(pago__fecha_pago__year=anio_actual).count()

    # Alumnos con carrera activa
    estado_activo = Estado.objects.get(pk=1)
    alumnos_activos = Alumno.objects.filter(
        carreras_cursadas__id_estado=estado_activo
    ).distinct()
    cant_alumnos = alumnos_activos.count()

    # Solo cuentan los meses del ciclo que YA vencieron (no los que faltan del año) —
    # antes se usaba un total fijo de 10 cuotas/alumno para el año completo, lo que
    # inflaba artificialmente la "morosidad" contando meses futuros como si ya se
    # debieran. Ver estilos.md/sigeco.md.
    cuotas_vencidas_ciclo = _cuotas_vencidas_del_ciclo(anio_actual, mes_actual)
    total_cuotas_esperadas = cant_alumnos * cuotas_vencidas_ciclo
    cuotas_pendientes = max(total_cuotas_esperadas - cuotas_cobradas, 0)

    # Tasa de morosidad: % de las cuotas YA vencidas que siguen sin cobrarse
    tasa_morosidad = (cuotas_pendientes / total_cuotas_esperadas * 100) if total_cuotas_esperadas else 0

    # ===========================
    #     ALUMNOS AL DÍA
    # ===========================
    # Antes: una query por alumno activo (N+1) contando meses pagados distintos.
    # Ahora: un solo annotate/Count con filter, agregado sobre todo el queryset.
    meses_actuales = list(range(MES_INICIO_CICLO, mes_actual + 1))
    alumnos_que_pagaron = alumnos_activos.annotate(
        meses_pagados=Count(
            'pagos__detalles__mes',
            filter=Q(
                pagos__detalles__mes__id_mes__in=meses_actuales,
                pagos__fecha_pago__year=anio_actual,
            ),
            distinct=True,
        )
    ).filter(meses_pagados=len(meses_actuales)).count()

    porcentaje_alumnos_al_dia = (alumnos_que_pagaron / cant_alumnos * 100) if cant_alumnos else 0

    #===========================
    #    TICKET PROMEDIO DE COBRO
    #===========================
    # Promedio histórico (no solo del mes/año actual) para que siga siendo
    # informativo aunque no haya pagos cargados en el período vigente.
    ticket_promedio = Pago.objects.aggregate(prom=Avg('importe_total'))['prom'] or 0

    #===========================
    #    DATOS A PASAR
    #===========================
    data_kpis = {
        "kpis": {
            "ingresos_mes": f"${ingresos_mes:,.2f}",
            "ingresos_mes_variacion": _variacion_pct(ingresos_mes, ingresos_mes_anio_anterior),
            "ingresos_anio": f"${ingresos_anio:,.2f}",
            "ingresos_anio_variacion": _variacion_pct(ingresos_anio, ingresos_anio_anterior),
            "cuotas_cobradas": cuotas_cobradas,
            "cuotas_estimadas_anio": total_cuotas_esperadas,
            "tasa_morosidad": f"{tasa_morosidad:.2f}%",
            "alumnos_al_dia": f"{porcentaje_alumnos_al_dia:.2f}%",
            "ticket_promedio": f"${ticket_promedio:,.2f}",
        }
    }

    return data_kpis


#=====================================================
#                       CHARTS
#=====================================================

def get_charts_cont(fecha_desde=None, fecha_hasta=None, carrera_id=None):
    """
    Si se pasan fecha_desde/fecha_hasta (objetos date), "Ingresos Mensuales" y
    "Demora promedio en pagos" se recalculan mes a mes dentro de ese rango en vez
    del comportamiento por defecto (desde marzo del año actual hasta hoy).

    Si se pasa carrera_id, "Ingresos Mensuales" pasa a sumar solo los PagoDetalle
    de esa carrera (en vez del importe_total del Pago completo, que puede incluir
    varias carreras) y "Top morosos" / "Proyección" se acotan a esa carrera.
    """
    anio_actual = datetime.now().year
    mes_actual = datetime.now().month
    meses_nombres = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

    if fecha_desde and fecha_hasta:
        meses_rango = []
        cursor = date(fecha_desde.year, fecha_desde.month, 1)
        fin = date(fecha_hasta.year, fecha_hasta.month, 1)
        while cursor <= fin:
            meses_rango.append((cursor.year, cursor.month))
            cursor = date(cursor.year + (cursor.month == 12), (cursor.month % 12) + 1, 1)
    else:
        meses_rango = [(anio_actual, mes) for mes in range(MES_INICIO_CICLO, mes_actual + 1)]

    #===========================
    #     Ingresos mensuales
    #===========================
    ingresos_mensuales = []
    meses_ingresos = []

    for anio, mes in meses_rango:
        inicio, fin = _rango_del_mes(anio, mes)
        if carrera_id:
            total_mes = PagoDetalle.objects.filter(
                pago__fecha_pago__gte=inicio, pago__fecha_pago__lt=fin, carrera_id=carrera_id
            ).aggregate(total=Sum("importe"))["total"] or 0
        else:
            total_mes = Pago.objects.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin).aggregate(total=Sum("importe_total"))["total"] or 0
        ingresos_mensuales.append(float(total_mes))
        etiqueta = meses_nombres[mes - 1]
        meses_ingresos.append(etiqueta if anio == anio_actual else f"{etiqueta} {anio}")

    #===========================
    #     Medios de pago
    #===========================
    medios = MetodoPago.objects.all()
    medios_data = []

    for medio in medios:
        cantidad = Pago.objects.filter(id_metodo_pago=medio).count()
        medios_data.append({"value": cantidad, "name": medio.descripcion})

    #===========================
    #     Deuda por carrera + Top morosos + Proyección
    #===========================
    # Antes: una query de PagoDetalle por CADA alumno de CADA carrera (N+1 real,
    # cientos de queries con la base actual). Ahora: una sola query agregada por
    # carrera (agrupada por alumno), el resto se resuelve en Python con el dict.
    deuda_data = []
    nombres_carreras = []
    cuotas_a_pagar_este_anio = _cuotas_vencidas_del_ciclo(anio_actual, mes_actual)
    cuotas_restantes_ciclo = max((12 - MES_INICIO_CICLO + 1) - cuotas_a_pagar_este_anio, 0)

    top_morosos = []
    proyeccion_ingresos = 0

    carreras_qs = Carrera.objects.filter(pk=carrera_id) if carrera_id else Carrera.objects.all()

    for carrera in carreras_qs:
        nombres_carreras.append(carrera.descripcion)
        valor_cuota_obj = Valor.objects.filter(id_carrera=carrera, id_concepto_id=1)  # solo "Importe cuota" (antes tomaba el último valor de cualquier concepto: recargo, inscripción…)
        valor_cuota_obj = valor_cuota_obj.order_by("-fecha_inicio", "-id_valor").first()
        valor_cuota = valor_cuota_obj.importe if valor_cuota_obj else 0

        alumnos_en_carrera = list(
            CarreraCursada.objects.filter(carrera=carrera, id_estado__pk=1)
            .select_related('alumno').values_list('alumno_id', 'alumno__nombre', 'alumno__apellido')
        )

        deuda_total_carrera = 0
        cant_alumnos_con_deuda = 0

        if cuotas_a_pagar_este_anio > 0 and alumnos_en_carrera:
            alumno_ids = [a[0] for a in alumnos_en_carrera]
            pagos_por_alumno = {
                fila['pago__id_alumno']: fila['total']
                for fila in PagoDetalle.objects.filter(
                    pago__id_alumno_id__in=alumno_ids,
                    pago__fecha_pago__year=anio_actual,
                    mes__id_mes__gte=MES_INICIO_CICLO,
                    mes__id_mes__lte=mes_actual,
                ).values('pago__id_alumno').annotate(total=Sum('importe'))
            }
            monto_total_adeudado_teorico = valor_cuota * cuotas_a_pagar_este_anio

            for alumno_id, nombre, apellido in alumnos_en_carrera:
                cant_alumnos_con_deuda += 1
                pagado = pagos_por_alumno.get(alumno_id, 0)
                deuda_alumno = max(monto_total_adeudado_teorico - pagado, 0)
                deuda_total_carrera += deuda_alumno
                if deuda_alumno > 0:
                    top_morosos.append({
                        "alumno": f"{nombre} {apellido}",
                        "carrera": carrera.descripcion,
                        "deuda": float(deuda_alumno),
                    })

        deuda_promedio_carrera = (deuda_total_carrera / cant_alumnos_con_deuda) if cant_alumnos_con_deuda > 0 else 0
        deuda_data.append(round(deuda_promedio_carrera, 2))

        # Proyección: lo que se espera cobrar en lo que resta del ciclo lectivo si
        # cada alumno activo de la carrera sigue pagando su cuota vigente.
        proyeccion_ingresos += cant_alumnos_con_deuda * float(valor_cuota) * cuotas_restantes_ciclo

    top_morosos.sort(key=lambda x: x["deuda"], reverse=True)
    top_morosos = top_morosos[:15]

    #===========================
    #     Demora promedio
    #===========================
    demora_data = []
    meses_demora = []

    demora_rango = meses_rango if (fecha_desde and fecha_hasta) else [(anio_actual, mes) for mes in range(1, mes_actual + 1)]

    for anio, mes_num in demora_rango:
        etiqueta = meses_nombres[mes_num - 1]
        meses_demora.append(etiqueta if anio == anio_actual else f"{etiqueta} {anio}")
        total_dias = 0
        total_pagos = 0
        inicio_mes_num, fin_mes_num = _rango_del_mes(anio, mes_num)
        # Excluye "Inscripción" (mes.id_mes=13 en el catálogo MesPago): no es un mes
        # calendario real, no tiene un "vencimiento el día 1" comparable a una cuota
        # mensual (bug encontrado al activar este cálculo: `date(anio, 13, 1)` explota).
        pagos_en_el_mes = PagoDetalle.objects.filter(
            pago__fecha_pago__gte=inicio_mes_num, pago__fecha_pago__lt=fin_mes_num,
            mes__id_mes__lte=12,
        )

        for pago_detalle in pagos_en_el_mes:
            fecha_pago_real = pago_detalle.pago.fecha_pago.date() if isinstance(pago_detalle.pago.fecha_pago, datetime) else pago_detalle.pago.fecha_pago

            if not fecha_pago_real:
                continue

            # Vencimiento el día 1
            fecha_vencimiento = date(anio, pago_detalle.mes.id_mes, 1)

            dias_demora = max((fecha_pago_real - fecha_vencimiento).days, 0)
            total_dias += dias_demora
            total_pagos += 1

        demora_promedio = total_dias / total_pagos if total_pagos else 0
        demora_data.append(round(demora_promedio, 1))

    data_charts = {
        "meses_ingresos": meses_ingresos,
        "ingresos_mensuales": ingresos_mensuales,
        "medios_pago": medios_data,
        "carreras": nombres_carreras,
        "deuda_promedio": deuda_data,
        "meses_demora": meses_demora,
        "demora_mensual": demora_data,
        "top_morosos": top_morosos,
        "proyeccion_ingresos": f"${proyeccion_ingresos:,.2f}",
        "cuotas_restantes_ciclo": cuotas_restantes_ciclo,
    }

    return data_charts


def get_lista_carreras():
    """Para poblar el filtro de carrera del tab Contabilidad."""
    return list(Carrera.objects.order_by('descripcion').values('id_carrera', 'descripcion'))
