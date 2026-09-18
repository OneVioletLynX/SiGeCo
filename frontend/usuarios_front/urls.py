from django.urls import path
from . import views

app_name = 'usuarios_front'

urlpatterns = [
    path('', views.login_view, name='login'),
    path('olvide-password/', views.olvide_password, name='olvide_password'),
    path('restablecer-password/', views.restablecer_password, name='restablecer_password'),
    path('mi-cuenta/', views.mi_cuenta, name='mi_cuenta'),

    path('administracion/', views.admin_index, name='admin_index'),
    path('administracion/usuarios/', views.admin_usuarios, name='admin_usuarios'),
    path('administracion/config/', views.admin_config, name='admin_config'),
    path('administracion/auditoria/', views.admin_auditoria, name='admin_auditoria'),
    path('administracion/logs/', views.admin_logs, name='admin_logs'),
    path('administracion/permisos/', views.admin_permisos, name='admin_permisos'),
]
