import os
import datetime
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.shortcuts import render
from django.utils import timezone
from rest_framework.decorators import api_view
from reportes.services import get_contabilidad_data, get_alumnos_data, get_admin_data, alumnos_filter_data, bonos_por_carrera_data, bonos_matriz_data, demografico_data, recaudacion_data
from reportes.services.nuevos_reportes_service import anulados_data, cobrado_esperado_data
from reportes import excel
from xhtml2pdf import pisa
from carreras.models import Estado, Carrera
from django.templatetags.static import static
from auditoria.models import registrar_log
from ctacte.services import importe_texto


# @api_view aplica la autenticación/permisos por defecto de DRF (JWT + rol) definidos
# en REST_FRAMEWORK.DEFAULT_*_CLASSES — sin esto, estas vistas eran funciones Django
# comunes que nunca pasaban por ahí y quedaban 100% públicas (bug de seguridad real,
# corregido en la revisión del módulo de Estadísticas).
@api_view(['POST'])
def log_export_estadisticas(request):
    """
    Los exports de Estadísticas (CSV y PDF vía window.print()) se generan
    100% en el navegador — no hay ningún request de descarga que loguear del
    lado del servidor. Este endpoint es un "ping" que dispara el JS al
    exportar, solo para dejar constancia en el log de quién exportó qué y
    cuándo.
    """
    tipo = request.data.get('tipo')  # 'csv' | 'pdf'
    tab = request.data.get('tab', '')
    if tipo not in ('csv', 'pdf'):
        return JsonResponse({'error': 'tipo inválido'}, status=400)

    registrar_log(
        'estadisticas', f'export_{tipo}',
        f"Exportó {tipo.upper()} del tab '{tab}' de Estadísticas",
        request=request, resultado='ok', detalle={'tab': tab},
    )
    return JsonResponse({'ok': True})


@api_view(['GET'])
def seccion_contabilidad(request):
    fecha_desde_raw = request.GET.get('fecha_desde')
    fecha_hasta_raw = request.GET.get('fecha_hasta')
    fecha_desde = fecha_hasta = None
    try:
        if fecha_desde_raw and fecha_hasta_raw:
            fecha_desde = datetime.datetime.strptime(fecha_desde_raw, '%Y-%m-%d').date()
            fecha_hasta = datetime.datetime.strptime(fecha_hasta_raw, '%Y-%m-%d').date()
    except ValueError:
        fecha_desde = fecha_hasta = None

    carrera_raw = request.GET.get('carrera')
    carrera_id = int(carrera_raw) if carrera_raw and carrera_raw.isdigit() else None

    return JsonResponse(get_contabilidad_data(fecha_desde, fecha_hasta, carrera_id))

@api_view(['GET'])
def seccion_alumnos(request):
    return JsonResponse(get_alumnos_data())

@api_view(['GET'])
def seccion_admin(request):
    return JsonResponse(get_admin_data())

def _imagen_pdf(nombre):
    """Ruta en disco de la imagen del encabezado o pie del PDF. Antes se pedía por
    HTTP al mismo servidor en cada PDF (lento, y falla sin red)."""
    from django.contrib.staticfiles import finders
    ruta = finders.find(nombre)
    return ruta or static(nombre)


def _filtros_listado(request):
    """Filtros del Listado de Alumnos, iguales para la tabla, el PDF y el Excel.
    Devuelve (filtros, descripción de la carrera o None)."""
    estados_plano = ",".join(request.GET.getlist("estado"))
    estados = [e.strip() for e in estados_plano.split(",") if e.strip().isdigit()]

    carrera_id = request.GET.get("carrera") or ""
    carrera_descripcion = None
    if carrera_id.isdigit():
        carrera_descripcion = Carrera.objects.filter(id_carrera=carrera_id).values_list('descripcion', flat=True).first()
        if carrera_descripcion is None:
            carrera_id = ""
    else:
        carrera_id = ""

    return {"estado": estados, "carrera": carrera_id or None, "search": (request.GET.get("search") or "").strip()}, carrera_descripcion


@api_view(['GET'])
def listado_alumnos(request):
    """Filas del Listado de Alumnos (una por alumno y carrera)."""
    filtros, _ = _filtros_listado(request)
    return JsonResponse({"filas": alumnos_filter_data(filtros)})


