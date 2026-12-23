from django.db import migrations


class Migration(migrations.Migration):
    """
    Primera migración de la app config (la tabla config_instituto ya existía
    en la DB real, managed=False, por eso no hay 0001 con CreateModel; en una
    base vacía la crea la primera operación). Agrega
    los campos de contacto institucional que hoy están hardcodeados/ficticios
    en nosotros.html (email, teléfono, sitio web, dirección) para que sean
    editables desde Administración.
    """

    initial = True

    dependencies = []

    operations = [
        # Instalación en una base vacía: se crea la tabla con la forma que
        # tenía antes de esta migración, solo si falta. En una base que ya la
        # tiene no cambia nada, y al deshacer nunca se borra.
        migrations.RunSQL(
            sql="""
                CREATE TABLE IF NOT EXISTS config_instituto (
                    id             INT          NOT NULL AUTO_INCREMENT,
                    nombre         VARCHAR(200) NOT NULL DEFAULT 'Centro Universitario',
                    color_primario VARCHAR(7)   NOT NULL DEFAULT '#053D4E',
                    creado         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    actualizado    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),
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
