"""
Tests de Alumnos (NUC-20).

    ..\\venv\\Scripts\\python manage.py test alumnos --settings=backend.settings_test
"""
from types import SimpleNamespace

from rest_framework.test import APIRequestFactory, force_authenticate

from django.test import TestCase

from auditoria.models import RegistroAuditoria
from carreras.models import Carrera, CarreraCursada, Estado

from .models import Alumno
from .views import AlumnoDetail, AlumnoListCreate

ADMIN = SimpleNamespace(id=1, pk=1, nombre='Ana', apellido='Admin', username='admin', rol='ADMIN',
                        is_authenticated=True)
COORDINADOR = SimpleNamespace(id=3, pk=3, nombre='Coco', apellido='Coord', username='coco',
                              rol='COORDINADOR', is_authenticated=True)

ACTIVO, INACTIVO, ELIMINADO, FINALIZADO, INGRESANTE = 1, 2, 3, 4, 5   # catálogo real


class BaseAlumnos(TestCase):

    @classmethod
    def setUpTestData(cls):
        for pk, desc in ((ACTIVO, 'Activo'), (INACTIVO, 'Inactivo'), (ELIMINADO, 'Eliminado'),
                         (FINALIZADO, 'Finalizado'), (INGRESANTE, 'Ingresante')):
            Estado.objects.create(id_estado=pk, descripcion=desc)
        cls.ing = Carrera.objects.create(descripcion='Ingeniería', id_estado_id=ACTIVO)
        cls.der = Carrera.objects.create(descripcion='Derecho', id_estado_id=ACTIVO)
        cls.cerrada = Carrera.objects.create(descripcion='Cerrada', id_estado_id=INACTIVO)

        # Ana: activa en Ingeniería, de baja en Derecho
        cls.ana = Alumno.objects.create(nombre='Ana', apellido='Pérez', dni=30000001, email='ana@test.com')
        CarreraCursada.objects.create(alumno=cls.ana, carrera=cls.ing, id_estado_id=ACTIVO, anio_ingreso=2024)
        CarreraCursada.objects.create(alumno=cls.ana, carrera=cls.der, id_estado_id=INACTIVO, anio_ingreso=2022)
        # Beto: solo de baja en Ingeniería
        cls.beto = Alumno.objects.create(nombre='Beto', apellido='Gómez', dni=30000002)
        CarreraCursada.objects.create(alumno=cls.beto, carrera=cls.ing, id_estado_id=INACTIVO, anio_ingreso=2023)

    def api(self, vista, metodo='get', datos=None, usuario=ADMIN, pk=None):
        ruta = '/api/alumnos/' + (f'{pk}/' if pk else '')
        fabrica = APIRequestFactory()
        if metodo == 'get':
            request = fabrica.get(ruta, datos or {})
        else:
            request = getattr(fabrica, metodo)(ruta, datos or {}, format='json')
        force_authenticate(request, user=usuario)
        return vista.as_view()(request, **({'pk': pk} if pk else {}))

    def ids(self, respuesta):
        return [a['id_alumno'] for a in respuesta.data]


