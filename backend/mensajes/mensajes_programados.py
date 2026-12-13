import logging
import re
from collections import Counter
from datetime import timedelta

from django.template import Context, Template
from django.utils import timezone
from django.utils.html import escape, linebreaks

from auditoria.models import registrar_log
from . import bajas
from .destinatarios import (
    ID_ESTADO_ACTIVO, LIMITE_CORREOS_DIARIO, cupo_restante_hoy, cuotas_en_deuda, formatear_importe,
    texto_cuotas_adeudadas, texto_vencimiento,
)
from .enviar_correo import abrir_conexion, enviar_correo, nombre_remitente
from .enviar_whatsapp import enviar_whatsapp_a_numero, whatsapp_automatico
from .models import Mensaje, MensajeAdjunto, MensajeEnvio

logger = logging.getLogger(__name__)

# Variables que se pueden usar en el cuerpo del mensaje, en el asunto y en las
# plantillas, con el texto del botón que las inserta en la pantalla.
VARIABLES = {
    'nombre': 'Nombre',
    'apellido': 'Apellido',
    'carrera': 'Carrera',
    'legajo': 'Legajo',
    'monto_adeudado': 'Monto adeudado',
    'cuotas_adeudadas': 'Cuotas que debe',
    'vencimiento': 'Vencimiento',
    'email': 'Email',
}

# Un programado que sale más de esto después de su hora se marca como atrasado (MSJ-06).
MINUTOS_DEMORA = 5

_USA_MENSAJE = re.compile(r'{{\s*mensaje\s*}}')


def carreras_del_alumno(alumno):
    """Nombres de las carreras que cursa (las activas; si no tiene, todas), para usar en el texto."""
    cursadas = list(alumno.carreras_cursadas.select_related('carrera').order_by('carrera__descripcion'))
    activas = [c for c in cursadas if c.id_estado_id == ID_ESTADO_ACTIVO]
    nombres = []
    for c in (activas or cursadas):
        if c.carrera.descripcion not in nombres:
            nombres.append(c.carrera.descripcion)
    return ' y '.join(nombres)


def contexto_alumno(alumno):
    cuotas = cuotas_en_deuda(alumno)
    return {
        'nombre': alumno.nombre,
        'apellido': alumno.apellido,
        'email': alumno.email or '',
        'legajo': alumno.legajo or '',
        'carrera': carreras_del_alumno(alumno),
        # Con el signo y los decimales (design.md §12): "$ 80.000,00"
        'monto_adeudado': formatear_importe(sum((c.saldo for c in cuotas), 0)),
        'cuotas_adeudadas': texto_cuotas_adeudadas(cuotas),
        'vencimiento': texto_vencimiento(cuotas),
    }


def texto_personalizado(mensaje, alumno, contexto=None):
    """Cuerpo del mensaje con sus variables ({{ nombre }}, {{ monto_adeudado }}…)
    reemplazadas para ese alumno. Es texto plano: no se escapa."""
    contexto = contexto if contexto is not None else contexto_alumno(alumno)
    texto = Template(mensaje.descripcion).render(Context(contexto, autoescape=False))
    # render() devuelve un texto marcado como "seguro"; se devuelve como texto común
    # para que, al insertarlo en una plantilla HTML ({{ mensaje }}), sí se escape.
    return texto.encode('utf-8').decode('utf-8')


def _pie(alumno):
    """Pie del correo con el enlace para no recibir más mensajes (MSJ-18).
    Devuelve (texto, html, url)."""
    url = bajas.url_baja(alumno.pk)
    instituto = nombre_remitente() or 'el instituto'
    texto = (f"\n\n--\nRecibís este correo porque sos alumno de {instituto}. "
             f"Si no querés recibir más mensajes, entrá a este enlace: {url}")
    html = (f'<hr style="border:0;border-top:1px solid #e5e7eb;margin:24px 0 12px">'
            f'<p style="font-size:12px;color:#6b7280">Recibís este correo porque sos alumno de '
            f'{escape(instituto)}. Si no querés recibir más mensajes, '
            f'<a href="{escape(url)}">hacé clic acá</a>.</p>')
    return texto, html, url


