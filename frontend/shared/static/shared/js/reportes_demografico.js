document.addEventListener("DOMContentLoaded", () => {
  if (!getToken()) { logout(); return; }

  const API = "http://127.0.0.1:8000";

  const selCarrera     = document.getElementById("filtroCarrera");
  const selAnio        = document.getElementById("filtroAnio");
  const btnCargar      = document.getElementById("btn-cargar");
  const btnPdf         = document.getElementById("btn-pdf");
  const btnCsv         = document.getElementById("btn-csv");
  const msgCargando    = document.getElementById("msg-cargando");

  let ultimaData = null;

  const secGeneral     = document.getElementById("seccion-general");
  const secCarrera     = document.getElementById("seccion-carrera");
  const secIngresantes = document.getElementById("seccion-ingresantes");

  // ===========================
  // CARGA DE FILTROS
  // ===========================
  async function cargarFiltros() {
    const res = await authFetch(`${API}/api/carreras/`);
    if (!res || !res.ok) return;
    const carreras = await res.json();
    carreras.forEach(c => {
      const opt = document.createElement("option");
      opt.value       = c.id_carrera;
      opt.textContent = c.descripcion;
      selCarrera.appendChild(opt);
    });

    const anioActual = new Date().getFullYear();
    for (let y = anioActual; y >= anioActual - 10; y--) {
      const opt = document.createElement("option");
      opt.value       = y;
      opt.textContent = y;
      selAnio.appendChild(opt);
    }
  }

  // ===========================
  // RENDERIZADO DE TABLAS
  // ===========================
  function renderTablaLocalidad(tbodyId, filas, colLabel = "Alumnos", showPct = false, total = 0) {
    const tbody = document.querySelector(`#${tbodyId} tbody`);
    if (!tbody) return;
    tbody.innerHTML = "";

    if (!filas || !filas.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted); padding:1.5rem;">Sin datos para mostrar.</td></tr>`;
      return;
    }

    filas.forEach((row, i) => {
      const pct = total > 0 ? ((row.cantidad / total) * 100).toFixed(1) : "—";
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${i + 1}</td>
        <td>${row.localidad}</td>
        <td>${row.provincia}</td>
        <td style="text-align:right; font-weight:600;">${row.cantidad}</td>
        ${showPct ? `<td style="text-align:right; color:var(--text-muted);">${pct}%</td>` : ""}
      `;
      tbody.appendChild(tr);
    });
  }

  // ===========================
  // CARGA DE DATOS
  // ===========================
  async function cargarDatos() {
    const carreraId = selCarrera.value || "";
    const anio      = selAnio.value   || "";

    let url = `${API}/api/preview_demografico/?`;
    if (carreraId) url += `carrera=${carreraId}&`;
    if (anio)      url += `anio=${anio}&`;

    msgCargando.style.display    = "block";
    secGeneral.style.display     = "none";
    secCarrera.style.display     = "none";
    secIngresantes.style.display = "none";

    const res = await authFetch(url);
    msgCargando.style.display = "none";

    if (!res || !res.ok) return;
    const data = await res.json();
    ultimaData = data;

    // Sección 1 — general
    document.getElementById("badge-total").textContent = `Total: ${data.total_general} alumnos`;
    renderTablaLocalidad("tabla-general", data.general, "Alumnos", true, data.total_general);
    secGeneral.style.display = "block";

    // Sección 2 — por carrera
    if (data.carrera_nombre && data.por_carrera && data.por_carrera.length) {
      document.getElementById("titulo-carrera").textContent =
        `Distribución por localidad — ${data.carrera_nombre}`;
      renderTablaLocalidad("tabla-carrera", data.por_carrera, "Alumnos", false);
      secCarrera.style.display = "block";
    }

    // Sección 3 — ingresantes
    const labelIng = anio ? `Ingresantes ${anio} por localidad` : "Ingresantes por localidad";
    document.getElementById("titulo-ingresantes").textContent = labelIng;
    renderTablaLocalidad("tabla-ingresantes", data.ingresantes, "Ingresantes", false);
    document.getElementById("titulo-ingresantes").innerHTML =
      `${labelIng} <span style="font-size:0.75rem; background:#dcfce7; color:#16a34a;
        padding:2px 10px; border-radius:20px; font-weight:600; text-transform:none; letter-spacing:0; margin-left:0.4rem;">
        Total: ${data.total_ingresantes}
       </span>`;
    secIngresantes.style.display = "block";
  }

  // ===========================
  // GENERAR PDF
  // ===========================
  btnPdf.addEventListener("click", async () => {
    // No se puede usar window.open() acá: el endpoint exige JWT vía header
    // Authorization, que una navegación de navegador no puede mandar. Se pide
    // como blob con authFetch (mismo patrón que "Exportar CSV" en Estadísticas)
    // y se dispara la descarga a mano.
    const carreraId = selCarrera.value || "";
    const anio      = selAnio.value   || "";
    let url = `${API}/api/generar_pdf_demografico/?`;
    if (carreraId) url += `carrera=${carreraId}&`;
    if (anio)      url += `anio=${anio}&`;

    const textoOriginal = btnPdf.innerHTML;
    btnPdf.disabled = true;
    btnPdf.innerHTML = '<span class="material-icons" style="font-size:1.1rem; vertical-align:middle;">hourglass_empty</span> Generando…';
    try {
        const resp = await authFetch(url);
        if (!resp || !resp.ok) {
            showAlert("No se pudo generar el PDF.", "error");
            return;
        }
        const blob = await resp.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = 'reporte_demografico.pdf';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
    } finally {
        btnPdf.disabled = false;
        btnPdf.innerHTML = textoOriginal;
    }
  });

  // ===========================
  // EXPORTAR CSV
  // ===========================
  function filaCsv(arr) {
    return arr.map(v => `"${String(v).replace(/"/g, '""')}"`).join(';');
  }

  btnCsv.addEventListener("click", () => {
    if (!ultimaData) {
      showAlert("Todavía no hay datos cargados para exportar.", "error");
      return;
    }
    const grupos = [];

    const general = [['Localidad', 'Provincia', 'Alumnos', '%']];
    (ultimaData.general || []).forEach(r => general.push([r.localidad, r.provincia, r.cantidad,
      ultimaData.total_general ? (r.cantidad / ultimaData.total_general * 100).toFixed(1) : '']));
    grupos.push(general);

    if (ultimaData.carrera_nombre && ultimaData.por_carrera && ultimaData.por_carrera.length) {
      const porCarrera = [[`Localidad (${ultimaData.carrera_nombre})`, 'Provincia', 'Alumnos']];
      ultimaData.por_carrera.forEach(r => porCarrera.push([r.localidad, r.provincia, r.cantidad]));
      grupos.push(porCarrera);
    }

    const ingresantes = [['Localidad (ingresantes)', 'Provincia', 'Ingresantes']];
    (ultimaData.ingresantes || []).forEach(r => ingresantes.push([r.localidad, r.provincia, r.cantidad]));
    grupos.push(ingresantes);

    // ";" porque Excel en configuración regional es-AR/es-ES usa la coma como
    // separador decimal y por lo tanto espera ";" como separador de columnas.
    // El BOM le indica a Excel que el archivo es UTF-8 (si no, asume ANSI y
    // los acentos se rompen). No combinar con la directiva "sep=": en varias
    // versiones de Excel esa directiva hace que ignore el BOM y lea en ANSI.
    const texto = grupos.map(filas => filas.map(filaCsv).join('\n')).join('\n\n');
    const blob = new Blob(['﻿' + texto], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'reporte_demografico.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  // ===========================
  // EVENTOS
  // ===========================
  btnCargar.addEventListener("click", cargarDatos);
  // Auto-actualiza al cambiar carrera o año, sin tener que apretar "Cargar".
  selCarrera.addEventListener("change", cargarDatos);
  selAnio.addEventListener("change", cargarDatos);

  // ===========================
  // INICIO
  // ===========================
  cargarFiltros().then(() => cargarDatos());
});
