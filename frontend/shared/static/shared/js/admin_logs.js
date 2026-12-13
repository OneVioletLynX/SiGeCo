// Admin logs: lógica de la pantalla (antes estaba dentro de la plantilla, NUC-26).
(function () {
  const API = window.API_BASE + "/api/logs/";
  const $ = id => document.getElementById(id);
  const tbody = $("feed");
  const fila = html => `<tr><td colspan="5">${html}</td></tr>`;
  const FILTROS = ["filtroModulo", "filtroResultado", "filtroUsuario", "filtroDesde", "filtroHasta"];

  // Paginador global (shared/js/paginador.js), modo server-side
  const pager = crearPaginador($("paginador"), {
    porPagina:    20,
    etiqueta:     "eventos",
    claveStorage: "logs",
    embebido:     true,
    onChange:     () => cargar(),
  });

  const MODULOS = { mensajeria: "Mensajería", estadisticas: "Estadísticas", reportes: "Reportes" };
  const RESULTADOS = { ok: ["Correcto", "chip-ok"], parcial: ["Parcial", "chip-aviso"], error: ["Con error", "chip-error"] };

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

  function construirUrl() {
    const url = new URL(API);
    url.searchParams.set("limit", pager.porPagina);
    url.searchParams.set("offset", pager.offset);
    const valor = id => $(id).value;
    if (valor("filtroModulo"))    url.searchParams.set("modulo", valor("filtroModulo"));
    if (valor("filtroResultado")) url.searchParams.set("resultado", valor("filtroResultado"));
    if (valor("filtroUsuario"))   url.searchParams.set("usuario_id", valor("filtroUsuario"));
    // El servidor filtra por fecha con las dos puntas: si falta una, se completa
    if (valor("filtroDesde") || valor("filtroHasta")) {
      url.searchParams.set("fecha_desde", valor("filtroDesde") || "2000-01-01");
      url.searchParams.set("fecha_hasta", valor("filtroHasta") || hoyISO());
    }
    return url;
  }

  let cacheRegistros = {};

  async function cargar() {
    tbody.innerHTML = fila(stateBox("cargando", "Cargando…", "Trayendo los eventos."));
    let data;
    try {
      const resp = await authFetch(construirUrl().toString());
      if (!resp) return;
      if (!resp.ok) throw new Error();
      data = await resp.json();
    } catch {
      tbody.innerHTML = fila(stateBox("error", "No se pudieron cargar los logs.", "Revisá la conexión y volvé a intentar.", { accion: "reintentar", texto: "Reintentar" }));
      pager.setTotal(0);
      return;
    }
    const registros = data.resultados || [];
    cacheRegistros = {};
    if (!registros.length) {
      tbody.innerHTML = fila(stateBox("vacio", "Ningún evento coincide con el filtro.", "Probá con otro módulo, resultado, usuario o rango de fechas.", { accion: "limpiar", texto: "Limpiar filtros" }));
    } else {
      // La descripción trae texto cargado por cualquier rol: se escapa
      tbody.innerHTML = registros.map(r => {
        cacheRegistros[r.id] = r;
        const [texto, tono] = RESULTADOS[r.resultado] || [r.resultado || "—", "chip-neutro"];
        const chip = r.resultado ? `<span class="chip ${tono}"><span class="dot"></span>${escHtml(texto)}</span>` : "—";
        return `<tr class="fila-enlace" data-id="${r.id}">
          <td>${fmtFecha(r.fecha)}<span class="dato-secundario">${fmtHora(r.fecha)}</span></td>
          <td>${escHtml(MODULOS[r.modulo] || r.modulo)}</td>
          <td>${escHtml(r.descripcion)}</td>
          <td>${chip}</td>
          <td>${escHtml(r.usuario_nombre || "—")}</td>
        </tr>`;
      }).join("");
    }
    pager.setTotal(data.total || 0);
  }

  // ---- Detalle de un evento ----
  const modal = $("detalleLogModal");
  const cerrarDetalle = () => { modal.style.display = "none"; };
  modal.querySelectorAll("[data-cerrar]").forEach(b => b.addEventListener("click", cerrarDetalle));
  modal.addEventListener("click", e => { if (e.target === modal) cerrarDetalle(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && modal.style.display === "flex") cerrarDetalle(); });

  const texto = v => v === null || v === undefined || v === "" ? "—"
    : typeof v === "object" ? JSON.stringify(v) : String(v);

  function verDetalle(r) {
    const filas = [
      ["Fecha", `${fmtFecha(r.fecha)} ${fmtHora(r.fecha)}`],
      ["Módulo", MODULOS[r.modulo] || r.modulo],
      ["Evento", r.tipo_evento],
      ["Resultado", (RESULTADOS[r.resultado] || [r.resultado])[0]],
      ["Usuario", r.usuario_nombre],
      ["Referencia", r.referencia_id],
    ];
    // El detalle es un objeto con datos del evento (cantidades, motivos, etc.)
    const detalle = r.detalle && typeof r.detalle === "object" ? Object.entries(r.detalle) : [["Detalle", r.detalle]];
    $("detalleLogBody").innerHTML = [...filas, ...detalle]
      .map(([k, v]) => `<div><dt>${escHtml(k.replace(/_/g, " "))}</dt><dd>${escHtml(texto(v))}</dd></div>`).join("");
    modal.style.display = "flex";
  }

  function limpiarFiltros() {
    FILTROS.forEach(id => { $(id).value = ""; });
    pager.irA(1);
    cargar();
  }

  tbody.addEventListener("click", e => {
    const b = e.target.closest("[data-accion]");
    if (b) {
      if (b.dataset.accion === "reintentar") cargar();
      if (b.dataset.accion === "limpiar") limpiarFiltros();
      return;
    }
    const tr = e.target.closest("tr[data-id]");
    if (tr && cacheRegistros[tr.dataset.id]) verDetalle(cacheRegistros[tr.dataset.id]);
  });
  $("btnLimpiar").addEventListener("click", limpiarFiltros);
  FILTROS.forEach(id => $(id).addEventListener("change", () => { pager.irA(1); cargar(); }));

  cargarUsuarios();
  cargar();
})();
