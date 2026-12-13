"""
Caché en archivos que tolera el acceso simultáneo en Windows.

La FileBasedCache de Django reemplaza el archivo de una clave al escribirla;
en Windows, si otro pedido lo está leyendo en ese momento, la lectura o la
escritura fallan con PermissionError (o FileNotFoundError) y el pedido
terminaba en 500 (lo usan
el límite de intentos de login y el de pedidos de la API). Acá se reintenta
un par de veces y, si sigue ocupado, se sigue como si la clave no estuviera
(lectura) o sin guardar (escritura): un contador de intentos que se pierde
una vez es mejor que un error en pantalla.
"""
import logging
import time

from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.core.cache.backends.filebased import FileBasedCache

logger = logging.getLogger(__name__)

_REINTENTOS = 3
_ESPERA_SEG = 0.02


def _con_reintentos(funcion, si_falla):
    for intento in range(_REINTENTOS):
        try:
            return funcion()
        except OSError:   # PermissionError o FileNotFoundError al cruzarse con otro pedido
            if intento < _REINTENTOS - 1:
                time.sleep(_ESPERA_SEG)
    logger.warning("Caché en archivos ocupada; se sigue sin ella esta vez.")
    return si_falla


class CacheEnArchivos(FileBasedCache):

    def get(self, key, default=None, version=None):
        return _con_reintentos(lambda: super(CacheEnArchivos, self).get(key, default, version), default)

    def set(self, key, value, timeout=DEFAULT_TIMEOUT, version=None):
        _con_reintentos(lambda: super(CacheEnArchivos, self).set(key, value, timeout, version), None)

    def add(self, key, value, timeout=DEFAULT_TIMEOUT, version=None):
        return _con_reintentos(lambda: super(CacheEnArchivos, self).add(key, value, timeout, version), False)

    def touch(self, key, timeout=DEFAULT_TIMEOUT, version=None):
        return _con_reintentos(lambda: super(CacheEnArchivos, self).touch(key, timeout, version), False)

    def delete(self, key, version=None):
        return _con_reintentos(lambda: super(CacheEnArchivos, self).delete(key, version), False)

    def has_key(self, key, version=None):
        return _con_reintentos(lambda: super(CacheEnArchivos, self).has_key(key, version), False)
