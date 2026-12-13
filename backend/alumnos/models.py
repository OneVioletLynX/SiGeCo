from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver


class Alumno(models.Model):

    id_alumno = models.AutoField(primary_key=True)

    legajo = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True
    )

    nombre = models.CharField(
        max_length=100
    )

    apellido = models.CharField(
        max_length=100
    )

    fecha_nacimiento = models.DateField(
        null=True,
        blank=True
    )

    dni = models.IntegerField(
        unique=True,
        null=True,
        blank=True
    )

    cuit = models.CharField(
        max_length=11,
        unique=True,
        blank=True,
        null=True
    )

    ciudad = models.ForeignKey(
        "geografia.Localidad",
        on_delete=models.PROTECT,
        db_column="ciudad",
        null=True,
        blank=True
    )

    direccion = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )

    numero = models.IntegerField(
        null=True,
        blank=True
    )

    piso = models.CharField(
        max_length=5,
        blank=True,
        null=True
    )

    departamento = models.CharField(
        max_length=10,
        blank=True,
        null=True
    )

    prefijo = models.IntegerField(
        null=True,
        blank=True
    )

    telefono = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    email = models.EmailField(
        unique=True,
        null=True,
        blank=True
    )

    GENERO_CHOICES = [
        ("F", "Femenino"),
        ("M", "Masculino"),
        ("X", "Otro"),
    ]

    genero = models.CharField(
        max_length=1,
        choices=GENERO_CHOICES,
        null=True,
        blank=True
    )

    # ALU-23: datos opcionales
    nacionalidad = models.CharField(max_length=60, null=True, blank=True)
    telefono_alternativo = models.CharField(max_length=30, null=True, blank=True)
    contacto_emergencia = models.CharField(max_length=100, null=True, blank=True)   # nombre y vínculo (tutor, madre...)
    telefono_emergencia = models.CharField(max_length=30, null=True, blank=True)
    observaciones = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "alumnos_alumno"
        ordering = ["apellido", "nombre"]
        verbose_name = "Alumno"
        verbose_name_plural = "Alumnos"

    def __str__(self):
        return f"{self.apellido}, {self.nombre}"


class DocumentoAlumno(models.Model):
    """ALU-28: documentación del alumno (DNI, título secundario, constancias).
    Los archivos van a la carpeta de adjuntos del sistema (MEDIA_ROOT,
    `ADJUNTOS_DIR` del .env, fuera de git) y solo se bajan con sesión desde la
    API: no hay una dirección pública."""
    TIPOS = [
        ('DNI', 'DNI'),
        ('TITULO', 'Título secundario'),
        ('CONSTANCIA', 'Constancia'),
        ('PARTIDA', 'Partida de nacimiento'),
        ('CERTIFICADO', 'Certificado médico'),
        ('OTRO', 'Otro'),
    ]

    alumno = models.ForeignKey(Alumno, on_delete=models.CASCADE, related_name='documentos')
    tipo = models.CharField(max_length=20, choices=TIPOS, default='OTRO')
    descripcion = models.CharField(max_length=150, blank=True, default='')
    archivo = models.FileField(upload_to='alumnos/%Y/%m/')
    nombre = models.CharField(max_length=255)          # nombre original del archivo
    tamanio = models.PositiveIntegerField(default=0)
    content_type = models.CharField(max_length=100, blank=True, default='')
    subido_por = models.CharField(max_length=200, blank=True, default='')
    subido_por_usuario = models.IntegerField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'alumnos_documento'
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.get_tipo_display()}: {self.nombre}"


@receiver(post_delete, sender=DocumentoAlumno)
def _borrar_archivo_documento(sender, instance, **kwargs):
    if instance.archivo:
        instance.archivo.delete(save=False)
