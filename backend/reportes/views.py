import os
import datetime
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.shortcuts import render
from rest_framework.decorators import api_view
from reportes.services import get_contabilidad_data, get_alumnos_data, get_admin_data, alumnos_filter_data, bonos_por_carrera_data, bonos_matriz_data, demografico_data, recaudacion_data
from xhtml2pdf import pisa
from carreras.models import Estado, Carrera
from django.templatetags.static import static
from auditoria.models import registrar_log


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

@api_view(['GET'])
def generar_pdf_alumnos(request):
    header_url = request.build_absolute_uri(static("header.png"))
    footer_url = request.build_absolute_uri(static("footer.png"))

    # ======== ESTADOS =========
    estados_raw = request.GET.getlist("estado")
    if not estados_raw or estados_raw == ["all"]:
        estados_seleccionados = []
    else:
        estados_plano = ",".join(estados_raw)
        estados_seleccionados = [
            e.strip() for e in estados_plano.split(",") if e.strip().isdigit()
        ]

    # ======== CARRERA =========
    carrera_seleccionada_id = request.GET.get("carrera")
    carrera_descripcion = None
    if carrera_seleccionada_id in [None, "", "all"]:
        carrera_seleccionada_id = None
    elif carrera_seleccionada_id.isdigit():
        try:
            carrera_obj = Carrera.objects.get(id_carrera=carrera_seleccionada_id)
            carrera_descripcion = carrera_obj.descripcion
        except Carrera.DoesNotExist:
            carrera_seleccionada_id = None

    filtros = {
        "estado": estados_seleccionados,
        "carrera": carrera_seleccionada_id,
        "search": request.GET.get("search"),
    }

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
        'fecha_generacion': datetime.date.today().strftime('%d/%m/%Y'),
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
        anio = datetime.date.today().year

    data = bonos_matriz_data(int(carrera_id), anio, ingresantes)
    return JsonResponse(data)

@api_view(['GET'])
def preview_bonos_por_carrera(request):
    fecha_desde_raw = request.GET.get("fecha_desde")
    fecha_hasta_raw = request.GET.get("fecha_hasta")

    today = datetime.date.today()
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
    header_url = request.build_absolute_uri(static("header.png"))
    footer_url = request.build_absolute_uri(static("footer.png"))

    # ======== FILTROS DE FECHA =========
    fecha_desde_raw = request.GET.get("fecha_desde")
    fecha_hasta_raw = request.GET.get("fecha_hasta")

    today = datetime.date.today()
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
        'titulo_reporte': 'Bonos Cooperadores Cobrados por Carrera',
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
    response['Content-Disposition'] = 'attachment; filename="bonos_por_carrera.pdf"'
    pisa_status = pisa.CreatePDF(html_string, dest=response)

    filtros_log = {'fecha_desde': str(fecha_desde), 'fecha_hasta': str(fecha_hasta)}
    if pisa_status.err:
        registrar_log('reportes', 'pdf_bonos', 'Error al generar PDF de Bonos por Carrera',
                      request=request, resultado='error', detalle={'filtros': filtros_log})
        return HttpResponse('<h1>Error al generar el PDF de bonos</h1>' + html_string, status=500)

    registrar_log('reportes', 'pdf_bonos', f"Generó PDF: Bonos Cooperadores por Carrera (total ${total_general_cobrado_sum})",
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
    header_url = request.build_absolute_uri(static("header.png"))
    footer_url = request.build_absolute_uri(static("footer.png"))

    carrera_id = request.GET.get("carrera")
    anio_raw   = request.GET.get("anio")

    carrera_id = int(carrera_id) if carrera_id and carrera_id.isdigit() else None
    anio       = int(anio_raw)   if anio_raw   and anio_raw.isdigit()   else None

    data = demografico_data(carrera_id=carrera_id, anio=anio)

    contexto = {
        "titulo_reporte": "Reporte Demográfico",
        "fecha_generacion": datetime.date.today().strftime("%d/%m/%Y"),
        "header_url": header_url,
        "footer_url": footer_url,
        **data,
    }

    html_string = render_to_string("reportes/reportes_demografico_pdf.html", contexto)
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="reporte_demografico.pdf"'
    pisa_status = pisa.CreatePDF(html_string, dest=response)

    filtros_log = {'carrera_id': carrera_id, 'anio': anio}
    if pisa_status.err:
        registrar_log('reportes', 'pdf_demografico', 'Error al generar PDF Demográfico',
                      request=request, resultado='error', detalle={'filtros': filtros_log})
        return HttpResponse("<h1>Error al generar el PDF</h1>" + html_string, status=500)

    registrar_log('reportes', 'pdf_demografico', 'Generó PDF: Reporte Demográfico',
                  request=request, resultado='ok', detalle={'filtros': filtros_log})
    return response


def _parsear_rango_recaudacion(request):
    fecha_desde_raw = request.GET.get("fecha_desde")
    fecha_hasta_raw = request.GET.get("fecha_hasta")
    today = datetime.date.today()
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
    data = recaudacion_data(fecha_desde, fecha_hasta)
    return JsonResponse(data)


@api_view(['GET'])
def generar_pdf_recaudacion(request):
    header_url = request.build_absolute_uri(static("header.png"))
    footer_url = request.build_absolute_uri(static("footer.png"))

    fecha_desde, fecha_hasta = _parsear_rango_recaudacion(request)
    data = recaudacion_data(fecha_desde, fecha_hasta)

    contexto = {
        "titulo_reporte": "Recaudación",
        "fecha_desde": fecha_desde.strftime("%d/%m/%Y"),
        "fecha_hasta": fecha_hasta.strftime("%d/%m/%Y"),
        "fecha_generacion": datetime.date.today().strftime("%d/%m/%Y"),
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