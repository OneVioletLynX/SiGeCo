const metaApiEstadisticas = document.querySelector('meta[name="api-base"]');
const BASE_API =
    (window.API_BASE && String(window.API_BASE).trim()) ||
    (metaApiEstadisticas ? metaApiEstadisticas.content.trim() : "") ||
    "http://127.0.0.1:8000";

// Ping de log (no bloqueante): los exports de Estadísticas son 100% client-side
// (CSV armado en JS, PDF vía window.print()), así que no hay ningún request de
// descarga que el backend pueda loguear por sí solo — este ping deja constancia
// de quién exportó qué y cuándo, sin condicionar la descarga a su resultado.
function logExportEstadisticas(tipo, tab) {
    authFetch(`${BASE_API}/api/estadisticas/log-export/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tipo, tab }),
    }).catch(() => {});
}

const tryFetch = async (url) => {
    try {
        const response = await authFetch(url);
        if (!response || !response.ok) {
            console.error("Error al consultar", url, response && response.status);
            showAlert("No se pudieron cargar los datos de estadísticas.", "error");
            return null;
        }
        return await response.json();
    } catch (ex) {
        console.error(ex);
        showAlert("No se pudieron cargar los datos de estadísticas.", "error");
        return null;
    }
};

// ==========================================
// ESTADO DE CARGA (skeleton)
// ==========================================
function setLoading(kpiGridId, chartGridId, loading) {
    const kpiGrid = document.getElementById(kpiGridId);
    const chartGrid = document.getElementById(chartGridId);
    if (kpiGrid) kpiGrid.classList.toggle('loading', loading);
    if (chartGrid) chartGrid.classList.toggle('loading', loading);
}

// ==========================================
// DELTA INTERANUAL (▲/▼ %)
// ==========================================
function renderDelta(elId, variacionPct) {
    const el = document.getElementById(elId);
    if (!el) return;
    if (variacionPct === null || variacionPct === undefined) {
        el.textContent = '';
        el.className = 'kpi-delta';
        return;
    }
    const subiendo = variacionPct >= 0;
    el.className = 'kpi-delta ' + (subiendo ? 'up' : 'down');
    el.textContent = `${subiendo ? '▲' : '▼'} ${Math.abs(variacionPct)}% vs año anterior`;
}

// Datos de la última carga de cada tab, para exportar CSV.
let ultimaDataContabilidad = null;
let ultimaDataAlumnos = null;
let ultimaDataAdmin = null;
let carrerasFiltroPobladas = false;

function renderTopMorosos(topMorosos) {
    const tbody = document.getElementById('tablaTopMorosos');
    if (!tbody) return;
    if (!topMorosos || !topMorosos.length) {
        tbody.innerHTML = '<tr><td colspan="3">No hay deudas pendientes para este filtro.</td></tr>';
        return;
    }
    const fmt = (n) => `$${Number(n).toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    tbody.innerHTML = topMorosos.map(m =>
        `<tr><td>${m.alumno}</td><td>${m.carrera}</td><td>${fmt(m.deuda)}</td></tr>`
    ).join('');
}

function poblarFiltroCarreras(carreras) {
    const select = document.getElementById('contCarreraFiltro');
    if (!select || carrerasFiltroPobladas || !carreras) return;
    carreras.forEach(c => {
        const opt = document.createElement('option');
        opt.value = c.id_carrera;
        opt.textContent = c.descripcion;
        select.appendChild(opt);
    });
    carrerasFiltroPobladas = true;
}

// ==========================================
// CONTABILIDAD
// ==========================================
const iniciarDashboardContabilidad = async (fechaDesde, fechaHasta, carreraId) => {
    setLoading('kpiGridContabilidad', 'chartGridContabilidad', true);

    const params = new URLSearchParams();
    if (fechaDesde && fechaHasta) {
        params.set('fecha_desde', fechaDesde);
        params.set('fecha_hasta', fechaHasta);
    }
    if (carreraId) {
        params.set('carrera', carreraId);
    }
    const qs = params.toString() ? `?${params.toString()}` : '';

    const data = await tryFetch(`${BASE_API}/api/seccion/contabilidad/${qs}`);
    setLoading('kpiGridContabilidad', 'chartGridContabilidad', false);
    if (!data) {
        console.error("No se recibieron datos del servidor.");
        return;
    }
    ultimaDataContabilidad = data;
    poblarFiltroCarreras(data.carreras_filtro);

    // ==============================
    //          KPIS
    // ==============================
    const kpis = data.kpis;
    document.getElementById("ingresosMes").textContent = kpis.ingresos_mes;
    renderDelta("ingresosMesDelta", kpis.ingresos_mes_variacion);
    document.getElementById("ingresosAnio").textContent = kpis.ingresos_anio;
    renderDelta("ingresosAnioDelta", kpis.ingresos_anio_variacion);
    document.getElementById("cuotasCoPen").textContent =
        `${kpis.cuotas_cobradas} / ${kpis.cuotas_estimadas_anio}`;
    document.getElementById("tasaMorosidad").textContent = kpis.tasa_morosidad;
    document.getElementById("alumnosAlDia").textContent = kpis.alumnos_al_dia;
    document.getElementById("ticketPromedio").textContent = kpis.ticket_promedio;
    document.getElementById("proyeccionIngresos").textContent = kpis.proyeccion_ingresos;

    // ==============================
    //          TOP MOROSOS
    // ==============================
    renderTopMorosos(data.top_morosos);

    // ==============================
    //          CHARTS
    // ==============================
    const chartIngresos = echarts.init(document.getElementById("chartIngresos"));
    chartIngresos.setOption(data.charts.chartIngresos);
    chartIngresos.resize();
    const chartMediosPago = echarts.init(document.getElementById("chartMediosPago"))
    chartMediosPago.setOption(data.charts.chartMediosPago);
    chartMediosPago.resize();
    const chartDeudaPromedio = echarts.init(document.getElementById("chartDeudaPromedio"))
    chartDeudaPromedio.setOption(data.charts.chartDeudaPromedio);
    chartDeudaPromedio.resize();
    const chartDemoraPagos = echarts.init(document.getElementById("chartDemoraPagos"))
    chartDemoraPagos.setOption(data.charts.chartDemoraPagos);
    chartDemoraPagos.resize();
};

// Filtro de rango de fechas + carrera (Contabilidad)
document.addEventListener('DOMContentLoaded', () => {
    const btnAplicar = document.getElementById('btnAplicarRango');
    const btnReset = document.getElementById('btnResetRango');
    const inputDesde = document.getElementById('contFechaDesde');
    const inputHasta = document.getElementById('contFechaHasta');
    const selectCarrera = document.getElementById('contCarreraFiltro');

    if (btnAplicar) {
        btnAplicar.addEventListener('click', () => {
            if (!inputDesde.value || !inputHasta.value) {
                showAlert('Elegí ambas fechas para aplicar el rango.', 'error');
                return;
            }
            if (inputDesde.value > inputHasta.value) {
                showAlert('"Desde" no puede ser posterior a "Hasta".', 'error');
                return;
            }
            iniciarDashboardContabilidad(inputDesde.value, inputHasta.value, selectCarrera.value);
        });
    }
    if (btnReset) {
        btnReset.addEventListener('click', () => {
            inputDesde.value = '';
            inputHasta.value = '';
            selectCarrera.value = '';
            iniciarDashboardContabilidad();
        });
    }
    if (selectCarrera) {
        selectCarrera.addEventListener('change', () => {
            iniciarDashboardContabilidad(inputDesde.value || undefined, inputHasta.value || undefined, selectCarrera.value);
        });
    }

    // Auto-actualiza al cambiar cualquiera de las fechas, sin tener que
    // apretar "Aplicar rango" — solo cuando ambas están cargadas y el rango
    // es válido; si no, se espera en silencio a que termine de completarlas.
    [inputDesde, inputHasta].forEach(input => {
        input?.addEventListener('change', () => {
            if (!inputDesde.value || !inputHasta.value) return;
            if (inputDesde.value > inputHasta.value) return;
            iniciarDashboardContabilidad(inputDesde.value, inputHasta.value, selectCarrera.value);
        });
    });
});

// ==========================================
// ALUMNOS
// ==========================================
const iniciarDashboardAlumnos = async () => {
    setLoading('kpiGridAlumnos', 'chartGridAlumnos', true);
    const data = await tryFetch(`${BASE_API}/api/seccion/alumnos/`);
    setLoading('kpiGridAlumnos', 'chartGridAlumnos', false);
    if (!data) {
        console.error("No se recibieron datos del servidor.");
        return;
    }
    ultimaDataAlumnos = data;
    // ==============================
    //          KPIS
    // ==============================
    const kpis = data.kpis;
    document.getElementById("alumnos_activos").textContent = kpis.alumnos_activos.value;
    document.getElementById("alumnos_egresados").textContent = kpis.alumnos_egresados.value;
    document.getElementById("alumnos_ingresantes").textContent = kpis.alumnos_ingresantes.value;
    document.getElementById("label_ingresantes").textContent = kpis.alumnos_ingresantes.label;
    if (kpis.tasa_retencion) {document.getElementById("tasaRetencion").textContent = kpis.tasa_retencion.value}
    if (kpis.prom_permanencia) {document.getElementById("promPermanencia").textContent = kpis.prom_permanencia.value}
    if (kpis.tasa_abandono) {document.getElementById("tasaAbandono").textContent = kpis.tasa_abandono.value}
    if (kpis.multi_carrera) {document.getElementById("multiCarrera").textContent = kpis.multi_carrera.value}
    if (kpis.edad_promedio) {document.getElementById("edadPromedio").textContent = kpis.edad_promedio.value}

    // ==============================
    //          CHARTS
    // ==============================
    const chartEgreIngre = echarts.init(document.getElementById("chartEgreIngre"))
    chartEgreIngre.setOption(data.charts.chartEgreIngre);
    chartEgreIngre.resize();
    const chartPorCarrera = echarts.init(document.getElementById("chartPorCarrera"))
    chartPorCarrera.setOption(data.charts.chartPorCarrera);
    chartPorCarrera.resize();
    const chartGenero = echarts.init(document.getElementById("chartGenero"))
    chartGenero.setOption(data.charts.chartGenero);
    chartGenero.resize();
    const chartEdad = echarts.init(document.getElementById("chartEdad"))
    chartEdad.setOption(data.charts.chartEdad);
    chartEdad.resize();
    const chartGeografia = echarts.init(document.getElementById("chartGeografia"))
    chartGeografia.setOption(data.charts.chartGeografia);
    chartGeografia.resize();
    const chartRetencionCohorte = echarts.init(document.getElementById("chartRetencionCohorte"))
    chartRetencionCohorte.setOption(data.charts.chartRetencionCohorte);
    chartRetencionCohorte.resize();
};

// ==========================================
// ADMINISTRATIVO
// ==========================================
const iniciarDashboardAdmin = async () => {
    setLoading('kpiGridAdmin', 'chartGridAdmin', true);
    document.getElementById('chartGridAdmin2')?.classList.add('loading');
    const data = await tryFetch(`${BASE_API}/api/seccion/administrativo/`);
    setLoading('kpiGridAdmin', 'chartGridAdmin', false);
    document.getElementById('chartGridAdmin2')?.classList.remove('loading');
    if (!data) {
        console.error("No se recibieron datos del servidor.");
        return;
    }
    ultimaDataAdmin = data;

    const kpis = data.kpis || {};
    const set  = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val ?? "—"; };
    set("kpiAltas",          kpis.altas);
    set("kpiModificaciones", kpis.modificaciones);
    set("kpiBajas",          kpis.bajas);
    set("kpiCobros",         kpis.cobros);

    const chartAltasMensuales = echarts.init(document.getElementById("chartAltasMensuales"));
    chartAltasMensuales.setOption(data.charts.chartAltasMensuales);
    chartAltasMensuales.resize();
    const chartActividadPorUsuario = echarts.init(document.getElementById("chartActividadPorUsuario"));
    chartActividadPorUsuario.setOption(data.charts.chartActividadPorUsuario);
    chartActividadPorUsuario.resize();
    const chartActividadPorEntidad = echarts.init(document.getElementById("chartActividadPorEntidad"));
    chartActividadPorEntidad.setOption(data.charts.chartActividadPorEntidad);
    chartActividadPorEntidad.resize();
};

// ==========================================
// EXPORTAR
// ==========================================
function tabActiva() {
    const activo = document.querySelector('.tab-btn.active');
    return activo ? activo.dataset.tab : 'contabilidad';
}

function descargarArchivo(nombre, contenido, tipo) {
    // BOM para que Excel detecte UTF-8 (si no, asume ANSI y rompe los acentos).
    const esCsv = tipo && tipo.indexOf('csv') !== -1;
    const blob = new Blob([esCsv ? '﻿' + contenido : contenido], { type: tipo });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = nombre;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}

function csvDeKpis(kpisObj) {
    const filas = [['KPI', 'Valor']];
    Object.entries(kpisObj || {}).forEach(([k, v]) => {
        if (k.endsWith('_variacion')) return;
        const valor = (v && typeof v === 'object') ? (v.label ? `${v.label}: ${v.value}` : JSON.stringify(v)) : v;
        filas.push([k, valor ?? '']);
    });
    return filas;
}

function csvDeSerie(nombre, categorias, valores) {
    const filas = [[nombre, 'Valor']];
    (categorias || []).forEach((c, i) => filas.push([c, (valores || [])[i] ?? '']));
    return filas;
}

function csvDeMorosos(topMorosos) {
    const filas = [['Alumno', 'Carrera', 'Deuda estimada']];
    (topMorosos || []).forEach(m => filas.push([m.alumno, m.carrera, m.deuda]));
    return filas;
}

function aCsvTexto(filasDeGrupos) {
    // ";" porque Excel en configuración regional es-AR/es-ES usa la coma como
    // separador decimal y por lo tanto espera ";" como separador de columnas.
    return filasDeGrupos
        .map(filas => filas.map(fila => fila.map(v => `"${String(v).replace(/"/g, '""')}"`).join(';')).join('\n'))
        .join('\n\n');
}

document.getElementById('btnExportarCsv').addEventListener('click', () => {
    const tab = tabActiva();
    let grupos = [];
    let nombre = `estadisticas_${tab}.csv`;

    if (tab === 'contabilidad' && ultimaDataContabilidad) {
        grupos.push(csvDeKpis(ultimaDataContabilidad.kpis));
        const ci = ultimaDataContabilidad.charts.chartIngresos;
        grupos.push(csvDeSerie('Ingresos mensuales', ci.xAxis.data, ci.series[0].data));
        const cd = ultimaDataContabilidad.charts.chartDemoraPagos;
        grupos.push(csvDeSerie('Demora promedio (días)', cd.xAxis.data, cd.series[0].data));
        grupos.push(csvDeMorosos(ultimaDataContabilidad.top_morosos));
    } else if (tab === 'alumnos' && ultimaDataAlumnos) {
        grupos.push(csvDeKpis(ultimaDataAlumnos.kpis));
        const eg = ultimaDataAlumnos.charts.chartEgreIngre;
        grupos.push(csvDeSerie('Egresados por año', eg.xAxis.data, eg.series[0].data));
        grupos.push(csvDeSerie('Ingresantes por año', eg.xAxis.data, eg.series[1].data));
        const rc = ultimaDataAlumnos.charts.chartRetencionCohorte;
        grupos.push(csvDeSerie('Retención por cohorte (%)', rc.xAxis.data, rc.series[0].data));
    } else if (tab === 'administrativo' && ultimaDataAdmin) {
        grupos.push(csvDeKpis(ultimaDataAdmin.kpis));
        const am = ultimaDataAdmin.charts.chartAltasMensuales;
        grupos.push(csvDeSerie('Altas mensuales', am.xAxis.data, am.series[0].data));
        grupos.push(csvDeSerie('Modificaciones mensuales', am.xAxis.data, am.series[1].data));
        grupos.push(csvDeSerie('Bajas mensuales', am.xAxis.data, am.series[2].data));
    } else {
        showAlert('Todavía no hay datos cargados para exportar.', 'error');
        return;
    }

    descargarArchivo(nombre, aCsvTexto(grupos), 'text/csv;charset=utf-8;');
    logExportEstadisticas('csv', tab);
});

document.getElementById('btnExportarPdf').addEventListener('click', () => {
    logExportEstadisticas('pdf', tabActiva());
    window.print();
});
