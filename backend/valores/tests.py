"""
Tests de Valores y conceptos de precio.

Correr desde backend/ con la configuración de tests (base SQLite en memoria):

    ..\\venv\\Scripts\\python manage.py test valores.tests --settings=backend.settings_test
"""
from auditoria.models import RegistroAuditoria
from ctacte.models import PagoDetalle
from ctacte.tests import ADMIN, SECRETARIA, BaseCobros
from carreras.tests import COORDINADOR, llamar
from .models import Concepto, Valor
from .views import ConceptoDetail, ConceptoListCreate

NO_ADMIN = (SECRETARIA, COORDINADOR)


# =====================================================
# CAR-02: /api/concepto/ — leer cualquiera, escribir solo ADMIN, con auditoría
# =====================================================
class ConceptosPermisosTests(BaseCobros):
    """Reusa los catálogos de Cobros: Cuota, Recargo e Inscripción tienen precios; 'Otro' (3) no."""

    def test_leer_todos_los_roles(self):
        for usuario in (ADMIN,) + NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(ConceptoListCreate, '/api/concepto/', usuario=usuario)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(len(r.data), 4)
                r = llamar(ConceptoDetail, '/api/concepto/3/', usuario=usuario, pk=3)
                self.assertEqual(r.status_code, 200)

    def test_crear_sin_ser_admin_rechazado(self):
        for usuario in NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(ConceptoListCreate, '/api/concepto/', 'post', {"descripcion": "Matrícula"},
                           usuario=usuario)
                self.assertEqual(r.status_code, 403)
        self.assertFalse(Concepto.objects.filter(descripcion='Matrícula').exists())

    def test_crear_admin_queda_en_auditoria(self):
        r = llamar(ConceptoListCreate, '/api/concepto/', 'post', {"descripcion": "Matrícula"})
        self.assertEqual(r.status_code, 201)
        concepto = Concepto.objects.get(descripcion='Matrícula')
        reg = RegistroAuditoria.objects.get(entidad='concepto')
        self.assertEqual((reg.accion, reg.entidad_id), ('ALTA', concepto.pk))

    def test_cambiar_sin_ser_admin_rechazado(self):
        for usuario in NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(ConceptoDetail, '/api/concepto/3/', 'put', {"descripcion": "Cambiado"},
                           usuario=usuario, pk=3)
                self.assertEqual(r.status_code, 403)
        self.assertEqual(Concepto.objects.get(pk=3).descripcion, 'Otro')

    def test_cambiar_admin_queda_en_auditoria(self):
        r = llamar(ConceptoDetail, '/api/concepto/3/', 'put', {"descripcion": "Cambiado"}, pk=3)
        self.assertEqual(r.status_code, 200)
        reg = RegistroAuditoria.objects.get(entidad='concepto')
        self.assertEqual(reg.accion, 'MODIFICACION')
        self.assertIn('Otro -> Cambiado', reg.descripcion)

    def test_borrar_sin_ser_admin_rechazado(self):
        for usuario in NO_ADMIN:
            with self.subTest(rol=usuario.rol):
                r = llamar(ConceptoDetail, '/api/concepto/3/', 'delete', usuario=usuario, pk=3)
                self.assertEqual(r.status_code, 403)
        self.assertTrue(Concepto.objects.filter(pk=3).exists())

    def test_borrar_admin_sin_uso_queda_en_auditoria(self):
        r = llamar(ConceptoDetail, '/api/concepto/3/', 'delete', pk=3)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Concepto.objects.filter(pk=3).exists())
        reg = RegistroAuditoria.objects.get(entidad='concepto')
        self.assertEqual((reg.accion, reg.entidad_id), ('BAJA', 3))

    def test_borrar_con_precios_rechazado_aunque_sea_admin(self):
        # Antes arrastraba en cascada los precios de todas las carreras
        cuota = Concepto.objects.get(descripcion='Cuota')
        precios = Valor.objects.filter(id_concepto=cuota).count()
        self.assertGreater(precios, 0)
        r = llamar(ConceptoDetail, f'/api/concepto/{cuota.pk}/', 'delete', pk=cuota.pk)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Valor.objects.filter(id_concepto=cuota).count(), precios)
        self.assertFalse(RegistroAuditoria.objects.filter(entidad='concepto').exists())

    def test_borrar_con_cobros_rechazado_aunque_sea_admin(self):
        # Un concepto sin precios pero usado en un cobro (antes: error 500)
        pago, _ = self.pagar(13)   # la inscripción va primero
        otro = Concepto.objects.get(pk=3)
        detalle = PagoDetalle.todos.filter(pago_id=pago.pk).first()
        detalle.pk = None
        detalle.id_concepto = otro
        detalle.save()
        r = llamar(ConceptoDetail, '/api/concepto/3/', 'delete', pk=3)
        self.assertEqual(r.status_code, 400)
        self.assertTrue(Concepto.objects.filter(pk=3).exists())
