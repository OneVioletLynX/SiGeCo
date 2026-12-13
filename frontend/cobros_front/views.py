from django.shortcuts import render, get_object_or_404
from django.http import HttpResponse
from django.conf import settings
import io
import os

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4, landscape
from pypdf import PdfReader, PdfWriter

from backend.ctacte.models import Pago, PagoDetalle, MesPago, MetodoPago, SaldoFavor
from frontend.middleware import requiere_seccion


@requiere_seccion('cobros')   # ADM-03: el Coordinador no entra a Cobros
def listado_cobros(request):
    """Listado de cobros con filtros."""
    return render(request, 'cobros/cobros_listado.html')


@requiere_seccion('cobros')   # ADM-03: el Coordinador no entra a Cobros
def cobros(request):
    """Pantalla de registrar cobro."""
    metodos = MetodoPago.objects.filter(activo=True).order_by('descripcion')
    return render(request, 'cobros/index.html', {'metodos': metodos})


@requiere_seccion('cobros')   # ADM-03: el Coordinador no entra a Cobros
def deudores(request):
    """Alumnos con cuotas adeudadas."""
    return render(request, 'cobros/deudores.html')


@requiere_seccion('cobros')   # ADM-03: el Coordinador no entra a Cobros
def caja(request):
    """Caja del día."""
    return render(request, 'cobros/caja.html')


def _importe(valor):
    """$ 80.000,00 — formato único de importes del sistema."""
    return "$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _logo_instituto():
    """Logo cargado en Configuración (ADM-27) como data URI para el PDF, o ""."""
    import base64
    from django.db import connection
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT logo, logo_tipo FROM config_instituto WHERE id = 1")
            fila = cursor.fetchone()
        if fila and fila[0] and fila[1] in ("image/png", "image/jpeg"):
            return f"data:{fila[1]};base64,{base64.b64encode(bytes(fila[0])).decode()}"
    except Exception:
        pass
    return ""


def _nombre_instituto():
    """Nombre cargado en Configuración del instituto (la app de configuración
    no está instalada en este sitio: se lee la tabla directo)."""
    from django.db import connection
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT nombre FROM config_instituto WHERE id = 1")
            fila = cursor.fetchone()
        return fila[0] if fila else ""
    except Exception:
        return ""


@requiere_seccion('cobros')
def estado_cuenta_pdf(request, id_alumno):
    """
    Estado de cuenta de un alumno en PDF: por cada carrera, sus cuotas con
    vencimiento, importe, pagado y saldo, y debajo los pagos registrados.
    Para entregar en mano o adjuntar a un correo.
    """
    from datetime import date
    from django.template.loader import render_to_string
    from django.utils import timezone
    from xhtml2pdf import pisa
    from backend.alumnos.models import Alumno
    from backend.ctacte.models import Cuota
    from backend.ctacte.constantes import (
        ESTADO_PAGADA, CONCEPTO_RECARGO, clave_orden, fecha_vencimiento, nombre_mes, dia_vencimiento,
    )

    alumno = get_object_or_404(Alumno, pk=id_alumno)
    hoy = date.today()

    carreras = []
    total_adeudado = 0
    for cc in alumno.carreras_cursadas.select_related("carrera", "id_estado").order_by("anio_ingreso"):
        cuotas = sorted(
            Cuota.objects.filter(alumno=alumno, carrera=cc.carrera).select_related("mes", "estado"),
            key=lambda c: clave_orden(c.anio, c.mes_id),
        )
        filas, adeudado = [], 0
        for c in cuotas:
            pagada = c.estado_id == ESTADO_PAGADA
            saldo = 0 if pagada else max(c.importe - c.importe_pagado, 0)
            venc = fecha_vencimiento(c.anio, c.mes_id)
            estado = c.estado.descripcion
            if not pagada and venc and hoy > venc and estado == "Pendiente":
                estado = "Vencida"
            adeudado += saldo
            filas.append({
                "cuota": f"{nombre_mes(c.mes_id, c.mes.descripcion)} {c.anio}",
                "vencimiento": venc.strftime("%d/%m/%Y") if venc else "—",
                "estado": estado,
                "importe": _importe(c.importe),
                "pagado": _importe(c.importe_pagado) if c.importe_pagado else "—",
                "saldo": _importe(saldo) if saldo else "—",
                "adeuda": not pagada,
            })
        total_adeudado += adeudado
        carreras.append({
            "nombre": cc.carrera.descripcion,
            "anio_ingreso": cc.anio_ingreso,
            "estado": cc.id_estado.descripcion,
            "cuotas": filas,
            "adeudado": _importe(adeudado),
            "al_dia": adeudado == 0,
        })

    pagos = []
    for p in Pago.objects.filter(id_alumno=alumno).select_related("id_metodo_pago").order_by("fecha_pago", "id_pago"):
        metodo = p.id_metodo_pago.descripcion if p.id_metodo_pago else ""
        pagos.append({
            "fecha": timezone.localtime(p.fecha_pago).strftime("%d/%m/%Y") if p.fecha_pago else "—",
            "recibo": f"{p.nro_recibo:08d}" if p.nro_recibo else "—",
            "metodo": "—" if "no especificado" in metodo.lower() else metodo,
            "importe": _importe(p.importe_total),
        })
    total_pagado = sum((p.importe_total for p in Pago.objects.filter(id_alumno=alumno)), 0)
    # Saldo a favor de cobros anteriores (COB-25)
    from django.db.models import Sum
    from backend.ctacte.models import SaldoFavor
    a_favor = SaldoFavor.objects.filter(alumno=alumno, anulado=False).aggregate(t=Sum("importe"))["t"] or 0

    html = render_to_string("cobros/estado_cuenta_pdf.html", {
        "instituto": _nombre_instituto(),
        "logo": _logo_instituto(),
        "alumno": alumno,
        "emitido": timezone.localtime().strftime("%d/%m/%Y %H:%M"),
        "dia_vencimiento": dia_vencimiento(),
        "carreras": carreras,
        "pagos": pagos,
        "total_adeudado": _importe(total_adeudado),
        "total_pagado": _importe(total_pagado),
        "al_dia": total_adeudado == 0,
        "saldo_a_favor": _importe(a_favor) if a_favor > 0 else "",
    })
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="estado_de_cuenta_{alumno.id_alumno}.pdf"'
    resultado = pisa.CreatePDF(html, dest=response, encoding="utf-8")
    if resultado.err:
        return HttpResponse("No se pudo generar el estado de cuenta.", status=500)
    return response



