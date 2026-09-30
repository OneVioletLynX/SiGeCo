from django.urls import path
from .views import (
    home_ctacte,
    ctacte_api_root,
    MesPagoListCreate, MesPagoDetail,
    MetodoPagoListCreate, MetodoPagoDetail,
    PagoListCreate, PagoDetail,
    PagoDetalleListCreate, PagoDetalleDetail,
    RegistrarPago, CotizarPago, AnularPago, Deudores,
    MesesPendientes,
    GenerarCuotasMes, ResumenMesActual, ResumenCobrosHoy

)

app_name = 'ctacte'

urlpatterns = [
    path('', ctacte_api_root, name='ctacte-root'),

    # Meses de Pago
    path('meses/', MesPagoListCreate.as_view(), name='mespago-list'),
    path('meses/<int:pk>/', MesPagoDetail.as_view(), name='mespago-detail'),

    # Métodos de Pago
    path('metodos-pagos/', MetodoPagoListCreate.as_view(), name='metodopago-list'),
    path('metodos-pagos/<int:pk>/', MetodoPagoDetail.as_view(), name='metodopago-detail'),

    # Pagos (Cabecera)
    path('pagos/', PagoListCreate.as_view(), name='pago-list'),
    path('pagos/<int:pk>/', PagoDetail.as_view(), name='pago-detail'),
    path('pagos/<int:pk>/anular/', AnularPago.as_view(), name='pago-anular'),

    # Detalles de Pago
    path('pagos-detalle/', PagoDetalleListCreate.as_view(), name='pagodetalle-list'),
    path('pagos-detalle/<int:pk>/', PagoDetalleDetail.as_view(), name='pagodetalle-detail'),

    # Registrar un cobro completo (cabecera + meses en una sola operación)
    path('registrar-pago/', RegistrarPago.as_view(), name='registrar-pago'),
    path('cotizar-pago/',   CotizarPago.as_view(),   name='cotizar-pago'),
    path('deudores/',       Deudores.as_view(),      name='deudores'),

    # Cuotas pendientes / historial de un alumno
    path('pendientes/', MesesPendientes.as_view(), name='ctacte-pendientes'),


    path('generar-cuotas/', GenerarCuotasMes.as_view(), name='generar-cuotas'),
    path('resumen-mes/',    ResumenMesActual.as_view(),  name='resumen-mes'),
    path('resumen-hoy/',    ResumenCobrosHoy.as_view(),  name='resumen-hoy'),
]