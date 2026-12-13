"""
Tests de los Reportes (REP-10): Listado de Alumnos, Cuotas por carrera,
Recaudación con comparación, Cobrado vs. esperado, Pagos anulados y Excel.

    ..\\venv\\Scripts\\python manage.py test reportes --settings=backend.settings_test
"""
import io
from datetime import date
from types import SimpleNamespace

from openpyxl import load_workbook
from rest_framework.test import APIRequestFactory, force_authenticate

from carreras.models import CarreraCursada
from ctacte import services
from ctacte.constantes import MES_INSCRIPCION
from ctacte.tests import ADMIN, BaseCobros

from . import views
from .services import alumnos_filter_data, bonos_por_carrera_data, bonos_matriz_data, recaudacion_data
from .services.nuevos_reportes_service import anulados_data, cobrado_esperado_data

COORDINADOR = SimpleNamespace(id=3, pk=3, nombre='Coco', apellido='Coord', username='coco', rol='COORDINADOR',
                              is_authenticated=True)


def llamar(vista, ruta, datos=None, usuario=ADMIN, **kwargs):
    request = APIRequestFactory().get(ruta, datos or {})
    force_authenticate(request, user=usuario)
    return vista(request, **kwargs)


class BaseReportes(BaseCobros):
    def setUp(self):
        super().setUp()
        # La inscripción es la deuda más vieja: se cobra antes que las cuotas
        self.pagar(MES_INSCRIPCION)


