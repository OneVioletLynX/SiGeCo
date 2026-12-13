import subprocess

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.contrib.auth.hashers import check_password, make_password
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse, HttpResponse
from django.core.cache import cache
from django.utils import timezone
from django.utils.html import escape
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.decorators import api_view, permission_classes
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
import json

from .models import Usuario, ROLES
from .contrasenas import error_contrasena
from .cookies_sesion import borrar_cookies, poner_cookies
from .password_reset import generar_token, validar_token
from backend.permisos import get_permisos, PERMISOS_POR_ROL
from auditoria.models import registrar, registrar_ingreso
from mensajes.enviar_correo import enviar_correo

# ADM-07: el límite fuerte es por usuario (5 intentos fallidos contra una
# misma cuenta, desde cualquier equipo). El de la dirección es más alto para
# que una oficina que sale a internet por una sola dirección no quede
# bloqueada entera por el error de una persona. Los contadores viven en la
# caché en archivos (settings.CACHES): sobreviven a un reinicio.
MAX_INTENTOS  = 20   # por dirección
BLOQUEO_SEG   = 300  # 5 minutos
MAX_INTENTOS_USUARIO = 5
# Límite de "Olvidé mi contraseña" por dirección
MAX_PEDIDOS_RESET = 5


def _ip_cliente(request):
    """Dirección real de quien pide (ERR-029). X-Forwarded-For lo escribe el
    cliente: tomarlo tal cual permitía esquivar el límite de intentos mandando
    uno distinto en cada pedido. Solo si hay un proxy de confianza adelante
    (DETRAS_DE_PROXY=True en el .env) vale el último salto, que es el que
    agregó ese proxy."""
    if settings.DETRAS_DE_PROXY:
        saltos = [x.strip() for x in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if x.strip()]
        if saltos:
            return saltos[-1]
    return request.META.get('REMOTE_ADDR', 'desconocida')



def _tokens(usuario):
    """Refresh token (y de él, el access) con los datos que lee el resto del
    sistema: id, nombre, rol, permisos y versión de sesión."""
    refresh = RefreshToken()
    refresh["usuario_id"]     = usuario.id
    refresh["usuario_nombre"] = usuario.nombre
    refresh["rol"]            = usuario.rol
    refresh["permisos"]       = get_permisos(usuario.rol)
    refresh["sesion_version"] = usuario.sesion_version
    return refresh


# ========================================================
# API LOGIN con rate limiting por IP
# ========================================================
@csrf_exempt
def api_login(request):
    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido"}, status=405)

    ip = _ip_cliente(request)
    cache_key = f"login_intentos_{ip}"
    intentos  = cache.get(cache_key, 0)

    if intentos >= MAX_INTENTOS:
        return JsonResponse(
            {"error": "Demasiados intentos fallidos. Intentá en 5 minutos."},
            status=429
        )

    try:
        data     = json.loads(request.body)
        username = data.get("username", "").strip()
        password = data.get("password", "")
    except Exception:
        return JsonResponse({"error": "JSON inválido"}, status=400)

    if not username or not password:
        return JsonResponse({"error": "Usuario y contraseña requeridos"}, status=400)

    # Además del límite por dirección, uno por usuario: frena probar
    # contraseñas de una misma cuenta repartiendo los intentos entre equipos.
    clave_usuario = f"login_intentos_usuario_{username.lower()}"
    intentos_usuario = cache.get(clave_usuario, 0)
    if intentos_usuario >= MAX_INTENTOS_USUARIO:
        return JsonResponse(
            {"error": "Demasiados intentos fallidos con este usuario. Intentá en 5 minutos."},
            status=429
        )

    try:
        usuario = Usuario.objects.get(username__iexact=username)
    except Usuario.DoesNotExist:
        # Incrementar intentos aunque el usuario no exista
        cache.set(cache_key, intentos + 1, BLOQUEO_SEG)
        cache.set(clave_usuario, intentos_usuario + 1, BLOQUEO_SEG)
        registrar_ingreso(None, False, username=username, direccion=ip, motivo="el usuario no existe")
        return JsonResponse({"error": "Usuario o contraseña incorrectos"}, status=401)

    # Solo se aceptan contraseñas guardadas con hash. Un valor sin formato de
    # hash (las viejas en texto plano) nunca coincide: check_password devuelve
    # False si no reconoce el algoritmo.
    valido = check_password(password, usuario.password_hash or "")

    if not valido:
        cache.set(cache_key, intentos + 1, BLOQUEO_SEG)
        cache.set(clave_usuario, intentos_usuario + 1, BLOQUEO_SEG)
        registrar_ingreso(usuario, False, direccion=ip, motivo="contraseña incorrecta")
        return JsonResponse({"error": "Usuario o contraseña incorrectos"}, status=401)

    # ADM-21: un usuario desactivado no entra. Se dice recién con la
    # contraseña correcta, para no confirmar qué cuentas existen.
    if not usuario.activo:
        registrar_ingreso(usuario, False, direccion=ip, motivo="usuario inactivo")
        return JsonResponse(
            {"error": "Tu usuario está desactivado. Pedile a un administrador que lo vuelva a activar."},
            status=403,
        )

    # Login exitoso → limpiar contadores de intentos
    cache.delete(cache_key)
    cache.delete(clave_usuario)
    usuario.ultimo_ingreso = timezone.now()
    usuario.save(update_fields=["ultimo_ingreso"])
    registrar_ingreso(usuario, True, direccion=ip)

    refresh = _tokens(usuario)

    # Los tokens van solo en cookies HttpOnly (ADM-04), no en el cuerpo: el
    # navegador los manda solo y ningún script los puede leer.
    respuesta = JsonResponse({
        "status":   "ok",
        "rol":      usuario.rol,
        "nombre":   usuario.nombre,
        "permisos": get_permisos(usuario.rol),
    })
    return poner_cookies(respuesta, str(refresh.access_token), str(refresh))


