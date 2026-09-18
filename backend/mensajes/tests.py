from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from alumnos.models import Alumno
from carreras.models import Carrera, CarreraCursada, Estado
from ctacte.models import Cuota, EstadoCuota, MesPago
from usuarios.models import Usuario

from .destinatarios import resolver_alumnos
from .mensajes_instantaneos import crear_envios, enviar_mensaje_instantaneo
from .models import Mensaje, MensajeEnvio
from .views import MensajeDetail


class ResolverAlumnosTests(TestCase):
    def setUp(self):
        self.estado_activo = Estado.objects.create(id_estado=1, descripcion='Activo')
        self.estado_finalizado = Estado.objects.create(id_estado=4, descripcion='Finalizado')
        self.carrera = Carrera.objects.create(descripcion='Ingeniería', id_estado=self.estado_activo)

        self.deudor = Alumno.objects.create(nombre='Deudor', apellido='Uno', email='deudor@test.com')
        self.egresado = Alumno.objects.create(nombre='Egresado', apellido='Dos', email='egresado@test.com')
        self.al_dia = Alumno.objects.create(nombre='AlDia', apellido='Tres', email='aldia@test.com')

        CarreraCursada.objects.create(alumno=self.deudor, carrera=self.carrera, id_estado=self.estado_activo, anio_ingreso=2024)
        CarreraCursada.objects.create(alumno=self.egresado, carrera=self.carrera, id_estado=self.estado_finalizado, anio_ingreso=2020)
        CarreraCursada.objects.create(alumno=self.al_dia, carrera=self.carrera, id_estado=self.estado_activo, anio_ingreso=2024)

        mes = MesPago.objects.create(descripcion='Marzo')
        estado_pendiente = EstadoCuota.objects.create(descripcion='Pendiente')
        estado_pagada = EstadoCuota.objects.create(descripcion='Pagada')
        Cuota.objects.create(alumno=self.deudor, carrera=self.carrera, mes=mes, anio=2026, estado=estado_pendiente, importe=1000)
        Cuota.objects.create(alumno=self.al_dia, carrera=self.carrera, mes=mes, anio=2026, estado=estado_pagada, importe=1000)

    def test_filtro_deudores(self):
        qs = resolver_alumnos([], [], {'solo_deudores': True})
        self.assertEqual(list(qs), [self.deudor])

    def test_filtro_egresados(self):
        qs = resolver_alumnos([], [], {'solo_egresados': True})
        self.assertEqual(list(qs), [self.egresado])

    def test_filtro_ingresante_anio(self):
        qs = resolver_alumnos([], [], {'ingresante_anio': 2024})
        self.assertCountEqual(list(qs), [self.deudor, self.al_dia])

    def test_seleccion_manual_se_combina_con_filtros(self):
        qs = resolver_alumnos([self.egresado.id_alumno], [], {'solo_deudores': True})
        self.assertCountEqual(list(qs), [self.egresado, self.deudor])


class SinDestinatariosNoQuedaTrabadoTests(TestCase):
    """Un mensaje sin destinatarios válidos debe marcarse 'fallido', no quedar
    trabado en 'procesando'/'pendiente' para siempre (bug encontrado en revisión)."""

    def test_instantaneo_sin_destinatarios_queda_fallido(self):
        mensaje = Mensaje.objects.create(
            titulo='x', descripcion='x', tipo_envio='correo',
            en_programado=False, estado_envio='procesando',
        )
        enviar_mensaje_instantaneo(mensaje, alumnos_destino=[], carreras_destino=[], filtros={})
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado_envio, 'fallido')

    def test_programado_sin_destinatarios_no_deja_pendiente_para_siempre(self):
        mensaje = Mensaje.objects.create(
            titulo='x', descripcion='x', tipo_envio='correo',
            en_programado=True, estado_envio='pendiente',
        )
        total = crear_envios(mensaje, [], [], {})
        self.assertEqual(total, 0)
        # La vista es la que marca 'fallido' cuando crear_envios devuelve 0
        # (ver MensajeListCreate.post); acá solo confirmamos que no hay
        # ningún MensajeEnvio creado que el poller pueda procesar más tarde.
        self.assertEqual(MensajeEnvio.objects.filter(mensaje=mensaje).count(), 0)


class EditarMensajeRegeneraDestinatariosTests(TestCase):
    """Editar los filtros de un mensaje programado que todavía no se envió debe
    actualizar sus MensajeEnvio; si ya se envió algo, no debe tocarlos (bug
    encontrado en revisión: antes la edición nunca regeneraba nada)."""

    def setUp(self):
        self.estado_activo = Estado.objects.create(id_estado=1, descripcion='Activo')
        self.carrera = Carrera.objects.create(descripcion='Ingeniería', id_estado=self.estado_activo)

        self.deudor = Alumno.objects.create(nombre='Deudor', apellido='Uno', email='deudor@test.com')
        self.ingresante = Alumno.objects.create(nombre='Ingresante', apellido='Dos', email='ingresante@test.com')

        CarreraCursada.objects.create(alumno=self.deudor, carrera=self.carrera, id_estado=self.estado_activo, anio_ingreso=2020)
        CarreraCursada.objects.create(alumno=self.ingresante, carrera=self.carrera, id_estado=self.estado_activo, anio_ingreso=2024)

        mes = MesPago.objects.create(descripcion='Marzo')
        estado_pendiente = EstadoCuota.objects.create(descripcion='Pendiente')
        Cuota.objects.create(alumno=self.deudor, carrera=self.carrera, mes=mes, anio=2026, estado=estado_pendiente, importe=1000)

        self.user = Usuario.objects.create(nombre='QA', apellido='Test', username='qa_test', rol='ADMIN')
        self.factory = APIRequestFactory()

    def _put(self, mensaje, filtros):
        payload = {
            'titulo': mensaje.titulo, 'descripcion': mensaje.descripcion, 'tipo_envio': 'correo',
            'en_programado': True, 'fecha_envio': None,
            'destino_deudores': [], 'destino_carrera': [], 'filtros': filtros, 'plantilla': None,
        }
        req = self.factory.put(f'/mensajes/api/{mensaje.id}/', payload, format='json')
        force_authenticate(req, user=self.user)
        return MensajeDetail.as_view()(req, pk=mensaje.id)

    def test_editar_antes_de_enviar_regenera_envios(self):
        mensaje = Mensaje.objects.create(
            titulo='x', descripcion='x', tipo_envio='correo',
            en_programado=True, estado_envio='pendiente', filtros={'solo_deudores': True},
        )
        crear_envios(mensaje, [], [], {'solo_deudores': True})
        self.assertEqual(list(mensaje.envios.values_list('email', flat=True)), ['deudor@test.com'])

        resp = self._put(mensaje, {'ingresante_anio': 2024})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(mensaje.envios.values_list('email', flat=True)), ['ingresante@test.com'])

    def test_editar_despues_de_enviado_no_toca_envios(self):
        mensaje = Mensaje.objects.create(
            titulo='x', descripcion='x', tipo_envio='correo',
            en_programado=True, estado_envio='parcial',
        )
        MensajeEnvio.objects.create(mensaje=mensaje, email='ya-enviado@test.com', estado='enviado')
        ids_antes = set(mensaje.envios.values_list('id', flat=True))

        resp = self._put(mensaje, {'ingresante_anio': 2024})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(mensaje.envios.values_list('id', flat=True)), ids_antes)
