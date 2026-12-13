"""Estados de una carrera y de una cursada (tabla carreras_estado).

Los ids son fijos en la base real y el código decide con ellos: comparar por
el texto ("Activo") se rompía si alguien renombraba un estado (CAR-02, CAR-11).
Una carrera usa ACTIVO e INACTIVO; una cursada, los cinco.
"""

ACTIVO = 1        # cursa y genera cuotas / carrera abierta a inscripciones
INACTIVO = 2      # baja del alumno o de la carrera: no genera cuotas, conserva la deuda
ELIMINADO = 3     # carrera quitada al alumno teniendo pagos (historial intacto)
FINALIZADO = 4    # egresado
INGRESANTE = 5    # inscripto que todavía no empezó: no genera cuotas mensuales

# La baja del alumno pasa a INACTIVO solo lo que estaba en curso
EN_CURSO = (ACTIVO, INGRESANTE)


def como_estado(valor):
    """Id de estado tal como llega en un pedido (número o texto), o None."""
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None
