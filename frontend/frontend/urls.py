from django.templatetags.static import static
from django.urls import path, include
from django.views.generic import RedirectView
from .views import home, nosotros

urlpatterns = [
    # Ícono de pestaña para los pedidos que no leen el <link rel="icon"> (NUC-41)
    path('favicon.ico', RedirectView.as_view(url=static('shared/favicon.svg'), permanent=True)),
    path('inicio/', home, name='home'),
    path('nosotros/', nosotros, name='nosotros'),

    # Secciones con prefijo
    path('carreras/', include('carreras_front.urls')),
    path('cobros/', include('cobros_front.urls')),
    path('alumnos/', include('alumnos_front.urls')),
    path('reportes/', include('reportes.urls')),
    path('mensajes/', include("mensajes_front.urls")),
    path('', include("usuarios_front.urls")),
    # Sin admin de Django (NUC-15): no se usaba.
]
