/*
 * Reportes > Cobrado contra esperado (REP-32).
 */
document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);
    const anio = $("filtroAnio"), carrera = $("filtroCarrera");
    const anioActual = Number(hoyISO().slice(0, 4));
    anio.add(new Option(anioActual, anioActual));

    const filtros = () => ({ anio: anio.value, carrera: carrera.value });
    const pct = (v) => `${Number(v || 0).toLocaleString("es-AR")} %`;
    const estado = (cuerpo, columnas, html) => { $(cuerpo).innerHTML = `<tr><td colspan="${columnas}">${html}</td></tr>`; };

    function ponerAnios(anios) {
        const elegido = anio.value;
        anio.innerHTML = "";
        (anios && anios.length ? anios : [anioActual]).forEach((a) => anio.add(new Option(a, a)));
        if ([...anio.options].some((o) => o.value === elegido)) anio.value = elegido;
    }

    const fila = (nombre, f, extra = "") => `
        <tr>
          <td>${nombre}</td>
          <td class="num">${Number(f.cuotas || 0).toLocaleString("es-AR")}</td>
          <td class="num">${fmtImporte(f.esperado)}</td>
          <td class="num">${fmtImporte(f.cobrado)}</td>
          <td class="num">${fmtImporte(f.saldo)}</td>
          <td class="num">${pct(f.pct)}</td>
          ${extra}
        </tr>`;

    async function cargar() {
        estado("cuerpoMeses", 7, stateBox("cargando", "Cargando…", ""));
        estado("cuerpoCarreras", 6, stateBox("cargando", "Cargando…", ""));
        const params = new URLSearchParams(Object.entries(filtros()).filter(([, v]) => v));
        const resp = await authFetch(`${API_REPORTES}/api/reportes/cobrado-esperado/?${params}`).catch(() => null);
        if (!resp || !resp.ok) {
            const error = stateBox("error", "No se pudieron cargar los datos.", "Volvé a intentar.");
            estado("cuerpoMeses", 7, error);
            estado("cuerpoCarreras", 6, error);
            return;
        }
        const data = await resp.json();
        ponerAnios(data.anios);

        const t = data.totales;
        $("kpiEsperado").textContent = fmtImporte(t.esperado);
        $("kpiCobrado").textContent = fmtImporte(t.cobrado);
        $("kpiPct").textContent = `${pct(t.pct)} de lo esperado`;
        $("kpiSaldo").textContent = fmtImporte(t.saldo);
        $("kpiVencido").textContent = fmtImporte(t.saldo_vencido);
        const cuotas = data.por_mes.reduce((s, f) => s + Number(f.cuotas || 0), 0);
        $("kpiCuotas").textContent = `${cuotas.toLocaleString("es-AR")} cuotas generadas`;

        if (!data.por_mes.length) {
            graficoVacio($("chartMeses"), "No hay cuotas generadas para ese año.", "");
            estado("cuerpoMeses", 7, stateBox("vacio", "No hay cuotas generadas para ese año.", "Probá con otro año o carrera."));
            estado("cuerpoCarreras", 6, stateBox("vacio", "Sin datos.", ""));
            return;
        }
        graficoSeries($("chartMeses"), data.por_mes.map((f) => f.mes), [
            { nombre: "Esperado", valores: data.por_mes.map((f) => f.esperado) },
            { nombre: "Cobrado", valores: data.por_mes.map((f) => f.cobrado) },
        ], { pesos: true });

        $("cuerpoMeses").innerHTML = data.por_mes.map((f) => fila(escHtml(f.mes), f,
            `<td>${f.vencido
                ? '<span class="chip chip-neutro"><span class="dot"></span>Vencida</span>'
                : '<span class="chip chip-info"><span class="dot"></span>Por vencer</span>'}</td>`)).join("");
        $("cuerpoCarreras").innerHTML = data.por_carrera.map((f) => fila(escHtml(f.carrera), f)).join("");
    }

    anio.addEventListener("change", cargar);
    carrera.addEventListener("change", cargar);
    $("btnExcel").addEventListener("click", (e) => descargarExcel("cobrado-esperado", filtros(), `cobrado_vs_esperado_${anio.value}.xlsx`, e.currentTarget));

    cargarCarreras(carrera).then(cargar);
});
