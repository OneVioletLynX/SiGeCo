"""
Tests de Usuarios: login, contraseñas y gestión de usuarios.

Correr desde backend/ con la configuración de tests (base SQLite en memoria):

    ..\\venv\\Scripts\\python manage.py test usuarios.tests --settings=backend.settings_test
"""
import json
import re
from datetime import date
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.urls import URLResolver, get_resolver
from django.urls.resolvers import RoutePattern
from rest_framework.test import APIRequestFactory, force_authenticate

from auditoria.models import RegistroAuditoria
from backend.permisos import (
    COMUN, PREFIJOS_PUBLICOS, PUBLICA, RUTAS_COMUNES, RUTAS_PUBLICAS, SECCION, clasificar,
)
from carreras.views import EstadoListCreate
from .models import Usuario
from .views import UsuarioAPIDetail, UsuarioAPIList

ADMIN = SimpleNamespace(id=1, pk=1, nombre='Ana', apellido='Admin', username='admin', rol='ADMIN',
                        is_authenticated=True)
SECRETARIA = SimpleNamespace(id=2, pk=2, nombre='Sol', apellido='Caja', username='sol', rol='SECRETARIA',
                             is_authenticated=True)
COORDINADOR = SimpleNamespace(id=3, pk=3, nombre='Leo', apellido='Coord', username='leo', rol='COORDINADOR',
                              is_authenticated=True)


class BaseUsuarios(TestCase):
    """
    Usuario es un modelo no administrado: en la base de tests no tiene tabla.
    Acá se crea antes de abrir la transacción de la clase y se borra al final.
    """

    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:
            editor.create_model(Usuario)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        with connection.schema_editor() as editor:
            editor.delete_model(Usuario)

    def setUp(self):
        cache.clear()   # contador de intentos de login y límites de pedidos

    def crear(self, username, password_guardada, rol='SECRETARIA', **kw):
        return Usuario.objects.create(nombre='Nom', apellido='Ape', username=username,
                                      password_hash=password_guardada, rol=rol, **kw)

    def api(self, vista, metodo='get', datos=None, usuario=ADMIN, **kwargs):
        fabrica = APIRequestFactory()
        if metodo == 'get':
            request = fabrica.get('/usuarios/api/usuarios/')
        else:
            request = getattr(fabrica, metodo)('/usuarios/api/usuarios/', datos or {}, format='json')
        force_authenticate(request, user=usuario)
        return vista.as_view()(request, **kwargs)


# =====================================================
# ADM-02: el login solo acepta contraseñas con hash
# =====================================================
class LoginTests(BaseUsuarios):

    def login(self, username, password):
        return self.client.post('/usuarios/api/login/',
                                data=json.dumps({"username": username, "password": password}),
                                content_type='application/json')

    def test_contrasena_con_hash_correcta_entra(self):
        self.crear('ana', make_password('clave-segura'), rol='ADMIN')
        r = self.login('ana', 'clave-segura')
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(datos['rol'], 'ADMIN')
        self.assertIn('sigeco_access', r.cookies)

    def test_contrasena_con_hash_incorrecta_rechazada(self):
        self.crear('ana', make_password('clave-segura'))
        r = self.login('ana', 'otra-clave')
        self.assertEqual(r.status_code, 401)

    def test_contrasena_guardada_sin_cifrar_no_entra(self):
        # Antes se comparaba como texto y se aceptaba
        self.crear('viejo', 'texto-plano')
        r = self.login('viejo', 'texto-plano')
        self.assertEqual(r.status_code, 401)
        # Y no se reescribe el valor guardado
        self.assertEqual(Usuario.objects.get(username='viejo').password_hash, 'texto-plano')

    def test_contrasena_vacia_guardada_no_entra(self):
        self.crear('vacio', '')
        self.assertEqual(self.login('vacio', 'x').status_code, 401)

    def test_contrasena_corta_ya_guardada_sigue_entrando(self):
        # ADM-01 no toca las contraseñas existentes: el admin de prueba usa 4 dígitos
        self.crear('admin', make_password('4141'), rol='ADMIN')
        self.assertEqual(self.login('admin', '4141').status_code, 200)

    def test_usuario_inexistente(self):
        self.assertEqual(self.login('nadie', 'x').status_code, 401)


