from django.urls import path
from django.conf import settings
from django.shortcuts import redirect
from . import views

app_name = 'config'


def redirigir_al_frontend(request):
    return redirect(settings.FRONTEND_URL + "/")


urlpatterns = [
    path('api/',   views.ConfigAPI.as_view(), name='api'),
    path('logo/',  views.LogoAPI.as_view(),   name='logo'),
    path('panel/', redirigir_al_frontend,     name='panel'),
]