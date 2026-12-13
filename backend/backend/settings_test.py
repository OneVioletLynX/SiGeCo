"""
Configuración para correr los tests sin tocar MySQL ni mandar nada:

    ..\\venv\\Scripts\\python manage.py test mensajes.tests --settings=backend.settings_test

- Base SQLite en memoria (el usuario de MySQL del sistema no puede crear la
  base de test). Las tablas se crean directo desde los modelos: varias
  migraciones usan SQL propio de MySQL y no corren en SQLite.
- Correo en memoria (django.core.mail.outbox) y lista blanca vacía.
- Los modelos no administrados (Usuario) no tienen tabla: en los tests de
  vistas usar un objeto de usuario simple en vez de crear uno en la base.
"""
from .settings import *  # noqa: F401,F403


class _SinMigraciones(dict):
    def __contains__(self, item):
        return True

    def __getitem__(self, item):
        return None


DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
MIGRATION_MODULES = _SinMigraciones()
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
MENSAJERIA_SOLO_A = []
BACKUP_DIR = ''   # los tests de backup usan una carpeta temporal propia
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
# Descubrimiento automático (NUC-20): `manage.py test` sin nombrar módulos
TEST_RUNNER = 'backend.test_runner.SigecoTestRunner'
# Los tests no escriben en el log del servidor (varios provocan errores a propósito)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'consola': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['consola'], 'level': 'WARNING'},
}
