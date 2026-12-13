from rest_framework.permissions import SAFE_METHODS, BasePermission
from .permisos import COMUN, PUBLICA, SECCION, clasificar, tiene_permiso


class SoloAdminModifica(BasePermission):
    """
    Lectura (GET, HEAD, OPTIONS) para quien ya pasó los otros permisos;
    crear, cambiar o borrar solo para ADMIN. Para catálogos que usa todo el
    sistema (estados, conceptos de precio): un cambio ahí afecta a todos.
    """
    message = "Solo un administrador puede hacer esto."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return getattr(request.user, 'rol', None) == 'ADMIN'


class TienePermisoRol(BasePermission):
    """
    Verifica que el rol del usuario tenga acceso a la sección
    correspondiente al endpoint solicitado. Niega por defecto: una ruta que
    no está clasificada en backend/permisos.py no la puede usar nadie.
    """
    message = "No tenés permiso para acceder a esta sección."

    def has_permission(self, request, view):
        if not request.user or not getattr(request.user, 'is_authenticated', False):
            return False

        tipo, seccion = clasificar(request.path)
        if tipo == SECCION:
            return tiene_permiso(getattr(request.user, 'rol', None), seccion)
        return tipo in (COMUN, PUBLICA)