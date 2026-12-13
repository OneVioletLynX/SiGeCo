"""
Tests de Mensajería.

Correr desde backend/ con la configuración de tests (base SQLite en memoria,
correo en memoria, nada sale de la máquina):

    ..\\venv\\Scripts\\python manage.py test mensajes.tests --settings=backend.settings_test
"""
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from alumnos.models import Alumno
from carreras.models import Carrera, CarreraCursada, Estado
from ctacte.models import Cuota, EstadoCuota, MesPago

from . import lista_blanca
from .destinatarios import resolver_alumnos
from .enviar_correo import enviar_correo
from .mensajes_instantaneos import crear_envios, enviar_mensaje_instantaneo
from .mensajes_programados import (
    procesar_envios_pendientes, procesar_whatsapp_pendientes, recuperar_envios_interrumpidos,
)
from .models import Mensaje, MensajeEnvio, PlantillaEmail
from .serializers import MensajeEnvioSerializer, MensajeSerializer, PlantillaEmailSerializer
from .views import (
    MensajeDetail, MensajeEnvioMarcar, MensajeEnviosList, MensajeListCreate, MensajeReenviarFallidos,
)

TWILIO = dict(TWILIO_ACCOUNT_SID='AC_test', TWILIO_AUTH_TOKEN='token', TWILIO_WHATSAPP_NUMBER='+14155550000')

# Usuario es un modelo no administrado (sin tabla en la base de tests): para
# las vistas alcanza con un objeto que tenga lo que miran los permisos.
USUARIO = SimpleNamespace(
    id=1, pk=1, nombre='QA', apellido='Test', username='qa_test', rol='ADMIN', is_authenticated=True,
)


class BaseMensajeria(TestCase):
    """Catálogos mínimos con los mismos ids que la base real."""

    @classmethod
    def setUpTestData(cls):
        cls.activo = Estado.objects.create(id_estado=1, descripcion='Activo')
        cls.finalizado = Estado.objects.create(id_estado=4, descripcion='Finalizado')
        cls.pagada = EstadoCuota.objects.create(id_estado=1, descripcion='Pagada')
        cls.pendiente = EstadoCuota.objects.create(id_estado=2, descripcion='Pendiente')
        cls.marzo = MesPago.objects.create(id_mes=3, descripcion='Marzo')
        cls.carrera = Carrera.objects.create(descripcion='Ingeniería', id_estado=cls.activo)

        cls.deudor = Alumno.objects.create(nombre='Deudor', apellido='Uno', email='deudor@test.com',
                                           prefijo=351, telefono=5551111)
        cls.egresado = Alumno.objects.create(nombre='Egresado', apellido='Dos', email='egresado@test.com')
        cls.al_dia = Alumno.objects.create(nombre='AlDia', apellido='Tres', email='aldia@test.com')
        cls.sin_email = Alumno.objects.create(nombre='SinEmail', apellido='Cuatro')

        CarreraCursada.objects.create(alumno=cls.deudor, carrera=cls.carrera, id_estado=cls.activo, anio_ingreso=2024)
        CarreraCursada.objects.create(alumno=cls.egresado, carrera=cls.carrera, id_estado=cls.finalizado, anio_ingreso=2020)
        CarreraCursada.objects.create(alumno=cls.al_dia, carrera=cls.carrera, id_estado=cls.activo, anio_ingreso=2024)
        CarreraCursada.objects.create(alumno=cls.sin_email, carrera=cls.carrera, id_estado=cls.activo, anio_ingreso=2023)

        Cuota.objects.create(alumno=cls.deudor, carrera=cls.carrera, mes=cls.marzo, anio=2026,
                             estado=cls.pendiente, importe=1000)
        Cuota.objects.create(alumno=cls.al_dia, carrera=cls.carrera, mes=cls.marzo, anio=2026,
                             estado=cls.pagada, importe=1000, importe_pagado=1000)

    def crear_mensaje(self, **extra):
        datos = dict(titulo='Aviso', descripcion='Texto del aviso', tipo_envio='correo',
                     en_programado=False, estado_envio='procesando', fecha_envio=timezone.now())
        datos.update(extra)
        return Mensaje.objects.create(**datos)

    def destinatarios_del_correo(self):
        return sorted(d for m in mail.outbox for d in m.to)


class ResolverAlumnosTests(BaseMensajeria):
    def test_filtro_deudores(self):
        self.assertEqual(list(resolver_alumnos([], [], {'solo_deudores': True})), [self.deudor])

    def test_filtro_egresados(self):
        self.assertEqual(list(resolver_alumnos([], [], {'solo_egresados': True})), [self.egresado])

    def test_filtro_ingresante_anio(self):
        self.assertCountEqual(list(resolver_alumnos([], [], {'ingresante_anio': 2024})), [self.deudor, self.al_dia])

    def test_seleccion_manual_se_combina_con_filtros(self):
        qs = resolver_alumnos([self.egresado.id_alumno], [], {'solo_deudores': True})
        self.assertCountEqual(list(qs), [self.egresado, self.deudor])

    def test_formato_del_monto(self):
        from .destinatarios import formatear_monto
        self.assertEqual([formatear_monto(v) for v in (0, 1000, '12500.50', 1234567, None)],
                         ['0', '1.000', '12.500,50', '1.234.567', '0'])

    def test_carrera_trae_solo_cursadas_activas(self):
        qs = resolver_alumnos([], [self.carrera.id_carrera], {})
        self.assertCountEqual(list(qs), [self.deudor, self.al_dia, self.sin_email])


