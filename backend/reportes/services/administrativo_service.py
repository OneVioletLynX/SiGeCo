from calendar import monthrange
from datetime import datetime, timedelta

from django.db.models import Count
from django.utils import timezone

from auditoria.models import RegistroAuditoria

ENTIDAD_LABELS = {
    'alumno':   'Alumnos',
    'carrera':  'Carreras',
    'cobro':    'Cobros',
    'Mensaje':  'Mensajes',
    'usuario':  'Usuarios',
}

MESES_ES = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun',
            'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']


def _ultimos_seis_meses(hoy):
    meses = []
    for i in range(5, -1, -1):
        mes, anio = hoy.month - i, hoy.year
        while mes <= 0:
            mes += 12
            anio -= 1
        meses.append((anio, mes))
    return meses


def _rango_del_mes(anio, mes):
    """(inicio, fin_exclusivo) aware en la zona local: no se usa `__date`/`__month`
    porque dependen de las tablas de zona horaria de MySQL (REP-06)."""
    _, ultimo_dia = monthrange(anio, mes)
    inicio = timezone.make_aware(datetime(anio, mes, 1))
    fin = timezone.make_aware(datetime(anio, mes, ultimo_dia)) + timedelta(days=1)
    return inicio, fin


def get_admin_data():
    hoy = timezone.localdate()
    meses = _ultimos_seis_meses(hoy)
    inicio_mes, fin_mes = _rango_del_mes(hoy.year, hoy.month)
    qs_mes = RegistroAuditoria.objects.filter(fecha__gte=inicio_mes, fecha__lt=fin_mes)

    por_accion = dict(qs_mes.values('accion').annotate(n=Count('id')).values_list('accion', 'n'))

    # Actividad de los últimos 6 meses: una consulta, se agrupa por mes local
    indice = {am: i for i, am in enumerate(meses)}
    series = {'ALTA': [0] * 6, 'MODIFICACION': [0] * 6, 'BAJA': [0] * 6}
    desde, _ = _rango_del_mes(*meses[0])
    for fecha, accion in RegistroAuditoria.objects.filter(
            fecha__gte=desde, fecha__lt=fin_mes, accion__in=series.keys()).values_list('fecha', 'accion'):
        local = timezone.localtime(fecha) if timezone.is_aware(fecha) else fecha
        i = indice.get((local.year, local.month))
        if i is not None:
            series[accion][i] += 1

    por_usuario = [
        {"value": fila['total'], "name": fila['usuario_nombre'] or "Sistema"}
        for fila in qs_mes.values('usuario_nombre').annotate(total=Count('id')).order_by('-total')[:5]
    ]
    por_entidad = [
        {"value": fila['total'], "name": ENTIDAD_LABELS.get(fila['entidad'], fila['entidad'])}
        for fila in qs_mes.values('entidad').annotate(total=Count('id')).order_by('-total')
    ]

    return {
        "kpis": {
            "altas":          por_accion.get('ALTA', 0),
            "modificaciones": por_accion.get('MODIFICACION', 0),
            "bajas":          por_accion.get('BAJA', 0),
            "cobros":         por_accion.get('COBRO', 0),
        },
        "series": {
            "meses": [MESES_ES[m - 1] for _, m in meses],
            "altas": series['ALTA'],
            "modificaciones": series['MODIFICACION'],
            "bajas": series['BAJA'],
            "por_usuario": por_usuario,
            "por_entidad": por_entidad,
        },
    }
