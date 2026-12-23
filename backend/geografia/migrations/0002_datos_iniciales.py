"""
Provincias, departamentos y localidades de la Argentina (datos en
geografia/datos/geografia.json).

Instalación en una base vacía: carga la geografía solo si la tabla de
provincias está vacía. En una base que ya la tiene no hace nada.
"""
import json
from pathlib import Path

from django.db import migrations

ARCHIVO = Path(__file__).resolve().parent.parent / "datos" / "geografia.json"


def cargar(apps, schema_editor):
    Provincia = apps.get_model("geografia", "Provincia")
    Departamento = apps.get_model("geografia", "Departamento")
    Localidad = apps.get_model("geografia", "Localidad")
    if Provincia.objects.exists():
        return
    datos = json.loads(ARCHIVO.read_text(encoding="utf-8"))
    Provincia.objects.bulk_create(
        [Provincia(id_prov=i, nombre=n) for i, n in datos["provincias"]])
    Departamento.objects.bulk_create(
        [Departamento(id_dpto=i, nombre=n, provincia_id=p) for i, n, p in datos["departamentos"]])
    Localidad.objects.bulk_create(
        [Localidad(id_loc=i, nombre=n, departamento_id=d) for i, n, d in datos["localidades"]],
        batch_size=1000)


class Migration(migrations.Migration):

    dependencies = [
        ("geografia", "0001_initial"),
    ]

    operations = [
        # Al deshacer no se borra nada: los alumnos usan estas localidades.
        migrations.RunPython(cargar, migrations.RunPython.noop),
    ]
