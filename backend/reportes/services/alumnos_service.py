from reportes.repositories.alumnos_repo import (
    get_kpis_alumnos, get_charts_alumnos, get_cambios_de_carrera,
)


def get_alumnos_data():
    """Datos de la pestaña Alumnos. Los gráficos los arma el navegador
    (estadisticas.js) con el mismo estilo para todos."""
    kpis = get_kpis_alumnos()["kpis"]
    datos = get_charts_alumnos()["charts_data"]
    cambios = get_cambios_de_carrera()
    kpis["cambio_carrera"] = {
        "label": "Cambiaron de carrera",
        "value": f'{cambios["alumnos"]} ({cambios["porcentaje"]})',
    }
    return {
        "kpis": kpis,
        "series": {
            "anios": datos["years"],
            "ingresantes": datos["ingresantes"],
            "egresados": datos["egresados"],
            "por_carrera": datos["por_carrera"],
            "por_genero": datos["por_genero"],
            "por_edad": {"grupos": ["Hasta 22", "23 a 27", "28 a 32", "33 o más"], "valores": datos["por_edad"]},
            "por_geografia": datos["por_geografia"],
            "cambios_por_anio": [cambios["por_anio"].get(int(a), 0) for a in datos["years"]],
            "cambios_pares": cambios["pares"],
        },
        "datos_cargados": {
            "con_edad": datos["con_edad"],
            "con_genero": datos["con_genero"],
            "total_alumnos": datos["total_alumnos"],
            "cambio_total": cambios["total_alumnos"],
        },
    }
