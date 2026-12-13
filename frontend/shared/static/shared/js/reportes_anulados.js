/*
 * Reportes > Pagos anulados (REP-34). Solo para roles con acceso a Cobros:
 * el servidor responde 403 al resto; acá además se explica en la pantalla.
 */
document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);

    if (!puedeVerCobros()) {
        $("anuladosContenido").classList.add("oculto");
        $("btnExcel").classList.add("oculto");
        $("sinPermiso").classList.remove("oculto");
        $("sinPermiso").innerHTML = stateBox("vacio", "Este reporte es de Cobros.", "Tu usuario no tiene acceso a Cobros.");
        return;
    }

    const desde = $("fechaDesde"), hasta = $("fechaHasta");
    const tbody = document.querySelector("#tablaAnulados tbody");
    const COLUMNAS = 7;
    const hoy = hoyISO();
    desde.value = `${hoy.slice(0, 4)}-01-01`;
    hasta.value = hoy;

    let filas = [];
    let ordenCampo = "fecha_anulacion", ordenAsc = false;
    const filtros = () => ({ fecha_desde: desde.value, fecha_hasta: hasta.value });
    const filaEstado = (html) => { tbody.innerHTML = `<tr><td colspan="${COLUMNAS}">${html}</td></tr>`; };

    const pager = crearPaginador($("paginador"), {
        porPagina: 20,
        etiqueta: "pagos",
        claveStorage: "reporte_anulados",
        onChange: () => mostrarPagina(),
    });

    const CLAVES = {
        fecha_anulacion: (f) => f.fecha_anulacion || "",
        fecha_pago: (f) => f.fecha_pago || "",
        nro_recibo: (f) => Number(f.nro_recibo) || 0,
        alumno: (f) => f.alumno || "",
        importe: (f) => Number(f.importe) || 0,
        anulado_por: (f) => f.anulado_por || "",
    };

    habilitarOrden($("tablaAnulados"), {
        onOrden: (campo, asc) => {
            ordenCampo = campo;
            ordenAsc = asc;
            filas = ordenarPor(filas, CLAVES[campo], asc);
            pager.irA(1);
            mostrarPagina();
        },
    });

    const fechaHora = (iso) => (iso ? `${fmtFecha(iso)} <span class="dato-secundario">${fmtHora(iso)}</span>` : "—");

    function mostrarPagina() {
        pager.setTotal(filas.length);
        const pagina = pager.recortar(filas);
        if (!pagina.length) {
            filaEstado(stateBox("vacio", "No se anuló ningún pago en el período.", "Probá con otras fechas."));
            return;
        }
        tbody.innerHTML = pagina.map((f) => `
            <tr class="fila-apagada">
              <td>${fechaHora(f.fecha_anulacion)}</td>
              <td class="num">${f.nro_recibo ? String(f.nro_recibo).padStart(8, "0") : "—"}</td>
              <td>${f.id_alumno ? `<a href="/alumnos/${encodeURIComponent(f.id_alumno)}/">${escHtml(f.alumno)}</a>` : "—"}</td>
              <td class="num">${fmtImporte(f.importe)}</td>
              <td>${escHtml(f.motivo || "Sin motivo")}</td>
              <td>${escHtml(f.anulado_por || "—")}</td>
              <td>${fechaHora(f.fecha_pago)}<br><span class="dato-secundario">Cobró: ${escHtml(f.registrado_por || "—")}</span></td>
            </tr>`).join("");
    }

    async function cargar() {
        filaEstado(stateBox("cargando", "Cargando…", ""));
        const resp = await authFetch(`${API_REPORTES}/api/reportes/anulados/?${new URLSearchParams(filtros())}`).catch(() => null);
        if (!resp || !resp.ok) {
            filas = [];
            pager.setTotal(0);
            filaEstado(stateBox("error", "No se pudieron cargar los pagos anulados.", "Volvé a intentar."));
            return;
        }
        const data = await resp.json();
        $("kpiCantidad").textContent = data.totales.cantidad.toLocaleString("es-AR");
        $("kpiImporte").textContent = fmtImporte(data.totales.importe);
        filas = ordenarPor(data.pagos, CLAVES[ordenCampo], ordenAsc);
        pager.irA(1);
        mostrarPagina();
    }

    [desde, hasta].forEach((input) => input.addEventListener("change", () => {
        if (desde.value && hasta.value && rangoValido(desde, hasta)) cargar();
    }));
    $("btnExcel").addEventListener("click", (e) => {
        if (rangoValido(desde, hasta)) descargarExcel("anulados", filtros(), "pagos_anulados.xlsx", e.currentTarget);
    });

    cargar();
});
