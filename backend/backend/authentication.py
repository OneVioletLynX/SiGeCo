from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.settings import api_settings
from usuarios.models import Usuario


class UsuarioJWTAuthentication(JWTAuthentication):
    """
    Autenticación JWT que busca el usuario en usuarios_usuario
    en lugar de la tabla auth_user de Django.
    """

    def authenticate(self, request):
        # Primero el header (lo siguen usando los tests y cualquier cliente que
        # no sea el navegador); si no viene, la cookie HttpOnly (ADM-04).
        if self.get_header(request) is not None:
            return super().authenticate(request)
        from usuarios.cookies_sesion import COOKIE_ACCESS
        raw = request.COOKIES.get(COOKIE_ACCESS)
        if not raw:
            return None
        # Cookie vencida o inválida = sin sesión: las rutas que la exigen
        # responden 401 igual (IsAuthenticated) y las públicas siguen andando.
        try:
            validated = self.get_validated_token(raw.encode())
            return self.get_user(validated), validated
        except InvalidToken:
            return None

    def get_user(self, validated_token):
        try:
            usuario_id = validated_token[api_settings.USER_ID_CLAIM]
        except KeyError:
            raise InvalidToken("Token no contiene un ID de usuario válido.")

        try:
            usuario = Usuario.objects.get(id=usuario_id)
        except Usuario.DoesNotExist:
            raise InvalidToken("Usuario no encontrado.")

        # El token lleva la versión de sesión vigente al momento de emitirse.
        # Si no coincide con la actual del usuario, alguien (un admin, o un
        # cambio de contraseña) invalidó las sesiones viejas — se rechaza
        # aunque el token todavía no haya expirado naturalmente. Cubre
        # también los access tokens renovados vía /api/token/refresh/: ese
        # endpoint copia los claims del refresh token sin re-consultar la
        # DB, así que un token viejo sigue llevando la versión vieja.
        if not usuario.activo:
            raise InvalidToken("Tu usuario está desactivado.")

        token_version = validated_token.get('sesion_version')
        if token_version is not None and token_version != usuario.sesion_version:
            raise InvalidToken("La sesión fue cerrada. Iniciá sesión de nuevo.")

        return usuario
