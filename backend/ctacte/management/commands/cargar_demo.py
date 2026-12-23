"""
Carga datos ficticios para mostrar el sistema: 4 carreras, 60 alumnos y sus cobros.

Va en una base aparte, recién instalada (sin carreras, alumnos ni cobros): si ya
tiene datos, no hace nada.

Uso:
    python manage.py cargar_demo
    python manage.py cargar_demo --integrante "Ana Pérez <ana@correo.com>"
    python manage.py cargar_demo --rehacer

--integrante (se puede repetir) agrega un alumno con un correo real y dos cuotas
sin pagar, para mostrar un envío. Los demás correos no existen.

--rehacer borra los datos de demostración y los vuelve a cargar con la fecha de
hoy. Solo funciona en una base cargada antes con este comando.

Crea además los usuarios `secretaria` y `coordinacion`. Su contraseña se toma de
la variable de entorno SIGECO_DEMO_PASSWORD o se inventa y se muestra al final.
"""
import os
import secrets
from datetime import date
from email.utils import parseaddr

from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import connection, transaction

from auditoria.models import RegistroAuditoria
from config.models import ConfigInstituto
from ctacte import demo
from mensajes import lista_blanca
from usuarios.contrasenas import error_contrasena
from usuarios.models import ROL_ADMIN, ROL_COORDINADOR, ROL_SECRETARIA, Usuario

VARIABLE_CONTRASENA = "SIGECO_DEMO_PASSWORD"
USUARIOS = [("secretaria", "Laura", "Medina", ROL_SECRETARIA), ("coordinacion", "Sergio", "Funes", ROL_COORDINADOR)]


class Command(BaseCommand):
    help = "Carga datos ficticios para mostrar el sistema (solo en una base sin datos)."

    def add_arguments(self, parser):
        parser.add_argument("--integrante", action="append", default=[], metavar='"Nombre Apellido <correo>"',
                            help="Alumno con correo real, para mostrar un envío. Se puede repetir.")
        parser.add_argument("--rehacer", action="store_true",
                            help="Borra los datos de demostración anteriores y los carga de nuevo.")
        parser.add_argument("--no-input", action="store_true", dest="sin_preguntas", help="No pide confirmación.")

    def handle(self, *args, **opciones):
        integrantes = [self._integrante(t) for t in opciones["integrante"]]
        if len({correo.lower() for _, _, correo in integrantes}) < len(integrantes):
            raise CommandError("Hay un correo de integrante repetido.")
        rehacer = opciones["rehacer"]
        if rehacer and not demo.es_demo():
            raise CommandError("Esta base no se cargó con cargar_demo: no se borra nada.")
        if not rehacer and demo.tiene_datos():
            raise CommandError("Esta base ya tiene carreras, alumnos o cobros: no se carga nada. "
                               "Los datos de demostración van en una base aparte, recién instalada.")

        contrasena = os.environ.get(VARIABLE_CONTRASENA, "")
        if contrasena and error_contrasena(contrasena):
            raise CommandError(f"{VARIABLE_CONTRASENA}: {error_contrasena(contrasena)}")
        contrasena = contrasena or secrets.token_urlsafe(9)

        if not opciones["sin_preguntas"]:
            base = str(connection.settings_dict["NAME"])
            accion = "se BORRAN todos los alumnos, carreras y cobros y se cargan" if rehacer else "se cargan"
            self.stdout.write(f"En la base '{base}' {accion} los datos ficticios.")
            if input("Para seguir, escribí el nombre de la base: ").strip().lower() != base.lower():
                raise CommandError("Cancelado: no se cambió nada.")

        with transaction.atomic():
            if rehacer:
                demo.borrar()
            creados = self._usuarios(contrasena)
            secretaria = Usuario.objects.get(username="secretaria")
            resumen = demo.Cargador(date.today(), integrantes, secretaria).cargar()
            config = ConfigInstituto.get()
            if config.nombre == "Centro Universitario":
                config.nombre, config.email_contacto = "Instituto Demo", "instituto@example.com"
                config.save(update_fields=["nombre", "email_contacto"])
            RegistroAuditoria.objects.create(
                usuario_nombre="Consola del servidor", accion="ALTA", entidad="demo",
                descripcion=f"Carga de datos de demostración: {resumen['alumnos']} alumnos, {resumen['cobros']} cobros")

        self.stdout.write(self.style.SUCCESS(
            "Listo: {carreras} carreras, {alumnos} alumnos, {cuotas} cuotas ({vencidas} vencidas sin pagar), "
            "{cobros} cobros y {anulados} anulados.".format(**resumen)))
        if creados:
            self.stdout.write(f"Usuarios creados: {', '.join(creados)}. Contraseña: {contrasena}")
        if not Usuario.objects.filter(rol=ROL_ADMIN).exists():
            self.stdout.write("Falta un Administrador: crealo con `manage.py crear_admin`.")
        if not lista_blanca.activa():
            self.stdout.write(self.style.WARNING(
                "MENSAJERIA_SOLO_A está vacía: para la demostración conviene poner ahí los correos permitidos."))

    def _integrante(self, texto):
        nombre, correo = parseaddr(texto)
        partes = nombre.split()
        try:
            validate_email(correo)
        except ValidationError:
            partes = []
        if len(partes) < 2:
            raise CommandError(f'Integrante mal escrito: {texto}. Va así: "Ana Pérez <ana@correo.com>".')
        return " ".join(partes[:-1]), partes[-1], correo

    def _usuarios(self, contrasena):
        """Crea los que faltan; uno que ya existe conserva su contraseña."""
        creados = []
        for username, nombre, apellido, rol in USUARIOS:
            _, nuevo = Usuario.objects.get_or_create(username=username, defaults={
                "nombre": nombre, "apellido": apellido, "rol": rol, "password_hash": make_password(contrasena)})
            if nuevo:
                creados.append(username)
        return creados