class ListadoTests(BaseAlumnos):

    def test_por_defecto_solo_activos(self):
        self.assertEqual(self.ids(self.api(AlumnoListCreate)), [self.ana.pk])

    def test_todos_con_estado_all(self):
        r = self.api(AlumnoListCreate, datos={'estado': 'all'})
        self.assertEqual(sorted(self.ids(r)), sorted([self.ana.pk, self.beto.pk]))

    def test_estado_y_carrera_se_aplican_a_la_misma_cursada(self):
        # Ana está activa en Ingeniería pero de baja en Derecho: no es "activa en Derecho"
        r = self.api(AlumnoListCreate, datos={'estado': ACTIVO, 'carrera': self.der.pk})
        self.assertEqual(self.ids(r), [])
        r = self.api(AlumnoListCreate, datos={'estado': INACTIVO, 'carrera': self.der.pk})
        self.assertEqual(self.ids(r), [self.ana.pk])

    # ALU-02: paginado y orden en el servidor
    def pagina(self, **params):
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'por_pagina': 1, **params})
        self.assertEqual(r.status_code, 200)
        return r.data['total'], [a['id_alumno'] for a in r.data['resultados']]

    def test_paginado_en_el_servidor(self):
        self.assertEqual(self.pagina(), (2, [self.beto.pk]))           # Gómez antes que Pérez
        self.assertEqual(self.pagina(desde=1), (2, [self.ana.pk]))
        self.assertEqual(self.pagina(desde='x', por_pagina='y')[0], 2)  # parámetros raros: no 500

    def test_orden_por_columnas(self):
        self.assertEqual(self.pagina(orden='estado')[1], [self.ana.pk])              # activos primero
        self.assertEqual(self.pagina(orden='estado', dir='desc')[1], [self.beto.pk])
        self.assertEqual(self.pagina(orden='ingreso')[1], [self.beto.pk])             # 2023 < 2024
        self.assertEqual(self.pagina(orden='nombre', dir='desc')[1], [self.ana.pk])
        self.assertEqual(self.pagina(orden='carrera')[1], [self.ana.pk])              # Derecho < Ingeniería
        self.assertEqual(self.pagina(orden='deuda')[0], 2)

    def test_sin_por_pagina_sigue_siendo_lista(self):
        self.assertIsInstance(self.api(AlumnoListCreate, datos={'estado': 'all'}).data, list)

    def test_busqueda_por_nombre_apellido_o_dni_sin_repetidos(self):
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'search': 'pér'})
        self.assertEqual(self.ids(r), [self.ana.pk])
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'search': '30000002'})
        self.assertEqual(self.ids(r), [self.beto.pk])

    def test_busqueda_tambien_por_correo_y_legajo(self):
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'search': 'ana@test'})
        self.assertEqual(self.ids(r), [self.ana.pk])
        Alumno.objects.filter(pk=self.beto.pk).update(legajo='L-778')
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'search': 'l-778'})
        self.assertEqual(self.ids(r), [self.beto.pk])

    def test_deuda_vencida_solo_si_se_pide_y_el_rol_tiene_cobros(self):
        from datetime import date
        from ctacte.models import Cuota, EstadoCuota, MesPago as Mes
        from ctacte.constantes import ESTADO_PENDIENTE, ESTADO_VENCIDA, ESTADO_PARCIAL
        for pk in (ESTADO_PENDIENTE, ESTADO_VENCIDA, ESTADO_PARCIAL):
            EstadoCuota.objects.get_or_create(pk=pk, defaults={'descripcion': str(pk)})
        for m in (3, 4):
            Mes.objects.get_or_create(pk=m, defaults={'descripcion': str(m)})
        anio = date.today().year - 1
        Cuota.objects.create(alumno=self.ana, carrera=self.ing, mes_id=3, anio=anio,
                             importe=1000, importe_pagado=400, estado_id=ESTADO_PARCIAL)
        Cuota.objects.create(alumno=self.ana, carrera=self.ing, mes_id=4, anio=anio,
                             importe=1000, importe_pagado=0, estado_id=ESTADO_VENCIDA)
        # Una cuota del año que viene no está vencida
        Cuota.objects.create(alumno=self.ana, carrera=self.ing, mes_id=3, anio=anio + 2,
                             importe=1000, importe_pagado=0, estado_id=ESTADO_PENDIENTE)

        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'con_deuda': '1'})
        por_id = {a['id_alumno']: a for a in r.data}
        self.assertEqual(por_id[self.ana.pk]['deuda_vencida'], '1600.00')
        self.assertEqual(por_id[self.ana.pk]['cuotas_vencidas'], 2)
        self.assertEqual(por_id[self.beto.pk]['deuda_vencida'], '0.00')
        # Sin pedirla, o para un rol sin Cobros, no viaja
        r = self.api(AlumnoListCreate, datos={'estado': 'all'})
        self.assertNotIn('deuda_vencida', r.data[0])
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'con_deuda': '1'}, usuario=COORDINADOR)
        self.assertNotIn('deuda_vencida', r.data[0])

    def test_alta_sin_legajo_lo_arma_con_inicial_y_dni(self):
        # ALU-29: el formulario lo propone; el servidor lo completa si llega vacío
        r = self.api(AlumnoListCreate, 'post', {'nombre': 'Ciro', 'apellido': 'díaz', 'dni': 30000009})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Alumno.objects.get(dni=30000009).legajo, 'D-30000009')
        # Si ese legajo ya lo tiene otro (cargado a mano), queda vacío en vez de chocar
        Alumno.objects.filter(pk=self.beto.pk).update(legajo='E-30000010')
        r = self.api(AlumnoListCreate, 'post', {'nombre': 'Eva', 'apellido': 'E', 'dni': 30000010})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIsNone(Alumno.objects.get(dni=30000010).legajo)
        # Con legajo propio, se respeta
        self.api(AlumnoListCreate, 'post', {'nombre': 'Fede', 'apellido': 'Funes', 'dni': 30000011, 'legajo': 'X-1'})
        self.assertEqual(Alumno.objects.get(dni=30000011).legajo, 'X-1')

    def test_limite_para_el_buscador_de_la_barra(self):
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'limite': '1'})
        self.assertEqual(len(r.data), 1)
        r = self.api(AlumnoListCreate, datos={'estado': 'all', 'limite': 'x'})
        self.assertEqual(len(r.data), 2)

    def test_trae_todas_las_carreras_del_alumno(self):
        r = self.api(AlumnoDetail, pk=self.ana.pk)
        carreras = {c['descripcion']: c['activa'] for c in r.data['carreras']}
        self.assertEqual(carreras, {'Ingeniería': True, 'Derecho': False})


