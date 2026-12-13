"""
Reglas de cobro decididas el 2026-12-10 (Sesión 64 de la bitácora):
vencimiento y ciclo configurables (COB-23), cuotas no pagadas al precio
vigente (COB-20, CAR-21), beca por porcentaje (COB-22), recargo fijo o en
porcentaje (CAR-24) y pago por adelantado (COB-21).
"""
from datetime import date
from decimal import Decimal

from carreras.models import Carrera, CarreraCursada
from valores.models import Valor

from . import constantes, services
from .constantes import (
    CONCEPTO_CUOTA, CONCEPTO_INSCRIPCION, CONCEPTO_RECARGO, ESTADO_PAGADA, ESTADO_PARCIAL,
    ESTADO_PENDIENTE, ESTADO_VENCIDA, MES_INSCRIPCION,
)
from .models import Cuota, ParametrosCobro
from .tests import ADMIN, SECRETARIA, BaseCobros, cuotas_sel
from .views import MesesPendientes, ParametrosCobroAPI


def parametros(**kw):
    fila, _ = ParametrosCobro.objects.get_or_create(pk=1)
    for k, v in kw.items():
        setattr(fila, k, v)
    fila.save()


class VencimientoConfigurableTests(BaseCobros):

    def test_por_defecto_vence_el_10(self):
        self.assertEqual(constantes.fecha_vencimiento(2026, 6), date(2026, 6, 10))

    def test_fin_de_semana_pasa_al_lunes(self):
        # 10/10/2026 es sábado; 10/5/2026, domingo
        self.assertEqual(constantes.fecha_vencimiento(2026, 10), date(2026, 10, 12))
        self.assertEqual(constantes.fecha_vencimiento(2026, 5), date(2026, 5, 11))

    def test_dia_configurado(self):
        parametros(dia_vencimiento=20)
        self.assertEqual(constantes.fecha_vencimiento(2026, 6), date(2026, 6, 22))   # sábado 20 → lunes 22
        self.assertFalse(constantes.esta_vencida(2026, 6, date(2026, 6, 21)))
        self.assertTrue(constantes.esta_vencida(2026, 6, date(2026, 6, 23)))

    def test_q_vencidas_respeta_el_corrimiento_entre_meses(self):
        parametros(dia_vencimiento=28)
        # 28/2/2026 es sábado → vence el lunes 2/3: el 1/3 todavía no venció
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=2, anio=2026,
                             estado_id=ESTADO_PENDIENTE, importe=1000)
        vencidas = lambda hoy: set(Cuota.objects.filter(services.q_vencidas(hoy), anio=2026)
                                   .values_list("mes_id", flat=True))
        self.assertNotIn(2, vencidas(date(2026, 3, 1)))
        self.assertIn(2, vencidas(date(2026, 3, 3)))
        self.assertNotIn(MES_INSCRIPCION, vencidas(date(2026, 12, 31)))

    def test_ciclo_configurable(self):
        parametros(mes_inicio_ciclo=4, mes_fin_ciclo=11)
        self.assertEqual(constantes.meses_cuota(), tuple(range(4, 12)))
        self.assertIn("motivo", services.generar_cuotas_mes(2026, 3))
        self.assertEqual(constantes.texto_ciclo(), "de abril a noviembre")

    def test_api_solo_admin_cambia_y_valida(self):
        datos = {"dia_vencimiento": 15, "mes_inicio_ciclo": 3, "mes_fin_ciclo": 12, "anio_deuda_historica": 2012}
        self.assertEqual(self.api(ParametrosCobroAPI, 'put', datos, usuario=SECRETARIA).status_code, 403)
        self.assertEqual(self.api(ParametrosCobroAPI, 'put', {**datos, "dia_vencimiento": 31}).status_code, 400)
        self.assertEqual(self.api(ParametrosCobroAPI, 'put', {**datos, "mes_inicio_ciclo": 12,
                                                              "mes_fin_ciclo": 3}).status_code, 400)
        r = self.api(ParametrosCobroAPI, 'put', datos)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.api(ParametrosCobroAPI, usuario=SECRETARIA).data["dia_vencimiento"], 15)


