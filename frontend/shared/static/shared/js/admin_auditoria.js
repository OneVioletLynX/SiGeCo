// Admin auditoria: lógica de la pantalla (antes estaba dentro de la plantilla, NUC-26).
(function () {
  const API = window.API_BASE + "/api/auditoria/";
  const $ = id => document.getElementById(id);
  const tbody = $("feed");
  const fila = html => `<tr><td colspan="4">${html}</td></tr>`;

  // Paginador global (shared/js/paginador.js), modo server-side
  const pager = crearPaginador($("paginador"), {
    porPagina:    20,
    etiqueta:     "registros",
    claveStorage: "auditoria",
    embebido:     true,
    onChange:     () => cargar(),
  });

  // Mismo tono que el historial de la ficha del alumno (design.md §7)
  const ACCIONES = {
    ALTA:         ["Alta", "chip-ok"],
    MODIFICACION: ["Modificación", "chip-info"],
    BAJA:         ["Baja", "chip-error"],
    COBRO:        ["Cobro", "chip-ok"],
    ANULACION:    ["Anulación", "chip-error"],
    INGRESO:      ["Ingreso", "chip-neutro"],
    INGRESO_FALLIDO: ["Ingreso fallido", "chip-aviso"],
  };

  async function cargarUsuarios() {
    const resp = await authFetch(window.API_BASE + "/usuarios/api/usuarios/");
    if (!resp || !resp.ok) return;
    const sel = $("filtroUsuario");
    (await resp.json()).forEach(u => {
      const opt = document.createElement("option");
      opt.value = u.id;
      opt.textContent = `${u.apellido}, ${u.nombre}`;
      sel.appendChild(opt);
    });
  }

  // Los filtros de la pantalla; los usan la tabla y Exportar (ADM-25)
  function filtros() {
    const p = new URLSearchParams();
    const valores = {
      usuario_id: $("filtroUsuario").value, accion: $("filtroAccion").value,
      entidad: $("filtroEntidad").value, q: $("filtroTexto").value.trim(),
      fecha_desde: $("filtroDesde").value, fecha_hasta: $("filtroHasta").value,  // alcanza con una punta
    };
    Object.entries(valores).forEach(([k, v]) => { if (v) p.set(k, v); });
    return p;
  }

  function construirUrl() {
    const url = new URL(API);
    filtros().forEach((v, k) => url.searchParams.set(k, v));
    url.searchParams.set("limit", pager.porPagina);
    url.searchParams.set("offset", pager.offset);
    return url;
  }

  async function cargar() {
    tbody.innerHTML = fila(stateBox("cargando", "Cargando…", "Trayendo los registros."));
    let data;
    try {
      const resp = await authFetch(construirUrl().toString());
      if (!resp) return;
      if (!resp.ok) throw new Error();
      data = await resp.json();
    } catch {
      tbody.innerHTML = fila(stateBox("error", "No se pudo cargar la auditoría.", "Revisá la conexión y volvé a intentar.", { accion: "reintentar", texto: "Reintentar" }));
      pager.setTotal(0);
      return;
    }
    const registros = data.resultados || [];
    if (!registros.length) {
      tbody.innerHTML = fila(stateBox("vacio", "Ningún registro coincide con el filtro.", "Probá con otro usuario, acción o rango de fechas.", { accion: "limpiar", texto: "Limpiar filtros" }));
    } else {
      // La descripción trae texto cargado por cualquier rol: se escapa
      tbody.innerHTML = registros.map(r => {
        const [texto, tono] = ACCIONES[r.accion] || [r.accion, "chip-neutro"];
        return `<tr>
          <td>${fmtFecha(r.fecha)}<span class="dato-secundario">${fmtHora(r.fecha)}</span></td>
          <td><span class="chip ${tono}"><span class="dot"></span>${escHtml(texto)}</span></td>
          <td>${escHtml(r.descripcion)}</td>
          <td>${escHtml(r.usuario_nombre || "—")}</td>
        </tr>`;
      }).join("");
    }
    pager.setTotal(data.total || 0);
  }

  const FILTROS = ["filtroTexto", "filtroUsuario", "filtroAccion", "filtroEntidad", "filtroDesde", "filtroHasta"];

  function limpiarFiltros() {
    FILTROS.forEach(id => { $(id).value = ""; });
    pager.irA(1);
    cargar();
  }

  tbody.addEventListener("click", e => {
    const b = e.target.closest("[data-accion]");
    if (!b) return;
    if (b.dataset.accion === "reintentar") cargar();
    if (b.dataset.accion === "limpiar") limpiarFiltros();
  });
  $("btnLimpiar").addEventListener("click", limpiarFiltros);
  FILTROS.filter(id => id !== "filtroTexto").forEach(id => {
    $(id).addEventListener("change", () => { pager.irA(1); cargar(); });
  });
  let espera;
  $("filtroTexto").addEventListener("input", () => {
    clearTimeout(espera);
    espera = setTimeout(() => { pager.irA(1); cargar(); }, 350);
  });
  $("btnExportar").addEventListener("click", e =>
    descargarArchivo(`${API}exportar/?${filtros()}`, `auditoria_${hoyISO()}.csv`, e.currentTarget));

  cargarUsuarios();
  cargar();
})();
