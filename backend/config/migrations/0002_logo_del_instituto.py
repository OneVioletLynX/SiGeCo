from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    """
    Logo del instituto (ADM-27): se guarda en la base (imagen chica, PNG o
    JPG) para que lo lean los dos sitios sin compartir carpetas.

    La tabla existía antes que la app (managed=False) y la 0001 solo agregó
    columnas, así que Django no tenía el modelo en su estado y makemigrations
    quería crearlo. Acá se registra el modelo en el estado, sin tocar la
    tabla, además de agregar las columnas del logo.
    """

    dependencies = [('config', '0001_add_contacto_fields')]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql="""
                        ALTER TABLE config_instituto
                            ADD COLUMN logo             MEDIUMBLOB  NULL,
                            ADD COLUMN logo_tipo        VARCHAR(20) NULL,
                            ADD COLUMN logo_actualizado DATETIME(6) NULL;
                    """,
                    reverse_sql="""
                        ALTER TABLE config_instituto
                            DROP COLUMN logo,
                            DROP COLUMN logo_tipo,
                            DROP COLUMN logo_actualizado;
                    """,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name='ConfigInstituto',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('nombre', models.CharField(default='Centro Universitario', max_length=200)),
                        ('color_primario', models.CharField(default='#053D4E', help_text='Color hexadecimal principal, ej: #053D4E', max_length=7)),
                        ('email_contacto', models.EmailField(blank=True, max_length=254, null=True)),
                        ('telefono', models.CharField(blank=True, max_length=30, null=True)),
                        ('sitio_web', models.CharField(blank=True, max_length=200, null=True)),
                        ('direccion', models.CharField(blank=True, max_length=255, null=True)),
                        ('logo', models.BinaryField(blank=True, null=True)),
                        ('logo_tipo', models.CharField(blank=True, max_length=20, null=True)),
                        ('logo_actualizado', models.DateTimeField(blank=True, null=True)),
                        ('creado', models.DateTimeField(default=django.utils.timezone.now)),
                        ('actualizado', models.DateTimeField(default=django.utils.timezone.now)),
                    ],
                    options={
                        'verbose_name': 'Configuración del Instituto',
                        'verbose_name_plural': 'Configuración del Instituto',
                        'db_table': 'config_instituto',
                        'managed': False,
                    },
                ),
            ],
        ),
    ]