class PrecioVigenteTests(BaseCobros):

    def aumentar(self, importe, desde=date(2026, 6, 1), concepto=CONCEPTO_CUOTA, carrera=None):
        Valor.objects.create(id_carrera=carrera or self.carrera, id_concepto_id=concepto,
                             importe=importe, fecha_inicio=desde)

    def test_las_cuotas_no_pagadas_pasan_al_precio_nuevo(self):
        self.pagar(MES_INSCRIPCION, 3)                      # pagadas: no cambian
        self.pagar(4, importe=400)                          # parcial: cambia el total
        self.aumentar(1500)
        services.actualizar_cuotas_al_precio_vigente(hoy=services.date(2026, 6, 20))
        self.assertEqual(self.cuota(3).importe, Decimal("1000.00"))
        abril = self.cuota(4)
        self.assertEqual((abril.importe, abril.estado_id), (Decimal("1500.00"), ESTADO_PARCIAL))
        self.assertEqual(self.cuota(5).importe, Decimal("1500.00"))
        saldo, _ = services.importe_adeudado(abril)
        self.assertEqual(saldo, Decimal("1100.00"))

    def test_aumento_programado_se_aplica_desde_su_fecha(self):
        self.aumentar(2000, desde=date(2026, 7, 1))
        services.actualizar_cuotas_al_precio_vigente(hoy=date(2026, 6, 20))
        self.assertEqual(self.cuota(5).importe, Decimal("1000.00"))
        services.actualizar_cuotas_al_precio_vigente(hoy=date(2026, 7, 1))
        self.assertEqual(self.cuota(5).importe, Decimal("2000.00"))

    def test_si_baja_el_precio_y_lo_pagado_alcanza_queda_pagada(self):
        self.pagar(MES_INSCRIPCION, 3, 4, importe=500 + 1000 + 800)
        self.assertEqual(self.cuota(4).estado_id, ESTADO_PARCIAL)
        self.aumentar(800)
        services.actualizar_cuotas_al_precio_vigente(hoy=date(2026, 6, 20))
        self.assertEqual(self.cuota(4).estado_id, ESTADO_PAGADA)

    def test_sin_precio_no_se_toca(self):
        sin_precio = Carrera.objects.create(descripcion='Sin precio', id_estado=self.activo)
        c = Cuota.objects.create(alumno=self.alumno, carrera=sin_precio, mes_id=3, anio=2026,
                                 estado_id=ESTADO_VENCIDA, importe=0)
        services.actualizar_cuotas_al_precio_vigente(hoy=date(2026, 6, 20))
        c.refresh_from_db()
        self.assertEqual(c.importe, Decimal("0.00"))

    def test_la_tarea_diaria_aplica_el_precio_vigente(self):
        self.aumentar(1200)
        services.tarea_diaria(date(2026, 6, 20))
        self.assertEqual(self.cuota(6).importe, Decimal("1200.00"))
        self.assertEqual(self.cuota(MES_INSCRIPCION).importe, Decimal("500.00"))


class BecaTests(BaseCobros):

    def becar(self, porcentaje):
        CarreraCursada.objects.filter(alumno=self.alumno, carrera=self.carrera).update(beca_porcentaje=porcentaje)

    def test_la_beca_descuenta_la_cuota_y_no_la_inscripcion(self):
        self.becar(25)
        services.actualizar_cuotas_al_precio_vigente(hoy=date(2026, 6, 20))
        self.assertEqual(self.cuota(3).importe, Decimal("750.00"))
        self.assertEqual(self.cuota(MES_INSCRIPCION).importe, Decimal("500.00"))

    def test_las_cuotas_nuevas_salen_con_la_beca(self):
        self.becar(50)
        Cuota.objects.filter(mes_id=6).delete()
        services.generar_cuotas_mes(2026, 6)
        self.assertEqual(self.cuota(6).importe, Decimal("500.00"))

    def test_beca_completa_deja_la_cuota_pagada(self):
        self.becar(100)
        Cuota.objects.filter(mes_id=6).delete()
        services.generar_cuotas_mes(2026, 6)
        self.assertEqual(self.cuota(6).estado_id, ESTADO_PAGADA)
        services.actualizar_cuotas_al_precio_vigente(hoy=date(2026, 6, 20))
        self.assertEqual(self.cuota(5).estado_id, ESTADO_PAGADA)


class RecargoPorcentajeTests(BaseCobros):

    def test_recargo_en_porcentaje_de_la_cuota(self):
        Carrera.objects.filter(pk=self.carrera.pk).update(recargo_tipo=Carrera.RECARGO_PORCENTAJE)
        Valor.objects.create(id_carrera=self.carrera, id_concepto_id=CONCEPTO_RECARGO, importe=10,
                             fecha_inicio=date(2026, 6, 1))
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION, 3), con_recargo=True)
        self.assertEqual(cot["total_recargos"], Decimal("100.00"))      # 10 % de $1.000; la inscripción no lleva
        self.assertEqual(cot["recargo_tipo"], "PORCENTAJE")

    def test_recargo_fijo_sigue_igual(self):
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION, 3, 4), con_recargo=True)
        self.assertEqual(cot["total_recargos"], Decimal("200.00"))


