"""
Datos iniciales de una instalación nueva: las migraciones que cargan los
catálogos y la geografía. En los tests no corren las migraciones (ver
settings_test), así que se llama directo a su función.
"""
import importlib

from django.apps import apps
from django.test import TestCase

from carreras.models import Estado
from ctacte.models import EstadoCuota, MesPago, MetodoPago
from geografia.models import Departamento, Localidad, Provincia
from valores.models import Concepto


def migracion(app, nombre):
    return importlib.import_module(f"{app}.migrations.{nombre}")


class DatosInicialesTests(TestCase):

    def test_geografia_se_carga_completa_y_una_sola_vez(self):
        cargar = migracion("geografia", "0002_datos_iniciales").cargar
        cargar(apps, None)
        self.assertEqual(Provincia.objects.count(), 23)
        self.assertEqual(Departamento.objects.count(), 513)
        self.assertEqual(Localidad.objects.count(), 3540)
        self.assertTrue(Provincia.objects.filter(nombre="Córdoba").exists())
        cargar(apps, None)   # en una base con datos no hace nada
        self.assertEqual(Localidad.objects.count(), 3540)

    def test_catalogos_con_los_ids_que_usa_el_codigo(self):
        from ctacte import constantes as k
        for app, nombre in [("carreras", "0007_estados_iniciales"),
                            ("valores", "0005_conceptos_iniciales"),
                            ("ctacte", "0009_catalogos_iniciales")]:
            migracion(app, nombre).cargar(apps, None)
        self.assertEqual(Estado.objects.count(), 5)
        self.assertEqual(Concepto.objects.get(pk=k.CONCEPTO_INSCRIPCION).descripcion, "Inscripción")
        self.assertEqual(Concepto.objects.get(pk=k.CONCEPTO_CUOTA).descripcion, "Importe cuota")
        self.assertEqual(MesPago.objects.get(pk=k.MES_INSCRIPCION).descripcion, "Inscripcion")
        self.assertEqual(EstadoCuota.objects.get(pk=k.ESTADO_PARCIAL).descripcion, "Parcial")
        self.assertEqual(MetodoPago.objects.filter(activo=True).count(), 5)

    def test_catalogos_no_pisan_lo_que_ya_existe(self):
        MetodoPago.objects.create(pk=1, descripcion="Contado", activo=False)
        migracion("ctacte", "0009_catalogos_iniciales").cargar(apps, None)
        m = MetodoPago.objects.get(pk=1)
        self.assertEqual((m.descripcion, m.activo), ("Contado", False))
        self.assertEqual(MetodoPago.objects.count(), 5)