class ListadoAlumnosTests(BaseReportes):
    """ERR-023: tabla, PDF y Excel salen de la misma consulta, y estado y
    carrera se aplican a la misma cursada."""

    def test_estado_y_carrera_se_aplican_a_la_misma_cursada(self):
        # Activo en Ingeniería y de baja en Derecho
        CarreraCursada.objects.create(alumno=self.alumno, carrera=self.otra, id_estado=self.baja, anio_ingreso=2020)
        filas = alumnos_filter_data({"estado": [str(self.baja.pk)], "carrera": str(self.carrera.pk)})
        self.assertEqual(filas, [])   # antes aparecía: el estado lo cumplía la otra cursada
        filas = alumnos_filter_data({"estado": [str(self.baja.pk)]})
        self.assertEqual([(f["apellido"], f["carrera"], f["estado"]) for f in filas], [("Uno", "Derecho", "Inactivo")])

    def test_una_fila_por_carrera_y_datos_de_contacto(self):
        CarreraCursada.objects.create(alumno=self.alumno, carrera=self.otra, id_estado=self.activo, anio_ingreso=2026)
        filas = alumnos_filter_data({"estado": [str(self.activo.pk)]})
        self.assertEqual([f["carrera"] for f in filas], ["Derecho", "Ingeniería"])
        self.assertEqual(filas[0]["telefono"], "(351) 5551111")

    def test_la_vista_usa_los_mismos_filtros(self):
        resp = llamar(views.listado_alumnos, "/api/reportes/alumnos/", {"estado": "1", "carrera": "x", "search": "uno"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'"apellido": "Uno"', resp.content)


class CuotasPorCarreraTests(BaseReportes):
    def test_suma_cuotas_recargos_e_inscripciones_por_carrera(self):
        self.pagar(3, con_recargo=True)
        filas = bonos_por_carrera_data(date(2026, 1, 1), date(2026, 6, 30))
        self.assertEqual(len(filas), 1)   # Derecho no tuvo cobros: no aparece
        f = filas[0]
        self.assertEqual((f["carrera"], f["bonos_cobrados"], f["monto_bonos_total"], f["inscripciones"]),
                         ("Ingeniería", 1, 1000.0, 500.0))
        self.assertEqual(f["vencidos"], 100.0)   # el recargo real, no una estimación
        self.assertEqual(f["total_cobrado"], 1600.0)

    def test_la_matriz_muestra_solo_quien_cursaba_ese_anio(self):
        self.pagar(3)
        de_baja = type(self.alumno).objects.create(nombre="Viejo", apellido="Baja", dni=20111222)
        CarreraCursada.objects.create(alumno=de_baja, carrera=self.carrera, id_estado=self.baja, anio_ingreso=2010)
        futuro = type(self.alumno).objects.create(nombre="Futuro", apellido="Ingreso", dni=40111222)
        CarreraCursada.objects.create(alumno=futuro, carrera=self.carrera, id_estado=self.activo, anio_ingreso=2027)
        datos = bonos_matriz_data(self.carrera.pk, 2026)
        self.assertEqual([a["nombre"] for a in datos["alumnos"]], ["Uno, Deudor"])
        self.assertEqual(len(datos["meses"]), 12)   # sin la columna de inscripción
        self.assertEqual(datos["alumnos"][0]["pagos"][2], True)   # marzo

    def test_la_matriz_distingue_el_pago_parcial(self):
        from ctacte.models import Cuota
        from ctacte.constantes import ESTADO_PARCIAL, ESTADO_PAGADA
        self.pagar(3)
        self.pagar(4)
        Cuota.objects.filter(alumno=self.alumno, carrera=self.carrera, anio=2026, mes_id=4).update(estado_id=ESTADO_PARCIAL)
        Cuota.objects.filter(alumno=self.alumno, carrera=self.carrera, anio=2026, mes_id=3).update(estado_id=ESTADO_PAGADA)
        fila = bonos_matriz_data(self.carrera.pk, 2026)["alumnos"][0]
        self.assertEqual(fila["estados"][2:4], ["pagada", "parcial"])
        self.assertEqual((fila["total_pagados"], fila["total_parciales"]), (1, 1))

    def test_los_anios_para_elegir_no_incluyen_el_futuro(self):
        self.pagar(3)
        self.assertEqual(bonos_matriz_data(self.carrera.pk, 2026)["anios"], [2026])


class RecaudacionComparadaTests(BaseReportes):
    def test_compara_con_el_mismo_periodo_del_anio_anterior(self):
        datos = recaudacion_data(date(2026, 6, 1), date(2026, 6, 30), comparar=True)
        comp = datos["comparacion"]
        self.assertEqual((comp["desde"], comp["hasta"]), ("2025-06-01", "2025-06-30"))
        self.assertEqual(comp["kpis"]["total_recaudado"], 0.0)
        self.assertIsNone(comp["variacion"]["total_recaudado"])   # sin base no hay variación
        self.assertEqual(datos["por_carrera"][0]["monto_anterior"], 0.0)

    def test_sin_comparar_no_calcula_el_anterior(self):
        self.assertIsNone(recaudacion_data(date(2026, 6, 1), date(2026, 6, 30))["comparacion"])


class CobradoEsperadoTests(BaseReportes):
    def test_por_mes_esperado_cobrado_y_saldo(self):
        self.pagar(3)
        datos = cobrado_esperado_data(2026)
        por_mes = {f["mes"]: (f["esperado"], f["cobrado"], f["saldo"], f["vencido"]) for f in datos["por_mes"]}
        self.assertEqual(por_mes["Marzo"], (1000.0, 1000.0, 0.0, True))
        self.assertEqual(por_mes["Abril"], (1000.0, 0.0, 1000.0, True))
        self.assertEqual(datos["por_mes"][0]["mes_id"], MES_INSCRIPCION)   # la inscripción va primero
        t = datos["totales"]
        self.assertEqual((t["esperado"], t["cobrado"], t["saldo_vencido"]), (4500.0, 1500.0, 3000.0))

    def test_lo_que_no_vencio_no_cuenta_como_deuda(self):
        from ctacte.models import Cuota
        from ctacte.constantes import ESTADO_PENDIENTE
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=8, anio=2026,
                             estado_id=ESTADO_PENDIENTE, importe=1000)
        datos = cobrado_esperado_data(2026)
        self.assertEqual(datos["totales"]["saldo"] - datos["totales"]["saldo_vencido"], 1000.0)

    def test_filtra_por_carrera(self):
        self.assertEqual(cobrado_esperado_data(2026, self.otra.pk)["por_mes"], [])


