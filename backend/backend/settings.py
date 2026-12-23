from pathlib import Path
from datetime import timedelta
import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# =====================================================
# SEGURIDAD — valores desde variables de entorno
# =====================================================
SECRET_KEY = os.environ.get('SECRET_KEY')
DEBUG       = os.environ.get('DEBUG', 'False') == 'True'

# Direcciones (NUC-11): para instalarlo en otra máquina se cambian en el .env,
# no en el código. Listas separadas por coma.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h.strip()]
# Dirección del frontend: a dónde redirigen las rutas viejas y los enlaces de los correos
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://127.0.0.1:8001').rstrip('/')

# =====================================================
# APLICACIONES INSTALADAS
# =====================================================
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',

    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',

    'geografia',
    'alumnos',
    'carreras',
    'valores',
    'ctacte',
    'usuarios',
    'mensajes',
    'reportes',
    'config',
    'auditoria',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Sirve los archivos estáticos también con DEBUG=False (servidor waitress, servidor.py)
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'backend.middleware.RolMiddleware',
]

ROOT_URLCONF = 'backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'backend.wsgi.application'

# =====================================================
# BASE DE DATOS
# =====================================================
DATABASES = {
    'default': {
        'ENGINE':   'django.db.backends.mysql',
        'NAME':     os.environ.get('DB_NAME',     'sigecodb'),
        'USER':     os.environ.get('DB_USER',     'backend_user'),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''),
        'HOST':     os.environ.get('DB_HOST',     '127.0.0.1'),
        'PORT':     os.environ.get('DB_PORT',     '3306'),
        'OPTIONS':  {'charset': 'utf8mb4'},
    }
}

# =====================================================
# REST FRAMEWORK + JWT
# =====================================================
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        # Autenticación JWT que busca en usuarios_usuario, no en auth_user
        'backend.authentication.UsuarioJWTAuthentication',
    ),
    # JSON solo como objeto (backend/parsers.py); formularios y archivos igual que antes
    'DEFAULT_PARSER_CLASSES': (
        'backend.parsers.ObjetoJSONParser',
        'rest_framework.parsers.FormParser',
        'rest_framework.parsers.MultiPartParser',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
        'backend.permissions.TienePermisoRol',
    ),
    # Límite de pedidos (NUC-17): solo para frenar abusos. Antes 1000/hora por
    # usuario (una secretaria con varias pestañas podía llegar) y 20/hora sin
    # sesión por IP, que incluía renovar la sesión: una oficina detrás de una
    # sola IP quedaba afuera. Renovar tiene su propio límite ('renovar').
    # Se cuentan en la memoria del proceso (se reinician con el servidor).
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon':    os.environ.get('LIMITE_SIN_SESION', '200/hour'),
        'user':    os.environ.get('LIMITE_POR_USUARIO', '10000/hour'),
        'renovar': os.environ.get('LIMITE_RENOVAR', '600/hour'),
    },
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME':    timedelta(hours=8),
    'REFRESH_TOKEN_LIFETIME':   timedelta(days=7),
    'ROTATE_REFRESH_TOKENS':    True,
    'BLACKLIST_AFTER_ROTATION': False,
    'USER_ID_FIELD':  'id',
    'USER_ID_CLAIM':  'usuario_id',
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
}

# Los tokens viajan en cookies HttpOnly (usuarios/cookies_sesion.py, ADM-04).
# Con HTTPS=True (abajo) se marcan Secure solas; SESION_COOKIE_SEGURA la fuerza aparte.
_HTTPS = os.environ.get('HTTPS', 'False') == 'True'
SESION_COOKIE_SEGURA = os.environ.get('SESION_COOKIE_SEGURA', str(_HTTPS)) == 'True'

# =====================================================
# HTTPS (NUC-12): en producción, con el sistema servido por https, poner
# HTTPS=True en el .env: cookies solo por https, redirección de http a https
# y HSTS. Si el https lo atiende un proxy adelante (IIS, Caddy, nginx), poner
# también DETRAS_DE_PROXY=True para que Django sepa que el pedido llegó cifrado.
# En local queda apagado (es http).
# =====================================================
# Proxy de confianza adelante: también decide de dónde se toma la dirección
# del cliente para el límite de intentos de login (usuarios/views.py).
DETRAS_DE_PROXY = os.environ.get('DETRAS_DE_PROXY', 'False') == 'True'

if _HTTPS:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE    = True
    SECURE_SSL_REDIRECT   = os.environ.get('REDIRIGIR_A_HTTPS', 'True') == 'True'
    SECURE_HSTS_SECONDS   = int(os.environ.get('HSTS_SEGUNDOS', '3600'))
    if DETRAS_DE_PROXY:
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    # HSTS solo para este dominio y sin lista de precarga: el dominio del
    # instituto puede tener otros sitios que no son https.
    SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021']

# =====================================================
# CORS — solo acepta requests del frontend
# =====================================================
CORS_ALLOWED_ORIGINS = [o.strip().rstrip('/') for o in os.environ.get(
    'CORS_ALLOWED_ORIGINS', 'http://localhost:8001,http://127.0.0.1:8001').split(',') if o.strip()]
