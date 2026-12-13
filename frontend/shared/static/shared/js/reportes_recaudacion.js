/*
 * Reportes > Recaudación, con la comparación contra el mismo período del año
 * anterior (REP-36).
 */
document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);
    const desde = $("recFechaDesde"), hasta = $("recFechaHasta"), comparar = $("chkComparar");
    const hoy = hoyISO();
    desde.value = `${hoy.slice(0, 4)}-01-01`;
    hasta.value = hoy;

    const filtros = () => ({ fecha_desde: desde.value, fecha_hasta: hasta.value });
    const vacio = (columnas, texto) => `<tr><td colspan="${columnas}">${stateBox("vacio", texto, "")}</td></tr>`;

    function variacion(pct) {
        if (pct === null || pct === undefined) return '<span class="dato-secundario">Sin base</span>';
        const valor = `${pct > 0 ? "+" : ""}${Number(pct).toLocaleString("es-AR")} %`;
        return pct < 0 ? `<span class="reportes-baja">${valor}</span>` : valor;
    }

    function textoComparacion(actual, anterior, pct, formato) {
        if (!comparar.checked) return " ";
        if (pct === null || pct === undefined) return `Año anterior: ${formato(anterior)}`;
        const cuanto = Math.abs(pct).toLocaleString("es-AR");
        if (pct === 0) return `Igual que el año anterior (${formato(anterior)})`;
        return `${cuanto} % ${pct > 0 ? "más" : "menos"} que el año anterior (${formato(anterior)})`;
    }

    async function cargar() {
        ["tablaPorMetodo", "tablaPorConcepto", "tablaPorCarrera"].forEach((id) => {
            $(id).innerHTML = `<tr><td colspan="4">${stateBox("cargando", "Cargando…", "")}</td></tr>`;
        });
        const params = new URLSearchParams({ ...filtros(), comparar: comparar.checked ? "1" : "" });
        const resp = await authFetch(`${API_REPORTES}/api/preview_recaudacion/?${params}`).catch(() => null);
        if (!resp || !resp.ok) {
            ["tablaPorMetodo", "tablaPorConcepto", "tablaPorCarrera"].forEach((id) => {
                $(id).innerHTML = `<tr><td colspan="4">${stateBox("error", "No se pudieron cargar los datos.", "Volvé a intentar.")}</td></tr>`;
            });
            return;
        }
        const data = await resp.json();
        const k = data.kpis, comp = data.comparacion;
        const entero = (v) => Number(v || 0).toLocaleString("es-AR");

        $("recTotal").textContent = fmtImporte(k.total_recaudado);
        $("recCantidad").textContent = entero(k.cantidad_pagos);
        $("recTicket").textContent = fmtImporte(k.ticket_promedio);
        $("recTotalComp").textContent = comp ? textoComparacion(k.total_recaudado, comp.kpis.total_recaudado, comp.variacion.total_recaudado, fmtImporte) : " ";
        $("recCantidadComp").textContent = comp ? textoComparacion(k.cantidad_pagos, comp.kpis.cantidad_pagos, comp.variacion.cantidad_pagos, entero) : " ";
        $("recTicketComp").textContent = comp ? textoComparacion(k.ticket_promedio, comp.kpis.ticket_promedio, comp.variacion.ticket_promedio, fmtImporte) : " ";

        $("tablaPorMetodo").innerHTML = data.por_metodo.length
            ? data.por_metodo.map((f) => `<tr><td>${escHtml(f.metodo)}</td><td class="num">${entero(f.cantidad)}</td><td class="num">${fmtImporte(f.monto)}</td><td class="num">${Number(f.pct || 0).toLocaleString("es-AR")} %</td></tr>`).join("")
            : vacio(4, "Sin cobros en el período.");
        $("tablaPorConcepto").innerHTML = data.por_concepto.length
            ? data.por_concepto.map((f) => `<tr><td>${escHtml(f.concepto)}</td><td class="num">${fmtImporte(f.monto)}</td></tr>`).join("")
            : vacio(2, "Sin cobros en el período.");

        document.querySelectorAll("#tablaCarrera .col-comp").forEach((th) => th.classList.toggle("oculto", !comp));
        $("notaCarrera").textContent = comp
            ? `Año anterior: del ${fmtFecha(comp.desde)} al ${fmtFecha(comp.hasta)}.`
            : " ";
        $("tablaPorCarrera").innerHTML = data.por_carrera.length
            ? data.por_carrera.map((f) => `
                <tr>
                  <td>${escHtml(f.carrera)}</td>
                  <td class="num">${fmtImporte(f.monto)}</td>
                  ${comp ? `<td class="num">${fmtImporte(f.monto_anterior)}</td><td class="num">${variacion(f.variacion)}</td>` : ""}
                </tr>`).join("")
            : vacio(comp ? 4 : 2, "Sin cobros en el período.");
    }

    [desde, hasta].forEach((input) => input.addEventListener("change", () => {
        if (desde.value && hasta.value && rangoValido(desde, hasta)) cargar();
    }));
    comparar.addEventListener("change", cargar);
    $("btnPdf").addEventListener("click", (e) => {
        if (rangoValido(desde, hasta)) descargarReporte("/api/generar_pdf_recaudacion/", filtros(), "recaudacion.pdf", e.currentTarget);
    });
    $("btnExcel").addEventListener("click", (e) => {
        if (rangoValido(desde, hasta)) descargarExcel("recaudacion", filtros(), "recaudacion.xlsx", e.currentTarget);
    });

    cargar();
});
