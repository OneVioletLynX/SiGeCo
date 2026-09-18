from datetime import datetime, timedelta

from django.http import JsonResponse
from django.utils import timezone
from rest_framework.decorators import api_view
from .models import RegistroAuditoria, LogModulo


def _rango_de_fechas(fecha_desde, fecha_hasta):
    """
    Rango de datetimes aware para filtrar `fecha__gte`/`__lt` en vez de
    `fecha__date__...` — mismo patrón que el resto del proyecto (evita el
    bug de `__date`/`__month` con USE_TZ=True cuando las tablas de zona
    horaria de MySQL no están cargadas en este entorno).
    """
    inicio = timezone.make_aware(datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + timedelta(days=1)
    return inicio, fin


# @api_view aplica la autenticación/permisos por defecto de DRF (JWT + rol) —
# antes era una función Django común (@require_GET), 100% pública sin login,
# mismo bug de seguridad ya corregido en reportes/views.py.
@api_view(['GET'])
def lista_auditoria(request):
    limit      = min(int(request.GET.get('limit', 20)), 200)
    offset     = max(int(request.GET.get('offset', 0)), 0)
    entidad    = request.GET.get('entidad')
    entidad_id = request.GET.get('entidad_id')
    usuario_id = request.GET.get('usuario_id')
    accion     = request.GET.get('accion')
    fecha_desde_raw = request.GET.get('fecha_desde')
    fecha_hasta_raw = request.GET.get('fecha_hasta')

    qs = RegistroAuditoria.objects.all()
    if entidad:
        qs = qs.filter(entidad=entidad)
    if entidad_id:
        qs = qs.filter(entidad_id=entidad_id)
    if usuario_id:
        qs = qs.filter(usuario_id=usuario_id)
    if accion:
        qs = qs.filter(accion=accion)
    if fecha_desde_raw and fecha_hasta_raw:
        try:
            fecha_desde = datetime.strptime(fecha_desde_raw, '%Y-%m-%d').date()
            fecha_hasta = datetime.strptime(fecha_hasta_raw, '%Y-%m-%d').date()
            inicio, fin = _rango_de_fechas(fecha_desde, fecha_hasta)
            qs = qs.filter(fecha__gte=inicio, fecha__lt=fin)
        except ValueError:
            pass

    total = qs.count()
    pagina = qs[offset:offset + limit]

    data = [
        {
            "id":             r.id,
            "accion":         r.accion,
            "entidad":        r.entidad,
            "entidad_id":     r.entidad_id,
            "descripcion":    r.descripcion,
            "usuario_id":     r.usuario_id,
            "usuario_nombre": r.usuario_nombre or "Sistema",
            "fecha":          r.fecha.isoformat(),
        }
        for r in pagina
    ]
    return JsonResponse({"total": total, "resultados": data})


@api_view(['GET'])
def lista_logs(request):
    """
    Log operativo por módulo (Mensajería/Estadísticas/Reportes), acceso solo
    ADMIN (ver ENDPOINT_SECCION en backend/permisos.py → 'administracion').
    """
    limit       = min(int(request.GET.get('limit', 25)), 200)
    offset      = max(int(request.GET.get('offset', 0)), 0)
    modulo      = request.GET.get('modulo')
    tipo_evento = request.GET.get('tipo_evento')
    resultado   = request.GET.get('resultado')
    usuario_id  = request.GET.get('usuario_id')
    fecha_desde_raw = request.GET.get('fecha_desde')
    fecha_hasta_raw = request.GET.get('fecha_hasta')

    qs = LogModulo.objects.all()
    if modulo:
        qs = qs.filter(modulo=modulo)
    if tipo_evento:
        qs = qs.filter(tipo_evento=tipo_evento)
    if resultado:
        qs = qs.filter(resultado=resultado)
    if usuario_id:
        qs = qs.filter(usuario_id=usuario_id)
    if fecha_desde_raw and fecha_hasta_raw:
        try:
            fecha_desde = datetime.strptime(fecha_desde_raw, '%Y-%m-%d').date()
            fecha_hasta = datetime.strptime(fecha_hasta_raw, '%Y-%m-%d').date()
            inicio, fin = _rango_de_fechas(fecha_desde, fecha_hasta)
            qs = qs.filter(fecha__gte=inicio, fecha__lt=fin)
        except ValueError:
            pass

    total = qs.count()
    pagina = qs[offset:offset + limit]

    data = [
        {
            "id":             r.id,
            "modulo":         r.modulo,
            "tipo_evento":    r.tipo_evento,
            "resultado":      r.resultado,
            "referencia_id":  r.referencia_id,
            "descripcion":    r.descripcion,
            "detalle":        r.detalle,
            "usuario_id":     r.usuario_id,
            "usuario_nombre": r.usuario_nombre or "Sistema",
            "fecha":          r.fecha.isoformat(),
        }
        for r in pagina
    ]
    return JsonResponse({"total": total, "resultados": data})
