from django.urls import path
from .views import (
    MetodoPagoListCreate, MetodoPagoDetail,
    PagoListCreate, PagoDetail, AnularPago, EnviarComprobante, Cobradores,
    RegistrarPago, CotizarPago, Deudores, MesesPendientes,
    GenerarCuotasMes, EstadoCuotas, ResumenMesActual, ResumenCobrosHoy, Caja,
    ParametrosCobroAPI,
)

app_name = 'ctacte'

# Toda ruta nueva de este archivo necesita su sección en
# backend/permisos.py (ENDPOINT_SECCION).
urlpatterns = [
    # Métodos de pago
    path('metodos-pagos/', MetodoPagoListCreate.as_view(), name='metodopago-list'),
    path('metodos-pagos/<int:pk>/', MetodoPagoDetail.as_view(), name='metodopago-detail'),

    # Pagos: no se editan ni se borran, se anulan
    path('pagos/', PagoListCreate.as_view(), name='pago-list'),
    path('pagos/<int:pk>/', PagoDetail.as_view(), name='pago-detail'),
    path('pagos/<int:pk>/anular/', AnularPago.as_view(), name='pago-anular'),
    path('pagos/<int:pk>/enviar/', EnviarComprobante.as_view(), name='pago-enviar'),
    path('cobradores/', Cobradores.as_view(), name='cobradores'),

    # Registrar un cobro completo (cabecera + meses en una sola operación)
    path('registrar-pago/', RegistrarPago.as_view(), name='registrar-pago'),
    path('cotizar-pago/',   CotizarPago.as_view(),   name='cotizar-pago'),

    # Cuenta corriente de un alumno y deudores
    path('pendientes/', MesesPendientes.as_view(), name='ctacte-pendientes'),
    path('deudores/',   Deudores.as_view(),        name='deudores'),

    # Generación de cuotas
    path('generar-cuotas/', GenerarCuotasMes.as_view(), name='generar-cuotas'),
    path('estado-cuotas/',  EstadoCuotas.as_view(),     name='estado-cuotas'),
    path('resumen-mes/',    ResumenMesActual.as_view(), name='resumen-mes'),

    # Resumen del día y caja
    path('resumen-hoy/', ResumenCobrosHoy.as_view(), name='resumen-hoy'),
    path('caja/',        Caja.as_view(),             name='caja'),

    # Parámetros de cobro: vencimiento, ciclo y deuda histórica (COB-23)
    path('parametros/',  ParametrosCobroAPI.as_view(), name='parametros'),
]
