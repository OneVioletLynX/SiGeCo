from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.settings import api_settings
from usuarios.models import Usuario


class UsuarioJWTAuthentication(JWTAuthentication):
    """
    Autenticación JWT que busca el usuario en usuarios_usuario
    en lugar de la tabla auth_user de Django.
    """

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
        token_version = validated_token.get('sesion_version')
        if token_version is not None and token_version != usuario.sesion_version:
            raise InvalidToken("La sesión fue cerrada. Iniciá sesión de nuevo.")

        return usuario
