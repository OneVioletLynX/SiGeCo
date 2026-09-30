from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from usuarios.token_refresh import UsuarioTokenRefreshView

# Alumnos
from alumnos.views import AlumnoListCreate, AlumnoDetail

# Carreras
from carreras.views import (
    CarreraListCreate, CarreraDetail,
    EstadoListCreate, EstadoDetail,
    CarreraCursadasListCreate, CarreraCursadasDetail
)

# Valores
from valores.views import (
    ValoresListCreate, ValoresDetail,
    ConceptoListCreate, ConceptoDetail,
    ValorVigenteView
)

# Cta Cte (Pagos)
from ctacte.views import (
    MesPagoListCreate, MesPagoDetail,
    MetodoPagoListCreate, MetodoPagoDetail,
    PagoListCreate, PagoDetail,
    PagoDetalleListCreate, PagoDetalleDetail
)

# Mensajes
from mensajes.views import MensajeListCreate, MensajeDetail

# Reportes
from reportes.views import seccion_contabilidad, seccion_alumnos, seccion_admin, generar_pdf_alumnos, generar_pdf_bonos_por_carrera, preview_bonos_por_carrera, bonos_matriz_view, preview_demografico, generar_pdf_demografico, preview_recaudacion, generar_pdf_recaudacion, log_export_estadisticas

# Auditoría
from auditoria.views import lista_auditoria, lista_logs


def redirigir_al_frontend(request):
    return redirect("http://127.0.0.1:8001/")


urlpatterns = [
    # -------------------------------------------------------
    # Raíz y rutas HTML del backend → redirigen al frontend
    # -------------------------------------------------------
    path('', redirigir_al_frontend, name='home'),

    # Solo se mantiene la API de login y los endpoints REST de usuarios
    path('usuarios/', include('usuarios.urls')),

    # Admin de Django (solo para emergencias / superusuario de Django)
    path('admin/', admin.site.urls),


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
    

    # --- CARRERAS Y ESTADOS ---
    path('api/carreras/', CarreraListCreate.as_view(), name='carrera-lista'),
    path('api/carreras/<int:pk>/', CarreraDetail.as_view(), name='carrera-detalle'),
    
    path('api/estados/', EstadoListCreate.as_view(), name='estado-lista'),
    path('api/estados/<int:pk>/', EstadoDetail.as_view(), name='estado-detalle'),
    
    path('api/carreras-cursadas/', CarreraCursadasListCreate.as_view(), name='carreras-cursadas-lista'),
    path('api/carreras-cursadas/<int:alumno_id>/<int:carrera_id>/', CarreraCursadasDetail.as_view(), name='carreras-cursadas-detalle'),

    # --- VALORES Y CONCEPTOS ---
    path('api/valores/', ValoresListCreate.as_view(), name='valores-lista'),
    path('api/valores/<int:pk>/', ValoresDetail.as_view(), name='valor-detalle'),
    path('api/valores/vigente/', ValorVigenteView.as_view(), name='valor-vigente'),
    
    path('api/concepto/', ConceptoListCreate.as_view(), name='concepto-lista'),
    path('api/concepto/<int:pk>/', ConceptoDetail.as_view(), name='concepto-detalle'),

    # --- CTA CTE (API ENDPOINTS SUELTOS) ---
    path('api/mes-pago/', MesPagoListCreate.as_view(), name='mes-pago-lista'),
    path('api/mes-pago/<int:pk>/', MesPagoDetail.as_view(), name='mes-pago-detalle'),

    path('api/metodo-pago/', MetodoPagoListCreate.as_view(), name='metodo-pago-lista'),
    path('api/metodo-pago/<int:pk>/', MetodoPagoDetail.as_view(), name='metodo-pago-detalle'),
    
    path('api/pago/', PagoListCreate.as_view(), name='pago-lista'),
    path('api/pago/<int:pk>/', PagoDetail.as_view(), name='pago-detalle'),
    
    path('api/pago-detalle/', PagoDetalleListCreate.as_view(), name='pago-detalle-lista'),
    # (se quitó 'api/pago-detalle/<pago_id>/<mes_id>/': pasaba parámetros que PagoDetalleDetail no
    #  espera y daba 500 siempre; nada la usaba. El detalle está en /ctacte/pagos-detalle/<pk>/)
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

    # Auditoría / Logs (solo ADMIN, ver ENDPOINT_SECCION en backend/permisos.py)
    path('api/auditoria/', lista_auditoria, name='auditoria-lista'),
    path('api/logs/', lista_logs, name='logs-lista'),
    # Mensajes
    path('api/mensajes/', MensajeListCreate.as_view(), name='api-mensajes'),
    path('api/mensajes/<int:pk>/', MensajeDetail.as_view(), name='api-mensajes-detail'),
    path("api/", include("geografia.urls")),
    # path('', home, name='home'),

    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', UsuarioTokenRefreshView.as_view(), name='token_refresh'),  # propia: busca en Usuario (ver usuarios/token_refresh.py)

    path('config/', include('config.urls')),
]
