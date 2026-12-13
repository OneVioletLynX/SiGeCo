"""
Tests de Estadísticas (pestaña Contabilidad): morosidad y deuda sobre las cuotas reales.

Correr desde backend/ con la configuración de tests (base SQLite en memoria):

    ..\\venv\\Scripts\\python manage.py test reportes.tests --settings=backend.settings_test
"""
from datetime import date
from unittest import mock

from alumnos.models import Alumno
from carreras.models import CarreraCursada
from ctacte.constantes import MES_INSCRIPCION, ESTADO_PAGADA, ESTADO_PARCIAL, ESTADO_PENDIENTE, ESTADO_VENCIDA
from ctacte.models import Cuota
from ctacte import services
from ctacte.tests import ADMIN, HOY, BaseCobros

from carreras import estados
from carreras.models import Estado
from .repositories.alumnos_repo import get_cambios_de_carrera, get_charts_alumnos, get_kpis_alumnos
from .services.alumnos_service import get_alumnos_data
from .repositories.contabilidad_repo import get_charts_cont, get_kpis_cont
from .services.contabilidad_service import get_contabilidad_data


class BaseEstadisticas(BaseCobros):
    """Parte de la base de Cobros: un alumno activo en Ingeniería con Marzo a
    Junio de 2026 vencidas ($1.000 cada una) y la inscripción pendiente."""

    def setUp(self):
        super().setUp()
        parche = mock.patch('reportes.repositories.contabilidad_repo.date', wraps=date)
        parche.start().today.return_value = HOY
        self.addCleanup(parche.stop)

    def saldar(self, mes, pagado=None):
        """Deja la cuota pagada (o con un pago a cuenta) sin pasar por un cobro."""
        cuota = self.cuota(mes)
        cuota.importe_pagado = cuota.importe if pagado is None else pagado
        cuota.estado_id = ESTADO_PAGADA if pagado is None else ESTADO_PARCIAL
        cuota.save()
        return cuota

    def kpis(self):
        return get_kpis_cont()["kpis"]


class KpisMorosidadTests(BaseEstadisticas):

    def test_cuenta_las_cuotas_reales_vencidas_del_anio(self):
        k = self.kpis()
        self.assertEqual(k["cuotas_cobradas"], 0)
        self.assertEqual(k["cuotas_estimadas_anio"], 4)
        self.assertEqual(k["tasa_morosidad"], "100,00 %")

    def test_una_cuota_pagada_baja_la_morosidad(self):
        self.saldar(3)
        k = self.kpis()
        self.assertEqual(k["cuotas_cobradas"], 1)
        self.assertEqual(k["cuotas_estimadas_anio"], 4)
        self.assertEqual(k["tasa_morosidad"], "75,00 %")

    def test_un_pago_a_cuenta_no_cuenta_como_cuota_cobrada(self):
        self.saldar(3, pagado=400)
        k = self.kpis()
        self.assertEqual(k["cuotas_cobradas"], 0)
        self.assertEqual(k["tasa_morosidad"], "100,00 %")

    def test_la_cuota_que_todavia_no_vencio_no_entra(self):
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=7, anio=2026,
                             estado_id=ESTADO_PENDIENTE, importe=1000)
        self.assertEqual(self.kpis()["cuotas_estimadas_anio"], 4)

    def test_las_cuotas_de_otros_anios_no_entran_en_el_indicador_del_anio(self):
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=11, anio=2012,
                             estado_id=ESTADO_VENCIDA, importe=50)
        self.assertEqual(self.kpis()["cuotas_estimadas_anio"], 4)

    def test_sin_cuotas_no_divide_por_cero(self):
        Cuota.objects.all().delete()
        k = self.kpis()
        self.assertEqual(k["cuotas_estimadas_anio"], 0)
        self.assertEqual(k["tasa_morosidad"], "0,00 %")


