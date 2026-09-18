document.addEventListener("DOMContentLoaded", () => {
    if (!getToken()) { logout(); return; }

    const API = "http://127.0.0.1:8000";

    const fechaDesde = document.getElementById("recFechaDesde");
    const fechaHasta = document.getElementById("recFechaHasta");
    const btnCargar  = document.getElementById("btnCargarRecaudacion");
    const btnCsv     = document.getElementById("btnCsvRecaudacion");
    const btnPdf     = document.getElementById("btnPdfRecaudacion");

    let ultimaData = null;

    function fmtMoneda(n) {
        return `$${Number(n).toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }

    function urlConRango(base) {
        const url = new URL(`${API}${base}`);
        if (fechaDesde.value) url.searchParams.set('fecha_desde', fechaDesde.value);
        if (fechaHasta.value) url.searchParams.set('fecha_hasta', fechaHasta.value);
        return url;
    }

    async function cargar() {
        document.getElementById('kpiGridRecaudacion').classList.add('loading');
        const resp = await authFetch(urlConRango('/api/preview_recaudacion/').toString());
        document.getElementById('kpiGridRecaudacion').classList.remove('loading');

        if (!resp || !resp.ok) {
            showAlert("No se pudieron cargar los datos.", "error");
            return;
        }
        const data = await resp.json();
        ultimaData = data;

        document.getElementById('recTotal').textContent = fmtMoneda(data.kpis.total_recaudado);
        document.getElementById('recCantidad').textContent = data.kpis.cantidad_pagos;
        document.getElementById('recTicket').textContent = fmtMoneda(data.kpis.ticket_promedio);

        const tMetodo = document.getElementById('tablaPorMetodo');
        tMetodo.innerHTML = data.por_metodo.length
            ? data.por_metodo.map(f => `<tr><td>${f.metodo}</td><td style="text-align:right;">${f.cantidad}</td><td style="text-align:right;">${fmtMoneda(f.monto)}</td><td style="text-align:right;">${f.pct}%</td></tr>`).join('')
            : '<tr><td colspan="4">Sin pagos en el período.</td></tr>';

        const tCarrera = document.getElementById('tablaPorCarrera');
        tCarrera.innerHTML = data.por_carrera.length
            ? data.por_carrera.map(f => `<tr><td>${f.carrera}</td><td style="text-align:right;">${fmtMoneda(f.monto)}</td></tr>`).join('')
            : '<tr><td colspan="2">Sin datos en el período.</td></tr>';

        const tConcepto = document.getElementById('tablaPorConcepto');
        tConcepto.innerHTML = data.por_concepto.length
            ? data.por_concepto.map(f => `<tr><td>${f.concepto}</td><td style="text-align:right;">${fmtMoneda(f.monto)}</td></tr>`).join('')
            : '<tr><td colspan="2">Sin datos en el período.</td></tr>';
    }

    function rangoValido() {
        if (fechaDesde.value && fechaHasta.value && fechaDesde.value > fechaHasta.value) {
            showAlert('"Desde" no puede ser posterior a "Hasta".', 'error');
            return false;
        }
        return true;
    }

    btnCargar.addEventListener("click", () => { if (rangoValido()) cargar(); });

    // Auto-actualiza al cambiar cualquiera de las fechas (sin tener que
    // apretar "Cargar") — silencioso si el rango quedó invertido a mitad de
    // tipeo, el aviso con showAlert queda solo para el click explícito.
    [fechaDesde, fechaHasta].forEach(input => {
        input.addEventListener("change", () => {
            const invertido = fechaDesde.value && fechaHasta.value && fechaDesde.value > fechaHasta.value;
            if (!invertido) cargar();
        });
    });

    btnPdf.addEventListener("click", async () => {
        if (!rangoValido()) return;
        const textoOriginal = btnPdf.innerHTML;
        btnPdf.disabled = true;
        btnPdf.innerHTML = '<span class="material-icons" style="font-size:1.1rem; vertical-align:middle;">hourglass_empty</span> Generando…';
        try {
            const resp = await authFetch(urlConRango('/api/generar_pdf_recaudacion/').toString());
            if (!resp || !resp.ok) {
                showAlert("No se pudo generar el PDF.", "error");
                return;
            }
            const blob = await resp.blob();
            const blobUrl = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = 'recaudacion.pdf';
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(blobUrl);
        } finally {
            btnPdf.disabled = false;
            btnPdf.innerHTML = textoOriginal;
        }
    });

    function filaCsv(arr) {
        // ";" porque Excel en configuración regional es-AR/es-ES usa la coma
        // como separador decimal y por lo tanto espera ";" entre columnas.
        return arr.map(v => `"${String(v).replace(/"/g, '""')}"`).join(';');
    }

    btnCsv.addEventListener("click", () => {
        if (!ultimaData) {
            showAlert("Todavía no hay datos cargados para exportar.", "error");
            return;
        }
        const grupos = [];

        const kpis = [['KPI', 'Valor']];
        kpis.push(['Total recaudado', ultimaData.kpis.total_recaudado]);
        kpis.push(['Cantidad de pagos', ultimaData.kpis.cantidad_pagos]);
        kpis.push(['Ticket promedio', ultimaData.kpis.ticket_promedio]);
        grupos.push(kpis);

        const porMetodo = [['Método', 'Cantidad', 'Monto', '%']];
        ultimaData.por_metodo.forEach(f => porMetodo.push([f.metodo, f.cantidad, f.monto, f.pct]));
        grupos.push(porMetodo);

        const porCarrera = [['Carrera', 'Monto']];
        ultimaData.por_carrera.forEach(f => porCarrera.push([f.carrera, f.monto]));
        grupos.push(porCarrera);

        const porConcepto = [['Concepto', 'Monto']];
        ultimaData.por_concepto.forEach(f => porConcepto.push([f.concepto, f.monto]));
        grupos.push(porConcepto);

        const texto = grupos.map(filas => filas.map(filaCsv).join('\n')).join('\n\n');
        // BOM para que Excel detecte UTF-8 (si no, asume ANSI y rompe los acentos).
        const blob = new Blob(['﻿' + texto], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'recaudacion.csv';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    });

    cargar();
});
