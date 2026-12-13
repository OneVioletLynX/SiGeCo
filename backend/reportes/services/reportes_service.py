from django.db.models import Q

from carreras.models import CarreraCursada


def alumnos_filter_data(filters=None):
    """
    Listado de Alumnos: una fila por alumno y carrera (cursada) que cumple los
    filtros. La tabla de la pantalla, el PDF y el Excel salen de acá (ERR-023:
    antes la tabla usaba /api/alumnos/ y el PDF otra consulta, y no coincidían;
    además el filtro por estado y el de carrera se aplicaban a cursadas
    distintas del mismo alumno).
    """
    filters = filters or {}
    estado_ids = filters.get('estado') or []
    if isinstance(estado_ids, str):
        estado_ids = [estado_ids]
    carrera_id = filters.get('carrera')
    search = (filters.get('search') or '').strip()

    cursadas = CarreraCursada.objects.select_related('alumno', 'carrera', 'id_estado')
    if estado_ids:
        cursadas = cursadas.filter(id_estado_id__in=estado_ids)
    if carrera_id and carrera_id != "all":
        cursadas = cursadas.filter(carrera_id=carrera_id)
    if search:
        cursadas = cursadas.filter(
            Q(alumno__nombre__icontains=search) | Q(alumno__apellido__icontains=search) | Q(alumno__dni__icontains=search)
        )

    filas = []
    for c in cursadas.order_by('alumno__apellido', 'alumno__nombre', 'carrera__descripcion'):
        a = c.alumno
        direccion = " ".join(str(p) for p in (a.direccion, a.numero) if p)
        telefono = f"({a.prefijo}) {a.telefono}" if a.prefijo and a.telefono else (a.telefono or "")
        filas.append({
            'id_alumno': a.id_alumno,
            'legajo': a.legajo or '',
            'apellido': a.apellido or '',
            'nombre': a.nombre or '',
            'dni': a.dni or '',
            'direccion': direccion,
            'telefono': telefono,
            'email': a.email or '',
            'carrera_id': c.carrera_id,
            'carrera': c.carrera.descripcion if c.carrera else '',
            'estado_id': c.id_estado_id,
            'estado': c.id_estado.descripcion if c.id_estado else '',
            'anio_ingreso': c.anio_ingreso,
        })
    return filas
