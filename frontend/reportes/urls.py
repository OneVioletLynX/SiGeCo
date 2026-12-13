from django.urls import path
from . import views

app_name = 'reportes'

urlpatterns = [
    path('',                 views.reportes_index,       name='reportes_index'),
    path('estadisticas/',    views.dashboard_estadisticas, name='estadisticas'),
    path('reportes_alumnos/', views.reportes_alumnos,    name='reportes_alumnos'),
    path('reportes_bonos/',       views.reportes_bonos,       name='reportes_bonos'),
    path('reportes_demografico/', views.reportes_demografico, name='reportes_demografico'),
    path('reportes_recaudacion/', views.reportes_recaudacion, name='reportes_recaudacion'),
    path('cobrado-esperado/',     views.reportes_cobrado_esperado, name='reportes_cobrado_esperado'),
    path('anulados/',             views.reportes_anulados,    name='reportes_anulados'),
]