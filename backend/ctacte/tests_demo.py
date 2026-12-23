"""Datos de demostración (`cargar_demo`): que cumplan las reglas de cobro en
cualquier época del año y que el comando no toque una base con datos."""
import importlib
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.models import Sum
from django.test import TestCase
from django.utils import timezone

from alumnos.models import Alumno
from carreras import estados
from carreras.models import Carrera, CarreraCursada, HistorialEstado, MotivoBaja
from config.models import ConfigInstituto
from ctacte import demo, services
from ctacte.constantes import (
    CONCEPTO_RECARGO, ESTADO_PAGADA, ESTADO_PARCIAL, ESTADO_PENDIENTE, ESTADO_VENCIDA, clave_orden,
    cuota_vencida, proximo_vencimiento,
)
from ctacte.models import Cuota, Numerador, Pago, PagoDetalle, SaldoFavor
from usuarios.models import Usuario


class BaseDemo(TestCase):

    @classmethod
    def setUpTestData(cls):
        for app, nombre in (("carreras", "0007_estados_iniciales"), ("valores", "0005_conceptos_iniciales"),
                            ("ctacte", "0009_catalogos_iniciales")):
            importlib.import_module(f"{app}.migrations.{nombre}").cargar(apps, None)
        for m in ("Abandono", "Cambio de carrera", "Motivos económicos"):
            MotivoBaja.objects.create(descripcion=m)

    def fijar(self, hoy):
        for modulo in ("ctacte.services.date", "ctacte.management.commands.cargar_demo.date"):
            p = mock.patch(modulo, wraps=date)
            p.start().today.return_value = hoy
            self.addCleanup(p.stop)
        ahora = timezone.make_aware(datetime(hoy.year, hoy.month, hoy.day, 15, 0))
        p = mock.patch("django.utils.timezone.now", return_value=ahora)
        p.start()
        self.addCleanup(p.stop)


class DatosDemoTests(BaseDemo):

    def revisar(self, hoy):
        self.fijar(hoy)
        demo.Cargador(hoy, [("Ana", "Pérez", "ana@correo.com")]).cargar()

        self.assertEqual(Carrera.objects.count(), 4)
        self.assertEqual(Alumno.objects.count(), 61)
        self.assertEqual(set(CarreraCursada.objects.values_list("id_estado_id", flat=True)),
                         {estados.ACTIVO, estados.INACTIVO, estados.FINALIZADO, estados.INGRESANTE})

        # Cada pago cierra con sus detalles y lo que dejó a favor
        aplicado = dict(PagoDetalle.todos.order_by().values_list("pago").annotate(t=Sum("importe")))
        a_favor = dict(SaldoFavor.objects.order_by().values_list("pago").annotate(t=Sum("importe")))
        for p in Pago.todos.all():
            self.assertEqual(p.importe_total, aplicado[p.pk] + a_favor.get(p.pk, 0))
            self.assertLessEqual(timezone.localtime(p.fecha_pago).date(), hoy)

        # Cada cuota: lo pagado es la suma de sus detalles y el estado corresponde
        pagado = dict(PagoDetalle.objects.exclude(id_concepto_id=CONCEPTO_RECARGO).order_by()
                      .values_list("cuota").annotate(t=Sum("importe")))
        for c in Cuota.objects.all():
            self.assertEqual(c.importe_pagado, pagado.get(c.pk, Decimal("0")))
            esperado = (ESTADO_PAGADA if c.importe_pagado >= c.importe else ESTADO_PARCIAL if c.importe_pagado
                        else ESTADO_VENCIDA if cuota_vencida(c, hoy) else ESTADO_PENDIENTE)
            self.assertEqual(c.estado_id, esperado, c.pk)

        # Se pagó en orden: ninguna impaga antes de una pagada
        for cc in CarreraCursada.objects.all():
            cuotas = sorted(Cuota.objects.filter(alumno=cc.alumno_id, carrera=cc.carrera_id),
                            key=lambda c: clave_orden(c.anio, c.mes_id))
            pagadas = [c.estado_id == ESTADO_PAGADA for c in cuotas]
            self.assertEqual(pagadas, sorted(pagadas, reverse=True))

        # La tarea diaria no encuentra nada para corregir
        self.assertEqual(services.marcar_vencidas(hoy), 0)
        self.assertEqual(services.actualizar_cuotas_al_precio_vigente(hoy=hoy), 0)
        self.assertEqual(services.generar_cuotas_mes(hoy.year, hoy.month)["generadas"], 0)

        # Recibos sin saltos y en orden de fecha
        recibos = list(Pago.todos.order_by("nro_recibo").values_list("nro_recibo", "fecha_pago"))
        self.assertEqual([n for n, _ in recibos], list(range(1, len(recibos) + 1)))
        self.assertEqual([f for _, f in recibos], sorted(f for _, f in recibos))
        self.assertEqual(Numerador.objects.get().ultimo, len(recibos))

        # Hay de todo para mostrar
        self.assertTrue(Cuota.objects.filter(estado_id=ESTADO_PARCIAL).exists())
        self.assertGreaterEqual(Pago.objects.filter(fecha_registro=timezone.now()).count(), 4)
        self.assertTrue(Pago.todos.filter(anulado=True).exists())
        self.assertTrue(HistorialEstado.objects.filter(motivo__descripcion="Cambio de carrera").exists())

        # Ningún correo real, salvo el integrante
        correos = Alumno.objects.exclude(email=None).values_list("email", flat=True)
        self.assertEqual([c for c in correos if not c.endswith("@example.com")], ["ana@correo.com"])

    def test_fin_de_ciclo(self):
        self.revisar(date(2026, 12, 23))

    def test_verano(self):
        self.revisar(date(2027, 2, 15))

    def test_ciclo_recien_empezado(self):
        self.revisar(date(2027, 3, 5))

    def test_mitad_de_ciclo(self):
        self.revisar(date(2027, 8, 11))


