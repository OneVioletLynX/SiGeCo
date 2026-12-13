"""Exportación de los reportes a Excel (.xlsx), REP-33.

Cada reporte describe sus columnas con (encabezado, clave, tipo) y se arma
una hoja con título, filtros, encabezado en negrita, formato de importe y
fecha, filtros de Excel y la primera fila fija.
"""
import io
from datetime import date, datetime

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FORMATOS = {
    'importe': '"$" #,##0.00',
    'entero': '#,##0',
    'pct': '0.0" %"',
    'fecha': 'DD/MM/YYYY',
    'fecha_hora': 'DD/MM/YYYY HH:MM',
}
ANCHOS = {'importe': 16, 'entero': 10, 'pct': 10, 'fecha': 12, 'fecha_hora': 17}
COLOR_PRIMARIO = '053D4E'


def _valor(valor, tipo):
    if valor in (None, ''):
        return None
    if tipo in ('fecha', 'fecha_hora') and isinstance(valor, str):
        try:
            d = datetime.fromisoformat(valor)
        except ValueError:
            return valor
        d = d.replace(tzinfo=None)   # Excel no maneja zonas horarias
        return d.date() if tipo == 'fecha' else d
    if isinstance(valor, datetime) and valor.tzinfo:
        return valor.replace(tzinfo=None)
    return valor


def agregar_hoja(libro, nombre, titulo, columnas, filas, filtros=None, totales=None):
    """Agrega una hoja. `columnas`: lista de (encabezado, clave, tipo).
    `filtros`: líneas de texto bajo el título. `totales`: dict clave -> valor."""
    hoja = libro.create_sheet(nombre[:31])
    hoja.append([titulo])
    hoja['A1'].font = Font(bold=True, size=14, color=COLOR_PRIMARIO)
    for linea in (filtros or []):
        hoja.append([linea])
        hoja.cell(row=hoja.max_row, column=1).font = Font(color='6B7280')
    hoja.append([])

    fila_encabezado = hoja.max_row + 1
    hoja.append([c[0] for c in columnas])
    for i in range(1, len(columnas) + 1):
        celda = hoja.cell(row=fila_encabezado, column=i)
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor=COLOR_PRIMARIO)
        celda.alignment = Alignment(vertical='center')

    for fila in filas:
        hoja.append([_valor(fila.get(clave), tipo) for _, clave, tipo in columnas])

    if totales:
        hoja.append([totales.get(clave, 'Total' if i == 0 else None) for i, (_, clave, _) in enumerate(columnas)])
        for i in range(1, len(columnas) + 1):
            hoja.cell(row=hoja.max_row, column=i).font = Font(bold=True)

    ultima = hoja.max_row
    for i, (encabezado, _, tipo) in enumerate(columnas, start=1):
        letra = get_column_letter(i)
        if tipo in FORMATOS:
            for (celda,) in hoja.iter_rows(min_row=fila_encabezado + 1, max_row=ultima, min_col=i, max_col=i):
                celda.number_format = FORMATOS[tipo]
        largo = max([len(str(encabezado))] + [len(str(f.get(c[1]) or '')) for f in filas[:500] for c in [columnas[i - 1]]])
        hoja.column_dimensions[letra].width = min(max(ANCHOS.get(tipo, 10), largo + 2), 50)

    if filas:
        hoja.auto_filter.ref = f"A{fila_encabezado}:{get_column_letter(len(columnas))}{fila_encabezado + len(filas)}"
    hoja.freeze_panes = hoja.cell(row=fila_encabezado + 1, column=1)
    return hoja


def nuevo_libro():
    libro = Workbook()
    libro.remove(libro.active)
    return libro


def respuesta_excel(libro, nombre_archivo):
    buffer = io.BytesIO()
    libro.save(buffer)
    respuesta = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre_archivo}.xlsx"'
    return respuesta


def texto_fecha(d):
    return d.strftime('%d/%m/%Y') if isinstance(d, (date, datetime)) else str(d)
