import logging
import threading

from .destinatarios import resolver_alumnos
from .models import MensajeEnvio

logger = logging.getLogger(__name__)


def crear_envios(mensaje, destino_deudores=None, destino_carrera=None, filtros=None):
    """Resuelve destinatarios y crea las filas MensajeEnvio (estado 'pendiente') para un mensaje de correo."""
    destinatarios = resolver_alumnos(destino_deudores, destino_carrera, filtros)

    envios = [
        MensajeEnvio(mensaje=mensaje, alumno=alumno, email=alumno.email)
        for alumno in destinatarios if alumno.email
    ]
    MensajeEnvio.objects.bulk_create(envios)

    sin_email = destinatarios.filter(email__isnull=True).count() + destinatarios.filter(email='').count()
    if sin_email:
        logger.warning("Mensaje #%s: %s alumno(s) sin email, no se les creó envío.", mensaje.id, sin_email)

    return len(envios)


def enviar_mensaje_instantaneo(mensaje, alumnos_destino=None, carreras_destino=None, filtros=None):
    """
    Crea los envíos pendientes y dispara el procesamiento en un hilo aparte,
    para no bloquear el request HTTP con el envío secuencial de correos.
    """
    total = crear_envios(mensaje, destino_deudores=alumnos_destino, destino_carrera=carreras_destino, filtros=filtros)

    if total == 0:
        logger.info("Mensaje #%s: no se encontraron destinatarios válidos.", mensaje.id)
        mensaje.estado_envio = 'fallido'
        mensaje.save(update_fields=['estado_envio'])
        return

    def worker():
        from .mensajes_programados import procesar_envios_pendientes
        try:
            procesar_envios_pendientes(mensaje_id=mensaje.id)
        except Exception:
            logger.exception("Error procesando envío instantáneo del mensaje #%s", mensaje.id)

    threading.Thread(target=worker, daemon=True).start()
