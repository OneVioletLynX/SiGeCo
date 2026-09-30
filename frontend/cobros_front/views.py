from django.shortcuts import render, get_object_or_404
from django.http import HttpResponse
from django.conf import settings
import io
import os

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4, landscape
from pypdf import PdfReader, PdfWriter

from backend.ctacte.models import Pago, PagoDetalle, MesPago, MetodoPago
from frontend.middleware import requiere_seccion


def listado_cobros(request):
    """Listado de cobros con filtros."""
    return render(request, 'cobros/cobros_listado.html')


def cobros(request):
    """Pantalla de registrar cobro."""
    meses   = MesPago.objects.all().order_by('id_mes')
    metodos = MetodoPago.objects.all().order_by('id_metodo_pago')
    return render(request, 'cobros/index.html', {'meses': meses, 'metodos': metodos})



@requiere_seccion('cobros')
def comprobante_cobro_pdf(request, id_pago):
    """
    Comprobante del pago superpuesto sobre shared/pdf/plantilla.pdf, repetido
    en 3 columnas (se recortan 3 copias por hoja A4 apaisada).
    2026-09-29: concepto real por ítem, mes con año, método y N.º de
    comprobante, estado real de la cursada, marca de pago parcial, sello
    ANULADO, hora local, y el renglón se achica si hay muchos ítems (antes se
    salía de la hoja).
    """
    from django.utils import timezone
    from backend.ctacte.models import Cuota
    from backend.ctacte.constantes import CONCEPTO_RECARGO, CONCEPTO_INSCRIPCION, nombre_mes

    pago     = get_object_or_404(Pago.todos, id_pago=id_pago)
    detalles = list(
        PagoDetalle.todos.filter(pago=pago).select_related("mes", "carrera")
        .order_by("anio_pago", "mes_id", "id_concepto_id")
    )
    alumno   = pago.id_alumno

    carrera_nombre = ""
    anio_ingreso   = ""
    estado_cursada = ""
    primer_detalle = detalles[0] if detalles else None
    qs_cc = alumno.carreras_cursadas.select_related("carrera", "id_estado")
    cc = (qs_cc.filter(carrera=primer_detalle.carrera).first() if primer_detalle else None) or qs_cc.first()
    if cc:
        carrera_nombre = cc.carrera.descripcion
        anio_ingreso   = cc.anio_ingreso
        estado_cursada = cc.id_estado.descripcion

    # Qué ítems son pagos a cuenta (cubren solo parte de la cuota)
    importes_cuota = {
        (c.carrera_id, c.mes_id, c.anio): c.importe
        for c in Cuota.objects.filter(alumno=alumno, carrera_id__in={d.carrera_id for d in detalles})
    }

    # Lo pagado a cada cuota por OTROS pagos vigentes anteriores a este, para
    # distinguir "a cuenta" (la cuota sigue incompleta) de "saldo" (este pago
    # la completa después de un pago parcial).
    previos = {}
    for d in (PagoDetalle.objects
              .filter(pago__id_alumno=alumno, carrera_id__in={d.carrera_id for d in detalles})
              .exclude(pago=pago).exclude(id_concepto_id=CONCEPTO_RECARGO)
              .select_related("pago")):
        anterior = (d.pago.fecha_pago, d.pago_id) < (pago.fecha_pago, pago.id_pago)
        if anterior:
            clave = (d.carrera_id, d.mes_id, d.anio_pago)
            previos[clave] = previos.get(clave, 0) + d.importe

    def concepto(det):
        if det.id_concepto_id == CONCEPTO_RECARGO:
            return "Recargo"
        base = "Inscripción" if det.id_concepto_id == CONCEPTO_INSCRIPCION else "Cuota"
        clave = (det.carrera_id, det.mes_id, det.anio_pago)
        total = importes_cuota.get(clave)
        if not total or det.importe >= total:
            return base
        antes = previos.get(clave, 0)
        return f"{base} (saldo)" if antes and antes + det.importe >= total else f"{base} (a cuenta)"

    MESES_CORTOS = {1: "Ene", 2: "Feb", 3: "Mar", 4: "Abr", 5: "May", 6: "Jun", 7: "Jul",
                    8: "Ago", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dic", 13: "Insc"}

    def importe(valor):
        return "$" + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    fecha_txt = timezone.localtime(pago.fecha_pago).strftime("%d/%m/%Y %H:%M") if pago.fecha_pago else ""
    metodo_txt = pago.id_metodo_pago.descripcion if pago.id_metodo_pago else ""
    if pago.nro_comprobante:
        metodo_txt += f" — N.º {pago.nro_comprobante}"

    packet = io.BytesIO()
    can    = canvas.Canvas(packet, pagesize=landscape(A4))

    def write(x, y, text, tam=10):
        can.setFont("Helvetica", tam)
        can.drawString(x, y, str(text))

    columnas_x = [65, 335, 605]
    y_fecha   = 450
    y_nombre  = 432
    y_estado  = 414
    y_carrera = 385
    y_anio    = 366
    y_tabla   = 300
    y_limite  = 62          # debajo de esto está el total
    y_total   = 45

    # Si hay muchos ítems, se achica el renglón para que entren todos
    n = max(len(detalles), 1)
    salto_fila = min(22, (y_tabla - y_limite) / n)
    tam_fila = 10 if salto_fila >= 14 else max(6, salto_fila * 0.7)

    for x_base in columnas_x:
        write(x_base, y_fecha,   fecha_txt)
        write(x_base, y_nombre,  f"{alumno.apellido.upper()} {alumno.nombre.upper()}")
        write(x_base, y_estado,  estado_cursada)
        write(x_base, y_carrera, carrera_nombre)
        write(x_base, y_anio,    anio_ingreso)
        # Método (y N.º) a la derecha del renglón "Año": no pisa el encabezado de la tabla
        write(x_base + 70, y_anio, f"Pago: {metodo_txt}"[:42], 8)

        y = y_tabla
        for det in detalles:
            write(x_base - 40,  y, f"{MESES_CORTOS.get(det.mes_id, det.mes_id)} {det.anio_pago}", tam_fila)
            write(x_base + 30,  y, concepto(det), tam_fila)
            write(x_base + 130, y, importe(det.importe), tam_fila)
            y -= salto_fila

        write(x_base + 130, y_total, importe(pago.importe_total))

        if pago.anulado:
            can.saveState()
            can.setFillColorRGB(0.86, 0.15, 0.15)
            can.setFont("Helvetica-Bold", 40)
            can.translate(x_base + 95, 230)
            can.rotate(35)
            can.drawCentredString(0, 0, "ANULADO")
            can.restoreState()
            write(x_base - 40, y_carrera + 10, f"ANULADO: {pago.motivo_anulacion or ''}"[:58], 7)

    can.save()
    packet.seek(0)

    plantilla_path = os.path.join(
        settings.BASE_DIR,
        "shared", "static", "shared", "pdf", "plantilla.pdf"
    )

    template_pdf = PdfReader(open(plantilla_path, "rb"))
    overlay_pdf  = PdfReader(packet)

    writer = PdfWriter()
    page   = template_pdf.pages[0]
    page.merge_page(overlay_pdf.pages[0])
    writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)

    response = HttpResponse(output, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename=comprobante_{id_pago}.pdf'
    return response