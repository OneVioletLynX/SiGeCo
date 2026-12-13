from django.urls import path, include
from django.conf import settings
from django.shortcuts import redirect
from usuarios.token_refresh import UsuarioTokenRefreshView

# Alumnos
from alumnos.views import AlumnoListCreate, AlumnoDetail, PlantillaImportacion, ImportarAlumnos, DocumentosAlumno, DocumentoAlumnoDetalle

# Carreras
from carreras.views import (
    CarreraListCreate, CarreraDetail, AumentoMasivo,
    EstadoListCreate, EstadoDetail,
    CarreraCursadasListCreate, CarreraCursadasDetail, CambioEstadoCursadas,
    MotivoBajaListCreate, MotivoBajaDetail
)

# Valores
from valores.views import (
    ValoresListCreate, ValoresDetail,
    ConceptoListCreate, ConceptoDetail,
    ValorVigenteView
)

# Cta Cte (Pagos)

# Reportes
from reportes.views import seccion_contabilidad, seccion_alumnos, seccion_admin, generar_pdf_alumnos, generar_pdf_bonos_por_carrera, preview_bonos_por_carrera, bonos_matriz_view, preview_demografico, generar_pdf_demografico, preview_recaudacion, generar_pdf_recaudacion, log_export_estadisticas, listado_alumnos, cobrado_esperado, pagos_anulados, exportar_excel

# Auditoría
from auditoria.views import lista_auditoria, lista_logs, exportar_auditoria


def redirigir_al_frontend(request):
    return redirect(settings.FRONTEND_URL + "/")


