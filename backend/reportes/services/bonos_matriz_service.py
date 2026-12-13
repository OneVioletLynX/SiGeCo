from django.db.models import Min, Q
from django.utils import timezone

from carreras.models import CarreraCursada
from carreras import estados
from ctacte.models import Cuota, PagoDetalle, MesPago
from ctacte.constantes import ESTADO_PAGADA, ESTADO_PARCIAL

CONCEPTO_CUOTA_ID = 1
ESTADO_ACTIVO = estados.ACTIVO


def bonos_matriz_data(carrera_id, anio, mostrar_ingresantes=True):
    # Solo los meses de cuota: la inscripción (mes 13) no es una cuota y su columna quedaba siempre vacía
    meses_qs = list(MesPago.objects.filter(id_mes__lte=12).order_by('id_mes').values('id_mes', 'descripcion'))
    mes_ids    = [m['id_mes']     for m in meses_qs]
    mes_nombres = [m['descripcion'] for m in meses_qs]

    detalles = PagoDetalle.objects.filter(
        carrera_id=carrera_id,
        anio_pago=anio,
        id_concepto=CONCEPTO_CUOTA_ID,
    ).values('pago__id_alumno_id', 'mes_id')

    pagos_dict = {}
    for d in detalles:
        alumno_id = d['pago__id_alumno_id']
        if alumno_id not in pagos_dict:
            pagos_dict[alumno_id] = set()
        pagos_dict[alumno_id].add(d['mes_id'])

    # Estado real de cada cuota del año: un mes con algún pago puede estar
    # pagado del todo o solo en parte (decidido el 2026-12-11: se muestra
    # distinto). Una cuota "Pagada" sin pagos (beca del 100 %) también cuenta.
    estado_cuota = {}
    for c in Cuota.objects.filter(carrera_id=carrera_id, anio=anio, mes_id__lte=12,
                                  estado_id__in=(ESTADO_PAGADA, ESTADO_PARCIAL)).values('alumno_id', 'mes_id', 'estado_id'):
        estado_cuota[(c['alumno_id'], c['mes_id'])] = 'parcial' if c['estado_id'] == ESTADO_PARCIAL else 'pagada'

    # Quien cursaba ese año: activo hoy o con algún pago de cuota del año, y que
    # ya había ingresado. Antes salían todas las cursadas de la historia (también
    # las dadas de baja hace años), sin ningún pago.
    cursadas = (
        CarreraCursada.objects
        .filter(carrera_id=carrera_id)
        .filter(Q(id_estado_id=ESTADO_ACTIVO) | Q(alumno_id__in=pagos_dict.keys()))
        .exclude(anio_ingreso__gt=anio)
        .select_related('alumno')
        .order_by('alumno__apellido', 'alumno__nombre')
    )

    if not mostrar_ingresantes:
        cursadas = cursadas.exclude(anio_ingreso=anio)

    alumnos_data = []
    for cursada in cursadas:
        alumno = cursada.alumno
        meses_pagados = pagos_dict.get(alumno.id_alumno, set())
        estados_row = []
        for m_id in mes_ids:
            estado = estado_cuota.get((alumno.id_alumno, m_id))
            if estado is None and m_id in meses_pagados:
                estado = 'pagada'      # pago sin cuota registrada (datos viejos)
            estados_row.append(estado)
        pagos_row = [e == 'pagada' for e in estados_row]
        alumnos_data.append({
            'id_alumno': alumno.id_alumno,
            'legajo': alumno.legajo or '-',
            'nombre': f"{alumno.apellido}, {alumno.nombre}",
            'es_ingresante': cursada.anio_ingreso == anio,
            'pagos': pagos_row,                  # True solo si está pagada del todo
            'estados': estados_row,              # 'pagada', 'parcial' o None
            'total_pagados': sum(pagos_row),
            'total_parciales': estados_row.count('parcial'),
        })

    return {
        'meses': mes_nombres,
        'alumnos': alumnos_data,
        'anios': anios_con_cuotas(carrera_id),
    }


def anios_con_cuotas(carrera_id=None):
    """Años que se pueden elegir (REP-45): del primero con cuotas cobradas al
    año en curso, sin años futuros."""
    qs = PagoDetalle.objects.filter(id_concepto=CONCEPTO_CUOTA_ID, anio_pago__gte=1990)
    if carrera_id:
        qs = qs.filter(carrera_id=carrera_id)
    actual = timezone.localdate().year
    primero = qs.aggregate(m=Min('anio_pago'))['m'] or actual
    return list(range(actual, min(primero, actual) - 1, -1))
