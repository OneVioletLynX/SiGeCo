"""
Tests de Carreras.

Correr desde backend/ con la configuración de tests (base SQLite en memoria):

    ..\\venv\\Scripts\\python manage.py test carreras.tests --settings=backend.settings_test
"""
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from auditoria.models import RegistroAuditoria
from .models import Estado
from .views import EstadoDetail, EstadoListCreate

# Usuario es un modelo no administrado (sin tabla en la base de tests): para
# las vistas alcanza con un objeto que tenga lo que miran los permisos.
ADMIN = SimpleNamespace(id=1, pk=1, nombre='Ana', apellido='Admin', username='admin', rol='ADMIN',
                        is_authenticated=True)
SECRETARIA = SimpleNamespace(id=2, pk=2, nombre='Sol', apellido='Caja', username='sol', rol='SECRETARIA',
                             is_authenticated=True)
COORDINADOR = SimpleNamespace(id=3, pk=3, nombre='Leo', apellido='Coord', username='leo', rol='COORDINADOR',
                              is_authenticated=True)
NO_ADMIN = (SECRETARIA, COORDINADOR)


def llamar(vista, ruta, metodo='get', datos=None, usuario=ADMIN, **kwargs):
    """Llama a la vista con la ruta real (los permisos por sección miran la ruta)."""
    fabrica = APIRequestFactory()
    if metodo == 'get':
        request = fabrica.get(ruta)
    else:
        request = getattr(fabrica, metodo)(ruta, datos or {}, format='json')
    force_authenticate(request, user=usuario)
    return vista.as_view()(request, **kwargs)


# =====================================================
# CAR-02: /api/estados/ — leer cualquiera, escribir solo ADMIN, con auditoría
# =====================================================
class EstadosPermisosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.activo = Estado.objects.create(id_estado=1, descripcion='Activo')
        Estado.objects.create(id_estado=2, descripcion='Inactivo')

    def test_leer_lista_todos_los_roles(self):
        # La usa el filtro de Reportes > Listado de alumnos, que ven los tres roles
        for usuario in (ADMIN,) + NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(EstadoListCreate, '/api/estados/', usuario=usuario)
                self.assertEqual(r.status_code, 200)
                self.assertEqual([e['descripcion'] for e in r.data], ['Activo', 'Inactivo'])

    def test_leer_detalle_todos_los_roles(self):
        for usuario in (ADMIN,) + NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(EstadoDetail, '/api/estados/1/', usuario=usuario, pk=1)
                self.assertEqual(r.status_code, 200)

    def test_crear_sin_ser_admin_rechazado(self):
        for usuario in NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(EstadoListCreate, '/api/estados/', 'post', {"descripcion": "Nuevo"}, usuario=usuario)
                self.assertEqual(r.status_code, 403)
        self.assertFalse(Estado.objects.filter(descripcion='Nuevo').exists())
        self.assertFalse(RegistroAuditoria.objects.filter(entidad='estado').exists())

    def test_crear_admin_queda_en_auditoria(self):
        r = llamar(EstadoListCreate, '/api/estados/', 'post', {"descripcion": "Nuevo"})
        self.assertEqual(r.status_code, 201)
        estado = Estado.objects.get(descripcion='Nuevo')
        reg = RegistroAuditoria.objects.get(entidad='estado')
        self.assertEqual((reg.accion, reg.entidad_id, reg.usuario_id), ('ALTA', estado.pk, ADMIN.id))

    def test_renombrar_sin_ser_admin_rechazado(self):
        for usuario in NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(EstadoDetail, '/api/estados/1/', 'put', {"descripcion": "Vigente"},
                           usuario=usuario, pk=1)
                self.assertEqual(r.status_code, 403)
        self.activo.refresh_from_db()
        self.assertEqual(self.activo.descripcion, 'Activo')

    def test_renombrar_admin_queda_en_auditoria(self):
        r = llamar(EstadoDetail, '/api/estados/1/', 'put', {"descripcion": "Vigente"}, pk=1)
        self.assertEqual(r.status_code, 200)
        reg = RegistroAuditoria.objects.get(entidad='estado')
        self.assertEqual(reg.accion, 'MODIFICACION')
        self.assertIn('Activo -> Vigente', reg.descripcion)

    def test_borrar_no_existe(self):
        # Sin DELETE a propósito (tabla compartida): ni siquiera ADMIN
        r = llamar(EstadoDetail, '/api/estados/1/', 'delete', pk=1)
        self.assertEqual(r.status_code, 405)
        self.assertTrue(Estado.objects.filter(pk=1).exists())


