from django.conf import settings


def direcciones(request):
    """Dirección del backend para las plantillas (NUC-11): se define una vez
    como window.API_BASE y todo el JS la usa, en vez de tenerla fija."""
    return {'BACKEND_URL': settings.BACKEND_URL}
