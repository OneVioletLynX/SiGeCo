from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
import re

from .models import ConfigInstituto
from auditoria.models import registrar


class EsAdmin(IsAuthenticated):
    message = "Solo los administradores pueden acceder a esta sección."

    def has_permission(self, request, view):
        return (
            super().has_permission(request, view)
            and getattr(request.user, 'rol', None) == 'ADMIN'
        )


# =====================================================
# API — config del instituto
# =====================================================
class ConfigAPI(APIView):

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [EsAdmin()]

    def get(self, request):
        config = ConfigInstituto.get()
        return Response({
            "nombre":         config.nombre,
            "color_primario": config.color_primario,
            "email_contacto": config.email_contacto,
            "telefono":       config.telefono,
            "sitio_web":      config.sitio_web,
            "direccion":      config.direccion,
        })

    def put(self, request):
        config         = ConfigInstituto.get()
        nombre         = request.data.get("nombre", "").strip()
        color_primario = request.data.get("color_primario", "").strip()
        email_contacto = (request.data.get("email_contacto") or "").strip() or None
        telefono       = (request.data.get("telefono") or "").strip() or None
        sitio_web      = (request.data.get("sitio_web") or "").strip() or None
        direccion      = (request.data.get("direccion") or "").strip() or None

        if not nombre:
            return Response({"error": "El nombre no puede estar vacío."}, status=400)
        if not re.match(r'^#[0-9A-Fa-f]{6}$', color_primario):
            return Response({"error": "Color inválido. Debe ser hexadecimal, ej: #053D4E"}, status=400)

        config.nombre         = nombre
        config.color_primario = color_primario
        config.email_contacto = email_contacto
        config.telefono       = telefono
        config.sitio_web      = sitio_web
        config.direccion      = direccion
        config.save(update_fields=[
            "nombre", "color_primario", "email_contacto", "telefono", "sitio_web", "direccion",
        ])
        # Antes esta escritura no quedaba en el log de auditoría — era la
        # única del sistema que no se registraba.
        registrar(request, 'MODIFICACION', 'config', "Configuración del instituto actualizada")
        return Response({"mensaje": "Configuración guardada correctamente."})