def _renderizar(mensaje, alumno, con_pie=True):
    """
    Devuelve (asunto, texto_plano, html|None, url_baja|None) del correo para el alumno.

    Sin saludo automático (MSJ-01): el saludo lo escribe quien redacta, con
    las variables. Si la plantilla no incluye {{ mensaje }}, el texto escrito
    se agrega al final (antes se perdía, MSJ-07).
    """
    contexto = contexto_alumno(alumno)
    cuerpo = texto_personalizado(mensaje, alumno, contexto)
    pie_texto, pie_html, url = _pie(alumno) if con_pie else ('', '', None)
    texto = f"{cuerpo}{pie_texto}"

    asunto_tpl = mensaje.titulo
    html = None
    if mensaje.plantilla_id:
        plantilla = mensaje.plantilla
        asunto_tpl = plantilla.asunto
        # {{ mensaje }}: el texto escrito en "Cuerpo del mensaje", para ubicarlo dentro de la plantilla.
        html = Template(plantilla.cuerpo_html).render(Context(dict(contexto, mensaje=cuerpo)))
        if not _USA_MENSAJE.search(plantilla.cuerpo_html):
            html += linebreaks(cuerpo, autoescape=True)
        html += pie_html
    elif con_pie:
        # Sin plantilla también va una versión HTML, para que el enlace del pie sea clic.
        html = linebreaks(cuerpo, autoescape=True) + pie_html

    asunto = Template(asunto_tpl).render(Context(contexto, autoescape=False)).strip()
    return asunto, texto, html, url


def vista_previa(mensaje, alumno):
    """Cómo le llega el mensaje a un alumno (MSJ-11). WhatsApp: solo el texto."""
    if mensaje.tipo_envio == 'whatsapp':
        return {'asunto': '', 'texto': texto_personalizado(mensaje, alumno), 'html': None}
    asunto, texto, html, _ = _renderizar(mensaje, alumno)
    return {'asunto': asunto, 'texto': texto, 'html': html}


def _adjuntos_de(mensaje_id):
    """Los adjuntos de un mensaje, leídos una vez para todo el lote."""
    adjuntos = []
    for a in MensajeAdjunto.objects.filter(mensaje_id=mensaje_id):
        with a.archivo.open('rb') as f:
            adjuntos.append((a.nombre, f.read(), a.tipo))
    return adjuntos


def limpiar_adjuntos_huerfanos(horas=24):
    """Borra los adjuntos que se subieron y nunca se usaron en un mensaje."""
    limite = timezone.now() - timedelta(hours=horas)
    borrados = 0
    for a in MensajeAdjunto.objects.filter(mensaje__isnull=True, fecha__lt=limite):
        a.delete()   # el archivo lo borra la señal post_delete
        borrados += 1
    return borrados


def _tomar(envio):
    """Toma la fila para enviarla ('pendiente' -> 'procesando'). Si otro proceso
    ya la tomó devuelve False: así nunca sale dos veces el mismo mensaje."""
    return bool(MensajeEnvio.objects.filter(pk=envio.pk, estado='pendiente').update(estado='procesando'))


def _cerrar(envio, exito, error=None):
    envio.intentos += 1
    if exito:
        envio.estado = 'enviado'
        envio.error = None
        envio.fecha_envio = timezone.now()
    else:
        envio.estado = 'fallido'
        envio.error = error
    envio.save(update_fields=['estado', 'error', 'intentos', 'fecha_envio'])


def procesar_mensaje(mensaje_id):
    """Procesa lo pendiente de un mensaje por el canal que le corresponde."""
    tipo = Mensaje.objects.filter(pk=mensaje_id).values_list('tipo_envio', flat=True).first()
    if tipo == 'whatsapp':
        procesar_whatsapp_pendientes(mensaje_id=mensaje_id)
    elif tipo == 'correo':
        procesar_envios_pendientes(mensaje_id=mensaje_id)