class AlumnosAlDiaTests(BaseEstadisticas):

    def test_el_unico_activo_debe(self):
        self.assertEqual(self.kpis()["alumnos_al_dia"], "0,00 %")

    def test_un_activo_sin_cuotas_vencidas_esta_al_dia(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.carrera, id_estado=self.activo,
                                      anio_ingreso=2026)
        self.assertEqual(self.kpis()["alumnos_al_dia"], "50,00 %")

    def test_al_pagar_todo_lo_vencido_queda_al_dia(self):
        for mes in (3, 4, 5, 6):
            self.saldar(mes)
        self.assertEqual(self.kpis()["alumnos_al_dia"], "100,00 %")

    def test_una_deuda_vieja_tambien_saca_del_al_dia(self):
        for mes in (3, 4, 5, 6):
            self.saldar(mes)
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=11, anio=2015,
                             estado_id=ESTADO_VENCIDA, importe=50)
        self.assertEqual(self.kpis()["alumnos_al_dia"], "0,00 %")

    def test_la_deuda_historica_no_cuenta(self):
        # Decisión 2026-12-10: la deuda de 2012 o antes se cobra, pero queda
        # fuera de los indicadores
        for mes in (3, 4, 5, 6):
            self.saldar(mes)
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=11, anio=2012,
                             estado_id=ESTADO_VENCIDA, importe=50)
        self.assertEqual(self.kpis()["alumnos_al_dia"], "100,00 %")

    def test_quien_no_tiene_carrera_activa_no_cuenta(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.carrera, id_estado=self.baja,
                                      anio_ingreso=2020)
        self.assertEqual(self.kpis()["alumnos_al_dia"], "0,00 %")


class TopMorososTests(BaseEstadisticas):

    def test_muestra_la_deuda_real_con_cuotas_y_desde_cuando(self):
        top = get_charts_cont()["top_morosos"]
        self.assertEqual(len(top), 1)
        fila = top[0]
        self.assertEqual(fila["id_alumno"], self.alumno.pk)
        self.assertEqual(fila["alumno"], "Uno, Deudor")
        self.assertEqual(fila["carrera"], "Ingeniería")
        self.assertEqual(fila["cuotas"], 4)
        self.assertEqual(fila["desde"], "Marzo 2026")
        self.assertEqual(fila["deuda"], 4000.0)

    def test_descuenta_lo_pagado_a_cuenta_y_las_cuotas_pagadas(self):
        self.saldar(3)
        self.saldar(4, pagado=400)
        fila = get_charts_cont()["top_morosos"][0]
        self.assertEqual(fila["cuotas"], 3)
        self.assertEqual(fila["desde"], "Abril 2026")
        self.assertEqual(fila["deuda"], 2600.0)

    def test_la_inscripcion_pendiente_no_es_mora(self):
        for mes in (3, 4, 5, 6):
            self.saldar(mes)
        self.assertEqual(get_charts_cont()["top_morosos"], [])

    def test_ordena_por_deuda_y_separa_por_carrera(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.otra, id_estado=self.activo,
                                      anio_ingreso=2026)
        Cuota.objects.create(alumno=self.otro, carrera=self.otra, mes_id=5, anio=2026,
                             estado_id=ESTADO_VENCIDA, importe=1000)
        top = get_charts_cont()["top_morosos"]
        self.assertEqual([(f["alumno"], f["carrera"], f["deuda"]) for f in top],
                         [("Uno, Deudor", "Ingeniería", 4000.0), ("Dos, AlDia", "Derecho", 1000.0)])

    def test_el_filtro_de_carrera_acota_los_morosos(self):
        self.assertEqual(get_charts_cont(carrera_id=self.otra.pk)["top_morosos"], [])
        self.assertEqual(len(get_charts_cont(carrera_id=self.carrera.pk)["top_morosos"]), 1)

    def test_corta_en_quince(self):
        for i in range(20):
            alumno = Alumno.objects.create(nombre=f'N{i}', apellido=f'A{i:02d}', dni=40000000 + i)
            Cuota.objects.create(alumno=alumno, carrera=self.otra, mes_id=3, anio=2026,
                                 estado_id=ESTADO_VENCIDA, importe=100 + i)
        top = get_charts_cont()["top_morosos"]
        self.assertEqual(len(top), 15)
        self.assertEqual(top[0]["deuda"], 4000.0)
        self.assertEqual(top[1]["deuda"], 119.0)


class DeudaPromedioTests(BaseEstadisticas):

    def deuda_por_carrera(self, **kw):
        datos = get_charts_cont(**kw)
        return dict(zip(datos["carreras"], datos["deuda_promedio"]))

    def test_promedia_entre_los_que_deben_y_no_entre_todos_los_activos(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.carrera, id_estado=self.activo,
                                      anio_ingreso=2026)
        deuda = self.deuda_por_carrera()
        self.assertEqual(deuda["Ingeniería"], 4000.0)
        self.assertNotIn("Derecho", deuda)   # sin deudores: no ocupa el gráfico

    def test_dos_deudores_de_la_misma_carrera(self):
        Cuota.objects.create(alumno=self.otro, carrera=self.carrera, mes_id=5, anio=2026,
                             estado_id=ESTADO_VENCIDA, importe=1000)
        self.assertEqual(self.deuda_por_carrera()["Ingeniería"], 2500.0)

    def test_la_proyeccion_cuenta_los_alumnos_activos(self):
        # Un activo en Ingeniería con cuota de $1.000; en junio quedan 6 meses
        # del ciclo (julio a diciembre).
        datos = get_charts_cont()
        self.assertEqual(datos["cuotas_restantes_ciclo"], 6)
        self.assertEqual(datos["proyeccion_ingresos"], "$ 6.000,00")


