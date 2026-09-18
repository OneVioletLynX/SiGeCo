from django.db import models


class RegistroAuditoria(models.Model):
    ACCIONES = [
        ('ALTA',         'Alta'),
        ('MODIFICACION', 'Modificación'),
        ('BAJA',         'Baja'),
        ('COBRO',        'Cobro'),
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
        pass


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
        pass