def procesar_envios_pendientes(mensaje_id=None):
    """
    Procesa los envíos de CORREO en estado 'pendiente'.
    Si se pasa mensaje_id, procesa solo las de ese mensaje (envío instantáneo);
    si no, procesa todas las pendientes de correo cuyo Mensaje ya haya llegado a su
    fecha_envio (llamado por el poller cada 60s). Eso incluye los programados y
    también lo que quedó sin mandar de un instantáneo: el excedente del cupo
    diario, los envíos regenerados al editar o un lote cortado por un reinicio.

    Cada fila se toma con un UPDATE condicional ('pendiente' -> 'procesando')
    antes de enviarla, así dos procesos simultáneos nunca mandan el mismo correo.
    """
    envios_qs = MensajeEnvio.objects.filter(
        estado='pendiente', mensaje__tipo_envio='correo',
    ).select_related('mensaje', 'alumno')

    if mensaje_id is not None:
        envios_qs = envios_qs.filter(mensaje_id=mensaje_id)
    else:
        envios_qs = envios_qs.filter(mensaje__fecha_envio__lte=timezone.now())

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
    con_baja = bajas.ids_con_baja({envio.alumno_id for envio in envios if envio.alumno_id})
    adjuntos = {}

    try:
        connection.open()
    except Exception as e:
        logger.exception("No se pudo abrir la conexión SMTP: %s", e)
        for envio in envios:
            MensajeEnvio.objects.filter(pk=envio.pk, estado='pendiente').update(
                estado='fallido', error=f"Error de conexión SMTP: {e}", intentos=envio.intentos + 1,
            )
        for mid in mensajes_tocados:
            _actualizar_estado_mensaje(mid)
        return

    try:
        for envio in envios:
            if not _tomar(envio):
                continue

            if not envio.alumno or not envio.email:
                _cerrar(envio, False, 'Alumno sin email registrado.')
                continue

            # Pidió la baja después de que se armó el mensaje (MSJ-18)
            if envio.alumno_id in con_baja:
                _cerrar(envio, False, bajas.MOTIVO_BAJA)
                continue

            try:
                asunto, texto, html, url_baja = _renderizar(envio.mensaje, envio.alumno)
                if envio.mensaje_id not in adjuntos:
                    adjuntos[envio.mensaje_id] = _adjuntos_de(envio.mensaje_id)
            except Exception as e:
                # Una plantilla mal escrita no puede trabar el lote ni dejar el
                # mensaje en 'procesando': este envío falla y se sigue con el resto.
                logger.exception("Error armando el correo del envío #%s: %s", envio.pk, e)
                _cerrar(envio, False, f"Error en la plantilla o en un adjunto: {e}")
                continue

            exito, error = enviar_correo(
                envio.email, asunto, texto, contenido_html=html, connection=connection,
                adjuntos=adjuntos[envio.mensaje_id],
                encabezados={'List-Unsubscribe': f'<{url_baja}>'} if url_baja else None,
            )
            _cerrar(envio, exito, error)
    finally:
        connection.close()

    for mid in mensajes_tocados:
        _actualizar_estado_mensaje(mid)


def procesar_whatsapp_pendientes(mensaje_id=None):
    """
    Envío AUTOMÁTICO de WhatsApp (solo con Twilio configurado; si no, los
    envíos quedan 'pendiente' y se mandan a mano desde la lista de envío).
    Misma mecánica que el correo: cada fila se toma antes de enviarla.
    """
    if not whatsapp_automatico():
        return

    envios_qs = MensajeEnvio.objects.filter(
        estado='pendiente', mensaje__tipo_envio='whatsapp',
    ).select_related('mensaje', 'alumno')
    if mensaje_id is not None:
        envios_qs = envios_qs.filter(mensaje_id=mensaje_id)
    else:
        envios_qs = envios_qs.filter(mensaje__fecha_envio__lte=timezone.now())

    envios = list(envios_qs)
    if not envios:
        return

    logger.info("Procesando %s envíos de WhatsApp pendientes.", len(envios))
    mensajes_tocados = {envio.mensaje_id for envio in envios}

    con_baja = bajas.ids_con_baja({envio.alumno_id for envio in envios if envio.alumno_id})
    for envio in envios:
        if not _tomar(envio):
            continue
        if not envio.alumno or not envio.telefono:
            _cerrar(envio, False, 'Alumno sin teléfono completo.')
            continue
        if envio.alumno_id in con_baja:
            _cerrar(envio, False, bajas.MOTIVO_BAJA)
            continue
        try:
            texto = texto_personalizado(envio.mensaje, envio.alumno)
        except Exception as e:
            logger.exception("Error armando el WhatsApp del envío #%s: %s", envio.pk, e)
            _cerrar(envio, False, f"Error en el texto del mensaje: {e}")
            continue
        exito, error = enviar_whatsapp_a_numero(envio.telefono, texto)
        _cerrar(envio, exito, error)

    for mid in mensajes_tocados:
        _actualizar_estado_mensaje(mid)


