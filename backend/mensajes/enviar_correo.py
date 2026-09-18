import logging
import time

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

logger = logging.getLogger(__name__)


def enviar_correo(destinatario, asunto, contenido_texto, contenido_html=None, connection=None, max_retries=2, pause=1):
    """
    Envía un correo a un destinatario con asunto y contenido (texto plano, con HTML opcional).
    Usa el backend SMTP configurado en settings (EMAIL_HOST_USER / EMAIL_HOST_PASSWORD via .env).
    Si se pasa `connection`, la reutiliza en vez de abrir una conexión SMTP nueva (para envíos masivos).
    Devuelve (True, None) si fue exitoso, (False, error) si falla.
    """
    last_error = None
    for attempt in range(1, max_retries + 2):
        try:
            email = EmailMultiAlternatives(
                subject=asunto,
                body=contenido_texto,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[destinatario],
                connection=connection,
            )
            if contenido_html:
                email.attach_alternative(contenido_html, "text/html")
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
