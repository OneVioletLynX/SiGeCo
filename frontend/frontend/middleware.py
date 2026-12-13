import jwt
from django.conf import settings
from django.shortcuts import redirect

# Rutas que no requieren autenticación
RUTAS_PUBLICAS = ['/', '/login/', '/olvide-password/', '/restablecer-password/', '/favicon.ico']


def _redirigir_login(motivo, volver_a=None):
    """Redirige al login borrando la cookie de acceso. `motivo` le dice al
    login qué hacer: 'expirada' → intenta renovar la sesión con la cookie de
    refresh (HttpOnly, ADM-04); 'invalida' → la descarta (evita un bucle
    login → página → login si la sesión guardada no sirve)."""
    from urllib.parse import urlencode
    params = {'sesion': motivo} if motivo else {}
    if volver_a and motivo == 'expirada':
        params['next'] = volver_a
    resp = redirect('/' + (('?' + urlencode(params)) if params else ''))
    resp.delete_cookie('sigeco_access', path='/')
    return resp


def decodificar_token(token):
    """Valida firma y vencimiento del JWT (mismo SECRET_KEY que el backend).
    Devuelve (payload, None) o (None, 'expirada' | 'invalida')."""
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256']), None
    except jwt.ExpiredSignatureError:
        return None, 'expirada'
    except jwt.PyJWTError:
        return None, 'invalida'


def _sesion_vigente(payload):
    """Respeta el "Forzar cierre de sesión" de Administración: si la versión
    de sesión del token no coincide con la del usuario, el token ya no vale
    (mismo chequeo que backend/authentication.py)."""
    version = payload.get('sesion_version')
    if version is None:
        return True
    try:
        from backend.usuarios.models import Usuario
        actual = Usuario.objects.filter(id=payload.get('usuario_id')).values_list('sesion_version', flat=True).first()
    except Exception:
        return True   # si no se puede consultar, no bloquear por esto
    return actual is None or actual == version


class TokenCookieMiddleware:
    """
    Middleware del frontend que valida la cookie sigeco_access antes de
    servir cualquier página protegida: firma, vencimiento y versión de sesión.

    Antes solo chequeaba que la cookie EXISTIERA: cualquier valor inventado
    (`sigeco_access=x`) alcanzaba para descargar el comprobante PDF de
    cualquier pago o ver la ficha de un alumno (ambas vistas leen la base
    directo, sin pasar por la API). Ver sigeco.md, análisis Cobros 2026-09-29.

    El payload validado queda en `request.jwt_payload` (rol, permisos, etc.)
    para que las vistas puedan chequear permisos por sección.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.jwt_payload = None

        # Rutas públicas: login y raíz
        if request.path in RUTAS_PUBLICAS:
            return self.get_response(request)

        # Archivos estáticos: nunca bloquear
        if request.path.startswith('/static/'):
            return self.get_response(request)

        token = request.COOKIES.get('sigeco_access')
        if not token:
            # La cookie de acceso vence sola (max_age) y el navegador la
            # descarta: el login intenta renovarla con la de refresh.
            return _redirigir_login('expirada', request.get_full_path())

        payload, error = decodificar_token(token)
        if error:
            return _redirigir_login(error, request.get_full_path())
        if not _sesion_vigente(payload):
            return _redirigir_login('invalida')

        request.jwt_payload = payload
        return self.get_response(request)


def requiere_seccion(seccion):
    """Decorador para vistas del frontend que devuelven datos directamente
    (PDF, fichas): exige que el rol del token tenga permiso a la sección."""
    from functools import wraps
    from django.core.exceptions import PermissionDenied

    def deco(vista):
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            payload = getattr(request, 'jwt_payload', None) or {}
            if seccion not in (payload.get('permisos') or []):
                raise PermissionDenied   # muestra la página 403 del sistema
            return vista(request, *args, **kwargs)
        return envuelta
    return deco


class AdminRouteMiddleware:
    """
    Bloquea server-side el acceso a /administracion/ a quien no tenga rol
    ADMIN. Decodifica el JWT de la cookie `sigeco_access` **verificando su
    firma** con el mismo SECRET_KEY que usa el backend para firmarlo (ambos
    proyectos comparten SECRET_KEY vía .env — ver SIMPLE_JWT en
    backend/backend/settings.py, sin SIGNING_KEY propio, así que firma con
    SECRET_KEY por default). Antes este middleware solo chequeaba que la
    cookie existiera, sin mirar su contenido — cualquier usuario logueado
    (SECRETARIA/COORDINADOR) podía llegar a renderizar la página completa de
    Administración server-side, quedando protegido solo por el chequeo de
    rol en JS (base.html). Los datos reales seguían protegidos por
    `EsAdmin` en el backend, pero esto agrega la misma protección acá.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith('/administracion/'):
            token = request.COOKIES.get('sigeco_access')
            if not token:
                return redirect('/')
            try:
                payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'])
            except jwt.PyJWTError:
                return redirect('/')
            if payload.get('rol') != 'ADMIN':
                return redirect('/')
        return self.get_response(request)