def recuperar_envios_interrumpidos():
    """Al arrancar el servidor: lo que quedó 'procesando' es de un lote que se
    cortó a mitad (reinicio). Vuelve a 'pendiente' para que el poller lo retome."""
    recuperados = MensajeEnvio.objects.filter(estado='procesando').update(estado='pendiente')
    if recuperados:
        logger.warning("Se recuperaron %s envíos interrumpidos por un reinicio.", recuperados)
    return recuperados


def _actualizar_estado_mensaje(mensaje_id):
    """Recalcula el estado del Mensaje a partir de sus envíos y, si llegó a un
    estado final, deja el log del resultado."""
    estados = list(MensajeEnvio.objects.filter(mensaje_id=mensaje_id).values_list('estado', flat=True))
    if not estados:
        return

    mensaje = Mensaje.objects.filter(pk=mensaje_id).only(
        'id', 'titulo', 'tipo_envio', 'estado_envio', 'en_programado', 'fecha_envio',
        'creado_por_id', 'creado_por_nombre'
    ).first()
    if not mensaje:
        return

    if any(e in ('pendiente', 'procesando') for e in estados):
        # Todavía quedan por procesar. En un WhatsApp asistido (o si se deshizo
        # una marca de "enviado") el mensaje vuelve a figurar como pendiente.
        if mensaje.tipo_envio == 'whatsapp' and not whatsapp_automatico() and mensaje.estado_envio != 'pendiente':
            Mensaje.objects.filter(pk=mensaje_id).update(estado_envio='pendiente', fecha_modificacion=timezone.now())
        return

    if all(e == 'enviado' for e in estados):
        nuevo_estado = 'enviado'
    elif all(e == 'fallido' for e in estados):
        nuevo_estado = 'fallido'
    else:
        nuevo_estado = 'parcial'

    if mensaje.estado_envio == nuevo_estado:
        return   # ya estaba cerrado así: no repetir el log

    Mensaje.objects.filter(pk=mensaje_id).update(
        estado_envio=nuevo_estado, fecha_modificacion=timezone.now()
    )

    # Log del resultado final del lote. Cubre el envío instantáneo, el
    # programado (poller de apps.py), el reintento de fallidos y el WhatsApp
    # asistido: todos pasan por este mismo punto.
    counts = Counter(estados)
    canal = 'WhatsApp' if mensaje.tipo_envio == 'whatsapp' else 'correo'
    demora = demora_minutos(mensaje)
    resultado_log = {'enviado': 'ok', 'fallido': 'error', 'parcial': 'parcial'}[nuevo_estado]
    registrar_log(
        'mensajeria', 'envio_whatsapp' if mensaje.tipo_envio == 'whatsapp' else 'envio_correo',
        f"Envío de {canal} '{mensaje.titulo}': {counts.get('enviado', 0)} enviados, "
        f"{counts.get('fallido', 0)} fallidos de {len(estados)}",
        usuario_id=mensaje.creado_por_id, usuario_nombre=mensaje.creado_por_nombre,
        referencia_id=mensaje.id, resultado=resultado_log,
        detalle={
            'total': len(estados),
            'enviados': counts.get('enviado', 0),
            'fallidos': counts.get('fallido', 0),
            'programado': mensaje.en_programado,
            'minutos_de_demora': demora,
        },
    )


def demora_minutos(mensaje):
    """
    Programados (MSJ-06): minutos entre la hora programada y el primer envío
    que salió, si pasan de MINUTOS_DEMORA (el robot vive dentro del servidor:
    con la máquina apagada, sale cuando se vuelve a prender). Si todavía no
    salió y ya pasó la hora, los minutos de atraso hasta ahora. None si salió
    a tiempo o no es un programado.
    """
    if not mensaje.en_programado or not mensaje.fecha_envio:
        return None
    primero = (MensajeEnvio.objects.filter(mensaje_id=mensaje.pk, fecha_envio__isnull=False)
               .order_by('fecha_envio').values_list('fecha_envio', flat=True).first())
    if primero is None:
        hay_pendientes = MensajeEnvio.objects.filter(
            mensaje_id=mensaje.pk, estado__in=('pendiente', 'procesando')).exists()
        if not hay_pendientes:
            return None
        primero = timezone.now()
    minutos = int((primero - mensaje.fecha_envio).total_seconds() // 60)
    return minutos if minutos > MINUTOS_DEMORA else None


if __name__ == "__main__":
    import os
    import sys

    import django

    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
    django.setup()

    procesar_envios_pendientes()
    procesar_whatsapp_pendientes()
