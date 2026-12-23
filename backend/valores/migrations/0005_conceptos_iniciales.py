"""
Conceptos de precio (los ids se usan en ctacte/constantes.py: CONCEPTO_*).

Instalación en una base vacía: carga las filas fijas que el sistema necesita.
Solo crea las que faltan (por su id) y no cambia las que ya existen, así que en
una base con datos no hace nada.
"""
from django.db import migrations

CATALOGOS = [
    ("Concepto", ('id_concepto', 'descripcion'), [
        (1, 'Importe cuota'),
        (2, 'Recargo'),
        (3, 'Material de estudio'),
        (4, 'Inscripción'),
        (5, 'Pago'),
    ]),
]


def cargar(apps, schema_editor):
    for nombre, campos, filas in CATALOGOS:
        Modelo = apps.get_model("valores", nombre)
        for fila in filas:
            datos = dict(zip(campos, fila))
            pk = datos.pop(campos[0])
            if not Modelo.objects.filter(pk=pk).exists():
                Modelo.objects.create(pk=pk, **datos)


class Migration(migrations.Migration):

    dependencies = [
        ('valores', '0004_inscripcion_con_tilde'),
    ]

    operations = [
        # Al deshacer no se borra nada: las filas pueden estar en uso.
        migrations.RunPython(cargar, migrations.RunPython.noop),
    ]
