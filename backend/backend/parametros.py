"""Validación de los parámetros de la URL que son ids (?alumno=, ?carrera=…).

Antes un valor no numérico (?carrera=abc) llegaba al filtro del ORM y la
consulta fallaba con un error 500. `id_de` devuelve el número, None si el
parámetro no vino, o corta el pedido con un 400 que dice qué campo está mal.
"""
from rest_framework import status
from rest_framework.exceptions import APIException

ID_MAXIMO = 2_147_483_647      # el tope de las columnas INT de MySQL


class ParametroInvalido(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Hay un dato inválido en el pedido."
    default_code = "parametro_invalido"


def id_de(valor, nombre):
    if valor is None or str(valor).strip() == "":
        return None
    try:
        numero = int(str(valor).strip())
    except ValueError:
        numero = None
    if numero is None or not 0 < numero <= ID_MAXIMO:
        raise ParametroInvalido({nombre: "Tiene que ser un número de id válido."})
    return numero
