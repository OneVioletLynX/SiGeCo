from django.db import migrations


class Migration(migrations.Migration):
    """
    Primera migración de la app config (la tabla config_instituto ya existía
    en la DB real, managed=False, por eso no hay 0001 con CreateModel). Agrega
    los campos de contacto institucional que hoy están hardcodeados/ficticios
    en nosotros.html (email, teléfono, sitio web, dirección) para que sean
    editables desde Administración.
    """

    initial = True

    dependencies = []

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE config_instituto
                    ADD COLUMN email_contacto VARCHAR(254) NULL,
                    ADD COLUMN telefono       VARCHAR(30)  NULL,
                    ADD COLUMN sitio_web      VARCHAR(200) NULL,
                    ADD COLUMN direccion      VARCHAR(255) NULL;
            """,
            reverse_sql="""
                ALTER TABLE config_instituto
                    DROP COLUMN email_contacto,
                    DROP COLUMN telefono,
                    DROP COLUMN sitio_web,
                    DROP COLUMN direccion;
            """,
        ),
    ]