class AltaTests(BaseAlumnos):

    def test_alta_con_carrera_crea_la_cursada_y_queda_auditada(self):
        r = self.api(AlumnoListCreate, 'post', {'nombre': 'Caro', 'apellido': 'Díaz', 'dni': 30000003,
                                                'id_carrera': self.ing.pk, 'anio_ingreso': 2026})
        self.assertEqual(r.status_code, 201, r.data)
        cc = CarreraCursada.objects.get(alumno_id=r.data['id_alumno'])
        self.assertEqual((cc.carrera_id, cc.id_estado_id, cc.anio_ingreso), (self.ing.pk, ACTIVO, 2026))
        self.assertTrue(RegistroAuditoria.objects.filter(accion='ALTA', entidad_id=r.data['id_alumno']).exists())

    def test_dni_o_email_repetido(self):
        r = self.api(AlumnoListCreate, 'post', {'nombre': 'X', 'apellido': 'Y', 'dni': 30000001})
        self.assertEqual(r.status_code, 400)
        self.assertIn('dni', r.data)
        r = self.api(AlumnoListCreate, 'post', {'nombre': 'X', 'apellido': 'Y', 'dni': 30000009,
                                                'email': 'ana@test.com'})
        self.assertIn('email', r.data)

    def test_no_se_inscribe_en_una_carrera_dada_de_baja(self):
        r = self.api(AlumnoListCreate, 'post', {'nombre': 'X', 'apellido': 'Y', 'dni': 30000004,
                                                'id_carrera': self.cerrada.pk})
        self.assertEqual(r.status_code, 400)
        self.assertIn('id_carrera', r.data)
        self.assertFalse(Alumno.objects.filter(dni=30000004).exists())