# ========================================================
# API LOGOUT: borra las cookies de sesión (JavaScript no puede, son HttpOnly)
# ========================================================
@csrf_exempt
def api_logout(request):
    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido"}, status=405)
    return borrar_cookies(JsonResponse({"status": "ok"}))


# ========================================================
# API REST — Gestión de usuarios (requiere JWT + rol ADMIN)
# ========================================================
class EsAdmin(IsAuthenticated):
    message = "Solo los administradores pueden acceder a esta sección."

    def has_permission(self, request, view):
        return (
            super().has_permission(request, view)
            and getattr(request.user, 'rol', None) == 'ADMIN'
        )


class UsuarioAPIList(APIView):
    permission_classes = [EsAdmin]

    def get(self, request):
        # Activos primero; dentro de cada grupo, los más nuevos arriba
        usuarios = Usuario.objects.all().order_by("-activo", "-creado")
        data = [
            {
                "id":       u.id,
                "nombre":   u.nombre,
                "apellido": u.apellido,
                "username": u.username,
                "email":    u.email,
                "rol":      u.rol,
                "creado":   u.creado.strftime("%d/%m/%Y") if u.creado else "",
                "activo":   u.activo,
                "ultimo_ingreso": u.ultimo_ingreso.isoformat() if u.ultimo_ingreso else None,
                "soy_yo":   u.id == getattr(request.user, "id", None),
            }
            for u in usuarios
        ]
        return Response(data)

    def post(self, request):
        nombre   = request.data.get("nombre", "").strip()
        apellido = request.data.get("apellido", "").strip()
        username = request.data.get("username", "").strip().lower()
        password = request.data.get("password", "")
        rol      = request.data.get("rol", "SECRETARIA")
        email    = request.data.get("email", "").strip() or None

        roles_validos = [r[0] for r in ROLES]
        if not nombre or not apellido or not username or not password:
            return Response({"error": "Campos requeridos: nombre, apellido, username, password."}, status=400)
        error = error_contrasena(password)
        if error:
            return Response({"error": error}, status=400)
        if rol not in roles_validos:
            return Response({"error": "Rol inválido."}, status=400)
        if Usuario.objects.filter(username__iexact=username).exists():
            return Response({"error": f"El usuario '{username}' ya existe."}, status=400)
        if email and Usuario.objects.filter(email__iexact=email).exists():
            return Response({"error": f"Ya existe un usuario con el email '{email}'."}, status=400)

        usuario = Usuario.objects.create(
            nombre=nombre,
            apellido=apellido,
            username=username,
            email=email,
            password_hash=make_password(password),
            rol=rol,
        )
        registrar(request, 'ALTA', 'usuario',
                  f"Alta de usuario: {username} ({rol})", usuario.id)
        return Response({"id": usuario.id, "mensaje": f"Usuario '{username}' creado."}, status=201)


