from django.db import models
from django.utils import timezone


# Roles disponibles en el sistema.
# Para agregar uno nuevo, solo agregarlo acá y en PERMISOS_POR_ROL de permisos.py
ROL_ADMIN       = 'ADMIN'
ROL_SECRETARIA  = 'SECRETARIA'
ROL_COORDINADOR = 'COORDINADOR'

ROLES = [
    (ROL_ADMIN,       'Administrador'),
    (ROL_SECRETARIA,  'Secretaria'),
    (ROL_COORDINADOR, 'Coordinador'),
]


class Usuario(models.Model):

    nombre   = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    username = models.CharField(max_length=50, unique=True)
    email    = models.EmailField(max_length=254, unique=True, blank=True, null=True)

    password_hash = models.CharField(max_length=128)

    rol = models.CharField(
        max_length=40,
        choices=ROLES,
        default=ROL_SECRETARIA,
    )

    creado      = models.DateTimeField(default=timezone.now)
    actualizado = models.DateTimeField(default=timezone.now)

    # Se embebe como claim en cada JWT. Incrementarlo invalida todos los
    # tokens ya emitidos para este usuario (ver UsuarioJWTAuthentication) —
    # es el mecanismo de "forzar cierre de sesión" y también se usa al
    # cambiar la contraseña (propia o por reseteo) para cerrar cualquier
    # sesión vieja automáticamente.
    sesion_version = models.PositiveIntegerField(default=1)

    # ADM-10/21: los usuarios no se borran, se desactivan (sus acciones siguen
    # en la auditoría con su id). Un usuario inactivo no puede entrar.
    activo         = models.BooleanField(default=True)
    ultimo_ingreso = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table            = 'usuarios_usuario'
        managed             = False
        verbose_name        = 'Usuario'
        verbose_name_plural = 'Usuarios'

    def __str__(self):
        return f"{self.username} ({self.nombre} {self.apellido}) — {self.rol}"

    @property
    def es_admin(self):
        return self.rol == ROL_ADMIN

    # Propiedades requeridas por Django REST Framework
    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False

    @property
    def is_active(self):
        return self.activo