# =====================================================
# Sesión 42: CAR-05 a CAR-10, CAR-13, ERR-014
# =====================================================
from datetime import date
from unittest import mock

from alumnos.models import Alumno
from alumnos.views import AlumnoDetail
from ctacte.constantes import CONCEPTO_INSCRIPCION, MES_INSCRIPCION
from ctacte.models import Cuota
from ctacte.tests import BaseCobros
from valores.models import Valor

from .models import Carrera, CarreraCursada
from .views import CarreraCursadasDetail, CarreraCursadasListCreate, CarreraDetail, CarreraListCreate


def pedir(vista, ruta, metodo='get', datos=None, usuario=ADMIN, **kwargs):
    fabrica = APIRequestFactory()
    if metodo == 'get':
        request = fabrica.get(ruta, datos or {})
    else:
        request = getattr(fabrica, metodo)(ruta, datos or {}, format='json')
    force_authenticate(request, user=usuario)
    return vista.as_view()(request, **kwargs)


class CarreraYCursadasTests(BaseCobros):

    def nueva(self, **datos):
        base = {'descripcion': 'Enfermería', 'color': '#1A2B3C', 'inscripcion': 100, 'cuota': 200, 'recargo': 10}
        base.update(datos)
        return pedir(CarreraListCreate, '/api/carreras/', 'post', base)

    def test_color_y_precios_validados(self):
        # CAR-13 y precios negativos
        self.assertIn('color', self.nueva(color='red;x').data)
        self.assertIn('recargo', self.nueva(recargo=-5).data)
        self.assertEqual(self.nueva().status_code, 201)

    def test_crear_carrera_con_precios_es_todo_o_nada(self):
        # CAR-06: si falla un precio no queda la carrera a medias
        original = Valor.objects.create
        llamadas = []

        def falla_en_el_segundo(**kw):
            llamadas.append(1)
            if len(llamadas) == 2:
                raise RuntimeError('base caída')
            return original(**kw)

        with mock.patch.object(Valor.objects, 'create', side_effect=falla_en_el_segundo):
            with self.assertRaises(RuntimeError):
                self.nueva()
        self.assertFalse(Carrera.objects.filter(descripcion='Enfermería').exists())

    def test_alta_de_cursada_sin_anio_toma_el_actual(self):
        # CAR-05: antes, error 500
        r = pedir(CarreraCursadasListCreate, '/api/carreras-cursadas/', 'post',
                  {'alumno': self.otro.pk, 'carrera': self.otra.pk})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(CarreraCursada.objects.get(alumno=self.otro).anio_ingreso, date.today().year)

    def test_listado_de_cursadas_pide_filtro(self):
        # CAR-09
        self.assertEqual(pedir(CarreraCursadasListCreate, '/api/carreras-cursadas/').status_code, 400)
        r = pedir(CarreraCursadasListCreate, '/api/carreras-cursadas/', datos={'alumno': self.alumno.pk})
        self.assertEqual([c['alumno_id'] for c in r.data], [self.alumno.pk])

    def test_cursada_no_se_modifica_por_put(self):
        # CAR-10
        ruta = f'/api/carreras-cursadas/{self.alumno.pk}/{self.carrera.pk}/'
        r = pedir(CarreraCursadasDetail, ruta, 'put', {'anio_ingreso': 2000},
                  alumno_id=self.alumno.pk, carrera_id=self.carrera.pk)
        self.assertEqual(r.status_code, 405)

    def test_inscripcion_con_el_precio_del_ciclo_al_que_ingresa(self):
        # CAR-08: aumento ya cargado para el año siguiente
        anio = max(date.today().year + 1, 2027)
        Valor.objects.create(id_carrera=self.otra, id_concepto_id=CONCEPTO_INSCRIPCION, importe=800,
                             fecha_inicio=date(anio, 1, 1))
        CarreraCursada.objects.create(alumno=self.otro, carrera=self.otra, id_estado=self.activo, anio_ingreso=anio)
        cuota = Cuota.objects.get(alumno=self.otro, carrera=self.otra, mes_id=MES_INSCRIPCION)
        self.assertEqual(cuota.importe, 800)

    def test_reactivar_no_revive_una_carrera_dada_de_baja(self):
        # ERR-014
        CarreraCursada.objects.filter(alumno=self.alumno).update(id_estado=self.baja)
        Carrera.objects.filter(pk=self.carrera.pk).update(id_estado=self.baja)
        r = pedir(AlumnoDetail, f'/api/alumnos/{self.alumno.pk}/', 'patch', {'id_estado': 1}, pk=self.alumno.pk)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(CarreraCursada.objects.get(alumno=self.alumno).id_estado_id, 2)

    def test_baja_de_carrera_con_el_estado_como_texto(self):
        # CAR-03: antes "2" (texto) se registraba como Modificación y no
        # inactivaba a nadie; solo funcionaba con el número 2
        ruta = f'/api/carreras/{self.carrera.pk}/'
        r = pedir(CarreraDetail, ruta, 'patch', {'id_estado': '2', 'inactivar_alumnos': True}, pk=self.carrera.pk)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['alumnos_inactivados'], 1)
        self.assertEqual(CarreraCursada.objects.get(alumno=self.alumno, carrera=self.carrera).id_estado_id, 2)
        self.assertTrue(RegistroAuditoria.objects.filter(accion='BAJA', entidad='carrera', entidad_id=self.carrera.pk).exists())

    def test_auditoria_de_carrera_dice_que_cambio(self):
        # Sesión 75: antes registraba "Modificación" aunque no cambiara nada
        ruta = f'/api/carreras/{self.carrera.pk}/'
        auditoria = RegistroAuditoria.objects.filter(entidad='carrera', entidad_id=self.carrera.pk)
        r = pedir(CarreraDetail, ruta, 'patch', {'descripcion': self.carrera.descripcion}, pk=self.carrera.pk)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(auditoria.exists())
        r = pedir(CarreraDetail, ruta, 'patch', {'titulo': 'Ingeniero'}, pk=self.carrera.pk)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(auditoria.get().accion, 'MODIFICACION')
        self.assertIn('título: — → Ingeniero', auditoria.get().descripcion)


