# mensajes/enviar_whatsapp.py
from twilio.rest import Client
from django.conf import settings
import logging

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

    # Número final para Twilio
    return f"+549{prefijo}{telefono}"


def enviar_whatsapp(prefijo, telefono, cuerpo_mensaje):
    """
    Envía el mensaje usando las credenciales de settings.py
    """
    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

        # Formatear número
        numero_final = formatear_numero_argentina(prefijo, telefono)

        if not numero_final:
            logger.warning("Número inválido para WhatsApp: prefijo=%s telefono=%s", prefijo, telefono)
            return False

        message = client.messages.create(
            body=cuerpo_mensaje,
            from_=f'whatsapp:{settings.TWILIO_WHATSAPP_NUMBER}',
            to=f'whatsapp:{numero_final}'
        )

        logger.info("WhatsApp enviado a %s SID: %s", numero_final, message.sid)
        return True

    except Exception as e:
        # Nunca usar print() con emojis acá: en consola Windows (cp1252) un
        # UnicodeEncodeError tapaba el error real y tiraba abajo el request
        # entero con un 500 en vez de solo marcar este envío como fallido.
        logger.exception("Error Twilio enviando WhatsApp a prefijo=%s telefono=%s: %s", prefijo, telefono, e)
        return False