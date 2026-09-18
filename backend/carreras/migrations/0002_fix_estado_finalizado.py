from django.db import migrations


def corregir_descripcion(apps, schema_editor):
    Estado = apps.get_model('carreras', 'Estado')
    Estado.objects.filter(id_estado=4).update(descripcion='Finalizado')


def revertir_descripcion(apps, schema_editor):
    Estado = apps.get_model('carreras', 'Estado')
    Estado.objects.filter(id_estado=4).update(descripcion='Finalizando')


class Migration(migrations.Migration):

    dependencies = [
        ('carreras', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(corregir_descripcion, revertir_descripcion),
    ]
