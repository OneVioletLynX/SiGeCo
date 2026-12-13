/*
 * Reportes > Listado de alumnos.
 * La tabla, el PDF y el Excel salen de la misma consulta (/api/reportes/alumnos/,
 * ERR-023): una fila por alumno y carrera, con estado y carrera de esa cursada.
 */
document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);
    const buscador = $("buscador"), estado = $("filtroEstado"), carrera = $("filtroCarrera");
    const tbody = document.querySelector("#tablaAlumnos tbody");
    const COLUMNAS = 7;
    const ESTADO_ACTIVO = "1";

    let filas = [];
    let ordenCampo = "nombre", ordenAsc = true;

    const filaEstado = (html) => `<tr><td colspan="${COLUMNAS}">${html}</td></tr>`;
    const filtros = () => ({ estado: estado.value, carrera: carrera.value, search: buscador.value.trim() });

    const pager = crearPaginador($("paginador"), {
        porPagina: 20,
        etiqueta: "filas",
        claveStorage: "reporte_alumnos",
        onChange: () => mostrarPagina(),
    });

    const CLAVES = {
        legajo: (f) => f.legajo || "",
        nombre: (f) => `${f.apellido} ${f.nombre}`,
        dni: (f) => Number(f.dni) || 0,
        carrera: (f) => f.carrera || "",
        estado: (f) => f.estado || "",
        anio_ingreso: (f) => Number(f.anio_ingreso) || 0,
    };

    function ordenar() {
        filas = ordenarPor(ordenarPor(filas, CLAVES.nombre, true), CLAVES[ordenCampo], ordenAsc);
    }

    habilitarOrden($("tablaAlumnos"), {
        onOrden: (campo, asc) => {
            ordenCampo = campo;
            ordenAsc = asc;
            ordenar();
            pager.irA(1);
            mostrarPagina();
        },
    });

    function contacto(f) {
        if (!f.telefono && !f.email) return '<span class="dato-secundario">Sin datos</span>';
        const tel = f.telefono ? escHtml(f.telefono) : "";
        const correo = f.email ? `<span class="dato-secundario">${escHtml(f.email)}</span>` : "";
        return [tel, correo].filter(Boolean).join("<br>");
    }

    function mostrarPagina() {
        pager.setTotal(filas.length);
        const pagina = pager.recortar(filas);
        if (!pagina.length) {
            tbody.innerHTML = filaEstado(stateBox("vacio", "Ningún alumno coincide con el filtro.", "Probá con otro estado, carrera o búsqueda."));
            return;
        }
        tbody.innerHTML = pagina.map((f) => `
            <tr>
              <td><span class="dato-secundario">${escHtml(f.legajo || "—")}</span></td>
              <td><a href="/alumnos/${encodeURIComponent(f.id_alumno)}/">${escHtml(f.apellido)}, ${escHtml(f.nombre)}</a></td>
              <td>${escHtml(f.dni || "—")}</td>
              <td>${escHtml(f.carrera || "—")}</td>
              <td><span class="chip ${f.estado_id == ESTADO_ACTIVO ? "chip-ok" : "chip-neutro"}"><span class="dot"></span>${escHtml(f.estado || "Sin estado")}</span></td>
              <td class="num">${escHtml(f.anio_ingreso || "—")}</td>
              <td>${contacto(f)}</td>
            </tr>`).join("");
    }

    async function cargar() {
        tbody.innerHTML = filaEstado(stateBox("cargando", "Cargando…", "Trayendo el listado."));
        const params = new URLSearchParams(Object.entries(filtros()).filter(([, v]) => v));
        const resp = await authFetch(`${API_REPORTES}/api/reportes/alumnos/?${params}`).catch(() => null);
        if (!resp || !resp.ok) {
            filas = [];
            pager.setTotal(0);
            tbody.innerHTML = filaEstado(stateBox("error", "No se pudo cargar el listado.", "Revisá la conexión y volvé a intentar."));
            $("resumenListado").innerHTML = "&nbsp;";
            return;
        }
        filas = (await resp.json()).filas;
        ordenar();
        pager.irA(1);
        mostrarPagina();
        const alumnos = new Set(filas.map((f) => f.id_alumno)).size;
        $("resumenListado").textContent = `${filas.length.toLocaleString("es-AR")} filas, ${alumnos.toLocaleString("es-AR")} alumnos. El PDF y el Excel salen con estos mismos filtros.`;
    }

    async function cargarEstados() {
        const resp = await authFetch(`${API_REPORTES}/api/estados/`);
        if (!resp || !resp.ok) return;
        (await resp.json()).forEach((e) => estado.add(new Option(e.descripcion, e.id_estado)));
        estado.value = ESTADO_ACTIVO;   // REP-44: por defecto, los activos
    }

    let espera = null;
    buscador.addEventListener("input", () => {
        clearTimeout(espera);
        espera = setTimeout(cargar, 350);
    });
    estado.addEventListener("change", cargar);
    carrera.addEventListener("change", cargar);
    $("btnLimpiar").addEventListener("click", () => {
        buscador.value = "";
        estado.value = ESTADO_ACTIVO;
        carrera.value = "";
        cargar();
    });
    $("btnPdf").addEventListener("click", (e) => descargarReporte("/api/generar_pdf_alumnos/", filtros(), "listado_de_alumnos.pdf", e.currentTarget));
    $("btnExcel").addEventListener("click", (e) => descargarExcel("alumnos", filtros(), "listado_de_alumnos.xlsx", e.currentTarget));

    (async () => {
        await Promise.all([cargarEstados(), cargarCarreras(carrera)]);
        cargar();
    })();
});