# =====================================================
# Sesión 65: decisiones del 2026-12-10 (CAR-04, 07, 20, 21, 24, 25, 26; COB-22; ADM-24)
# =====================================================
from decimal import Decimal

from ctacte.constantes import CONCEPTO_CUOTA, ESTADO_PAGADA
from valores.models import Concepto

from .serializers import CarreraSerializer


class PreciosYCursadasTests(BaseCobros):

    def setUp(self):
        super().setUp()
        # Los nombres reales de los conceptos (el formulario los busca así)
        Concepto.objects.filter(pk=CONCEPTO_CUOTA).update(descripcion='Importe cuota')
        self.ruta = f'/api/carreras/{self.carrera.pk}/'

    def editar(self, usuario=ADMIN, **datos):
        base = {'descripcion': self.carrera.descripcion, 'color': '#1A2B3C',
                'inscripcion': 500, 'cuota': 1000, 'recargo': 100}
        base.update(datos)
        with self.captureOnCommitCallbacks(execute=True):
            return pedir(CarreraDetail, self.ruta, 'put', base, usuario=usuario, pk=self.carrera.pk)

    def test_cambiar_el_precio_actualiza_las_cuotas_no_pagadas(self):
        # CAR-21 / COB-20
        r = self.editar(cuota=1300)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.cuota(3).importe, Decimal('1300.00'))
        nuevo = Valor.objects.filter(id_carrera=self.carrera, id_concepto_id=CONCEPTO_CUOTA).order_by('-id_valor').first()
        self.assertEqual(nuevo.registrado_por, 'Ana Admin')          # CAR-25
        # ADM-13/26: el cambio de precio queda aparte, con el antes y el después
        reg = RegistroAuditoria.objects.get(entidad='precio')
        self.assertIn('importe cuota: $ 1.000,00 → $ 1.300,00', reg.descripcion)
        # Guardar sin cambiar precios no deja registro de precio
        self.editar(cuota=1300)
        self.assertEqual(RegistroAuditoria.objects.filter(entidad='precio').count(), 1)

    def test_la_deuda_historica_conserva_su_importe(self):
        # COB-20: las cuotas del año de corte o anteriores no se re-tarifan
        vieja = Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=3, anio=2010,
                                     importe=Decimal('80.00'), estado_id=self.cuota(3).estado_id)
        self.editar(cuota=1300)
        vieja.refresh_from_db()
        self.assertEqual(vieja.importe, Decimal('80.00'))
        self.assertEqual(self.cuota(3).importe, Decimal('1300.00'))

    def test_precio_programado_no_cambia_nada_hasta_su_fecha(self):
        # CAR-20
        r = self.editar(cuota=1500, desde='2026-08-01')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['cuota_vigente'], Decimal('1000.00'))
        self.assertEqual(r.data['programados']['cuota'], {'importe': '1500.00', 'desde': '2026-08-01'})
        self.assertEqual(self.cuota(3).importe, Decimal('1000.00'))
        # Editar otra cosa no borra lo programado
        self.editar(color='#334455')
        self.assertIn('cuota', CarreraSerializer(Carrera.objects.get(pk=self.carrera.pk)).data['programados'])
        # Programar solo la cuota no programa la inscripción ni el recargo con el mismo valor
        self.assertEqual(set(r.data['programados']), {'cuota'})
        self.assertEqual(Valor.objects.filter(id_carrera=self.carrera, fecha_inicio=date(2026, 8, 1)).count(), 1)
        # No se programa hacia atrás
        self.assertIn('desde', self.editar(cuota=1600, desde='2026-01-01').data)

    def test_recargo_en_porcentaje_hasta_100(self):
        # CAR-24
        self.assertIn('recargo', self.editar(recargo_tipo='PORCENTAJE', recargo=150).data)
        r = self.editar(recargo_tipo='PORCENTAJE', recargo=10)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Carrera.objects.get(pk=self.carrera.pk).recargo_tipo, 'PORCENTAJE')

    def test_el_coordinador_no_cambia_precios(self):
        # ADM-24: puede editar otros datos, no los precios
        self.assertEqual(self.editar(usuario=COORDINADOR, cuota=2000).status_code, 403)
        self.assertEqual(self.editar(usuario=COORDINADOR, titulo='Licenciatura').status_code, 200)
        self.assertEqual(self.editar(usuario=SECRETARIA, cuota=2000).status_code, 200)

    def test_reinscribir_genera_inscripcion_nueva(self):
        # CAR-04
        cursada = CarreraCursada.objects.get(alumno=self.alumno, carrera=self.carrera)
        CarreraCursada.objects.filter(pk=cursada.pk).update(id_estado=3, anio_ingreso=2025)
        Cuota.objects.filter(alumno=self.alumno, mes_id=MES_INSCRIPCION).update(anio=2025)
        r = pedir(CarreraCursadasListCreate, '/api/carreras-cursadas/', 'post',
                  {'alumno': self.alumno.pk, 'carrera': self.carrera.pk, 'anio_ingreso': 2026})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(Cuota.objects.filter(alumno=self.alumno, carrera=self.carrera,
                                             mes_id=MES_INSCRIPCION, anio=2026).exists())
        self.assertEqual(CarreraCursada.objects.get(pk=cursada.pk).inscripcion, date.today())

    def test_aviso_si_la_carrera_no_tiene_precio_de_inscripcion(self):
        # CAR-07
        sin_precio = Carrera.objects.create(descripcion='Nueva', id_estado=self.activo)
        r = pedir(CarreraCursadasListCreate, '/api/carreras-cursadas/', 'post',
                  {'alumno': self.otro.pk, 'carrera': sin_precio.pk, 'anio_ingreso': 2026})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn('precio de inscripción', r.data['aviso'])

    def test_reactivar_carrera_eligiendo_alumnos(self):
        # CAR-26
        pedir(CarreraDetail, self.ruta, 'patch', {'id_estado': 2, 'inactivar_alumnos': True}, pk=self.carrera.pk)
        r = pedir(CarreraDetail, self.ruta, datos={'inactivos': '1'}, pk=self.carrera.pk)
        self.assertEqual([a['id_alumno'] for a in r.data['alumnos_inactivos']], [self.alumno.pk])
        r = pedir(CarreraDetail, self.ruta, 'patch', {'id_estado': 1, 'reactivar_alumnos': [self.alumno.pk]},
                  pk=self.carrera.pk)
        self.assertEqual(r.data['alumnos_reactivados'], 1)
        self.assertEqual(CarreraCursada.objects.get(alumno=self.alumno, carrera=self.carrera).id_estado_id, 1)

    def test_beca_solo_admin_o_secretaria_y_actualiza_cuotas(self):
        # COB-22
        ruta = f'/api/carreras-cursadas/{self.alumno.pk}/{self.carrera.pk}/'
        kw = dict(alumno_id=self.alumno.pk, carrera_id=self.carrera.pk)
        self.assertEqual(pedir(CarreraCursadasDetail, ruta, 'patch', {'beca_porcentaje': 50},
                               usuario=COORDINADOR, **kw).status_code, 403)
        self.assertEqual(pedir(CarreraCursadasDetail, ruta, 'patch', {'beca_porcentaje': 120}, **kw).status_code, 400)
        r = pedir(CarreraCursadasDetail, ruta, 'patch', {'beca_porcentaje': 50}, usuario=SECRETARIA, **kw)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.cuota(3).importe, Decimal('500.00'))
        self.assertEqual(self.cuota(MES_INSCRIPCION).importe, Decimal('500.00'))   # la inscripción no se beca
        pedir(CarreraCursadasDetail, ruta, 'patch', {'beca_porcentaje': 100}, **kw)
        self.assertEqual(self.cuota(4).estado_id, ESTADO_PAGADA)


