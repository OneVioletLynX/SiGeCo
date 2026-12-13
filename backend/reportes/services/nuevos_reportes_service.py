"""Reportes agregados en la Sesión 51: cobrado contra esperado (REP-32) y
pagos anulados (REP-34)."""
from datetime import datetime, timedelta

from django.db.models import Count, Min, Sum
from django.utils import timezone

from ctacte.constantes import clave_orden, esta_vencida, nombre_mes
from ctacte.models import Cuota, Pago


def _porcentaje(parte, total):
    return round(parte / total * 100, 1) if total else 0.0


def anios_con_cuotas_generadas():
    actual = timezone.localdate().year
    primero = Cuota.objects.filter(anio__gte=1990).aggregate(m=Min('anio'))['m'] or actual
    return list(range(actual, min(primero, actual) - 1, -1))


def cobrado_esperado_data(anio, carrera_id=None):
    """
    Sobre las cuotas reales de un año: por mes y por carrera, cuánto había
    para cobrar (importe de las cuotas generadas), cuánto entró (lo aplicado
    a esas cuotas, aunque se haya cobrado en otro año) y cuánto queda.
    """
    hoy = timezone.localdate()
    cuotas = Cuota.objects.filter(anio=anio)
    if carrera_id:
        cuotas = cuotas.filter(carrera_id=carrera_id)

    por_mes = []
    filas = cuotas.values('mes_id', 'mes__descripcion').annotate(
        esperado=Sum('importe'), cobrado=Sum('importe_pagado'), cantidad=Count('id_cuota'))
    for fila in sorted(filas, key=lambda f: clave_orden(anio, f['mes_id'])):
        esperado, cobrado = float(fila['esperado'] or 0), float(fila['cobrado'] or 0)
        por_mes.append({
            'mes_id': fila['mes_id'],
            'mes': nombre_mes(fila['mes_id'], fila['mes__descripcion']),
            'cuotas': fila['cantidad'],
            'esperado': esperado,
            'cobrado': cobrado,
            'saldo': round(esperado - cobrado, 2),
            'pct': _porcentaje(cobrado, esperado),
            'vencido': esta_vencida(anio, fila['mes_id'], hoy),
        })

    por_carrera = []
    for fila in cuotas.values('carrera__descripcion').annotate(
            esperado=Sum('importe'), cobrado=Sum('importe_pagado'), cantidad=Count('id_cuota')).order_by('carrera__descripcion'):
        esperado, cobrado = float(fila['esperado'] or 0), float(fila['cobrado'] or 0)
        por_carrera.append({
            'carrera': fila['carrera__descripcion'] or 'Sin especificar',
            'cuotas': fila['cantidad'],
            'esperado': esperado,
            'cobrado': cobrado,
            'saldo': round(esperado - cobrado, 2),
            'pct': _porcentaje(cobrado, esperado),
        })

    esperado = sum(f['esperado'] for f in por_mes)
    cobrado = sum(f['cobrado'] for f in por_mes)
    vencido = [f for f in por_mes if f['vencido']]
    return {
        'anio': anio,
        'por_mes': por_mes,
        'por_carrera': por_carrera,
        'totales': {
            'esperado': esperado,
            'cobrado': cobrado,
            'saldo': round(esperado - cobrado, 2),
            'pct': _porcentaje(cobrado, esperado),
            # Lo que ya venció y no entró: la deuda del año
            'saldo_vencido': round(sum(f['saldo'] for f in vencido), 2),
        },
        'anios': anios_con_cuotas_generadas(),
    }


def anulados_data(fecha_desde, fecha_hasta):
    """Pagos anulados en el período (por fecha de anulación), con motivo, quién y cuándo."""
    inicio = timezone.make_aware(datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + timedelta(days=1)
    pagos = (Pago.todos.filter(anulado=True, fecha_anulacion__gte=inicio, fecha_anulacion__lt=fin)
             .select_related('id_alumno').order_by('-fecha_anulacion'))
    filas = []
    for p in pagos:
        alumno = p.id_alumno
        filas.append({
            'id_pago': p.id_pago,
            'nro_recibo': p.nro_recibo,
            'fecha_pago': timezone.localtime(p.fecha_pago).isoformat() if p.fecha_pago else None,
            'fecha_anulacion': timezone.localtime(p.fecha_anulacion).isoformat() if p.fecha_anulacion else None,
            'id_alumno': alumno.id_alumno if alumno else None,
            'alumno': f"{alumno.apellido}, {alumno.nombre}" if alumno else '',
            'importe': float(p.importe_total or 0),
            'motivo': p.motivo_anulacion or '',
            'anulado_por': p.anulado_por or '',
            'registrado_por': p.registrado_por or '',
        })
    return {
        'pagos': filas,
        'totales': {'cantidad': len(filas), 'importe': round(sum(f['importe'] for f in filas), 2)},
    }
