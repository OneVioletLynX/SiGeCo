// Listado de cobros: pagina, filtra y ordena en el servidor. También avisa
// si hay meses del año sin cuotas generadas y administra los métodos de pago.
document.addEventListener("DOMContentLoaded", () => {
  if (!getToken()) { logout(); return; }

  const API = window.API_BASE;
  const $ = id => document.getElementById(id);
  const esc = escHtml;
  const tbody = document.querySelector("#tablaCobros tbody");
  const COLUMNAS = 9;
  const esAdmin = localStorage.getItem("sigeco_rol") === "ADMIN";

  const FILTROS_VACIOS = { search: "", metodo: "", carrera: "", cobrador: "", fecha_desde: "", fecha_hasta: "", incluir_anulados: "" };
  const filtros = { ...FILTROS_VACIOS };
  let ordering = "";
  let pagos = [];

  const recibo = n => (n ? String(n).padStart(8, "0") : "—");
  const metodoTexto = d => (!d || /no especificado/i.test(d) ? "—" : d);
  async function leerJSON(resp) { try { return await resp.json(); } catch { return {}; } }
  function mostrarError(el, msg) { el.textContent = msg || ""; el.hidden = !msg; }

  // ===========================
  // MODALES
  // ===========================
  document.querySelectorAll("[data-cerrar]").forEach(btn => {
    btn.addEventListener("click", () => { $(btn.dataset.cerrar).style.display = "none"; });
  });
  document.querySelectorAll(".modal").forEach(modal => {
    modal.addEventListener("mousedown", e => { if (e.target === modal) modal.style.display = "none"; });
  });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || !$("confirmModal").classList.contains("hidden")) return;
    document.querySelectorAll(".modal").forEach(m => { m.style.display = "none"; });
    cerrarMenu();
  });

  // ===========================
  // PAGINADOR + ORDEN (en el servidor)
  // ===========================
  const pager = crearPaginador($("paginador"), {
    porPagina: 20, etiqueta: "cobros", claveStorage: "cobros", onChange: () => cargarCobros(),
  });
  habilitarOrden($("tablaCobros"), {
    onOrden: (campo, asc) => {
      ordering = (asc ? "" : "-") + campo;
      pager.irA(1);
      cargarCobros();
    },
  });

  function construirParams() {
    const p = new URLSearchParams();
    Object.entries(filtros).forEach(([k, v]) => { if (v) p.set(k, v); });
    if (ordering) p.set("ordering", ordering);
    return p;
  }

  // ===========================
  // FILTROS
  // ===========================
  async function cargarFiltros() {
    const [rMetodos, rCarreras, rCobradores] = await Promise.all([
      authFetch(`${API}/ctacte/metodos-pagos/?todos=1`),
      authFetch(`${API}/api/carreras/`),
      authFetch(`${API}/ctacte/cobradores/`),
    ]);
    if (rMetodos && rMetodos.ok) {
      const sel = $("filtroMetodo");
      sel.length = 1;
      (await rMetodos.json()).forEach(m => sel.add(new Option(m.descripcion + (m.activo ? "" : " (dado de baja)"), m.id_metodo_pago)));
      sel.value = filtros.metodo;
    }
    if (rCarreras && rCarreras.ok) {
      const sel = $("filtroCarrera");
      sel.length = 1;
      (await rCarreras.json()).forEach(c => {
        const baja = c.id_estado && c.id_estado !== 1;
        sel.add(new Option(c.descripcion + (baja ? " (dada de baja)" : ""), c.id_carrera));
      });
    }
    if (rCobradores && rCobradores.ok) {
      const sel = $("filtroCobrador");
      sel.length = 1;
      (await rCobradores.json()).forEach(n => sel.add(new Option(n, n)));
    }
  }

  // ===========================
  // CARGAR COBROS
  // ===========================
  function filaEstado(html) { tbody.innerHTML = `<tr><td colspan="${COLUMNAS}">${html}</td></tr>`; }

  async function cargarCobros() {
    filaEstado(stateBox("cargando", "Cargando…", "Trayendo los cobros."));
    const p = construirParams();
    p.set("limit", pager.porPagina);
    p.set("offset", pager.offset);

    const resp = await authFetch(`${API}/ctacte/pagos/?${p}`);
    if (!resp) return;
    if (!resp.ok) {
      $("resumenCobros").textContent = "";
      filaEstado(stateBox("error", "No se pudieron cargar los cobros", "El servidor no respondió bien.", { accion: "reintentar", texto: "Reintentar" }));
      return;
    }
    const data = await resp.json();
    pager.setTotal(data.total || 0);
    $("resumenCobros").innerHTML = data.total
      ? `<strong>${Number(data.total).toLocaleString("es-AR")}</strong> ${data.total === 1 ? "cobro" : "cobros"} · total recaudado <strong>${fmtImporte(data.importe_total)}</strong>${filtros.incluir_anulados ? " (sin contar los anulados)" : ""}`
      : "";
    pagos = data.resultados || [];
    renderTabla();
  }

  function hayFiltros() { return Object.values(filtros).some(Boolean); }

  function renderTabla() {
    if (!pagos.length) {
      filaEstado(hayFiltros()
        ? stateBox("vacio", "Ningún cobro coincide con el filtro", "Probá con otra búsqueda o sacá algún filtro.", { accion: "limpiar", texto: "Limpiar filtros" })
        : stateBox("vacio", "Todavía no hay cobros", "Cuando registres el primero va a aparecer acá."));
      return;
    }
    tbody.innerHTML = pagos.map(pago => {
      const cuotas = (pago.detalles || []).filter(d => d.concepto_nombre !== "Recargo");
      const tieneRecargo = (pago.detalles || []).some(d => d.concepto_nombre === "Recargo");
      const texto = cuotas.map(d => `${d.mes_nombre} ${d.anio_pago}`).join(", ");
      const cuotasCell = cuotas.length > 2
        ? `<span title="${esc(texto)}">${cuotas.length} cuotas</span><span class="dato-secundario">${esc(cuotas[0].mes_nombre)} ${cuotas[0].anio_pago} a ${esc(cuotas[cuotas.length - 1].mes_nombre)} ${cuotas[cuotas.length - 1].anio_pago}</span>`
        : (esc(texto) || "—");
      const notas = [
        tieneRecargo ? "Con recargo" : "",
        Number(pago.recargo_no_cobrado) > 0 ? `Recargo no cobrado: ${fmtImporte(pago.recargo_no_cobrado)}` : "",
      ].filter(Boolean).join(" · ");
      const anulado = pago.anulado
        ? ` <span class="chip chip-error" title="${esc(pago.motivo_anulacion || "")}"><span class="dot"></span>Anulado</span>`
        : "";
      return `
        <tr class="fila-enlace${pago.anulado ? " fila-apagada" : ""}" data-id="${pago.id_pago}">
          <td>${recibo(pago.nro_recibo)}</td>
          <td>${fmtFecha(pago.fecha_pago)}<span class="dato-secundario">${fmtHora(pago.fecha_registro || pago.fecha_pago)}</span></td>
          <td>${esc(pago.alumno_nombre || "—")}${anulado}${pago.alumno_dni ? `<span class="dato-secundario">DNI ${esc(pago.alumno_dni)}</span>` : ""}</td>
          <td>${esc(pago.carrera_nombre || "—")}</td>
          <td>${cuotasCell}${notas ? `<span class="dato-secundario">${esc(notas)}</span>` : ""}</td>
          <td>${esc(metodoTexto(pago.metodo))}${pago.nro_comprobante ? `<span class="dato-secundario">N.º ${esc(pago.nro_comprobante)}</span>` : ""}</td>
          <td>${esc(pago.registrado_por || "—")}</td>
          <td class="num"><strong class="tachado">${fmtImporte(pago.importe_total)}</strong></td>
          <td class="acciones-fila">
            <button type="button" class="icon-btn btn-menu-cobro" data-id="${pago.id_pago}" title="Acciones" aria-label="Acciones del cobro">
              <span class="material-icons">more_vert</span>
            </button>
          </td>
        </tr>`;
    }).join("");
  }

  // ===========================
  // FILA Y MENÚ DE ACCIONES
  // ===========================
  const menu = $("menuCobro");
  let pagoMenu = null;
  function cerrarMenu() { menu.classList.add("hidden"); }

  tbody.addEventListener("click", e => {
    const accion = e.target.closest("[data-accion]");
    if (accion) {
      if (accion.dataset.accion === "reintentar") cargarCobros();
      if (accion.dataset.accion === "limpiar") limpiarFiltros();
      return;
    }
    const btn = e.target.closest(".btn-menu-cobro");
    if (btn) {
      e.stopPropagation();
      const mismo = pagoMenu && String(pagoMenu.id_pago) === btn.dataset.id && !menu.classList.contains("hidden");
      cerrarMenu();
      if (mismo) return;
      pagoMenu = pagos.find(p => String(p.id_pago) === btn.dataset.id);
      // Se mide después de mostrarlo (con display:none el ancho da 0)
      menu.classList.remove("hidden");
      const rect = btn.getBoundingClientRect();
      let top = rect.bottom + 4;
      if (top + menu.offsetHeight > window.innerHeight - 8) top = rect.top - menu.offsetHeight - 4;
      menu.style.left = `${Math.max(8, rect.right - menu.offsetWidth)}px`;
      menu.style.top = `${top}px`;
      return;
    }
    const fila = e.target.closest("tr[data-id]");
    if (!fila) return;
    const pago = pagos.find(p => String(p.id_pago) === fila.dataset.id);
    if (pago && pago.id_alumno) window.location.href = `/cobros/cobros/?alumno=${pago.id_alumno}`;
  });
  document.addEventListener("click", e => { if (!e.target.closest("#menuCobro")) cerrarMenu(); });
  window.addEventListener("scroll", cerrarMenu, true);
  menu.addEventListener("click", e => {
    const item = e.target.closest("button[data-accion]");
    if (!item || !pagoMenu) return;
    cerrarMenu();
    if (item.dataset.accion === "comprobante") window.open(`/cobros/comprobante/${pagoMenu.id_pago}/`, "_blank");
    if (item.dataset.accion === "cuenta") window.location.href = `/cobros/cobros/?alumno=${pagoMenu.id_alumno}`;
    if (item.dataset.accion === "ficha") window.location.href = `/alumnos/${pagoMenu.id_alumno}/`;
  });

  // ===========================
  // EVENTOS DE FILTROS (se aplican al cambiarlos)
  // ===========================
  function aplicarFiltros() { pager.irA(1); cargarCobros(); }

  function limpiarFiltros() {
    Object.assign(filtros, FILTROS_VACIOS);
    ["buscadorCobro", "filtroMetodo", "filtroCarrera", "filtroCobrador", "filtroDesde", "filtroHasta"].forEach(id => { $(id).value = ""; });
    $("incluirAnulados").checked = false;
    aplicarFiltros();
  }
  $("btnLimpiar").addEventListener("click", limpiarFiltros);

  let timer;
  $("buscadorCobro").addEventListener("input", e => {
    clearTimeout(timer);
    timer = setTimeout(() => { filtros.search = e.target.value.trim(); aplicarFiltros(); }, 350);
  });
  $("filtroMetodo").addEventListener("change", e => { filtros.metodo = e.target.value; aplicarFiltros(); });
  $("filtroCarrera").addEventListener("change", e => { filtros.carrera = e.target.value; aplicarFiltros(); });
  $("filtroCobrador").addEventListener("change", e => { filtros.cobrador = e.target.value; aplicarFiltros(); });
  $("incluirAnulados").addEventListener("change", e => { filtros.incluir_anulados = e.target.checked ? "1" : ""; aplicarFiltros(); });
  ["filtroDesde", "filtroHasta"].forEach(id => {
    $(id).addEventListener("change", () => {
      const desde = $("filtroDesde").value;
      const hasta = $("filtroHasta").value;
      if (desde && hasta && desde > hasta) { showAlert("Revisá las fechas. «Desde» no puede ser posterior a «Hasta».", "warning"); return; }
      filtros.fecha_desde = desde;
      filtros.fecha_hasta = hasta;
      aplicarFiltros();
    });
  });

  // ===========================
  // EXPORTAR (todos los cobros filtrados; el archivo se abre con Excel)
  // ===========================
  $("btnExportarCsv").addEventListener("click", async () => {
    const liberar = botonOcupado($("btnExportarCsv"), "Generando…");
    try {
      const p = construirParams();
      p.set("formato", "csv");
      const resp = await authFetch(`${API}/ctacte/pagos/?${p}`);
      if (!resp || !resp.ok) { showAlert("No se pudo generar el archivo.", "error"); return; }
      const blob = await resp.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `cobros_${hoyISO()}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(a.href);
    } finally {
      liberar();
    }
  });

  // ===========================
  // CUOTAS DEL AÑO: meses sin generar y estado de la tarea automática
  // ===========================
  let estadoCuotas = null;

  async function cargarEstadoCuotas() {
    const resp = await authFetch(`${API}/ctacte/estado-cuotas/`);
    if (!resp || !resp.ok) return;
    estadoCuotas = await resp.json();
    const faltan = estadoCuotas.faltantes || [];
    const partes = [];
    if (faltan.length) {
      partes.push(`Atención. ${faltan.length === 1 ? "Hay un mes" : `Hay ${faltan.length} meses`} de ${estadoCuotas.anio} sin cuotas generadas: ${faltan.map(m => m.descripcion).join(", ")}.`);
    }
    if (estadoCuotas.ultima_ok === false) {
      partes.push(`La generación automática de cuotas falló (${estadoCuotas.ultima_ejecucion}).`);
    } else if (estadoCuotas.tarea_atrasada) {
      partes.push(`La generación automática de cuotas no corre desde el ${estadoCuotas.ultima_ejecucion}.`);
    }
    $("avisoCuotasTexto").textContent = partes.join(" ");
    $("avisoCuotas").hidden = !partes.length;
    if ($("modalCuotas").style.display === "flex") renderMeses();
  }

  function renderMeses() {
    $("modalCuotasTitulo").textContent = `Cuotas de ${estadoCuotas.anio}`;
    $("modalCuotasAyuda").textContent = estadoCuotas.ultima_ejecucion
      ? `Las cuotas del mes se generan solas una vez por día. Última vez: ${estadoCuotas.ultima_ejecucion}. Un mes en el que el sistema estuvo apagado se genera desde acá.`
      : "Las cuotas del mes se generan solas una vez por día. Un mes en el que el sistema estuvo apagado se genera desde acá.";
    $("listaMeses").innerHTML = estadoCuotas.meses.map(m => `
      <li>
        <span>${esc(m.descripcion)} ${estadoCuotas.anio}</span>
        <span class="acciones">
          ${m.cuotas
            ? `<span class="chip chip-ok"><span class="dot"></span>${m.cuotas} ${m.cuotas === 1 ? "cuota" : "cuotas"}</span>`
            : `<span class="chip chip-error"><span class="dot"></span>Sin generar</span>`}
          <button type="button" class="btn btn-secondary btn-sm" data-mes="${m.mes}" data-nombre="${esc(m.descripcion)}">
            ${m.cuotas ? "Completar" : "Generar"}
          </button>
        </span>
      </li>`).join("");
  }

  $("btnRevisarCuotas").addEventListener("click", () => {
    if (!estadoCuotas) return;
    renderMeses();
    $("modalCuotas").style.display = "flex";
  });

  $("listaMeses").addEventListener("click", async e => {
    const btn = e.target.closest("button[data-mes]");
    if (!btn) return;
    const nombre = `${btn.dataset.nombre} ${estadoCuotas.anio}`;
    const ok = await showConfirm(
      `Se va a generar la cuota de ${nombre} para cada alumno con una cursada activa que todavía no la tenga.\n\n`
      + "Si el mes ya venció, esos alumnos pasan a figurar con deuda vencida. Las cuotas ya generadas no se tocan.",
      `Generar cuotas de ${nombre}`, { aceptar: `Generar cuotas de ${btn.dataset.nombre}`, peligro: false });
    if (!ok) return;
    const liberar = botonOcupado(btn, "Generando…");
    try {
      const resp = await authFetch(`${API}/ctacte/generar-cuotas/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ anio: estadoCuotas.anio, mes: parseInt(btn.dataset.mes, 10) }),
      });
      if (!resp) return;
      const data = await leerJSON(resp);
      if (!resp.ok || data.warning) { showAlert(data.error || data.warning || "No se pudieron generar las cuotas.", "error"); return; }
      showAlert(data.generadas
        ? `Listo. Se ${data.generadas === 1 ? "generó 1 cuota" : `generaron ${data.generadas} cuotas`} de ${nombre}.`
        : `Listo. ${nombre} ya tenía todas sus cuotas.`, "success");
      await cargarEstadoCuotas();
    } finally {
      liberar();
    }
  });

  // ===========================
  // MÉTODOS DE PAGO (solo administradores)
  // ===========================
  async function cargarMetodos() {
    const resp = await authFetch(`${API}/ctacte/metodos-pagos/?todos=1`);
    if (!resp || !resp.ok) { mostrarError($("metodosError"), "No se pudieron traer los métodos de pago."); return; }
    const metodos = await resp.json();
    $("listaMetodos").innerHTML = metodos.map(m => `
      <li>
        <span>${esc(m.descripcion)}</span>
        <span class="acciones">
          <span class="chip ${m.activo ? "chip-ok" : "chip-neutro"}"><span class="dot"></span>${m.activo ? "Activo" : "Dado de baja"}</span>
          <button type="button" class="btn ${m.activo ? "btn-danger-soft" : "btn-secondary"} btn-sm" data-id="${m.id_metodo_pago}" data-activo="${m.activo ? "1" : ""}" data-nombre="${esc(m.descripcion)}">
            ${m.activo ? "Dar de baja" : "Dar de alta"}
          </button>
        </span>
      </li>`).join("");
  }

  if (esAdmin) {
    $("btnMetodos").classList.remove("oculto");
    $("btnMetodos").addEventListener("click", () => {
      mostrarError($("metodosError"), "");
      $("nuevoMetodo").value = "";
      $("modalMetodos").style.display = "flex";
      cargarMetodos();
    });

    $("listaMetodos").addEventListener("click", async e => {
      const btn = e.target.closest("button[data-id]");
      if (!btn) return;
      const activar = !btn.dataset.activo;
      if (!activar) {
        const ok = await showConfirm(
          `«${btn.dataset.nombre}» deja de ofrecerse al registrar un cobro. Los pagos ya hechos con ese método no cambian y se puede volver a dar de alta.`,
          "Dar de baja el método de pago", { aceptar: `Dar de baja ${btn.dataset.nombre}` });
        if (!ok) return;
      }
      mostrarError($("metodosError"), "");
      const resp = await authFetch(`${API}/ctacte/metodos-pagos/${btn.dataset.id}/`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: activar }),
      });
      if (!resp) return;
      const data = await leerJSON(resp);
      if (!resp.ok) { mostrarError($("metodosError"), data.error || "No se pudo cambiar el método."); return; }
      await cargarMetodos();
      cargarFiltros();
    });

    $("formMetodo").addEventListener("submit", async e => {
      e.preventDefault();
      mostrarError($("metodosError"), "");
      const descripcion = $("nuevoMetodo").value.trim();
      if (descripcion.length < 3) { mostrarError($("metodosError"), "Escribí el nombre del método (al menos 3 letras)."); $("nuevoMetodo").focus(); return; }
      const liberar = botonOcupado($("btnAgregarMetodo"), "Agregando…");
      try {
        const resp = await authFetch(`${API}/ctacte/metodos-pagos/`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ descripcion }),
        });
        if (!resp) return;
        const data = await leerJSON(resp);
        if (!resp.ok) { mostrarError($("metodosError"), data.error || "No se pudo agregar el método."); return; }
        $("nuevoMetodo").value = "";
        showAlert(`Listo. Se agregó el método «${data.descripcion}».`, "success");
        await cargarMetodos();
        cargarFiltros();
      } finally {
        liberar();
      }
    });
  }

  cargarFiltros();
  cargarCobros();
  cargarEstadoCuotas();
});
