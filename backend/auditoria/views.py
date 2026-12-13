import csv
from datetime import datetime, timedelta

from django.db.models import Q
from django.http import HttpResponse, JsonResponse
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


def _entero(valor, defecto, minimo=0, maximo=None):
    """ADM-08: un parámetro que no es número ya no da error 500."""
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return defecto
    n = max(n, minimo)
    return min(n, maximo) if maximo is not None else n


def _fecha(texto):
    try:
        return datetime.strptime(texto, '%Y-%m-%d').date() if texto else None
    except ValueError:
        return None


def _filtrar_fechas(qs, request):
    """ADM-08: alcanza con una sola punta (solo "Desde" o solo "Hasta")."""
    desde = _fecha(request.GET.get('fecha_desde'))
    hasta = _fecha(request.GET.get('fecha_hasta'))
    if desde:
        qs = qs.filter(fecha__gte=_rango_de_fechas(desde, desde)[0])
    if hasta:
        qs = qs.filter(fecha__lt=_rango_de_fechas(hasta, hasta)[1])
    return qs


def _filtrar_auditoria(request):
    entidad    = request.GET.get('entidad')
    entidad_id = request.GET.get('entidad_id')
    usuario_id = request.GET.get('usuario_id')
    accion     = request.GET.get('accion')
    texto      = (request.GET.get('q') or '').strip()

    qs = RegistroAuditoria.objects.all()
    if entidad:
        qs = qs.filter(entidad__iexact=entidad)
    if entidad_id and str(entidad_id).isdigit():
        qs = qs.filter(entidad_id=entidad_id)
    if usuario_id and str(usuario_id).isdigit():
        qs = qs.filter(usuario_id=usuario_id)
    if accion == 'ANULACION':
        # Las anulaciones anteriores al 2026-12-11 quedaron como Baja de un cobro
        qs = qs.filter(Q(accion='ANULACION') | Q(accion='BAJA', entidad__iexact='cobro'))
    elif accion == 'INGRESO':
        qs = qs.filter(accion__in=['INGRESO', 'INGRESO_FALLIDO'])
    elif accion:
        qs = qs.filter(accion=accion)
    elif request.GET.get('sin_ingresos'):
        # La actividad reciente de Inicio no muestra cada entrada al sistema
        qs = qs.exclude(accion__in=['INGRESO', 'INGRESO_FALLIDO'])
    if texto:
        # ADM-25: buscar por texto (nombre del alumno, recibo, carrera...)
        qs = qs.filter(Q(descripcion__icontains=texto) | Q(usuario_nombre__icontains=texto))
    return _filtrar_fechas(qs, request)


# @api_view aplica la autenticación/permisos por defecto de DRF (JWT + rol) —
# antes era una función Django común (@require_GET), 100% pública sin login,
# mismo bug de seguridad ya corregido en reportes/views.py.
@api_view(['GET'])
def lista_auditoria(request):
    limit  = _entero(request.GET.get('limit'), 20, 1, 200)
    offset = _entero(request.GET.get('offset'), 0)
    qs = _filtrar_auditoria(request)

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
    limit       = _entero(request.GET.get('limit'), 25, 1, 200)
    offset      = _entero(request.GET.get('offset'), 0)
    modulo      = request.GET.get('modulo')
    tipo_evento = request.GET.get('tipo_evento')
    resultado   = request.GET.get('resultado')
    usuario_id  = request.GET.get('usuario_id')

    qs = LogModulo.objects.all()
    if modulo:
        qs = qs.filter(modulo=modulo)
    if tipo_evento:
        qs = qs.filter(tipo_evento=tipo_evento)
    if resultado:
        qs = qs.filter(resultado=resultado)
    if usuario_id and str(usuario_id).isdigit():
        qs = qs.filter(usuario_id=usuario_id)
    qs = _filtrar_fechas(qs, request)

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


ACCIONES_TEXTO = dict(RegistroAuditoria.ACCIONES)
MAX_FILAS_EXPORTAR = 50000


@api_view(['GET'])
def exportar_auditoria(request):
    """ADM-25: la auditoría filtrada en CSV para Excel (`;`, con BOM, hora de
    24 h). Mismos filtros que la pantalla. Solo ADMIN (ruta de administración)."""
    qs = _filtrar_auditoria(request)[:MAX_FILAS_EXPORTAR]
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    nombre = f"auditoria_{timezone.localtime():%Y%m%d_%H%M}.csv"
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
    respuesta.write('\ufeff')
    w = csv.writer(respuesta, delimiter=';')
    w.writerow(['Fecha', 'Hora', 'Acción', 'Sobre', 'Detalle', 'Usuario'])
    for r in qs.iterator():
        f = timezone.localtime(r.fecha)
        w.writerow([f.strftime('%d/%m/%Y'), f.strftime('%H:%M'), ACCIONES_TEXTO.get(r.accion, r.accion),
                    r.entidad, r.descripcion, r.usuario_nombre or 'Sistema'])
    return respuesta
