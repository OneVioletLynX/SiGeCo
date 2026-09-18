from django.db import migrations


class Migration(migrations.Migration):
    """
    Agrega `sesion_version` a usuarios_usuario: un contador que se embebe como
    claim en cada JWT emitido. "Forzar cierre de sesión" incrementa este
    contador — cualquier token viejo (access o refresh) queda con un valor
    desactualizado y se rechaza en la próxima verificación, sin necesidad de
    una blacklist de tokens completa (la app de simplejwt para eso está
    pensada para atarse a AUTH_USER_MODEL, que acá no se usa — el modelo
    Usuario es propio y managed=False).
    """

    dependencies = [
        ('usuarios', '0002_fix_rol_unique_index'),
    ]

    operations = [
        migrations.RunSQL(
            sql="ALTER TABLE usuarios_usuario ADD COLUMN sesion_version INT NOT NULL DEFAULT 1;",
            reverse_sql="ALTER TABLE usuarios_usuario DROP COLUMN sesion_version;",
        ),
    ]
