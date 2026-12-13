"""Backup de la base (ADM-05, ADM-06).

- `volcar(destino)`: corre mysqldump escribiendo directo en un archivo abierto
  (no arma el volcado en memoria). La contraseña va en un archivo temporal de
  credenciales (`--defaults-extra-file`) que se borra al terminar: antes iba
  en la línea de comandos, visible para cualquier proceso de la máquina.
- `backup_automatico(hoy)`: una copia por día en BACKUP_DIR, guarda las
  últimas BACKUP_CONSERVAR y deja registrada la corrida (EstadoTarea, clave
  'backup') para poder avisar en Configuración si falló o dejó de correr.
  Lo llama una vez por día el hilo de ctacte.apps.

Configuración (backend/.env, todas opcionales):
  MYSQLDUMP_PATH     ruta de mysqldump (si no está en el PATH)
  BACKUP_DIR         carpeta de las copias automáticas; vacía = desactivado.
                     Por defecto: la carpeta `respaldos/automaticos` al lado
                     del repo (fuera de él).
  BACKUP_CONSERVAR   cuántas copias diarias se guardan (14)
  BACKUP_TIMEOUT     segundos máximos de un volcado (1800)

Restaurar una copia (con el sistema detenido):
  mysql -u <usuario> -p <base> < sigeco_AAAAMMDD.sql
"""
import logging
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

CLAVE_TAREA = "backup"
PREFIJO = "sigeco_"


class ErrorBackup(Exception):
    pass


def _credenciales_temporales(db):
    """Archivo [client] con usuario y contraseña, legible solo por este
    usuario de Windows. Devuelve su ruta; quien llama lo borra."""
    fd, ruta = tempfile.mkstemp(prefix="sigeco_cred_", suffix=".cnf")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("[client]\n")
        f.write(f"user={db['USER']}\n")
        clave = (db["PASSWORD"] or "").replace("\\", "\\\\").replace('"', '\\"')
        f.write(f'password="{clave}"\n')
        f.write(f"host={db['HOST'] or '127.0.0.1'}\n")
        f.write(f"port={db['PORT'] or '3306'}\n")
    return ruta


def comando_mysqldump(ruta_credenciales):
    db = settings.DATABASES["default"]
    return [
        getattr(settings, "MYSQLDUMP_PATH", "mysqldump"),
        f"--defaults-extra-file={ruta_credenciales}",   # tiene que ir primero
        "--single-transaction",
        "--routines",
        db["NAME"],
    ]


def volcar(salida):
    """Escribe el volcado en `salida` (archivo abierto en binario).
    Lanza ErrorBackup con un mensaje para el usuario si algo falla."""
    db = settings.DATABASES["default"]
    timeout = int(getattr(settings, "BACKUP_TIMEOUT", 1800))
    ruta_cred = _credenciales_temporales(db)
    try:
        try:
            r = subprocess.run(comando_mysqldump(ruta_cred), stdout=salida,
                               stderr=subprocess.PIPE, timeout=timeout)
        except FileNotFoundError:
            raise ErrorBackup("No se encontró el ejecutable de mysqldump. "
                              "Configurá MYSQLDUMP_PATH en el .env con la ruta completa.")
        except subprocess.TimeoutExpired:
            raise ErrorBackup(f"El backup tardó más de {timeout // 60} minutos y se canceló.")
        if r.returncode != 0:
            detalle = r.stderr.decode(errors="replace").strip()[:300]
            raise ErrorBackup(f"mysqldump falló: {detalle}")
    finally:
        try:
            os.remove(ruta_cred)
        except OSError:
            pass


def carpeta_backups():
    carpeta = getattr(settings, "BACKUP_DIR", "")
    return Path(carpeta) if carpeta else None


def backup_automatico(hoy=None):
    """Una copia por día. Devuelve la ruta creada, None si ya estaba o si
    está desactivado. Nunca lanza: registra el resultado en EstadoTarea."""
    carpeta = carpeta_backups()
    if carpeta is None:
        return None
    hoy = hoy or date.today()
    destino = carpeta / f"{PREFIJO}{hoy:%Y%m%d}.sql"
    if destino.exists():
        return None
    parcial = destino.with_suffix(".sql.parcial")
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        with open(parcial, "wb") as f:
            volcar(f)
        os.replace(parcial, destino)
        borradas = limpiar_viejas(carpeta)
        tam = f"{destino.stat().st_size / 1_048_576:.1f}".replace(".", ",")
        _registrar(True, f"{destino.name} ({tam} MB)" + (f"; se borraron {borradas} viejas" if borradas else ""))
        return destino
    except Exception as e:
        try:
            parcial.unlink(missing_ok=True)
        except OSError:
            pass
        mensaje = str(e) if isinstance(e, ErrorBackup) else f"Error inesperado: {e}"
        logger.exception("Backup automático falló")
        _registrar(False, mensaje)
        return None


def limpiar_viejas(carpeta):
    conservar = max(1, int(getattr(settings, "BACKUP_CONSERVAR", 14)))
    copias = sorted(carpeta.glob(f"{PREFIJO}????????.sql"))
    viejas = copias[:-conservar]
    for v in viejas:
        v.unlink()
    return len(viejas)


def _registrar(ok, detalle):
    try:
        from ctacte.models import EstadoTarea
        EstadoTarea.objects.update_or_create(
            clave=CLAVE_TAREA,
            defaults={"ultima_ejecucion": timezone.now(), "ok": ok, "detalle": str(detalle)[:255]},
        )
    except Exception:
        logger.exception("No se pudo registrar el estado del backup")


def estado():
    """Para la pantalla de Configuración."""
    from ctacte.models import EstadoTarea
    carpeta = carpeta_backups()
    tarea = EstadoTarea.objects.filter(clave=CLAVE_TAREA).first()
    copias = sorted(carpeta.glob(f"{PREFIJO}????????.sql")) if carpeta and carpeta.exists() else []

    def _resumen(ruta):
        # La fecha sale del nombre (sigeco_AAAAMMDD.sql); el tamaño, del archivo.
        d = ruta.stem[len(PREFIJO):]
        try:
            mb = f"{ruta.stat().st_size / 1_048_576:.1f}".replace(".", ",") + " MB"
        except OSError:
            mb = ""
        return {"fecha": f"{d[6:8]}/{d[4:6]}/{d[0:4]}", "tamano": mb}

    return {
        "activo": carpeta is not None,
        "carpeta": str(carpeta) if carpeta else "",
        "conservar": int(getattr(settings, "BACKUP_CONSERVAR", 14)),
        "copias": len(copias),
        "ultima_copia": copias[-1].name if copias else None,
        # Las últimas 5, de la más nueva a la más vieja (para la tabla de Configuración).
        "ultimas": [_resumen(c) for c in reversed(copias[-5:])],
        "ultima_ejecucion": timezone.localtime(tarea.ultima_ejecucion).strftime("%d/%m/%Y %H:%M")
                            if tarea and tarea.ultima_ejecucion else None,
        "ok": tarea.ok if tarea else None,
        "detalle": tarea.detalle if tarea else "",
    }