urlpatterns = [
    # -------------------------------------------------------
    # Raíz y rutas HTML del backend → redirigen al frontend
    # -------------------------------------------------------
    path('', redirigir_al_frontend, name='home'),

    # Solo se mantiene la API de login y los endpoints REST de usuarios
    path('usuarios/', include('usuarios.urls')),

    # El admin de Django (/admin/) se quitó (NUC-15): no se usaba, tenía su
    # propia tabla de usuarios aparte de la de SiGeCo y era una puerta más.


    # -------------------------------------------------------
    # 2. APPS PRINCIPALES (Con Frontend propio)
    # -------------------------------------------------------
    # Mensajes (Index + su propia API interna)
    path('mensajes/', include('mensajes.urls')),
    
    # Cta Cte (Index + su propia API interna)
    path('ctacte/', include('ctacte.urls')),


    # -------------------------------------------------------
    # 3. API GLOBAL (Endpoins sueltos para Select2/AJAX)
    # -------------------------------------------------------
    
    # --- ALUMNOS ---
    path('api/alumnos/', AlumnoListCreate.as_view(), name='alumnos-lista'),
    path('api/alumnos/<int:pk>/', AlumnoDetail.as_view(), name='alumno-detalle'),
    path('api/alumnos/plantilla/', PlantillaImportacion.as_view(), name='alumnos-plantilla'),   # ALU-25
    path('api/alumnos/importar/', ImportarAlumnos.as_view(), name='alumnos-importar'),          # ALU-25
    path('api/alumnos/<int:pk>/documentos/', DocumentosAlumno.as_view(), name='alumno-documentos'),                       # ALU-28
    path('api/alumnos/<int:pk>/documentos/<int:doc_id>/', DocumentoAlumnoDetalle.as_view(), name='alumno-documento'),     # ALU-28
    

    # --- CARRERAS Y ESTADOS ---
    path('api/carreras/', CarreraListCreate.as_view(), name='carrera-lista'),
    path('api/carreras/<int:pk>/', CarreraDetail.as_view(), name='carrera-detalle'),
    path('api/carreras/aumento/', AumentoMasivo.as_view(), name='carrera-aumento'),  # CAR-22
    
    path('api/estados/', EstadoListCreate.as_view(), name='estado-lista'),
    path('api/estados/<int:pk>/', EstadoDetail.as_view(), name='estado-detalle'),
    
    path('api/carreras-cursadas/', CarreraCursadasListCreate.as_view(), name='carreras-cursadas-lista'),
    path('api/carreras-cursadas/estado/', CambioEstadoCursadas.as_view(), name='carreras-cursadas-estado'),  # ALU-20/22/24
    path('api/motivos-baja/', MotivoBajaListCreate.as_view(), name='motivos-baja'),
    path('api/motivos-baja/<int:pk>/', MotivoBajaDetail.as_view(), name='motivo-baja-detalle'),
    path('api/carreras-cursadas/<int:alumno_id>/<int:carrera_id>/', CarreraCursadasDetail.as_view(), name='carreras-cursadas-detalle'),

    # --- VALORES Y CONCEPTOS ---
    path('api/valores/', ValoresListCreate.as_view(), name='valores-lista'),
    path('api/valores/<int:pk>/', ValoresDetail.as_view(), name='valor-detalle'),
    path('api/valores/vigente/', ValorVigenteView.as_view(), name='valor-vigente'),
    
    path('api/concepto/', ConceptoListCreate.as_view(), name='concepto-lista'),
    path('api/concepto/<int:pk>/', ConceptoDetail.as_view(), name='concepto-detalle'),

    # (se quitaron las rutas sueltas api/mes-pago, api/metodo-pago, api/pago y
    #  api/pago-detalle: duplicaban las de /ctacte/ y nada las usaba)
    # Estadisticas

    # --- REPORTES ---
    path('api/seccion/contabilidad/', seccion_contabilidad, name='seccion_contabilidad'), 
    path('api/seccion/alumnos/', seccion_alumnos, name='seccion_alumnos'), 
    path('api/seccion/administrativo/', seccion_admin, name='seccion_admin'), 
    # Reportes
    path('api/generar_pdf_alumnos/', generar_pdf_alumnos, name='generar_pdf_alumnos'),
    path('api/generar_pdf_bonos/', generar_pdf_bonos_por_carrera, name='generar_pdf_bonos'),
    path('api/preview_bonos/', preview_bonos_por_carrera, name='preview_bonos'),
    path('api/bonos_matriz/', bonos_matriz_view, name='bonos_matriz'),
    path('api/preview_demografico/', preview_demografico, name='preview_demografico'),
    path('api/generar_pdf_demografico/', generar_pdf_demografico, name='generar_pdf_demografico'),
    path('api/preview_recaudacion/', preview_recaudacion, name='preview_recaudacion'),
    path('api/generar_pdf_recaudacion/', generar_pdf_recaudacion, name='generar_pdf_recaudacion'),
    path('api/estadisticas/log-export/', log_export_estadisticas, name='log_export_estadisticas'),
    path('api/reportes/alumnos/', listado_alumnos, name='reporte_listado_alumnos'),
    path('api/reportes/cobrado-esperado/', cobrado_esperado, name='reporte_cobrado_esperado'),
    path('api/reportes/anulados/', pagos_anulados, name='reporte_anulados'),
    path('api/reportes/exportar/<slug:reporte>/', exportar_excel, name='reporte_exportar_excel'),

    # Auditoría / Logs (solo ADMIN, ver ENDPOINT_SECCION en backend/permisos.py)
    path('api/auditoria/', lista_auditoria, name='auditoria-lista'),
    path('api/auditoria/exportar/', exportar_auditoria, name='auditoria-exportar'),
    path('api/logs/', lista_logs, name='logs-lista'),
    # (se quitaron api/mensajes/ y api/mensajes/<id>/: duplicaban /mensajes/api/
    #  y nada las usaba, NUC-18)
    path("api/", include("geografia.urls")),
    # path('', home, name='home'),

    # (se quitó 'api/token/' — TokenObtainPairView de simplejwt: autenticaba contra
    #  auth_user y emitía un token cuyo usuario_id es el id de auth_user, que
    #  UsuarioJWTAuthentication resuelve como el Usuario de SiGeCo con ese mismo id.
    #  El login real es /usuarios/api/login/)
    path('api/token/refresh/', UsuarioTokenRefreshView.as_view(), name='token_refresh'),  # propia: busca en Usuario (ver usuarios/token_refresh.py)

    path('config/', include('config.urls')),
]
