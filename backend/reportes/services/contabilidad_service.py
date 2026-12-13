from reportes.repositories.contabilidad_repo import get_kpis_cont, get_charts_cont, get_lista_carreras


def get_contabilidad_data(fecha_desde=None, fecha_hasta=None, carrera_id=None):
    """Datos de la pestaña Contabilidad. Los gráficos los arma el navegador
    (estadisticas.js) con el mismo estilo para todos."""
    kpis = get_kpis_cont()["kpis"]
    datos = get_charts_cont(fecha_desde, fecha_hasta, carrera_id)
    kpis["proyeccion_ingresos"] = datos["proyeccion_ingresos"]
    kpis["cuotas_restantes_ciclo"] = datos["cuotas_restantes_ciclo"]

    return {
        "kpis": kpis,
        "top_morosos": datos["top_morosos"],
        "carreras_filtro": get_lista_carreras(),
        "periodo": datos["periodo"],
        "series": {
            "ingresos": {"meses": datos["meses_ingresos"], "valores": datos["ingresos_mensuales"]},
            "medios_pago": datos["medios_pago"],
            "deuda_promedio": {"carreras": datos["carreras"], "valores": datos["deuda_promedio"]},
            "demora": {"meses": datos["meses_demora"], "valores": datos["demora_mensual"]},
        },
    }
