from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

class Estado(models.Model):

    id_estado = models.AutoField(primary_key=True)

    descripcion = models.CharField(
        max_length=50
    )

    class Meta:
        db_table = "carreras_estado"
        verbose_name = "Estado"
        verbose_name_plural = "Estados"

    def __str__(self):
        return self.descripcion

class Carrera(models.Model):

    id_carrera = models.AutoField(primary_key=True)

    descripcion = models.CharField(
        max_length=100
    )

    color = models.CharField(
        max_length=7,
        default="#1E3A8A"
    )

    id_estado = models.ForeignKey(
        Estado,
        on_delete=models.PROTECT,
        default=1,
        related_name="carreras"
    )

    # CAR-24: el recargo por cuota atrasada es un monto fijo o un porcentaje
    # de la cuota (el valor de concepto Recargo guarda uno u otro).
    RECARGO_FIJO = "FIJO"
    RECARGO_PORCENTAJE = "PORCENTAJE"
    recargo_tipo = models.CharField(
        max_length=10,
        choices=[(RECARGO_FIJO, "Monto fijo"), (RECARGO_PORCENTAJE, "Porcentaje de la cuota")],
        default=RECARGO_FIJO,
    )

    # CAR-23: datos informativos (no cambian cómo se cobra)
    duracion = models.CharField(max_length=50, blank=True, default="")
    titulo = models.CharField(max_length=200, blank=True, default="")
    modalidad = models.CharField(
        max_length=20, blank=True, default="",
        choices=[("PRESENCIAL", "Presencial"), ("VIRTUAL", "A distancia"), ("SEMIPRESENCIAL", "Semipresencial")],
    )

    class Meta:
        db_table = "carreras_carrera"
        verbose_name = "Carrera"
        verbose_name_plural = "Carreras"

    def __str__(self):
        return self.descripcion

class MotivoBaja(models.Model):
    """ALU-22: motivos de baja de una cursada. Los edita Administración
    (Configuración); uno en uso no se borra, se desactiva."""
    descripcion = models.CharField(max_length=60, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "carreras_motivo_baja"
        ordering = ["descripcion"]

    def __str__(self):
        return self.descripcion


class CarreraCursada(models.Model):

    alumno = models.ForeignKey(
        "alumnos.Alumno",
        on_delete=models.CASCADE,
        related_name="carreras_cursadas",
        db_column="alumno_id"
    )

    carrera = models.ForeignKey(
        Carrera,
        on_delete=models.CASCADE,
        related_name="alumnos_cursando",
        db_column="carrera_id"
    )

    id_estado = models.ForeignKey(
        Estado,
        on_delete=models.PROTECT,
        default=1,
        db_column="id_estado_id",
        related_name="carreras_cursadas"
    )

    # Fecha de inscripción (al reinscribir se pone la nueva, CAR-04). Antes
    # había además `fecha_inscripcion`, casi siempre vacía (CAR-12). Las
    # cursadas cargadas antes de que existiera esta columna tenían todas
    # 2026-07-01 (el día en que se agregó): la migración 0004 las deja vacías
    # (fecha desconocida). Vacía = cursaba desde antes.
    inscripcion = models.DateField(
        auto_now_add=True,
        null=True,
        blank=True,
    )

    # COB-22: beca por porcentaje (0 a 100) sobre la cuota mensual. No se
    # aplica a la inscripción ni al recargo.
    beca_porcentaje = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    # ALU-20 / ALU-22: cuándo y por qué dejó de cursar. Se completan al
    # egresar o al dar de baja y se vacían al reactivar.
    fecha_baja = models.DateField(null=True, blank=True)
    motivo_baja = models.ForeignKey(MotivoBaja, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="cursadas")
    fecha_egreso = models.DateField(null=True, blank=True)

    anio_ingreso = models.PositiveIntegerField(
        validators=[
            MinValueValidator(1900),
            MaxValueValidator(2100)
        ]
    )

    class Meta:
        db_table = "carreras_cursadas"
        unique_together = [["alumno", "carrera"]]
        verbose_name = "Carrera cursada"
        verbose_name_plural = "Carreras cursadas"

    def __str__(self):
        return f"{self.alumno} - {self.carrera}"
    def save(self, *args, **kwargs):
        """Registra en el historial cada cambio de estado (HistorialEstado):
        el alta de la cursada y cualquier cambio posterior, venga de donde
        venga (ficha, cambio masivo, quitar carrera, cobros, importación)."""
        from .historial import registrar
        es_alta = self._state.adding
        campos = kwargs.get("update_fields")
        anterior = None
        if not es_alta and (campos is None or {"id_estado", "id_estado_id"} & set(campos)):
            anterior = (type(self).objects.filter(pk=self.pk)
                        .values_list("id_estado_id", flat=True).first())
        super().save(*args, **kwargs)
        if es_alta:
            registrar(self.pk, None, self.id_estado_id)
        elif anterior is not None and anterior != self.id_estado_id:
            registrar(self.pk, anterior, self.id_estado_id, self.motivo_baja_id)


class HistorialEstado(models.Model):
    """Cada cambio de estado de una cursada, con fecha y quién lo hizo.

    Pedido de los docentes ("todo el historial del alumno", Sesión 77): antes
    solo quedaba la última baja o egreso de cada cursada y una reinscripción
    no dejaba rastro. Lo escriben CarreraCursada.save() y, en los cambios en
    masa con .update(), carreras.historial.registrar_masivo(). No se edita.
    """
    cursada = models.ForeignKey(CarreraCursada, on_delete=models.CASCADE,
                                related_name="historial_estados")
    estado_anterior = models.ForeignKey(Estado, on_delete=models.PROTECT, null=True, blank=True,
                                        related_name="+")  # vacío = alta de la cursada
    estado_nuevo = models.ForeignKey(Estado, on_delete=models.PROTECT, related_name="+")
    motivo = models.ForeignKey(MotivoBaja, on_delete=models.PROTECT, null=True, blank=True,
                               related_name="+")
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    # Mismo criterio que la auditoría: id y nombre, por si el usuario cambia
    usuario_id = models.IntegerField(null=True, blank=True)
    usuario_nombre = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "carreras_historial_estado"
        ordering = ["-fecha", "-id"]
        verbose_name = "Cambio de estado"
        verbose_name_plural = "Historial de estados"
