from django.db import models
from alumnos.models import Alumno
from carreras.models import Carrera


class PlantillaEmail(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    asunto = models.CharField(max_length=255)
    cuerpo_html = models.TextField(
        help_text="HTML con placeholders tipo {{ nombre }}, {{ apellido }}, {{ carrera }}, {{ monto_adeudado }}"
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
    descripcion = models.CharField(max_length=255)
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
    email = models.EmailField()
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
        return f"Mensaje #{self.mensaje_id} -> {self.email} ({self.estado})"
