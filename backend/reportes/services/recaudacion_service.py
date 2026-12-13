from datetime import date, datetime, timedelta

from django.db.models import Avg, Count, Sum
from django.utils import timezone

from ctacte.models import Pago, PagoDetalle


def _rango_de_fechas(fecha_desde, fecha_hasta):
    """Rango aware en la zona local (no se usa `__date`/`__month`: ver REP-06)."""
    inicio = timezone.make_aware(datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + timedelta(days=1)
    return inicio, fin


def _un_anio_antes(d):
    """El mismo día del año anterior (el 29/02 pasa al 28/02)."""
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return date(d.year - 1, 2, 28)


def _variacion(actual, anterior):
    if not anterior:
        return None
    return round((float(actual) - float(anterior)) / float(anterior) * 100, 1)


def _totales(fecha_desde, fecha_hasta):
    inicio, fin = _rango_de_fechas(fecha_desde, fecha_hasta)
    pagos_qs = Pago.objects.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin)
    agregado = pagos_qs.aggregate(total=Sum('importe_total'), cantidad=Count('id_pago'), prom=Avg('importe_total'))
    detalles_qs = PagoDetalle.objects.filter(pago__fecha_pago__gte=inicio, pago__fecha_pago__lt=fin)
    return pagos_qs, detalles_qs, {
        'total_recaudado': float(agregado['total'] or 0),
        'cantidad_pagos': agregado['cantidad'] or 0,
        'ticket_promedio': float(agregado['prom'] or 0),
    }


def recaudacion_data(fecha_desde, fecha_hasta, comparar=False):
    """
    Lo cobrado en el período: total, por medio de pago, por carrera y por
    concepto. Con `comparar`, también el mismo período del año anterior y la
    variación (REP-36).
    """
    pagos_qs, detalles_qs, kpis = _totales(fecha_desde, fecha_hasta)
    total_recaudado = kpis['total_recaudado']

    por_metodo = [
        {
            'metodo': fila['id_metodo_pago__descripcion'] or 'No especificado',
            'cantidad': fila['cantidad'],
            'monto': float(fila['monto'] or 0),
            'pct': round(float(fila['monto'] or 0) / total_recaudado * 100, 1) if total_recaudado else 0,
        }
        for fila in pagos_qs.values('id_metodo_pago__descripcion')
        .annotate(cantidad=Count('id_pago'), monto=Sum('importe_total')).order_by('-monto')
    ]

    # Por carrera y por concepto, vía el detalle: un pago puede incluir cuotas
    # de más de una carrera.
    por_carrera = [
        {'carrera': fila['carrera__descripcion'] or 'Sin especificar', 'monto': float(fila['monto'] or 0)}
        for fila in detalles_qs.values('carrera__descripcion').annotate(monto=Sum('importe')).order_by('-monto')
    ]
    por_concepto = [
        {'concepto': fila['id_concepto__descripcion'] or 'Sin especificar', 'monto': float(fila['monto'] or 0)}
        for fila in detalles_qs.values('id_concepto__descripcion').annotate(monto=Sum('importe')).order_by('-monto')
    ]

    datos = {
        'kpis': kpis,
        'por_metodo': por_metodo,
        'por_carrera': por_carrera,
        'por_concepto': por_concepto,
        'comparacion': None,
    }

    if comparar:
        desde_ant, hasta_ant = _un_anio_antes(fecha_desde), _un_anio_antes(fecha_hasta)
        _, detalles_ant, kpis_ant = _totales(desde_ant, hasta_ant)
        anterior_por_carrera = {
            fila['carrera__descripcion'] or 'Sin especificar': float(fila['monto'] or 0)
            for fila in detalles_ant.values('carrera__descripcion').annotate(monto=Sum('importe'))
        }
        for fila in por_carrera:
            fila['monto_anterior'] = anterior_por_carrera.pop(fila['carrera'], 0.0)
            fila['variacion'] = _variacion(fila['monto'], fila['monto_anterior'])
        # Carreras que cobraron el año anterior y en este período no
        for carrera, monto in sorted(anterior_por_carrera.items(), key=lambda x: -x[1]):
            por_carrera.append({'carrera': carrera, 'monto': 0.0, 'monto_anterior': monto, 'variacion': -100.0 if monto else None})
        datos['comparacion'] = {
            'desde': desde_ant.isoformat(),
            'hasta': hasta_ant.isoformat(),
            'kpis': kpis_ant,
            'variacion': {clave: _variacion(kpis[clave], kpis_ant[clave]) for clave in kpis},
        }
    return datos