@api_view(['GET'])
def generar_pdf_alumnos(request):
    header_url = _imagen_pdf("header.png")
    footer_url = _imagen_pdf("footer.png")

    filtros, carrera_descripcion = _filtros_listado(request)
    estados_seleccionados = filtros["estado"]
    data_alumnos_filtrados = alumnos_filter_data(filtros)

    # ======== TÍTULO =========
    titulo_adicional = ""

    # Estados
    if estados_seleccionados:
        estado_descripciones = Estado.objects.filter(
            id_estado__in=estados_seleccionados
        ).values_list('descripcion', flat=True)

        if len(estado_descripciones) == 1:
            titulo_adicional += f" | Estado: {estado_descripciones[0]}"
        else:
            titulo_adicional += f" | Estados: {', '.join(estado_descripciones)}"
    # Carreras
    if carrera_descripcion:
        titulo_adicional += f" | Carrera: {carrera_descripcion}"

    contexto = {
        'titulo_reporte': 'Listado de Alumnos' + titulo_adicional,
        'fecha_generacion': timezone.localdate().strftime('%d/%m/%Y'),
        'data_alumnos': data_alumnos_filtrados,
        "header_url": header_url,
        "footer_url": footer_url,
    }

    html_string = render_to_string('reportes/reportes_alumnos_pdf.html', contexto)
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="Listado_de_alumnos.pdf"'
    pisa_status = pisa.CreatePDF(html_string, dest=response)

    if pisa_status.err:
        registrar_log('reportes', 'pdf_alumnos', 'Error al generar PDF de Listado de Alumnos',
                      request=request, resultado='error', detalle={'filtros': filtros})
        return HttpResponse('<h1>Error al generar el PDF</h1>' + html_string, status=500)

    registrar_log('reportes', 'pdf_alumnos', f"Generó PDF: Listado de Alumnos ({len(data_alumnos_filtrados)} registros)",
                  request=request, resultado='ok', detalle={'filtros': filtros, 'cantidad': len(data_alumnos_filtrados)})
    return response

@api_view(['GET'])
def bonos_matriz_view(request):
    carrera_id = request.GET.get('carrera')
    anio_raw   = request.GET.get('anio')
    ingresantes = request.GET.get('ingresantes', 'true').lower() == 'true'

    if not carrera_id or not str(carrera_id).isdigit():
        return JsonResponse({'error': 'Carrera requerida'}, status=400)

    try:
        anio = int(anio_raw)
    except (ValueError, TypeError):
        anio = timezone.localdate().year

    data = bonos_matriz_data(int(carrera_id), anio, ingresantes)
    return JsonResponse(data)

