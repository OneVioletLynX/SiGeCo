import logging

from django.db import models

logger = logging.getLogger(__name__)


class RegistroAuditoria(models.Model):
    ACCIONES = [
        ('ALTA',         'Alta'),
        ('MODIFICACION', 'Modificación'),
        ('BAJA',         'Baja'),
        ('COBRO',        'Cobro'),
        ('ANULACION',    'Anulación'),        # ADM-26: anulación de un cobro
        ('INGRESO',      'Ingreso'),          # ADM-22: entrada al sistema
        ('INGRESO_FALLIDO', 'Ingreso fallido'),
    ]

    usuario_id     = models.IntegerField(null=True, blank=True)
    usuario_nombre = models.CharField(max_length=200, blank=True)
    accion         = models.CharField(max_length=20, choices=ACCIONES)
    entidad        = models.CharField(max_length=50)
    entidad_id     = models.IntegerField(null=True, blank=True)
    descripcion    = models.CharField(max_length=500)
    fecha          = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y %H:%M} — {self.accion} {self.entidad}: {self.descripcion}"


def registrar(request, accion, entidad, descripcion, entidad_id=None):
    uid    = getattr(request.user, 'id', None)
    nombre = ""
    if uid:
        u      = request.user
        nombre = f"{getattr(u, 'nombre', '')} {getattr(u, 'apellido', '')}".strip()
        if not nombre:
            nombre = getattr(u, 'username', '')
    try:
        RegistroAuditoria.objects.create(
            usuario_id=uid,
            usuario_nombre=nombre,
            accion=accion,
            entidad=entidad,
            entidad_id=entidad_id,
            descripcion=descripcion,
        )
    except Exception:
        # No corta la operación que se está auditando, pero deja rastro en el
        # log del servidor (ADM-09): antes se perdía en silencio.
        logger.exception("No se pudo guardar el registro de auditoría: %s %s %s (%s)",
                         accion, entidad, entidad_id, descripcion[:200])


def registrar_ingreso(usuario, ok, username='', direccion='', motivo=''):
    """ADM-22: deja en la auditoría cada entrada al sistema y cada intento
    fallido. En el login todavía no hay usuario en el request, por eso no usa
    `registrar()`. `usuario` puede ser None (se escribió uno que no existe)."""
    if usuario is not None:
        nombre = f"{usuario.nombre} {usuario.apellido}".strip() or usuario.username
        quien = usuario.username
    else:
        nombre = ''
        quien = (username or '')[:50]
    if ok:
        texto = f"Ingreso de {quien}"
    else:
        texto = f"Intento fallido de ingreso con el usuario '{quien}'" + (f": {motivo}" if motivo else '')
    if direccion:
        texto += f" (desde {direccion})"
    try:
        RegistroAuditoria.objects.create(
            usuario_id=usuario.id if usuario is not None else None,
            usuario_nombre=nombre,
            accion='INGRESO' if ok else 'INGRESO_FALLIDO',
            entidad='usuario',
            entidad_id=usuario.id if usuario is not None else None,
            descripcion=texto[:500],
        )
    except Exception:
        logger.exception("No se pudo guardar el ingreso en la auditoría: %s", texto[:200])


# ADM-29: la auditoría no se borra nunca; los logs de módulo, a los 2 años.
DIAS_LOGS_MODULO = 730


def limpiar_logs_viejos(hoy=None):
    """Borra los registros de LogModulo de más de 2 años. Devuelve cuántos.
    No toca RegistroAuditoria."""
    from datetime import datetime, timedelta
    from django.utils import timezone
    if hoy is None:
        ahora = timezone.now()
    else:
        ahora = timezone.make_aware(datetime(hoy.year, hoy.month, hoy.day))
    limite = ahora - timedelta(days=DIAS_LOGS_MODULO)
    borrados, _ = LogModulo.objects.filter(fecha__lt=limite).delete()
    return borrados


class LogModulo(models.Model):
    """
    Log operativo (solo ADMIN) de resultados de acciones en los módulos que
    lo van adoptando: quién generó qué, cuándo, y con qué resultado. Distinto
    de RegistroAuditoria (que registra ALTA/MODIFICACION/BAJA de entidades en
    el momento en que se piden) — esto registra el DESENLACE de una acción
    (ej. si un envío de correo terminó enviado/fallido/parcial), que muchas
    veces se conoce recién después, fuera del request original (hilo en
    background, poller programado).
    """
    MODULOS = [
        ('mensajeria',   'Mensajería'),
        ('estadisticas', 'Estadísticas'),
        ('reportes',     'Reportes'),
    ]
    RESULTADOS = [
        ('ok',      'OK'),
        ('parcial', 'Parcial'),
        ('error',   'Error'),
    ]

    modulo         = models.CharField(max_length=20, choices=MODULOS)
    tipo_evento    = models.CharField(max_length=50)
    resultado      = models.CharField(max_length=10, choices=RESULTADOS, blank=True)
    usuario_id     = models.IntegerField(null=True, blank=True)
    usuario_nombre = models.CharField(max_length=200, blank=True)
    referencia_id  = models.IntegerField(null=True, blank=True)
    descripcion    = models.CharField(max_length=500)
    detalle        = models.JSONField(default=dict, blank=True)
    fecha          = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']
        indexes = [models.Index(fields=['modulo', 'fecha'])]

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y %H:%M} — [{self.modulo}] {self.tipo_evento}: {self.descripcion}"


def registrar_log(modulo, tipo_evento, descripcion, *, request=None, usuario_id=None,
                   usuario_nombre=None, referencia_id=None, resultado='', detalle=None):
    """
    Registra un evento en el log operativo de un módulo. Tolera fallos
    silenciosamente, igual que `registrar()`, para que nunca rompa el flujo
    principal (envío de un mensaje, generación de un PDF, etc.) por un
    problema al loguear.

    Se le puede pasar `request` (toma el usuario autenticado de ahí, igual
    que `registrar()`) o, si el evento ocurre fuera de un request (hilo en
    background, poller programado), pasar directamente `usuario_id`/
    `usuario_nombre` con el snapshot de quién originó la acción.
    """
    if request is not None:
        uid = getattr(request.user, 'id', None)
        nombre = ""
        if uid:
            u = request.user
            nombre = f"{getattr(u, 'nombre', '')} {getattr(u, 'apellido', '')}".strip()
            if not nombre:
                nombre = getattr(u, 'username', '')
        usuario_id, usuario_nombre = uid, nombre

    try:
        LogModulo.objects.create(
            modulo=modulo,
            tipo_evento=tipo_evento,
            resultado=resultado,
            usuario_id=usuario_id,
            usuario_nombre=usuario_nombre or "",
            referencia_id=referencia_id,
            descripcion=descripcion,
            detalle=detalle or {},
        )
    except Exception:
        logger.exception("No se pudo guardar el log del módulo %s: %s (%s)",
                         modulo, tipo_evento, str(descripcion)[:200])