class UsuarioAPIDetail(APIView):
    permission_classes = [EsAdmin]

    def get_object(self, pk):
        return get_object_or_404(Usuario, pk=pk)

    def put(self, request, pk):
        usuario  = self.get_object(pk)
        nombre   = request.data.get("nombre", usuario.nombre).strip()
        apellido = request.data.get("apellido", usuario.apellido).strip()
        username = request.data.get("username", usuario.username).strip().lower()
        rol      = request.data.get("rol", usuario.rol)
        email    = request.data.get("email", usuario.email or "").strip() or None
        password = request.data.get("password", "")

        roles_validos = [r[0] for r in ROLES]
        if password:
            # Vacía = no se cambia (la contraseña guardada queda como está)
            error = error_contrasena(password)
            if error:
                return Response({"error": error}, status=400)
        if rol not in roles_validos:
            return Response({"error": "Rol inválido."}, status=400)
        # Repetidos: sin contar al propio usuario, así se puede corregir solo
        # mayúsculas y minúsculas (ERR-031).
        otros = Usuario.objects.exclude(pk=usuario.pk)
        if otros.filter(username__iexact=username).exists():
            return Response({"error": f"El usuario '{username}' ya existe."}, status=400)
        if email and otros.filter(email__iexact=email).exists():
            return Response({"error": f"Ya existe un usuario con el email '{email}'."}, status=400)
        es_uno_mismo = usuario.id == getattr(request.user, 'id', None)
        if es_uno_mismo and rol != usuario.rol:
            # ADM-11: nadie se cambia su propio rol (otro administrador puede)
            return Response({"error": "No podés cambiar tu propio rol. Pedíselo a otro administrador."}, status=400)
        if usuario.rol == 'ADMIN' and rol != 'ADMIN' and not _queda_otro_admin(usuario):
            return Response({"error": "No podés quitarle el rol de administrador al único administrador activo."}, status=400)

        # ADM-21: activar o desactivar (opcional en el pedido)
        activo = request.data.get("activo", usuario.activo)
        if not isinstance(activo, bool):
            activo = str(activo).lower() in ("1", "true", "si", "sí")
        if not activo and usuario.activo:
            error = _error_desactivar(request, usuario)
            if error:
                return Response({"error": error}, status=400)

        # El rol y los permisos viajan como claims en el JWT (y el refresh los
        # copia tal cual): sin cerrar la sesión, el usuario seguiría con el rol
        # viejo en el frontend (requiere_seccion, menú) hasta 7 días.
        rol_cambio = rol != usuario.rol
        # ADM-13: el registro dice qué cambió
        cambios = _cambios(usuario, {"nombre": nombre, "apellido": apellido, "usuario": username,
                                     "correo": email, "rol": rol, "activo": activo})
        if password:
            cambios.append("contraseña nueva")

        usuario.nombre   = nombre
        usuario.apellido = apellido
        usuario.username = username
        usuario.rol      = rol
        usuario.email    = email
        usuario.activo   = activo
        if password:
            usuario.password_hash = make_password(password)
        if password or rol_cambio or not activo:
            usuario.sesion_version += 1  # cierra cualquier sesión vieja de este usuario
        usuario.save()
        registrar(request, 'MODIFICACION', 'usuario',
                  (f"Modificación de usuario {usuario.username}: " + ("; ".join(cambios) or "sin cambios"))[:500], pk)
        return Response({"mensaje": "Usuario actualizado."})

    def delete(self, request, pk):
        """ADM-10: los usuarios no se borran: DELETE lo desactiva (no puede
        entrar, se cierra su sesión y sus acciones siguen en la auditoría).
        Se vuelve a activar con PUT {activo: true}."""
        usuario = self.get_object(pk)
        if not usuario.activo:
            return Response({"mensaje": "El usuario ya estaba desactivado."})
        error = _error_desactivar(request, usuario)
        if error:
            return Response({"error": error}, status=400)
        usuario.activo = False
        usuario.sesion_version += 1
        usuario.save(update_fields=["activo", "sesion_version"])
        registrar(request, 'BAJA', 'usuario', f"Usuario desactivado: {usuario.username}", pk)
        return Response({"mensaje": f"Listo. {usuario.username} quedó desactivado y ya no puede entrar."})

    def post(self, request, pk):
        """Forzar cierre de sesión: invalida todos los tokens ya emitidos."""
        usuario = self.get_object(pk)
        if usuario.id == getattr(request.user, 'id', None):
            # ADM-11: para cerrar la propia sesión está "Salir"
            return Response({"error": "Para cerrar tu propia sesión usá Salir."}, status=400)
        usuario.sesion_version += 1
        usuario.save(update_fields=["sesion_version"])
        registrar(request, 'MODIFICACION', 'usuario',
                  f"Sesión cerrada forzosamente: {usuario.username}", pk)
        return Response({"mensaje": f"Se cerró la sesión de '{usuario.username}'."})


