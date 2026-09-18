from calendar import monthrange
from datetime import date, datetime, timedelta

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


def _ultimos_seis_meses():
    hoy = date.today()
    meses = []
    for i in range(5, -1, -1):
        mes  = hoy.month - i
        anio = hoy.year
        while mes <= 0:
            mes  += 12
            anio -= 1
        meses.append((anio, mes))
    return meses


def _rango_del_mes(anio, mes):
    """
    Devuelve (inicio, fin_exclusivo) como datetimes aware en la zona local, para
    filtrar `fecha__gte`/`fecha__lt` en vez de `fecha__date__...`. La lookup `__date`
    con USE_TZ=True depende de las tablas de zona horaria de MySQL
    (mysql_tzinfo_to_sql), que no están cargadas en este entorno y hacen que
    `__date` no matchee nada (mismo bug ya encontrado y corregido en mensajes/).
    """
    _, ultimo_dia = monthrange(anio, mes)
    inicio = timezone.make_aware(datetime(anio, mes, 1))
    fin = timezone.make_aware(datetime(anio, mes, ultimo_dia)) + timedelta(days=1)
    return inicio, fin


def get_admin_data():
    hoy = date.today()
    inicio_mes, fin_mes = _rango_del_mes(hoy.year, hoy.month)

    qs_mes = RegistroAuditoria.objects.filter(fecha__gte=inicio_mes, fecha__lt=fin_mes)

    altas          = qs_mes.filter(accion='ALTA').count()
    modificaciones = qs_mes.filter(accion='MODIFICACION').count()
    bajas          = qs_mes.filter(accion='BAJA').count()
    cobros         = qs_mes.filter(accion='COBRO').count()

    # Chart: actividad mensual (últimos 6 meses), una serie por acción
    labels          = []
    data_altas      = []
    data_mods       = []
    data_bajas      = []
    for anio, mes in _ultimos_seis_meses():
        inicio, fin = _rango_del_mes(anio, mes)
        qs = RegistroAuditoria.objects.filter(fecha__gte=inicio, fecha__lt=fin)
        labels.append(MESES_ES[mes - 1])
        data_altas.append(qs.filter(accion='ALTA').count())
        data_mods.append(qs.filter(accion='MODIFICACION').count())
        data_bajas.append(qs.filter(accion='BAJA').count())

    # Desglose por usuario (top 5 del mes actual, por cantidad de acciones)
    por_usuario = list(
        qs_mes.values('usuario_nombre')
        .annotate(total=Count('id'))
        .order_by('-total')[:5]
    )
    data_usuarios = [
        {"value": fila['total'], "name": fila['usuario_nombre'] or "Sistema"}
        for fila in por_usuario
    ]

    # Desglose por entidad (mes actual)
    por_entidad = list(
        qs_mes.values('entidad')
        .annotate(total=Count('id'))
        .order_by('-total')
    )
    data_entidades = [
        {"value": fila['total'], "name": ENTIDAD_LABELS.get(fila['entidad'], fila['entidad'])}
        for fila in por_entidad
    ]

    return {
        "kpis": {
            "altas":          altas,
            "modificaciones": modificaciones,
            "bajas":          bajas,
            "cobros":         cobros,
        },
        "charts": {
            "chartAltasMensuales": {
                "title": {
                    "text":      "Actividad mensual",
                    "textStyle": {"color": "#053D4E"},
                    "top":       "10px",
                    "left":      "center",
                },
                "legend": {"data": ["Altas", "Modificaciones", "Bajas"], "textStyle": {"color": "#053D4E"}, "bottom": "10px"},
                "grid":   {"top": "60px", "bottom": "60px", "left": "40px", "right": "20px"},
                "xAxis":  {"type": "category", "data": labels},
                "yAxis":  {"type": "value", "minInterval": 1},
                "series": [
                    {"name": "Altas",          "data": data_altas, "type": "bar", "itemStyle": {"color": "#16a34a"}},
                    {"name": "Modificaciones", "data": data_mods,  "type": "bar", "itemStyle": {"color": "#d97706"}},
                    {"name": "Bajas",          "data": data_bajas, "type": "bar", "itemStyle": {"color": "#dc2626"}},
                ],
            },
            "chartActividadPorUsuario": {
                "title": {"text": "Actividad por usuario (este mes)", "textStyle": {"color": "#053D4E"}, "top": "10px", "left": "center"},
                "tooltip": {"trigger": "item"},
                "series": [{"type": "pie", "radius": "50%", "data": data_usuarios}],
            },
            "chartActividadPorEntidad": {
                "title": {"text": "Actividad por entidad (este mes)", "textStyle": {"color": "#053D4E"}, "top": "10px", "left": "center"},
                "tooltip": {"trigger": "item"},
                "series": [{"type": "pie", "radius": "50%", "data": data_entidades}],
            },
        },
    }
