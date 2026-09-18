from datetime import datetime, timedelta

from django.db.models import Avg, Count, Sum
from django.utils import timezone

from ctacte.models import Pago, PagoDetalle


def _rango_de_fechas(fecha_desde, fecha_hasta):
    """
    Rango de datetimes aware para filtrar `fecha_pago__gte`/`__lt` en vez de
    `fecha_pago__date__...`/`__month`. Mismo patrón que el resto del módulo
    Reportes (ver contabilidad_repo.py/administrativo_service.py/
    reportes_service_bonos.py) — evita el bug de `__date`/`__month` que se da
    con USE_TZ=True cuando las tablas de zona horaria de MySQL no están
    cargadas en este entorno.
    """
    inicio = timezone.make_aware(datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + timedelta(days=1)
    return inicio, fin


def recaudacion_data(fecha_desde, fecha_hasta):
    inicio, fin = _rango_de_fechas(fecha_desde, fecha_hasta)
    pagos_qs = Pago.objects.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin)

    total_recaudado = pagos_qs.aggregate(total=Sum('importe_total'))['total'] or 0
    cantidad_pagos = pagos_qs.count()
    ticket_promedio = pagos_qs.aggregate(prom=Avg('importe_total'))['prom'] or 0

    # --- Por método de pago ---
    por_metodo_qs = (
        pagos_qs.values('id_metodo_pago__descripcion')
        .annotate(cantidad=Count('id_pago'), monto=Sum('importe_total'))
        .order_by('-monto')
    )
    por_metodo = [
        {
            'metodo': fila['id_metodo_pago__descripcion'] or 'No especificado',
            'cantidad': fila['cantidad'],
            'monto': float(fila['monto'] or 0),
            'pct': round(float(fila['monto'] or 0) / float(total_recaudado) * 100, 1) if total_recaudado else 0,
        }
        for fila in por_metodo_qs
    ]

    # --- Por carrera y por concepto ---
    # Vía PagoDetalle (no Pago): un mismo Pago puede incluir cuotas de más de
    # una carrera/concepto en un solo comprobante, así que el importe_total
    # del Pago no se puede repartir por carrera sin ir al detalle.
    detalles_qs = PagoDetalle.objects.filter(pago__fecha_pago__gte=inicio, pago__fecha_pago__lt=fin)

    por_carrera_qs = (
        detalles_qs.values('carrera__descripcion')
        .annotate(monto=Sum('importe'))
        .order_by('-monto')
    )
    por_carrera = [
        {'carrera': fila['carrera__descripcion'] or 'Sin especificar', 'monto': float(fila['monto'] or 0)}
        for fila in por_carrera_qs
    ]

    por_concepto_qs = (
        detalles_qs.values('id_concepto__descripcion')
        .annotate(monto=Sum('importe'))
        .order_by('-monto')
    )
    por_concepto = [
        {'concepto': fila['id_concepto__descripcion'] or 'Sin especificar', 'monto': float(fila['monto'] or 0)}
        for fila in por_concepto_qs
    ]

    return {
        'kpis': {
            'total_recaudado': float(total_recaudado),
            'cantidad_pagos': cantidad_pagos,
            'ticket_promedio': float(ticket_promedio),
        },
        'por_metodo': por_metodo,
        'por_carrera': por_carrera,
        'por_concepto': por_concepto,
    }
