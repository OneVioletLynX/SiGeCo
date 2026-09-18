import subprocess

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.contrib.auth.hashers import check_password, make_password
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse, HttpResponse
from django.core.cache import cache
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.decorators import api_view, permission_classes
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
import json

from .models import Usuario, ROLES
from .password_reset import generar_token, validar_token
from backend.permisos import get_permisos, PERMISOS_POR_ROL
from auditoria.models import registrar
from mensajes.enviar_correo import enviar_correo

# Intentos máximos de login por IP antes de bloquear
MAX_INTENTOS  = 5
BLOQUEO_SEG   = 300  # 5 minutos

FRONTEND_URL = "http://127.0.0.1:8001"


# ========================================================
# API LOGIN con rate limiting por IP
# ========================================================
@csrf_exempt
def api_login(request):
    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido"}, status=405)

    ip = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR', 'unknown'))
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

    try:
        usuario = Usuario.objects.get(username__iexact=username)
    except Usuario.DoesNotExist:
        # Incrementar intentos aunque el usuario no exista
        cache.set(cache_key, intentos + 1, BLOQUEO_SEG)
        return JsonResponse({"error": "Usuario o contraseña incorrectos"}, status=401)

    raw_pass = usuario.password_hash
    if raw_pass.startswith("pbkdf2_"):
        valido = check_password(password, raw_pass)
    else:
        valido = (password == raw_pass)
        if valido:
            usuario.password_hash = make_password(password)
            usuario.save(update_fields=["password_hash"])

    if not valido:
        cache.set(cache_key, intentos + 1, BLOQUEO_SEG)
        return JsonResponse({"error": "Usuario o contraseña incorrectos"}, status=401)

    # Login exitoso → limpiar contador de intentos
    cache.delete(cache_key)

    refresh = RefreshToken()
    refresh["usuario_id"]     = usuario.id
    refresh["usuario_nombre"] = usuario.nombre
    refresh["rol"]            = usuario.rol
    refresh["permisos"]       = get_permisos(usuario.rol)
    refresh["sesion_version"] = usuario.sesion_version

    return JsonResponse({
        "status":   "ok",
        "rol":      usuario.rol,
        "nombre":   usuario.nombre,
        "permisos": get_permisos(usuario.rol),
        "access":   str(refresh.access_token),
        "refresh":  str(refresh),
    })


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
        usuarios = Usuario.objects.all().order_by("-creado")
        data = [
            {
                "id":       u.id,
                "nombre":   u.nombre,
                "apellido": u.apellido,
                "username": u.username,
                "email":    u.email,
                "rol":      u.rol,
                "creado":   u.creado.strftime("%d/%m/%Y") if u.creado else "",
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
        if rol not in roles_validos:
            return Response({"error": "Rol inválido."}, status=400)
        if (
            usuario.username != username
            and Usuario.objects.filter(username__iexact=username).exists()
        ):
            return Response({"error": f"El usuario '{username}' ya existe."}, status=400)
        if (
            email
            and email != usuario.email
            and Usuario.objects.filter(email__iexact=email).exists()
        ):
            return Response({"error": f"Ya existe un usuario con el email '{email}'."}, status=400)
        if (
            usuario.rol == 'ADMIN'
            and rol != 'ADMIN'
            and Usuario.objects.filter(rol='ADMIN').count() == 1
        ):
            return Response({"error": "No podés quitarle el rol de administrador al único admin del sistema."}, status=400)

        usuario.nombre   = nombre
        usuario.apellido = apellido
        usuario.username = username
        usuario.rol      = rol
        usuario.email    = email
        if password:
            usuario.password_hash = make_password(password)
            usuario.sesion_version += 1  # cierra cualquier sesión vieja de este usuario
        usuario.save()
        registrar(request, 'MODIFICACION', 'usuario',
                  f"Modificación de usuario: {usuario.username}", pk)
        return Response({"mensaje": "Usuario actualizado."})

    def delete(self, request, pk):
        usuario = self.get_object(pk)
        if usuario.rol == 'ADMIN':
            return Response({"error": "No podés eliminar a un administrador."}, status=400)
        username_guardado = usuario.username
        usuario.delete()
        registrar(request, 'BAJA', 'usuario',
                  f"Eliminación de usuario: {username_guardado}", pk)
        return Response({"mensaje": "Usuario eliminado."}, status=204)

    def post(self, request, pk):
        """Forzar cierre de sesión: invalida todos los tokens ya emitidos."""
        usuario = self.get_object(pk)
        usuario.sesion_version += 1
        usuario.save(update_fields=["sesion_version"])
        registrar(request, 'MODIFICACION', 'usuario',
                  f"Sesión cerrada forzosamente: {usuario.username}", pk)
        return Response({"mensaje": f"Se cerró la sesión de '{usuario.username}'."})


# ========================================================
# RESETEO DE CONTRASEÑA POR EMAIL
# ========================================================
def _mensaje_generico_olvide():
    # Mismo texto exista o no el usuario/email — evita confirmar qué
    # cuentas existen en el sistema.
    return "Si el usuario existe y tiene un email configurado, te enviamos un correo con instrucciones."


def _enviar_email_reset(usuario, asunto, intro):
    token = generar_token(usuario)
    link = f"{FRONTEND_URL}/restablecer-password/?token={token}"
    texto = (
        f"Hola {usuario.nombre},\n\n{intro}\n\n{link}\n\n"
        f"Este link vence en 1 hora. Si no lo pediste vos, ignorá este correo."
    )
    html = (
        f"<p>Hola {usuario.nombre},</p><p>{intro}</p>"
        f'<p><a href="{link}">Restablecer contraseña</a></p>'
        f"<p style='color:#888;font-size:0.85em;'>Este link vence en 1 hora. "
        f"Si no lo pediste vos, ignorá este correo.</p>"
    )
    enviar_correo(usuario.email, asunto, texto, contenido_html=html)


@api_view(['POST'])
@permission_classes([AllowAny])
def password_olvide(request):
    """Paso 1 del flujo 'Olvidé mi contraseña' (sin sesión iniciada)."""
    ip = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR', 'unknown'))
    cache_key = f"reset_intentos_{ip}"
    intentos  = cache.get(cache_key, 0)
    if intentos >= MAX_INTENTOS:
        return Response({"error": "Demasiados intentos. Probá de nuevo más tarde."}, status=429)
    cache.set(cache_key, intentos + 1, BLOQUEO_SEG)

    identificador = (request.data.get("identificador") or "").strip()
    if not identificador:
        return Response({"error": "Ingresá tu usuario o email."}, status=400)

    usuario = Usuario.objects.filter(username__iexact=identificador).first() \
        or Usuario.objects.filter(email__iexact=identificador).first()

    if usuario and usuario.email:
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
    _enviar_email_reset(
        usuario,
        "Confirmá el cambio de tu contraseña — SiGeCo",
        "Pediste cambiar tu contraseña. Hacé clic en el siguiente link para elegir una nueva:",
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
    if len(password) < 8:
        return Response({"error": "La contraseña debe tener al menos 8 caracteres."}, status=400)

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
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def mi_cuenta(request):
    u = request.user
    return Response({
        "nombre": u.nombre, "apellido": u.apellido, "username": u.username,
        "email": u.email, "rol": u.rol,
    })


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

    db = settings.DATABASES['default']
    mysqldump_bin = getattr(settings, 'MYSQLDUMP_PATH', 'mysqldump')

    comando = [
        mysqldump_bin,
        f"--host={db['HOST'] or '127.0.0.1'}",
        f"--port={db['PORT'] or '3306'}",
        f"--user={db['USER']}",
        f"--password={db['PASSWORD']}",
        "--single-transaction",
        "--routines",
        db['NAME'],
    ]

    try:
        resultado = subprocess.run(comando, capture_output=True, timeout=120)
    except FileNotFoundError:
        return Response(
            {"error": f"No se encontró el ejecutable de mysqldump ('{mysqldump_bin}'). "
                      f"Configurá MYSQLDUMP_PATH en el .env con la ruta completa."},
            status=500,
        )
    except subprocess.TimeoutExpired:
        return Response({"error": "El backup tardó demasiado y se canceló."}, status=504)

    if resultado.returncode != 0:
        return Response(
            {"error": f"mysqldump falló: {resultado.stderr.decode(errors='replace')[:500]}"},
            status=500,
        )

    registrar(request, 'MODIFICACION', 'sistema', "Backup de la base de datos generado", None)

    nombre_archivo = f"sigeco_backup_{timezone.now().strftime('%Y%m%d_%H%M%S')}.sql"
    response = HttpResponse(resultado.stdout, content_type='application/sql')
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response