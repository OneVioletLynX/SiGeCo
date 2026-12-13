from django.db import models


class MesPago(models.Model):
    id_mes = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=20, unique=True)

    class Meta:
        db_table = "ctacte_mespago"
        verbose_name = "Mes de Pago"
        verbose_name_plural = "Meses de Pago"

    def __str__(self):
        return self.descripcion


class MetodoPago(models.Model):
    id_metodo_pago = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=30, unique=True)
    # Un método dado de baja no se ofrece al cobrar, pero sus pagos lo conservan.
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "ctacte_metodopago"
        verbose_name = "Método de Pago"
        verbose_name_plural = "Métodos de Pago"

    def __str__(self):
        return self.descripcion


class PagoVigenteManager(models.Manager):
    """Manager por defecto: excluye pagos anulados. Así todos los reportes,
    estadísticas y listados dejan de contarlos sin tocar cada consulta.
    Para ver también los anulados (comprobante, anulación) usar Pago.todos."""
    def get_queryset(self):
        return super().get_queryset().filter(anulado=False)


class Pago(models.Model):

    id_pago = models.AutoField(primary_key=True)

    # PROTECT: un alumno con pagos no se puede borrar (antes el borrado se
    # llevaba en cascada toda su historia de cobros).
    id_alumno = models.ForeignKey(
        "alumnos.Alumno",
        on_delete=models.PROTECT,
        related_name="pagos"
    )

    # Número de recibo propio, correlativo (lo da ctacte.services al
    # registrar). Los pagos anteriores a esta numeración quedan sin número.
    nro_recibo = models.PositiveIntegerField(null=True, blank=True, unique=True)
    # Momento real de la carga (fecha_pago puede ser un día anterior elegido
    # por quien cobra). Es el que usa la caja diaria.
    fecha_registro = models.DateTimeField(null=True, blank=True, db_index=True)

    fecha_pago = models.DateTimeField(
        null=True,
        blank=True
    )

    importe_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    id_metodo_pago = models.ForeignKey(
        MetodoPago,
        on_delete=models.PROTECT,
        related_name="pagos"
    )

    # N.º de comprobante de transferencia / N.º de cheque
    nro_comprobante = models.CharField(max_length=50, null=True, blank=True)
    # Nota libre (ej. motivo de un pago parcial)
    observacion = models.CharField(max_length=255, null=True, blank=True)
    registrado_por = models.CharField(max_length=150, null=True, blank=True)
    # Id del usuario (usuarios_usuario) que registró / anuló. El nombre de
    # arriba queda como texto para mostrar aunque el usuario se renombre o
    # se borre; el id es el vínculo real.
    registrado_por_usuario = models.IntegerField(null=True, blank=True, db_index=True)
    # Recargo que correspondía por cuotas atrasadas y no se cobró (queda
    # constancia de cuánto se perdonó y quién lo hizo).
    recargo_no_cobrado = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Anulación (reemplaza al borrado físico: el pago queda con rastro contable)
    anulado = models.BooleanField(default=False)
    motivo_anulacion = models.CharField(max_length=255, null=True, blank=True)
    fecha_anulacion = models.DateTimeField(null=True, blank=True)
    anulado_por = models.CharField(max_length=150, null=True, blank=True)
    anulado_por_usuario = models.IntegerField(null=True, blank=True)

    objects = PagoVigenteManager()
    todos = models.Manager()

    class Meta:
        db_table = "ctacte_pago"
        base_manager_name = "todos"
        ordering = ["-fecha_pago"]
        verbose_name = "Pago"
        verbose_name_plural = "Pagos"

    def __str__(self):
        alumno_nombre = self.id_alumno.nombre if self.id_alumno else "Alumno"
        return f"Pago #{self.id_pago} - {alumno_nombre} - ${self.importe_total}"


class PagoDetalleVigenteManager(models.Manager):
    """Excluye los detalles de pagos anulados (ver PagoVigenteManager)."""
    def get_queryset(self):
        return super().get_queryset().filter(pago__anulado=False)


class PagoDetalle(models.Model):

    id_detalle = models.AutoField(primary_key=True)

    pago = models.ForeignKey(
        Pago,
        on_delete=models.CASCADE,
        related_name="detalles"
    )

    carrera = models.ForeignKey(
        "carreras.Carrera",
        on_delete=models.PROTECT,
        related_name="pagos_detalle"
    )

    mes = models.ForeignKey(
        MesPago,
        on_delete=models.PROTECT,
        related_name="detalles_pago"
    )

    anio_pago = models.PositiveIntegerField()

    # Cuota a la que se aplicó el ítem. Los pagos anteriores a este campo no
    # lo tienen: para esos se busca por alumno + carrera + mes + año.
    cuota = models.ForeignKey(
        "Cuota",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="detalles_pago"
    )

    id_concepto = models.ForeignKey(
        "valores.Concepto",
        on_delete=models.PROTECT,
        null=True,
        blank=True
    )

    importe = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    objects = PagoDetalleVigenteManager()
    todos = models.Manager()

    class Meta:
        db_table = "pago_detalle"
        base_manager_name = "todos"
        # Unicidad por pago + carrera + mes + año + concepto: dentro de un mismo
        # pago un mes puede tener su cuota Y su recargo como ítems separados.
        # Entre pagos distintos un mes puede repetirse (pago parcial + saldo).
        unique_together = [["pago", "carrera", "mes", "anio_pago", "id_concepto"]]
        verbose_name = "Detalle de Pago"
        verbose_name_plural = "Detalles de Pago"

    def __str__(self):
        return f"{self.carrera.descripcion} - {self.mes.descripcion} {self.anio_pago}"


