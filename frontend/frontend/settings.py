from pathlib import Path
import sys
import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR        = Path(__file__).resolve().parent.parent
SIGECO_ROOT_DIR = BASE_DIR.parent

if str(SIGECO_ROOT_DIR) not in sys.path:
    sys.path.append(str(SIGECO_ROOT_DIR))

# =====================================================
# SEGURIDAD
# =====================================================
SECRET_KEY = os.environ.get('SECRET_KEY')
DEBUG       = os.environ.get('DEBUG', 'False') == 'True'

# Direcciones (NUC-11): para instalarlo en otra máquina se cambian en el .env.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h.strip()]
# Dirección del backend que usa el navegador (window.API_BASE en las plantillas)
BACKEND_URL = os.environ.get('BACKEND_URL', 'http://127.0.0.1:8000').rstrip('/')

# HTTPS (NUC-12): igual que en el backend. HTTPS=True en el .env cuando se
# sirva por https; DETRAS_DE_PROXY=True si el https lo atiende un proxy.
if os.environ.get('HTTPS', 'False') == 'True':
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE    = True
    SECURE_SSL_REDIRECT   = os.environ.get('REDIRIGIR_A_HTTPS', 'True') == 'True'
    SECURE_HSTS_SECONDS   = int(os.environ.get('HSTS_SEGUNDOS', '3600'))
    if os.environ.get('DETRAS_DE_PROXY', 'False') == 'True':
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    # HSTS solo para este dominio y sin lista de precarga (ver backend)
    SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021']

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
    'corsheaders',

    'cobros_front',
    'alumnos_front',
    'carreras_front',
    'usuarios_front',
    'mensajes_front',

    'backend.ctacte',
    'backend.alumnos',
    'backend.carreras',
    'backend.usuarios',
    'backend.reportes',
    'backend.valores',
    'backend.geografia',
]

# =====================================================
# MIDDLEWARE — incluye protección de rutas por token
# =====================================================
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
    'frontend.middleware.TokenCookieMiddleware',   # protección server-side
    'frontend.middleware.AdminRouteMiddleware',    # bloquea /administracion/ sin cookie
]

ROOT_URLCONF = 'frontend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'shared' / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'frontend.contexto.direcciones',
            ],
        },
    },
]

WSGI_APPLICATION = 'frontend.wsgi.application'

# =====================================================
# BASE DE DATOS
# =====================================================
DATABASES = {
    'default': {
        'ENGINE':   'django.db.backends.mysql',
        'NAME':     os.environ.get('DB_NAME',     'SiGeCoDB'),
        'USER':     os.environ.get('DB_USER',     'backend_user'),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''),
        'HOST':     os.environ.get('DB_HOST',     '127.0.0.1'),
        'PORT':     os.environ.get('DB_PORT',     '3306'),
        'OPTIONS':  {'charset': 'utf8mb4'},
    }
}

# =====================================================
# ARCHIVOS ESTÁTICOS
# =====================================================
STATIC_URL  = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'shared' / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# WhiteNoise los toma directo de STATICFILES_DIRS y de cada app: no hace falta
# correr collectstatic al instalar ni al actualizar el código.
WHITENOISE_USE_FINDERS = True

# Logs (NUC-16): avisos y errores (PDF, fichas) en frontend/logs/frontend.log,
# rota solo (5 MB x 5). LOG_DIR en el .env para cambiar la carpeta.
LOG_DIR = Path(os.environ.get('LOG_DIR', str(BASE_DIR / 'logs')))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'linea': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}},
    'handlers': {
        'consola': {'class': 'logging.StreamHandler', 'formatter': 'linea'},
        'archivo': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'frontend.log'),
            'maxBytes': 5 * 1024 * 1024, 'backupCount': 5,
            'encoding': 'utf-8', 'formatter': 'linea',
        },
    },
    'root': {'handlers': ['consola', 'archivo'], 'level': 'WARNING'},
}

# =====================================================
# CORS — solo acepta requests internos
# =====================================================
CORS_ALLOWED_ORIGINS = [o.strip().rstrip('/') for o in os.environ.get(
    'CORS_ALLOWED_ORIGINS', 'http://localhost:8000,http://127.0.0.1:8000').split(',') if o.strip()]
CORS_ALLOW_CREDENTIALS = True

# =====================================================
# LOCALIZACIÓN
# =====================================================
LANGUAGE_CODE = 'es-ar'
TIME_ZONE     = 'America/Argentina/Buenos_Aires'
USE_I18N = True
USE_TZ   = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'