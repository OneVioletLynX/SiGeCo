"""
Meses, métodos de pago y estados de cuota (los ids se usan en ctacte/constantes.py).

Instalación en una base vacía: carga las filas fijas que el sistema necesita.
Solo crea las que faltan (por su id) y no cambia las que ya existen, así que en
una base con datos no hace nada.
"""
from django.db import migrations

CATALOGOS = [
    ("MesPago", ('id_mes', 'descripcion'), [
        (1, 'Enero'),
        (2, 'Febrero'),
        (3, 'Marzo'),
        (4, 'Abril'),
        (5, 'Mayo'),
        (6, 'Junio'),
        (7, 'Julio'),
        (8, 'Agosto'),
        (9, 'Septiembre'),
        (10, 'Octubre'),
        (11, 'Noviembre'),
        (12, 'Diciembre'),
        (13, 'Inscripcion'),
    ]),
    ("MetodoPago", ('id_metodo_pago', 'descripcion', 'activo'), [
        (1, 'Efectivo', True),
        (2, 'Transferencia', True),
        (3, 'Cheque', True),
        (4, 'No especificado', True),
        (5, 'Tarjeta de crédito/débito', True),
    ]),
    ("EstadoCuota", ('id_estado', 'descripcion'), [
        (1, 'Pagada'),
        (2, 'Pendiente'),
        (3, 'Vencida'),
        (4, 'Parcial'),
    ]),
]


def cargar(apps, schema_editor):
    for nombre, campos, filas in CATALOGOS:
        Modelo = apps.get_model("ctacte", nombre)
        for fila in filas:
            datos = dict(zip(campos, fila))
            pk = datos.pop(campos[0])
            if not Modelo.objects.filter(pk=pk).exists():
                Modelo.objects.create(pk=pk, **datos)


class Migration(migrations.Migration):

    dependencies = [
        ('ctacte', '0008_cuota_vencimiento_propio'),
    ]

    operations = [
        # Al deshacer no se borra nada: las filas pueden estar en uso.
        migrations.RunPython(cargar, migrations.RunPython.noop),
    ]
