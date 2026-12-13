/*
 * Estadísticas: tres pestañas (Contabilidad, Alumnos, Administrativo).
 * El backend manda los datos en "series"; los gráficos los arma graficos.js.
 */
const BASE_API = window.API_BASE;   // lo define base.html desde la configuración (NUC-11)

// Los exports de Estadísticas se arman en el navegador (CSV y window.print()):
// este aviso deja constancia en los logs de quién exportó qué y cuándo.
function logExportEstadisticas(tipo, tab) {
    authFetch(`${BASE_API}/api/estadisticas/log-export/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tipo, tab }),
    }).catch(() => {});
}

async function traer(url) {
    try {
        const resp = await authFetch(url);
        if (resp && resp.ok) return await resp.json();
    } catch (ex) {
        console.error(ex);
    }
    showAlert("No se pudieron cargar las estadísticas. Volvé a intentar en un momento.", "error");
    return null;
}

const ultimos = { contabilidad: null, alumnos: null, administrativo: null };
const poner = (id, valor) => { const el = document.getElementById(id); if (el) el.textContent = valor ?? "—"; };
const el = (id) => document.getElementById(id);

function textoVariacion(pct) {
    if (pct === null || pct === undefined) return "Sin datos del año anterior";
    if (pct === 0) return "Igual que el año anterior";
    const valor = Math.abs(pct).toLocaleString("es-AR");
    return pct > 0 ? `${valor} % más que el año anterior` : `${valor} % menos que el año anterior`;
}

// Gráfico de barras o, si no hay nada que mostrar, el estado vacío
function barrasOVacio(id, categorias, valores, opciones, vacio) {
    if (!categorias || !categorias.length || !valores.some((v) => Number(v) > 0)) {
        graficoVacio(el(id), vacio, "");
        return;
    }
    graficoBarras(el(id), categorias, valores, opciones);
}

function barrasDeNombres(id, datos, opciones, vacio) {
    barrasOVacio(id, (datos || []).map((d) => d.name), (datos || []).map((d) => d.value), { horizontal: true, ...opciones }, vacio);
}

// ==========================================
// CONTABILIDAD
// ==========================================
let carrerasCargadas = false;

function filtrosContabilidad() {
    const params = new URLSearchParams();
    const desde = el("contFechaDesde").value, hasta = el("contFechaHasta").value;
    if (desde && hasta) {
        params.set("fecha_desde", desde);
        params.set("fecha_hasta", hasta);
    }
    if (el("contCarreraFiltro").value) params.set("carrera", el("contCarreraFiltro").value);
    return params;
}

function renderMorosos(morosos) {
    const tbody = el("tablaTopMorosos");
    if (!morosos || !morosos.length) {
        tbody.innerHTML = `<tr><td colspan="5">${stateBox("vacio", "Nadie tiene cuotas vencidas impagas.", "Con este filtro no hay deudas vencidas.")}</td></tr>`;
        return;
    }
    tbody.innerHTML = morosos.map((m) => `
        <tr>
          <td><a href="/alumnos/${encodeURIComponent(m.id_alumno)}/">${escHtml(m.alumno)}</a></td>
          <td>${escHtml(m.carrera)}</td>
          <td class="num">${Number(m.cuotas) || 0}</td>
          <td>${escHtml(m.desde || "—")}</td>
          <td class="num">${fmtImporte(m.deuda)}</td>
        </tr>`).join("");
}

async function cargarContabilidad() {
    el("tablaTopMorosos").innerHTML = `<tr><td colspan="5">${stateBox("cargando", "Cargando…", "")}</td></tr>`;
    const qs = filtrosContabilidad().toString();
    const data = await traer(`${BASE_API}/api/seccion/contabilidad/${qs ? "?" + qs : ""}`);
    if (!data) {
        el("tablaTopMorosos").innerHTML = `<tr><td colspan="5">${stateBox("error", "No se pudieron cargar los datos.", "Volvé a intentar.")}</td></tr>`;
        return;
    }
    ultimos.contabilidad = data;

    if (!carrerasCargadas) {
        const select = el("contCarreraFiltro");
        (data.carreras_filtro || []).forEach((c) => select.add(new Option(c.descripcion, c.id_carrera)));
        carrerasCargadas = true;
    }
    if (data.periodo) {
        if (!el("contFechaDesde").value) el("contFechaDesde").value = data.periodo.desde;
        if (!el("contFechaHasta").value) el("contFechaHasta").value = data.periodo.hasta;
        poner("contPeriodo", `Período: del ${fmtFecha(data.periodo.desde)} al ${fmtFecha(data.periodo.hasta)}.`);
    }

    const k = data.kpis;
    poner("ingresosMes", k.ingresos_mes);
    poner("ingresosMesDelta", textoVariacion(k.ingresos_mes_variacion));
    poner("ingresosAnio", k.ingresos_anio);
    poner("ingresosAnioDelta", textoVariacion(k.ingresos_anio_variacion));
    poner("cuotasCoPen", `${k.cuotas_cobradas} de ${k.cuotas_estimadas_anio}`);
    poner("tasaMorosidad", k.tasa_morosidad);
    poner("alumnosAlDia", k.alumnos_al_dia);
    poner("ticketPromedio", k.ticket_promedio);
    poner("proyeccionIngresos", k.proyeccion_ingresos);
    poner("proyeccionContexto", k.cuotas_restantes_ciclo
        ? `Si se cobran las ${k.cuotas_restantes_ciclo} cuotas que faltan vencer`
        : "No quedan cuotas por vencer en el ciclo");

    const s = data.series;
    barrasOVacio("chartIngresos", s.ingresos.meses, s.ingresos.valores, { pesos: true, nombre: "Ingresos" },
        "Sin cobros en el período.");
    barrasDeNombres("chartMediosPago", s.medios_pago, { nombre: "Pagos" }, "Sin pagos en el período.");
    barrasOVacio("chartDeudaPromedio", s.deuda_promedio.carreras, s.deuda_promedio.valores,
        { pesos: true, horizontal: true, nombre: "Deuda promedio" }, "Ninguna carrera tiene deuda vencida.");
    barrasOVacio("chartDemoraPagos", s.demora.meses, s.demora.valores, { nombre: "Días" },
        "Sin pagos de cuotas vencidas en el período.");

    renderMorosos(data.top_morosos);
}

function iniciarFiltrosContabilidad() {
    const desde = el("contFechaDesde"), hasta = el("contFechaHasta");
    [desde, hasta].forEach((input) => input.addEventListener("change", () => {
        if (!desde.value || !hasta.value) return;
        if (desde.value > hasta.value) {
            showAlert("Revisá las fechas. \"Desde\" no puede ser posterior a \"Hasta\".", "error");
            return;
        }
        cargarContabilidad();
    }));
    el("contCarreraFiltro").addEventListener("change", cargarContabilidad);
    el("btnResetRango").addEventListener("click", () => {
        desde.value = "";
        hasta.value = "";
        el("contCarreraFiltro").value = "";
        cargarContabilidad();
    });
}

// ==========================================
// ALUMNOS
// ==========================================
async function cargarAlumnos() {
    const data = await traer(`${BASE_API}/api/seccion/alumnos/`);
    if (!data) return;
    ultimos.alumnos = data;

    const k = data.kpis;
    poner("alumnos_activos", k.alumnos_activos.value);
    poner("alumnos_ingresantes", k.alumnos_ingresantes.value);
    poner("label_ingresantes", k.alumnos_ingresantes.label);
    poner("alumnos_egresados", k.alumnos_egresados.value);
    poner("promPermanencia", k.prom_permanencia.value);
    poner("multiCarrera", k.multi_carrera.value);
    poner("cambioCarrera", k.cambio_carrera.value);
    poner("edadPromedio", k.edad_promedio.value);

    // REP-15: decir con cuántos datos se calcula lo que depende de campos poco cargados
    const d = data.datos_cargados;
    poner("cambioContexto", `De ${Number(d.cambio_total).toLocaleString("es-AR")} alumnos con alguna carrera`);
    poner("edadContexto", `Con ${d.con_edad} de ${d.total_alumnos} alumnos con fecha de nacimiento`);
    poner("notaEdad", `Solo ${d.con_edad} de ${d.total_alumnos} alumnos tienen fecha de nacimiento cargada.`);
    poner("notaGenero", `Solo ${d.con_genero} de ${d.total_alumnos} alumnos tienen el género cargado.`);
    poner("avisoDatosAlumnosTexto",
        "Retención y abandono no se muestran: hoy la base no distingue a quien egresó de quien dejó la carrera. " +
        "Edad y género se calculan solo con los alumnos que tienen ese dato cargado.");

    const s = data.series;
    if (!s.anios.length) {
        graficoVacio(el("chartEgreIngre"), "Sin ingresantes ni egresados registrados.", "");
    } else {
        graficoSeries(el("chartEgreIngre"), s.anios,
            [{ nombre: "Ingresantes", valores: s.ingresantes }, { nombre: "Egresados", valores: s.egresados }]);
    }
    barrasDeNombres("chartPorCarrera", s.por_carrera, { nombre: "Alumnos" }, "Sin alumnos activos.");
    barrasDeNombres("chartGeografia", s.por_geografia, { nombre: "Alumnos" }, "Sin localidades cargadas.");
    barrasDeNombres("chartGenero", s.por_genero, { nombre: "Alumnos" }, "Sin datos de género.");
    barrasOVacio("chartEdad", s.por_edad.grupos, s.por_edad.valores, { nombre: "Alumnos" },
        "Sin fechas de nacimiento cargadas.");
    barrasDeNombres("chartCambiosPares", s.cambios_pares, { nombre: "Cambios" }, "Ningún alumno cambió de carrera.");
    barrasOVacio("chartCambiosAnio", s.anios, s.cambios_por_anio, { nombre: "Cambios" },
        "Sin cambios de carrera en estos años.");
}

// ==========================================
// ADMINISTRATIVO
// ==========================================
async function cargarAdministrativo() {
    const data = await traer(`${BASE_API}/api/seccion/administrativo/`);
    if (!data) return;
    ultimos.administrativo = data;

    const k = data.kpis;
    poner("kpiAltas", k.altas);
    poner("kpiModificaciones", k.modificaciones);
    poner("kpiBajas", k.bajas);
    poner("kpiCobros", k.cobros);

    const s = data.series;
    graficoSeries(el("chartAltasMensuales"), s.meses, [
        { nombre: "Altas", valores: s.altas },
        { nombre: "Modificaciones", valores: s.modificaciones },
        { nombre: "Bajas", valores: s.bajas },
    ]);
    barrasDeNombres("chartActividadPorUsuario", s.por_usuario, { nombre: "Registros" }, "Sin actividad este mes.");
    barrasDeNombres("chartActividadPorEntidad", s.por_entidad, { nombre: "Registros" }, "Sin actividad este mes.");
}

// ==========================================
// PESTAÑAS
// ==========================================
const CARGAS = { contabilidad: cargarContabilidad, alumnos: cargarAlumnos, administrativo: cargarAdministrativo };
let tabActual = "contabilidad";

function mostrarTab(nombre) {
    tabActual = nombre;
    document.querySelectorAll(".reportes-tabs button").forEach((b) => {
        const activa = b.dataset.tab === nombre;
        b.classList.toggle("active", activa);
        b.setAttribute("aria-selected", activa ? "true" : "false");
    });
    document.querySelectorAll(".reportes-panel").forEach((p) => p.classList.toggle("oculto", p.id !== nombre));
    if (!ultimos[nombre]) CARGAS[nombre]();
    else window.dispatchEvent(new Event("resize"));   // los gráficos ocultos quedan sin ancho
}

// ==========================================
// EXPORTAR
// ==========================================
function descargarCsv(nombre, grupos) {
    // ";" porque Excel en es-AR usa la coma como separador decimal; BOM para los acentos
    const texto = grupos
        .map((filas) => filas.map((fila) => fila.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(";")).join("\n"))
        .join("\n\n");
    const url = URL.createObjectURL(new Blob(["﻿" + texto], { type: "text/csv;charset=utf-8;" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = nombre;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}

const serie = (titulo, categorias, valores) => [[titulo, "Valor"], ...(categorias || []).map((c, i) => [c, (valores || [])[i] ?? ""])];
const nombres = (titulo, datos) => [[titulo, "Cantidad"], ...(datos || []).map((d) => [d.name, d.value])];

function gruposCsv(tab) {
    const data = ultimos[tab];
    if (!data) return null;
    const s = data.series;
    if (tab === "contabilidad") {
        const k = data.kpis;
        return [
            [["Indicador (este año)", "Valor"], ["Ingresos del mes", k.ingresos_mes], ["Ingresos del año", k.ingresos_anio],
             ["Cuotas cobradas", `${k.cuotas_cobradas} de ${k.cuotas_estimadas_anio}`], ["Morosidad", k.tasa_morosidad],
             ["Alumnos al día", k.alumnos_al_dia], ["Cobro promedio", k.ticket_promedio], ["Proyección del ciclo", k.proyeccion_ingresos]],
            [["Período", `${data.periodo.desde} a ${data.periodo.hasta}`]],
            serie("Ingresos por mes", s.ingresos.meses, s.ingresos.valores),
            nombres("Medio de pago", s.medios_pago),
            serie("Deuda vencida promedio por carrera", s.deuda_promedio.carreras, s.deuda_promedio.valores),
            serie("Demora promedio en pagar (días)", s.demora.meses, s.demora.valores),
            [["Alumno", "Carrera", "Cuotas vencidas", "Debe desde", "Deuda vencida"],
             ...data.top_morosos.map((m) => [m.alumno, m.carrera, m.cuotas, m.desde, m.deuda])],
        ];
    }
    if (tab === "alumnos") {
        return [
            [["Indicador", "Valor"], ...Object.values(data.kpis).map((v) => [v.label, v.value])],
            [["Año", "Ingresantes", "Egresados"], ...s.anios.map((a, i) => [a, s.ingresantes[i], s.egresados[i]])],
            nombres("Carrera", s.por_carrera),
            nombres("Localidad", s.por_geografia),
            nombres("Género", s.por_genero),
            serie("Edad", s.por_edad.grupos, s.por_edad.valores),
            nombres("Cambio de carrera", s.cambios_pares),
            serie("Cambios de carrera por año", s.anios, s.cambios_por_anio),
        ];
    }
    return [
        [["Indicador (este mes)", "Valor"], ["Altas", data.kpis.altas], ["Modificaciones", data.kpis.modificaciones],
         ["Bajas", data.kpis.bajas], ["Cobros", data.kpis.cobros]],
        [["Mes", "Altas", "Modificaciones", "Bajas"], ...s.meses.map((m, i) => [m, s.altas[i], s.modificaciones[i], s.bajas[i]])],
        nombres("Usuario", s.por_usuario),
        nombres("Sección", s.por_entidad),
    ];
}

document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".reportes-tabs button").forEach((b) => b.addEventListener("click", () => mostrarTab(b.dataset.tab)));
    iniciarFiltrosContabilidad();

    el("btnExportarCsv").addEventListener("click", () => {
        const grupos = gruposCsv(tabActual);
        if (!grupos) {
            showAlert("Todavía no hay datos. Esperá a que termine de cargar la pestaña.", "error");
            return;
        }
        descargarCsv(`estadisticas_${tabActual}.csv`, grupos);
        logExportEstadisticas("csv", tabActual);
    });
    el("btnExportarPdf").addEventListener("click", () => {
        logExportEstadisticas("pdf", tabActual);
        window.print();
    });

    cargarContabilidad();
});
