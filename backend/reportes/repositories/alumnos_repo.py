from datetime import date
from django.db.models import Count, Max, Min, Avg, Case, When, IntegerField, ExpressionWrapper
from alumnos.models import Alumno
from carreras.models import CarreraCursada, Carrera
from carreras import estados
from django.db.models.functions import ExtractYear
from ctacte.models import Pago, PagoDetalle, MesPago
from django.utils import timezone

ID_ACTIVO   = estados.ACTIVO
ID_INACTIVO = estados.INACTIVO  # "baja"

# Edades que se toman como dato válido. Hay fechas de nacimiento cargadas con
# el año en curso (edad 0) que arrastraban el promedio y no entraban en ningún
# grupo del gráfico: el promedio y el gráfico usan el mismo filtro.
EDAD_MINIMA = 15
EDAD_MAXIMA = 99


def _edades_validas(anio):
    return (
        Alumno.objects.filter(fecha_nacimiento__isnull=False)
        .annotate(edad=ExpressionWrapper(anio - ExtractYear('fecha_nacimiento'), output_field=IntegerField()))
        .filter(edad__gte=EDAD_MINIMA, edad__lte=EDAD_MAXIMA)
    )


def _decimal(valor, decimales=1):
    """17,8 — coma decimal, como en el resto del sistema."""
    return f"{valor:.{decimales}f}".replace(".", ",")


# =====================================================
#                       KPIS
# =====================================================