def _queda_otro_admin(usuario):
    """ADM-11: hay al menos otro administrador activo además de `usuario`."""
    return Usuario.objects.filter(rol='ADMIN', activo=True).exclude(pk=usuario.pk).exists()


def _error_desactivar(request, usuario):
    if usuario.id == getattr(request.user, 'id', None):
        return "No podés desactivar tu propio usuario."
    if usuario.rol == 'ADMIN' and not _queda_otro_admin(usuario):
        return "No podés desactivar al único administrador activo."
    return None


def _cambios(usuario, nuevos):
    """Lista "campo: antes → después" de lo que cambia (ADM-13)."""
    actuales = {"nombre": usuario.nombre, "apellido": usuario.apellido, "usuario": usuario.username,
                "correo": usuario.email, "rol": usuario.rol, "activo": usuario.activo}
    texto = lambda v: ("sí" if v else "no") if isinstance(v, bool) else (v or "—")
    return [f"{campo}: {texto(actuales[campo])} → {texto(valor)}"
            for campo, valor in nuevos.items() if campo in actuales and actuales[campo] != valor]


# ========================================================
# RESETEO DE CONTRASEÑA POR EMAIL
# ========================================================
def _mensaje_generico_olvide():
    # Mismo texto exista o no el usuario/email — evita confirmar qué
    # cuentas existen en el sistema.
    return "Si el usuario existe y tiene un email configurado, te enviamos un correo con instrucciones."


def _enviar_email_reset(usuario, asunto, intro):
    """Manda el enlace para elegir contraseña. Devuelve (ok, error) de
    enviar_correo, que no lanza excepciones."""
    token = generar_token(usuario)
    link = f"{settings.FRONTEND_URL}/restablecer-password/?token={token}"   # .env (NUC-11)
    texto = (
        f"Hola {usuario.nombre},\n\n{intro}\n\n{link}\n\n"
        f"Este link vence en 1 hora. Si no lo pediste vos, ignorá este correo."
    )
    html = (
        f"<p>Hola {escape(usuario.nombre)},</p><p>{intro}</p>"
        f'<p><a href="{link}">Restablecer contraseña</a></p>'
        f"<p style='color:#888;font-size:0.85em;'>Este link vence en 1 hora. "
        f"Si no lo pediste vos, ignorá este correo.</p>"
    )
    return enviar_correo(usuario.email, asunto, texto, contenido_html=html)


