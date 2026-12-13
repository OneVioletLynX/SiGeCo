"""Cookies de sesión (ADM-04).

Los tokens JWT viajan solo en cookies `HttpOnly`: ningún script de la página
los puede leer, así que un XSS ya no alcanza para robar la sesión. Antes se
guardaban en localStorage y en una cookie escrita por JavaScript.

- `sigeco_access`: la mandan el navegador al backend (8000) y al frontend
  (8001). Las cookies son por dominio, no por puerto: las dos apps la ven.
  El middleware del frontend la valida antes de servir cada página.
- `sigeco_refresh`: solo viaja a `/api/token/` (renovar). Ninguna otra
  ruta la recibe.
- `SameSite=Lax`: un sitio de otro dominio no puede mandar estas cookies en
  un POST, así que no hace falta un token CSRF aparte.
- `Secure` se activa con `SESION_COOKIE_SEGURA=True` en el .env cuando el
  sistema se sirva por https (en local es http y la cookie no viajaría).
"""
from django.conf import settings

COOKIE_ACCESS = 'sigeco_access'
COOKIE_REFRESH = 'sigeco_refresh'
RUTA_REFRESH = '/api/token/'


def _segura():
    return bool(getattr(settings, 'SESION_COOKIE_SEGURA', False))


def poner_cookies(respuesta, access, refresh=None):
    jwt = settings.SIMPLE_JWT
    respuesta.set_cookie(
        COOKIE_ACCESS, access,
        max_age=int(jwt['ACCESS_TOKEN_LIFETIME'].total_seconds()),
        path='/', httponly=True, samesite='Lax', secure=_segura(),
    )
    if refresh:
        respuesta.set_cookie(
            COOKIE_REFRESH, refresh,
            max_age=int(jwt['REFRESH_TOKEN_LIFETIME'].total_seconds()),
            path=RUTA_REFRESH, httponly=True, samesite='Lax', secure=_segura(),
        )
    return respuesta


def borrar_cookies(respuesta):
    respuesta.delete_cookie(COOKIE_ACCESS, path='/', samesite='Lax')
    respuesta.delete_cookie(COOKIE_REFRESH, path=RUTA_REFRESH, samesite='Lax')
    return respuesta