class EstadoCuota(models.Model):

    id_estado = models.AutoField(primary_key=True)

    descripcion = models.CharField(
        max_length=30,
        unique=True
    )

    class Meta:
        db_table = "ctacte_estado_cuota"

    def __str__(self):
        return self.descripcion


class Cuota(models.Model):

    id_cuota = models.AutoField(primary_key=True)

    alumno = models.ForeignKey(
        "alumnos.Alumno",
        on_delete=models.CASCADE,
        related_name="cuotas"
    )

    carrera = models.ForeignKey(
        "carreras.Carrera",
        on_delete=models.CASCADE
    )

    mes = models.ForeignKey(
        MesPago,
        on_delete=models.PROTECT
    )

    anio = models.PositiveIntegerField()

    estado = models.ForeignKey(
        EstadoCuota,
        on_delete=models.PROTECT
    )

    importe = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    # Cuánto se lleva pagado de esta cuota (saldo = importe - importe_pagado).
    # Permite pagos parciales (estado "Parcial").
    importe_pagado = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    # Vencimiento propio, solo cuando no es el del mes: quien se inscribe
    # pasado el día de vencimiento paga esa primera cuota al vencimiento del
    # mes siguiente (decisión del 2026-12-11). Vacío = el del mes.
    vencimiento = models.DateField(null=True, blank=True)

    @property
    def saldo(self):
        return max(self.importe - self.importe_pagado, 0)

    class Meta:
        db_table = "ctacte_cuota"
        unique_together = [["alumno", "carrera", "mes", "anio"]]

    def __str__(self):
        return f"{self.alumno} - {self.mes.descripcion} {self.anio}"


class Numerador(models.Model):
    """Contador correlativo (hoy: el número de recibo). Se lee bloqueado
    dentro de la transacción del cobro para que no se repita un número."""
    clave = models.CharField(max_length=30, primary_key=True)
    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "ctacte_numerador"


class ParametrosCobro(models.Model):
    """Reglas de cobro que el instituto puede cambiar desde Administración →
    Configuración (una sola fila, id=1). Antes estaban escritas en
    ctacte/constantes.py. Se leen con constantes.parametros()."""
    dia_vencimiento = models.PositiveSmallIntegerField(default=10)
    mes_inicio_ciclo = models.PositiveSmallIntegerField(default=3)
    mes_fin_ciclo = models.PositiveSmallIntegerField(default=12)
    # Cuotas de este año o anteriores son "deuda histórica": se pueden cobrar,
    # pero no entran en los indicadores de deuda. Vacío = no hay.
    anio_deuda_historica = models.PositiveSmallIntegerField(null=True, blank=True, default=2012)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ctacte_parametros"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        from ctacte.constantes import invalidar_parametros
        invalidar_parametros()


class EstadoTarea(models.Model):
    """Última corrida de una tarea automática (hoy: la tarea diaria de
    cuotas), para poder avisar en pantalla si dejó de correr o falló."""
    clave = models.CharField(max_length=30, primary_key=True)
    ultima_ejecucion = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(default=True)
    detalle = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "ctacte_estado_tarea"


class SaldoFavor(models.Model):
    """
    Saldo a favor de un alumno en una carrera (COB-25). Es un libro de
    movimientos: + lo que se cobró de más en un pago, - lo que se usó en un
    pago posterior. El saldo es la suma de los movimientos vigentes. Anular
    el pago que lo generó o lo usó deja su movimiento sin efecto.
    """
    id_saldo = models.AutoField(primary_key=True)
    alumno = models.ForeignKey("alumnos.Alumno", on_delete=models.PROTECT, db_column="id_alumno", related_name="saldos_favor")
    carrera = models.ForeignKey("carreras.Carrera", on_delete=models.PROTECT, db_column="id_carrera", related_name="+")
    pago = models.ForeignKey(Pago, on_delete=models.PROTECT, db_column="id_pago", related_name="movimientos_saldo")
    importe = models.DecimalField(max_digits=12, decimal_places=2)
    fecha = models.DateTimeField()
    anulado = models.BooleanField(default=False)

    class Meta:
        db_table = "ctacte_saldo_favor"
        indexes = [models.Index(fields=["alumno", "carrera"], name="saldo_favor_cursada")]

    def __str__(self):
        return f"{self.alumno_id}/{self.carrera_id}: {self.importe} (pago {self.pago_id})"
