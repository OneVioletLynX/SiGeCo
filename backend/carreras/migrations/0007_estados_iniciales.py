"""
Estados de carrera y de cursada (ver carreras/estados.py).

Instalación en una base vacía: carga las filas fijas que el sistema necesita.
Solo crea las que faltan (por su id) y no cambia las que ya existen, así que en
una base con datos no hace nada.
"""
from django.db import migrations

CATALOGOS = [
    ("Estado", ('id_estado', 'descripcion'), [
        (1, 'Activo'),
        (2, 'Inactivo'),
        (3, 'Eliminado'),
        (4, 'Finalizado'),
        (5, 'Ingresante'),
    ]),
]


def cargar(apps, schema_editor):
    for nombre, campos, filas in CATALOGOS:
        Modelo = apps.get_model("carreras", nombre)
        for fila in filas:
            datos = dict(zip(campos, fila))
            pk = datos.pop(campos[0])
            if not Modelo.objects.filter(pk=pk).exists():
                Modelo.objects.create(pk=pk, **datos)


class Migration(migrations.Migration):

    dependencies = [
        ('carreras', '0006_historial_de_estados'),
    ]

    operations = [
        # Al deshacer no se borra nada: las filas pueden estar en uso.
        migrations.RunPython(cargar, migrations.RunPython.noop),
    ]