class ComandoTests(BaseDemo):

    @classmethod
    def setUpClass(cls):
        # Modelos no administrados: en la base de tests no tienen tabla
        with connection.schema_editor() as editor:
            editor.create_model(Usuario)
            editor.create_model(ConfigInstituto)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        with connection.schema_editor() as editor:
            editor.delete_model(ConfigInstituto)
            editor.delete_model(Usuario)

    def setUp(self):
        self.fijar(date(2026, 12, 23))

    def correr(self, *args):
        salida = StringIO()
        with mock.patch.dict("os.environ", {"SIGECO_DEMO_PASSWORD": "clave-de-demo"}):
            call_command("cargar_demo", "--no-input", *args, stdout=salida)
        return salida.getvalue()

    def test_carga_y_rehace(self):
        salida = self.correr("--integrante", "Ana María Pérez <ana@correo.com>")
        self.assertIn("61 alumnos", salida)
        self.assertEqual(Alumno.objects.get(email="ana@correo.com").nombre, "Ana María")
        self.assertEqual(set(Usuario.objects.values_list("username", "rol")),
                         {("secretaria", "SECRETARIA"), ("coordinacion", "COORDINADOR")})
        self.assertEqual(ConfigInstituto.get().nombre, "Instituto Demo")
        self.correr("--rehacer")
        self.assertEqual(Alumno.objects.count(), 60)
        self.assertEqual(Usuario.objects.count(), 2)

    def test_no_toca_una_base_con_datos(self):
        Alumno.objects.create(nombre="Real", apellido="Uno")
        with self.assertRaisesMessage(CommandError, "ya tiene"):
            self.correr()
        with self.assertRaisesMessage(CommandError, "no se borra nada"):
            self.correr("--rehacer")
        with self.assertRaises(ValueError):
            demo.borrar()
        self.assertEqual(Alumno.objects.count(), 1)
        self.assertFalse(Usuario.objects.exists())

    def test_pide_el_nombre_de_la_base(self):
        with mock.patch("builtins.input", return_value="otra"), self.assertRaisesMessage(CommandError, "Cancelado"):
            call_command("cargar_demo", stdout=StringIO())
        self.assertFalse(Alumno.objects.exists())

    def test_integrante_mal_escrito(self):
        for texto in ("Ana <ana@correo.com>", "Ana Pérez", "Ana Pérez <no-es-correo>"):
            with self.assertRaisesMessage(CommandError, "mal escrito"):
                self.correr("--integrante", texto)


class InstalacionVaciaTests(BaseDemo):

    def test_proximo_vencimiento_saltea_los_meses_sin_cuota(self):
        self.assertEqual(proximo_vencimiento(date(2026, 10, 20)), date(2026, 11, 10))
        self.assertEqual(proximo_vencimiento(date(2026, 12, 23)), date(2027, 3, 10))
        self.assertEqual(proximo_vencimiento(date(2027, 1, 5)), date(2027, 3, 10))

    def test_sin_alumnos_no_falta_generar_cuotas(self):
        hoy = date(2026, 12, 23)
        self.fijar(hoy)
        self.assertEqual(services.estado_generacion(hoy)["faltantes"], [])
        demo.Cargador(hoy).cargar()
        Cuota.objects.filter(anio=2026, mes_id=9).delete()
        self.assertEqual([m["mes"] for m in services.estado_generacion(hoy)["faltantes"]], [9])
