"""
Crea un usuario Administrador desde la consola.

Sirve para el primer ingreso en una instalación nueva (en una base vacía no hay
ningún usuario y solo un Administrador puede crear usuarios desde el sistema) y
para recuperar el acceso si no queda ningún Administrador que pueda entrar.

Uso:
    python manage.py crear_admin
    python manage.py crear_admin --username admin --nombre Ana --apellido Pérez --email ana@instituto.edu.ar

La contraseña se pide sin mostrarla en pantalla. Para una instalación con un
script se puede pasar en la variable de entorno SIGECO_ADMIN_PASSWORD junto con
--no-input; nunca va como argumento, para que no quede en el historial.
"""
import getpass
import os

from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from auditoria.models import RegistroAuditoria
from usuarios.contrasenas import error_contrasena
from usuarios.models import ROL_ADMIN, Usuario

VARIABLE_CONTRASENA = "SIGECO_ADMIN_PASSWORD"


class Command(BaseCommand):
    help = "Crea un usuario Administrador (primer ingreso o recuperación del acceso)."

    def add_arguments(self, parser):
        parser.add_argument("--username", help="Nombre de usuario para entrar al sistema.")
        parser.add_argument("--nombre", help="Nombre de la persona.")
        parser.add_argument("--apellido", help="Apellido de la persona.")
        parser.add_argument("--email", help="Correo (opcional; sirve para recuperar la contraseña).")
        parser.add_argument(
            "--no-input", action="store_true", dest="sin_preguntas",
            help=f"No pregunta nada: los datos van en los argumentos y la contraseña en {VARIABLE_CONTRASENA}.",
        )

    def handle(self, *args, **opciones):
        sin_preguntas = opciones["sin_preguntas"]

        username = self._dato(opciones, "username", "Usuario", sin_preguntas).lower()
        nombre = self._dato(opciones, "nombre", "Nombre", sin_preguntas)
        apellido = self._dato(opciones, "apellido", "Apellido", sin_preguntas)
        email = self._dato(opciones, "email", "Correo (opcional, Enter para dejarlo vacío)",
                           sin_preguntas, obligatorio=False) or None

        if Usuario.objects.filter(username__iexact=username).exists():
            raise CommandError(f"Ya existe el usuario '{username}'. Elegí otro nombre de usuario.")
        if email:
            try:
                validate_email(email)
            except ValidationError:
                raise CommandError(f"El correo '{email}' no es válido.")
            if Usuario.objects.filter(email__iexact=email).exists():
                raise CommandError(f"Ya existe un usuario con el correo '{email}'.")

        password = self._contrasena(sin_preguntas)

        with transaction.atomic():
            usuario = Usuario.objects.create(
                nombre=nombre, apellido=apellido, username=username, email=email,
                password_hash=make_password(password), rol=ROL_ADMIN,
            )
            RegistroAuditoria.objects.create(
                usuario_id=None, usuario_nombre="Consola del servidor", accion="ALTA",
                entidad="usuario", entidad_id=usuario.id,
                descripcion=f"Alta de usuario desde la consola: {username} (ADMIN)",
            )

        self.stdout.write(self.style.SUCCESS(
            f"Listo: se creó el Administrador '{username}'. Ya puede entrar al sistema."))

    def _dato(self, opciones, clave, etiqueta, sin_preguntas, obligatorio=True):
        valor = (opciones.get(clave) or "").strip()
        if valor or sin_preguntas:
            if obligatorio and not valor:
                raise CommandError(f"Falta --{clave}.")
            return valor
        while True:
            valor = input(f"{etiqueta}: ").strip()
            if valor or not obligatorio:
                return valor
            self.stderr.write(f"{etiqueta.split(' (')[0]} es obligatorio.")

    def _contrasena(self, sin_preguntas):
        if sin_preguntas:
            password = os.environ.get(VARIABLE_CONTRASENA, "")
            error = error_contrasena(password)
            if error:
                raise CommandError(f"{VARIABLE_CONTRASENA}: {error}")
            return password
        while True:
            password = getpass.getpass("Contraseña: ")
            error = error_contrasena(password)
            if error:
                self.stderr.write(error)
                continue
            if password != getpass.getpass("Repetir la contraseña: "):
                self.stderr.write("Las contraseñas no coinciden.")
                continue
            return password
