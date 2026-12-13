"""Alta masiva de alumnos desde Excel (ALU-25).

La plantilla la arma el sistema (`plantilla()`): una hoja "Alumnos" con los
encabezados, otra con las instrucciones y otra con las carreras abiertas.
`leer()` valida cada fila con el mismo serializer del alta de a uno (DNI,
correo, CUIT y legajo únicos, formatos, carrera abierta) y además que no se
repitan DNI ni correo dentro del archivo. Se importan solo las filas
válidas, después de una vista previa.
"""
import io
import unicodedata
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from carreras import estados
from carreras.models import Carrera

# (encabezado, clave, obligatorio, ayuda)
COLUMNAS = [
    ("Apellido", "apellido", True, ""),
    ("Nombre", "nombre", True, ""),
    ("DNI", "dni", True, "7 u 8 dígitos, sin puntos"),
    ("Fecha de nacimiento", "fecha_nacimiento", True, "dd/mm/aaaa"),
    ("Correo", "email", True, "No se puede repetir"),
    ("Característica", "prefijo", True, "Sin el 0 (por ejemplo 3467)"),
    ("Celular", "telefono", True, "Sin la característica ni el 15"),
    ("Calle", "direccion", True, ""),
    ("Altura", "numero", False, ""),
    ("Piso", "piso", False, ""),
    ("Departamento", "departamento", False, ""),
    ("Provincia", "provincia", False, "Como figura en el sistema"),
    ("Localidad", "localidad", False, "Como figura en el sistema; si se carga, también la provincia"),
    ("CUIT", "cuit", False, "11 dígitos, sin guiones"),
    ("Género", "genero", False, "F, M o X"),
    ("Nacionalidad", "nacionalidad", False, ""),
    ("Carrera", "carrera", True, "Tal como está en la hoja Carreras"),
    ("Año de ingreso", "anio_ingreso", True, "Por ejemplo 2027"),
    ("Estado", "estado", False, "Activo o Ingresante (vacío: Activo)"),
    ("Legajo", "legajo", False, "Vacío: lo arma el sistema"),
]
MAX_FILAS = 2000
MAX_BYTES = 2 * 1024 * 1024
COLOR = "053D4E"


def _plano(texto):
    texto = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(texto.lower().split())


def plantilla():
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Alumnos"
    hoja.append([c[0] + (" *" if c[2] else "") for c in COLUMNAS])
    for i, c in enumerate(COLUMNAS, start=1):
        celda = hoja.cell(row=1, column=i)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=COLOR)
        hoja.column_dimensions[get_column_letter(i)].width = max(14, len(c[0]) + 4)
    hoja.freeze_panes = "A2"

    ayuda = libro.create_sheet("Instrucciones")
    ayuda.append(["Cómo completar la plantilla"])
    ayuda["A1"].font = Font(bold=True, size=14, color=COLOR)
    ayuda.append(["Un alumno por fila, desde la fila 2 de la hoja Alumnos. Las columnas con * son obligatorias."])
    ayuda.append(["No cambies el orden ni el nombre de las columnas. Antes de importar, el sistema muestra qué filas tienen errores."])
    ayuda.append([])
    ayuda.append(["Columna", "Obligatoria", "Cómo se completa"])
    for celda in ayuda[5]:
        celda.font = Font(bold=True)
    for encabezado, _, obligatorio, texto in COLUMNAS:
        ayuda.append([encabezado, "Sí" if obligatorio else "No", texto])
    ayuda.column_dimensions["A"].width = 22
    ayuda.column_dimensions["B"].width = 12
    ayuda.column_dimensions["C"].width = 60

    carreras = libro.create_sheet("Carreras")
    carreras.append(["Carreras abiertas"])
    carreras["A1"].font = Font(bold=True)
    for nombre in Carrera.objects.filter(id_estado_id=estados.ACTIVO).order_by("descripcion") \
            .values_list("descripcion", flat=True):
        carreras.append([nombre])
    carreras.column_dimensions["A"].width = 50

    buffer = io.BytesIO()
    libro.save(buffer)
    return buffer.getvalue()


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip()


def _fecha(valor):
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    texto = _texto(valor)
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto, formato).date().isoformat()
        except ValueError:
            pass
    return texto or None


def _es_iso(texto):
    try:
        date.fromisoformat(texto)
        return True
    except (TypeError, ValueError):
        return False


def _localidad(provincia, localidad, cache):
    """Id de la localidad por nombre (sin distinguir tildes). Devuelve
    (id, error)."""
    from geografia.models import Localidad
    if not localidad:
        return None, None
    clave = (_plano(provincia), _plano(localidad))
    if clave not in cache:
        candidatas = [l for l in Localidad.objects.filter(nombre__iexact=localidad)
                      .select_related("departamento__provincia")
                      if not provincia or _plano(l.departamento.provincia.nombre) == clave[0]]
        if not candidatas and not provincia:
            cache[clave] = (None, "No se encontró la localidad.")
        elif not candidatas:
            cache[clave] = (None, "No se encontró la localidad en esa provincia.")
        elif len(candidatas) > 1:
            cache[clave] = (None, "Hay varias localidades con ese nombre: cargá la provincia.")
        else:
            cache[clave] = (candidatas[0].pk, None)
    return cache[clave]


