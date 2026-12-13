from django.db import migrations

# El concepto de la inscripción (id 4, CONCEPTO_INSCRIPCION) se llamaba
# "Inscripcion" sin tilde. El código lo busca por id desde 2026-12-11.
ID_INSCRIPCION = 4


def con_tilde(apps, schema_editor):
    Concepto = apps.get_model("valores", "Concepto")
    Concepto.objects.filter(pk=ID_INSCRIPCION, descripcion="Inscripcion").update(descripcion="Inscripción")


def sin_tilde(apps, schema_editor):
    Concepto = apps.get_model("valores", "Concepto")
    Concepto.objects.filter(pk=ID_INSCRIPCION, descripcion="Inscripción").update(descripcion="Inscripcion")


class Migration(migrations.Migration):

    dependencies = [
        ("valores", "0003_autor_del_precio"),
    ]

    operations = [
        migrations.RunPython(con_tilde, sin_tilde),
    ]