# =====================================================
# ADM-01: contraseña mínima al dar de alta y al cambiarla
# =====================================================
class ContrasenaMinimaTests(BaseUsuarios):

    def alta(self, password, usuario=ADMIN, username='nuevo'):
        return self.api(UsuarioAPIList, 'post', {
            "nombre": "Nuevo", "apellido": "Usuario", "username": username,
            "password": password, "rol": "SECRETARIA",
        }, usuario=usuario)

    def test_regla_unica(self):
        from .contrasenas import LARGO_MINIMO, error_contrasena
        self.assertEqual(LARGO_MINIMO, 8)
        self.assertIsNotNone(error_contrasena('1234567'))
        self.assertIsNotNone(error_contrasena(''))
        self.assertIsNotNone(error_contrasena(None))
        self.assertIsNone(error_contrasena('12345678'))

    def test_admin_alta_con_contrasena_corta_rechazada(self):
        r = self.alta('1234')
        self.assertEqual(r.status_code, 400)
        self.assertIn('8 caracteres', r.data['error'])
        self.assertFalse(Usuario.objects.filter(username='nuevo').exists())

    def test_admin_alta_con_contrasena_valida(self):
        r = self.alta('clave-de-8')
        self.assertEqual(r.status_code, 201)
        u = Usuario.objects.get(username='nuevo')
        self.assertTrue(check_password('clave-de-8', u.password_hash))
        self.assertTrue(RegistroAuditoria.objects.filter(entidad='usuario', accion='ALTA').exists())

    def test_alta_sin_ser_admin_rechazada(self):
        for usuario in (SECRETARIA, COORDINADOR):
            with self.subTest(rol=usuario.rol):
                self.assertEqual(self.alta('clave-de-8', usuario=usuario).status_code, 403)
        self.assertFalse(Usuario.objects.filter(username='nuevo').exists())

    def editar(self, u, datos, usuario=ADMIN):
        return self.api(UsuarioAPIDetail, 'put', datos, usuario=usuario, pk=u.pk)

    def test_admin_edicion_con_contrasena_corta_rechazada(self):
        u = self.crear('sol', make_password('vieja-clave'))
        r = self.editar(u, {"nombre": "Otro", "password": "123"})
        self.assertEqual(r.status_code, 400)
        u.refresh_from_db()
        self.assertTrue(check_password('vieja-clave', u.password_hash))
        self.assertEqual(u.nombre, 'Nom')   # no se guardó nada
        self.assertEqual(u.sesion_version, 1)

    def test_admin_edicion_con_contrasena_valida(self):
        u = self.crear('sol', make_password('vieja-clave'))
        r = self.editar(u, {"password": "nueva-clave"})
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertTrue(check_password('nueva-clave', u.password_hash))
        self.assertEqual(u.sesion_version, 2)   # cierra las sesiones abiertas

    def test_edicion_sin_contrasena_no_toca_la_guardada(self):
        # La contraseña corta ya guardada (admin de prueba, 4 dígitos) no se valida al editar
        u = self.crear('admin', make_password('4141'), rol='ADMIN')
        for datos in ({"nombre": "Ana"}, {"nombre": "Ana", "password": ""}):
            with self.subTest(datos=datos):
                self.assertEqual(self.editar(u, datos).status_code, 200)
                u.refresh_from_db()
                self.assertTrue(check_password('4141', u.password_hash))

    def test_edicion_sin_ser_admin_rechazada(self):
        u = self.crear('sol', make_password('vieja-clave'))
        for usuario in (SECRETARIA, COORDINADOR):
            with self.subTest(rol=usuario.rol):
                self.assertEqual(self.editar(u, {"password": "nueva-clave"}, usuario=usuario).status_code, 403)
        u.refresh_from_db()
        self.assertTrue(check_password('vieja-clave', u.password_hash))

    def test_restablecer_por_correo_usa_la_misma_regla(self):
        from .password_reset import generar_token
        u = self.crear('sol', make_password('vieja-clave'))
        token = generar_token(u)
        r = self.client.post('/usuarios/api/password/resetear/',
                             data=json.dumps({"token": token, "password": "corta"}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('8 caracteres', r.json()['error'])
        r = self.client.post('/usuarios/api/password/resetear/',
                             data=json.dumps({"token": token, "password": "nueva-clave"}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertTrue(check_password('nueva-clave', u.password_hash))


# =====================================================
# NUC-10: el control por rol niega por defecto
# =====================================================
def _texto_de_patron(patron):
    """'api/alumnos/<int:pk>/' -> 'api/alumnos/1/'."""
    if isinstance(patron, RoutePattern):
        return re.sub(r'<[^>]+>', '1', str(patron))
    return str(patron).lstrip('^').replace('\\Z', '').rstrip('$')


def rutas_registradas(patrones=None, prefijo='/'):
    """Todas las rutas de backend/urls.py (con includes), con valores de ejemplo."""
    if patrones is None:
        patrones = get_resolver().url_patterns
    for patron in patrones:
        ruta = prefijo + _texto_de_patron(patron.pattern)
        if isinstance(patron, URLResolver):
            if ruta in PREFIJOS_PUBLICOS:   # admin de Django: se clasifica entero
                yield ruta
                continue
            yield from rutas_registradas(patron.url_patterns, ruta)
        else:
            yield ruta


class ClasificacionDeRutasTests(SimpleTestCase):
    """Si falla, hay una ruta nueva sin clasificar en backend/permisos.py."""

    def test_toda_ruta_registrada_esta_clasificada(self):
        rutas = list(rutas_registradas())
        self.assertGreater(len(rutas), 40)
        sin_clasificar = [r for r in rutas if clasificar(r)[0] is None]
        self.assertEqual(
            sin_clasificar, [],
            "Rutas sin clasificar en backend/permisos.py (ENDPOINT_SECCION, RUTAS_COMUNES o "
            f"RUTAS_PUBLICAS): {sin_clasificar}",
        )

    def test_las_listas_no_tienen_rutas_que_no_existen(self):
        # Una entrada mal escrita dejaría la ruta real sin clasificar (o abierta)
        rutas = list(rutas_registradas())
        for ruta in list(RUTAS_PUBLICAS) + list(RUTAS_COMUNES) + list(PREFIJOS_PUBLICOS):
            if ruta == '/static/':
                continue   # la sirve el servidor de estáticos, no está en urls.py
            with self.subTest(ruta=ruta):
                self.assertTrue(any(r.startswith(ruta) for r in rutas), ruta)

    def test_clasificacion_de_ejemplos(self):
        casos = {
            '/ctacte/caja/':                    (SECCION, 'cobros'),
            '/ctacte/pagos/5/anular/':          (SECCION, 'cobros'),
            '/api/carreras/3/':                 (SECCION, 'carreras'),
            '/api/carreras-cursadas/1/2/':      (SECCION, 'alumnos'),   # gana el comienzo más largo
            '/api/concepto/1/':                 (SECCION, 'carreras'),
            '/api/preview_bonos/':              (SECCION, 'reportes'),
            '/api/seccion/contabilidad/':       (SECCION, 'estadisticas'),
            '/usuarios/api/usuarios/4/':        (SECCION, 'administracion'),
            '/usuarios/api/backup/':            (SECCION, 'administracion'),
            '/ctacte/resumen-mes/':             (COMUN, None),
            '/api/estados/2/':                  (COMUN, None),
            '/api/localidades/buscar/':         (COMUN, None),
            '/usuarios/api/mi-cuenta/':         (COMUN, None),
            '/usuarios/api/login/':             (PUBLICA, None),
            '/api/token/refresh/':              (PUBLICA, None),
            '/admin/login/':                    (None, None),   # admin de Django quitado (NUC-15)
            '/':                                (PUBLICA, None),
            '/api/no-existe/':                  (None, None),
            '/ctacte/':                         (None, None),
            '/usuarios/api/otra/':              (None, None),   # '/usuarios/' es pública solo exacta
        }
        for ruta, esperado in casos.items():
            with self.subTest(ruta=ruta):
                self.assertEqual(clasificar(ruta), esperado)


class TienePermisoRolTests(SimpleTestCase):
    """El permiso de DRF por defecto (TienePermisoRol) también niega lo no clasificado."""

    def llamar(self, ruta, usuario):
        request = APIRequestFactory().get(ruta)
        force_authenticate(request, user=usuario)
        return EstadoListCreate.as_view()(request)

    def test_ruta_sin_clasificar_rechazada_para_todos(self):
        for usuario in (ADMIN, SECRETARIA, COORDINADOR):
            with self.subTest(rol=usuario.rol):
                self.assertEqual(self.llamar('/api/sin-clasificar/', usuario).status_code, 403)

    def test_seccion_segun_rol(self):
        from backend.permissions import TienePermisoRol
        permiso = TienePermisoRol()
        request = SimpleNamespace(path='/ctacte/caja/')
        for usuario, esperado in ((ADMIN, True), (SECRETARIA, True), (COORDINADOR, False)):
            with self.subTest(rol=usuario.rol):
                request.user = usuario
                self.assertEqual(permiso.has_permission(request, None), esperado)


class RolMiddlewareTests(BaseUsuarios):
    """De punta a punta: login real, token y pedido por el cliente de pruebas."""

    def setUp(self):
        super().setUp()
        self.tokens = {}
        for username, rol in (('ana', 'ADMIN'), ('sol', 'SECRETARIA'), ('leo', 'COORDINADOR')):
            self.crear(username, make_password('clave-segura'), rol=rol)
            r = self.client.post('/usuarios/api/login/',
                                 data=json.dumps({"username": username, "password": "clave-segura"}),
                                 content_type='application/json')
            # El token ya no viene en el JSON: va en la cookie HttpOnly (ADM-04).
            # Se lo usa por header y se vacía la cookie del cliente de pruebas,
            # si no los pedidos "sin login" irían con la sesión del último.
            self.tokens[rol] = r.cookies['sigeco_access'].value
            self.client.cookies.clear()

    def get(self, ruta, rol=None):
        extra = {'HTTP_AUTHORIZATION': f'Bearer {self.tokens[rol]}'} if rol else {}
        return self.client.get(ruta, **extra)

    def test_ruta_sin_clasificar_403_con_y_sin_login(self):
        for rol in (None, 'ADMIN', 'SECRETARIA', 'COORDINADOR'):
            with self.subTest(rol=rol):
                r = self.get('/api/no-existe/', rol)
                self.assertEqual(r.status_code, 403)
                self.assertEqual(r.json()['error'], 'Esta ruta no tiene permisos asignados.')

    def test_seccion_sin_login_401(self):
        self.assertEqual(self.get('/ctacte/metodos-pagos/').status_code, 401)
        self.assertEqual(self.get('/api/estados/').status_code, 401)

    def test_cobros_por_rol(self):
        for rol, esperado in (('ADMIN', 200), ('SECRETARIA', 200), ('COORDINADOR', 403)):
            with self.subTest(rol=rol):
                self.assertEqual(self.get('/ctacte/metodos-pagos/', rol).status_code, esperado)

    def test_administracion_por_rol(self):
        # Usuarios define sus propios permisos (EsAdmin): el middleware frena antes igual
        for ruta in ('/usuarios/api/usuarios/', '/api/auditoria/', '/usuarios/api/permisos-matriz/'):
            for rol, esperado in (('ADMIN', 200), ('SECRETARIA', 403), ('COORDINADOR', 403)):
                with self.subTest(ruta=ruta, rol=rol):
                    self.assertEqual(self.get(ruta, rol).status_code, esperado)

    def test_comunes_para_los_tres_roles(self):
        for ruta in ('/usuarios/api/mi-cuenta/', '/api/estados/', '/api/provincias/'):
            for rol in ('ADMIN', 'SECRETARIA', 'COORDINADOR'):
                with self.subTest(ruta=ruta, rol=rol):
                    self.assertEqual(self.get(ruta, rol).status_code, 200)

    def test_secciones_de_los_tres_roles(self):
        for ruta in ('/api/carreras/', '/api/concepto/', '/api/valores/', '/mensajes/api/plantillas/'):
            for rol in ('ADMIN', 'SECRETARIA', 'COORDINADOR'):
                with self.subTest(ruta=ruta, rol=rol):
                    self.assertEqual(self.get(ruta, rol).status_code, 200)

    def test_publicas_sin_login(self):
        self.assertEqual(self.get('/').status_code, 302)
        self.assertEqual(self.get('/usuarios/').status_code, 302)


# =====================================================
# ADM-05 y ADM-06: backup sin contraseña a la vista y backup automático
# =====================================================
class BackupTests(TestCase):
    """mysqldump se reemplaza por un falso: no se toca ninguna base real."""

    def setUp(self):
        import tempfile
        self.carpeta = tempfile.mkdtemp(prefix="sigeco_test_backup_")
        self.llamadas = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def falso_ok(self, comando, stdout=None, stderr=None, timeout=None):
        ruta = comando[1].split('=', 1)[1]
        with open(ruta, encoding='utf-8') as f:
            self.llamadas.append({'comando': comando, 'credenciales': f.read(), 'ruta': ruta})
        stdout.write(b"-- volcado de prueba\n")
        return SimpleNamespace(returncode=0, stderr=b"")

    def correr(self, falso, **ajustes):
        from unittest import mock
        from django.test import override_settings
        from usuarios import backup
        ajustes.setdefault('BACKUP_DIR', self.carpeta)
        with override_settings(**ajustes), mock.patch.object(backup.subprocess, 'run', side_effect=falso):
            return backup.backup_automatico(date(2026, 12, 9))

    def test_la_contrasena_no_va_en_la_linea_de_comandos(self):
        from unittest import mock
        from django.test import override_settings
        from usuarios import backup
        db = dict(settings.DATABASES['default'], PASSWORD='cla"ve\\secreta', USER='u')
        with override_settings(DATABASES={'default': db}), \
                mock.patch.object(backup.subprocess, 'run', side_effect=self.falso_ok):
            import io
            salida = io.BytesIO()
            backup.volcar(salida)
        llamada = self.llamadas[0]
        self.assertFalse(any('secreta' in parte for parte in llamada['comando']))
        self.assertTrue(llamada['comando'][1].startswith('--defaults-extra-file='))
        self.assertIn('password="cla\\"ve\\\\secreta"', llamada['credenciales'])
        # El archivo de credenciales se borra al terminar
        import os
        self.assertFalse(os.path.exists(llamada['ruta']))
        self.assertEqual(salida.getvalue(), b"-- volcado de prueba\n")

    def test_errores_con_mensaje_y_sin_dejar_credenciales(self):
        import io, os, subprocess
        from unittest import mock
        from usuarios import backup
        rutas = []

        def guardar_ruta(comando, **kw):
            rutas.append(comando[1].split('=', 1)[1])
            raise efecto
        for efecto, texto in ((FileNotFoundError(), 'MYSQLDUMP_PATH'),
                              (subprocess.TimeoutExpired('x', 1), 'se canceló')):
            with self.subTest(texto=texto), mock.patch.object(backup.subprocess, 'run', side_effect=guardar_ruta):
                with self.assertRaisesRegex(backup.ErrorBackup, texto):
                    backup.volcar(io.BytesIO())
        with mock.patch.object(backup.subprocess, 'run',
                               return_value=SimpleNamespace(returncode=2, stderr=b"Access denied")):
            with self.assertRaisesRegex(backup.ErrorBackup, 'Access denied'):
                backup.volcar(io.BytesIO())
        self.assertTrue(rutas)
        self.assertFalse(any(os.path.exists(r) for r in rutas))

    def test_backup_automatico_crea_la_copia_del_dia_una_sola_vez(self):
        from ctacte.models import EstadoTarea
        ruta = self.correr(self.falso_ok)
        self.assertEqual(ruta.name, 'sigeco_20261209.sql')
        self.assertTrue(ruta.exists())
        estado = EstadoTarea.objects.get(clave='backup')
        self.assertTrue(estado.ok)
        self.assertIn('sigeco_20261209.sql', estado.detalle)
        # El mismo día no se repite
        self.assertIsNone(self.correr(self.falso_ok))
        self.assertEqual(len(self.llamadas), 1)

    def test_guarda_solo_las_ultimas(self):
        from pathlib import Path
        for dia in range(1, 6):
            Path(self.carpeta, f'sigeco_202612{dia:02d}.sql').write_text('viejo')
        Path(self.carpeta, 'otro_archivo.sql').write_text('no se toca')
        self.correr(self.falso_ok, BACKUP_CONSERVAR=3)
        quedan = sorted(p.name for p in Path(self.carpeta).iterdir())
        self.assertEqual(quedan, ['otro_archivo.sql', 'sigeco_20261204.sql',
                                  'sigeco_20261205.sql', 'sigeco_20261209.sql'])

    def test_estado_lista_las_ultimas_copias_con_fecha_y_tamano(self):
        from pathlib import Path
        from usuarios import backup
        for dia in range(1, 8):
            Path(self.carpeta, f'sigeco_202612{dia:02d}.sql').write_bytes(b'x' * 1_048_576)
        with self.settings(BACKUP_DIR=self.carpeta):
            e = backup.estado()
        self.assertEqual(e['copias'], 7)
        # Las 5 más nuevas, de la más nueva a la más vieja
        self.assertEqual([c['fecha'] for c in e['ultimas']],
                         ['07/12/2026', '06/12/2026', '05/12/2026', '04/12/2026', '03/12/2026'])
        self.assertEqual(e['ultimas'][0]['tamano'], '1,0 MB')

    def test_si_falla_no_deja_archivo_y_lo_registra(self):
        from pathlib import Path
        from ctacte.models import EstadoTarea

        def falla(comando, stdout=None, **kw):
            stdout.write(b"a medias")
            return SimpleNamespace(returncode=1, stderr=b"se corto")
        self.assertIsNone(self.correr(falla))
        self.assertEqual(list(Path(self.carpeta).iterdir()), [])
        estado = EstadoTarea.objects.get(clave='backup')
        self.assertFalse(estado.ok)
        self.assertIn('se corto', estado.detalle)

    def test_desactivado_con_carpeta_vacia(self):
        self.assertIsNone(self.correr(self.falso_ok, BACKUP_DIR=''))
        self.assertEqual(self.llamadas, [])

    def test_descarga_manual_solo_admin(self):
        from unittest import mock
        from usuarios import backup
        from .views import generar_backup, backup_estado
        fabrica = APIRequestFactory()
        with mock.patch.object(backup.subprocess, 'run', side_effect=self.falso_ok):
            request = fabrica.get('/usuarios/api/backup/')
            force_authenticate(request, user=ADMIN)
            with mock.patch('usuarios.views.registrar'):
                r = generar_backup(request)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(b''.join(r.streaming_content), b"-- volcado de prueba\n")
            self.assertIn('attachment', r['Content-Disposition'])
            for usuario in (SECRETARIA, COORDINADOR):
                request = fabrica.get('/usuarios/api/backup/')
                force_authenticate(request, user=usuario)
                self.assertEqual(generar_backup(request).status_code, 403)
        with mock.patch.object(backup.subprocess, 'run', side_effect=FileNotFoundError()):
            request = fabrica.get('/usuarios/api/backup/')
            force_authenticate(request, user=ADMIN)
            r = generar_backup(request)
            self.assertEqual(r.status_code, 500)
            self.assertIn('MYSQLDUMP_PATH', r.data['error'])
        request = fabrica.get('/usuarios/api/backup/estado/')
        force_authenticate(request, user=ADMIN)
        r = backup_estado(request)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['activo'])   # en los tests BACKUP_DIR está vacío


# =====================================================
# ADM-04: la sesión va en cookies HttpOnly, no al alcance de los scripts
# =====================================================
class DireccionesConfigurablesTests(SimpleTestCase):
    """NUC-11: las direcciones salen de la configuración, no del código."""

    def test_rutas_viejas_redirigen_al_frontend_configurado(self):
        with self.settings(FRONTEND_URL='https://sigeco.instituto.edu.ar'):
            r = self.client.get('/usuarios/')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r['Location'], 'https://sigeco.instituto.edu.ar/')


class SesionEnCookiesTests(BaseUsuarios):

    def setUp(self):
        super().setUp()
        self.crear('ana', make_password('clave-segura'), rol='ADMIN')
        self.crear('leo', make_password('clave-segura'), rol='COORDINADOR')

    def login(self, username='ana'):
        return self.client.post('/usuarios/api/login/',
                                data=json.dumps({"username": username, "password": "clave-segura"}),
                                content_type='application/json')

    def test_login_pone_cookies_httponly_y_no_devuelve_tokens(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertNotIn('access', datos)
        self.assertNotIn('refresh', datos)
        self.assertEqual(datos['rol'], 'ADMIN')
        acceso, refresh = r.cookies['sigeco_access'], r.cookies['sigeco_refresh']
        for cookie in (acceso, refresh):
            self.assertTrue(cookie['httponly'])
            self.assertEqual(cookie['samesite'], 'Lax')
        self.assertEqual(acceso['path'], '/')
        # El refresh solo viaja a la ruta de renovar
        self.assertEqual(refresh['path'], '/api/token/')
        self.assertEqual(acceso['max-age'], 8 * 3600)

    def test_login_fallido_no_pone_cookies(self):
        r = self.client.post('/usuarios/api/login/',
                             data=json.dumps({"username": "ana", "password": "mala"}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('sigeco_access', r.cookies)

    def test_la_cookie_alcanza_para_usar_la_api(self):
        self.login()
        self.assertEqual(self.client.get('/usuarios/api/mi-cuenta/').status_code, 200)
        self.assertEqual(self.client.get('/usuarios/api/usuarios/').status_code, 200)

    def test_la_cookie_respeta_el_rol(self):
        self.login('leo')
        self.assertEqual(self.client.get('/ctacte/metodos-pagos/').status_code, 403)
        self.assertEqual(self.client.get('/usuarios/api/usuarios/').status_code, 403)
        self.assertEqual(self.client.get('/api/estados/').status_code, 200)

    def test_cookie_invalida_es_sin_sesion(self):
        self.client.cookies['sigeco_access'] = 'inventada'
        self.assertEqual(self.client.get('/usuarios/api/mi-cuenta/').status_code, 401)
        # Una ruta pública sigue andando con una cookie vieja o rota
        # ("olvidé mi contraseña" sin datos responde 400, no 401)
        r = self.client.post('/usuarios/api/password/olvide/', data='{}', content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_renovar_con_la_cookie(self):
        self.login()
        viejo = self.client.cookies['sigeco_refresh'].value
        r = self.client.post('/api/token/refresh/')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('access', r.json())
        self.assertTrue(r.cookies['sigeco_access']['httponly'])
        # Rota el refresh
        self.assertNotEqual(r.cookies['sigeco_refresh'].value, viejo)
        self.assertEqual(self.client.get('/usuarios/api/mi-cuenta/').status_code, 200)

    def test_renovar_muchas_veces_desde_la_misma_red_no_se_bloquea(self):
        # NUC-17: renovar es un pedido sin sesión; con el tope de 20 por hora
        # por IP, una oficina entera detrás de una sola IP quedaba afuera.
        self.login()
        for i in range(40):
            r = self.client.post('/api/token/refresh/')
            self.assertEqual(r.status_code, 200, f"pedido {i + 1}")

    def test_renovar_sin_cookie_401(self):
        self.assertEqual(self.client.post('/api/token/refresh/').status_code, 401)

    def test_renovar_con_cookie_rota_401_y_la_borra(self):
        self.client.cookies['sigeco_refresh'] = 'rota'
        r = self.client.post('/api/token/refresh/')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.cookies['sigeco_refresh'].value, '')

    def test_renovar_despues_de_forzar_cierre_401(self):
        self.login()
        u = Usuario.objects.get(username='ana')
        u.sesion_version += 1
        u.save()
        self.assertEqual(self.client.post('/api/token/refresh/').status_code, 401)
        self.assertEqual(self.client.get('/usuarios/api/mi-cuenta/').status_code, 401)

    def test_logout_borra_las_cookies(self):
        self.login()
        r = self.client.post('/usuarios/api/logout/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.cookies['sigeco_access'].value, '')
        self.assertEqual(r.cookies['sigeco_refresh'].value, '')
        self.assertEqual(r.cookies['sigeco_refresh']['path'], '/api/token/')
        self.assertEqual(self.client.get('/usuarios/api/mi-cuenta/').status_code, 401)

    def test_logout_sin_sesion_tambien_responde(self):
        self.assertEqual(self.client.post('/usuarios/api/logout/').status_code, 200)
        self.assertEqual(self.client.get('/usuarios/api/logout/').status_code, 405)

    def test_el_header_sigue_andando(self):
        token = self.login().cookies['sigeco_access'].value
        self.client.cookies.clear()
        r = self.client.get('/usuarios/api/mi-cuenta/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(r.status_code, 200)


# =====================================================
# ERR-029, 030 y 031 (hallazgos de la revisión de Administración)
# =====================================================
class HallazgosAdministracionTests(BaseUsuarios):

    def login(self, username, password, **extra):
        return self.client.post('/usuarios/api/login/',
                                data=json.dumps({"username": username, "password": password}),
                                content_type='application/json', **extra)

    # ADM-07: 20 intentos fallidos por dirección y 5 por usuario
    def test_x_forwarded_for_no_esquiva_el_limite_de_intentos(self):
        self.crear('ana', make_password('clave-segura'))
        for i in range(20):
            self.assertEqual(self.login(f'nadie{i}', 'mala', HTTP_X_FORWARDED_FOR=f'10.0.0.{i}').status_code, 401)
        r = self.login('ana', 'clave-segura', HTTP_X_FORWARDED_FOR='10.0.0.99')
        self.assertEqual(r.status_code, 429)

    def test_detras_de_proxy_vale_el_ultimo_salto(self):
        from django.test import override_settings
        self.crear('ana', make_password('clave-segura'))
        with override_settings(DETRAS_DE_PROXY=True):
            for i in range(20):
                self.login(f'nadie{i}', 'mala', HTTP_X_FORWARDED_FOR='1.1.1.1, 10.0.0.1')
            self.assertEqual(self.login('ana', 'clave-segura', HTTP_X_FORWARDED_FOR='9.9.9.9, 10.0.0.1').status_code, 429)
            # otra dirección real (último salto distinto): no está bloqueada por IP
            self.assertEqual(self.login('ana', 'clave-segura', HTTP_X_FORWARDED_FOR='1.1.1.1, 10.0.0.50').status_code, 200)

    def test_limite_por_usuario_aunque_cambie_la_direccion(self):
        from django.test import override_settings
        self.crear('ana', make_password('clave-segura'))
        with override_settings(DETRAS_DE_PROXY=True):
            for i in range(5):
                self.login('ana', 'mala', HTTP_X_FORWARDED_FOR=f'10.0.1.{i}')
            r = self.login('ana', 'clave-segura', HTTP_X_FORWARDED_FOR='10.0.1.200')
        self.assertEqual(r.status_code, 429)
        self.assertIn('este usuario', r.json()['error'])

    def test_un_error_de_otra_persona_no_bloquea_a_la_oficina(self):
        self.crear('ana', make_password('clave-segura'))
        for _ in range(5):
            self.login('beto', 'mala')          # misma dirección, otro usuario
        self.assertEqual(self.login('ana', 'clave-segura').status_code, 200)

    def test_cambiar_contrasena_avisa_si_el_correo_fallo(self):
        from unittest import mock
        from .views import password_solicitar_cambio
        u = self.crear('sol', make_password('vieja-clave'), email='sol@test.com')
        for resultado, codigo in (((False, 'SMTP caído'), 502), ((True, None), 200)):
            with self.subTest(resultado=resultado), mock.patch('usuarios.views.enviar_correo', return_value=resultado):
                request = APIRequestFactory().post('/usuarios/api/password/solicitar-cambio/')
                force_authenticate(request, user=u)
                r = password_solicitar_cambio(request)
                self.assertEqual(r.status_code, codigo)
                self.assertIn('error' if codigo == 502 else 'mensaje', r.data)

    def test_corregir_solo_mayusculas_del_email_y_del_usuario(self):
        u = self.crear('sol', make_password('vieja-clave'), email='Sol.Caja@Test.com')
        self.crear('otro', make_password('vieja-clave'), email='otro@test.com')
        r = self.api(UsuarioAPIDetail, 'put', {"email": "sol.caja@test.com", "username": "SOL"}, pk=u.pk)
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertEqual((u.email, u.username), ('sol.caja@test.com', 'sol'))
        # Pero sigue sin dejar repetir el de otro usuario
        r = self.api(UsuarioAPIDetail, 'put', {"email": "OTRO@test.com"}, pk=u.pk)
        self.assertEqual(r.status_code, 400)


# =====================================================
# Sesión 68: ADM-10, 11, 20, 21, 22, 23 (usuarios activos, ingresos, Mi cuenta)
# =====================================================
OTRO_ADMIN = SimpleNamespace(id=999, pk=999, nombre='Otra', apellido='Admin', username='otra', rol='ADMIN',
                             is_authenticated=True)


class UsuariosActivosTests(BaseUsuarios):

    def login(self, username, password):
        return self.client.post('/usuarios/api/login/',
                                data=json.dumps({"username": username, "password": password}),
                                content_type='application/json')

    def test_desactivar_no_borra_y_no_deja_entrar(self):
        u = self.crear('sol', make_password('clave-segura'))
        r = self.api(UsuarioAPIDetail, 'delete', usuario=OTRO_ADMIN, pk=u.pk)
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertFalse(u.activo)
        self.assertTrue(RegistroAuditoria.objects.filter(accion='BAJA', entidad='usuario', entidad_id=u.pk).exists())
        r = self.login('sol', 'clave-segura')
        self.assertEqual(r.status_code, 403)
        self.assertIn('desactivado', r.json()['error'])
        # Con la contraseña mal no se dice que está desactivado
        self.assertEqual(self.login('sol', 'mala-clave').status_code, 401)

    def test_reactivar_con_put(self):
        u = self.crear('sol', make_password('clave-segura'), activo=False)
        r = self.api(UsuarioAPIDetail, 'put', {"activo": True}, usuario=OTRO_ADMIN, pk=u.pk)
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertTrue(u.activo)
        self.assertEqual(self.login('sol', 'clave-segura').status_code, 200)
        self.assertIn('activo: no → sí', RegistroAuditoria.objects.get(accion='MODIFICACION').descripcion)

    def test_la_sesion_de_un_desactivado_deja_de_valer(self):
        u = self.crear('sol', make_password('clave-segura'))
        token = self.login('sol', 'clave-segura').cookies['sigeco_access'].value
        Usuario.objects.filter(pk=u.pk).update(activo=False)
        self.client.cookies.clear()
        r = self.client.get('/usuarios/api/mi-cuenta/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(r.status_code, 401)

    def test_admin_se_desactiva_solo_si_queda_otro(self):
        a1 = self.crear('ana', make_password('clave-segura'), rol='ADMIN')
        a2 = self.crear('beto', make_password('clave-segura'), rol='ADMIN')
        r = self.api(UsuarioAPIDetail, 'delete', usuario=OTRO_ADMIN, pk=a1.pk)
        self.assertEqual(r.status_code, 200)
        r = self.api(UsuarioAPIDetail, 'delete', usuario=OTRO_ADMIN, pk=a2.pk)
        self.assertEqual(r.status_code, 400)
        self.assertIn('único administrador activo', r.data['error'])
        # Tampoco se le puede sacar el rol
        r = self.api(UsuarioAPIDetail, 'put', {"rol": "SECRETARIA"}, usuario=OTRO_ADMIN, pk=a2.pk)
        self.assertEqual(r.status_code, 400)

    def test_nadie_se_desactiva_ni_se_cambia_el_rol_ni_se_cierra_la_sesion_a_si_mismo(self):
        a1 = self.crear('ana', make_password('clave-segura'), rol='ADMIN')
        self.crear('beto', make_password('clave-segura'), rol='ADMIN')
        yo = SimpleNamespace(id=a1.id, pk=a1.pk, nombre='Ana', apellido='X', username='ana', rol='ADMIN',
                             is_authenticated=True)
        self.assertEqual(self.api(UsuarioAPIDetail, 'delete', usuario=yo, pk=a1.pk).status_code, 400)
        self.assertEqual(self.api(UsuarioAPIDetail, 'put', {"rol": "SECRETARIA"}, usuario=yo, pk=a1.pk).status_code, 400)
        self.assertEqual(self.api(UsuarioAPIDetail, 'post', usuario=yo, pk=a1.pk).status_code, 400)
        # Sus otros datos sí
        self.assertEqual(self.api(UsuarioAPIDetail, 'put', {"nombre": "Anita"}, usuario=yo, pk=a1.pk).status_code, 200)

    def test_el_listado_trae_activo_y_ultimo_ingreso(self):
        self.crear('sol', make_password('clave-segura'))
        self.login('sol', 'clave-segura')
        fila = self.api(UsuarioAPIList, usuario=OTRO_ADMIN).data[0]
        self.assertTrue(fila['activo'])
        self.assertIsNotNone(fila['ultimo_ingreso'])

    def test_los_ingresos_quedan_en_la_auditoria(self):
        self.crear('sol', make_password('clave-segura'))
        self.login('sol', 'clave-segura')
        self.login('sol', 'mala-clave')
        self.login('nadie', 'mala-clave')
        acciones = list(RegistroAuditoria.objects.order_by('id').values_list('accion', 'descripcion'))
        self.assertEqual([a for a, _ in acciones], ['INGRESO', 'INGRESO_FALLIDO', 'INGRESO_FALLIDO'])
        self.assertIn('contraseña incorrecta', acciones[1][1])
        self.assertIn("'nadie'", acciones[2][1])

    def test_la_modificacion_dice_que_cambio(self):
        u = self.crear('sol', make_password('clave-segura'))
        self.api(UsuarioAPIDetail, 'put', {"rol": "COORDINADOR"}, usuario=OTRO_ADMIN, pk=u.pk)
        texto = RegistroAuditoria.objects.get(accion='MODIFICACION').descripcion
        self.assertIn('rol: SECRETARIA → COORDINADOR', texto)


class MiCuentaTests(BaseUsuarios):

    def entrar(self, username='sol', password='clave-segura'):
        return self.client.post('/usuarios/api/login/',
                                data=json.dumps({"username": username, "password": password}),
                                content_type='application/json')

    def test_editar_mis_datos(self):
        self.crear('sol', make_password('clave-segura'), email='sol@test.com')
        self.crear('otro', make_password('clave-segura'), email='otro@test.com')
        self.entrar()
        r = self.client.put('/usuarios/api/mi-cuenta/', data=json.dumps(
            {"nombre": "Sol", "apellido": "Caja", "email": "OTRO@test.com"}), content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('email', r.json()['errores'])
        r = self.client.put('/usuarios/api/mi-cuenta/', data=json.dumps(
            {"nombre": "Sol", "apellido": "Caja", "email": "sol.nueva@test.com", "rol": "ADMIN"}),
            content_type='application/json')
        self.assertEqual(r.status_code, 200)
        u = Usuario.objects.get(username='sol')
        self.assertEqual((u.nombre, u.apellido, u.email, u.rol), ('Sol', 'Caja', 'sol.nueva@test.com', 'SECRETARIA'))

    def test_cambiar_mi_contrasena(self):
        self.crear('sol', make_password('clave-segura'))
        self.entrar()
        url = '/usuarios/api/mi-cuenta/contrasena/'
        r = self.client.post(url, data=json.dumps({"actual": "mala", "nueva": "otra-clave-1"}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('actual', r.json()['errores'])
        r = self.client.post(url, data=json.dumps({"actual": "clave-segura", "nueva": "corta"}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post(url, data=json.dumps({"actual": "clave-segura", "nueva": "otra-clave-1"}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        # Sigue con sesión en este navegador (cookies nuevas) y la nueva sirve para entrar
        self.assertEqual(self.client.get('/usuarios/api/mi-cuenta/').status_code, 200)
        self.client.cookies.clear()
        self.assertEqual(self.entrar(password='otra-clave-1').status_code, 200)
        self.assertEqual(self.entrar(password='clave-segura').status_code, 401)


class CacheEnArchivosTests(TestCase):
    """La caché en archivos no puede tirar un 500 si otro pedido la tiene ocupada (Windows)."""

    def test_archivo_ocupado_no_rompe(self):
        import tempfile
        from unittest import mock
        from django.core.cache.backends.filebased import FileBasedCache
        from backend.cache_archivos import CacheEnArchivos
        with tempfile.TemporaryDirectory() as carpeta:
            c = CacheEnArchivos(carpeta, {})
            c.set('k', 5)
            self.assertEqual(c.get('k'), 5)
            with mock.patch.object(FileBasedCache, 'get', side_effect=PermissionError), \
                 mock.patch.object(FileBasedCache, 'set', side_effect=PermissionError), \
                 mock.patch('backend.cache_archivos.time.sleep'):
                self.assertEqual(c.get('k', 0), 0)      # como si no estuviera
                c.set('k', 6)                           # no guarda, pero no falla


class CrearAdminTests(BaseUsuarios):
    """Comando `crear_admin`: primer Administrador de una instalación nueva."""

    def correr(self, *args, password='clave-segura-1'):
        from io import StringIO
        from unittest import mock
        from django.core.management import call_command
        salida = StringIO()
        with mock.patch.dict('os.environ', {'SIGECO_ADMIN_PASSWORD': password}):
            call_command('crear_admin', '--no-input', *args, stdout=salida)
        return salida.getvalue()

    def test_crea_admin_con_contrasena_cifrada_y_auditoria(self):
        salida = self.correr('--username', 'Ana', '--nombre', 'Ana', '--apellido', 'Pérez',
                             '--email', 'ana@instituto.edu.ar')
        u = Usuario.objects.get(username='ana')
        self.assertEqual(u.rol, 'ADMIN')
        self.assertTrue(u.activo)
        self.assertTrue(check_password('clave-segura-1', u.password_hash))
        self.assertIn("'ana'", salida)
        self.assertTrue(RegistroAuditoria.objects.filter(
            accion='ALTA', entidad='usuario', entidad_id=u.id).exists())

    def test_correo_opcional(self):
        self.correr('--username', 'admin', '--nombre', 'A', '--apellido', 'B')
        self.assertIsNone(Usuario.objects.get(username='admin').email)

    def test_rechaza_usuario_o_correo_repetido(self):
        from django.core.management.base import CommandError
        self.crear('admin', make_password('x'), email='a@b.com')
        with self.assertRaisesMessage(CommandError, 'Ya existe el usuario'):
            self.correr('--username', 'ADMIN', '--nombre', 'A', '--apellido', 'B')
        with self.assertRaisesMessage(CommandError, 'correo'):
            self.correr('--username', 'otro', '--nombre', 'A', '--apellido', 'B', '--email', 'A@b.com')
        self.assertEqual(Usuario.objects.count(), 1)

    def test_contrasena_corta_o_faltante_no_crea_nada(self):
        from django.core.management.base import CommandError
        with self.assertRaisesMessage(CommandError, 'al menos 8'):
            self.correr('--username', 'admin', '--nombre', 'A', '--apellido', 'B', password='corta')
        with self.assertRaisesMessage(CommandError, 'Falta --apellido'):
            self.correr('--username', 'admin', '--nombre', 'A')
        self.assertFalse(Usuario.objects.exists())
