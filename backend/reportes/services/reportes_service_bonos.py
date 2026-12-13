"""Cuotas cobradas por carrera (antes "Bonos Cooperadores", REP-43)."""
import datetime

from django.db.models import Count, Sum
from django.utils import timezone

from carreras.models import Carrera
from ctacte.constantes import CONCEPTO_CUOTA, CONCEPTO_INSCRIPCION, CONCEPTO_RECARGO
from ctacte.models import PagoDetalle
from reportes.repositories.contabilidad_repo import valores_cuota_vigentes


def _rango_de_fechas(fecha_desde, fecha_hasta):
    """Rango aware en la zona local (no se usa `__date`: ver REP-06)."""
    inicio = timezone.make_aware(datetime.datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime.datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + datetime.timedelta(days=1)
    return inicio, fin


def bonos_por_carrera_data(fecha_desde, fecha_hasta):
    """
    Por carrera, lo cobrado en el período: cantidad de cuotas, importe de las
    cuotas, recargos e inscripciones. Se agrupa por la carrera del detalle del
    pago (un alumno con dos carreras suma en cada una solo lo suyo).
    Dos consultas en total (antes eran unas 30).
    """
    inicio, fin = _rango_de_fechas(fecha_desde, fecha_hasta)
    totales = {}
    for fila in (PagoDetalle.objects
                 .filter(pago__fecha_pago__gte=inicio, pago__fecha_pago__lt=fin,
                         id_concepto_id__in=(CONCEPTO_CUOTA, CONCEPTO_RECARGO, CONCEPTO_INSCRIPCION))
                 .values('carrera_id', 'id_concepto_id')
                 .annotate(cantidad=Count('id_detalle'), monto=Sum('importe'))):
        totales[(fila['carrera_id'], fila['id_concepto_id'])] = (fila['cantidad'], float(fila['monto'] or 0))

    valor_cuota = valores_cuota_vigentes(hasta=fecha_hasta)
    reporte = []
    for carrera in Carrera.objects.order_by('descripcion'):
        cuotas_cant, cuotas_monto = totales.get((carrera.pk, CONCEPTO_CUOTA), (0, 0.0))
        _, recargos = totales.get((carrera.pk, CONCEPTO_RECARGO), (0, 0.0))
        _, inscripciones = totales.get((carrera.pk, CONCEPTO_INSCRIPCION), (0, 0.0))
        if not (cuotas_cant or recargos or inscripciones):
            continue   # carreras sin cobros en el período: no suman filas vacías
        reporte.append({
            'carrera': carrera.descripcion,
            'bonos_cobrados': cuotas_cant,
            'monto_bonos_total': cuotas_monto,
            'vencidos': recargos,
            'inscripciones': inscripciones,
            'total_cobrado': cuotas_monto + recargos + inscripciones,
            'valor_cuota': valor_cuota.get(carrera.pk, 0.0),
        })
    return reporte
