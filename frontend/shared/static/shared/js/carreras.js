// Auth global desde auth.js (cargado en base.html)

document.addEventListener("DOMContentLoaded", () => {

  if (!getToken()) { logout(); return; }

  const API     = window.API_BASE + "/api";
  const modalCarrera = document.getElementById("modalCarrera");
  const form    = document.getElementById("formCarrera");
  const title   = document.getElementById("formCarreraTitle");
  const tabla   = document.getElementById("tabla-carreras");

  let isSubmitting     = false;
  let todasLasCarreras = [];

  // ===========================
  // COLOR PICKER
  // ===========================
  const colorPicker      = document.getElementById("colorPicker");
  const hiddenColorInput = document.getElementById("colorCarrera");
  const chipPreview      = document.querySelector(".chip-demo");
  const nombreInput      = document.getElementById("descripcion");
  const colorCustomRow    = document.getElementById("colorCustomRow");
  const colorCustomPicker = document.getElementById("colorCustomPicker");
  const colorCustomHex    = document.getElementById("colorCustomHex");

  // Paleta rediseñada 2026-08-31: antes eran 10 tonos oscuros/apagados sin
  // variedad de matiz (todo entre azul marino, verde botella y bordó). Ahora
  // cubre toda la rueda de color en un tono medio-oscuro (buen contraste con
  // texto blanco en los chips de Cobros/tabla) — ver sigeco.md.
  const COLORES_CARRERA = [
    "#2563EB", "#4F46E5", "#7C3AED", "#DB2777",
    "#DC2626", "#EA580C", "#D97706", "#65A30D",
    "#16A34A", "#0D9488", "#0891B2", "#475569",
  ];
  const HEX_VALIDO = /^#[0-9A-Fa-f]{6}$/;

  let colorSeleccionado = COLORES_CARRERA[0];
  // Estado explícito de "modo personalizado" — no se infiere de si
  // colorSeleccionado está en la paleta, porque al hacer click en el swatch
  // "+" el color de partida (el último seleccionado) suele SER uno de la
  // paleta, y eso hacía que el swatch personalizado nunca quedara marcado.
  let modoCustom = !COLORES_CARRERA.includes(colorSeleccionado);

  function renderColorPicker() {
    if (!colorPicker) return;
    colorPicker.innerHTML = "";

    COLORES_CARRERA.forEach(color => {
      const div = document.createElement("div");
      div.classList.add("color-option");
      div.style.backgroundColor = color;
      div.dataset.color = color;
      div.title = color;
      div.innerHTML = `<span class="material-icons" aria-hidden="true">check</span>`;
      const elegido = !modoCustom && color === colorSeleccionado;
      if (elegido) div.classList.add("selected");
      // Elegible con teclado (NUC-46): Tab llega a cada muestra
      div.tabIndex = 0;
      div.setAttribute("role", "radio");
      div.setAttribute("aria-checked", elegido ? "true" : "false");
      div.setAttribute("aria-label", `Color ${color}`);
      div.addEventListener("click", () => seleccionarColor(color, false));
      colorPicker.appendChild(div);
    });

    // Swatch "Personalizado" — abre el selector nativo + campo hex para
    // cualquier color fuera de la paleta curada.
    const custom = document.createElement("div");
    custom.classList.add("color-option", "color-custom-swatch");
    custom.title = "Color personalizado";
    custom.tabIndex = 0;
    custom.setAttribute("role", "radio");
    custom.setAttribute("aria-checked", modoCustom ? "true" : "false");
    custom.setAttribute("aria-label", "Otro color: escribirlo o elegirlo");
    if (modoCustom) {
      custom.classList.add("selected");
      custom.style.backgroundColor = colorSeleccionado;
      custom.innerHTML = `<span class="material-icons">check</span>`;
    } else {
      custom.innerHTML = `<span class="material-icons">add</span>`;
    }
    custom.addEventListener("click", () => {
      colorCustomPicker.value = colorSeleccionado;
      colorCustomHex.value = colorSeleccionado;
      colorCustomRow.classList.remove("hidden");
      colorCustomHex.focus();
      seleccionarColor(colorSeleccionado, true);
    });
    colorPicker.appendChild(custom);

    colorCustomRow.classList.toggle("hidden", !modoCustom);
    if (modoCustom) {
      colorCustomPicker.value = colorSeleccionado;
      colorCustomHex.value = colorSeleccionado;
    }
  }

  // Enter o Espacio sobre una muestra la elige como el clic. Como elegir
  // vuelve a dibujar las muestras, el foco se devuelve a la elegida (en la
  // personalizada lo toma el campo del código, que es donde se sigue).
  colorPicker?.setAttribute("role", "radiogroup");
  colorPicker?.setAttribute("aria-label", "Color de la carrera");
  colorPicker?.addEventListener("keydown", e => {
    const op = e.target.closest(".color-option");
    if (!op || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    const color = op.dataset.color;
    op.click();
    if (color) colorPicker.querySelector(`.color-option[data-color="${color}"]`)?.focus();
  });

  function seleccionarColor(color, esCustom) {
    colorSeleccionado = color;
    modoCustom = esCustom;
    if (hiddenColorInput) hiddenColorInput.value = color;
    renderColorPicker();
    actualizarPreview();
  }

  colorCustomPicker?.addEventListener("input", e => {
    colorCustomHex.value = e.target.value;
    seleccionarColor(e.target.value, true);
  });

  colorCustomHex?.addEventListener("input", e => {
    const val = e.target.value.trim();
    if (HEX_VALIDO.test(val)) {
      colorCustomPicker.value = val;
      colorSeleccionado = val;
      modoCustom = true;
      if (hiddenColorInput) hiddenColorInput.value = val;
      actualizarPreview();
      // No se llama a renderColorPicker() acá para no perder el foco del
      // input mientras se tipea — el swatch "Personalizado" se repinta
      // recién al perder el foco.
    }
  });
  colorCustomHex?.addEventListener("blur", () => renderColorPicker());

  function actualizarPreview() {
    const chip = document.querySelector(".chip-demo");
    if (!chip) return;
    // Chip de carrera (design.md §7): gris, con el punto del color de la carrera
    chip.innerHTML = `
      <span class="dot" style="background:${colorSeleccionado}"></span>
      ${esc(nombreInput?.value || "Nombre")}
    `;
  }

  // No ejecutar en carga — sólo al abrir el form
  nombreInput?.addEventListener("input", actualizarPreview);

  // ===========================
  // VALIDACIÓN
  // ===========================
  function setError(inputId, message) {
    const el = document.getElementById(inputId);
    if (el) { el.classList.add("has-error"); el.closest(".field")?.classList.add("has-error"); }
    const err = document.getElementById("error-" + inputId);
    if (err) err.textContent = message;
  }

  function clearError(inputId) {
    const el = document.getElementById(inputId);
    if (el) { el.classList.remove("has-error"); el.closest(".field")?.classList.remove("has-error"); }
    const err = document.getElementById("error-" + inputId);
    if (err) err.textContent = "";
  }

  function clearAllErrors() {
    ["descripcion", "inscripcion", "cuota", "recargo"].forEach(clearError);   // ERR-015: el del recargo quedaba pegado
  }

  // Blur validation
  nombreInput.addEventListener("blur", () => {
    const v = nombreInput.value.trim();
    if (!v) setError("descripcion", "Escribí el nombre de la carrera.");
    else if (v.length < 3) setError("descripcion", "El nombre tiene que tener al menos 3 letras.");
    else clearError("descripcion");
  });

  document.getElementById("inscripcion")?.addEventListener("blur", e => {
    const v = parseFloat(e.target.value);
    if (!e.target.value || isNaN(v) || v <= 0) setError("inscripcion", "Cargá un importe mayor a $ 0.");
    else clearError("inscripcion");
  });

  document.getElementById("cuota")?.addEventListener("blur", e => {
    const v = parseFloat(e.target.value);
    if (!e.target.value || isNaN(v) || v <= 0) setError("cuota", "Cargá un importe mayor a $ 0.");
    else clearError("cuota");
  });

  // ===========================
  // FORMATO VISUAL
  // ===========================
  // Chip por tono (design.md §7): Activo verde, el resto gris
  function formatearChipEstado(estado) {
    if (!estado) return "—";
    const tono = { activo: "chip-ok", inactivo: "chip-neutro" }[estado.toLowerCase()] || "chip-neutro";
    return `<span class="chip ${tono}"><span class="dot"></span>${esc(estado)}</span>`;
  }

  // Escapado único de script.js (NUC-26): este escapa también las comillas,
  // que la copia local con textContent dejaba pasar (rompía los atributos).
  function esc(t) { return window.escHtml(t); }

  // CAR-24: el recargo puede ser un monto fijo o un porcentaje de la cuota
  function textoRecargo(valor, tipo) {
    return tipo === "PORCENTAJE" ? `${String(Number(valor)).replace(".", ",")} %` : formatearMoneda(valor);
  }

  function formatearMoneda(valor) {
    if (valor === null || valor === undefined) return "—";
    return fmtImporte(valor);
  }

  // ===========================
  // RENDER TABLA
  // ===========================
  function filaEstado(html) {
    return `<tr><td colspan="6">${html}</td></tr>`;
  }

  function renderTabla(carreras) {
    if (!carreras.length) {
      tabla.innerHTML = filaEstado(stateBox("vacio", "Ninguna carrera coincide con el filtro.",
        "Probá con otro nombre o con otro estado.", { accion: "limpiar", texto: "Limpiar filtros" }));
      return;
    }

    tabla.innerHTML = carreras.map(carrera => {
      const totalAlumnos = carrera.total_alumnos ?? 0;
      const activos = carrera.activos ?? 0;
      const desglose = `${activos} activos · ${carrera.finalizados ?? 0} finalizados · ${carrera.inactivos ?? 0} inactivos`;
      // Sin cuota o inscripción no se le puede cobrar a sus alumnos
      const avisoPrecios = carrera.sin_precios
        ? ` <span class="chip chip-aviso" title="Falta cargar la cuota o la inscripción: no se les puede cobrar a sus alumnos. Editala para cargarlos."><span class="dot"></span>Sin precios</span>`
        : "";
      // Color propio de la carrera (CAR-33); el servidor solo acepta #RRGGBB (CAR-13)
      const color = /^#[0-9a-fA-F]{6}$/.test(carrera.color || "") ? carrera.color : "transparent";
      const recargo = Number(carrera.recargo_vigente) > 0
        ? `<span class="dato-secundario" title="Recargo por cuota vencida">+ ${textoRecargo(carrera.recargo_vigente, carrera.recargo_tipo)} de recargo</span>` : "";
      return `<tr>
        <td data-sort-value="${esc(carrera.descripcion)}"><span class="dot-carrera" style="background:${color}"></span>${esc(carrera.descripcion)}${avisoPrecios}</td>
        <td>${formatearChipEstado(carrera.estado_actual)}</td>
        <td class="num" data-sort-value="${carrera.cuota_vigente ?? ""}">${formatearMoneda(carrera.cuota_vigente)}${recargo}</td>
        <td class="num" data-sort-value="${carrera.inscripcion_vigente ?? ""}">${formatearMoneda(carrera.inscripcion_vigente)}</td>
        <td class="num" data-sort-value="${activos}">
          <a href="/alumnos/alumnos/?carrera=${carrera.id_carrera}" class="link-alumnos-carrera" title="${esc(desglose)}">${activos} activo${activos === 1 ? "" : "s"}</a>
          <span class="dato-secundario">${totalAlumnos} en total</span>
        </td>
        <td class="acciones-fila">
          <button type="button" class="icon-btn btn-menu-carrera" data-id="${carrera.id_carrera}" title="Acciones" aria-label="Acciones de la carrera">
            <span class="material-icons">more_vert</span>
          </button>
        </td>
      </tr>`;
    }).join("");
  }

  // ===========================
  // CARGAR CARRERAS
  // ===========================
  async function cargarCarreras() {
    tabla.innerHTML = filaEstado(stateBox("cargando", "Cargando…", "Trayendo las carreras y sus precios."));

    try {
      const response = await authFetch(`${API}/carreras/`);
      if (!response) return;
      let carreras = await response.json();
      todasLasCarreras = carreras.results || carreras;
      filtrarYRender();
    } catch (error) {
      console.error("Error cargando carreras:", error);
      tabla.innerHTML = filaEstado(stateBox("error", "No se pudieron cargar las carreras.",
        "Revisá la conexión y volvé a intentar.", { accion: "reintentar", texto: "Reintentar" }));
    }
  }

  // ===========================
  // BÚSQUEDA + FILTRO POR ESTADO
  // ===========================
  function filtrarYRender() {
    // Sin distinguir tildes: "psicologia" encuentra "Psicología" (CAR-34)
    const plano  = t => (t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
    const q      = plano(document.getElementById("buscadorCarrera")?.value).trim();
    const estado = document.getElementById("filtroEstadoCarrera")?.value || "all";

    let filtradas = todasLasCarreras;
    if (q) filtradas = filtradas.filter(c => plano(c.descripcion).includes(q));
    if (estado !== "all") filtradas = filtradas.filter(c => (c.estado_actual || "").toLowerCase() === estado.toLowerCase());

    carrerasVisibles = filtradas;
    renderTabla(filtradas);
  }

  // ---- Exportar (CAR-27): lo que muestra la tabla, en CSV para Excel ----
  let carrerasVisibles = [];
  // ";" y coma decimal porque Excel en es-AR los espera así; BOM para los acentos
  const importeCsv = v => (v === null || v === undefined || v === "") ? "" : Number(v).toFixed(2).replace(".", ",");
  document.getElementById("btnExportarCarreras")?.addEventListener("click", () => {
    if (!carrerasVisibles.length) {
      showAlert("No hay carreras para exportar con estos filtros.", "warning");
      return;
    }
    const filas = [["Carrera", "Estado", "Cuota", "Inscripción", "Recargo", "Activos", "Finalizados", "Inactivos", "Total de alumnos"]]
      .concat(carrerasVisibles.map(c => [
        c.descripcion, c.estado_actual || "", importeCsv(c.cuota_vigente), importeCsv(c.inscripcion_vigente),
        c.recargo_tipo === "PORCENTAJE" ? textoRecargo(c.recargo_vigente, c.recargo_tipo) : importeCsv(c.recargo_vigente), c.activos ?? 0, c.finalizados ?? 0, c.inactivos ?? 0, c.total_alumnos ?? 0,
      ]));
    const texto = filas.map(f => f.map(v => `"${String(v).replace(/"/g, '""')}"`).join(";")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff" + texto], { type: "text/csv;charset=utf-8;" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `carreras_${hoyISO()}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  document.getElementById("buscadorCarrera")?.addEventListener("input", filtrarYRender);
  document.getElementById("filtroEstadoCarrera")?.addEventListener("change", filtrarYRender);

  function limpiarFiltros() {
    document.getElementById("buscadorCarrera").value = "";
    document.getElementById("filtroEstadoCarrera").value = "all";
    filtrarYRender();
  }
  document.getElementById("btnLimpiarFiltros")?.addEventListener("click", limpiarFiltros);

  // ===========================
  // MENÚ DE ACCIONES: uno solo, junto al botón de la fila (design.md §8)
  // ===========================
  const menu = document.getElementById("menuCarrera");
  let carreraMenu = null;
  function cerrarMenu() { menu.classList.add("hidden"); }

  tabla.addEventListener("click", e => {
    const accion = e.target.closest(".state-box [data-accion]");
    if (accion) {
      if (accion.dataset.accion === "limpiar") limpiarFiltros();
      if (accion.dataset.accion === "reintentar") cargarCarreras();
      return;
    }
    const btn = e.target.closest(".btn-menu-carrera");
    if (!btn) return;
    e.stopPropagation();
    const mismo = carreraMenu && String(carreraMenu.id_carrera) === btn.dataset.id && !menu.classList.contains("hidden");
    cerrarMenu();
    if (mismo) return;
    carreraMenu = todasLasCarreras.find(c => String(c.id_carrera) === btn.dataset.id);
    if (!carreraMenu) return;

    const esActivo = (carreraMenu.estado_actual || "").toLowerCase() === "activo";
    const itemEstado = document.getElementById("menuCarreraEstado");
    itemEstado.innerHTML = esActivo
      ? `<span class="material-icons">block</span> Dar de baja`
      : `<span class="material-icons">check_circle</span> Reactivar`;
    itemEstado.classList.toggle("peligro", esActivo);
    // Eliminar solo si nunca tuvo alumnos (el servidor además lo controla)
    document.getElementById("menuCarreraEliminar").style.display = (carreraMenu.total_alumnos ?? 0) === 0 ? "" : "none";

    // Se mide después de mostrarlo (con display:none el ancho da 0)
    menu.classList.remove("hidden");
    const rect = btn.getBoundingClientRect();
    let top = rect.bottom + 4;
    if (top + menu.offsetHeight > window.innerHeight - 8) top = rect.top - menu.offsetHeight - 4;
    menu.style.left = `${Math.max(8, rect.right - menu.offsetWidth)}px`;
    menu.style.top  = `${top}px`;
  });
  document.addEventListener("click", e => { if (!e.target.closest("#menuCarrera")) cerrarMenu(); });
  window.addEventListener("scroll", cerrarMenu, true);

  menu.addEventListener("click", e => {
    const item = e.target.closest("button[data-accion]");
    if (!item || !carreraMenu) return;
    cerrarMenu();
    const c = carreraMenu;
    if (item.dataset.accion === "editar")    abrirFormEditar(c.id_carrera);
    if (item.dataset.accion === "historial") abrirHistorial(c.id_carrera, c.descripcion);
    if (item.dataset.accion === "estado")    cambiarEstado(c);
    if (item.dataset.accion === "eliminar")  eliminarCarrera(c);
  });

  // ---- Dar de baja / reactivar ----
  let _bajaCarreraId = null;
  const modalBaja        = document.getElementById("modalBajaCarrera");
  const checkInactivar   = document.getElementById("checkInactivarAlumnos");
  const btnConfirmarBaja = document.getElementById("btnConfirmarBaja");

  function cerrarModalBaja() {
    modalBaja.style.display = "none";
    checkInactivar.checked = false;
    _bajaCarreraId = null;
  }
  document.getElementById("btnCerrarBaja")?.addEventListener("click", cerrarModalBaja);
  document.getElementById("btnCancelarBaja")?.addEventListener("click", cerrarModalBaja);
  modalBaja?.addEventListener("click", e => { if (e.target === modalBaja) cerrarModalBaja(); });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && modalBaja.style.display === "flex") cerrarModalBaja();
  });

  function cambiarEstado(c) {
    const esActivo = (c.estado_actual || "").toLowerCase() === "activo";
    if (esActivo) {
      _bajaCarreraId = c.id_carrera;
      const activos = c.activos ?? 0;
      document.getElementById("bajaCarreraNombre").textContent = c.descripcion;
      document.getElementById("bajaCarreraActivos").textContent =
        activos === 1 ? "1 alumno activo" : `${activos} alumnos activos`;
      const aviso = document.getElementById("bajaCarreraAviso");
      aviso.textContent = activos
        ? `Tiene ${activos} alumno${activos === 1 ? "" : "s"} activo${activos === 1 ? "" : "s"} cursándola.`
        : "No tiene alumnos activos.";
      aviso.className = "aviso " + (activos ? "aviso-aviso" : "aviso-info");
      checkInactivar.disabled = !activos;
      modalBaja.style.display = "flex";
      return;
    }
    abrirReactivar(c);
  }

  // CAR-26: al reactivar, se eligen los alumnos inactivos que vuelven a activos
  const modalReactivar = document.getElementById("modalReactivar");
  let _reactivarId = null;
  async function abrirReactivar(c) {
    _reactivarId = c.id_carrera;
    document.getElementById("reactivarTitulo").textContent = `Reactivar ${c.descripcion}`;
    const lista = document.getElementById("reactivarLista");
    lista.innerHTML = stateBox("cargando", "Buscando alumnos inactivos…");
    modalReactivar.style.display = "flex";
    try {
      const resp = await authFetch(`${API}/carreras/${c.id_carrera}/?inactivos=1`);
      if (!resp || !resp.ok) throw new Error();
      const alumnos = (await resp.json()).alumnos_inactivos || [];
      lista.innerHTML = alumnos.length ? `
        <label class="check"><input type="checkbox" id="reactivarTodos"> Elegir todos (${alumnos.length})</label>
        <div class="reactivar-scroll">${alumnos.map(a => `
          <label class="check"><input type="checkbox" class="reactivar-alumno" value="${a.id_alumno}">
            ${esc(a.apellido)}, ${esc(a.nombre)} <span class="dato-secundario">DNI ${esc(a.dni ?? "—")} · ingreso ${esc(a.anio_ingreso)}</span></label>`).join("")}
        </div>`
        : stateBox("vacio", "No tiene alumnos inactivos.", "Se reactiva solo la carrera.");
      document.getElementById("reactivarTodos")?.addEventListener("change", e =>
        lista.querySelectorAll(".reactivar-alumno").forEach(x => { x.checked = e.target.checked; }));
    } catch {
      lista.innerHTML = stateBox("error", "No se pudo traer la lista de alumnos.", "Podés reactivar solo la carrera.");
    }
  }
  function cerrarReactivar() { modalReactivar.style.display = "none"; _reactivarId = null; }
  document.getElementById("btnCancelarReactivar")?.addEventListener("click", cerrarReactivar);
  document.getElementById("btnConfirmarReactivar")?.addEventListener("click", async () => {
    if (!_reactivarId) return;
    const ids = Array.from(document.querySelectorAll(".reactivar-alumno:checked")).map(x => parseInt(x.value, 10));
    try {
      const resp = await authFetch(`${API}/carreras/${_reactivarId}/`, {
        method : "PATCH",
        headers: { "Content-Type": "application/json" },
        body   : JSON.stringify({ id_estado: 1, reactivar_alumnos: ids }),
      });
      if (resp && resp.ok) {
        const data = await resp.json();
        showAlert(data.alumnos_reactivados
          ? `Listo. Carrera reactivada con ${plural(data.alumnos_reactivados, "alumno", "alumnos")}: desde ahora se les generan cuotas.`
          : "Listo. Carrera reactivada.", "success");
        cerrarReactivar();
        await cargarCarreras();
      } else {
        showAlert("No se pudo reactivar la carrera.", "error");
      }
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    }
  });

  // ===========================
  // AUMENTO MASIVO (CAR-22): solo Administración y Secretaría
  // ===========================
  const modalAumento = document.getElementById("modalAumento");
  const btnAplicarAumento = document.getElementById("btnAplicarAumento");
  if (["ADMIN", "SECRETARIA"].includes(localStorage.getItem("sigeco_rol"))) {
    document.getElementById("btnAumentoMasivo")?.classList.remove("oculto");
  }
  function datosAumento() {
    return {
      carreras  : Array.from(document.querySelectorAll(".aumento-carrera:checked")).map(x => parseInt(x.value, 10)),
      porcentaje: document.getElementById("aumentoPorcentaje").value,
      redondeo  : parseInt(document.getElementById("aumentoRedondeo").value, 10),
      desde     : document.getElementById("aumentoDesde").value || null,
      conceptos : Array.from(document.querySelectorAll(".aumento-concepto:checked")).map(x => x.value),
    };
  }
  function invalidarPrevia() {
    btnAplicarAumento.disabled = true;
    document.getElementById("aumentoPrevia").innerHTML = "";
  }
  function mostrarErroresAumento(errores) {
    for (const campo of ["carreras", "porcentaje", "desde", "conceptos"]) {
      const span = document.getElementById(`error-aumento-${campo}`);
      if (span) span.textContent = errores[campo] || "";
    }
  }
  const NOMBRE_CONCEPTO = { cuota: "Cuota", inscripcion: "Inscripción", recargo: "Recargo" };
  document.getElementById("btnAumentoMasivo")?.addEventListener("click", () => {
    const activas = todasLasCarreras.filter(c => (c.estado_actual || "").toLowerCase() === "activo");
    document.getElementById("aumentoCarreras").innerHTML = `
      <label class="check"><input type="checkbox" id="aumentoTodas" checked> Todas las activas (${activas.length})</label>
      <div class="reactivar-scroll">${activas.map(c => `
        <label class="check"><input type="checkbox" class="aumento-carrera" value="${c.id_carrera}" checked> ${esc(c.descripcion)}</label>`).join("")}
      </div>`;
    document.getElementById("aumentoTodas").addEventListener("change", e => {
      document.querySelectorAll(".aumento-carrera").forEach(x => { x.checked = e.target.checked; });
      invalidarPrevia();
    });
    document.getElementById("aumentoPorcentaje").value = "";
    document.getElementById("aumentoDesde").value = "";
    mostrarErroresAumento({});
    invalidarPrevia();
    modalAumento.style.display = "flex";
    setTimeout(() => document.getElementById("aumentoPorcentaje").focus(), 50);
  });
  modalAumento?.addEventListener("change", e => { if (e.target.id !== "aumentoTodas") invalidarPrevia(); });
  modalAumento?.addEventListener("input", invalidarPrevia);
  document.getElementById("btnCancelarAumento")?.addEventListener("click", () => { modalAumento.style.display = "none"; });

  async function pedirAumento(confirmar) {
    const resp = await authFetch(`${API}/carreras/aumento/`, {
      method : "POST",
      headers: { "Content-Type": "application/json" },
      body   : JSON.stringify({ ...datosAumento(), confirmar }),
    });
    const data = resp ? await resp.json().catch(() => ({})) : {};
    if (resp && resp.status === 400) { mostrarErroresAumento(data); return null; }
    if (!resp || !resp.ok) { showAlert(data.error || "No se pudo calcular el aumento.", "error"); return null; }
    mostrarErroresAumento({});
    return data;
  }
  document.getElementById("btnPreviaAumento")?.addEventListener("click", async () => {
    try {
      const data = await pedirAumento(false);
      if (!data) return;
      const filas = data.carreras.flatMap(f => Object.entries(f.cambios).map(([c, v], i) => `
        <tr>
          <td>${i === 0 ? esc(f.carrera) : ""}</td>
          <td>${NOMBRE_CONCEPTO[c]}</td>
          <td class="num">${fmtImporte(v.antes)}</td>
          <td class="num"><strong>${fmtImporte(v.despues)}</strong></td>
          <td class="num">${i === 0 ? (f.cuotas_afectadas || "—") : ""}${i === 0 && f.reemplaza_programado ? ' <span class="chip chip-info"><span class="dot"></span>Reemplaza lo programado</span>' : ""}</td>
        </tr>`)).join("");
      document.getElementById("aumentoPrevia").innerHTML = filas ? `
        <p class="fieldset-title">Cómo queda${data.desde ? ` desde el ${fmtFecha(data.desde)}` : ""}</p>
        <table><thead><tr><th>Carrera</th><th>Precio</th><th class="num">Hoy</th><th class="num">Nuevo</th><th class="num">Cuotas sin pagar que cambian</th></tr></thead>
        <tbody>${filas}</tbody></table>`
        : stateBox("vacio", "No hay precios para aumentar.", "Las carreras elegidas no tienen esos precios cargados.");
      btnAplicarAumento.disabled = !filas;
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    }
  });
  btnAplicarAumento?.addEventListener("click", async () => {
    btnAplicarAumento.disabled = true;
    try {
      const data = await pedirAumento(true);
      if (!data) return;
      showAlert(`Listo. ${data.mensaje}`, "success");
      modalAumento.style.display = "none";
      await cargarCarreras();
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    }
  });

  btnConfirmarBaja?.addEventListener("click", async () => {
    if (!_bajaCarreraId) return;
    const idParaBaja       = _bajaCarreraId;   // antes de que cerrarModalBaja lo limpie
    const inactivarAlumnos = checkInactivar.checked;
    const liberar = botonOcupado(btnConfirmarBaja, "Dando de baja…");
    try {
      const resp = await authFetch(`${API}/carreras/${idParaBaja}/`, {
        method:  "PATCH",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ id_estado: 2, inactivar_alumnos: inactivarAlumnos }),
      });
      if (resp && resp.ok) {
        const res = await resp.json().catch(() => ({}));
        const n = res.alumnos_inactivados || 0;
        showAlert(inactivarAlumnos
          ? `Listo. Carrera dada de baja; se inactivaron ${n} alumno${n === 1 ? "" : "s"}.`
          : "Listo. Carrera dada de baja.", "success");
        cerrarModalBaja();
        await cargarCarreras();
      } else {
        showAlert("No se pudo dar de baja la carrera.", "error");
      }
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  // ---- Eliminar: solo si no tiene alumnos (el servidor además rechaza si tiene cuotas o cobros) ----
  async function eliminarCarrera(c) {
    const ok = await showConfirm(`Vas a eliminar ${c.descripcion} para siempre, con su historial de precios. ` +
                                 "Se puede porque no tiene alumnos ni cobros.",
                                 "Eliminar carrera", { aceptar: "Eliminar carrera" });
    if (!ok) return;
    const resp = await authFetch(`${API}/carreras/${c.id_carrera}/`, { method: "DELETE" });
    if (resp && resp.ok) {
      showAlert("Listo. Carrera eliminada.", "success");
      await cargarCarreras();
    } else {
      const err = resp ? await resp.json().catch(() => ({})) : {};
      showAlert(err.error || "No se pudo eliminar la carrera.", "error");
    }
  }

  // ===========================
  // FORM — abrir nueva (modal, mismo patrón que el resto de la app)
  // ===========================
  function abrirFormNueva() {
    if (!form || !modalCarrera) return;
    form.reset();
    clearAllErrors();
    if (document.getElementById("carreraId")) document.getElementById("carreraId").value = "";
    if (title) title.textContent = "Nueva carrera";

    colorSeleccionado = COLORES_CARRERA[0];
    modoCustom = false;
    if (hiddenColorInput) hiddenColorInput.value = colorSeleccionado;
    renderColorPicker();
    actualizarPreview();
    actualizarSignoRecargo();
    mostrarProgramados({});
    modalCarrera.style.display = "flex";
    setTimeout(() => nombreInput?.focus(), 100);
  }

  // ===========================
  // FORM — abrir editar
  // ===========================
  // CAR-24: el recargo es un monto o un porcentaje de la cuota
  function actualizarSignoRecargo() {
    const signo = document.getElementById("recargoSigno");
    if (signo) signo.textContent = document.getElementById("recargoTipo").value === "PORCENTAJE" ? "%" : "$";
  }
  document.getElementById("recargoTipo")?.addEventListener("change", actualizarSignoRecargo);

  // CAR-20: precios cargados para una fecha futura
  function mostrarProgramados(programados) {
    const aviso = document.getElementById("avisoProgramados");
    if (!aviso) return;
    const nombres = { inscripcion: "Inscripción", cuota: "Cuota", recargo: "Recargo" };
    const items = Object.entries(programados).map(([k, p]) =>
      `${nombres[k] || esc(k)}: ${k === "recargo" && document.getElementById("recargoTipo").value === "PORCENTAJE"
        ? esc(String(p.importe).replace(".", ",")) + " %" : fmtImporte(p.importe)} desde el ${fmtFecha(p.desde)}`);
    aviso.hidden = !items.length;
    aviso.textContent = items.length ? `Aumento programado: ${items.join("; ")}.` : "";
  }

  async function abrirFormEditar(id) {
    try {
      const response = await authFetch(`${API}/carreras/${id}/`);
      if (!response) return;
      const carrera = await response.json();

      if (!form || !modalCarrera) return;
      form.reset();
      clearAllErrors();
      const elId  = document.getElementById("carreraId");
      const elDes = document.getElementById("descripcion");
      const elIns = document.getElementById("inscripcion");
      const elCuo = document.getElementById("cuota");
      const elRec = document.getElementById("recargo");
      if (elId)  elId.value  = carrera.id_carrera;
      if (elDes) elDes.value = carrera.descripcion;
      if (elIns) elIns.value = carrera.inscripcion_vigente ?? "";
      if (elCuo) elCuo.value = carrera.cuota_vigente ?? "";
      if (elRec) elRec.value = carrera.recargo_vigente ?? "";
      document.getElementById("recargoTipo").value = carrera.recargo_tipo || "FIJO";
      document.getElementById("carreraTitulo").value = carrera.titulo || "";
      document.getElementById("carreraDuracion").value = carrera.duracion || "";
      document.getElementById("carreraModalidad").value = carrera.modalidad || "";
      actualizarSignoRecargo();
      mostrarProgramados(carrera.programados || {});

      colorSeleccionado = carrera.color || COLORES_CARRERA[0];
      modoCustom = !COLORES_CARRERA.includes(colorSeleccionado);
      if (hiddenColorInput) hiddenColorInput.value = colorSeleccionado;
      renderColorPicker();
      actualizarPreview();
      if (title) title.textContent = "Editar carrera";
      modalCarrera.style.display = "flex";
      setTimeout(() => nombreInput?.focus(), 100);

    } catch (error) {
      console.error("Error al obtener carrera:", error);
      showAlert("No se pudo cargar la carrera.", "error");
    }
  }

  function cerrarForm() {
    modalCarrera.style.display = "none";
    form.reset();
    clearAllErrors();
    isSubmitting = false;
  }

  // ===========================
  // FORM — abrir/cerrar (botones, click afuera, Escape)
  // ===========================
  document.getElementById("btnNuevaCarrera")?.addEventListener("click", abrirFormNueva);
  document.getElementById("btnCancelarForm")?.addEventListener("click", cerrarForm);
  document.getElementById("btnCerrarCarreraModal")?.addEventListener("click", cerrarForm);
  modalCarrera?.addEventListener("click", e => { if (e.target === modalCarrera) cerrarForm(); });

  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && modalCarrera.style.display === "flex") cerrarForm();
  });

  // ===========================
  // GUARDAR (POST / PUT)
  // ===========================
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (isSubmitting) return;

    clearAllErrors();
    let hayErrores = false;

    const descripcion = document.getElementById("descripcion").value.trim();
    const inscripcion = document.getElementById("inscripcion").value;
    const cuota       = document.getElementById("cuota").value;
    const recargo     = document.getElementById("recargo").value;
    const recargoTipo = document.getElementById("recargoTipo").value;
    const desde       = document.getElementById("precioDesde").value;

    if (descripcion.length < 3)                       { setError("descripcion", "El nombre tiene que tener al menos 3 letras."); hayErrores = true; }
    if (!inscripcion || parseFloat(inscripcion) <= 0) { setError("inscripcion", "Cargá un importe mayor a $ 0.");               hayErrores = true; }
    if (!cuota       || parseFloat(cuota) <= 0)       { setError("cuota",       "Cargá un importe mayor a $ 0.");               hayErrores = true; }
    if (recargo !== "" && parseFloat(recargo) < 0)    { setError("recargo",     "El recargo no puede ser negativo.");            hayErrores = true; }
    if (recargoTipo === "PORCENTAJE" && parseFloat(recargo) > 100) { setError("recargo", "Como porcentaje, no puede pasar de 100."); hayErrores = true; }
    if (desde && desde < hoyISO())                    { setError("desde",       "Elegí hoy o una fecha futura.");                 hayErrores = true; }

    if (hayErrores) return;

    isSubmitting = true;
    const btnGuardar = form.querySelector(".btn-guardar-modal");
    const textoOriginal = btnGuardar?.textContent || "Guardar carrera";
    if (btnGuardar) { btnGuardar.textContent = "Guardando…"; btnGuardar.disabled = true; }

    const idRaw = document.getElementById("carreraId").value;
    const id    = idRaw && idRaw !== "null" && !isNaN(idRaw) ? idRaw : null;
    const data = {
      descripcion,
      inscripcion: parseFloat(inscripcion),
      cuota:       parseFloat(cuota),
      color:       hiddenColorInput.value,
      recargo_tipo: recargoTipo,
      titulo:      document.getElementById("carreraTitulo").value.trim(),
      duracion:    document.getElementById("carreraDuracion").value.trim(),
      modalidad:   document.getElementById("carreraModalidad").value,
    };
    if (recargo !== "") data.recargo = parseFloat(recargo);
    if (desde) data.desde = desde;
    const method = id ? "PUT"  : "POST";
    const url    = id ? `${API}/carreras/${id}/` : `${API}/carreras/`;

    try {
      const response = await authFetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify(data),
      });

      if (response && response.ok) {
        showAlert(id ? "Carrera actualizada correctamente." : "Carrera creada correctamente.", "success");
        cerrarForm();
        await cargarCarreras();
      } else {
        // Mostrar errores del servidor
        let mensajeError = "Error al guardar la carrera.";
        try {
          const errData = await response.json();
          const msgs = [];
          for (const [campo, errores] of Object.entries(errData)) {
            const lista = Array.isArray(errores) ? errores : [errores];
            if (["descripcion", "inscripcion", "cuota", "recargo"].includes(campo)) {
              setError(campo, lista[0]);
            } else {
              msgs.push(lista.join(", "));
            }
          }
          if (msgs.length) mensajeError = msgs.join(" | ");
          else if (!["descripcion", "inscripcion", "cuota", "recargo"].some(c => errData[c])) {
            mensajeError = "Error al guardar la carrera.";
          } else {
            mensajeError = null;
          }
        } catch { /* no JSON */ }
        if (mensajeError) showAlert(mensajeError, "error");
      }
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      isSubmitting = false;
      if (btnGuardar) { btnGuardar.textContent = textoOriginal; btnGuardar.disabled = false; }
    }
  });

  // ===========================
  // HISTORIAL DE VALORES
  // ===========================
  const modalHistorial   = document.getElementById("modalHistorial");
  const historialContent = document.getElementById("historialContent");
  const historialTitulo  = document.getElementById("historialTitulo");

  function cerrarHistorial() {
    modalHistorial.style.display = "none";
  }

  document.getElementById("btnCerrarHistorial")?.addEventListener("click", cerrarHistorial);
  document.getElementById("btnCerrarHistorialPie")?.addEventListener("click", cerrarHistorial);
  modalHistorial?.addEventListener("click", e => {
    if (e.target === modalHistorial) cerrarHistorial();
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && modalHistorial.style.display === "flex") cerrarHistorial();
  });

  async function abrirHistorial(id, nombre) {
    historialTitulo.textContent = `Historial de precios: ${nombre}`;
    historialContent.innerHTML  = stateBox("cargando", "Cargando…", "Trayendo los precios de la carrera.");
    modalHistorial.style.display = "flex";

    try {
      const resp = await authFetch(`${API}/valores/?id_carrera=${id}`);
      if (!resp || !resp.ok) throw new Error();
      const valores = await resp.json();

      if (!valores.length) {
        historialContent.innerHTML = stateBox("vacio", "Todavía no tiene precios cargados.",
          "Editá la carrera para cargar la inscripción, la cuota y el recargo.");
        return;
      }

      // Agrupado por concepto (inscripción, cuota, recargo)
      const grupos = {};
      valores.forEach(v => {
        const key = v.id_concepto_nombre || `Concepto ${v.id_concepto}`;
        (grupos[key] = grupos[key] || []).push(v);
      });

      const tipoRecargo = (todasLasCarreras.find(c => c.id_carrera === id) || {}).recargo_tipo;
      historialContent.innerHTML = Object.entries(grupos).map(([titulo, registros]) => `
        <div class="historial-grupo">
          <p class="fieldset-title">${esc(titulo)}</p>
          <table>
            <thead><tr><th>Rige desde</th><th>Hasta</th><th>Cargado por</th><th class="num">Importe</th></tr></thead>
            <tbody>${(() => {
              // El vigente es el más nuevo que ya empezó; los de fecha futura están programados (CAR-20)
              const hoy = hoyISO();
              const vigente = registros.find(v => v.fecha_inicio <= hoy);
              return registros.map(v => `
              <tr>
                <td data-sort-value="${esc(v.fecha_inicio)}">${fmtFecha(v.fecha_inicio)}${v === vigente ? ' <span class="chip chip-ok"><span class="dot"></span>Vigente</span>' : v.fecha_inicio > hoy ? ' <span class="chip chip-info"><span class="dot"></span>Programado</span>' : ""}</td>
                <td>${fmtFecha(v.fecha_fin)}</td>
                <td>${v.registrado_por ? esc(v.registrado_por) : "—"}</td>
                <td class="num">${/recargo/i.test(titulo) ? textoRecargo(v.importe, tipoRecargo) : formatearMoneda(v.importe)}</td>
              </tr>`).join("");
            })()}
            </tbody>
          </table>
        </div>`).join("");
    } catch {
      historialContent.innerHTML = stateBox("error", "No se pudo cargar el historial.", "Cerralo y volvé a intentar.");
    }
  }

  // ===========================
  // INICIO
  // ===========================
  cargarCarreras();
});