@api_view(['POST'])
@permission_classes([AllowAny])
def password_olvide(request):
    """Paso 1 del flujo 'Olvidé mi contraseña' (sin sesión iniciada)."""
    ip = _ip_cliente(request)
    cache_key = f"reset_intentos_{ip}"
    intentos  = cache.get(cache_key, 0)
    if intentos >= MAX_PEDIDOS_RESET:
        return Response({"error": "Demasiados intentos. Probá de nuevo más tarde."}, status=429)
    cache.set(cache_key, intentos + 1, BLOQUEO_SEG)

    identificador = (request.data.get("identificador") or "").strip()
    if not identificador:
        return Response({"error": "Ingresá tu usuario o email."}, status=400)

    usuario = Usuario.objects.filter(username__iexact=identificador).first() \
        or Usuario.objects.filter(email__iexact=identificador).first()

    if usuario and usuario.email and usuario.activo:
        _enviar_email_reset(
            usuario,
            "Restablecer tu contraseña — SiGeCo",
            "Pediste restablecer tu contraseña. Hacé clic en el siguiente link para elegir una nueva:",
        )

    return Response({"mensaje": _mensaje_generico_olvide()})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def password_solicitar_cambio(request):
    """'Cambiar contraseña' desde Mi Cuenta, ya logueado."""
    usuario = request.user
    if not usuario.email:
        return Response(
            {"error": "Tu cuenta no tiene un email configurado. Pedile a un administrador que te lo cargue o que te resetee la contraseña directamente."},
            status=400,
        )
    ok, _error = _enviar_email_reset(
        usuario,
        "Confirmá el cambio de tu contraseña — SiGeCo",
        "Pediste cambiar tu contraseña. Hacé clic en el siguiente link para elegir una nueva:",
    )
    # Acá hay sesión: no hace falta ocultar el resultado como en "Olvidé mi
    # contraseña". Antes decía "Te enviamos" aunque el correo fallara (ERR-030).
    if not ok:
        return Response(
            {"error": "No se pudo enviar el correo. Probá de nuevo más tarde o pedile a un administrador que te cambie la contraseña."},
            status=502,
        )
    return Response({"mensaje": f"Te enviamos un link a {usuario.email} para completar el cambio."})


@api_view(['POST'])
@permission_classes([AllowAny])
def password_resetear(request):
    """Paso 2, común a ambos flujos: aplica la nueva contraseña con el token del email."""
    token    = (request.data.get("token") or "").strip()
    password = request.data.get("password") or ""

    if not token:
        return Response({"error": "Falta el token."}, status=400)
    error = error_contrasena(password)
    if error:
        return Response({"error": error}, status=400)

    usuario = validar_token(token)
    if not usuario:
        return Response({"error": "El link venció o no es válido. Pedí uno nuevo."}, status=400)

    usuario.password_hash = make_password(password)
    usuario.sesion_version += 1
    usuario.save(update_fields=["password_hash", "sesion_version"])
    # request.user acá es AnonymousUser (endpoint público, AllowAny) — registrar()
    # ya tolera eso (usuario_id queda null), pero se anota el username en la
    # descripción para no perder de quién fue.
    registrar(request, 'MODIFICACION', 'usuario',
              f"Contraseña restablecida por email: {usuario.username}", usuario.id)

    return Response({"mensaje": "Contraseña actualizada. Ya podés iniciar sesión."})


