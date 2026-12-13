from django.http import JsonResponse
from rest_framework.exceptions import APIException

from .permisos import SECCION, clasificar, tiene_permiso


class RolMiddleware:
    """
    Control por rol de todas las rutas del backend, antes de llegar a la vista.
    Niega por defecto: la ruta tiene que estar clasificada en
    backend/permisos.py (sección, común o pública).

    - Ruta sin clasificar: 403 para todos, con o sin login.
    - Ruta de una sección: si trae un token válido y el rol no tiene esa
      sección, 403. Así vale también para las vistas que definen sus propios
      permisos y no pasan por TienePermisoRol.
    - Sin token o con un token inválido se deja seguir: la vista exige el
      login y responde 401.
    - Comunes y públicas: siguen; la vista decide si pide login.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tipo, seccion = clasificar(request.path)

        if tipo is None:
            return JsonResponse(
                {"error": "Esta ruta no tiene permisos asignados."},
                status=403,
            )

        usuario = None
        if tipo == SECCION:
            usuario = self._usuario_del_token(request)
            if usuario is not None and not tiene_permiso(getattr(usuario, 'rol', None), seccion):
                return JsonResponse(
                    {"error": f"No tenés permiso para acceder a '{seccion}'."},
                    status=403,
                )

        # Quién hace el pedido, para el historial de estados de las cursadas
        # (el modelo no conoce el request). Se limpia al terminar el pedido.
        from carreras.historial import usuario_actual
        marca = usuario_actual.set(usuario)
        try:
            return self.get_response(request)
        finally:
            usuario_actual.reset(marca)

    @staticmethod
    def _usuario_del_token(request):
        # Import acá: la autenticación importa el modelo Usuario, que no está
        # listo cuando Django carga los middlewares.
        from .authentication import UsuarioJWTAuthentication
        try:
            resultado = UsuarioJWTAuthentication().authenticate(request)
        except APIException:
            return None
        return resultado[0] if resultado else None
