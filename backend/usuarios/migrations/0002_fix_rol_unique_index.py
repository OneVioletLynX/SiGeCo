from django.db import migrations


class Migration(migrations.Migration):
    """
    Corrige un índice heredado de una versión vieja del modelo: el campo
    original se llamaba `token` (CharField único, default='normal' — ver
    0001_initial.py) y en algún momento se renombró/repropuso a `rol`
    directo en MySQL (la tabla es managed=False, así que Django nunca
    tocó el esquema real) sin dropear el UNIQUE constraint. El índice
    quedó con el nombre viejo `token` pero apuntando a la columna `rol`,
    lo que en la práctica limitaba el sistema a un usuario por rol —
    con los 3 roles ya ocupados (ADMIN/SECRETARIA/COORDINADOR), no se
    podía dar de alta a ningún usuario nuevo (IntegrityError 1062).
    """

    dependencies = [
        ('usuarios', '0001_initial'),
    ]

    operations = [
        migrations.RunSQL(
            sql="ALTER TABLE usuarios_usuario DROP INDEX token;",
            reverse_sql="ALTER TABLE usuarios_usuario ADD UNIQUE INDEX token (rol);",
        ),
    ]
