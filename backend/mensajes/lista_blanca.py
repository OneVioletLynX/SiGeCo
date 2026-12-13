"""
Lista blanca de destinatarios, para trabajar con datos reales sin que un
envío de prueba le llegue a un alumno.

Si MENSAJERIA_SOLO_A (backend/.env) tiene valores, solo se manda correo o
WhatsApp a esas direcciones y números; cualquier otro destinatario se rechaza
antes de salir. Vacía o ausente: sin restricción (uso normal del sistema).

Formato: valores separados por coma. Los que llevan '@' son correos; el resto,
teléfonos (con o sin +54 9, con el código de área).
    MENSAJERIA_SOLO_A=persona@gmail.com, 3472 123456
Un correo permitido habilita también sus alias con '+' (persona+algo@gmail.com).
"""
import re

from django.conf import settings

MOTIVO_BLOQUEO = (
    "Bloqueado: el destinatario no está en la lista de destinatarios "
    "permitidos (MENSAJERIA_SOLO_A)."
)


def _entradas():
    return getattr(settings, 'MENSAJERIA_SOLO_A', None) or []


def activa():
    return bool(_entradas())


def _normalizar_correo(email):
    email = str(email or '').strip().lower()
    local, arroba, dominio = email.partition('@')
    if not arroba or not local or not dominio:
        return ''
    return f"{local.split('+', 1)[0]}@{dominio}"


def _normalizar_numero(numero):
    digitos = re.sub(r'\D', '', str(numero or ''))
    if not digitos:
        return ''
    if digitos.startswith('549'):
        return digitos
    if digitos.startswith('54'):
        return '549' + digitos[2:]
    return '549' + digitos


def correo_permitido(email):
    if not activa():
        return True
    normalizado = _normalizar_correo(email)
    if not normalizado:
        return False
    return normalizado in {_normalizar_correo(e) for e in _entradas() if '@' in e}


def numero_permitido(numero):
    """`numero` completo, con código de área (como lo arma formatear_numero_argentina)."""
    if not activa():
        return True
    normalizado = _normalizar_numero(numero)
    if not normalizado:
        return False
    return normalizado in {_normalizar_numero(e) for e in _entradas() if '@' not in e}