class ValidacionTests(BaseAlumnos):
    """ALU-04, ALU-07, ALU-32."""

    def alta(self, **datos):
        base = {'nombre': 'Nuevo', 'apellido': 'Alumno', 'dni': 30000010}
        base.update(datos)
        return self.api(AlumnoListCreate, 'post', base)

    def test_mensaje_de_repetido_legible(self):
        r = self.alta(dni=30000001)
        self.assertEqual(str(r.data['dni'][0]), 'Ya hay otro alumno con ese DNI.')

    def test_formatos_que_el_servidor_rechaza(self):
        casos = {
            'fecha_nacimiento': '2999-01-01',
            'dni': 12,
            'cuit': '20123456780',     # dígito verificador mal
            'telefono': 123,
            'prefijo': 3,
        }
        for campo, valor in casos.items():
            with self.subTest(campo=campo):
                r = self.alta(**{campo: valor})
                self.assertEqual(r.status_code, 400)
                self.assertIn(campo, r.data)

    def test_cuit_valido_con_guiones_se_guarda_sin_ellos_y_vacio_es_null(self):
        r = self.alta(cuit='20-30000010-0')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Alumno.objects.get(pk=r.data['id_alumno']).cuit, '20300000100')
        # El mismo CUIT en otro alumno: repetido, con mensaje legible
        r = self.alta(dni=30000013, cuit='20300000100')
        self.assertEqual(str(r.data['cuit'][0]), 'Ya hay otro alumno con ese CUIT.')
        # Dos alumnos sin CUIT no chocan con la restricción única
        self.assertEqual(self.alta(dni=30000011, cuit='').status_code, 201)
        self.assertEqual(self.alta(dni=30000012, cuit='').status_code, 201)

    def test_un_dato_viejo_fuera_de_formato_no_traba_la_edicion(self):
        viejo = Alumno.objects.create(nombre='Viejo', apellido='Dato', dni=123, telefono=1234)
        r = self.api(AlumnoDetail, 'patch', {'nombre': 'Viejo', 'dni': 123, 'telefono': 1234,
                                             'email': 'viejo@test.com'}, pk=viejo.pk)
        self.assertEqual(r.status_code, 200, r.data)


class CarreraActualTests(BaseAlumnos):

    def test_carrera_actual_es_la_activa(self):
        # ALU-06: Ana cursa Derecho (de baja, creada después) e Ingeniería (activa)
        CarreraCursada.objects.filter(alumno=self.ana, carrera=self.der).update(anio_ingreso=2026)
        r = self.api(AlumnoDetail, pk=self.ana.pk)
        self.assertEqual(r.data['carrera_nombre'], 'Ingeniería')

    def test_ingresante_antes_que_eliminada(self):
        # Caso real (alumno 10835): Eliminado en una carrera, Ingresante en otra
        caro = Alumno.objects.create(nombre='Caro', apellido='Ruiz', dni=30000020)
        CarreraCursada.objects.create(alumno=caro, carrera=self.der, id_estado_id=ELIMINADO, anio_ingreso=2026)
        CarreraCursada.objects.create(alumno=caro, carrera=self.ing, id_estado_id=INGRESANTE, anio_ingreso=2025)
        r = self.api(AlumnoDetail, pk=caro.pk)
        self.assertEqual((r.data['carrera_nombre'], r.data['estado_nombre']), ('Ingeniería', 'Ingresante'))

    def test_trae_la_provincia_de_su_localidad(self):
        # ERR-006: el formulario necesita la provincia para cargar la localidad
        from geografia.models import Departamento, Localidad, Provincia
        prov = Provincia.objects.create(id_prov=14, nombre='Córdoba')
        dpto = Departamento.objects.create(id_dpto=1, nombre='Capital', provincia=prov)
        loc = Localidad.objects.create(id_loc=1, nombre='Córdoba', departamento=dpto)
        Alumno.objects.filter(pk=self.beto.pk).update(ciudad=loc)
        r = self.api(AlumnoDetail, pk=self.beto.pk)
        self.assertEqual((r.data['ciudad'], r.data['provincia']), (1, 14))
        self.assertIsNone(self.api(AlumnoDetail, pk=self.ana.pk).data['provincia'])


class EdicionTests(BaseAlumnos):

    def test_editar_no_toca_las_carreras(self):
        r = self.api(AlumnoDetail, 'put', {'nombre': 'Ana María', 'apellido': 'Pérez', 'dni': 30000001,
                                           'id_carrera': self.der.pk, 'id_estado': ACTIVO}, pk=self.ana.pk)
        self.assertEqual(r.status_code, 200, r.data)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.nombre, 'Ana María')
        estados = dict(self.ana.carreras_cursadas.values_list('carrera_id', 'id_estado_id'))
        self.assertEqual(estados, {self.ing.pk: ACTIVO, self.der.pk: INACTIVO})

    def test_editar_con_el_mismo_dni_no_es_repetido(self):
        r = self.api(AlumnoDetail, 'patch', {'apellido': 'Pérez López', 'dni': 30000001}, pk=self.ana.pk)
        self.assertEqual(r.status_code, 200, r.data)