class SinDestinatariosTests(BaseMensajeria):
    """Un mensaje sin destinatarios válidos queda 'fallido', no trabado."""

    def test_instantaneo_sin_destinatarios_queda_fallido(self):
        mensaje = self.crear_mensaje()
        enviar_mensaje_instantaneo(mensaje, alumnos_destino=[], carreras_destino=[], filtros={})
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado_envio, 'fallido')

    def test_alumno_sin_email_no_genera_envio(self):
        mensaje = self.crear_mensaje()
        total = crear_envios(mensaje, [self.sin_email.id_alumno], [], {})
        self.assertEqual(total, 0)
        self.assertFalse(MensajeEnvio.objects.filter(mensaje=mensaje).exists())


class EnvioDeCorreoTests(BaseMensajeria):
    def test_envia_a_cada_destinatario_y_cierra_el_mensaje(self):
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)

        self.assertEqual(self.destinatarios_del_correo(), ['aldia@test.com', 'deudor@test.com'])
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado_envio, 'enviado')

    def test_procesar_dos_veces_no_duplica_correos(self):
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)
        procesar_envios_pendientes(mensaje_id=mensaje.id)
        self.assertEqual(len(mail.outbox), 2)

    def test_envio_tomado_por_otro_proceso_no_se_manda(self):
        mensaje = self.crear_mensaje()
        MensajeEnvio.objects.create(mensaje=mensaje, alumno=self.deudor, email='deudor@test.com', estado='procesando')
        procesar_envios_pendientes(mensaje_id=mensaje.id)
        self.assertEqual(len(mail.outbox), 0)

    def test_fila_que_otro_proceso_toma_durante_el_lote_se_saltea(self):
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        from . import mensajes_programados as mp
        original = mp.enviar_correo

        def envia_y_simula_otro_proceso(destinatario, *args, **kwargs):
            # Mientras se manda el primero, "otro proceso" toma todo lo que queda.
            MensajeEnvio.objects.filter(mensaje=mensaje, estado='pendiente').update(estado='procesando')
            return original(destinatario, *args, **kwargs)

        with mock.patch.object(mp, 'enviar_correo', side_effect=envia_y_simula_otro_proceso):
            procesar_envios_pendientes(mensaje_id=mensaje.id)
        self.assertEqual(len(mail.outbox), 1)

    def test_recuperar_envios_interrumpidos(self):
        mensaje = self.crear_mensaje()
        envio = MensajeEnvio.objects.create(mensaje=mensaje, alumno=self.deudor, email='deudor@test.com', estado='procesando')
        self.assertEqual(recuperar_envios_interrumpidos(), 1)
        envio.refresh_from_db()
        self.assertEqual(envio.estado, 'pendiente')

    def test_el_robot_retoma_pendientes_de_un_instantaneo(self):
        """Antes solo tomaba los programados: lo que un instantáneo dejaba
        pendiente (cupo, edición, reinicio) no salía nunca."""
        mensaje = self.crear_mensaje(en_programado=False, fecha_envio=timezone.now() - timedelta(minutes=5))
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        procesar_envios_pendientes()
        self.assertEqual(self.destinatarios_del_correo(), ['deudor@test.com'])

    def test_el_robot_no_manda_programados_antes_de_su_fecha(self):
        mensaje = self.crear_mensaje(en_programado=True, estado_envio='pendiente',
                                     fecha_envio=timezone.now() + timedelta(days=1))
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        procesar_envios_pendientes()
        self.assertEqual(len(mail.outbox), 0)

    def test_cupo_diario_deja_el_resto_pendiente_y_despues_sale(self):
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        with mock.patch('mensajes.destinatarios.LIMITE_CORREOS_DIARIO', 1):
            procesar_envios_pendientes(mensaje_id=mensaje.id)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(MensajeEnvio.objects.filter(mensaje=mensaje, estado='pendiente').count(), 1)
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado_envio, 'procesando')

        procesar_envios_pendientes()   # siguiente vuelta del robot, ya con cupo
        self.assertEqual(len(mail.outbox), 2)
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado_envio, 'enviado')


