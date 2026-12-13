"""Logo del instituto (ADM-27)."""
from types import SimpleNamespace

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from .models import ConfigInstituto
from .views import LogoAPI, ConfigAPI

ADMIN = SimpleNamespace(id=1, pk=1, rol='ADMIN', username='admin', nombre='A', apellido='B',
                        is_authenticated=True, is_active=True)
SECRETARIA = SimpleNamespace(id=2, pk=2, rol='SECRETARIA', username='sec', nombre='S', apellido='C',
                             is_authenticated=True, is_active=True)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


class LogoTests(TestCase):

    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:
            editor.create_model(ConfigInstituto)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        with connection.schema_editor() as editor:
            editor.delete_model(ConfigInstituto)

    def pedir(self, metodo, usuario=None, archivo=None, vista=LogoAPI, ruta='/config/logo/'):
        fabrica = APIRequestFactory()
        if metodo == 'post':
            request = fabrica.post(ruta, {'logo': archivo} if archivo else {}, format='multipart')
        else:
            request = getattr(fabrica, metodo)(ruta)
        if usuario:
            force_authenticate(request, user=usuario)
        return vista.as_view()(request)

    def test_subir_ver_y_quitar(self):
        self.assertEqual(self.pedir('get').status_code, 404)
        r = self.pedir('post', ADMIN, SimpleUploadedFile('logo.png', PNG, 'image/png'))
        self.assertEqual(r.status_code, 200)
        r = self.pedir('get')
        self.assertEqual((r.status_code, r['Content-Type'], r.content), (200, 'image/png', PNG))
        self.assertIsNotNone(self.pedir('get', vista=ConfigAPI, ruta='/config/api/').data['logo_version'])
        self.assertEqual(self.pedir('delete', ADMIN).status_code, 200)
        self.assertEqual(self.pedir('get').status_code, 404)
        self.assertIsNone(self.pedir('get', vista=ConfigAPI, ruta='/config/api/').data['logo_version'])

    def test_solo_png_o_jpg_y_solo_admin(self):
        svg = SimpleUploadedFile('logo.png', b'<svg onload="alert(1)"></svg>', 'image/png')
        self.assertEqual(self.pedir('post', ADMIN, svg).status_code, 400)
        grande = SimpleUploadedFile('logo.png', PNG + b"\x00" * 400 * 1024, 'image/png')
        self.assertEqual(self.pedir('post', ADMIN, grande).status_code, 400)
        r = self.pedir('post', SECRETARIA, SimpleUploadedFile('logo.png', PNG, 'image/png'))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.pedir('delete').status_code, 401)
