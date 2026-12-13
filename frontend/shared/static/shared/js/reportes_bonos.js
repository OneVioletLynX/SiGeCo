/*
 * Reportes > Cuotas por carrera (antes "Bonos cooperadores", REP-43).
 * Dos vistas: resumen por carrera en un período y meses pagados por alumno.
 */
document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);
    const COLUMNAS_RESUMEN = 6;

    // ---------- Pestañas ----------
    document.querySelectorAll(".reportes-tabs button").forEach((b) => b.addEventListener("click", () => {
        document.querySelectorAll(".reportes-tabs button").forEach((o) => {
            o.classList.toggle("active", o === b);
            o.setAttribute("aria-selected", o === b ? "true" : "false");
        });
        document.querySelectorAll(".reportes-panel").forEach((p) => p.classList.toggle("oculto", p.id !== b.dataset.tab));
    }));

    // ---------- Resumen por carrera ----------
    const desde = $("resFechaDesde"), hasta = $("resFechaHasta");
    const hoy = hoyISO();
    desde.value = `${hoy.slice(0, 4)}-01-01`;
    hasta.value = hoy;

    const filtrosResumen = () => ({ fecha_desde: desde.value, fecha_hasta: hasta.value });
    const filaEstado = (html) => `<tr><td colspan="${COLUMNAS_RESUMEN}">${html}</td></tr>`;

    async function cargarResumen() {
        $("resumenPie").innerHTML = "";
        $("resumenBody").innerHTML = filaEstado(stateBox("cargando", "Cargando…", ""));
        const params = new URLSearchParams(filtrosResumen());
        const resp = await authFetch(`${API_REPORTES}/api/preview_bonos/?${params}`).catch(() => null);
        if (!resp || !resp.ok) {
            $("resumenBody").innerHTML = filaEstado(stateBox("error", "No se pudo cargar el resumen.", "Volvé a intentar."));
            return;
        }
        const filas = await resp.json();
        if (!filas.length) {
            $("resumenBody").innerHTML = filaEstado(stateBox("vacio", "No hubo cobros en el período.", "Probá con otras fechas."));
            return;
        }
        $("resumenBody").innerHTML = filas.map((f) => `
            <tr>
              <td>${escHtml(f.carrera)}</td>
              <td class="num">${Number(f.bonos_cobrados) || 0}</td>
              <td class="num">${fmtImporte(f.monto_bonos_total)}</td>
              <td class="num">${fmtImporte(f.vencidos)}</td>
              <td class="num">${fmtImporte(f.inscripciones)}</td>
              <td class="num"><strong>${fmtImporte(f.total_cobrado)}</strong></td>
            </tr>`).join("");
        const suma = (clave) => filas.reduce((t, f) => t + Number(f[clave] || 0), 0);
        $("resumenPie").innerHTML = `
            <tr>
              <th>Total</th>
              <th class="num">${suma("bonos_cobrados")}</th>
              <th class="num">${fmtImporte(suma("monto_bonos_total"))}</th>
              <th class="num">${fmtImporte(suma("vencidos"))}</th>
              <th class="num">${fmtImporte(suma("inscripciones"))}</th>
              <th class="num">${fmtImporte(suma("total_cobrado"))}</th>
            </tr>`;
    }

    [desde, hasta].forEach((input) => input.addEventListener("change", () => {
        if (desde.value && hasta.value && rangoValido(desde, hasta)) cargarResumen();
    }));
    $("btnPdfResumen").addEventListener("click", (e) => {
        if (rangoValido(desde, hasta)) descargarReporte("/api/generar_pdf_bonos/", filtrosResumen(), "cuotas_por_carrera.pdf", e.currentTarget);
    });
    $("btnExcelResumen").addEventListener("click", (e) => {
        if (rangoValido(desde, hasta)) descargarExcel("cuotas", filtrosResumen(), "cuotas_por_carrera.xlsx", e.currentTarget);
    });

    // ---------- Meses pagados por alumno ----------
    const carrera = $("filtroCarrera"), anio = $("filtroAnio"), ingresantes = $("chkIngresantes");
    const cuerpo = $("matrizBody"), cabecera = $("matrizHead");
    const anioActual = Number(hoy.slice(0, 4));
    anio.add(new Option(anioActual, anioActual));

    function mensajeMatriz(html) {
        cabecera.innerHTML = "";
        cuerpo.innerHTML = `<tr><td>${html}</td></tr>`;
    }

    // REP-45: solo los años con cuotas de esa carrera, sin años futuros
    function ponerAnios(anios) {
        const elegido = anio.value;
        anio.innerHTML = "";
        (anios && anios.length ? anios : [anioActual]).forEach((a) => anio.add(new Option(a, a)));
        if ([...anio.options].some((o) => o.value === elegido)) anio.value = elegido;
    }

    const filtrosMatriz = () => ({ carrera: carrera.value, anio: anio.value, ingresantes: ingresantes.checked ? "true" : "false" });

    async function cargarMatriz() {
        $("btnExcelMatriz").disabled = !carrera.value;
        if (!carrera.value) {
            mensajeMatriz(stateBox("vacio", "Elegí una carrera.", "Vas a ver qué meses pagó cada alumno en el año."));
            return;
        }
        mensajeMatriz(stateBox("cargando", "Cargando…", ""));
        const params = new URLSearchParams(filtrosMatriz());
        const resp = await authFetch(`${API_REPORTES}/api/bonos_matriz/?${params}`).catch(() => null);
        if (!resp || !resp.ok) {
            mensajeMatriz(stateBox("error", "No se pudieron cargar los pagos.", "Volvé a intentar."));
            return;
        }
        const data = await resp.json();
        ponerAnios(data.anios);
        if (!data.alumnos.length) {
            mensajeMatriz(stateBox("vacio", "No hay alumnos para mostrar.", "Nadie estaba activo ni pagó cuotas de esta carrera ese año."));
            return;
        }
        cabecera.innerHTML = `<tr>
            <th>Legajo</th><th>Alumno</th>
            ${data.meses.map((m) => `<th class="mes" title="${escHtml(m)}">${escHtml(m.slice(0, 3))}</th>`).join("")}
            <th class="num">Pagadas</th></tr>`;
        cuerpo.innerHTML = data.alumnos.map((a) => `
            <tr>
              <td><span class="dato-secundario">${escHtml(a.legajo)}</span></td>
              <td><a href="/alumnos/${encodeURIComponent(a.id_alumno)}/">${escHtml(a.nombre)}</a>
                  ${a.es_ingresante ? '<span class="chip chip-info"><span class="dot"></span>Ingresante</span>' : ""}</td>
              ${(a.estados || a.pagos.map(p => p ? "pagada" : null)).map((e, i) => e === "pagada"
                  ? `<td class="mes"><span class="material-icons reportes-pagada" title="${escHtml(data.meses[i])}: pagada" aria-label="Pagada">check_circle</span></td>`
                  : e === "parcial"
                  ? `<td class="mes"><span class="material-icons reportes-parcial" title="${escHtml(data.meses[i])}: pago parcial, queda saldo" aria-label="Pago parcial">timelapse</span></td>`
                  : `<td class="mes"><span class="reportes-sin-pago" aria-label="Sin pago">·</span></td>`).join("")}
              <td class="num"><strong>${a.total_pagados}</strong>${a.total_parciales ? `<span class="dato-secundario">${a.total_parciales} parcial${a.total_parciales === 1 ? "" : "es"}</span>` : ""}</td>
            </tr>`).join("");
    }

    carrera.addEventListener("change", cargarMatriz);
    anio.addEventListener("change", cargarMatriz);
    ingresantes.addEventListener("change", cargarMatriz);
    $("btnExcelMatriz").addEventListener("click", (e) => {
        descargarExcel("cuotas-por-mes", filtrosMatriz(), `cuotas_por_mes_${anio.value}.xlsx`, e.currentTarget);
    });

    cargarCarreras(carrera);
    mensajeMatriz(stateBox("vacio", "Elegí una carrera.", "Vas a ver qué meses pagó cada alumno en el año."));
    cargarResumen();
});