CORS_ALLOW_CREDENTIALS = True
# Para que el frontend lea el nombre de los archivos que descarga (backup)
CORS_EXPOSE_HEADERS = ['Content-Disposition']
# CORS_ALLOW_ALL_ORIGINS eliminado — era un agujero de seguridad

# =====================================================
# INTERNACIONALIZACIÓN
# =====================================================
LANGUAGE_CODE = 'es-ar'
TIME_ZONE     = 'America/Argentina/Buenos_Aires'
USE_I18N = True
USE_TZ   = True

# =====================================================
# ARCHIVOS ESTÁTICOS
# =====================================================
STATIC_URL  = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
# WhiteNoise los toma directo de las carpetas static de cada app: no hace falta
# correr collectstatic al instalar ni al actualizar el código.
WHITENOISE_USE_FINDERS = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# =====================================================
# EMAIL
# =====================================================
EMAIL_BACKEND       = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST          = 'smtp.gmail.com'
EMAIL_PORT          = 587
EMAIL_USE_TLS       = True
EMAIL_HOST_USER     = os.environ.get('EMAIL_HOST_USER',     '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL  = EMAIL_HOST_USER
# Nombre con el que salen los correos de Mensajería ("Centro Universitario <cuenta@gmail.com>").
# Vacío: el nombre del instituto cargado en Administración > Configuración (MSJ-02).
EMAIL_REMITENTE_NOMBRE = os.environ.get('EMAIL_REMITENTE_NOMBRE', '').strip()

# Dirección pública de este backend: la usa el enlace "no quiero recibir más
# mensajes" que va al pie de cada correo (MSJ-18).
BACKEND_URL = os.environ.get('BACKEND_URL', 'http://127.0.0.1:8000').rstrip('/')

# Archivos adjuntos de Mensajería (MSJ-17). No se publican: se descargan con
# sesión desde la API. La carpeta por defecto está en .gitignore.
MEDIA_ROOT = os.environ.get('ADJUNTOS_DIR', str(BASE_DIR / 'adjuntos'))

# WhatsApp automático por Twilio (opcional). Sin estas tres variables en .env,
# los WhatsApp se envían de forma asistida desde la pantalla (ver mensajes/enviar_whatsapp.py).
TWILIO_ACCOUNT_SID     = os.environ.get('TWILIO_ACCOUNT_SID', '')
TWILIO_AUTH_TOKEN      = os.environ.get('TWILIO_AUTH_TOKEN', '')
TWILIO_WHATSAPP_NUMBER = os.environ.get('TWILIO_WHATSAPP_NUMBER', '')   # ej: +14155238886

# Lista blanca de destinatarios (ver mensajes/lista_blanca.py). Con valores,
# correo y WhatsApp solo salen hacia esas direcciones y números. Vacía: sin restricción.
MENSAJERIA_SOLO_A = [
    v.strip() for v in os.environ.get('MENSAJERIA_SOLO_A', '').split(',') if v.strip()
]

# Backup de la base de datos (Administración) — ruta al ejecutable mysqldump.
MYSQLDUMP_PATH = os.environ.get('MYSQLDUMP_PATH', 'mysqldump')

# Backup automático diario (usuarios/backup.py, ADM-06). Por defecto, fuera
# del repo: <carpeta que contiene el repo>/respaldos/automaticos.
# BACKUP_DIR vacío en el .env = desactivado.
BACKUP_DIR       = os.environ.get('BACKUP_DIR', str(BASE_DIR.parent.parent / 'respaldos' / 'automaticos'))
BACKUP_CONSERVAR = int(os.environ.get('BACKUP_CONSERVAR', '14'))
BACKUP_TIMEOUT   = int(os.environ.get('BACKUP_TIMEOUT', '1800'))

# =====================================================
# LOGS (NUC-16): errores del servidor, de las tareas de fondo y de la
# auditoría quedan en un archivo que rota solo (5 MB x 5). Carpeta: LOG_DIR
# del .env, o backend/logs (los .log no se versionan).
# =====================================================
LOG_DIR = Path(os.environ.get('LOG_DIR', str(BASE_DIR / 'logs')))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'linea': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'},
    },
    'handlers': {
        'consola': {'class': 'logging.StreamHandler', 'formatter': 'linea'},
        'archivo': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'backend.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'encoding': 'utf-8',
            'formatter': 'linea',
        },
    },
    'root': {'handlers': ['consola', 'archivo'], 'level': 'INFO'},
    'loggers': {
        # Django: solo avisos y errores (los 500 traen la traza completa)
        'django': {'handlers': ['consola', 'archivo'], 'level': 'WARNING', 'propagate': False},
    },
}

# ADM-07: caché en archivos para que los contadores de intentos de login y
# los límites de pedidos sobrevivan a un reinicio del servidor (en memoria se
# perdían). Carpeta configurable con CACHE_DIR; por defecto backend/cache/
# (fuera de git).
CACHES = {
    'default': {
        'BACKEND': 'backend.cache_archivos.CacheEnArchivos',   # FileBasedCache que tolera Windows
        'LOCATION': os.getenv('CACHE_DIR') or str(BASE_DIR / 'cache'),
        'TIMEOUT': 3600,
        'OPTIONS': {'MAX_ENTRIES': 5000},
    }
}