class PlantillasTests(BaseMensajeria):
    def test_la_plantilla_puede_incluir_el_cuerpo_del_mensaje(self):
        plantilla = PlantillaEmail.objects.create(
            nombre='Con cuerpo', asunto='Hola {{ nombre }}',
            cuerpo_html='<p>{{ mensaje }}</p><p>Debés {{ monto_adeudado }}</p>',
        )
        mensaje = self.crear_mensaje(plantilla=plantilla, descripcion='Texto <b>del</b> aviso')
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)

        correo = mail.outbox[0]
        self.assertEqual(correo.subject, 'Hola Deudor')
        html = correo.alternatives[0][0]
        self.assertIn('Texto &lt;b&gt;del&lt;/b&gt; aviso', html)   # escapado
        self.assertIn('Debés $ 1.000,00', html)

    def test_la_plantilla_puede_nombrar_la_carrera(self):
        plantilla = PlantillaEmail.objects.create(
            nombre='Con carrera', asunto='Recordatorio - {{ carrera }}',
            cuerpo_html='<p>Saldo en {{ carrera }}</p>',
        )
        mensaje = self.crear_mensaje(plantilla=plantilla)
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)

        correo = mail.outbox[0]
        self.assertEqual(correo.subject, 'Recordatorio - Ingeniería')
        self.assertIn('Saldo en Ingeniería', correo.alternatives[0][0])

    def test_plantilla_rota_no_traba_el_lote(self):
        plantilla = PlantillaEmail.objects.create(nombre='Rota', asunto='x', cuerpo_html='{% if %}')
        mensaje = self.crear_mensaje(plantilla=plantilla)
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)

        self.assertEqual(len(mail.outbox), 0)
        envios = MensajeEnvio.objects.filter(mensaje=mensaje)
        self.assertEqual(set(envios.values_list('estado', flat=True)), {'fallido'})
        self.assertIn('plantilla', envios.first().error.lower())
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado_envio, 'fallido')   # estado final: se puede reintentar

    def test_no_se_puede_guardar_una_plantilla_con_error_de_sintaxis(self):
        s = PlantillaEmailSerializer(data={'nombre': 'x', 'asunto': 'Hola', 'cuerpo_html': '{% if %}'})
        self.assertFalse(s.is_valid())
        self.assertIn('cuerpo_html', s.errors)

        s = PlantillaEmailSerializer(data={'nombre': 'y', 'asunto': 'Hola {{ nombre }}', 'cuerpo_html': '<p>{{ mensaje }}</p>'})
        self.assertTrue(s.is_valid(), s.errors)


class VistasTests(BaseMensajeria):
    def setUp(self):
        self.factory = APIRequestFactory()

    def _llamar(self, vista, metodo, ruta, datos=None, **kwargs):
        req = getattr(self.factory, metodo)(ruta, datos, format='json')
        force_authenticate(req, user=USUARIO)
        return vista.as_view()(req, **kwargs)

    def _datos(self, **extra):
        datos = {'titulo': 'Aviso', 'descripcion': 'Texto', 'tipo_envio': 'correo', 'en_programado': True,
                 'fecha_envio': None, 'destino_deudores': [], 'destino_carrera': [], 'filtros': {}, 'plantilla': None}
        datos.update(extra)
        return datos

    def test_el_cuerpo_admite_textos_largos(self):
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/',
                            self._datos(descripcion='x' * 2000, destino_deudores=[self.deudor.id_alumno]))
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(len(Mensaje.objects.get(pk=resp.data['id']).descripcion), 2000)

    def test_no_se_puede_guardar_sin_ningun_destinatario(self):
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/', self._datos())
        self.assertEqual(resp.status_code, 400)
        self.assertIn('destinatarios', resp.data)
        self.assertEqual(Mensaje.objects.count(), 0)

    def test_programado_sin_destinatarios_queda_fallido(self):
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/', self._datos(filtros={'ingresante_anio': 1901}))
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['estado_envio'], 'fallido')

    def test_editar_antes_de_enviar_regenera_envios(self):
        mensaje = self.crear_mensaje(en_programado=True, estado_envio='pendiente', filtros={'solo_deudores': True})
        crear_envios(mensaje, [], [], {'solo_deudores': True})
        self.assertEqual(list(mensaje.envios.values_list('email', flat=True)), ['deudor@test.com'])

        resp = self._llamar(MensajeDetail, 'put', f'/mensajes/api/{mensaje.id}/',
                            self._datos(filtros={'solo_egresados': True}), pk=mensaje.id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(list(mensaje.envios.values_list('email', flat=True)), ['egresado@test.com'])

    def test_editar_despues_de_enviado_no_toca_envios(self):
        mensaje = self.crear_mensaje(en_programado=True, estado_envio='parcial')
        MensajeEnvio.objects.create(mensaje=mensaje, email='ya-enviado@test.com', estado='enviado')
        antes = set(mensaje.envios.values_list('id', flat=True))

        resp = self._llamar(MensajeDetail, 'put', f'/mensajes/api/{mensaje.id}/',
                            self._datos(filtros={'ingresante_anio': 2024}), pk=mensaje.id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(set(mensaje.envios.values_list('id', flat=True)), antes)

    def test_la_edicion_recibe_solo_los_alumnos_elegidos_a_mano(self):
        """destino_deudores_info trae a todos los destinatarios resueltos; el
        formulario de edición tiene que usar destino_manual_info, si no al guardar
        convierte 'la carrera X' en una lista fija de alumnos."""
        mensaje = self.crear_mensaje(destino_deudores=[self.egresado.id_alumno],
                                     destino_carrera=[self.carrera.id_carrera])
        datos = MensajeSerializer(mensaje).data
        self.assertEqual([d['id_alumno'] for d in datos['destino_manual_info']], [self.egresado.id_alumno])
        self.assertNotIn('destino_deudores_info', datos)
        self.assertEqual(datos['destinatarios_resumen'], ['Dos, Egresado', 'Ingeniería'])

    def test_resumen_de_destinatarios_con_filtros(self):
        mensaje = self.crear_mensaje(destino_deudores=[self.deudor.id_alumno, self.al_dia.id_alumno],
                                     filtros={'solo_deudores': True, 'ingresante_anio': 2024})
        self.assertEqual(MensajeSerializer(mensaje).data['destinatarios_resumen'],
                         ['2 alumnos elegidos', 'Deudores · Ingresantes 2024'])

    def test_cuerpo_con_variable_mal_escrita_no_se_guarda(self):
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/',
                            self._datos(descripcion='Hola {% if %}', destino_deudores=[self.deudor.id_alumno]))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('descripcion', resp.data)

    def test_whatsapp_respeta_los_filtros(self):
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/',
                            self._datos(tipo_envio='whatsapp', en_programado=False,
                                        filtros={'solo_deudores': True}))
        self.assertEqual(resp.status_code, 201, resp.data)
        envios = MensajeEnvio.objects.filter(mensaje_id=resp.data['id'])
        self.assertEqual(list(envios.values_list('alumno_id', 'telefono', 'estado')),
                         [(self.deudor.id_alumno, '5493515551111', 'pendiente')])

    def test_reenviar_fallidos_dos_veces_no_duplica(self):
        mensaje = self.crear_mensaje(estado_envio='fallido')
        MensajeEnvio.objects.create(mensaje=mensaje, alumno=self.deudor, email='deudor@test.com', estado='fallido')
        with mock.patch('threading.Thread') as hilo:   # el envío real lo dispara el test
            r1 = self._llamar(MensajeReenviarFallidos, 'post', f'/mensajes/api/{mensaje.id}/reenviar-fallidos/', pk=mensaje.id)
            r2 = self._llamar(MensajeReenviarFallidos, 'post', f'/mensajes/api/{mensaje.id}/reenviar-fallidos/', pk=mensaje.id)
        self.assertEqual((r1.data['reenviados'], r2.data['reenviados']), (1, 0))
        self.assertEqual(hilo.call_count, 1)

        procesar_envios_pendientes(mensaje_id=mensaje.id)
        procesar_envios_pendientes(mensaje_id=mensaje.id)
        self.assertEqual(len(mail.outbox), 1)


