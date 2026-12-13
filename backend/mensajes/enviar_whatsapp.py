# mensajes/enviar_whatsapp.py
"""
Envío de WhatsApp.

Hay dos formas de enviar, según la configuración:

- Asistido (por defecto): el sistema arma la lista de envío y la persona que
  opera abre cada conversación desde su propio WhatsApp con el texto listo
  (link wa.me). No necesita cuenta ni número registrado.
- Automático: si están cargadas las credenciales de Twilio en backend/.env
  (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_NUMBER), los mensajes
  salen solos desde ese número.
"""
import logging

from django.conf import settings

from . import lista_blanca

logger = logging.getLogger(__name__)


def formatear_numero_argentina(prefijo, telefono):
    """
    Combina prefijo + teléfono y devuelve formato E.164 para WhatsApp:
    +549{prefijo}{telefono}

    Reglas Argentina:
    - eliminar 0 del prefijo si existe (0351 → 351)
    - eliminar el 15 si el número lo incluye (15551234 → 5551234)
    - agregar +54 9 al inicio
    """

    if not prefijo or not telefono:
        return None

    prefijo = str(prefijo).strip()
    telefono = str(telefono).strip()

    # Sacar 0 inicial del prefijo
    if prefijo.startswith("0"):
        prefijo = prefijo[1:]

    # Sacar el 15 del teléfono si lo tiene
    if telefono.startswith("15") and len(telefono) > 8:
        telefono = telefono[2:]

    if not prefijo or not telefono:
        return None

    return f"+549{prefijo}{telefono}"


def whatsapp_automatico():
    """True si hay credenciales de Twilio: los WhatsApp salen solos."""
    return all(
        getattr(settings, nombre, '')
        for nombre in ('TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN', 'TWILIO_WHATSAPP_NUMBER')
    )


def enviar_whatsapp_a_numero(numero, cuerpo_mensaje):
    """
    Envía por Twilio a un número completo (con o sin '+').
    Devuelve (True, None) o (False, motivo).
    """
    numero = '+' + str(numero or '').lstrip('+')
    if len(numero) < 8:
        return False, "Número de teléfono incompleto."

    if not lista_blanca.numero_permitido(numero):
        logger.warning("WhatsApp a %s no enviado: fuera de la lista de destinatarios permitidos.", numero)
        return False, lista_blanca.MOTIVO_BLOQUEO

    if not whatsapp_automatico():
        return False, "El envío automático de WhatsApp no está configurado."

    try:
        from twilio.rest import Client

        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        message = client.messages.create(
            body=cuerpo_mensaje,
            from_=f'whatsapp:{settings.TWILIO_WHATSAPP_NUMBER}',
            to=f'whatsapp:{numero}',
        )
        logger.info("WhatsApp enviado a %s SID: %s", numero, message.sid)
        return True, None

    except Exception as e:
        # Nunca usar print() con emojis acá: en consola Windows (cp1252) un
        # UnicodeEncodeError tapaba el error real y tiraba abajo el request
        # entero con un 500 en vez de solo marcar este envío como fallido.
        logger.exception("Error Twilio enviando WhatsApp a %s: %s", numero, e)
        return False, str(e)
