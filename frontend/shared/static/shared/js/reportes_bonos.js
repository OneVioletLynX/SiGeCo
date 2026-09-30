document.addEventListener("DOMContentLoaded", () => {
    if (!getToken()) { logout(); return; }

    const API = "http://127.0.0.1:8000";

    const filtroCarrera    = document.getElementById("filtroCarrera");
    const filtroAnio       = document.getElementById("filtroAnio");
    const chkIngresantes   = document.getElementById("chkIngresantes");
    const btnCargar        = document.getElementById("btnCargar");
    const matrizArea       = document.getElementById("matrizArea");
    const matrizMensaje    = document.getElementById("matrizMensaje");
    const matrizMensajeTexto = document.getElementById("matrizMensajeTexto");
    const matrizMensajeIcon  = document.getElementById("matrizMensajeIcon");
    const matrizHead       = document.getElementById("matrizHead");
    const matrizBody       = document.getElementById("matrizBody");

    // ── Año: desde 2020 hasta año actual + 1 ──
    const anioActual = new Date().getFullYear();
    for (let y = anioActual + 1; y >= 2020; y--) {
        const opt = document.createElement("option");
        opt.value = y;
        opt.textContent = y;
        if (y === anioActual) opt.selected = true;
        filtroAnio.appendChild(opt);
    }

    // ── Carreras ──
    async function cargarCarreras() {
        const resp = await authFetch(`${API}/api/carreras/`);
        if (!resp || !resp.ok) return;
        const carreras = await resp.json();
        carreras.forEach(c => {
            const opt = document.createElement("option");
            opt.value = c.id_carrera;
            opt.textContent = c.descripcion;
            filtroCarrera.appendChild(opt);
        });
    }

    filtroCarrera.addEventListener("change", () => {
        btnCargar.disabled = !filtroCarrera.value;
        if (filtroCarrera.value) cargarMatriz();
    });

    // ── Mostrar mensaje ──
    function setMensaje(texto, icono = "receipt_long") {
        matrizArea.style.display = "none";
        matrizMensaje.style.display = "block";
        matrizMensajeTexto.textContent = texto;
        matrizMensajeIcon.textContent  = icono;
    }

    // ── Cargar y renderizar matriz ──
    async function cargarMatriz() {
        const carreraId    = filtroCarrera.value;
        const anio         = filtroAnio.value;
        const ingresantes  = chkIngresantes.checked;

        if (!carreraId) { setMensaje("Seleccioná una carrera para ver los datos."); return; }

        setMensaje("Cargando...", "hourglass_empty");

        const url = new URL(`${API}/api/bonos_matriz/`);
        url.searchParams.set("carrera",     carreraId);
        url.searchParams.set("anio",        anio);
        url.searchParams.set("ingresantes", ingresantes);

        const resp = await authFetch(url.toString());
        if (!resp || !resp.ok) {
            showAlert("No se pudieron cargar los datos.", "error");
            setMensaje("Error al cargar los datos.", "error_outline");
            return;
        }

        const data = await resp.json();

        if (!data.alumnos || !data.alumnos.length) {
            setMensaje("Sin alumnos para los filtros seleccionados.", "people");
            return;
        }

        renderMatriz(data, anio);
    }

    function renderMatriz(data, anio) {
        const { meses, alumnos } = data;
        // Abreviar nombres de mes (primeras 3 letras)
        const mesAbrev = meses.map(m => m.slice(0, 3));

        // ── Header ──
        matrizHead.innerHTML = "";
        const trH = document.createElement("tr");
        trH.innerHTML = `
            <th style="text-align:left; min-width:70px;">Legajo</th>
            <th style="text-align:left; min-width:200px;">Alumno</th>
            ${mesAbrev.map(m => `<th class="col-mes" data-no-sort>${m}</th>`).join("")}
            <th class="col-mes" style="min-width:52px; color:var(--color-primary);">Total</th>
        `;
        matrizHead.appendChild(trH);

        // ── Body ──
        matrizBody.innerHTML = "";
        alumnos.forEach(a => {
            const tr = document.createElement("tr");
            if (a.es_ingresante) tr.classList.add("fila-ingresante");

            const celdaMeses = a.pagos
                .map(p => p
                    ? `<td class="col-mes"><span class="pago-si">✓</span></td>`
                    : `<td class="col-mes"><span class="pago-no">−</span></td>`)
                .join("");

            const badgeIng = a.es_ingresante
                ? `<span class="badge-ingresante">ingresante</span>`
                : "";

            tr.innerHTML = `
                <td class="col-legajo">${a.legajo}</td>
                <td class="col-nombre" data-sort-value="${a.nombre}">${a.nombre}${badgeIng}</td>
                ${celdaMeses}
                <td class="col-total" data-sort-value="${a.total_pagados}">${a.total_pagados}/${meses.length}</td>
            `;
            matrizBody.appendChild(tr);
        });

        matrizMensaje.style.display = "none";
        matrizArea.style.display    = "block";
    }

    btnCargar.addEventListener("click", cargarMatriz);

    // ── Recargar al cambiar año o checkbox sin resetear filtros ──
    filtroAnio.addEventListener("change", () => {
        if (filtroCarrera.value) cargarMatriz();
    });
    chkIngresantes.addEventListener("change", () => {
        if (filtroCarrera.value) cargarMatriz();
    });

    // ── Inicio ──
    setMensaje("Seleccioná una carrera y un año para ver los datos.");
    cargarCarreras();

    // ==========================================
    // TABS (Matriz de pagos / Resumen por carrera)
    // ==========================================
    const tabs = document.querySelectorAll(".tab-btn");
    const contents = document.querySelectorAll(".tab-content");
    let resumenCargadoUnaVez = false;

    tabs.forEach(tab => {
        tab.addEventListener("click", () => {
            tabs.forEach(t => t.classList.remove("active"));
            tab.classList.add("active");
            contents.forEach(c => c.classList.remove("active"));
            const target = document.getElementById(tab.dataset.tab);
            if (target) target.classList.add("active");

            if (tab.dataset.tab === "tabResumen" && !resumenCargadoUnaVez) {
                resumenCargadoUnaVez = true;
                cargarResumen();
            }
        });
    });

    // ==========================================
    // RESUMEN POR CARRERA (bonos_por_carrera_data)
    // ==========================================
    const resFechaDesde   = document.getElementById("resFechaDesde");
    const resFechaHasta   = document.getElementById("resFechaHasta");
    const btnCargarResumen = document.getElementById("btnCargarResumen");
    const btnPdfResumen    = document.getElementById("btnPdfResumen");
    const resumenBody      = document.getElementById("resumenBody");

    function fmtMoneda(n) {
        return `$${Number(n).toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }

    function urlResumen(base) {
        const url = new URL(`${API}${base}`);
        if (resFechaDesde.value) url.searchParams.set('fecha_desde', resFechaDesde.value);
        if (resFechaHasta.value) url.searchParams.set('fecha_hasta', resFechaHasta.value);
        return url;
    }

    async function cargarResumen() {
        resumenBody.innerHTML = `<tr><td colspan="6" style="text-align:center;padding:2rem;color:var(--text-muted);">Cargando…</td></tr>`;
        const resp = await authFetch(urlResumen('/api/preview_bonos/').toString());
        if (!resp || !resp.ok) {
            resumenBody.innerHTML = `<tr><td colspan="6" style="text-align:center;padding:2rem;color:var(--text-muted);">No se pudieron cargar los datos.</td></tr>`;
            return;
        }
        const data = await resp.json();
        if (!data || !data.length) {
            resumenBody.innerHTML = `<tr><td colspan="6" style="text-align:center;padding:2rem;color:var(--text-muted);">Sin datos para el período seleccionado.</td></tr>`;
            return;
        }
        resumenBody.innerHTML = data.map(fila => `
            <tr>
                <td>${fila.carrera}</td>
                <td style="text-align:right;">${fila.bonos_cobrados}</td>
                <td style="text-align:right;">${fmtMoneda(fila.monto_bonos_total)}</td>
                <td style="text-align:right;">${fmtMoneda(fila.vencidos)}</td>
                <td style="text-align:right;">${fmtMoneda(fila.inscripciones)}</td>
                <td style="text-align:right; font-weight:700; color:var(--color-primary);">${fmtMoneda(fila.total_cobrado)}</td>
            </tr>
        `).join("");
    }

    function rangoValido() {
        if (resFechaDesde.value && resFechaHasta.value && resFechaDesde.value > resFechaHasta.value) {
            showAlert('"Desde" no puede ser posterior a "Hasta".', 'error');
            return false;
        }
        return true;
    }

    btnCargarResumen.addEventListener("click", () => { if (rangoValido()) cargarResumen(); });

    // Auto-actualiza al cambiar cualquiera de las fechas (sin tener que
    // apretar "Cargar") — silencioso si el rango quedó invertido a mitad de
    // tipeo, el aviso con showAlert queda solo para el click explícito.
    [resFechaDesde, resFechaHasta].forEach(input => {
        input.addEventListener("change", () => {
            const invertido = resFechaDesde.value && resFechaHasta.value && resFechaDesde.value > resFechaHasta.value;
            if (!invertido) cargarResumen();
        });
    });

    btnPdfResumen.addEventListener("click", async () => {
        if (!rangoValido()) return;
        const textoOriginal = btnPdfResumen.innerHTML;
        btnPdfResumen.disabled = true;
        btnPdfResumen.innerHTML = '<span class="material-icons">hourglass_empty</span> Generando…';
        try {
            const resp = await authFetch(urlResumen('/api/generar_pdf_bonos/').toString());
            if (!resp || !resp.ok) {
                showAlert("No se pudo generar el PDF.", "error");
                return;
            }
            const blob = await resp.blob();
            const blobUrl = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = 'bonos_por_carrera.pdf';
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(blobUrl);
        } finally {
            btnPdfResumen.disabled = false;
            btnPdfResumen.innerHTML = textoOriginal;
        }
    });
});