def get_kpis_alumnos():
    anio_actual   = timezone.now().year

    # --- Alumnos activos ---
    alumnos_activos_ids = CarreraCursada.objects.filter(
        id_estado__id_estado=ID_ACTIVO
    ).values_list('alumno_id', flat=True).distinct()
    cant_alumnos_activos = alumnos_activos_ids.count()

    # --- Egresados ---
    id_estado_egresado = estados.FINALIZADO

    cant_alumnos_egresados = CarreraCursada.objects.filter(
        id_estado__id_estado=id_estado_egresado
    ).values('alumno_id').distinct().count()

    # --- Ingresantes del año actual ---
    cant_alumnos_ingresantes = CarreraCursada.objects.filter(
        anio_ingreso=anio_actual
    ).values('alumno_id').distinct().count()

    # --- Promedio años de permanencia ---
    permanencia_data = Alumno.objects.filter(
        pagos__fecha_pago__isnull=False
    ).annotate(
        fecha_inicio=Min('pagos__fecha_pago'),
        fecha_fin=Max('pagos__fecha_pago'),
    ).distinct().values('fecha_inicio', 'fecha_fin', 'id_alumno')

    total_meses  = 0
    total_alumnos = 0
    for item in permanencia_data:
        if item['fecha_inicio'] and item['fecha_fin']:
            diff = (
                (item['fecha_fin'].year  - item['fecha_inicio'].year)  * 12
              + (item['fecha_fin'].month - item['fecha_inicio'].month)
            )
            total_meses   += max(1, diff + 1)
            total_alumnos += 1

    promedio_meses           = total_meses / total_alumnos if total_alumnos > 0 else 0
    promedio_anos            = int(promedio_meses // 12)
    promedio_meses_restantes = int(promedio_meses % 12)
    promedio_permanencia_fmt = (
        f"{promedio_anos} {'año' if promedio_anos == 1 else 'años'} y "
        f"{promedio_meses_restantes} {'mes' if promedio_meses_restantes == 1 else 'meses'}"
    )

    # Retención y abandono no se muestran (decisión del usuario, Sesión 51):
    # 1.126 cursadas están como "Eliminado" y solo 2 como "Finalizado", así que
    # los egresados viejos no se distinguen de quienes abandonaron (REP-04, REP-18).

    # --- Alumnos cursando más de una carrera activa a la vez ---
    cant_multi_carrera = (
        CarreraCursada.objects.filter(id_estado__id_estado=ID_ACTIVO)
        .values('alumno_id')
        .annotate(n_carreras=Count('carrera_id', distinct=True))
        .filter(n_carreras__gt=1)
        .count()
    )

    # --- Edad promedio ---
    # `fecha_nacimiento` es opcional y hoy no está cargada para casi ningún
    # alumno (mismo problema de datos ya documentado con `genero`) — se
    # distingue "sin datos" de "0 años" para no mostrar un número engañoso.
    today_year = date.today().year
    try:
        edad_promedio = _edades_validas(today_year).aggregate(prom=Avg('edad'))['prom']
        edad_promedio_fmt = f"{_decimal(edad_promedio)} años" if edad_promedio is not None else "Sin datos"
    except Exception:
        edad_promedio_fmt = "Sin datos"

    return {
        "kpis": {
            "alumnos_activos":     {"label": "Total alumnos activos",    "value": cant_alumnos_activos},
            "alumnos_ingresantes": {"label": f"Ingresantes {anio_actual}", "value": cant_alumnos_ingresantes},
            "alumnos_egresados":   {"label": "Total egresados",           "value": cant_alumnos_egresados},
            "prom_permanencia":    {"label": "Permanencia promedio",      "value": promedio_permanencia_fmt},
            "multi_carrera":       {"label": "Cursan más de una carrera", "value": cant_multi_carrera},            "edad_promedio":       {"label": "Edad promedio",             "value": edad_promedio_fmt},
        }
    }


# =====================================================
#                 CAMBIOS DE CARRERA
# =====================================================

DEJADAS = (estados.INACTIVO, estados.ELIMINADO)


def _es_posterior(nueva, dejada):
    """La cursada `nueva` empezó después de dejar `dejada`: año de ingreso
    mayor o, en el mismo año, inscripción desde la fecha de baja."""
    if nueva["anio_ingreso"] > dejada["anio_ingreso"]:
        return True
    return bool(
        nueva["anio_ingreso"] == dejada["anio_ingreso"]
        and dejada["fecha_baja"] and nueva["inscripcion"]
        and nueva["inscripcion"] >= dejada["fecha_baja"]
    )


def get_cambios_de_carrera():
    """Pedido de los docentes: tasa de alumnos que cambian de carrera.

    Un cambio es una cursada dejada (baja o quitada; el egreso no cuenta) y
    otra carrera que el mismo alumno empezó después. Se cuenta un alumno una
    vez aunque haya cambiado dos veces; los pares "de → a" se cuentan todos.
    El año del cambio es el de ingreso a la carrera nueva.
    """
    por_alumno = {}
    for c in CarreraCursada.objects.values(
        "alumno_id", "carrera_id", "carrera__descripcion", "id_estado_id",
        "anio_ingreso", "inscripcion", "fecha_baja",
    ):
        por_alumno.setdefault(c["alumno_id"], []).append(c)

    alumnos_que_cambiaron = 0
    pares = {}
    por_anio = {}
    for cursadas in por_alumno.values():
        cambio = False
        for dejada in (c for c in cursadas if c["id_estado_id"] in DEJADAS):
            nuevas = [c for c in cursadas
                      if c["carrera_id"] != dejada["carrera_id"] and _es_posterior(c, dejada)]
            if not nuevas:
                continue
            nueva = min(nuevas, key=lambda c: (c["anio_ingreso"], c["inscripcion"] or date.min))
            par = f'{dejada["carrera__descripcion"]} → {nueva["carrera__descripcion"]}'
            pares[par] = pares.get(par, 0) + 1
            por_anio[nueva["anio_ingreso"]] = por_anio.get(nueva["anio_ingreso"], 0) + 1
            cambio = True
        alumnos_que_cambiaron += cambio

    total = len(por_alumno)
    porcentaje = alumnos_que_cambiaron / total * 100 if total else 0
    return {
        "alumnos": alumnos_que_cambiaron,
        "total_alumnos": total,
        "porcentaje": f"{_decimal(porcentaje)} %",
        "por_anio": por_anio,
        "pares": [{"name": n, "value": v}
                  for n, v in sorted(pares.items(), key=lambda p: (-p[1], p[0]))[:10]],
    }


# =====================================================
#                       CHARTS
# =====================================================

def get_charts_alumnos():
    anio_actual = timezone.now().year
    anio_inicio = anio_actual - 3
    years       = [str(y) for y in range(anio_inicio, anio_actual + 1)]

    id_estado_finalizado = estados.FINALIZADO

    # --- Ingresantes por año ---
    ingresantes_data = (
        CarreraCursada.objects
        .filter(anio_ingreso__gte=anio_inicio, anio_ingreso__lte=anio_actual)
        .values('anio_ingreso')
        .annotate(count=Count('alumno_id', distinct=True))
    )
    ingresantes = [
        next((item['count'] for item in ingresantes_data if str(item['anio_ingreso']) == y), 0)
        for y in years
    ]

    # --- Egresados por año ---
    # El año se saca en Python: ExtractYear sobre un DateTimeField con USE_TZ
    # arma un CONVERT_TZ que devuelve NULL sin las tablas de zona horaria de
    # MySQL (mismo bug que `__date`/`__month`), y el gráfico daba siempre 0.
    # El join a pagos no pasa por el manager de Pago: se excluyen anulados a mano.
    egresados_data = (
        CarreraCursada.objects
        .filter(
            id_estado__id_estado=id_estado_finalizado,
            alumno__pagos__fecha_pago__isnull=False,
            alumno__pagos__anulado=False,
        )
        .values('alumno_id')
        .annotate(ultimo_pago=Max('alumno__pagos__fecha_pago'))
        .order_by()
    )
    egresados_por_anio = {}
    for item in egresados_data:
        anio_finalizacion = str(timezone.localtime(item['ultimo_pago']).year)
        egresados_por_anio[anio_finalizacion] = egresados_por_anio.get(anio_finalizacion, 0) + 1
    egresados = [egresados_por_anio.get(y, 0) for y in years]

    # --- Distribución por carrera ---
    distribucion_carrera = (
        CarreraCursada.objects
        .filter(id_estado__descripcion__iexact='Activo')
        .values('carrera__descripcion')
        .annotate(value=Count('alumno', distinct=True))
        .order_by('-value')
    )
    por_carrera = [{"value": item['value'], "name": item['carrera__descripcion']} for item in distribucion_carrera]

    # --- Distribución por género ---
    GENERO_LABELS = {"F": "Femenino", "M": "Masculino", "X": "Otro"}
    distribucion_genero = (
        Alumno.objects
        .values('genero')
        .annotate(value=Count('id_alumno'))
        .order_by('-value')
    )
    # Vacío, nulo o un código desconocido van juntos a "Sin especificar" (antes salía dos veces)
    conteo_genero = {}
    for item in distribucion_genero:
        nombre = GENERO_LABELS.get(item['genero'], "Sin especificar")
        conteo_genero[nombre] = conteo_genero.get(nombre, 0) + item['value']
    por_genero = [{"value": v, "name": n} for n, v in sorted(conteo_genero.items(), key=lambda par: -par[1])]

    # --- Distribución por edad (FIX: usar today_year como entero) ---
    today_year = date.today().year
    try:
        edades = (
            _edades_validas(today_year)
            .aggregate(
                r18_22 =Count(Case(When(edad__lte=22,          then=1), output_field=IntegerField())),
                r23_27 =Count(Case(When(edad__range=(23, 27), then=1), output_field=IntegerField())),
                r28_32 =Count(Case(When(edad__range=(28, 32), then=1), output_field=IntegerField())),
                r33_mas=Count(Case(When(edad__gte=33,          then=1), output_field=IntegerField())),
            )
        )
        por_edad = [edades['r18_22'], edades['r23_27'], edades['r28_32'], edades['r33_mas']]
    except Exception:
        por_edad = [0, 0, 0, 0]

    # --- Distribución geográfica (FIX: ciudad es FK → ciudad__nombre) ---
    try:
        distribucion_geografia = (
            Alumno.objects
            .values('ciudad__nombre')
            .annotate(value=Count('id_alumno'))
            .order_by('-value')[:10]
        )
        por_geografia = [
            {"value": item['value'], "name": item['ciudad__nombre'] or "Sin localidad"}
            for item in distribucion_geografia
        ]
    except Exception:
        por_geografia = []

    return {
        "charts_data": {
            "years":              years,
            "ingresantes":        ingresantes,
            "egresados":          egresados,
            "por_carrera":        por_carrera,
            "por_genero":         por_genero,
            "por_edad":           por_edad,
            "por_geografia":      por_geografia,
            # Cuántos alumnos tienen el dato cargado (REP-15: casi ninguno)
            "con_edad":           sum(por_edad),
            "con_genero":         sum(i["value"] for i in por_genero if i["name"] != "Sin especificar"),
            "total_alumnos":      Alumno.objects.count(),
        }
    }
