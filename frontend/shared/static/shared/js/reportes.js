document.addEventListener("DOMContentLoaded", () => {
    if (!getToken()) { logout(); return; }

    const API = "http://127.0.0.1:8000";
    const tabla = document.querySelector("#tabla-alumnos tbody");
    const downloadButton = document.getElementById('generar-pdf-btn');
    const filtroCarreraSelect = document.getElementById("filtroCarrera");
    const filtroEstadoSelect = document.getElementById("filtroEstado");
    const buscadorInput = document.getElementById("buscador");

    let mapaEstados = {};
    let mapaCarreras = {};
    let filtroCarrera = "all";
    let filtroEstado = "all";
    let filtroBusqueda = "";
    let debounceTimer = null;

    function setLoading() {
        if (tabla) tabla.innerHTML = `<tr><td colspan="5" style="text-align:center;padding:2rem;color:var(--text-muted);">Cargando...</td></tr>`;
    }

    function setEmpty() {
        if (tabla) tabla.innerHTML = `
            <tr>
                <td colspan="5" style="text-align:center;padding:3rem;color:var(--text-muted);">
                    <span class="material-icons" style="font-size:2.5rem;display:block;margin-bottom:0.5rem;opacity:0.4;">people</span>
                    Sin alumnos para los filtros seleccionados.
                </td>
            </tr>`;
    }

    async function cargarCarreras() {
        const resp = await authFetch(`${API}/api/carreras/`);
        if (!resp || !resp.ok) return;
        const carreras = await resp.json();
        carreras.forEach(c => {
            mapaCarreras[String(c.id_carrera)] = c.descripcion;
            const opt = document.createElement("option");
            opt.value = String(c.id_carrera);
            opt.textContent = c.descripcion;
            filtroCarreraSelect.appendChild(opt);
        });
    }

    async function cargarEstados() {
        const resp = await authFetch(`${API}/api/estados/`);
        if (!resp || !resp.ok) return;
        const estados = await resp.json();
        estados.forEach(e => {
            mapaEstados[String(e.id_estado)] = e.descripcion;
            const opt = document.createElement("option");
            opt.value = String(e.id_estado);
            opt.textContent = e.descripcion;
            filtroEstadoSelect.appendChild(opt);
        });
    }

    async function cargarAlumnos() {
        setLoading();
        const url = new URL(`${API}/api/alumnos/`);
        // "Todos" explícito: sin el parámetro, /api/alumnos/ devuelve solo activos
        // (la tabla mostraba 242 mientras el PDF, con otro servicio, traía todos).
        url.searchParams.append('estado', filtroEstado);
        if (filtroCarrera !== "all") url.searchParams.append('carrera', filtroCarrera);
        if (filtroBusqueda) url.searchParams.append('search', filtroBusqueda);

        const resp = await authFetch(url.toString());
        if (!resp || !resp.ok) {
            showAlert("No se pudieron cargar los alumnos.", "error");
            setEmpty();
            return;
        }
        const alumnos = await resp.json();

        if (!tabla) return;
        tabla.innerHTML = "";

        if (!alumnos.length) { setEmpty(); return; }

        alumnos.forEach(alumno => {
            const tr = document.createElement("tr");
            const estadoDesc = mapaEstados[String(alumno.estado_actual)] ?? "-";
            const carreraDesc = mapaCarreras[String(alumno.carrera_actual)] ?? "-";
            tr.innerHTML = `
                <td>${alumno.legajo ?? '-'}</td>
                <td>${alumno.apellido ?? '-'}, ${alumno.nombre ?? '-'}</td>
                <td>${alumno.dni ?? '-'}</td>
                <td>${estadoDesc}</td>
                <td>${carreraDesc}</td>
            `;
            tabla.appendChild(tr);
        });
    }

    buscadorInput?.addEventListener("input", e => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => {
            filtroBusqueda = e.target.value.trim();
            cargarAlumnos();
        }, 350);
    });

    filtroEstadoSelect?.addEventListener("change", e => {
        filtroEstado = e.target.value;
        cargarAlumnos();
    });

    filtroCarreraSelect?.addEventListener("change", e => {
        filtroCarrera = e.target.value;
        cargarAlumnos();
    });

    downloadButton?.addEventListener('click', async () => {
        // No se puede usar window.open() acá: el endpoint exige JWT vía header
        // Authorization, que una navegación de navegador no puede mandar. Se
        // pide como blob con authFetch (mismo patrón que "Exportar CSV" en
        // Estadísticas) y se dispara la descarga a mano.
        const pdfUrl = new URL(`${API}/api/generar_pdf_alumnos/`);
        if (filtroEstado !== "all") pdfUrl.searchParams.append('estado', filtroEstado);
        if (filtroCarrera !== "all") pdfUrl.searchParams.append('carrera', filtroCarrera);
        if (filtroBusqueda) pdfUrl.searchParams.append('search', filtroBusqueda);

        // Sin filtrar puede tardar bastante (xhtml2pdf con muchas filas) — se
        // deshabilita el botón y se avisa que está generando para que no
        // parezca colgado.
        const textoOriginal = downloadButton.innerHTML;
        downloadButton.disabled = true;
        downloadButton.innerHTML = '<span class="material-icons" style="font-size:1.1rem; vertical-align:middle;">hourglass_empty</span> Generando…';
        try {
            const resp = await authFetch(pdfUrl.toString());
            if (!resp || !resp.ok) {
                showAlert("No se pudo generar el PDF.", "error");
                return;
            }
            const blob = await resp.blob();
            const blobUrl = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = 'Listado_de_alumnos.pdf';
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(blobUrl);
        } finally {
            downloadButton.disabled = false;
            downloadButton.innerHTML = textoOriginal;
        }
    });

    (async () => {
        await Promise.all([cargarCarreras(), cargarEstados()]);
        await cargarAlumnos();
    })();
});