class AnuladosTests(BaseReportes):
    def test_lista_el_pago_anulado_con_motivo_y_quien(self):
        pago = self.pagar(3)[0]
        services.anular_pago(pago, "Error de carga", usuario=ADMIN)
        datos = anulados_data(date(2026, 6, 1), date(2026, 6, 30))
        self.assertEqual(datos["totales"], {"cantidad": 1, "importe": 1000.0})
        fila = datos["pagos"][0]
        self.assertEqual((fila["alumno"], fila["motivo"], fila["anulado_por"]), ("Uno, Deudor", "Error de carga", "Ana Admin"))

    def test_el_coordinador_no_ve_los_anulados(self):
        from backend.permisos import clasificar
        self.assertEqual(clasificar("/api/reportes/anulados/"), ("seccion", "cobros"))
        self.assertEqual(clasificar("/api/reportes/exportar/anulados/"), ("seccion", "cobros"))
        self.assertEqual(clasificar("/api/reportes/exportar/recaudacion/"), ("seccion", "reportes"))


class ExcelTests(BaseReportes):
    def abrir(self, resp):
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return load_workbook(io.BytesIO(resp.content))

    def test_listado_de_alumnos(self):
        libro = self.abrir(llamar(views.exportar_excel, "/api/reportes/exportar/alumnos/", {"estado": "1"}, reporte="alumnos"))
        hoja = libro["Alumnos"]
        filas = [f for f in hoja.iter_rows(values_only=True)]
        self.assertEqual(filas[0][0], "Listado de alumnos")
        self.assertIn((None, "Uno", "Deudor", 30111222, "Ingeniería", "Activo", 2026, "(351) 5551111", "deudor@test.com", None),
                      [tuple(f) for f in filas])

    def test_importes_con_formato(self):
        self.pagar(3)
        libro = self.abrir(llamar(views.exportar_excel, "/api/reportes/exportar/cuotas/",
                                  {"fecha_desde": "2026-01-01", "fecha_hasta": "2026-06-30"}, reporte="cuotas"))
        hoja = libro["Cuotas por carrera"]
        celda = next(c for fila in hoja.iter_rows() for c in fila if c.value == 1000)
        self.assertIn("#,##0.00", celda.number_format)

    def test_todos_los_reportes_generan_un_libro(self):
        for reporte, datos in (("recaudacion", {}), ("cobrado-esperado", {"anio": "2026"}), ("anulados", {}),
                               ("demografico", {}), ("cuotas-por-mes", {"carrera": str(self.carrera.pk), "anio": "2026"})):
            with self.subTest(reporte=reporte):
                self.abrir(llamar(views.exportar_excel, f"/api/reportes/exportar/{reporte}/", datos, reporte=reporte))

    def test_los_pdf_se_generan_con_el_formato_de_importe(self):
        from .templatetags.formato import importe
        self.assertEqual(importe(80000.5), "$ 80.000,50")
        for vista, ruta in ((views.generar_pdf_bonos_por_carrera, "/api/generar_pdf_bonos/"),
                            (views.generar_pdf_recaudacion, "/api/generar_pdf_recaudacion/"),
                            (views.generar_pdf_alumnos, "/api/generar_pdf_alumnos/")):
            with self.subTest(ruta=ruta):
                resp = llamar(vista, ruta, {"fecha_desde": "2026-01-01", "fecha_hasta": "2026-06-30"})
                self.assertEqual((resp.status_code, resp["Content-Type"]), (200, "application/pdf"))

    def test_pdf_de_localidad_y_logs_con_nombre_e_importe_del_sistema(self):
        from auditoria.models import LogModulo
        resp = llamar(views.generar_pdf_demografico, "/api/generar_pdf_demografico/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("alumnos_por_localidad.pdf", resp["Content-Disposition"])
        self.assertTrue(LogModulo.objects.filter(descripcion="Generó PDF: Alumnos por localidad").exists())
        services.registrar_pago(alumno=self.alumno, carrera_id=self.carrera.pk,
                                seleccion=[{"mes": 3, "anio": 2026}], usuario=ADMIN, metodo=self.efectivo)
        llamar(views.generar_pdf_bonos_por_carrera, "/api/generar_pdf_bonos/",
               {"fecha_desde": "2026-01-01", "fecha_hasta": "2026-12-31"})
        log = LogModulo.objects.filter(tipo_evento="pdf_bonos").latest("pk")
        self.assertRegex(log.descripcion, r"total \$ [\d.]+,\d\d\)$")

    def test_reporte_desconocido(self):
        self.assertEqual(llamar(views.exportar_excel, "/api/reportes/exportar/otro/", reporte="otro").status_code, 404)