class WhatsAppTests(BaseMensajeria):
    """Envío asistido (sin Twilio) y automático (con Twilio)."""

    def setUp(self):
        self.factory = APIRequestFactory()
        Alumno.objects.filter(pk=self.al_dia.pk).update(prefijo=351, telefono=155552222)
        Alumno.objects.filter(pk=self.egresado.pk).update(telefono=5553333)   # sin código de área

    def _llamar(self, vista, metodo, ruta, datos=None, **kwargs):
        req = getattr(self.factory, metodo)(ruta, datos, format='json')
        force_authenticate(req, user=USUARIO)
        return vista.as_view()(req, **kwargs)

    def _crear(self, **extra):
        datos = {'titulo': 'Mensaje WhatsApp', 'descripcion': 'Hola {{ nombre }}, debés {{ monto_adeudado }}',
                 'tipo_envio': 'whatsapp', 'en_programado': False, 'fecha_envio': None,
                 'destino_deudores': [self.egresado.id_alumno], 'destino_carrera': [self.carrera.id_carrera],
                 'filtros': {}, 'plantilla': None}
        datos.update(extra)
        return self._llamar(MensajeListCreate, 'post', '/mensajes/api/', datos)

    def _marcar(self, envio_id, enviado):
        return self._llamar(MensajeEnvioMarcar, 'post', f'/mensajes/api/envios/{envio_id}/marcar/',
                            {'enviado': enviado}, pk=envio_id)

    def test_asistido_crea_la_lista_y_queda_pendiente(self):
        resp = self._crear()
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['estado_envio'], 'pendiente')
        self.assertTrue(resp.data['envio_asistido'])
        # Solo quienes tienen número completo: el 15 del celular se quita
        self.assertEqual(resp.data['envios_resumen'], {'total': 2, 'enviados': 0, 'fallidos': 0, 'pendientes': 2})

        lista = self._llamar(MensajeEnviosList, 'get', f"/mensajes/api/{resp.data['id']}/envios/", pk=resp.data['id']).data
        self.assertEqual([(e['alumno_nombre'], e['telefono'], e['texto']) for e in lista], [
            ('Tres, AlDia', '5493515552222', 'Hola AlDia, debés $ 0,00'),
            ('Uno, Deudor', '5493515551111', 'Hola Deudor, debés $ 1.000,00'),
        ])

    def test_marcar_y_desmarcar_actualiza_el_mensaje(self):
        mensaje_id = self._crear().data['id']
        e1, e2 = MensajeEnvio.objects.filter(mensaje_id=mensaje_id).order_by('id')

        r = self._marcar(e1.id, True)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['mensaje']['estado_envio'], 'pendiente')
        self.assertEqual(r.data['mensaje']['envios_resumen']['enviados'], 1)

        r = self._marcar(e2.id, True)
        self.assertEqual(r.data['mensaje']['estado_envio'], 'enviado')
        e2.refresh_from_db()
        self.assertIsNotNone(e2.fecha_envio)

        r = self._marcar(e2.id, False)
        self.assertEqual(r.data['mensaje']['estado_envio'], 'pendiente')
        self.assertEqual(r.data['envio']['estado'], 'pendiente')

    def test_no_se_marca_a_mano_un_envio_de_correo(self):
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        r = self._marcar(mensaje.envios.get().id, True)
        self.assertEqual(r.status_code, 400)

    def test_sin_nadie_con_numero_completo_queda_fallido(self):
        resp = self._crear(destino_deudores=[self.egresado.id_alumno], destino_carrera=[])
        self.assertEqual(resp.data['estado_envio'], 'fallido')

    def test_editar_antes_de_enviar_regenera_la_lista(self):
        mensaje_id = self._crear().data['id']
        datos = {'titulo': 'Mensaje WhatsApp', 'descripcion': 'Otro texto', 'tipo_envio': 'whatsapp',
                 'en_programado': False, 'fecha_envio': None, 'destino_deudores': [self.deudor.id_alumno],
                 'destino_carrera': [], 'filtros': {}, 'plantilla': None}
        r = self._llamar(MensajeDetail, 'put', f'/mensajes/api/{mensaje_id}/', datos, pk=mensaje_id)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(list(MensajeEnvio.objects.filter(mensaje_id=mensaje_id).values_list('telefono', flat=True)),
                         ['5493515551111'])

    def test_sin_twilio_el_robot_no_toca_los_whatsapp(self):
        mensaje_id = self._crear().data['id']
        procesar_whatsapp_pendientes()
        self.assertEqual(set(MensajeEnvio.objects.filter(mensaje_id=mensaje_id).values_list('estado', flat=True)),
                         {'pendiente'})

    @override_settings(**TWILIO)
    def test_con_twilio_sale_solo_y_personalizado(self):
        with mock.patch('threading.Thread'), \
             mock.patch('mensajes.mensajes_programados.enviar_whatsapp_a_numero',
                        side_effect=[(True, None), (False, 'número inválido')]) as envio:
            resp = self._crear()
            self.assertEqual(resp.data['estado_envio'], 'procesando')
            self.assertFalse(resp.data['envio_asistido'])
            procesar_whatsapp_pendientes(mensaje_id=resp.data['id'])
            procesar_whatsapp_pendientes(mensaje_id=resp.data['id'])   # no repite

        self.assertEqual([c.args for c in envio.call_args_list], [
            ('5493515552222', 'Hola AlDia, debés $ 0,00'),
            ('5493515551111', 'Hola Deudor, debés $ 1.000,00'),
        ])
        mensaje = Mensaje.objects.get(pk=resp.data['id'])
        self.assertEqual(mensaje.estado_envio, 'parcial')
        self.assertEqual(MensajeEnvio.objects.get(mensaje=mensaje, estado='fallido').error, 'número inválido')


