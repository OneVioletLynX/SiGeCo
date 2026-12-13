from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from alumnos.models import Alumno
from carreras.models import Carrera


class PlantillaEmail(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    asunto = models.CharField(max_length=255)
    cuerpo_html = models.TextField(
        help_text="HTML con variables (ver mensajes_programados.VARIABLES) y {{ mensaje }}"
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'mensajes_plantilla'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Mensaje(models.Model):
    TIPO_ENVIO_CHOICES = [
        ('correo', 'Correo'),
        ('whatsapp', 'WhatsApp'),
    ]

    ESTADO_ENVIO_CHOICES = [
        ('pendiente', 'Pendiente'),
        ('procesando', 'Procesando'),
        ('enviado', 'Enviado'),
        ('parcial', 'Enviado parcialmente'),
        ('fallido', 'Fallido'),
    ]

    titulo = models.CharField(max_length=255)
    descripcion = models.TextField()
    fecha_envio = models.DateTimeField(null=True, blank=True)
    tipo_envio = models.CharField(max_length=20, choices=TIPO_ENVIO_CHOICES)

    # Nuevas columnas
    en_programado = models.BooleanField(default=False)
    estado_envio = models.CharField(
        max_length=20,
        choices=ESTADO_ENVIO_CHOICES,
        default='pendiente'
    )

    # Relaciones con usuarios (solo guardamos IDs)
    destino_deudores = models.JSONField(default=list, blank=True)   # lista de IDs de alumnos seleccionados manualmente
    destino_carrera = models.JSONField(default=list, blank=True)    # lista de IDs de carreras

    # Filtros adicionales de destinatarios (deudores, egresados, ingresantes, localidad)
    filtros = models.JSONField(default=dict, blank=True)

    plantilla = models.ForeignKey(
        PlantillaEmail,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mensajes'
    )

    # Snapshot de quién lo creó — el envío real (correo) se procesa en un hilo
    # aparte o en el poller programado de apps.py, sin request disponible, así
    # que no se puede leer request.user ahí para el log de resultado.
    creado_por_id     = models.IntegerField(null=True, blank=True)
    creado_por_nombre = models.CharField(max_length=200, blank=True)

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_modificacion = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mensajes'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return self.titulo


class MensajeEnvio(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'),
        # Tomado por un proceso de envío: evita que dos procesos manden el mismo correo.
        ('procesando', 'Procesando'),
        ('enviado', 'Enviado'),
        ('fallido', 'Fallido'),
    ]

    mensaje = models.ForeignKey(
        Mensaje,
        on_delete=models.CASCADE,
        related_name='envios'
    )
    alumno = models.ForeignKey(
        Alumno,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mensajes_envios'
    )
    # Contacto al momento de crear el envío, según el canal del mensaje:
    # email para correo, número completo (549 + área + número) para WhatsApp.
    email = models.EmailField(blank=True, default='')
    telefono = models.CharField(max_length=20, blank=True, default='')
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='pendiente')
    error = models.TextField(null=True, blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    fecha_envio = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'mensajes_envio'
        indexes = [
            models.Index(fields=['mensaje', 'estado']),
        ]

    def __str__(self):
        return f"Mensaje #{self.mensaje_id} -> {self.email or self.telefono} ({self.estado})"


class MensajeAdjunto(models.Model):
    """
    Archivo adjunto a un correo (MSJ-17). Se sube antes de guardar el mensaje
    (queda sin mensaje) y se vincula al crearlo o editarlo. Los que quedan sin
    vincular más de un día los borra el robot de Mensajería.
    """
    mensaje = models.ForeignKey(
        Mensaje,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='adjuntos'
    )
    archivo = models.FileField(upload_to='mensajes/%Y/%m/')
    nombre = models.CharField(max_length=255)
    tamanio = models.PositiveIntegerField(default=0)
    tipo = models.CharField(max_length=100, blank=True, default='')
    subido_por_id = models.IntegerField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'mensajes_adjunto'
        ordering = ['id']

    def __str__(self):
        return self.nombre


class BajaMensajeria(models.Model):
    """
    Alumno que no recibe mensajes de Mensajería (MSJ-18). Lo pide el alumno
    con el enlace del pie del correo, o lo carga el personal desde la ficha.
    No afecta los comprobantes de pago que se mandan desde Cobros.
    """
    ORIGEN_CHOICES = [
        ('alumno', 'Lo pidió el alumno desde el correo'),
        ('personal', 'Lo cargó el personal'),
    ]

    alumno = models.OneToOneField(
        Alumno,
        on_delete=models.CASCADE,
        related_name='baja_mensajeria'
    )
    fecha = models.DateTimeField(auto_now_add=True)
    origen = models.CharField(max_length=20, choices=ORIGEN_CHOICES)
    registrado_por = models.CharField(max_length=200, blank=True, default='')

    class Meta:
        db_table = 'mensajes_baja'

    def __str__(self):
        return f"Baja de mensajería: alumno #{self.alumno_id}"


@receiver(post_delete, sender=MensajeAdjunto)
def _borrar_archivo_del_adjunto(sender, instance, **kwargs):
    """Al borrar el adjunto (o su mensaje) se borra también el archivo."""
    if instance.archivo:
        instance.archivo.delete(save=False)
