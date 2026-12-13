"""
Tests de Auditoría.

    ..\\venv\\Scripts\\python manage.py test auditoria.tests --settings=backend.settings_test
"""
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase

from .models import LogModulo, RegistroAuditoria, registrar, registrar_log

USUARIO = SimpleNamespace(id=7, nombre='Ana', apellido='Caja', username='ana')


class RegistrarTests(TestCase):

    def test_guarda_el_registro_con_el_nombre_del_usuario(self):
        registrar(SimpleNamespace(user=USUARIO), 'ALTA', 'alumno', 'Alta de alumno: X', 5)
        r = RegistroAuditoria.objects.get()
        self.assertEqual((r.usuario_id, r.usuario_nombre, r.entidad_id), (7, 'Ana Caja', 5))

    def test_si_falla_no_corta_y_queda_en_el_log(self):
        # ADM-09: antes el error se perdía en silencio
        with mock.patch.object(RegistroAuditoria.objects, 'create', side_effect=RuntimeError('base caída')):
            with self.assertLogs('auditoria.models', level='ERROR') as log:
                registrar(SimpleNamespace(user=USUARIO), 'COBRO', 'pago', 'Cobro de $ 10,00', 99)
        self.assertIn('COBRO pago 99', log.output[0])
        self.assertIn('base caída', '\n'.join(log.output))

    def test_log_de_modulo_si_falla_queda_en_el_log(self):
        with mock.patch.object(LogModulo.objects, 'create', side_effect=RuntimeError('sin espacio')):
            with self.assertLogs('auditoria.models', level='ERROR') as log:
                registrar_log('mensajes', 'ENVIO', 'Envío de prueba')
        self.assertIn('mensajes', log.output[0])


# Sesión 68: ADM-08, 22, 25, 26, 29
from datetime import date, timedelta

from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import force_authenticate

from .models import limpiar_logs_viejos, registrar_ingreso
from .views import exportar_auditoria, lista_auditoria

ADMIN = SimpleNamespace(id=1, pk=1, nombre='Ana', apellido='Admin', username='admin', rol='ADMIN',
                        is_authenticated=True)


class FiltrosAuditoriaTests(TestCase):

    def setUp(self):
        req = SimpleNamespace(user=USUARIO)
        registrar(req, 'COBRO', 'cobro', 'Cobro recibo N.º 1 — Pérez, Juan', 1)
        registrar(req, 'BAJA', 'cobro', 'Anulación de cobro #2 (vieja)', 2)
        registrar(req, 'ANULACION', 'cobro', 'Anulación de cobro #3', 3)
        registrar(req, 'MODIFICACION', 'precio', 'Precios de Psicología: cuota: $ 1 → $ 2', 4)
        registrar_ingreso(SimpleNamespace(id=7, nombre='Ana', apellido='Caja', username='ana'), True)
        viejo = RegistroAuditoria.objects.create(accion='ALTA', entidad='alumno', descripcion='Alta vieja')
        RegistroAuditoria.objects.filter(pk=viejo.pk).update(fecha=timezone.now() - timedelta(days=30))

    def pedir(self, vista=lista_auditoria, **params):
        request = RequestFactory().get('/api/auditoria/', params)
        force_authenticate(request, user=ADMIN)
        return vista(request)

    def datos(self, **params):
        import json
        return json.loads(self.pedir(**params).content)

    def test_parametros_raros_no_dan_500(self):
        r = self.pedir(limit='abc', offset='-')
        self.assertEqual(r.status_code, 200)

    def test_una_sola_punta_de_fechas(self):
        hace_una_semana = (date.today() - timedelta(days=7)).isoformat()
        self.assertEqual(self.datos(fecha_desde=hace_una_semana)['total'], 5)
        self.assertEqual(self.datos(fecha_hasta=hace_una_semana)['total'], 1)

    def test_anulaciones_incluye_las_viejas(self):
        self.assertEqual(self.datos(accion='ANULACION')['total'], 2)

    def test_ingresos_y_actividad_sin_ingresos(self):
        self.assertEqual(self.datos(accion='INGRESO')['total'], 1)
        self.assertEqual(self.datos(sin_ingresos=1)['total'], 5)

    def test_busqueda_por_texto_y_sobre_que(self):
        self.assertEqual(self.datos(q='pérez')['total'], 1)
        self.assertEqual(self.datos(entidad='Precio')['total'], 1)

    def test_exportar_csv(self):
        r = self.pedir(exportar_auditoria, accion='ANULACION')
        texto = r.content.decode('utf-8')
        self.assertTrue(texto.startswith('\ufeffFecha;Hora;Acción'))
        self.assertEqual(texto.count('Anulación de cobro'), 2)


class LimpiezaDeLogsTests(TestCase):

    def test_borra_solo_logs_de_modulo_de_mas_de_dos_anios(self):
        registrar_log('mensajeria', 'ENVIO', 'nuevo')
        viejo = LogModulo.objects.create(modulo='mensajeria', tipo_evento='ENVIO', descripcion='viejo')
        LogModulo.objects.filter(pk=viejo.pk).update(fecha=timezone.now() - timedelta(days=731))
        aud = RegistroAuditoria.objects.create(accion='ALTA', entidad='alumno', descripcion='muy viejo')
        RegistroAuditoria.objects.filter(pk=aud.pk).update(fecha=timezone.now() - timedelta(days=4000))
        self.assertEqual(limpiar_logs_viejos(), 1)
        self.assertEqual(list(LogModulo.objects.values_list('descripcion', flat=True)), ['nuevo'])
        self.assertEqual(RegistroAuditoria.objects.count(), 1)