class ConCobros(BaseEstadisticas):
    """Para los tests que registran cobros: la inscripción es la deuda más
    vieja y hay que saldarla antes de poder cobrar una cuota."""

    def setUp(self):
        super().setUp()
        self.saldar(MES_INSCRIPCION)


class FormatoYCobrosTests(ConCobros):

    def test_los_importes_salen_con_el_formato_del_sistema(self):
        self.pagar(3)
        k = self.kpis()
        self.assertEqual(k["ingresos_mes"], "$ 1.000,00")
        self.assertEqual(k["ingresos_anio"], "$ 1.000,00")

    def test_el_cobro_promedio_es_el_de_este_anio(self):
        self.pagar(3)
        self.pagar(4, 5)
        self.assertEqual(self.kpis()["ticket_promedio"], "$ 1.500,00")

    def test_sin_cobros_el_promedio_es_cero(self):
        self.assertEqual(self.kpis()["ticket_promedio"], "$ 0,00")

    def test_un_cobro_anulado_no_suma(self):
        pago = self.pagar(3)[0]
        services.anular_pago(pago, "Error de carga", usuario=ADMIN)
        k = self.kpis()
        self.assertEqual(k["ingresos_mes"], "$ 0,00")
        self.assertEqual(k["cuotas_cobradas"], 0)


class DemoraPromedioTests(ConCobros):

    def demora_de_junio(self):
        datos = get_charts_cont(fecha_desde=date(2026, 6, 1), fecha_hasta=date(2026, 6, 30))
        self.assertEqual(datos["meses_demora"], ["Jun"])
        return datos["demora_mensual"][0]

    def test_cuenta_desde_el_dia_diez_del_mes_de_la_cuota(self):
        # Marzo vence el 10/03/2026 y se paga el 20/06/2026
        self.pagar(3)
        self.assertEqual(self.demora_de_junio(), float((HOY - date(2026, 3, 10)).days))

    def test_usa_el_anio_de_la_cuota_y_no_el_del_pago(self):
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=11, anio=2025,
                             estado_id=ESTADO_VENCIDA, importe=1000)
        services.registrar_pago(alumno=self.alumno, carrera_id=self.carrera.pk, metodo=self.efectivo,
                                seleccion=[{"mes": 11, "anio": 2025}], usuario=ADMIN)
        self.assertEqual(self.demora_de_junio(), float((HOY - date(2025, 11, 10)).days))

    def test_el_recargo_no_cuenta_como_otro_pago(self):
        self.pagar(3, con_recargo=True)
        self.pagar(4)
        esperado = ((HOY - date(2026, 3, 10)).days + (HOY - date(2026, 4, 10)).days) / 2
        self.assertEqual(self.demora_de_junio(), round(esperado, 1))

    def test_sin_pagos_da_cero(self):
        self.assertEqual(self.demora_de_junio(), 0)


class IndicadoresAlumnosTests(BaseEstadisticas):

    def nacido_hace(self, alumno, anios):
        alumno.fecha_nacimiento = date(date.today().year - anios, 5, 1)
        alumno.save()

    def test_sin_fechas_de_nacimiento_dice_sin_datos(self):
        self.assertEqual(get_kpis_alumnos()["kpis"]["edad_promedio"]["value"], "Sin datos")
        self.assertEqual(get_charts_alumnos()["charts_data"]["por_edad"], [0, 0, 0, 0])

    def test_una_fecha_de_nacimiento_de_este_anio_no_arrastra_el_promedio(self):
        self.nacido_hace(self.alumno, 26)
        self.nacido_hace(self.otro, 0)
        self.assertEqual(get_kpis_alumnos()["kpis"]["edad_promedio"]["value"], "26,0 años")
        self.assertEqual(get_charts_alumnos()["charts_data"]["por_edad"], [0, 1, 0, 0])

    def test_el_promedio_y_el_grafico_cuentan_a_los_mismos_alumnos(self):
        self.nacido_hace(self.alumno, 17)
        self.nacido_hace(self.otro, 40)
        self.assertEqual(get_kpis_alumnos()["kpis"]["edad_promedio"]["value"], "28,5 años")
        self.assertEqual(get_charts_alumnos()["charts_data"]["por_edad"], [1, 0, 0, 1])

    def test_no_muestra_retencion_ni_abandono(self):
        """Decisión del usuario (Sesión 51): con 1.126 cursadas "Eliminado" no se
        distingue quién egresó de quién abandonó (REP-04, REP-18)."""
        kpis = get_kpis_alumnos()["kpis"]
        self.assertEqual(kpis["alumnos_activos"]["value"], 1)
        self.assertNotIn("tasa_retencion", kpis)
        self.assertNotIn("tasa_abandono", kpis)
        self.assertNotIn("retencion_cohorte", get_charts_alumnos()["charts_data"])

    def test_dice_cuantos_tienen_edad_y_genero_cargados(self):
        self.nacido_hace(self.alumno, 30)
        datos = get_charts_alumnos()["charts_data"]
        self.assertEqual((datos["con_edad"], datos["con_genero"], datos["total_alumnos"]), (1, 0, 2))