@override_settings(MENSAJERIA_SOLO_A=['permitido@test.com', '351 5551111'])
class ListaBlancaTests(BaseMensajeria):
    def test_correos(self):
        self.assertTrue(lista_blanca.correo_permitido('Permitido@Test.com'))
        self.assertTrue(lista_blanca.correo_permitido('permitido+alias@test.com'))
        for otro in ['otro@test.com', 'permitido@test.com.ar', 'xpermitido@test.com', '', None]:
            self.assertFalse(lista_blanca.correo_permitido(otro), otro)

    def test_numeros(self):
        self.assertTrue(lista_blanca.numero_permitido('+5493515551111'))
        self.assertTrue(lista_blanca.numero_permitido('3515551111'))
        for otro in ['5551111', '+5493515552222', '', None]:
            self.assertFalse(lista_blanca.numero_permitido(otro), otro)

    def test_enviar_correo_bloquea_sin_enviar(self):
        ok, error = enviar_correo('otro@test.com', 'Asunto', 'Texto')
        self.assertFalse(ok)
        self.assertEqual(error, lista_blanca.MOTIVO_BLOQUEO)
        self.assertEqual(len(mail.outbox), 0)

        ok, _ = enviar_correo('permitido+a@test.com', 'Asunto', 'Texto')
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)

    def test_un_envio_masivo_solo_llega_a_los_permitidos(self):
        Alumno.objects.filter(pk=self.al_dia.pk).update(email='permitido+aldia@test.com')
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)

        self.assertEqual(self.destinatarios_del_correo(), ['permitido+aldia@test.com'])
        bloqueado = MensajeEnvio.objects.get(mensaje=mensaje, email='deudor@test.com')
        self.assertEqual((bloqueado.estado, bloqueado.error), ('fallido', lista_blanca.MOTIVO_BLOQUEO))

    def test_la_lista_de_envio_no_entrega_telefonos_no_permitidos(self):
        Alumno.objects.filter(pk=self.al_dia.pk).update(prefijo=351, telefono=5552222)
        mensaje = self.crear_mensaje(tipo_envio='whatsapp', estado_envio='pendiente')
        crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        datos = MensajeEnvioSerializer(mensaje.envios.select_related('alumno', 'mensaje'), many=True).data
        info = {d['alumno_nombre']: (d['telefono'], d['bloqueado'], bool(d['texto'])) for d in datos}
        self.assertEqual(info, {
            'Uno, Deudor': ('5493515551111', False, True),
            'Tres, AlDia': ('', True, False),
        })

    def test_no_se_puede_marcar_enviado_a_un_bloqueado(self):
        Alumno.objects.filter(pk=self.al_dia.pk).update(prefijo=351, telefono=5552222)
        mensaje = self.crear_mensaje(tipo_envio='whatsapp', estado_envio='pendiente')
        crear_envios(mensaje, [self.al_dia.id_alumno], [], {})
        envio = mensaje.envios.get()
        req = APIRequestFactory().post(f'/mensajes/api/envios/{envio.id}/marcar/', {'enviado': True}, format='json')
        force_authenticate(req, user=USUARIO)
        resp = MensajeEnvioMarcar.as_view()(req, pk=envio.id)
        self.assertEqual(resp.status_code, 403)
        envio.refresh_from_db()
        self.assertEqual(envio.estado, 'pendiente')

    @override_settings(MENSAJERIA_SOLO_A=[])
    def test_lista_vacia_no_restringe(self):
        self.assertFalse(lista_blanca.activa())
        self.assertTrue(lista_blanca.correo_permitido('cualquiera@test.com'))
        self.assertTrue(lista_blanca.numero_permitido('+5493515552222'))