class PagoAdelantadoTests(BaseCobros):

    def test_despues_de_la_deuda_se_pueden_adelantar_meses_del_ciclo(self):
        sel = cuotas_sel(MES_INSCRIPCION, 3, 4, 5, 6, 7, 8)
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, sel)
        self.assertEqual([i["adelanto"] for i in cot["items"]], [False] * 5 + [True, True])
        self.assertEqual(cot["total"], Decimal("6500.00"))
        pago, _ = self.pagar(MES_INSCRIPCION, 3, 4, 5, 6, 7, 8)
        julio = self.cuota(7)
        self.assertEqual((julio.estado_id, julio.importe), (ESTADO_PAGADA, Decimal("1000.00")))
        # La tarea diaria de julio no la vuelve a generar
        self.assertEqual(services.generar_cuotas_mes(2026, 7)["generadas"], 0)

    def test_no_se_adelanta_salteando_deuda(self):
        with self.assertRaises(services.ErrorCobro):
            services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(7))

    def test_cursada_inactiva_no_adelanta(self):
        CarreraCursada.objects.filter(alumno=self.alumno).update(id_estado=self.baja)
        self.assertEqual(services.cuotas_adelantables(self.alumno.pk, self.carrera.pk, date(2026, 6, 20)), [])

    def test_la_cuenta_muestra_los_meses_a_adelantar(self):
        r = self.api(MesesPendientes, datos={"alumno": self.alumno.pk})
        meses = r.data["meses"]["2026"]
        adelantos = [m["id_mes"] for m in meses if m.get("adelanto")]
        self.assertEqual(adelantos, list(range(7, 13)))


class PrimeraCuotaFueraDeTerminoTests(BaseCobros):
    """Decisión del 2026-12-11: quien se inscribe pasado el día de vencimiento
    paga esa primera cuota al vencimiento del mes siguiente (no nace vencida
    ni lleva recargo)."""

    def inscribir_otro(self, fecha):
        cc = CarreraCursada.objects.create(alumno=self.otro, carrera=self.carrera,
                                           id_estado=self.activo, anio_ingreso=2026)
        CarreraCursada.objects.filter(pk=cc.pk).update(inscripcion=fecha)   # auto_now_add

    def test_fecha_del_vencimiento_propio(self):
        self.assertEqual(constantes.vencimiento_primera_cuota(2026, 6, date(2026, 6, 20)), date(2026, 7, 10))
        self.assertIsNone(constantes.vencimiento_primera_cuota(2026, 6, date(2026, 6, 10)))
        self.assertIsNone(constantes.vencimiento_primera_cuota(2026, 6, date(2026, 5, 30)))
        # Diciembre pasa a enero del año siguiente (10/1/2027 es domingo → lunes 11)
        self.assertEqual(constantes.vencimiento_primera_cuota(2026, 12, date(2026, 12, 11)), date(2027, 1, 11))
        self.assertIsNone(constantes.vencimiento_primera_cuota(2026, MES_INSCRIPCION, date(2026, 12, 11)))

    def test_la_cuota_se_genera_pendiente_y_sin_recargo(self):
        self.inscribir_otro(date(2026, 6, 15))
        Cuota.objects.filter(mes_id=6).delete()
        services.generar_cuotas_mes(2026, 6)          # hoy: 20/6
        cuota = Cuota.objects.get(alumno=self.otro, mes_id=6, anio=2026)
        self.assertEqual((cuota.estado_id, cuota.vencimiento), (ESTADO_PENDIENTE, date(2026, 7, 10)))
        # La de quien ya cursaba sigue igual: vencida, sin vencimiento propio
        propia = Cuota.objects.get(alumno=self.alumno, mes_id=6, anio=2026)
        self.assertEqual((propia.estado_id, propia.vencimiento), (ESTADO_VENCIDA, None))

        vencidas = lambda hoy: set(Cuota.objects.filter(services.q_vencidas(hoy), alumno=self.otro)
                                   .values_list("mes_id", flat=True))
        self.assertEqual(vencidas(date(2026, 6, 20)), set())
        self.assertEqual(vencidas(date(2026, 7, 11)), {6})

        cot = services.cotizar(self.otro.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION, 6), con_recargo=True,
                               hoy=date(2026, 6, 20))
        junio = cot["items"][1]
        self.assertEqual((junio["atrasada"], junio["recargo"], junio["vencimiento"]),
                         (False, Decimal("0"), date(2026, 7, 10)))

        self.assertEqual(services.marcar_vencidas(date(2026, 6, 25)), 0)
        services.marcar_vencidas(date(2026, 7, 11))
        cuota.refresh_from_db()
        self.assertEqual(cuota.estado_id, ESTADO_VENCIDA)