@requiere_seccion('cobros')
def comprobante_cobro_pdf(request, id_pago):
    """
    Comprobante del pago superpuesto sobre shared/pdf/plantilla.pdf, repetido
    en 3 columnas (se recortan 3 copias por hoja A4 apaisada).
    2026-09-29: concepto real por ítem, mes con año, método y N.º de
    comprobante, estado real de la cursada, marca de pago parcial, sello
    ANULADO, hora local, y el renglón se achica si hay muchos ítems (antes se
    salía de la hoja).
    2026-12-08: número de recibo, DNI y quién cobró; el método ya no se corta
    a 42 caracteres (se achica la letra hasta que entra).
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

    importe = _importe

    fecha_txt = timezone.localtime(pago.fecha_pago).strftime("%d/%m/%Y %H:%M") if pago.fecha_pago else ""
    metodo_txt = pago.id_metodo_pago.descripcion if pago.id_metodo_pago else ""
    if pago.nro_comprobante:
        metodo_txt += f" — N.º {pago.nro_comprobante}"

    packet = io.BytesIO()
    can    = canvas.Canvas(packet, pagesize=landscape(A4))

    def write(x, y, text, tam=10, fuente="Helvetica"):
        can.setFont(fuente, tam)
        can.drawString(x, y, str(text))

    def write_ajustado(x, y, text, ancho, tam=8, minimo=5):
        """Escribe achicando la letra hasta que el texto entra en `ancho`
        (si ni con la mínima entra, lo corta con puntos suspensivos)."""
        text = str(text)
        while tam > minimo and can.stringWidth(text, "Helvetica", tam) > ancho:
            tam -= 0.5
        while len(text) > 4 and can.stringWidth(text, "Helvetica", tam) > ancho:
            text = text[:-2].rstrip() + "…"
        write(x, y, text, tam)

    recibo_txt = f"Recibo N.º {pago.nro_recibo:08d}" if pago.nro_recibo else f"Pago N.º {pago.id_pago}"
    dni_txt = f"DNI {alumno.dni}" if alumno.dni else ""
    cobro_txt = f"Cobró: {pago.registrado_por}" if pago.registrado_por else ""

    columnas_x = [65, 335, 605]
    y_fecha   = 450
    y_nombre  = 432
    y_estado  = 414
    y_carrera = 385
    y_anio    = 366
    y_tabla   = 300
    y_limite  = 88          # debajo de esto van "Cobró" y el total
    y_cobro   = 70
    y_total   = 45

    # COB-25: el saldo a favor que deja o usa este pago explica la diferencia entre
    # los renglones y el total (el total es la plata que entró)
    extras = []
    movimientos = SaldoFavor.objects.filter(pago=pago)
    if not pago.anulado:          # un pago anulado muestra lo que había movido
        movimientos = movimientos.filter(anulado=False)
    for mov in movimientos.order_by("id_saldo"):
        if mov.importe > 0:
            extras.append(("Queda a favor", importe(mov.importe)))
        elif mov.importe < 0:
            extras.append(("Saldo a favor usado", "- " + importe(-mov.importe)))

    # Si hay muchos ítems, se achica el renglón para que entren todos
    n = max(len(detalles) + len(extras), 1)
    salto_fila = min(22, (y_tabla - y_limite) / n)
    tam_fila = 10 if salto_fila >= 14 else max(6, salto_fila * 0.7)

    for x_base in columnas_x:
        write(x_base, y_fecha,   fecha_txt)
        write(x_base + 105, y_fecha, recibo_txt, 9, "Helvetica-Bold")
        write_ajustado(x_base, y_nombre, f"{alumno.apellido.upper()} {alumno.nombre.upper()}", 215, 10, 7)
        write(x_base, y_estado,  estado_cursada)
        write(x_base + 105, y_estado, dni_txt, 9)
        write_ajustado(x_base, y_carrera, carrera_nombre, 215, 10, 7)
        write(x_base, y_anio,    anio_ingreso)
        # Método (y N.º) a la derecha del renglón "Año": no pisa el encabezado de la tabla
        write_ajustado(x_base + 70, y_anio, f"Pago: {metodo_txt}", 150, 8)
        write_ajustado(x_base - 40, y_cobro, cobro_txt, 255, 7)

        y = y_tabla
        for det in detalles:
            write(x_base - 40,  y, f"{MESES_CORTOS.get(det.mes_id, det.mes_id)} {det.anio_pago}", tam_fila)
            write(x_base + 30,  y, concepto(det), tam_fila)
            write(x_base + 130, y, importe(det.importe), tam_fila)
            y -= salto_fila
        for texto, monto in extras:
            write(x_base + 30,  y, texto, tam_fila)
            write(x_base + 130, y, monto, tam_fila)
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