class BajaTests(BaseAlumnos):

    def estados(self, alumno):
        return dict(alumno.carreras_cursadas.values_list('carrera_id', 'id_estado_id'))

    def test_la_baja_alcanza_a_todas_las_carreras_activas(self):
        CarreraCursada.objects.filter(alumno=self.ana, carrera=self.der).update(id_estado_id=INGRESANTE)
        r = self.api(AlumnoDetail, 'patch', {'id_estado': INACTIVO}, pk=self.ana.pk)
        self.assertEqual(r.data['carreras_afectadas'], 2)
        self.assertEqual(self.estados(self.ana), {self.ing.pk: INACTIVO, self.der.pk: INACTIVO})
        self.assertTrue(RegistroAuditoria.objects.filter(accion='BAJA', entidad_id=self.ana.pk).exists())

    def test_reactivar_no_toca_las_finalizadas(self):
        CarreraCursada.objects.filter(alumno=self.ana, carrera=self.ing).update(id_estado_id=FINALIZADO)
        r = self.api(AlumnoDetail, 'patch', {'id_estado': ACTIVO}, pk=self.ana.pk)
        self.assertEqual(r.data['carreras_afectadas'], 1)
        self.assertEqual(self.estados(self.ana), {self.ing.pk: FINALIZADO, self.der.pk: ACTIVO})

    def test_estado_invalido_o_sin_carreras(self):
        self.assertEqual(self.api(AlumnoDetail, 'patch', {'id_estado': 'x'}, pk=self.ana.pk).status_code, 400)
        self.assertEqual(self.api(AlumnoDetail, 'patch', {'id_estado': FINALIZADO}, pk=self.ana.pk).status_code, 400)
        solo = Alumno.objects.create(nombre='Sin', apellido='Carrera', dni=30000005)
        self.assertEqual(self.api(AlumnoDetail, 'patch', {'id_estado': INACTIVO}, pk=solo.pk).status_code, 400)

    def test_eliminar_un_alumno_sin_cobros(self):
        r = self.api(AlumnoDetail, 'delete', pk=self.beto.pk)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Alumno.objects.filter(pk=self.beto.pk).exists())

    def test_eliminar_es_solo_de_admin_y_sin_cuotas(self):
        # ERR-005
        self.assertEqual(self.api(AlumnoDetail, 'delete', usuario=COORDINADOR, pk=self.beto.pk).status_code, 403)
        from ctacte.models import Cuota, EstadoCuota, MesPago
        mes = MesPago.objects.get_or_create(id_mes=3, defaults={'descripcion': 'Marzo'})[0]
        estado = EstadoCuota.objects.get_or_create(id_estado=1, defaults={'descripcion': 'Pendiente'})[0]
        Cuota.objects.create(alumno=self.beto, carrera_id=self.beto.carreras_cursadas.first().carrera_id,
                             mes=mes, anio=2026, importe=0, estado=estado)
        r = self.api(AlumnoDetail, 'delete', pk=self.beto.pk)
        self.assertEqual(r.status_code, 409)
        self.assertTrue(Alumno.objects.filter(pk=self.beto.pk).exists())

    def test_datos_opcionales(self):
        # ALU-23
        r = self.api(AlumnoDetail, 'patch', {'nacionalidad': 'Paraguaya', 'contacto_emergencia': 'Rosa (madre)',
                                             'telefono_emergencia': '3467 555111', 'observaciones': 'x' * 1001},
                     pk=self.ana.pk)
        self.assertIn('observaciones', r.data)
        r = self.api(AlumnoDetail, 'patch', {'nacionalidad': 'Paraguaya', 'observaciones': ''}, pk=self.ana.pk)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['nacionalidad'], 'Paraguaya')
        reg = RegistroAuditoria.objects.filter(entidad_id=self.ana.pk).last()
        self.assertIn('nacionalidad: — → Paraguaya', reg.descripcion)

    def test_la_auditoria_dice_que_cambio(self):
        # ALU-05
        self.api(AlumnoDetail, 'patch', {'apellido': 'Pérez López', 'email': 'nuevo@test.com'}, pk=self.ana.pk)
        reg = RegistroAuditoria.objects.filter(accion='MODIFICACION', entidad_id=self.ana.pk).last()
        self.assertIn('apellido: Pérez → Pérez López', reg.descripcion)
        self.assertIn('correo:', reg.descripcion)