@api_view(['GET'])
def preview_bonos_por_carrera(request):
    fecha_desde_raw = request.GET.get("fecha_desde")
    fecha_hasta_raw = request.GET.get("fecha_hasta")

    today = timezone.localdate()
    try:
        fecha_desde = datetime.datetime.strptime(fecha_desde_raw, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        fecha_desde = today.replace(month=1, day=1)

    try:
        fecha_hasta = datetime.datetime.strptime(fecha_hasta_raw, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        fecha_hasta = today

    data = bonos_por_carrera_data(fecha_desde, fecha_hasta)
    return JsonResponse(data, safe=False)

@api_view(['GET'])
def generar_pdf_bonos_por_carrera(request):
    header_url = _imagen_pdf("header.png")
    footer_url = _imagen_pdf("footer.png")

    # ======== FILTROS DE FECHA =========
    fecha_desde_raw = request.GET.get("fecha_desde")
    fecha_hasta_raw = request.GET.get("fecha_hasta")

    today = timezone.localdate()
    try:
        fecha_desde = datetime.datetime.strptime(fecha_desde_raw, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        fecha_desde = today.replace(day=1).replace(month=1)

    try:
        fecha_hasta = datetime.datetime.strptime(fecha_hasta_raw, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        fecha_hasta = today

    # Obtener los datos del servicio
    data_bonos_por_carrera = bonos_por_carrera_data(fecha_desde, fecha_hasta)
    
    # Calcular totales
    total_general_bonos_count = sum(item['bonos_cobrados'] for item in data_bonos_por_carrera)
    total_general_cobrado_sum = sum(item['total_cobrado'] for item in data_bonos_por_carrera)

    contexto = {
        'titulo_reporte': 'Cuotas cobradas por carrera',
        'fecha_desde': fecha_desde.strftime('%d/%m/%Y'),
        'fecha_hasta': fecha_hasta.strftime('%d/%m/%Y'),
        'fecha_informe': today.strftime('%d/%m/%Y'),
        'data_reporte': data_bonos_por_carrera,
        'total_general_bonos': total_general_bonos_count,
        'total_general_cobrado': total_general_cobrado_sum,
        "header_url": header_url,
        "footer_url": footer_url,
    }

    html_string = render_to_string('reportes/reportes_bonos_pdf.html', contexto)
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="cuotas_por_carrera.pdf"'
    pisa_status = pisa.CreatePDF(html_string, dest=response)

    filtros_log = {'fecha_desde': str(fecha_desde), 'fecha_hasta': str(fecha_hasta)}
    if pisa_status.err:
        registrar_log('reportes', 'pdf_bonos', 'Error al generar PDF de Cuotas cobradas por carrera',
                      request=request, resultado='error', detalle={'filtros': filtros_log})
        return HttpResponse('<h1>Error al generar el PDF de bonos</h1>' + html_string, status=500)

    registrar_log('reportes', 'pdf_bonos', f"Generó PDF: Cuotas cobradas por carrera (total {importe_texto(total_general_cobrado_sum)})",
                  request=request, resultado='ok', detalle={'filtros': filtros_log, 'total_cobrado': total_general_cobrado_sum})
    return response


@api_view(['GET'])
def preview_demografico(request):
    carrera_id = request.GET.get("carrera")
    anio_raw   = request.GET.get("anio")

    carrera_id = int(carrera_id) if carrera_id and carrera_id.isdigit() else None
    anio       = int(anio_raw)   if anio_raw   and anio_raw.isdigit()   else None

    data = demografico_data(carrera_id=carrera_id, anio=anio)
    return JsonResponse(data, safe=False)


@api_view(['GET'])
def generar_pdf_demografico(request):
    header_url = _imagen_pdf("header.png")
    footer_url = _imagen_pdf("footer.png")

    carrera_id = request.GET.get("carrera")
    anio_raw   = request.GET.get("anio")

    carrera_id = int(carrera_id) if carrera_id and carrera_id.isdigit() else None
    anio       = int(anio_raw)   if anio_raw   and anio_raw.isdigit()   else None

    data = demografico_data(carrera_id=carrera_id, anio=anio)

    contexto = {
        "titulo_reporte": "Alumnos por localidad",
        "fecha_generacion": timezone.localdate().strftime("%d/%m/%Y"),
        "header_url": header_url,
        "footer_url": footer_url,
        **data,
    }

    html_string = render_to_string("reportes/reportes_demografico_pdf.html", contexto)
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="alumnos_por_localidad.pdf"'
    pisa_status = pisa.CreatePDF(html_string, dest=response)

    filtros_log = {'carrera_id': carrera_id, 'anio': anio}
    if pisa_status.err:
        registrar_log('reportes', 'pdf_demografico', 'Error al generar el PDF de Alumnos por localidad',
                      request=request, resultado='error', detalle={'filtros': filtros_log})
        return HttpResponse("<h1>Error al generar el PDF</h1>" + html_string, status=500)

    registrar_log('reportes', 'pdf_demografico', 'Generó PDF: Alumnos por localidad',
                  request=request, resultado='ok', detalle={'filtros': filtros_log})
    return response


def _parsear_rango_recaudacion(request):
    fecha_desde_raw = request.GET.get("fecha_desde")
    fecha_hasta_raw = request.GET.get("fecha_hasta")
    today = timezone.localdate()
    try:
        fecha_desde = datetime.datetime.strptime(fecha_desde_raw, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        fecha_desde = today.replace(month=1, day=1)
    try:
        fecha_hasta = datetime.datetime.strptime(fecha_hasta_raw, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        fecha_hasta = today
    return fecha_desde, fecha_hasta


@api_view(['GET'])
def preview_recaudacion(request):
    fecha_desde, fecha_hasta = _parsear_rango_recaudacion(request)
    comparar = request.GET.get("comparar", "").lower() in ("1", "true", "si")
    data = recaudacion_data(fecha_desde, fecha_hasta, comparar=comparar)
    return JsonResponse(data)


@api_view(['GET'])
def generar_pdf_recaudacion(request):
    header_url = _imagen_pdf("header.png")
    footer_url = _imagen_pdf("footer.png")

    fecha_desde, fecha_hasta = _parsear_rango_recaudacion(request)
    data = recaudacion_data(fecha_desde, fecha_hasta)

    contexto = {
        "titulo_reporte": "Recaudación",
        "fecha_desde": fecha_desde.strftime("%d/%m/%Y"),
        "fecha_hasta": fecha_hasta.strftime("%d/%m/%Y"),
        "fecha_generacion": timezone.localdate().strftime("%d/%m/%Y"),
        "header_url": header_url,
        "footer_url": footer_url,
        **data,
    }

    html_string = render_to_string("reportes/reportes_recaudacion_pdf.html", contexto)
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="recaudacion.pdf"'
    pisa_status = pisa.CreatePDF(html_string, dest=response)

    filtros_log = {'fecha_desde': str(fecha_desde), 'fecha_hasta': str(fecha_hasta)}
    if pisa_status.err:
        registrar_log('reportes', 'pdf_recaudacion', 'Error al generar PDF de Recaudación',
                      request=request, resultado='error', detalle={'filtros': filtros_log})
        return HttpResponse("<h1>Error al generar el PDF</h1>" + html_string, status=500)

    registrar_log('reportes', 'pdf_recaudacion', 'Generó PDF: Recaudación',
                  request=request, resultado='ok', detalle={'filtros': filtros_log})
    return response

# =====================================================================
# Sesión 51: cobrado vs. esperado (REP-32), pagos anulados (REP-34) y
# exportación a Excel (REP-33)
# =====================================================================
def _anio_de(request):
    valor = request.GET.get("anio") or ""
    return int(valor) if valor.isdigit() and 1990 <= int(valor) <= 2100 else timezone.localdate().year


def _carrera_de(request):
    valor = request.GET.get("carrera") or ""
    return int(valor) if valor.isdigit() else None


@api_view(['GET'])
def cobrado_esperado(request):
    return JsonResponse(cobrado_esperado_data(_anio_de(request), _carrera_de(request)))


@api_view(['GET'])
def pagos_anulados(request):
    desde, hasta = _parsear_rango_recaudacion(request)
    return JsonResponse(anulados_data(desde, hasta))


def _periodo(desde, hasta):
    return f"Período: {desde.strftime('%d/%m/%Y')} al {hasta.strftime('%d/%m/%Y')}"


def _excel_alumnos(request, libro):
    filtros, carrera = _filtros_listado(request)
    filas = alumnos_filter_data(filtros)
    lineas = []
    if filtros["estado"]:
        lineas.append("Estado: " + ", ".join(Estado.objects.filter(id_estado__in=filtros["estado"]).values_list('descripcion', flat=True)))
    if carrera:
        lineas.append(f"Carrera: {carrera}")
    if filtros["search"]:
        lineas.append(f"Búsqueda: {filtros['search']}")
    excel.agregar_hoja(libro, "Alumnos", "Listado de alumnos", [
        ("Legajo", "legajo", "texto"), ("Apellido", "apellido", "texto"), ("Nombre", "nombre", "texto"),
        ("DNI", "dni", "texto"), ("Carrera", "carrera", "texto"), ("Estado", "estado", "texto"),
        ("Año de ingreso", "anio_ingreso", "entero"), ("Teléfono", "telefono", "texto"),
        ("Correo", "email", "texto"), ("Dirección", "direccion", "texto"),
    ], filas, lineas)
    return "listado_de_alumnos", len(filas)


def _excel_cuotas(request, libro):
    desde, hasta = _parsear_rango_recaudacion(request)
    filas = bonos_por_carrera_data(desde, hasta)
    totales = {clave: sum(f[clave] for f in filas) for clave in ("bonos_cobrados", "monto_bonos_total", "vencidos", "inscripciones", "total_cobrado")}
    excel.agregar_hoja(libro, "Cuotas por carrera", "Cuotas cobradas por carrera", [
        ("Carrera", "carrera", "texto"), ("Cuotas cobradas", "bonos_cobrados", "entero"),
        ("Importe de cuotas", "monto_bonos_total", "importe"), ("Recargos", "vencidos", "importe"),
        ("Inscripciones", "inscripciones", "importe"), ("Total cobrado", "total_cobrado", "importe"),
    ], filas, [_periodo(desde, hasta)], {**totales, "carrera": "Total"})
    return "cuotas_por_carrera", len(filas)


def _excel_matriz(request, libro):
    carrera_id = _carrera_de(request)
    if not carrera_id:
        return None, 0
    anio = _anio_de(request)
    ingresantes = request.GET.get('ingresantes', 'true').lower() == 'true'
    datos = bonos_matriz_data(carrera_id, anio, ingresantes)
    columnas = [("Legajo", "legajo", "texto"), ("Alumno", "nombre", "texto")]
    columnas += [(mes, f"m{i}", "texto") for i, mes in enumerate(datos["meses"])]
    columnas += [("Pagadas", "total_pagados", "entero"), ("Parciales", "total_parciales", "entero")]
    filas = []
    for a in datos["alumnos"]:
        fila = {"legajo": a["legajo"], "nombre": a["nombre"] + (" (ingresante)" if a["es_ingresante"] else ""),
                "total_pagados": a["total_pagados"], "total_parciales": a["total_parciales"]}
        fila.update({f"m{i}": {"pagada": "Pagada", "parcial": "Parcial"}.get(e, "") for i, e in enumerate(a["estados"])})
        filas.append(fila)
    carrera = Carrera.objects.filter(pk=carrera_id).values_list('descripcion', flat=True).first() or ""
    excel.agregar_hoja(libro, f"Cuotas {anio}", f"Cuotas pagadas por mes — {carrera} {anio}", columnas, filas)
    return f"cuotas_por_mes_{anio}", len(filas)


def _excel_recaudacion(request, libro):
    desde, hasta = _parsear_rango_recaudacion(request)
    datos = recaudacion_data(desde, hasta, comparar=True)
    k = datos["kpis"]
    resumen = [
        {"dato": "Total recaudado", "valor": k["total_recaudado"], "anterior": datos["comparacion"]["kpis"]["total_recaudado"]},
        {"dato": "Cantidad de cobros", "valor": k["cantidad_pagos"], "anterior": datos["comparacion"]["kpis"]["cantidad_pagos"]},
        {"dato": "Cobro promedio", "valor": k["ticket_promedio"], "anterior": datos["comparacion"]["kpis"]["ticket_promedio"]},
    ]
    excel.agregar_hoja(libro, "Resumen", "Recaudación", [
        ("Dato", "dato", "texto"), ("Período", "valor", "importe"), ("Año anterior", "anterior", "importe"),
    ], resumen, [_periodo(desde, hasta), "Año anterior: el mismo período, un año antes"])
    excel.agregar_hoja(libro, "Por carrera", "Recaudación por carrera", [
        ("Carrera", "carrera", "texto"), ("Período", "monto", "importe"),
        ("Año anterior", "monto_anterior", "importe"), ("Variación %", "variacion", "pct"),
    ], datos["por_carrera"], [_periodo(desde, hasta)])
    excel.agregar_hoja(libro, "Por medio de pago", "Recaudación por medio de pago", [
        ("Medio de pago", "metodo", "texto"), ("Cobros", "cantidad", "entero"), ("Importe", "monto", "importe"), ("% del total", "pct", "pct"),
    ], datos["por_metodo"], [_periodo(desde, hasta)])
    excel.agregar_hoja(libro, "Por concepto", "Recaudación por concepto", [
        ("Concepto", "concepto", "texto"), ("Importe", "monto", "importe"),
    ], datos["por_concepto"], [_periodo(desde, hasta)])
    return "recaudacion", k["cantidad_pagos"]


def _excel_cobrado_esperado(request, libro):
    anio, carrera_id = _anio_de(request), _carrera_de(request)
    datos = cobrado_esperado_data(anio, carrera_id)
    lineas = [f"Año: {anio}"]
    if carrera_id:
        lineas.append("Carrera: " + (Carrera.objects.filter(pk=carrera_id).values_list('descripcion', flat=True).first() or ""))
    columnas_montos = [("Cuotas", "cuotas", "entero"), ("Esperado", "esperado", "importe"), ("Cobrado", "cobrado", "importe"),
                       ("Saldo", "saldo", "importe"), ("% cobrado", "pct", "pct")]
    t = datos["totales"]
    excel.agregar_hoja(libro, "Por mes", "Cobrado contra esperado, por mes", [("Mes", "mes", "texto")] + columnas_montos,
                       datos["por_mes"], lineas, {"mes": "Total", "esperado": t["esperado"], "cobrado": t["cobrado"], "saldo": t["saldo"], "pct": t["pct"]})
    excel.agregar_hoja(libro, "Por carrera", "Cobrado contra esperado, por carrera", [("Carrera", "carrera", "texto")] + columnas_montos,
                       datos["por_carrera"], lineas)
    return f"cobrado_vs_esperado_{anio}", len(datos["por_mes"])


def _excel_anulados(request, libro):
    desde, hasta = _parsear_rango_recaudacion(request)
    datos = anulados_data(desde, hasta)
    excel.agregar_hoja(libro, "Anulados", "Pagos anulados", [
        ("Recibo", "nro_recibo", "entero"), ("Fecha del cobro", "fecha_pago", "fecha_hora"),
        ("Anulado el", "fecha_anulacion", "fecha_hora"), ("Alumno", "alumno", "texto"),
        ("Importe", "importe", "importe"), ("Motivo", "motivo", "texto"),
        ("Anuló", "anulado_por", "texto"), ("Cobró", "registrado_por", "texto"),
    ], datos["pagos"], [_periodo(desde, hasta) + " (fecha de anulación)"], {"nro_recibo": "Total", "importe": datos["totales"]["importe"]})
    return "pagos_anulados", datos["totales"]["cantidad"]


def _excel_demografico(request, libro):
    carrera_id, anio_raw = _carrera_de(request), request.GET.get("anio") or ""
    datos = demografico_data(carrera_id=carrera_id, anio=int(anio_raw) if anio_raw.isdigit() else None)
    columnas = [("Localidad", "localidad", "texto"), ("Provincia", "provincia", "texto"), ("Alumnos", "cantidad", "entero")]
    excel.agregar_hoja(libro, "General", "Alumnos por localidad", columnas + [("% del total", "pct", "pct")], datos["general"])
    if datos["por_carrera"]:
        excel.agregar_hoja(libro, "Por carrera", f"Alumnos por localidad — {datos['carrera_nombre']}", columnas, datos["por_carrera"])
    excel.agregar_hoja(libro, "Ingresantes", "Ingresantes por localidad" + (f" — {datos['anio']}" if datos["anio"] else ""), columnas, datos["ingresantes"])
    return "alumnos_por_localidad", datos["total_general"]


EXPORTADORES = {
    "alumnos": _excel_alumnos,
    "cuotas": _excel_cuotas,
    "cuotas-por-mes": _excel_matriz,
    "recaudacion": _excel_recaudacion,
    "cobrado-esperado": _excel_cobrado_esperado,
    "anulados": _excel_anulados,
    "demografico": _excel_demografico,
}


@api_view(['GET'])
def exportar_excel(request, reporte):
    exportador = EXPORTADORES.get(reporte)
    if not exportador:
        return JsonResponse({'error': 'Reporte desconocido.'}, status=404)
    libro = excel.nuevo_libro()
    nombre, cantidad = exportador(request, libro)
    if not nombre:
        return JsonResponse({'error': 'Elegí una carrera.'}, status=400)
    registrar_log('reportes', 'excel', f"Exportó a Excel: {reporte} ({cantidad} registros)",
                  request=request, resultado='ok', detalle={'reporte': reporte, 'filtros': request.GET.dict()})
    return excel.respuesta_excel(libro, nombre)