# ---------------------------------------------------------------------------
# Sesión 50: saludo, pie de baja, variables, vista previa, adjuntos, bajas,
# historial por alumno, plantillas solo ADMIN, demora de programados.
# ---------------------------------------------------------------------------
class BaseVistas(BaseMensajeria):
    def setUp(self):
        self.factory = APIRequestFactory()

    def _llamar(self, vista, metodo, ruta, datos=None, usuario=USUARIO, formato='json', **kwargs):
        req = getattr(self.factory, metodo)(ruta, datos, format=formato)
        force_authenticate(req, user=usuario)
        return vista.as_view()(req, **kwargs)


@override_settings(BACKEND_URL='https://sigeco.test', EMAIL_REMITENTE_NOMBRE='Instituto Prueba',
                   DEFAULT_FROM_EMAIL='cuenta@test.com')
class ArmadoDelCorreoTests(BaseMensajeria):
    def _enviar(self, **extra):
        mensaje = self.crear_mensaje(**extra)
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        procesar_envios_pendientes(mensaje_id=mensaje.id)
        return mail.outbox[0]

    def test_sin_saludo_automatico(self):
        """MSJ-01: el texto sale como se escribió, sin 'Hola Nombre Apellido,' adelante."""
        correo = self._enviar(descripcion='Hola {{ nombre }}, te escribimos por tu cuota.')
        self.assertTrue(correo.body.startswith('Hola Deudor, te escribimos por tu cuota.'))
        self.assertNotIn('Hola Deudor Uno,', correo.body)

    def test_pie_con_enlace_de_baja_y_encabezado(self):
        from . import bajas
        correo = self._enviar()
        url = bajas.url_baja(self.deudor.id_alumno)
        self.assertTrue(url.startswith('https://sigeco.test/mensajes/baja/'))
        self.assertIn(url, correo.body)
        self.assertIn(url, correo.alternatives[0][0])
        self.assertEqual(correo.extra_headers['List-Unsubscribe'], f'<{url}>')

    def test_remitente_con_nombre(self):
        self.assertEqual(self._enviar().from_email, 'Instituto Prueba <cuenta@test.com>')

    def test_variables_nuevas(self):
        Alumno.objects.filter(pk=self.deudor.pk).update(legajo='L-77')
        abril = MesPago.objects.create(id_mes=4, descripcion='Abril')
        Cuota.objects.create(alumno=self.deudor, carrera=self.carrera, mes=abril, anio=2026,
                             estado=self.pendiente, importe=500, importe_pagado=200)
        correo = self._enviar(descripcion='{{ legajo }} | {{ cuotas_adeudadas }} | {{ vencimiento }} | {{ monto_adeudado }}')
        self.assertIn('L-77 | Marzo 2026 y Abril 2026 | 10/03/2026 | $ 1.300,00', correo.body)

    def test_asunto_con_variables(self):
        self.assertEqual(self._enviar(titulo='Aviso para {{ nombre }}').subject, 'Aviso para Deudor')

    def test_plantilla_sin_mensaje_agrega_el_texto_al_final(self):
        """MSJ-07: antes, con una plantilla sin {{ mensaje }}, el texto escrito no salía."""
        plantilla = PlantillaEmail.objects.create(nombre='Sin cuerpo', asunto='Aviso',
                                                  cuerpo_html='<p>Encabezado de la plantilla</p>')
        html = self._enviar(plantilla=plantilla, descripcion='Lo que escribí <yo>').alternatives[0][0]
        self.assertLess(html.index('Encabezado de la plantilla'), html.index('Lo que escribí &lt;yo&gt;'))


