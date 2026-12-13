"""
Alumnos que pidieron no recibir mensajes (MSJ-18).

Cada correo de Mensajería lleva al pie un enlace firmado. Quien lo abre ve una
página que pide confirmar; recién al confirmar (POST) queda la baja. Así un
programa que revise los enlaces del correo (antivirus, vista previa) no da de
baja a nadie por abrirlo.

El personal también puede dar de baja o volver a habilitar a un alumno desde
su ficha. Los alumnos dados de baja no reciben ningún envío de Mensajería; los
comprobantes de pago de Cobros siguen saliendo.
"""
from django.conf import settings
from django.core import signing

from .models import BajaMensajeria

SALT = 'mensajes.baja'
MOTIVO_BAJA = 'El alumno pidió no recibir mensajes.'


def token_baja(alumno_id):
    return signing.dumps({'a': int(alumno_id)}, salt=SALT)


def alumno_del_token(token):
    """Id del alumno del enlace, o None si el enlace no es válido."""
    try:
        return int(signing.loads(token, salt=SALT)['a'])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None


def url_baja(alumno_id):
    return f"{settings.BACKEND_URL}/mensajes/baja/{token_baja(alumno_id)}/"


def tiene_baja(alumno_id):
    return BajaMensajeria.objects.filter(alumno_id=alumno_id).exists()


def ids_con_baja(ids_alumnos=None):
    qs = BajaMensajeria.objects.all()
    if ids_alumnos is not None:
        qs = qs.filter(alumno_id__in=list(ids_alumnos))
    return set(qs.values_list('alumno_id', flat=True))


def dar_de_baja(alumno_id, origen, registrado_por=''):
    """Devuelve (baja, creada)."""
    return BajaMensajeria.objects.get_or_create(
        alumno_id=alumno_id, defaults={'origen': origen, 'registrado_por': registrado_por},
    )


def volver_a_habilitar(alumno_id):
    """Devuelve True si el alumno tenía la baja."""
    borrados, _ = BajaMensajeria.objects.filter(alumno_id=alumno_id).delete()
    return bool(borrados)
