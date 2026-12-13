from django.db import migrations


class Migration(migrations.Migration):
    """ADM-10/21: usuarios activos o inactivos (en vez de borrarlos) y fecha
    del último ingreso. La tabla no la administra Django (managed=False)."""

    dependencies = [
        ('usuarios', '0003_sesion_version'),
    ]

    operations = [
        migrations.RunSQL(
            sql="ALTER TABLE usuarios_usuario "
                "ADD COLUMN activo TINYINT(1) NOT NULL DEFAULT 1, "
                "ADD COLUMN ultimo_ingreso DATETIME(6) NULL;",
            reverse_sql="ALTER TABLE usuarios_usuario DROP COLUMN activo, DROP COLUMN ultimo_ingreso;",
        ),
    ]
