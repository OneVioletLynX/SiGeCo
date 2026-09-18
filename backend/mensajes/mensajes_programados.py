import logging
from collections import Counter

from django.template import Context, Template
from django.utils import timezone

from auditoria.models import registrar_log
from .destinatarios import LIMITE_CORREOS_DIARIO, cupo_restante_hoy, monto_adeudado
from .enviar_correo import abrir_conexion, enviar_correo
from .models import Mensaje, MensajeEnvio

logger = logging.getLogger(__name__)


def _renderizar(mensaje, alumno):
    """Devuelve (asunto, texto_plano, html|None) personalizado para el alumno."""
    contexto = {
        'nombre': alumno.nombre,
        'apellido': alumno.apellido,
        'email': alumno.email,
        'monto_adeudado': monto_adeudado(alumno),
    }

    texto = f"Hola {alumno.nombre} {alumno.apellido},\n\n{mensaje.descripcion}"

    if mensaje.plantilla_id:
        asunto = Template(mensaje.plantilla.asunto).render(Context(contexto))
        html = Template(mensaje.plantilla.cuerpo_html).render(Context(contexto))
        return asunto, texto, html

    return mensaje.titulo, texto, None


def procesar_envios_pendientes(mensaje_id=None):
    """
    Procesa filas MensajeEnvio en estado 'pendiente'.
    Si se pasa mensaje_id, procesa solo las de ese mensaje (envío instantáneo);
    si no, procesa todas las pendientes cuyo Mensaje ya haya llegado a su fecha_envio
    (envío programado, llamado por el poller cada 60s).
    """
    envios_qs = MensajeEnvio.objects.filter(estado='pendiente').select_related('mensaje', 'alumno')

    if mensaje_id is not None:
        envios_qs = envios_qs.filter(mensaje_id=mensaje_id)
    else:
        ahora = timezone.now()
        envios_qs = envios_qs.filter(
            mensaje__tipo_envio='correo',
            mensaje__en_programado=True,
            mensaje__fecha_envio__lte=ahora,
        )

    envios = list(envios_qs)
    if not envios:
        return

    # Cupo diario del SMTP (cuenta Gmail personal, ~500/día). Si el lote lo supera,
    # se manda lo que entra y el resto queda 'pendiente' para que el poller lo
    # retome al día siguiente (no se descarta ni se marca como fallido).
    cupo = cupo_restante_hoy()
    if cupo <= 0:
        logger.warning("Cupo diario de correos agotado (%s/día). Se pospone todo para mañana.", LIMITE_CORREOS_DIARIO)
        return
    if len(envios) > cupo:
        logger.warning(
            "Lote de %s envíos supera el cupo diario restante (%s). Se procesan %s y el resto queda pendiente.",
            len(envios), cupo, cupo,
        )
        envios = envios[:cupo]

    logger.info("Procesando %s envíos de correo pendientes.", len(envios))
    connection = abrir_conexion()
    mensajes_tocados = {envio.mensaje_id for envio in envios}

    try:
        connection.open()
    except Exception as e:
        logger.exception("No se pudo abrir la conexión SMTP: %s", e)
        for envio in envios:
            envio.estado = 'fallido'
            envio.error = f"Error de conexión SMTP: {e}"
            envio.intentos += 1
            envio.save(update_fields=['estado', 'error', 'intentos'])
        for mid in mensajes_tocados:
            _actualizar_estado_mensaje(mid)
        return

    try:
        for envio in envios:
            if not envio.alumno or not envio.email:
                envio.estado = 'fallido'
                envio.error = 'Alumno sin email registrado.'
                envio.intentos += 1
                envio.save(update_fields=['estado', 'error', 'intentos'])
                continue

            asunto, texto, html = _renderizar(envio.mensaje, envio.alumno)
            exito, error = enviar_correo(envio.email, asunto, texto, contenido_html=html, connection=connection)

            envio.intentos += 1
            if exito:
                envio.estado = 'enviado'
                envio.error = None
                envio.fecha_envio = timezone.now()
            else:
                envio.estado = 'fallido'
                envio.error = error
            envio.save(update_fields=['estado', 'error', 'intentos', 'fecha_envio'])
    finally:
        connection.close()

    for mid in mensajes_tocados:
        _actualizar_estado_mensaje(mid)


def _actualizar_estado_mensaje(mensaje_id):
    estados = list(MensajeEnvio.objects.filter(mensaje_id=mensaje_id).values_list('estado', flat=True))
    if not estados:
        return

    if all(e == 'enviado' for e in estados):
        nuevo_estado = 'enviado'
    elif all(e == 'fallido' for e in estados):
        nuevo_estado = 'fallido'
    elif any(e == 'pendiente' for e in estados):
        return  # todavía quedan por procesar
    else:
        nuevo_estado = 'parcial'

    Mensaje.objects.filter(pk=mensaje_id).update(
        estado_envio=nuevo_estado, fecha_modificacion=timezone.now()
    )

    # Log del resultado final del lote (única vez que se llega acá con un
    # estado terminal: enviado/fallido/parcial). Cubre por igual el envío
    # instantáneo, el programado (poller de apps.py) y el reintento de
    # fallidos — los tres pasan por este mismo punto.
    mensaje = Mensaje.objects.filter(pk=mensaje_id).only(
        'id', 'titulo', 'en_programado', 'creado_por_id', 'creado_por_nombre'
    ).first()
    if mensaje:
        counts = Counter(estados)
        resultado_log = {'enviado': 'ok', 'fallido': 'error', 'parcial': 'parcial'}[nuevo_estado]
        registrar_log(
            'mensajeria', 'envio_correo',
            f"Envío de correo '{mensaje.titulo}': {counts.get('enviado', 0)} enviados, "
            f"{counts.get('fallido', 0)} fallidos de {len(estados)}",
            usuario_id=mensaje.creado_por_id, usuario_nombre=mensaje.creado_por_nombre,
            referencia_id=mensaje.id, resultado=resultado_log,
            detalle={
                'total': len(estados),
                'enviados': counts.get('enviado', 0),
                'fallidos': counts.get('fallido', 0),
                'programado': mensaje.en_programado,
            },
        )


if __name__ == "__main__":
    import os
    import sys

    import django

    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
    django.setup()

    procesar_envios_pendientes()
