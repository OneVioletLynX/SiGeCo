import logging
import time
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

from . import lista_blanca

logger = logging.getLogger(__name__)


def nombre_remitente():
    """Nombre que ve quien recibe el correo (MSJ-02): EMAIL_REMITENTE_NOMBRE
    del .env o, si no está, el nombre del instituto de Configuración."""
    if getattr(settings, 'EMAIL_REMITENTE_NOMBRE', ''):
        return settings.EMAIL_REMITENTE_NOMBRE
    try:
        from config.models import ConfigInstituto
        config = ConfigInstituto.objects.only('nombre').first()
        if config and config.nombre:
            return config.nombre
    except Exception:
        logger.warning("No se pudo leer el nombre del instituto para el remitente.")
    return ''


def remitente():
    """'Centro Universitario <cuenta@gmail.com>'; solo la dirección si no hay nombre.
    Un remitente con nombre ayuda a que el correo no caiga en Spam."""
    direccion = settings.DEFAULT_FROM_EMAIL or getattr(settings, 'EMAIL_HOST_USER', '')
    nombre = nombre_remitente()
    return formataddr((nombre, direccion)) if nombre and direccion else direccion


def enviar_correo(destinatario, asunto, contenido_texto, contenido_html=None, connection=None,
                  max_retries=2, pause=1, adjuntos=None, encabezados=None, from_email=None):
    """
    Envía un correo a un destinatario con asunto y contenido (texto plano, con HTML opcional).
    Usa el backend SMTP configurado en settings (EMAIL_HOST_USER / EMAIL_HOST_PASSWORD via .env).
    Si se pasa `connection`, la reutiliza en vez de abrir una conexión SMTP nueva (para envíos masivos).
    `adjuntos`: lista de (nombre, contenido en bytes, tipo MIME).
    `encabezados`: encabezados extra (p. ej. List-Unsubscribe).
    Devuelve (True, None) si fue exitoso, (False, error) si falla.
    """
    if not lista_blanca.correo_permitido(destinatario):
        logger.warning("Correo a %s no enviado: fuera de la lista de destinatarios permitidos.", destinatario)
        return False, lista_blanca.MOTIVO_BLOQUEO

    desde = from_email or remitente()
    last_error = None
    for attempt in range(1, max_retries + 2):
        try:
            email = EmailMultiAlternatives(
                subject=asunto,
                body=contenido_texto,
                from_email=desde,
                to=[destinatario],
                connection=connection,
                headers=encabezados or None,
            )
            if contenido_html:
                email.attach_alternative(contenido_html, "text/html")
            for nombre, contenido, tipo in (adjuntos or []):
                email.attach(nombre, contenido, tipo or None)
            email.send()
            logger.info("Correo enviado a %s (intento %s)", destinatario, attempt)
            return True, None
        except Exception as e:
            last_error = e
            logger.exception("Error enviando a %s en intento %s: %s", destinatario, attempt, e)
            time.sleep(pause)
    return False, str(last_error)


def abrir_conexion():
    """Abre una única conexión SMTP para reutilizar en un envío masivo."""
    return get_connection()
