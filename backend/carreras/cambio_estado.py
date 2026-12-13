"""Cambio de estado de cursadas: egreso (ALU-20), baja con motivo y fecha
(ALU-22), pase de ingresante a activo y reactivación, de a una o en masa
(ALU-24). Una sola regla para todos:

- Al egresar o dar de baja se borran las cuotas **pendientes que todavía no
  vencieron**: la persona ya no cursa esos meses. Las vencidas y las
  parciales quedan como deuda. La baja (y quitar una carrera con pagos)
  borra también la **inscripción impaga** (decisión del 2026-12-11; el
  egreso no). Antes de aplicar se muestra cuántas se borran (vista previa).
- Al volver a activo se limpian la fecha y el motivo; las cuotas del mes las
  genera la tarea diaria.
"""
from datetime import date

from django.db import transaction

from . import estados
from .models import CarreraCursada, MotivoBaja

NOMBRES = {
    estados.ACTIVO: "Activo", estados.INACTIVO: "Inactivo", estados.ELIMINADO: "Eliminado",
    estados.FINALIZADO: "Egresado", estados.INGRESANTE: "Ingresante",
}

# destino → estados desde los que se puede llegar
DESDE = {
    estados.ACTIVO: (estados.INGRESANTE, estados.INACTIVO, estados.FINALIZADO),
    estados.INACTIVO: estados.EN_CURSO,
    estados.FINALIZADO: (estados.ACTIVO,),
}


def cuotas_a_futuro(alumno_id, carrera_id, hoy=None):
    """Cuotas mensuales pendientes que todavía no vencieron (sin pagos)."""
    from ctacte.constantes import ESTADO_PENDIENTE, MES_INSCRIPCION, cuota_vencida
    from ctacte.models import Cuota
    hoy = hoy or date.today()
    return [c.pk for c in Cuota.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id, estado_id=ESTADO_PENDIENTE)
            .exclude(mes_id=MES_INSCRIPCION).only("pk", "anio", "mes_id", "vencimiento")
            if not cuota_vencida(c, hoy)]


def inscripcion_impaga(alumno_id, carrera_id):
    """La cuota de inscripción sin ningún pago (no vence: por eso
    cuotas_a_futuro no la incluye). Una inscripción con pago parcial queda."""
    from ctacte.constantes import ESTADO_PENDIENTE, MES_INSCRIPCION
    from ctacte.models import Cuota
    return list(Cuota.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id, mes_id=MES_INSCRIPCION,
                                     estado_id=ESTADO_PENDIENTE, importe_pagado=0).values_list("pk", flat=True))


def motivo_no_aplica(cursada, destino):
    """Por qué esta cursada no puede pasar al destino, o None si puede."""
    actual = cursada.id_estado_id
    if actual == destino:
        return f"Ya está {NOMBRES[destino].lower()}."
    if actual not in DESDE.get(destino, ()):
        return f"De {NOMBRES.get(actual, actual).lower()} no se pasa a {NOMBRES[destino].lower()}."
    if destino == estados.ACTIVO and cursada.carrera.id_estado_id != estados.ACTIVO:
        return "La carrera está dada de baja."
    return None


def evaluar(cursadas, destino, hoy=None):
    """Vista previa: una fila por cursada, con si se aplica y cuántas cuotas
    a futuro se borrarían."""
    filas = []
    for cc in cursadas:
        no = motivo_no_aplica(cc, destino)
        borrar = cuotas_a_futuro(cc.alumno_id, cc.carrera_id, hoy) \
            if not no and destino in (estados.INACTIVO, estados.FINALIZADO) else []
        inscripcion = inscripcion_impaga(cc.alumno_id, cc.carrera_id) \
            if not no and destino == estados.INACTIVO else []
        filas.append({"cursada": cc, "no_aplica": no, "cuotas": borrar + inscripcion,
                      "inscripciones": len(inscripcion)})
    return filas


@transaction.atomic
def aplicar(filas, destino, fecha=None, motivo=None):
    """Aplica las filas que se pueden. Devuelve (cursadas cambiadas, cuotas borradas)."""
    from ctacte.models import Cuota
    fecha = fecha or date.today()
    cambiadas = borradas = 0
    for f in filas:
        if f["no_aplica"]:
            continue
        cc = f["cursada"]
        cc.id_estado_id = destino
        if destino == estados.INACTIVO:
            cc.fecha_baja, cc.motivo_baja = fecha, motivo
        elif destino == estados.FINALIZADO:
            cc.fecha_egreso = fecha
        else:
            cc.fecha_baja = cc.motivo_baja = cc.fecha_egreso = None
        cc.save(update_fields=["id_estado", "fecha_baja", "motivo_baja", "fecha_egreso"])
        if f["cuotas"]:
            borradas += Cuota.objects.filter(pk__in=f["cuotas"]).delete()[0]
        cambiadas += 1
    return cambiadas, borradas


def cursadas_por_filtro(carrera_id=None, estado_actual=None, anio_ingreso=None):
    qs = CarreraCursada.objects.select_related("alumno", "carrera", "id_estado")
    if carrera_id:
        qs = qs.filter(carrera_id=carrera_id)
    if estado_actual:
        qs = qs.filter(id_estado_id=estado_actual)
    if anio_ingreso:
        qs = qs.filter(anio_ingreso=anio_ingreso)
    return qs.order_by("alumno__apellido", "alumno__nombre")


def motivo_valido(motivo_id):
    try:
        return MotivoBaja.objects.get(pk=int(motivo_id), activo=True)
    except (TypeError, ValueError, MotivoBaja.DoesNotExist):
        return None