class AumentoMasivoTests(BaseCobros):
    """CAR-22: aumento por porcentaje a varias carreras de una vez."""

    ruta = '/api/carreras/aumento/'

    def setUp(self):
        super().setUp()
        Concepto.objects.filter(pk=CONCEPTO_CUOTA).update(descripcion='Importe cuota')

    def aumentar(self, usuario=ADMIN, **datos):
        from .views import AumentoMasivo
        base = {'carreras': [self.carrera.pk, self.otra.pk], 'porcentaje': 10}
        base.update(datos)
        with self.captureOnCommitCallbacks(execute=True):
            return pedir(AumentoMasivo, self.ruta, 'post', base, usuario=usuario)

    def vigente(self, carrera, concepto):
        return CarreraSerializer(Carrera.objects.get(pk=carrera.pk)).data[f'{concepto}_vigente']

    def test_la_vista_previa_no_graba_nada(self):
        antes = Valor.objects.count()
        r = self.aumentar()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data['vista_previa'])
        fila = next(f for f in r.data['carreras'] if f['id_carrera'] == self.carrera.pk)
        self.assertEqual(fila['cambios']['cuota'], {'antes': '1000.00', 'despues': '1100.00'})
        self.assertNotIn('recargo', fila['cambios'])          # no se pidió
        self.assertEqual(Valor.objects.count(), antes)

    def test_confirmado_cambia_precios_cuotas_y_audita(self):
        r = self.aumentar(confirmar=True, porcentaje='7.5', redondeo=100, conceptos=['cuota', 'inscripcion', 'recargo'])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Decimal(str(self.vigente(self.carrera, 'cuota'))), Decimal('1100'))     # 1075 → 1100
        self.assertEqual(Decimal(str(self.vigente(self.otra, 'inscripcion'))), Decimal('600'))   # 537,5 → 600
        self.assertEqual(Decimal(str(self.vigente(self.carrera, 'recargo'))), Decimal('200'))    # 107,5 → 200
        self.assertEqual(self.cuota(3).importe, Decimal('1100.00'))
        self.assertTrue(RegistroAuditoria.objects.filter(descripcion__startswith='Aumento masivo').exists())

    def test_programado_no_toca_las_cuotas(self):
        r = self.aumentar(confirmar=True, desde='2027-03-01')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.cuota(3).importe, Decimal('1000.00'))
        self.assertEqual(CarreraSerializer(Carrera.objects.get(pk=self.carrera.pk)).data['programados']['cuota'],
                         {'importe': '1100.00', 'desde': '2027-03-01'})

    def test_recargo_en_porcentaje_no_se_aumenta(self):
        Carrera.objects.filter(pk=self.carrera.pk).update(recargo_tipo=Carrera.RECARGO_PORCENTAJE)
        r = self.aumentar(conceptos=['recargo'])
        self.assertEqual(r.data['carreras'][0]['cambios'], {})

    def test_solo_admin_y_secretaria(self):
        self.assertEqual(self.aumentar(usuario=COORDINADOR).status_code, 403)
        self.assertEqual(self.aumentar(usuario=SECRETARIA).status_code, 200)

    def test_valida_los_datos(self):
        r = self.aumentar(carreras=[], porcentaje=0, redondeo=7, desde='2020-01-01', conceptos=['otro'])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.data), {'carreras', 'porcentaje', 'redondeo', 'desde', 'conceptos'})
        # Un concepto que no es texto (una lista adentro) daba 500
        self.assertIn('conceptos', self.aumentar(carreras=[self.carrera.pk], porcentaje=10, conceptos=[['cuota']]).data)


