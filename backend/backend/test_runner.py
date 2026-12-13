"""Runner de tests con el descubrimiento automático arreglado (NUC-20).

La carpeta `backend/` tiene `__init__.py` (el frontend importa
`backend.<app>.models`), así que unittest la tomaba como paquete y buscaba los
tests como `backend.valores.tests`, que no existe: había que nombrar cada
módulo a mano. Fijando la raíz en `backend/`, `manage.py test` solo los
encuentra a todos.
"""
from django.conf import settings
from django.test.runner import DiscoverRunner


class SigecoTestRunner(DiscoverRunner):
    def __init__(self, *args, top_level=None, **kwargs):
        super().__init__(*args, top_level=top_level or str(settings.BASE_DIR), **kwargs)
