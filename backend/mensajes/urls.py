from django.urls import path
from .views import (
    MensajeListCreate, MensajeDetail,
    PreviewDestinatarios, MensajeReenviarFallidos, MensajeEnviosList,
    PlantillaEmailListCreate, PlantillaEmailDetail,
)

app_name = 'mensajes'

urlpatterns = [
    path('api/', MensajeListCreate.as_view(), name='mensajes-list'),
    path('api/<int:pk>/', MensajeDetail.as_view(), name='mensajes-detail'),
    path('api/<int:pk>/envios/', MensajeEnviosList.as_view(), name='mensajes-envios'),
    path('api/<int:pk>/reenviar-fallidos/', MensajeReenviarFallidos.as_view(), name='mensajes-reenviar'),
    path('api/preview-destinatarios/', PreviewDestinatarios.as_view(), name='mensajes-preview'),
    path('api/plantillas/', PlantillaEmailListCreate.as_view(), name='plantillas-list'),
    path('api/plantillas/<int:pk>/', PlantillaEmailDetail.as_view(), name='plantillas-detail'),
]