class BajasTests(BaseVistas):
    def test_crear_envios_deja_afuera_a_quien_pidio_la_baja(self):
        from . import bajas
        bajas.dar_de_baja(self.deudor.id_alumno, 'alumno')
        mensaje = self.crear_mensaje()
        total = crear_envios(mensaje, [], [self.carrera.id_carrera], {})
        self.assertEqual(total, 1)
        self.assertEqual(list(mensaje.envios.values_list('email', flat=True)), ['aldia@test.com'])

    def test_la_baja_pedida_despues_de_armar_el_mensaje_frena_el_envio(self):
        from . import bajas
        mensaje = self.crear_mensaje()
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        bajas.dar_de_baja(self.deudor.id_alumno, 'alumno')
        procesar_envios_pendientes(mensaje_id=mensaje.id)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(mensaje.envios.get().error, bajas.MOTIVO_BAJA)

    def test_vista_previa_de_destinatarios_cuenta_las_bajas(self):
        from . import bajas
        from .views import PreviewDestinatarios
        bajas.dar_de_baja(self.deudor.id_alumno, 'personal', 'QA')
        resp = self._llamar(PreviewDestinatarios, 'get', '/mensajes/api/preview-destinatarios/',
                            {'carrera': self.carrera.id_carrera, 'canal': 'correo'})
        self.assertEqual((resp.data['total'], resp.data['no_reciben'], resp.data['sin_contacto'], resp.data['reciben']),
                         (3, 1, 1, 1))

    def test_pagina_publica_pide_confirmar_y_despues_da_la_baja(self):
        from . import bajas
        from .models import BajaMensajeria
        ruta = f'/mensajes/baja/{bajas.token_baja(self.deudor.id_alumno)}/'
        resp = self.client.get(ruta)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'No quiero recibir más mensajes')
        self.assertFalse(BajaMensajeria.objects.exists())   # abrir el enlace no da la baja

        resp = self.client.post(ruta)
        self.assertContains(resp, 'No vas a recibir más mensajes')
        baja = BajaMensajeria.objects.get()
        self.assertEqual((baja.alumno_id, baja.origen), (self.deudor.id_alumno, 'alumno'))

    def test_enlace_adulterado_no_sirve(self):
        from . import bajas
        token = bajas.token_baja(self.deudor.id_alumno)
        resp = self.client.post(f'/mensajes/baja/{token[:-2]}xx/')
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(bajas.tiene_baja(self.deudor.id_alumno))

    def test_historial_y_baja_desde_la_ficha(self):
        from .views import MensajesDeAlumno
        mensaje = self.crear_mensaje(titulo='Aviso de cuota')
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        ruta = f'/mensajes/api/alumnos/{self.deudor.id_alumno}/'

        datos = self._llamar(MensajesDeAlumno, 'get', ruta, pk=self.deudor.id_alumno).data
        self.assertTrue(datos['recibe'])
        self.assertEqual([(e['titulo'], e['canal'], e['estado']) for e in datos['envios']],
                         [('Aviso de cuota', 'correo', 'pendiente')])

        datos = self._llamar(MensajesDeAlumno, 'post', ruta, {'recibe': False}, pk=self.deudor.id_alumno).data
        self.assertFalse(datos['recibe'])
        self.assertEqual((datos['baja']['origen'], datos['baja']['registrado_por']), ('personal', 'QA Test'))

        datos = self._llamar(MensajesDeAlumno, 'post', ruta, {'recibe': True}, pk=self.deudor.id_alumno).data
        self.assertTrue(datos['recibe'])

    def test_no_se_marca_enviado_un_whatsapp_a_quien_pidio_la_baja(self):
        from . import bajas
        mensaje = self.crear_mensaje(tipo_envio='whatsapp', estado_envio='pendiente')
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        bajas.dar_de_baja(self.deudor.id_alumno, 'alumno')
        envio = mensaje.envios.get()
        resp = self._llamar(MensajeEnvioMarcar, 'post', f'/mensajes/api/envios/{envio.id}/marcar/',
                            {'enviado': True}, pk=envio.id)
        self.assertEqual(resp.status_code, 409)


class VistaPreviaTests(BaseVistas):
    def test_vista_previa_con_el_primer_destinatario(self):
        from .views import VistaPreviaMensaje
        resp = self._llamar(VistaPreviaMensaje, 'post', '/mensajes/api/vista-previa/', {
            'titulo': 'Aviso {{ apellido }}', 'descripcion': 'Debés {{ monto_adeudado }}', 'tipo_envio': 'correo',
            'destino_deudores': [], 'destino_carrera': [], 'filtros': {'solo_deudores': True},
        })
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['alumno']['id_alumno'], self.deudor.id_alumno)
        self.assertEqual(resp.data['asunto'], 'Aviso Uno')
        self.assertTrue(resp.data['texto'].startswith('Debés $ 1.000,00'))
        self.assertEqual(Mensaje.objects.count(), 0)   # no guarda nada

    def test_vista_previa_de_whatsapp_con_un_alumno_elegido(self):
        from .views import VistaPreviaMensaje
        resp = self._llamar(VistaPreviaMensaje, 'post', '/mensajes/api/vista-previa/', {
            'descripcion': 'Hola {{ nombre }}', 'tipo_envio': 'whatsapp', 'alumno': self.al_dia.id_alumno,
        })
        self.assertEqual((resp.data['texto'], resp.data['html']), ('Hola AlDia', None))

    def test_vista_previa_sin_destinatarios_avisa(self):
        from .views import VistaPreviaMensaje
        resp = self._llamar(VistaPreviaMensaje, 'post', '/mensajes/api/vista-previa/',
                            {'descripcion': 'x', 'tipo_envio': 'correo'})
        self.assertEqual(resp.status_code, 400)


