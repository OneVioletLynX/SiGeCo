from django.urls import path
from . import views

app_name = 'cobros_front'

urlpatterns = [
    path('',          views.listado_cobros, name='listado_cobros'),
    path('cobros/',   views.cobros,         name='cobros'),
    path('deudores/', views.deudores,       name='deudores'),
    path('caja/',     views.caja,           name='caja'),
    path('comprobante/<int:id_pago>/', views.comprobante_cobro_pdf, name='comprobante_cobro_pdf'),
    path('estado-cuenta/<int:id_alumno>/', views.estado_cuenta_pdf, name='estado_cuenta_pdf'),
]
