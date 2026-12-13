import logging
import threading

from .bajas import ids_con_baja
from .destinatarios import resolver_alumnos
from .enviar_whatsapp import formatear_numero_argentina, whatsapp_automatico
from .models import MensajeEnvio

logger = logging.getLogger(__name__)


def crear_envios(mensaje, destino_deudores=None, destino_carrera=None, filtros=None):
    """
    Resuelve destinatarios y crea una fila MensajeEnvio ('pendiente') por cada
    uno que tenga contacto para el canal del mensaje: email para correo, número
    completo (código de área + teléfono) para WhatsApp. Devuelve cuántas creó.
    """
    destinatarios = resolver_alumnos(destino_deudores, destino_carrera, filtros)
    # Quien pidió no recibir mensajes no recibe nada de Mensajería (MSJ-18)
    con_baja = ids_con_baja()

    envios = []
    sin_contacto = 0
    for alumno in destinatarios:
        if alumno.pk in con_baja:
            continue
        if mensaje.tipo_envio == 'whatsapp':
            numero = formatear_numero_argentina(alumno.prefijo, alumno.telefono)
            if numero:
                envios.append(MensajeEnvio(mensaje=mensaje, alumno=alumno, telefono=numero.lstrip('+')))
            else:
                sin_contacto += 1
        elif alumno.email:
            envios.append(MensajeEnvio(mensaje=mensaje, alumno=alumno, email=alumno.email))
        else:
            sin_contacto += 1

    MensajeEnvio.objects.bulk_create(envios)

    if sin_contacto:
        logger.warning("Mensaje #%s: %s alumno(s) sin contacto para %s, no se les creó envío.",
                       mensaje.id, sin_contacto, mensaje.tipo_envio)

    return len(envios)


def envio_en_segundo_plano(mensaje):
    """True si este mensaje lo manda el sistema solo (correo, o WhatsApp con
    Twilio configurado). Un WhatsApp sin Twilio se envía a mano desde la
    lista de envío."""
    return mensaje.tipo_envio == 'correo' or whatsapp_automatico()


def lanzar_procesamiento(mensaje_id):
    """Procesa los envíos pendientes de un mensaje en un hilo aparte, para no
    bloquear el request HTTP con el envío secuencial."""
    def worker():
        from .mensajes_programados import procesar_mensaje
        try:
            procesar_mensaje(mensaje_id)
        except Exception:
            logger.exception("Error procesando el envío del mensaje #%s", mensaje_id)

    threading.Thread(target=worker, daemon=True).start()


def enviar_mensaje_instantaneo(mensaje, alumnos_destino=None, carreras_destino=None, filtros=None):
    """
    Crea los envíos de un mensaje instantáneo y deja el mensaje en el estado
    que corresponde:
      - sin destinatarios con contacto  -> 'fallido'
      - lo manda el sistema             -> 'procesando' (y arranca el hilo)
      - WhatsApp asistido               -> 'pendiente' (se envía desde la lista)
    Devuelve la cantidad de envíos creados.
    """
    total = crear_envios(mensaje, destino_deudores=alumnos_destino, destino_carrera=carreras_destino, filtros=filtros)

    if total == 0:
        logger.info("Mensaje #%s: no se encontraron destinatarios válidos.", mensaje.id)
        mensaje.estado_envio = 'fallido'
        mensaje.save(update_fields=['estado_envio'])
        return 0

    if envio_en_segundo_plano(mensaje):
        mensaje.estado_envio = 'procesando'
        mensaje.save(update_fields=['estado_envio'])
        lanzar_procesamiento(mensaje.id)
    else:
        mensaje.estado_envio = 'pendiente'
        mensaje.save(update_fields=['estado_envio'])

    return total
