"""El cuerpo JSON de un pedido tiene que ser un objeto ({...}). Una lista, un
texto o null llegaban a las vistas, que hacen request.data.get(...), y el
pedido terminaba en un error 500. Ninguna ruta espera otra cosa."""
from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser


class ObjetoJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        datos = super().parse(stream, media_type, parser_context)
        if not isinstance(datos, dict):
            raise ParseError("El cuerpo del pedido tiene que ser un objeto JSON.")
        return datos