def leer(archivo):
    """Devuelve (filas, error_general). Cada fila: numero, datos para el
    serializer, nombre para mostrar y errores {campo: mensaje}."""
    from .serializers import AlumnoSerializer
    if archivo.size > MAX_BYTES:
        return [], "El archivo pesa más de 2 MB."
    try:
        libro = load_workbook(archivo, read_only=True, data_only=True)
    except Exception:
        return [], "No se pudo leer el archivo: tiene que ser la plantilla en formato .xlsx."
    hoja = libro["Alumnos"] if "Alumnos" in libro.sheetnames else libro.worksheets[0]
    filas_excel = hoja.iter_rows(values_only=True)
    encabezados = [_plano(str(c or "").replace("*", "")) for c in next(filas_excel, [])]
    esperados = [_plano(c[0]) for c in COLUMNAS]
    if encabezados[:len(esperados)] != esperados:
        return [], "Las columnas no coinciden con la plantilla. Descargá la plantilla y copiá los datos en ella."

    carreras = {_plano(d): pk for pk, d in Carrera.objects.filter(id_estado_id=estados.ACTIVO)
                .values_list("id_carrera", "descripcion")}
    estados_validos = {"": estados.ACTIVO, "activo": estados.ACTIVO, "ingresante": estados.INGRESANTE}
    vistos_dni, vistos_email, cache_loc = {}, {}, {}
    resultado = []
    for numero, valores in enumerate(filas_excel, start=2):
        crudo = {c[1]: (valores[i] if i < len(valores) else None) for i, c in enumerate(COLUMNAS)}
        if all(_texto(v) == "" for v in crudo.values()):
            continue
        if len(resultado) >= MAX_FILAS:
            return [], f"El archivo tiene más de {MAX_FILAS} alumnos: dividilo en partes."
        errores = {}
        datos = {clave: _texto(crudo[clave]) for _, clave, _, _ in COLUMNAS}
        datos["fecha_nacimiento"] = _fecha(crudo["fecha_nacimiento"])
        datos["genero"] = datos["genero"].upper()[:1] or None
        for _, clave, obligatorio, _ in COLUMNAS:
            if obligatorio and not datos.get(clave):
                errores[clave] = "Falta este dato."
        # Errores de formato con texto propio (el serializer los da en el
        # idioma genérico de Django, con formatos que la plantilla no usa)
        if datos["fecha_nacimiento"] and not _es_iso(datos["fecha_nacimiento"]):
            errores["fecha_nacimiento"] = "Fecha que no existe o mal escrita: va dd/mm/aaaa."
        for clave in ("dni", "anio_ingreso", "numero", "prefijo", "telefono"):
            if datos.get(clave) and not datos[clave].isdigit():
                errores.setdefault(clave, "Va solo con números.")
        if datos["genero"] and datos["genero"] not in ("F", "M", "X"):
            errores["genero"] = "Va F, M o X."
        nombre_carrera = datos.pop("carrera")
        carrera_id = carreras.get(_plano(nombre_carrera))
        if nombre_carrera and not carrera_id:
            errores["carrera"] = "No es una carrera abierta (ver hoja Carreras)."
        estado = estados_validos.get(_plano(datos.pop("estado")))
        if estado is None:
            errores["estado"] = "Va Activo o Ingresante."
        ciudad, error_loc = _localidad(datos.pop("provincia"), datos.pop("localidad"), cache_loc)
        if error_loc:
            errores["localidad"] = error_loc
        datos.update({"ciudad": ciudad, "id_carrera": carrera_id, "id_estado": estado})
        for clave in ("numero", "prefijo", "telefono", "dni", "anio_ingreso"):
            if datos.get(clave) in ("", None):
                datos[clave] = None
        for clave in ("cuit", "piso", "departamento", "nacionalidad", "legajo"):
            datos[clave] = datos.get(clave) or None
        # Repetidos dentro del mismo archivo
        if datos.get("dni"):
            if datos["dni"] in vistos_dni:
                errores["dni"] = f"Repetido en la fila {vistos_dni[datos['dni']]}."
            vistos_dni.setdefault(datos["dni"], numero)
        if datos.get("email"):
            correo = datos["email"].lower()
            if correo in vistos_email:
                errores["email"] = f"Repetido en la fila {vistos_email[correo]}."
            vistos_email.setdefault(correo, numero)

        serializer = AlumnoSerializer(data={k: v for k, v in datos.items() if v is not None})
        if not serializer.is_valid():
            for campo, mensajes in serializer.errors.items():
                errores.setdefault(campo, " ".join(str(m) for m in (mensajes if isinstance(mensajes, list) else [mensajes])))
        resultado.append({
            "fila": numero,
            "alumno": f"{datos.get('apellido') or '—'}, {datos.get('nombre') or '—'}",
            "dni": datos.get("dni") or "",
            "errores": errores,
            "serializer": serializer if not errores else None,
        })
    if not resultado:
        return [], "La hoja Alumnos no tiene filas cargadas."
    return resultado, None
