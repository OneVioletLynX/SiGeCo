import jwt
from django.conf import settings
from django.shortcuts import redirect

# Rutas que no requieren autenticación
RUTAS_PUBLICAS = ['/', '/login/', '/olvide-password/', '/restablecer-password/']


class TokenCookieMiddleware:
    """
    Middleware del frontend que verifica la cookie sigeco_access
    antes de servir cualquier página protegida.

    Si no hay cookie → redirige al login.
    Esto protege las rutas incluso con JavaScript deshabilitado.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Rutas públicas: login y raíz
        if request.path in RUTAS_PUBLICAS:
            return self.get_response(request)

        # Archivos estáticos: nunca bloquear
        if request.path.startswith('/static/'):
            return self.get_response(request)

        # Verificar cookie
        token = request.COOKIES.get('sigeco_access')
        if not token:
            return redirect('/')

        return self.get_response(request)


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