# ========================================================
# MI CUENTA
# ========================================================
@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def mi_cuenta(request):
    u = request.user
    if request.method == 'PUT':
        # ADM-23: cada uno corrige su nombre, apellido y correo. El usuario y
        # el rol los cambia un administrador.
        nombre   = (request.data.get("nombre") or "").strip()
        apellido = (request.data.get("apellido") or "").strip()
        email    = (request.data.get("email") or "").strip() or None
        errores = {}
        if not nombre:
            errores["nombre"] = "Escribí tu nombre."
        if not apellido:
            errores["apellido"] = "Escribí tu apellido."
        if email:
            from django.core.validators import validate_email
            from django.core.exceptions import ValidationError
            try:
                validate_email(email)
            except ValidationError:
                errores["email"] = "Revisá el correo: falta la @ o el dominio."
            else:
                if Usuario.objects.exclude(pk=u.pk).filter(email__iexact=email).exists():
                    errores["email"] = "Ese correo ya lo usa otro usuario."
        if errores:
            return Response({"error": "Revisá los datos marcados.", "errores": errores}, status=400)
        cambios = _cambios(u, {"nombre": nombre, "apellido": apellido, "correo": email})
        u.nombre, u.apellido, u.email = nombre, apellido, email
        u.actualizado = timezone.now()
        u.save(update_fields=["nombre", "apellido", "email", "actualizado"])
        registrar(request, 'MODIFICACION', 'usuario',
                  (f"Mi cuenta ({u.username}): " + ("; ".join(cambios) or "sin cambios"))[:500], u.id)
        return Response({"mensaje": "Listo. Tus datos quedaron guardados.",
                         "nombre": u.nombre, "apellido": u.apellido, "email": u.email})
    return Response({
        "nombre": u.nombre, "apellido": u.apellido, "username": u.username,
        "email": u.email, "rol": u.rol,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mi_contrasena(request):
    """ADM-20: cambiar la contraseña escribiendo la actual y la nueva, sin
    depender del correo. Cierra las otras sesiones del usuario y le deja una
    nueva en este navegador para que no tenga que volver a entrar."""
    u = request.user
    actual = request.data.get("actual") or ""
    nueva  = request.data.get("nueva") or ""

    clave = f"cambio_contrasena_{u.id}"
    intentos = cache.get(clave, 0)
    if intentos >= MAX_INTENTOS_USUARIO:
        return Response({"error": "Demasiados intentos con la contraseña actual. Probá en 5 minutos."}, status=429)
    if not check_password(actual, u.password_hash or ""):
        cache.set(clave, intentos + 1, BLOQUEO_SEG)
        return Response({"error": "La contraseña actual no es correcta.",
                         "errores": {"actual": "No es correcta."}}, status=400)
    error = error_contrasena(nueva)
    if error:
        return Response({"error": error, "errores": {"nueva": error}}, status=400)
    if check_password(nueva, u.password_hash):
        return Response({"error": "La nueva tiene que ser distinta de la actual.",
                         "errores": {"nueva": "Tiene que ser distinta de la actual."}}, status=400)
    cache.delete(clave)

    u.password_hash = make_password(nueva)
    u.sesion_version += 1
    u.save(update_fields=["password_hash", "sesion_version"])
    registrar(request, 'MODIFICACION', 'usuario', f"Contraseña cambiada desde Mi cuenta: {u.username}", u.id)

    refresh = _tokens(u)
    respuesta = Response({"mensaje": "Listo. Cambiaste tu contraseña; tus otras sesiones se cerraron."})
    return poner_cookies(respuesta, str(refresh.access_token), str(refresh))


# ========================================================
# MATRIZ DE PERMISOS (solo lectura)
# ========================================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def permisos_matriz(request):
    if getattr(request.user, 'rol', None) != 'ADMIN':
        return Response({"error": "Solo los administradores pueden ver esta sección."}, status=403)

    todas_las_secciones = sorted({s for secciones in PERMISOS_POR_ROL.values() for s in secciones})
    return Response({
        "roles":     [r[0] for r in ROLES],
        "secciones": todas_las_secciones,
        "matriz":    PERMISOS_POR_ROL,
    })


# ========================================================
# BACKUP DE LA BASE DE DATOS
# ========================================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def generar_backup(request):
    if getattr(request.user, 'rol', None) != 'ADMIN':
        return Response({"error": "Solo los administradores pueden generar un backup."}, status=403)

    # ADM-05: el volcado va a un archivo temporal (no a memoria) y la
    # contraseña de la base no pasa por la línea de comandos (usuarios/backup.py).
    import tempfile
    from django.http import FileResponse
    from .backup import ErrorBackup, volcar

    archivo = tempfile.TemporaryFile()   # se borra solo al cerrarse
    try:
        volcar(archivo)
    except ErrorBackup as e:
        archivo.close()
        return Response({"error": str(e)}, status=500)

    registrar(request, 'MODIFICACION', 'sistema', "Backup de la base de datos generado", None)

    archivo.seek(0)
    nombre_archivo = f"sigeco_backup_{timezone.localtime().strftime('%Y%m%d_%H%M%S')}.sql"
    return FileResponse(archivo, as_attachment=True, filename=nombre_archivo,
                        content_type='application/sql')


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def backup_estado(request):
    """Estado del backup automático para la pantalla de Configuración (ADM-06)."""
    if getattr(request.user, 'rol', None) != 'ADMIN':
        return Response({"error": "Solo los administradores pueden ver esto."}, status=403)
    from .backup import estado
    return Response(estado())