class CambiosDeCarreraTests(BaseEstadisticas):
    """Pedido de los docentes: tasa de alumnos que cambian de carrera."""

    def cursada(self, carrera, estado_id, anio, **extra):
        Estado.objects.get_or_create(id_estado=estado_id, defaults={"descripcion": f"E{estado_id}"})
        return CarreraCursada.objects.create(alumno=self.otro, carrera=carrera, id_estado_id=estado_id,
                                             anio_ingreso=anio, **extra)

    def test_baja_y_otra_carrera_despues_es_un_cambio(self):
        self.cursada(self.carrera, estados.INACTIVO, 2025)
        self.cursada(self.otra, estados.ACTIVO, 2026)
        cambios = get_cambios_de_carrera()
        self.assertEqual((cambios["alumnos"], cambios["total_alumnos"], cambios["porcentaje"]), (1, 2, "50,0 %"))
        self.assertEqual(cambios["pares"], [{"name": f"{self.carrera.descripcion} → {self.otra.descripcion}", "value": 1}])
        self.assertEqual(cambios["por_anio"], {2026: 1})
        self.assertEqual(get_alumnos_data()["kpis"]["cambio_carrera"]["value"], "1 (50,0 %)")

    def test_el_egreso_no_es_un_cambio(self):
        self.cursada(self.carrera, estados.FINALIZADO, 2023)
        self.cursada(self.otra, estados.ACTIVO, 2026)
        self.assertEqual(get_cambios_de_carrera()["alumnos"], 0)

    def test_dos_carreras_del_mismo_anio_cuentan_solo_si_la_nueva_empezo_despues_de_la_baja(self):
        dejada = self.cursada(self.carrera, estados.INACTIVO, 2026)
        nueva = self.cursada(self.otra, estados.ACTIVO, 2026)
        self.assertEqual(get_cambios_de_carrera()["alumnos"], 0)  # sin fecha de baja: no se sabe
        CarreraCursada.objects.filter(pk=dejada.pk).update(fecha_baja=date(2026, 4, 1))
        CarreraCursada.objects.filter(pk=nueva.pk).update(inscripcion=date(2026, 4, 10))
        self.assertEqual(get_cambios_de_carrera()["alumnos"], 1)


class ServicioContabilidadTests(BaseEstadisticas):

    def test_arma_la_respuesta_completa(self):
        data = get_contabilidad_data()
        self.assertEqual(data["kpis"]["cuotas_estimadas_anio"], 4)
        self.assertIn("proyeccion_ingresos", data["kpis"])
        self.assertEqual(data["top_morosos"][0]["deuda"], 4000.0)
        self.assertEqual(data["series"]["deuda_promedio"], {"carreras": ["Ingeniería"], "valores": [4000.0]})
        self.assertEqual(data["periodo"], {"desde": "2026-03-01", "hasta": "2026-06-20"})


class FiltrosDeLaPestanaTests(ConCobros):
    """REP-41: el período y la carrera se aplican a todos los gráficos."""

    def test_medios_de_pago_respetan_periodo_y_carrera(self):
        self.pagar(3)
        self.pagar(4, metodo=self.transferencia)
        medios = {m["name"]: m["value"] for m in get_charts_cont()["medios_pago"]}
        self.assertEqual(medios, {"Efectivo": 1, "Transferencia": 1})
        self.assertEqual(get_charts_cont(carrera_id=self.otra.pk)["medios_pago"], [])
        self.assertEqual(get_charts_cont(fecha_desde=date(2026, 3, 1), fecha_hasta=date(2026, 5, 31))["medios_pago"], [])

    def test_ingresos_por_mes_en_una_consulta(self):
        self.pagar(3)
        datos = get_charts_cont(fecha_desde=date(2026, 5, 1), fecha_hasta=date(2026, 6, 30))
        self.assertEqual(datos["meses_ingresos"], ["May", "Jun"])
        self.assertEqual(datos["ingresos_mensuales"], [0.0, 1000.0])
