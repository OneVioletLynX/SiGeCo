/*
 * Reportes > Alumnos por localidad (demográfico).
 */
document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);
    const carrera = $("filtroCarrera"), anio = $("filtroAnio");
    const filtros = () => ({ carrera: carrera.value, anio: anio.value });

    const anioActual = Number(hoyISO().slice(0, 4));
    for (let a = anioActual; a >= anioActual - 10; a--) anio.add(new Option(a, a));

    function tabla(id, filas, conPct, vacio) {
        const tbody = document.querySelector(`#${id} tbody`);
        const columnas = conPct ? 4 : 3;
        if (!filas || !filas.length) {
            tbody.innerHTML = `<tr><td colspan="${columnas}">${stateBox("vacio", vacio, "")}</td></tr>`;
            return;
        }
        tbody.innerHTML = filas.map((f) => `
            <tr>
              <td>${escHtml(f.localidad || "Sin localidad")}</td>
              <td>${escHtml(f.provincia || "—")}</td>
              <td class="num">${Number(f.cantidad || 0).toLocaleString("es-AR")}</td>
              ${conPct ? `<td class="num">${Number(f.pct || 0).toLocaleString("es-AR")} %</td>` : ""}
            </tr>`).join("");
    }

    function cargando() {
        ["tablaGeneral", "tablaIngresantes", "tablaCarrera"].forEach((id) => {
            const columnas = id === "tablaGeneral" ? 4 : 3;
            document.querySelector(`#${id} tbody`).innerHTML = `<tr><td colspan="${columnas}">${stateBox("cargando", "Cargando…", "")}</td></tr>`;
        });
    }

    async function cargar() {
        cargando();
        const params = new URLSearchParams(Object.entries(filtros()).filter(([, v]) => v));
        const resp = await authFetch(`${API_REPORTES}/api/preview_demografico/?${params}`).catch(() => null);
        if (!resp || !resp.ok) {
            const error = stateBox("error", "No se pudieron cargar los datos.", "Volvé a intentar.");
            document.querySelectorAll(".reportes-columnas tbody").forEach((t) => { t.innerHTML = `<tr><td colspan="4">${error}</td></tr>`; });
            return;
        }
        const data = await resp.json();
        const n = (v) => Number(v || 0).toLocaleString("es-AR");

        $("notaGeneral").textContent = `${n(data.total_general)} alumnos registrados, de todos los años.`;
        tabla("tablaGeneral", data.general, true, "No hay localidades cargadas.");

        const anioIng = data.anio || anio.value;
        $("tituloIngresantes").textContent = anioIng ? `Ingresantes ${anioIng}` : "Ingresantes del último año";
        $("notaIngresantes").textContent = `${n(data.total_ingresantes)} ingresantes, de todas las carreras.`;
        tabla("tablaIngresantes", data.ingresantes, false, "No hubo ingresantes ese año.");

        const conCarrera = Boolean(data.carrera_nombre);
        $("seccionCarrera").classList.toggle("oculto", !conCarrera);
        if (conCarrera) {
            $("tituloCarrera").textContent = data.carrera_nombre;
            tabla("tablaCarrera", data.por_carrera, false, "Ningún alumno de la carrera tiene localidad cargada.");
        }
    }

    carrera.addEventListener("change", cargar);
    anio.addEventListener("change", cargar);
    $("btnPdf").addEventListener("click", (e) => descargarReporte("/api/generar_pdf_demografico/", filtros(), "alumnos_por_localidad.pdf", e.currentTarget));
    $("btnExcel").addEventListener("click", (e) => descargarExcel("demografico", filtros(), "alumnos_por_localidad.xlsx", e.currentTarget));

    cargarCarreras(carrera).then(cargar);
});
