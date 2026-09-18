from django.urls import path
from .views import ProvinciaList, LocalidadPorProvincia, LocalidadSearch

urlpatterns = [
    path("provincias/", ProvinciaList.as_view()),
    path("localidades/", LocalidadPorProvincia.as_view()),
    path("localidades/buscar/", LocalidadSearch.as_view()),
]