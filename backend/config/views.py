from django.http import HttpResponse, Http404
from django.utils import timezone
from rest_framework.parsers import MultiPartParser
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
        # Sin la imagen: este pedido lo hace cada pantalla.
        config = ConfigInstituto.objects.defer('logo').filter(id=1).first() or ConfigInstituto.get()
        return Response({
            # Versión del logo para la URL (/config/logo/?v=…): cambia al subir otro.
            "logo_version":   int(config.logo_actualizado.timestamp()) if config.logo_tipo else None,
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


# =====================================================
# Logo del instituto (ADM-27)
# =====================================================
LOGO_MAX_BYTES = 300 * 1024
# Solo PNG y JPG, reconocidos por el contenido (no SVG: puede llevar código).
LOGO_FORMATOS = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def tipo_de_imagen(contenido):
    for firma, tipo in LOGO_FORMATOS:
        if contenido.startswith(firma):
            return tipo
    return None


class LogoAPI(APIView):
    """GET: la imagen (pública: la usan la barra y la pantalla de ingreso).
    POST (archivo `logo`) y DELETE: solo ADMIN."""
    parser_classes = [MultiPartParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [EsAdmin()]

    def get(self, request):
        config = ConfigInstituto.objects.filter(id=1).only('logo', 'logo_tipo').first()
        if not config or not config.logo or not config.logo_tipo:
            raise Http404
        resp = HttpResponse(bytes(config.logo), content_type=config.logo_tipo)
        resp['X-Content-Type-Options'] = 'nosniff'
        # La URL lleva ?v=<versión>: al cambiar el logo cambia la URL.
        resp['Cache-Control'] = 'public, max-age=86400' if request.GET.get('v') else 'no-cache'
        return resp

    def post(self, request):
        archivo = request.FILES.get('logo')
        if not archivo:
            return Response({"error": "Elegí una imagen."}, status=400)
        if archivo.size > LOGO_MAX_BYTES:
            return Response({"error": "La imagen pesa más de 300 KB. Achicala y volvé a subirla."}, status=400)
        contenido = archivo.read()
        tipo = tipo_de_imagen(contenido)
        if not tipo:
            return Response({"error": "Tiene que ser una imagen PNG o JPG."}, status=400)
        config = ConfigInstituto.get()
        config.logo, config.logo_tipo, config.logo_actualizado = contenido, tipo, timezone.now()
        config.save(update_fields=['logo', 'logo_tipo', 'logo_actualizado'])
        registrar(request, 'MODIFICACION', 'config', f"Logo del instituto actualizado ({archivo.name}, {len(contenido) // 1024} KB)")
        return Response({"mensaje": "Logo actualizado.", "logo_version": int(config.logo_actualizado.timestamp())})

    def delete(self, request):
        config = ConfigInstituto.get()
        if config.logo_tipo:
            config.logo, config.logo_tipo, config.logo_actualizado = None, None, None
            config.save(update_fields=['logo', 'logo_tipo', 'logo_actualizado'])
            registrar(request, 'BAJA', 'config', "Logo del instituto quitado")
        return Response({"mensaje": "Logo quitado."})