class AdjuntosTests(BaseVistas):
    def setUp(self):
        super().setUp()
        import shutil
        import tempfile
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)
        ajuste = override_settings(MEDIA_ROOT=self.carpeta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)

    def _subir(self, nombre='aviso.pdf', contenido=b'%PDF-1.4 prueba'):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .views import AdjuntoSubir
        archivo = SimpleUploadedFile(nombre, contenido, content_type='application/pdf')
        return self._llamar(AdjuntoSubir, 'post', '/mensajes/api/adjuntos/', {'archivo': archivo}, formato='multipart')

    def test_el_correo_sale_con_el_adjunto(self):
        adjunto_id = self._subir().data['id']
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/', {
            'titulo': 'Con archivo', 'descripcion': 'Va adjunto', 'tipo_envio': 'correo', 'en_programado': True,
            'fecha_envio': None, 'destino_deudores': [self.deudor.id_alumno], 'destino_carrera': [],
            'filtros': {}, 'plantilla': None, 'adjuntos': [adjunto_id],
        })
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual([a['nombre'] for a in resp.data['adjuntos_info']], ['aviso.pdf'])

        procesar_envios_pendientes(mensaje_id=resp.data['id'])
        self.assertEqual(mail.outbox[0].attachments[0][:2], ('aviso.pdf', b'%PDF-1.4 prueba'))

    def test_tipo_de_archivo_no_permitido(self):
        resp = self._subir(nombre='programa.exe')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('PDF', resp.data['error'])

    def test_whatsapp_no_acepta_adjuntos(self):
        adjunto_id = self._subir().data['id']
        resp = self._llamar(MensajeListCreate, 'post', '/mensajes/api/', {
            'titulo': 'x', 'descripcion': 'x', 'tipo_envio': 'whatsapp', 'en_programado': False,
            'destino_deudores': [self.deudor.id_alumno], 'adjuntos': [adjunto_id],
        })
        self.assertEqual(resp.status_code, 400)
        self.assertIn('adjuntos', resp.data)

    def test_borrar_el_mensaje_borra_el_archivo(self):
        import os
        from .models import MensajeAdjunto
        adjunto = MensajeAdjunto.objects.get(pk=self._subir().data['id'])
        ruta = adjunto.archivo.path
        mensaje = self.crear_mensaje()
        adjunto.mensaje = mensaje
        adjunto.save()
        self.assertTrue(os.path.exists(ruta))
        mensaje.delete()
        self.assertFalse(os.path.exists(ruta))

    def test_limpieza_de_adjuntos_sin_usar(self):
        from .mensajes_programados import limpiar_adjuntos_huerfanos
        from .models import MensajeAdjunto
        viejo = self._subir().data['id']
        nuevo = self._subir(nombre='otro.pdf').data['id']
        MensajeAdjunto.objects.filter(pk=viejo).update(fecha=timezone.now() - timedelta(days=2))
        self.assertEqual(limpiar_adjuntos_huerfanos(), 1)
        self.assertEqual(list(MensajeAdjunto.objects.values_list('id', flat=True)), [nuevo])


class PlantillasSoloAdminTests(BaseVistas):
    SECRETARIA = SimpleNamespace(id=2, pk=2, nombre='Sec', apellido='Test', username='sec', rol='SECRETARIA',
                                 is_authenticated=True)

    def test_secretaria_lee_pero_no_crea(self):
        from .views import PlantillaEmailListCreate
        ruta = '/mensajes/api/plantillas/'
        self.assertEqual(self._llamar(PlantillaEmailListCreate, 'get', ruta, usuario=self.SECRETARIA).status_code, 200)
        datos = {'nombre': 'Nueva', 'asunto': 'Hola', 'cuerpo_html': '<p>{{ mensaje }}</p>'}
        self.assertEqual(self._llamar(PlantillaEmailListCreate, 'post', ruta, datos, usuario=self.SECRETARIA).status_code, 403)
        resp = self._llamar(PlantillaEmailListCreate, 'post', ruta, datos)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertTrue(resp.data['usa_mensaje'])


class EstadoYDemoraTests(BaseVistas):
    @override_settings(MENSAJERIA_SOLO_A=['a@test.com', 'b@test.com'])
    def test_estado_avisa_la_lista_blanca_y_el_cupo(self):
        from .views import EstadoMensajeria
        datos = self._llamar(EstadoMensajeria, 'get', '/mensajes/api/estado/').data
        self.assertEqual((datos['lista_blanca_activa'], datos['lista_blanca_cantidad']), (True, 2))
        self.assertEqual((datos['enviados_hoy'], datos['cupo_restante_hoy']), (0, datos['limite_diario']))
        self.assertIn('monto_adeudado', [v['clave'] for v in datos['variables']])

    def test_programado_que_salio_tarde(self):
        from .mensajes_programados import demora_minutos
        hora = timezone.now() - timedelta(hours=2)
        mensaje = self.crear_mensaje(en_programado=True, estado_envio='pendiente', fecha_envio=hora)
        crear_envios(mensaje, [self.deudor.id_alumno], [], {})
        self.assertGreaterEqual(demora_minutos(mensaje), 119)   # todavía no salió: atrasado
        mensaje.envios.update(estado='enviado', fecha_envio=hora + timedelta(minutes=2))
        self.assertIsNone(demora_minutos(mensaje))              # salió a tiempo
        mensaje.envios.update(fecha_envio=hora + timedelta(minutes=90))
        self.assertEqual(demora_minutos(mensaje), 90)
