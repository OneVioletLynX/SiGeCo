"""Renovación de token con el modelo Usuario de SiGeCo.
Va en un módulo aparte de backend/authentication.py para no generar un
import circular (DRF importa authentication al leer los settings)."""
from rest_framework_simplejwt.settings import api_settings
from usuarios.models import Usuario
# ---------------------------------------------------------------------------
# Renovación de token (POST /api/token/refresh/)
# ---------------------------------------------------------------------------
# El TokenRefreshSerializer de simplejwt (versión instalada) busca al usuario
# con get_user_model() → auth.User, pero SiGeCo usa su propio modelo Usuario:
# no lo encontraba y el endpoint tiraba 500 (User.DoesNotExist). Resultado:
# la sesión nunca se podía renovar y a las 8 h del login había que volver a
# entrar, aunque el refresh dura 7 días. Detectado 2026-09-30 (sigeco.md,
# Sesión 19). Esta versión busca en Usuario y además respeta sesion_version
# ("Forzar cierre de sesión" invalida también los refresh tokens).
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView


class UsuarioTokenRefreshSerializer(TokenRefreshSerializer):

    def validate(self, attrs):
        refresh = RefreshToken(attrs["refresh"])   # valida firma y vencimiento

        usuario = Usuario.objects.filter(id=refresh.payload.get(api_settings.USER_ID_CLAIM)).first()
        if not usuario or not usuario.activo:
            raise AuthenticationFailed("Usuario no encontrado o desactivado.", "no_active_account")
        version = refresh.payload.get("sesion_version")
        if version is not None and version != usuario.sesion_version:
            raise AuthenticationFailed("La sesión fue cerrada. Iniciá sesión de nuevo.", "sesion_cerrada")

        data = {"access": str(refresh.access_token)}
        if api_settings.ROTATE_REFRESH_TOKENS:
            refresh.set_jti()
            refresh.set_exp()
            refresh.set_iat()
            data["refresh"] = str(refresh)
        return data


class UsuarioTokenRefreshView(TokenRefreshView):
    """ADM-04: el refresh llega en la cookie HttpOnly `sigeco_refresh` (o en
    el cuerpo, para clientes que no son el navegador) y los tokens nuevos
    vuelven solo en cookies, nunca en el cuerpo de la respuesta."""
    serializer_class = UsuarioTokenRefreshSerializer
    # Límite propio por IP (NUC-17): el general sin sesión es más bajo y lo
    # comparte toda la oficina si sale por una sola IP.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "renovar"

    def post(self, request, *args, **kwargs):
        from rest_framework.response import Response
        from rest_framework_simplejwt.exceptions import TokenError
        from .cookies_sesion import COOKIE_REFRESH, borrar_cookies, poner_cookies

        refresh = request.data.get("refresh") or request.COOKIES.get(COOKIE_REFRESH)
        if not refresh:
            return Response({"error": "No hay sesión para renovar."}, status=401)
        serializer = self.get_serializer(data={"refresh": refresh})
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, AuthenticationFailed) as e:
            return borrar_cookies(Response({"error": str(e)}, status=401))
        except Exception:
            return borrar_cookies(Response({"error": "La sesión venció. Iniciá sesión de nuevo."}, status=401))
        datos = serializer.validated_data
        return poner_cookies(Response({"status": "ok"}), datos["access"], datos.get("refresh"))
