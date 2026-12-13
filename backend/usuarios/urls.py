from django.urls import path
from django.conf import settings
from django.shortcuts import redirect
from . import views

app_name = 'usuarios'


def redirigir_al_frontend(request):
    return redirect(settings.FRONTEND_URL + "/")


urlpatterns = [
    # Rutas HTML legacy → redirigen al frontend
    path('', redirigir_al_frontend, name='login'),
    path('logout/', redirigir_al_frontend, name='logout'),
    path('admin/dashboard/', redirigir_al_frontend, name='admin_dashboard'),

    # API REST — login con JWT
    path('api/login/', views.api_login, name='api_login'),
    path('api/logout/', views.api_logout, name='api_logout'),

    # API REST — gestión de usuarios (JWT, solo ADMIN)
    path('api/usuarios/', views.UsuarioAPIList.as_view(), name='api_usuarios_list'),
    path('api/usuarios/<int:pk>/', views.UsuarioAPIDetail.as_view(), name='api_usuarios_detail'),

    # Contraseña
    path('api/password/olvide/', views.password_olvide, name='password_olvide'),
    path('api/password/solicitar-cambio/', views.password_solicitar_cambio, name='password_solicitar_cambio'),
    path('api/password/resetear/', views.password_resetear, name='password_resetear'),

    # Mi cuenta
    path('api/mi-cuenta/', views.mi_cuenta, name='mi_cuenta'),
    path('api/mi-cuenta/contrasena/', views.mi_contrasena, name='mi_contrasena'),

    # Permisos (solo lectura) y backup
    path('api/permisos-matriz/', views.permisos_matriz, name='permisos_matriz'),
    path('api/backup/', views.generar_backup, name='generar_backup'),
    path('api/backup/estado/', views.backup_estado, name='backup_estado'),
]