class PermisosTests(BaseAlumnos):

    def test_coordinador_ve_y_edita_alumnos(self):
        self.assertEqual(self.api(AlumnoListCreate, usuario=COORDINADOR).status_code, 200)
        r = self.api(AlumnoDetail, 'patch', {'ciudad': None}, usuario=COORDINADOR, pk=self.ana.pk)
        self.assertEqual(r.status_code, 200, r.data)

    def test_sin_sesion_no_entra(self):
        r = AlumnoListCreate.as_view()(APIRequestFactory().get('/api/alumnos/'))
        self.assertIn(r.status_code, (401, 403))


class ImportacionTests(BaseAlumnos):
    """ALU-25: alta masiva desde la plantilla."""

    def archivo(self, filas, encabezado=None):
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import load_workbook
        from .importar import plantilla
        libro = load_workbook(io.BytesIO(plantilla()))
        hoja = libro["Alumnos"]
        if encabezado:
            hoja.cell(row=1, column=1).value = encabezado
        for fila in filas:
            hoja.append(fila)
        buffer = io.BytesIO()
        libro.save(buffer)
        return SimpleUploadedFile("alumnos.xlsx", buffer.getvalue())

    def fila(self, **cambios):
        base = {"apellido": "Nuevo", "nombre": "Uno", "dni": 40111222, "fecha": "15/04/2004",
                "email": "nuevo1@test.com", "prefijo": 3467, "telefono": 641684, "calle": "San Martín",
                "carrera": "ingenieria", "anio": 2027, "estado": "Ingresante"}
        base.update(cambios)
        return [base["apellido"], base["nombre"], base["dni"], base["fecha"], base["email"], base["prefijo"],
                base["telefono"], base["calle"], 120, None, None, None, None, None, "F", "Argentina",
                base["carrera"], base["anio"], base["estado"], None]

    def importar(self, archivo, confirmar=False):
        from .views import ImportarAlumnos
        datos = {"archivo": archivo}
        if confirmar:
            datos["confirmar"] = "1"
        request = APIRequestFactory().post('/api/alumnos/importar/', datos, format='multipart')
        force_authenticate(request, user=ADMIN)
        return ImportarAlumnos.as_view()(request)

    def test_la_plantilla_trae_las_carreras_abiertas(self):
        import io
        from openpyxl import load_workbook
        from .importar import plantilla
        libro = load_workbook(io.BytesIO(plantilla()))
        carreras = [c[0] for c in libro["Carreras"].iter_rows(min_row=2, values_only=True)]
        self.assertEqual(carreras, ['Derecho', 'Ingeniería'])

    def test_vista_previa_marca_errores_y_no_graba(self):
        r = self.importar(self.archivo([
            self.fila(),
            self.fila(dni=40111222, email="otro@test.com"),          # DNI repetido en el archivo
            self.fila(dni=30000001, email="x@test.com"),             # DNI de Ana
            self.fila(dni=40333444, email="z@test.com", carrera="Cerrada", estado="Egresado"),
        ]))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data['total'], r.data['validas']), (4, 1))
        errores = [f['errores'] for f in r.data['filas']]
        self.assertIn('dni', errores[1])
        self.assertIn('dni', errores[2])
        self.assertEqual(set(errores[3]), {'carrera', 'estado'})
        self.assertFalse(Alumno.objects.filter(dni=40111222).exists())

    def test_confirmar_da_de_alta_las_validas_con_su_carrera(self):
        r = self.importar(self.archivo([self.fila(), self.fila(dni=30000001, email="x@test.com")]), confirmar=True)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['importados'], 1)
        nuevo = Alumno.objects.get(dni=40111222)
        cc = nuevo.carreras_cursadas.get()
        self.assertEqual((cc.carrera_id, cc.id_estado_id, cc.anio_ingreso), (self.ing.pk, INGRESANTE, 2027))
        self.assertEqual(nuevo.fecha_nacimiento.isoformat(), '2004-04-15')
        self.assertTrue(nuevo.legajo)
        self.assertTrue(RegistroAuditoria.objects.filter(descripcion__contains='importación').exists())

    def test_mensajes_claros_de_formato(self):
        fila = self.fila(dni="12.ab", fecha="31/02/2005")
        fila[14] = "Z"
        r = self.importar(self.archivo([fila]))
        e = r.data['filas'][0]['errores']
        self.assertEqual(e['fecha_nacimiento'], 'Fecha que no existe o mal escrita: va dd/mm/aaaa.')
        self.assertEqual(e['dni'], 'Va solo con números.')
        self.assertEqual(e['genero'], 'Va F, M o X.')

    def test_otro_archivo_se_rechaza(self):
        r = self.importar(self.archivo([self.fila()], encabezado="Cualquier cosa"))
        self.assertEqual(r.status_code, 400)
        self.assertIn('columnas', r.data['error'])


