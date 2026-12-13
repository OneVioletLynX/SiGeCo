"""
Tokens de reseteo de contraseña, firmados con django.core.signing (usa
SECRET_KEY) en vez de una tabla nueva en la DB. El payload incluye un
fragmento del password_hash actual como "huella" — en cuanto la contraseña
cambia (por este mismo flujo o por un reseteo manual del admin), cualquier
token viejo deja de matchear esa huella y queda inválido automáticamente,
sin necesidad de llevar un registro de tokens usados/pendientes.
"""

from django.core import signing
from django.core.signing import BadSignature, SignatureExpired

from .models import Usuario

SALT = "usuarios.password-reset"
MAX_AGE_SEGUNDOS = 60 * 60  # 1 hora


def generar_token(usuario: Usuario) -> str:
    payload = {
        "uid": usuario.id,
        "h":   usuario.password_hash[-16:],
    }
    return signing.dumps(payload, salt=SALT)


def validar_token(token: str):
    """
    Devuelve el Usuario si el token es válido (firma OK, no expiró, y la
    contraseña no cambió desde que se generó), o None si no.
    """
    try:
        payload = signing.loads(token, salt=SALT, max_age=MAX_AGE_SEGUNDOS)
    except (BadSignature, SignatureExpired):
        return None

    try:
        usuario = Usuario.objects.get(pk=payload.get("uid"))
    except Usuario.DoesNotExist:
        return None

    if usuario.password_hash[-16:] != payload.get("h"):
        return None

    if not usuario.activo:
        return None

    return usuario