class CambioEstadoTests(BaseCobros):
    """ALU-20 / 22 / 24: egreso, baja con motivo y cambio en masa."""

    ruta = '/api/carreras-cursadas/estado/'

    def setUp(self):
        super().setUp()
        from ctacte.constantes import ESTADO_PENDIENTE
        from .models import MotivoBaja
        self.motivo = MotivoBaja.objects.get_or_create(descripcion='Abandono')[0]
        from .models import Estado
        for pk, d in ((2, 'Inactivo'), (4, 'Finalizado'), (5, 'Ingresante')):
            Estado.objects.get_or_create(id_estado=pk, defaults={'descripcion': d})
        # Una cuota pendiente que todavía no venció (marzo del año que viene)
        self.futura = Cuota.objects.create(alumno=self.alumno, carrera=self.carrera, mes_id=3, anio=2027,
                                           estado_id=ESTADO_PENDIENTE, importe=1000)

    def cambiar(self, usuario=ADMIN, **datos):
        from .views import CambioEstadoCursadas
        base = {'cursadas': [{'alumno_id': self.alumno.pk, 'carrera_id': self.carrera.pk}]}
        base.update(datos)
        return pedir(CambioEstadoCursadas, self.ruta, 'post', base, usuario=usuario)

    def cursada(self):
        return CarreraCursada.objects.get(alumno=self.alumno, carrera=self.carrera)

    def test_vista_previa_dice_cuantas_cuotas_se_borran_sin_tocar_nada(self):
        r = self.cambiar(estado=4)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data['aplicables'], r.data['cuotas_a_borrar']), (1, 1))
        self.assertTrue(Cuota.objects.filter(pk=self.futura.pk).exists())
        self.assertEqual(self.cursada().id_estado_id, 1)

    def test_egresar_borra_solo_las_no_vencidas(self):
        vencidas = Cuota.objects.filter(alumno=self.alumno, anio=2026).count()
        r = self.cambiar(estado=4, confirmar=True, fecha='2026-12-01')
        self.assertEqual(r.status_code, 200, r.data)
        cc = self.cursada()
        self.assertEqual((cc.id_estado_id, cc.fecha_egreso), (4, date(2026, 12, 1)))
        self.assertFalse(Cuota.objects.filter(pk=self.futura.pk).exists())
        self.assertEqual(Cuota.objects.filter(alumno=self.alumno, anio=2026).count(), vencidas)
        self.assertTrue(RegistroAuditoria.objects.filter(descripcion__startswith='Egreso').exists())

    def test_la_baja_borra_tambien_la_inscripcion_impaga_y_el_egreso_no(self):
        from ctacte.constantes import MES_INSCRIPCION
        r = self.cambiar(estado=4)
        self.assertEqual((r.data['cuotas_a_borrar'], r.data['inscripciones_a_borrar']), (1, 0))
        r = self.cambiar(estado=2, motivo_id=self.motivo.pk)
        self.assertEqual((r.data['cuotas_a_borrar'], r.data['inscripciones_a_borrar']), (2, 1))
        self.cambiar(estado=2, motivo_id=self.motivo.pk, confirmar=True)
        self.assertFalse(Cuota.objects.filter(alumno=self.alumno, mes_id=MES_INSCRIPCION).exists())
        self.assertFalse(Cuota.objects.filter(pk=self.futura.pk).exists())

    def test_la_baja_deja_la_inscripcion_con_un_pago_parcial(self):
        from ctacte.constantes import ESTADO_PARCIAL, MES_INSCRIPCION
        Cuota.objects.filter(alumno=self.alumno, mes_id=MES_INSCRIPCION).update(
            estado_id=ESTADO_PARCIAL, importe_pagado=100)
        r = self.cambiar(estado=2, motivo_id=self.motivo.pk)
        self.assertEqual(r.data['inscripciones_a_borrar'], 0)

    def test_baja_pide_motivo_y_lo_guarda(self):
        self.assertIn('motivo_id', self.cambiar(estado=2, confirmar=True).data)
        r = self.cambiar(estado=2, motivo_id=self.motivo.pk, confirmar=True)
        self.assertEqual(r.status_code, 200, r.data)
        cc = self.cursada()
        self.assertEqual((cc.id_estado_id, cc.motivo_baja_id, cc.fecha_baja), (2, self.motivo.pk, date.today()))
        # Reactivar limpia fecha y motivo
        self.cambiar(estado=1, confirmar=True)
        cc = self.cursada()
        self.assertEqual((cc.id_estado_id, cc.motivo_baja_id, cc.fecha_baja), (1, None, None))

    def test_en_masa_por_filtro_y_las_que_no_aplican(self):
        from .models import Estado
        ingresante = Estado.objects.get_or_create(id_estado=5, defaults={'descripcion': 'Ingresante'})[0]
        otro = Alumno.objects.create(nombre='Nuevo', apellido='Dos', dni=30999888)
        CarreraCursada.objects.create(alumno=otro, carrera=self.carrera, id_estado=ingresante, anio_ingreso=2026)
        r = self.cambiar(cursadas=None, filtro={'carrera_id': self.carrera.pk}, estado=1)
        self.assertEqual((r.data['total'], r.data['aplicables']), (2, 1))       # el activo ya está activo
        self.cambiar(cursadas=None, filtro={'carrera_id': self.carrera.pk, 'estado_actual': 5}, estado=1, confirmar=True)
        self.assertEqual(CarreraCursada.objects.get(alumno=otro).id_estado_id, 1)

    def test_validaciones(self):
        r = self.cambiar(estado=9, fecha='2999-01-01', cursadas=None)
        self.assertEqual(set(r.data), {'estado', 'fecha', 'cursadas'})
        self.assertEqual(self.cambiar(estado=4, confirmar=True).status_code, 200)
        self.assertEqual(self.cambiar(estado=4, confirmar=True).status_code, 400)  # ya egresado

    def test_motivos_los_edita_solo_admin(self):
        from .views import MotivoBajaListCreate
        r = pedir(MotivoBajaListCreate, '/api/motivos-baja/', 'post', {'descripcion': 'Mudanza'}, usuario=SECRETARIA)
        self.assertEqual(r.status_code, 403)
        r = pedir(MotivoBajaListCreate, '/api/motivos-baja/', 'post', {'descripcion': 'Mudanza'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn('Mudanza', [m['descripcion'] for m in pedir(MotivoBajaListCreate, '/api/motivos-baja/',
                                                                     usuario=SECRETARIA).data])


class HistorialEstadosTests(BaseCobros):
    """Sesión 77 (pedido de los docentes): cada cambio de estado de una cursada
    queda en carreras_historial_estado, con quién lo hizo."""

    def setUp(self):
        super().setUp()
        from .models import Estado, MotivoBaja
        for pk, d in ((2, 'Inactivo'), (3, 'Eliminado'), (4, 'Finalizado'), (5, 'Ingresante')):
            Estado.objects.get_or_create(id_estado=pk, defaults={'descripcion': d})
        self.motivo = MotivoBaja.objects.get_or_create(descripcion='Abandono')[0]
        self.cc = CarreraCursada.objects.get(alumno=self.alumno, carrera=self.carrera)

    def historial(self):
        from .models import HistorialEstado
        return list(HistorialEstado.objects.filter(cursada=self.cc).order_by('id')
                    .values_list('estado_anterior_id', 'estado_nuevo_id', 'motivo_id'))

    def test_el_alta_de_la_cursada_queda_registrada(self):
        self.assertEqual(self.historial(), [(None, 1, None)])

    def test_baja_y_reinscripcion_quedan_las_dos_con_el_motivo_de_la_baja(self):
        from . import cambio_estado as ce
        ce.aplicar(ce.evaluar([self.cc], 2), 2, motivo=self.motivo)
        self.cc.refresh_from_db()
        ce.aplicar(ce.evaluar([self.cc], 1), 1)
        self.assertEqual(self.historial(), [(None, 1, None), (1, 2, self.motivo.pk), (2, 1, None)])

    def test_guardar_sin_cambiar_el_estado_no_registra(self):
        self.cc.beca_porcentaje = 10
        self.cc.save()
        self.cc.save(update_fields=['beca_porcentaje'])
        self.assertEqual(len(self.historial()), 1)

    def test_baja_de_la_carrera_con_sus_alumnos_registra_cada_cursada(self):
        r = pedir(CarreraDetail, f'/api/carreras/{self.carrera.pk}/', 'patch',
                  {'id_estado': 2, 'inactivar_alumnos': True}, pk=self.carrera.pk)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.historial()[-1], (1, 2, None))

    def test_guarda_quien_hizo_el_cambio(self):
        from types import SimpleNamespace
        from .historial import usuario_actual
        from .models import HistorialEstado
        marca = usuario_actual.set(SimpleNamespace(id=7, nombre='Ana', apellido='Pérez'))
        try:
            self.cc.id_estado_id = 4
            self.cc.save()
        finally:
            usuario_actual.reset(marca)
        ultimo = HistorialEstado.objects.filter(cursada=self.cc).latest('id')
        self.assertEqual((ultimo.usuario_id, ultimo.usuario_nombre), (7, 'Ana Pérez'))
