from django.urls import path
from .views import (
    AdjuntoDetail, AdjuntoSubir, EstadoMensajeria, MensajeDetail, MensajeEnvioMarcar, MensajeEnviosList,
    MensajeListCreate, MensajeReenviarFallidos, MensajesDeAlumno, PlantillaEmailDetail,
    PlantillaEmailListCreate, PreviewDestinatarios, VistaPreviaMensaje, baja_publica,
)

app_name = 'mensajes'

urlpatterns = [
    path('api/', MensajeListCreate.as_view(), name='mensajes-list'),
    path('api/<int:pk>/', MensajeDetail.as_view(), name='mensajes-detail'),
    path('api/<int:pk>/envios/', MensajeEnviosList.as_view(), name='mensajes-envios'),
    path('api/<int:pk>/reenviar-fallidos/', MensajeReenviarFallidos.as_view(), name='mensajes-reenviar'),
    path('api/envios/<int:pk>/marcar/', MensajeEnvioMarcar.as_view(), name='mensajes-envio-marcar'),
    path('api/estado/', EstadoMensajeria.as_view(), name='mensajes-estado'),
    path('api/preview-destinatarios/', PreviewDestinatarios.as_view(), name='mensajes-preview'),
    path('api/vista-previa/', VistaPreviaMensaje.as_view(), name='mensajes-vista-previa'),
    path('api/adjuntos/', AdjuntoSubir.as_view(), name='mensajes-adjuntos'),
    path('api/adjuntos/<int:pk>/', AdjuntoDetail.as_view(), name='mensajes-adjunto'),
    path('api/alumnos/<int:pk>/', MensajesDeAlumno.as_view(), name='mensajes-alumno'),
    path('api/plantillas/', PlantillaEmailListCreate.as_view(), name='plantillas-list'),
    path('api/plantillas/<int:pk>/', PlantillaEmailDetail.as_view(), name='plantillas-detail'),
    # Pública: el enlace del pie de los correos para no recibir más mensajes
    path('baja/<str:token>/', baja_publica, name='mensajes-baja'),
]
