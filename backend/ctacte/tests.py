"""
Tests de Cobros y cuenta corriente.

Correr desde backend/ con la configuración de tests (base SQLite en memoria):

    ..\\venv\\Scripts\\python manage.py test ctacte.tests --settings=backend.settings_test
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.core import mail
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from alumnos.models import Alumno
from carreras.models import Carrera, CarreraCursada, Estado
from valores.models import Concepto, Valor

from . import constantes, services
from .constantes import (
    CONCEPTO_CUOTA, CONCEPTO_INSCRIPCION, CONCEPTO_RECARGO, DIAS_ANULACION, DIAS_FECHA_ATRAS,
    ESTADO_PAGADA, ESTADO_PARCIAL, ESTADO_PENDIENTE, ESTADO_VENCIDA, MES_INSCRIPCION,
)
from .models import Cuota, EstadoCuota, EstadoTarea, MesPago, MetodoPago, Pago, PagoDetalle
from .views import (
    AnularPago, Caja, CotizarPago, Deudores, EnviarComprobante, EstadoCuotas, GenerarCuotasMes,
    MesesPendientes, MetodoPagoDetail, MetodoPagoListCreate, PagoDetail, PagoListCreate,
    RegistrarPago, ResumenCobrosHoy, ResumenMesActual,
)

# Usuario es un modelo no administrado (sin tabla en la base de tests): para
# las vistas alcanza con un objeto que tenga lo que miran los permisos.
ADMIN = SimpleNamespace(id=1, pk=1, nombre='Ana', apellido='Admin', username='admin', rol='ADMIN',
                        is_authenticated=True)
SECRETARIA = SimpleNamespace(id=2, pk=2, nombre='Sol', apellido='Caja', username='sol', rol='SECRETARIA',
                             is_authenticated=True)

HOY = date(2026, 6, 20)        # Marzo, Abril, Mayo y Junio ya vencieron (día 10)
MESES = {1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril', 5: 'Mayo', 6: 'Junio', 7: 'Julio',
         8: 'Agosto', 9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre', 13: 'Inscripcion'}


def cuotas_sel(*meses, anio=2026):
    return [{"mes": m, "anio": anio} for m in meses]


def ruta_de(vista, **kwargs):
    """Ruta registrada en ctacte/urls.py para esa vista (ej. /ctacte/pagos/3/)."""
    from django.urls import reverse
    from . import urls
    for patron in urls.urlpatterns:
        if getattr(patron.callback, 'view_class', None) is vista:
            return reverse(f'ctacte:{patron.name}', kwargs=kwargs or None)
    raise LookupError(f'{vista.__name__} no tiene ruta en ctacte/urls.py')


class BaseCobros(TestCase):
    """Catálogos mínimos con los mismos ids que la base real."""

    @classmethod
    def setUpTestData(cls):
        cls.activo = Estado.objects.create(id_estado=1, descripcion='Activo')
        cls.baja = Estado.objects.create(id_estado=2, descripcion='Inactivo')
        # Los cinco estados, como en la base real (el historial de estados los
        # referencia: sin ellos un cambio a Eliminado rompía la clave foránea)
        for pk, d in ((3, 'Eliminado'), (4, 'Finalizado'), (5, 'Ingresante')):
            Estado.objects.create(id_estado=pk, descripcion=d)
        for pk, desc in ((ESTADO_PAGADA, 'Pagada'), (ESTADO_PENDIENTE, 'Pendiente'),
                         (ESTADO_VENCIDA, 'Vencida'), (ESTADO_PARCIAL, 'Parcial')):
            EstadoCuota.objects.create(id_estado=pk, descripcion=desc)
        for pk, desc in MESES.items():
            MesPago.objects.create(id_mes=pk, descripcion=desc)
        for pk, desc in ((CONCEPTO_CUOTA, 'Cuota'), (CONCEPTO_RECARGO, 'Recargo'), (3, 'Otro'),
                         (CONCEPTO_INSCRIPCION, 'Inscripcion')):
            Concepto.objects.create(id_concepto=pk, descripcion=desc)
        cls.efectivo = MetodoPago.objects.create(id_metodo_pago=1, descripcion='Efectivo')
        cls.transferencia = MetodoPago.objects.create(id_metodo_pago=2, descripcion='Transferencia')

        cls.carrera = Carrera.objects.create(descripcion='Ingeniería', id_estado=cls.activo)
        cls.otra = Carrera.objects.create(descripcion='Derecho', id_estado=cls.activo)
        for carrera in (cls.carrera, cls.otra):
            Valor.objects.create(id_carrera=carrera, id_concepto_id=CONCEPTO_CUOTA, importe=1000,
                                 fecha_inicio=date(2026, 1, 1))
            Valor.objects.create(id_carrera=carrera, id_concepto_id=CONCEPTO_INSCRIPCION, importe=500,
                                 fecha_inicio=date(2026, 1, 1))
        Valor.objects.create(id_carrera=cls.carrera, id_concepto_id=CONCEPTO_RECARGO, importe=100,
                             fecha_inicio=date(2026, 1, 1))

        cls.alumno = Alumno.objects.create(nombre='Deudor', apellido='Uno', dni=30111222,
                                           email='deudor@test.com', prefijo=351, telefono=5551111)
        cls.otro = Alumno.objects.create(nombre='AlDia', apellido='Dos', dni=30333444)

    def setUp(self):
        # Fecha fija: los vencimientos dependen del día
        for modulo in ('ctacte.services.date', 'ctacte.views.date'):
            parche = mock.patch(modulo, wraps=date)
            parche.start().today.return_value = HOY
            self.addCleanup(parche.stop)
        ahora = timezone.make_aware(datetime(HOY.year, HOY.month, HOY.day, 15, 0))
        parche = mock.patch('django.utils.timezone.now', return_value=ahora)
        parche.start()
        self.addCleanup(parche.stop)

        # La señal de carreras crea la cuota de inscripción (Pendiente, $500)
        CarreraCursada.objects.create(alumno=self.alumno, carrera=self.carrera, id_estado=self.activo,
                                      anio_ingreso=2026)
        for mes in (3, 4, 5, 6):
            Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=mes, anio=2026,
                                 estado_id=ESTADO_VENCIDA, importe=1000)
        # La fecha de inscripción la pone la base con el día real: en los
        # tests, una cursada "de antes" (sin fecha, como las cargadas antes
        # de que existiera la columna).
        CarreraCursada.objects.update(inscripcion=None)
        constantes.invalidar_parametros()
        self.addCleanup(constantes.invalidar_parametros)

    # ---- atajos ----
    def cuota(self, mes, alumno=None, carrera=None, anio=2026):
        return Cuota.objects.get(alumno=alumno or self.alumno, carrera=carrera or self.carrera,
                                 mes_id=mes, anio=anio)

    def pagar(self, *meses, usuario=ADMIN, **kw):
        kw.setdefault("metodo", self.efectivo)
        return services.registrar_pago(alumno=self.alumno, carrera_id=self.carrera.pk,
                                       seleccion=cuotas_sel(*meses), usuario=usuario, **kw)

    def api(self, vista, metodo='get', datos=None, usuario=ADMIN, **kwargs):
        # Con la ruta real de la vista: el permiso por rol se decide por la ruta
        ruta = ruta_de(vista, **kwargs)
        fabrica = APIRequestFactory()
        if metodo == 'get':
            request = fabrica.get(ruta, datos or {})
        else:
            request = getattr(fabrica, metodo)(ruta, datos or {}, format='json')
        force_authenticate(request, user=usuario)
        return vista.as_view()(request, **kwargs)


class SaldoAFavorTests(BaseCobros):
    """COB-25: cobrar de más deja saldo a favor; se usa en el próximo cobro."""

    def test_cobrar_de_mas_solo_con_el_tilde(self):
        with self.assertRaises(services.ErrorCobro):
            self.pagar(MES_INSCRIPCION, importe="800")
        pago, info = self.pagar(MES_INSCRIPCION, importe="800", dejar_a_favor=True)
        self.assertEqual(pago.importe_total, Decimal("800.00"))          # la plata que entró
        self.assertEqual(info["saldo_a_favor_nuevo"], 300.0)
        self.assertEqual(services.saldo_a_favor(self.alumno.pk, self.carrera.pk), Decimal("300.00"))
        self.assertEqual(sum(d.importe for d in PagoDetalle.objects.filter(pago=pago)), Decimal("500.00"))

    def test_usar_el_saldo_y_anular_en_orden(self):
        primero, _ = self.pagar(MES_INSCRIPCION, importe="800", dejar_a_favor=True)
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(3), usar_saldo=True)
        self.assertEqual(cot["saldo_usado"], Decimal("300.00"))
        self.assertEqual(cot["a_cobrar"], cot["total"] - Decimal("300.00"))
        segundo, info = self.pagar(3, usar_saldo=True)
        self.assertEqual(segundo.importe_total, cot["total"] - Decimal("300.00"))
        self.assertEqual(info["saldo_a_favor"], 0.0)
        self.assertEqual(Cuota.objects.get(alumno=self.alumno, mes_id=3, anio=2026).estado_id, ESTADO_PAGADA)
        # El primero no se puede anular mientras su saldo esté usado
        with self.assertRaises(services.ErrorCobro):
            services.anular_pago(primero, "error de carga", usuario=ADMIN)
        services.anular_pago(segundo, "error de carga", usuario=ADMIN)
        self.assertEqual(services.saldo_a_favor(self.alumno.pk, self.carrera.pk), Decimal("300.00"))
        primero.refresh_from_db()
        services.anular_pago(primero, "error de carga", usuario=ADMIN)
        self.assertEqual(services.saldo_a_favor(self.alumno.pk, self.carrera.pk), Decimal("0"))

    def test_saldo_que_cubre_todo_cobra_cero(self):
        self.pagar(MES_INSCRIPCION, importe="500")
        total3 = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(3))["total"]
        self.pagar(3, importe=str(total3 * 2), dejar_a_favor=True)   # deja una cuota a favor
        pago, info = self.pagar(4, importe="0", usar_saldo=True)
        self.assertEqual((pago.importe_total, info["saldo_usado"]), (Decimal("0.00"), float(total3)))
        with self.assertRaises(services.ErrorCobro):     # sin saldo, $0 no
            self.pagar(5, importe="0", usar_saldo=True)


class CotizarTests(BaseCobros):

    def test_la_inscripcion_se_paga_primero_y_no_vence(self):
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION))
        self.assertEqual(cot["total"], Decimal("500.00"))
        self.assertFalse(cot["hay_atrasadas"])
        self.assertIsNone(cot["items"][0]["vencimiento"])

    def test_no_se_puede_saltear_la_cuota_mas_vieja(self):
        with self.assertRaisesMessage(services.ErrorCobro, "se pagan en orden"):
            services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(3))
        with self.assertRaisesMessage(services.ErrorCobro, "se pagan en orden"):
            services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION, 4))

    def test_seleccion_vacia_repetida_o_invalida(self):
        with self.assertRaisesMessage(services.ErrorCobro, "al menos una cuota"):
            services.cotizar(self.alumno.pk, self.carrera.pk, [])
        with self.assertRaisesMessage(services.ErrorCobro, "repetida"):
            services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION, MES_INSCRIPCION))
        with self.assertRaisesMessage(services.ErrorCobro, "Mes inválido"):
            services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(14))
        with self.assertRaisesMessage(services.ErrorCobro, "mes y año"):
            services.cotizar(self.alumno.pk, self.carrera.pk, [{"mes": 3}])

    def test_alumno_que_no_cursa_la_carrera(self):
        with self.assertRaisesMessage(services.ErrorCobro, "no cursa esa carrera"):
            services.cotizar(self.alumno.pk, self.otra.pk, cuotas_sel(3))

    def test_recargo_solo_en_las_atrasadas_y_solo_si_se_pide(self):
        sel = cuotas_sel(MES_INSCRIPCION, 3, 4)
        sin = services.cotizar(self.alumno.pk, self.carrera.pk, sel)
        self.assertEqual(sin["total"], Decimal("2500.00"))
        self.assertEqual(sin["total_recargos"], Decimal("0"))
        self.assertEqual(sin["recargo_posible"], Decimal("200.00"))   # lo que se deja de cobrar
        con = services.cotizar(self.alumno.pk, self.carrera.pk, sel, con_recargo=True)
        self.assertEqual(con["total_recargos"], Decimal("200.00"))
        self.assertEqual(con["total"], Decimal("2700.00"))
        self.assertEqual([i["recargo"] for i in con["items"]], [Decimal("0"), Decimal("100.00"), Decimal("100.00")])

    def test_no_se_pagan_meses_de_un_ciclo_futuro(self):
        Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=3, anio=2027,
                             estado_id=ESTADO_PENDIENTE, importe=1000)
        with self.assertRaisesMessage(services.ErrorCobro, "ciclo futuro"):
            services.cotizar(self.alumno.pk, self.carrera.pk,
                             cuotas_sel(MES_INSCRIPCION, 3, 4, 5, 6) + cuotas_sel(*range(7, 13)) + cuotas_sel(3, anio=2027))

    def test_cuota_en_cero_toma_el_precio_de_su_mes(self):
        Cuota.objects.filter(pk=self.cuota(MES_INSCRIPCION).pk).update(importe=0)
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(MES_INSCRIPCION))
        self.assertEqual(cot["total"], Decimal("500.00"))

    def test_cuota_en_cero_sin_precio_cargado_no_se_puede_cobrar(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.otra, id_estado=self.activo, anio_ingreso=2026)
        Valor.objects.filter(id_carrera=self.otra).delete()
        Cuota.objects.filter(alumno=self.otro).update(importe=0)
        with self.assertRaisesMessage(services.ErrorCobro, "no tiene precio"):
            services.cotizar(self.otro.pk, self.otra.pk, cuotas_sel(MES_INSCRIPCION))


class RegistrarPagoTests(BaseCobros):

    def test_pago_total_deja_las_cuotas_pagadas_y_numera_el_recibo(self):
        pago, info = self.pagar(MES_INSCRIPCION, 3)
        self.assertEqual(pago.importe_total, Decimal("1500.00"))
        self.assertFalse(info["parcial"])
        self.assertEqual(pago.nro_recibo, 1)
        self.assertEqual(pago.registrado_por, "Ana Admin")
        self.assertEqual(pago.registrado_por_usuario, 1)
        self.assertIsNotNone(pago.fecha_registro)
        self.assertEqual(self.cuota(MES_INSCRIPCION).estado_id, ESTADO_PAGADA)
        self.assertEqual(self.cuota(3).estado_id, ESTADO_PAGADA)
        self.assertEqual(self.cuota(4).estado_id, ESTADO_VENCIDA)
        # Cada detalle queda vinculado a su cuota
        self.assertEqual(set(pago.detalles.values_list("cuota_id", flat=True)),
                         {self.cuota(MES_INSCRIPCION).pk, self.cuota(3).pk})

    def test_los_recibos_son_correlativos(self):
        primero, _ = self.pagar(MES_INSCRIPCION)
        segundo, _ = self.pagar(3)
        self.assertEqual((primero.nro_recibo, segundo.nro_recibo), (1, 2))

    def test_un_pago_rechazado_no_consume_numero_de_recibo(self):
        with self.assertRaises(services.ErrorCobro):
            self.pagar(MES_INSCRIPCION, importe=0)
        pago, _ = self.pagar(MES_INSCRIPCION)
        self.assertEqual(pago.nro_recibo, 1)

    def test_pago_parcial_reparte_de_la_mas_vieja_a_la_mas_nueva(self):
        pago, info = self.pagar(MES_INSCRIPCION, 3, 4, importe=1200)
        self.assertTrue(info["parcial"])
        self.assertEqual(info["cuotas_no_incluidas"], 1)            # Abril no entra
        self.assertEqual(pago.importe_total, Decimal("1200.00"))
        self.assertEqual(self.cuota(MES_INSCRIPCION).estado_id, ESTADO_PAGADA)
        marzo = self.cuota(3)
        self.assertEqual((marzo.estado_id, marzo.importe_pagado), (ESTADO_PARCIAL, Decimal("700.00")))
        self.assertEqual(self.cuota(4).importe_pagado, Decimal("0"))

    def test_el_saldo_de_una_parcial_se_paga_despues(self):
        self.pagar(MES_INSCRIPCION, 3, importe=1200)
        pago, info = self.pagar(3)
        self.assertEqual(pago.importe_total, Decimal("300.00"))
        self.assertFalse(info["parcial"])
        self.assertEqual(self.cuota(3).estado_id, ESTADO_PAGADA)

    def test_parcial_con_recargo_cobra_el_recargo_entero_antes_que_la_cuota(self):
        self.pagar(MES_INSCRIPCION)
        pago, _ = self.pagar(3, 4, con_recargo=True, importe=1500)
        # Marzo: recargo 100 + cuota 1000. Abril: recargo 100 + 300 a cuenta.
        self.assertEqual(pago.importe_total, Decimal("1500.00"))
        self.assertEqual(self.cuota(3).estado_id, ESTADO_PAGADA)
        self.assertEqual(self.cuota(4).importe_pagado, Decimal("300.00"))
        recargos = PagoDetalle.objects.filter(pago=pago, id_concepto_id=CONCEPTO_RECARGO)
        self.assertEqual(sum(r.importe for r in recargos), Decimal("200.00"))
        # El total del pago es exactamente la suma de sus detalles
        self.assertEqual(sum(d.importe for d in pago.detalles.all()), pago.importe_total)

    def test_el_recargo_no_se_cobra_dos_veces_al_pagar_el_saldo(self):
        self.pagar(MES_INSCRIPCION)
        self.pagar(3, con_recargo=True, importe=600)       # 100 de recargo + 500 a cuenta
        cot = services.cotizar(self.alumno.pk, self.carrera.pk, cuotas_sel(3), con_recargo=True)
        self.assertEqual(cot["total_recargos"], Decimal("0"))
        self.assertEqual(cot["total"], Decimal("500.00"))

    def test_importe_que_no_cubre_el_recargo(self):
        self.pagar(MES_INSCRIPCION)
        with self.assertRaisesMessage(services.ErrorCobro, "no alcanza a cubrir el recargo"):
            self.pagar(3, con_recargo=True, importe=100)

    def test_importe_mayor_al_total_cero_o_invalido(self):
        with self.assertRaisesMessage(services.ErrorCobro, "no puede superar"):
            self.pagar(MES_INSCRIPCION, importe=501)
        with self.assertRaisesMessage(services.ErrorCobro, "mayor a $0"):
            self.pagar(MES_INSCRIPCION, importe=0)
        with self.assertRaisesMessage(services.ErrorCobro, "Importe inválido"):
            self.pagar(MES_INSCRIPCION, importe="mucho")
        self.assertEqual(Pago.todos.count(), 0)

    def test_queda_constancia_del_recargo_que_no_se_cobro(self):
        self.pagar(MES_INSCRIPCION)
        pago, info = self.pagar(3, 4)                      # dos atrasadas, sin recargo
        self.assertEqual(pago.recargo_no_cobrado, Decimal("200.00"))
        self.assertEqual(info["recargo_no_cobrado"], 200.0)
        con, _ = self.pagar(5, con_recargo=True)
        self.assertEqual(con.recargo_no_cobrado, Decimal("0"))

    def test_metodo_dado_de_baja_no_se_puede_usar(self):
        self.efectivo.activo = False
        with self.assertRaisesMessage(services.ErrorCobro, "dado de baja"):
            self.pagar(MES_INSCRIPCION)

    def test_fecha_de_pago_futura_o_invalida(self):
        with self.assertRaisesMessage(services.ErrorCobro, "no puede ser futura"):
            self.pagar(MES_INSCRIPCION, fecha_pago=(HOY + timedelta(days=1)).isoformat())
        with self.assertRaisesMessage(services.ErrorCobro, "Fecha de pago inválida"):
            self.pagar(MES_INSCRIPCION, fecha_pago="ayer")

    def test_fecha_hacia_atras_tiene_tope_salvo_para_admin(self):
        vieja = (HOY - timedelta(days=DIAS_FECHA_ATRAS + 1)).isoformat()
        with self.assertRaisesMessage(services.ErrorCobro, "no puede ser anterior"):
            self.pagar(MES_INSCRIPCION, usuario=SECRETARIA, fecha_pago=vieja)
        limite = (HOY - timedelta(days=DIAS_FECHA_ATRAS)).isoformat()
        pago, _ = self.pagar(MES_INSCRIPCION, usuario=SECRETARIA, fecha_pago=limite)
        self.assertEqual(timezone.localtime(pago.fecha_pago).date().isoformat(), limite)
        pago, _ = self.pagar(3, usuario=ADMIN, fecha_pago="2020-03-05")
        self.assertEqual(timezone.localtime(pago.fecha_pago).date(), date(2020, 3, 5))


class AnularPagoTests(BaseCobros):

    def test_anular_devuelve_la_deuda_y_conserva_el_pago(self):
        pago, _ = self.pagar(MES_INSCRIPCION, 3)
        services.anular_pago(pago, "Se cargó al alumno equivocado", usuario=SECRETARIA)
        pago.refresh_from_db()
        self.assertTrue(pago.anulado)
        self.assertEqual(pago.anulado_por, "Sol Caja")
        self.assertEqual(pago.anulado_por_usuario, 2)
        self.assertEqual(self.cuota(MES_INSCRIPCION).estado_id, ESTADO_PENDIENTE)   # no vence
        self.assertEqual(self.cuota(3).estado_id, ESTADO_VENCIDA)
        self.assertEqual(self.cuota(3).importe_pagado, Decimal("0"))
        self.assertEqual(Pago.objects.count(), 0)          # el manager por defecto no lo cuenta
        self.assertEqual(Pago.todos.count(), 1)

    def test_anular_un_pago_a_cuenta_deja_el_resto_aplicado(self):
        self.pagar(MES_INSCRIPCION, 3, importe=900)        # 400 a cuenta de Marzo
        segundo, _ = self.pagar(3, importe=300)
        services.anular_pago(segundo, "Error de carga", usuario=ADMIN)
        marzo = self.cuota(3)
        self.assertEqual((marzo.estado_id, marzo.importe_pagado), (ESTADO_PARCIAL, Decimal("400.00")))

    def test_motivo_obligatorio_y_no_se_anula_dos_veces(self):
        pago, _ = self.pagar(MES_INSCRIPCION)
        with self.assertRaisesMessage(services.ErrorCobro, "motivo"):
            services.anular_pago(pago, "  ", usuario=ADMIN)
        services.anular_pago(pago, "Duplicado", usuario=ADMIN)
        with self.assertRaisesMessage(services.ErrorCobro, "ya está anulado"):
            services.anular_pago(Pago.todos.get(pk=pago.pk), "Otra vez", usuario=ADMIN)

    def test_pago_viejo_solo_lo_anula_un_admin(self):
        pago, _ = self.pagar(MES_INSCRIPCION)
        viejo = timezone.now() - timedelta(days=DIAS_ANULACION + 40)
        Pago.todos.filter(pk=pago.pk).update(fecha_registro=viejo, fecha_pago=viejo)
        pago.refresh_from_db()
        self.assertEqual(services.puede_anular(pago, SECRETARIA)[0], False)
        with self.assertRaisesMessage(services.ErrorCobro, "solo lo puede anular un administrador"):
            services.anular_pago(pago, "Es viejo", usuario=SECRETARIA)
        services.anular_pago(pago, "Autorizado", usuario=ADMIN)
        self.assertTrue(Pago.todos.get(pk=pago.pk).anulado)

    def test_avisa_si_quedan_cuotas_posteriores_pagadas(self):
        primero, _ = self.pagar(MES_INSCRIPCION)
        self.pagar(3)
        anulado = services.anular_pago(primero, "Prueba de hueco", usuario=ADMIN)
        self.assertTrue(any("en el medio" in a for a in anulado.avisos_anulacion))

    def test_avisa_si_no_encuentra_la_cuota(self):
        pago, _ = self.pagar(MES_INSCRIPCION)
        PagoDetalle.todos.filter(pago=pago).update(cuota=None)
        Cuota.objects.filter(pk=self.cuota(MES_INSCRIPCION).pk).delete()
        anulado = services.anular_pago(pago, "Sin cuota", usuario=ADMIN)
        self.assertTrue(any("No se encontró la cuota" in a for a in anulado.avisos_anulacion))

    def test_pago_sin_vinculo_a_la_cuota_se_busca_por_mes_y_anio(self):
        pago, _ = self.pagar(MES_INSCRIPCION)
        PagoDetalle.todos.filter(pago=pago).update(cuota=None)     # como los pagos históricos
        anulado = services.anular_pago(pago, "Histórico", usuario=ADMIN)
        self.assertEqual(anulado.avisos_anulacion, [])
        self.assertEqual(self.cuota(MES_INSCRIPCION).estado_id, ESTADO_PENDIENTE)


class GeneracionTests(BaseCobros):

    def test_generar_es_idempotente_y_usa_el_precio_del_mes(self):
        Cuota.objects.filter(mes_id=6).delete()
        self.assertEqual(services.generar_cuotas_mes(2026, 6), {"generadas": 1})
        self.assertEqual(services.generar_cuotas_mes(2026, 6), {"generadas": 0})
        junio = self.cuota(6)
        self.assertEqual(junio.importe, Decimal("1000.00"))
        self.assertEqual(junio.estado_id, ESTADO_VENCIDA)   # se generó ya pasado el día 10

    def test_no_genera_fuera_del_ciclo_ni_para_cursadas_inactivas_o_futuras(self):
        self.assertIn("motivo", services.generar_cuotas_mes(2026, 1))
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.carrera, id_estado=self.baja, anio_ingreso=2025)
        futura = Alumno.objects.create(nombre='Nuevo', apellido='Tres', dni=30555666)
        CarreraCursada.objects.create(alumno=futura, carrera=self.carrera, id_estado=self.activo, anio_ingreso=2027)
        CarreraCursada.objects.update(inscripcion=None)
        Cuota.objects.filter(mes_id=6).delete()
        self.assertEqual(services.generar_cuotas_mes(2026, 6), {"generadas": 1})

    def test_al_completar_un_mes_viejo_no_entra_quien_se_inscribio_despues(self):
        nuevo = Alumno.objects.create(nombre='Tarde', apellido='Cuatro', dni=30777888)
        cursada = CarreraCursada.objects.create(alumno=nuevo, carrera=self.carrera, id_estado=self.activo,
                                                anio_ingreso=2026)
        CarreraCursada.objects.filter(pk=cursada.pk).update(inscripcion=date(2026, 6, 1))
        Cuota.objects.filter(mes_id__in=(3, 6)).delete()
        self.assertEqual(services.generar_cuotas_mes(2026, 3), {"generadas": 1})    # solo el alumno viejo
        self.assertEqual(services.generar_cuotas_mes(2026, 6), {"generadas": 2})

    def test_marcar_vencidas(self):
        Cuota.objects.filter(mes_id__in=(3, 6)).update(estado_id=ESTADO_PENDIENTE)
        self.assertEqual(services.marcar_vencidas(date(2026, 6, 10)), 1)     # Junio vence el 10: todavía no
        self.assertEqual(self.cuota(6).estado_id, ESTADO_PENDIENTE)
        self.assertEqual(services.marcar_vencidas(date(2026, 6, 11)), 1)
        self.assertEqual(self.cuota(MES_INSCRIPCION).estado_id, ESTADO_PENDIENTE)   # la inscripción no vence

    def test_cuotas_en_cero_se_completan_cuando_la_carrera_tiene_precio(self):
        Cuota.objects.filter(mes_id=3).update(importe=0)
        self.assertEqual(services.completar_cuotas_sin_precio(), 1)
        self.assertEqual(self.cuota(3).importe, Decimal("1000.00"))
        self.assertEqual(services.completar_cuotas_sin_precio(), 0)

    def test_estado_de_generacion_detecta_meses_sin_cuotas(self):
        Cuota.objects.filter(mes_id=4).delete()
        estado = services.estado_generacion(HOY)
        self.assertEqual([m["mes"] for m in estado["meses"]], [3, 4, 5, 6])
        self.assertEqual([m["descripcion"] for m in estado["faltantes"]], ["Abril"])

    def test_la_tarea_diaria_deja_registrada_su_corrida(self):
        resultado = services.tarea_diaria(HOY)
        self.assertEqual(resultado["generadas"], 0)
        tarea = EstadoTarea.objects.get()
        self.assertTrue(tarea.ok)
        with mock.patch.object(services, "marcar_vencidas", side_effect=RuntimeError("sin base")):
            with self.assertRaises(RuntimeError):
                services.tarea_diaria(HOY)
        tarea.refresh_from_db()
        self.assertFalse(tarea.ok)
        self.assertIn("sin base", tarea.detalle)


class ApiTests(BaseCobros):

    def registrar(self, usuario=ADMIN, **extra):
        datos = {"id_alumno": self.alumno.pk, "id_carrera": self.carrera.pk, "id_metodo_pago": 1,
                 "cuotas": cuotas_sel(MES_INSCRIPCION)}
        datos.update(extra)
        return self.api(RegistrarPago, 'post', datos, usuario)

    def test_cotizar_y_registrar(self):
        r = self.api(CotizarPago, 'post', {"id_alumno": self.alumno.pk, "id_carrera": self.carrera.pk,
                                           "cuotas": cuotas_sel(MES_INSCRIPCION, 3), "recargo": True},
                     SECRETARIA)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["total"], 1600.0)
        self.assertEqual(r.data["items"][1]["vencimiento"], "10/03/2026")
        self.assertEqual(r.data["fecha_minima"], (HOY - timedelta(days=DIAS_FECHA_ATRAS)).isoformat())

        r = self.registrar(cuotas=cuotas_sel(MES_INSCRIPCION, 3), nro_comprobante=" 123 ")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["nro_recibo"], 1)
        self.assertEqual(r.data["nro_comprobante"], "123")
        self.assertEqual(r.data["carrera_nombre"], "Ingeniería")
        self.assertEqual(r.data["alumno_dni"], 30111222)

    def test_registrar_rechaza_datos_incompletos(self):
        self.assertEqual(self.registrar(id_alumno=99999).status_code, 400)
        self.assertEqual(self.registrar(id_metodo_pago=None).status_code, 400)
        r = self.registrar(cuotas=cuotas_sel(3))
        self.assertEqual(r.status_code, 400)
        self.assertIn("orden", r.data["error"])

    def test_listado_filtra_pagina_y_busca_por_recibo(self):
        self.registrar()
        self.registrar(usuario=SECRETARIA, cuotas=cuotas_sel(3), id_metodo_pago=2)
        r = self.api(PagoListCreate, datos={"limit": 1})
        self.assertEqual((r.data["total"], len(r.data["resultados"])), (2, 1))
        self.assertEqual(r.data["importe_total"], 1500.0)
        self.assertEqual(self.api(PagoListCreate, datos={"cobrador": "Sol Caja"}).data["total"], 1)
        self.assertEqual(self.api(PagoListCreate, datos={"metodo": 2}).data["total"], 1)
        self.assertEqual(self.api(PagoListCreate, datos={"search": "2"}).data["resultados"][0]["nro_recibo"], 2)
        self.assertEqual(self.api(PagoListCreate, datos={"search": "30111222"}).data["total"], 2)

    def test_listado_incluye_anulados_solo_si_se_pide(self):
        pk = self.registrar().data["id_pago"]
        r = self.api(AnularPago, 'post', {"motivo": "Prueba <b>"}, pk=pk)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["anulado"])
        self.assertEqual(self.api(PagoListCreate).data["total"], 0)
        r = self.api(PagoListCreate, datos={"incluir_anulados": "1"})
        self.assertEqual(r.data["total"], 1)
        self.assertEqual(r.data["importe_total"], 0)
        self.assertEqual(len(r.data["resultados"][0]["detalles"]), 1)
        self.assertEqual(self.api(AnularPago, 'post', {"motivo": "Otra vez"}, pk=pk).status_code, 400)

    def test_detalle_informa_si_se_puede_anular(self):
        pk = self.registrar().data["id_pago"]
        self.assertTrue(self.api(PagoDetail, usuario=SECRETARIA, pk=pk).data["puede_anular"])
        viejo = timezone.now() - timedelta(days=DIAS_ANULACION + 40)
        Pago.todos.filter(pk=pk).update(fecha_registro=viejo, fecha_pago=viejo)
        r = self.api(PagoDetail, usuario=SECRETARIA, pk=pk)
        self.assertFalse(r.data["puede_anular"])
        self.assertIn("administrador", r.data["motivo_no_anular"])
        self.assertTrue(self.api(PagoDetail, usuario=ADMIN, pk=pk).data["puede_anular"])

    def test_exportar_csv(self):
        self.registrar()
        r = self.api(PagoListCreate, datos={"formato": "csv"})
        texto = r.content.decode("utf-8")
        self.assertTrue(texto.startswith("﻿"))
        self.assertIn("N.º recibo;N.º interno;Fecha;Alumno", texto)
        self.assertIn("Uno, Deudor;30111222;Ingeniería;Efectivo", texto)
        self.assertIn("500,00;Vigente", texto)

    def test_cuenta_corriente_trae_vencimiento_y_pagos(self):
        self.registrar(cuotas=cuotas_sel(MES_INSCRIPCION, 3), importe=900)
        r = self.api(MesesPendientes, datos={"alumno": self.alumno.pk})
        meses = {m["id_mes"]: m for m in r.data["meses"]["2026"]}
        self.assertEqual(meses[3]["vencimiento"], "10/03/2026")
        self.assertTrue(meses[3]["vencida"])
        self.assertEqual((meses[3]["estado"], meses[3]["saldo"]), ("parcial", 600.0))
        self.assertEqual(meses[3]["pagos"][0]["nro_recibo"], 1)
        self.assertIsNone(meses[MES_INSCRIPCION]["vencimiento"])
        self.assertTrue(meses[MES_INSCRIPCION]["pagado"])
        self.assertEqual(self.api(MesesPendientes).status_code, 400)

    def test_deudores_con_detalle_filtros_y_csv(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.otra, id_estado=self.activo, anio_ingreso=2026)
        r = self.api(Deudores)
        self.assertEqual(r.data["total"], 2)
        primero = r.data["resultados"][0]
        self.assertEqual((primero["apellido"], primero["deuda"], primero["cuotas"], primero["vencidas"]),
                         ("Uno", 4500.0, 5, 4))
        self.assertEqual(primero["carreras"], ["Ingeniería"])
        self.assertEqual(primero["desde"], "Inscripción 2026")
        self.assertEqual(primero["telefono"], "351 5551111")
        self.assertEqual(r.data["deuda_total"], 5000.0)

        solo = self.api(Deudores, datos={"solo_vencidas": "1"})
        self.assertEqual(solo.data["total"], 1)
        self.assertEqual(solo.data["resultados"][0]["desde"], "Marzo 2026")
        self.assertEqual(solo.data["resultados"][0]["dias_atraso"], (HOY - date(2026, 3, 10)).days)
        self.assertEqual(self.api(Deudores, datos={"carrera": self.otra.pk}).data["total"], 1)
        self.assertEqual(self.api(Deudores, datos={"search": "dos"}).data["total"], 1)

        texto = self.api(Deudores, datos={"formato": "csv"}).content.decode("utf-8")
        self.assertIn("Uno, Deudor;30111222;Ingeniería;5;4;Inscripción 2026", texto)

    def test_resumen_del_dia_separa_deuda_vencida(self):
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.otra, id_estado=self.activo, anio_ingreso=2026)
        self.registrar()
        r = self.api(ResumenCobrosHoy)
        self.assertEqual((r.data["cobros_hoy"], r.data["recaudado_hoy"]), (1, 500.0))
        self.assertEqual((r.data["deudores"], r.data["deudores_vencidos"], r.data["deudores_al_dia"]), (2, 1, 1))
        self.assertEqual((r.data["cobros_mes"], r.data["recaudado_mes"]), (1, 500.0))

    def test_resumen_del_mes_para_inicio(self):
        Cuota.objects.filter(mes_id=6).update(estado_id=ESTADO_PAGADA)
        r = self.api(ResumenMesActual)
        self.assertEqual((r.data["mes"], r.data["anio"], r.data["es_mes_de_cuota"]), ("Junio", 2026, True))
        self.assertEqual((r.data["cuotas_total"], r.data["cuotas_pagadas"], r.data["cuotas_pendientes"]), (1, 1, 0))
        # HOY es 20/06: las cuotas de junio vencieron el 10
        self.assertEqual((r.data["vencimiento"], r.data["vencidas"]), ("2026-06-10", True))
        self.assertEqual(r.data["cuotas_vencidas"], 0)

    def test_resumen_del_mes_cuenta_vencidas_cuota_por_cuota(self):
        # La de junio del alumno venció el 10; la de quien se inscribió tarde
        # tiene vencimiento propio en julio: sin pagar, pero en término.
        Cuota.objects.create(alumno=self.otro, carrera=self.otra, mes_id=6, anio=2026,
                             estado_id=ESTADO_PENDIENTE, importe=1000, vencimiento=date(2026, 7, 10))
        r = self.api(ResumenMesActual)
        self.assertEqual((r.data["cuotas_total"], r.data["cuotas_pendientes"], r.data["cuotas_vencidas"]), (2, 2, 1))

    def test_caja_del_dia(self):
        self.registrar()
        self.registrar(usuario=SECRETARIA, cuotas=cuotas_sel(3), id_metodo_pago=2)
        anulado = self.registrar(usuario=SECRETARIA, cuotas=cuotas_sel(4)).data["id_pago"]
        self.api(AnularPago, 'post', {"motivo": "Se cobró de más"}, SECRETARIA, pk=anulado)

        r = self.api(Caja)
        self.assertEqual((r.data["cantidad"], r.data["total"]), (2, 1500.0))
        self.assertEqual(r.data["por_metodo"], [
            {"metodo": "Efectivo", "cantidad": 1, "total": 500.0},
            {"metodo": "Transferencia", "cantidad": 1, "total": 1000.0},
        ])
        self.assertEqual(r.data["cobradores"], ["Ana Admin", "Sol Caja"])
        self.assertEqual(len(r.data["pagos"]), 3)
        self.assertEqual(len(r.data["anulaciones"]), 1)

        sol = self.api(Caja, datos={"cobrador": "Sol Caja"})
        self.assertEqual((sol.data["cantidad"], sol.data["total"]), (1, 1000.0))
        ayer = self.api(Caja, datos={"fecha": (timezone.localdate() - timedelta(days=1)).isoformat()})
        self.assertEqual(ayer.data["cantidad"], 0)
        self.assertEqual(self.api(Caja, datos={"fecha": "hoy"}).status_code, 400)

    def test_metodos_de_pago_solo_los_cambia_un_admin(self):
        self.assertEqual(self.api(MetodoPagoListCreate, 'post', {"descripcion": "Débito"}, SECRETARIA).status_code, 403)
        r = self.api(MetodoPagoListCreate, 'post', {"descripcion": "  Débito  "})
        self.assertEqual((r.status_code, r.data["descripcion"]), (201, "Débito"))
        self.assertEqual(self.api(MetodoPagoListCreate, 'post', {"descripcion": "débito"}).status_code, 400)
        self.assertEqual(self.api(MetodoPagoListCreate, 'post', {"descripcion": "X"}).status_code, 400)

        pk = r.data["id_metodo_pago"]
        self.assertEqual(self.api(MetodoPagoDetail, 'put', {"activo": False}, SECRETARIA, pk=pk).status_code, 403)
        self.assertFalse(self.api(MetodoPagoDetail, 'put', {"activo": False}, pk=pk).data["activo"])
        self.assertEqual(len(self.api(MetodoPagoListCreate).data), 2)
        self.assertEqual(len(self.api(MetodoPagoListCreate, datos={"todos": "1"}).data), 3)

        self.api(MetodoPagoDetail, 'put', {"activo": False}, pk=2)
        r = self.api(MetodoPagoDetail, 'put', {"activo": False}, pk=1)
        self.assertEqual(r.status_code, 400)
        self.assertIn("al menos un método", r.data["error"])

    def test_generar_un_mes_que_falta(self):
        Cuota.objects.filter(mes_id=4).delete()
        r = self.api(EstadoCuotas)
        self.assertEqual([m["mes"] for m in r.data["faltantes"]], [4])
        r = self.api(GenerarCuotasMes, 'post', {"mes": 4})
        self.assertEqual(r.data["generadas"], 1)
        self.assertEqual(self.api(GenerarCuotasMes, 'post', {"mes": 9}).status_code, 400)       # futuro
        self.assertEqual(self.api(GenerarCuotasMes, 'post', {"mes": 4, "anio": 2025}).status_code, 400)
        self.assertEqual(self.api(EstadoCuotas).data["faltantes"], [])

    @override_settings(MENSAJERIA_SOLO_A=[])
    def test_enviar_comprobante_por_correo_y_whatsapp(self):
        pk = self.registrar().data["id_pago"]
        r = self.api(EnviarComprobante, 'post', {"canal": "correo"}, pk=pk)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["deudor@test.com"])
        self.assertIn("Recibo N.º 00000001", mail.outbox[0].body)
        self.assertIn("Total: $ 500,00", mail.outbox[0].body)

        r = self.api(EnviarComprobante, 'post', {"canal": "whatsapp"}, pk=pk)
        self.assertTrue(r.data["url"].startswith("https://wa.me/5493515551111?text="))
        self.assertEqual(self.api(EnviarComprobante, 'post', {"canal": "fax"}, pk=pk).status_code, 400)

    @override_settings(MENSAJERIA_SOLO_A=["otra@persona.com"])
    def test_enviar_comprobante_respeta_la_lista_de_destinatarios_permitidos(self):
        pk = self.registrar().data["id_pago"]
        r = self.api(EnviarComprobante, 'post', {"canal": "correo"}, pk=pk)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.api(EnviarComprobante, 'post', {"canal": "whatsapp"}, pk=pk).status_code, 400)

    def test_enviar_comprobante_sin_datos_de_contacto(self):
        Alumno.objects.filter(pk=self.alumno.pk).update(email=None, telefono=None)
        pk = self.registrar().data["id_pago"]
        self.assertEqual(self.api(EnviarComprobante, 'post', {"canal": "correo"}, pk=pk).status_code, 400)
        self.assertEqual(self.api(EnviarComprobante, 'post', {"canal": "whatsapp"}, pk=pk).status_code, 400)


class ParametrosInvalidosTests(BaseCobros):
    """Un id no numérico en la URL (?carrera=abc) daba error 500: ahora 400
    con el campo que está mal (backend/parametros.py)."""

    def test_ids_invalidos_dan_400(self):
        casos = [(PagoListCreate, {"alumno": "abc"}, "alumno"), (PagoListCreate, {"metodo": "1e5"}, "metodo"),
                 (PagoListCreate, {"carrera": "-1"}, "carrera"), (MesesPendientes, {"alumno": "abc"}, "alumno"),
                 (Deudores, {"carrera": "99999999999999999999"}, "carrera")]
        for vista, datos, campo in casos:
            r = self.api(vista, datos=datos)
            self.assertEqual(r.status_code, 400, (vista, datos))
            self.assertIn(campo, r.data)

    def test_cuerpo_que_no_es_un_objeto_da_400(self):
        from backend.parsers import ObjetoJSONParser
        from rest_framework.exceptions import ParseError
        import io as _io
        for cuerpo in (b"[]", b'"abc"', b"null", b"5"):
            with self.assertRaises(ParseError):
                ObjetoJSONParser().parse(_io.BytesIO(cuerpo))
        self.assertEqual(ObjetoJSONParser().parse(_io.BytesIO(b'{"a": 1}')), {"a": 1})

    def test_cotizar_y_registrar_con_ids_invalidos_dan_400(self):
        r = self.api(CotizarPago, 'post', {"id_alumno": "abc", "id_carrera": self.carrera.pk, "cuotas": []})
        self.assertEqual((r.status_code, list(r.data)), (400, ["id_alumno"]))
        r = self.api(RegistrarPago, 'post', {"id_alumno": self.alumno.pk, "id_metodo_pago": "x", "cuotas": []})
        self.assertEqual((r.status_code, list(r.data)), (400, ["id_metodo_pago"]))

    def test_ids_validos_siguen_andando(self):
        self.assertEqual(self.api(Deudores, datos={"carrera": str(self.carrera.pk)}).status_code, 200)
        self.assertEqual(self.api(PagoListCreate, datos={"alumno": " %d " % self.alumno.pk}).status_code, 200)


class ProteccionTests(BaseCobros):

    def test_un_alumno_con_pagos_no_se_puede_borrar(self):
        self.pagar(MES_INSCRIPCION)
        with self.assertRaises(ProtectedError):
            self.alumno.delete()
        self.assertTrue(Alumno.objects.filter(pk=self.alumno.pk).exists())

    def test_importe_texto(self):
        self.assertEqual(services.importe_texto(80000), "$ 80.000,00")
        self.assertEqual(services.importe_texto("1234567.5"), "$ 1.234.567,50")