class DocumentosTests(BaseAlumnos):
    """ALU-28: documentación del alumno."""

    def setUp(self):
        import tempfile
        from django.test import override_settings
        self.carpeta = tempfile.TemporaryDirectory()
        self.ajuste = override_settings(MEDIA_ROOT=self.carpeta.name)
        self.ajuste.enable()

    def tearDown(self):
        self.ajuste.disable()
        self.carpeta.cleanup()

    def subir(self, nombre, contenido, tipo='DNI', usuario=ADMIN):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .views import DocumentosAlumno
        ruta = f'/api/alumnos/{self.ana.pk}/documentos/'
        request = APIRequestFactory().post(ruta, {'archivo': SimpleUploadedFile(nombre, contenido), 'tipo': tipo},
                                           format='multipart')
        force_authenticate(request, user=usuario)
        return DocumentosAlumno.as_view()(request, pk=self.ana.pk)

    def detalle(self, metodo, doc_id, usuario=ADMIN):
        from .views import DocumentoAlumnoDetalle
        ruta = f'/api/alumnos/{self.ana.pk}/documentos/{doc_id}/'
        request = getattr(APIRequestFactory(), metodo)(ruta)
        force_authenticate(request, user=usuario)
        return DocumentoAlumnoDetalle.as_view()(request, pk=self.ana.pk, doc_id=doc_id)

    def test_sube_baja_y_borra(self):
        import os
        from .models import DocumentoAlumno
        r = self.subir('dni frente.pdf', b'%PDF-1.4 contenido')
        self.assertEqual(r.status_code, 201, r.data)
        doc = DocumentoAlumno.objects.get()
        self.assertEqual((doc.tipo, doc.nombre, doc.content_type), ('DNI', 'dni frente.pdf', 'application/pdf'))
        ruta = doc.archivo.path
        self.assertTrue(ruta.startswith(self.carpeta.name) and os.path.exists(ruta))
        r = self.detalle('get', doc.pk)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b''.join(r.streaming_content), b'%PDF-1.4 contenido')
        r.close()
        self.assertEqual(self.detalle('delete', doc.pk, usuario=COORDINADOR).status_code, 403)
        self.assertEqual(self.detalle('delete', doc.pk).status_code, 204)
        self.assertFalse(os.path.exists(ruta))
        self.assertEqual(RegistroAuditoria.objects.filter(descripcion__startswith='Documento').count(), 2)

    def test_rechaza_formatos_y_disfrazados(self):
        self.assertEqual(self.subir('virus.exe', b'MZ...').status_code, 400)
        r = self.subir('foto.pdf', b'\xff\xd8\xff\xe0 jpeg')
        self.assertEqual(r.status_code, 400)
        self.assertIn('extensión', r.data['error'])
        self.assertEqual(self.subir('foto.jpg', b'\xff\xd8\xff\xe0 jpeg', tipo='NADA').status_code, 400)
        self.assertEqual(self.subir('foto.jpg', b'\xff\xd8\xff\xe0 jpeg', usuario=COORDINADOR).status_code, 201)
