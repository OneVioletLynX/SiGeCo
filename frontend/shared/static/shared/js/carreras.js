// Auth global desde auth.js (cargado en base.html)

document.addEventListener("DOMContentLoaded", () => {

  if (!getToken()) { logout(); return; }

  const API     = "http://127.0.0.1:8000/api";
  const modalCarrera = document.getElementById("modalCarrera");
  const form    = document.getElementById("formCarrera");
  const title   = document.getElementById("formCarreraTitle");
  const tabla   = document.getElementById("tabla-carreras");

  let isSubmitting     = false;
  let todasLasCarreras = [];

  // ===========================
  // COLOR PICKER
  // ===========================
  function aclararColor(hex, porcentaje) {
    const num = parseInt(hex.replace("#", ""), 16);
    let r = (num >> 16) + porcentaje;
    let g = ((num >> 8) & 0x00ff) + porcentaje;
    let b = (num & 0x0000ff) + porcentaje;
    r = r > 255 ? 255 : r; g = g > 255 ? 255 : g; b = b > 255 ? 255 : b;
    return `rgb(${r}, ${g}, ${b})`;
  }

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
      div.innerHTML = `<span class="material-icons">check</span>`;
      if (!modoCustom && color === colorSeleccionado) div.classList.add("selected");
      div.addEventListener("click", () => seleccionarColor(color, false));
      colorPicker.appendChild(div);
    });

    // Swatch "Personalizado" — abre el selector nativo + campo hex para
    // cualquier color fuera de la paleta curada.
    const custom = document.createElement("div");
    custom.classList.add("color-option", "color-custom-swatch");
    custom.title = "Color personalizado";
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
    const fondoClaro = aclararColor(colorSeleccionado, 150);
    chip.style.backgroundColor = fondoClaro;
    chip.style.color           = colorSeleccionado;
    chip.innerHTML = `
      <span class="dot" style="background:${colorSeleccionado}"></span>
      ${nombreInput?.value || "Nombre"}
    `;
  }

  // No ejecutar en carga — sólo al abrir el form
  nombreInput?.addEventListener("input", actualizarPreview);

  // ===========================
  // VALIDACIÓN
  // ===========================
  function setError(inputId, message) {
    const el = document.getElementById(inputId);
    if (el) el.classList.add("has-error");
    const err = document.getElementById("error-" + inputId);
    if (err) err.textContent = message;
  }

  function clearError(inputId) {
    const el = document.getElementById(inputId);
    if (el) el.classList.remove("has-error");
    const err = document.getElementById("error-" + inputId);
    if (err) err.textContent = "";
  }

  function clearAllErrors() {
    ["descripcion", "inscripcion", "cuota"].forEach(clearError);
  }

  // Blur validation
  nombreInput.addEventListener("blur", () => {
    const v = nombreInput.value.trim();
    if (!v) setError("descripcion", "Campo requerido");
    else if (v.length < 3) setError("descripcion", "Debe tener al menos 3 caracteres");
    else clearError("descripcion");
  });

  document.getElementById("inscripcion")?.addEventListener("blur", e => {
    const v = parseFloat(e.target.value);
    if (!e.target.value || isNaN(v) || v <= 0) setError("inscripcion", "Debe ser mayor a 0");
    else clearError("inscripcion");
  });

  document.getElementById("cuota")?.addEventListener("blur", e => {
    const v = parseFloat(e.target.value);
    if (!e.target.value || isNaN(v) || v <= 0) setError("cuota", "Debe ser mayor a 0");
    else clearError("cuota");
  });

  // ===========================
  // FORMATO VISUAL
  // ===========================
  function formatearChipEstado(estado) {
    if (!estado) return "-";
    const estadoLower = estado.toLowerCase();
    return `<span class="chip chip-${esc(estadoLower)}">
      <span class="dot"></span>${esc(estado)}
    </span>`;
  }

  function esc(t) {
    const d = document.createElement("div");
    d.textContent = t ?? "";
    return d.innerHTML;
  }

  function formatearMoneda(valor) {
    if (valor === null || valor === undefined) return "—";
    return `$${Number(valor).toLocaleString("es-AR")}`;
  }

  // ===========================
  // RENDER TABLA
  // ===========================
  function renderTabla(carreras) {
    tabla.innerHTML = "";

    if (!carreras.length) {
      tabla.innerHTML = `
        <tr>
          <td colspan="6" style="text-align:center;padding:3rem;color:var(--text-muted);">
            <span class="material-icons" style="font-size:2.5rem;display:block;margin-bottom:0.5rem;opacity:0.4;">school</span>
            Sin carreras para mostrar.
          </td>
        </tr>`;
      return;
    }

    carreras.forEach(carrera => {
      const esActivo = (carrera.estado_actual || "").toLowerCase() === "activo";
      const tr = document.createElement("tr");
      const totalAlumnos = carrera.total_alumnos ?? 0;
      const desgloseAlumnos = `${carrera.activos ?? 0} activos · ${carrera.finalizados ?? 0} finalizados · ${carrera.inactivos ?? 0} inactivos`;
      // Aviso si falta cuota o inscripción: sin precio no se le puede cobrar
      // a sus alumnos (las cuotas se generan en $0).
      const avisoPrecios = carrera.sin_precios
        ? `<span class="chip-sin-precios" title="Falta cargar la cuota y/o la inscripción: no se puede cobrar a sus alumnos. Editala para cargarlos.">
             <span class="material-icons">warning</span>Sin precios
           </span>`
        : "";
      tr.innerHTML = `
        <td data-sort-value="${esc(carrera.descripcion)}">${esc(carrera.descripcion)} ${avisoPrecios}</td>
        <td>${formatearChipEstado(carrera.estado_actual)}</td>
        <td data-sort-value="${carrera.cuota_vigente ?? ""}">${formatearMoneda(carrera.cuota_vigente)}</td>
        <td data-sort-value="${carrera.inscripcion_vigente ?? ""}">${formatearMoneda(carrera.inscripcion_vigente)}</td>
        <td data-sort-value="${totalAlumnos}">
          <a href="/alumnos/alumnos/?carrera=${carrera.id_carrera}" class="link-alumnos-carrera" title="${esc(desgloseAlumnos)}">
            ${totalAlumnos} alumno${totalAlumnos === 1 ? "" : "s"}
          </a>
        </td>
        <td class="acciones-col">
          <button class="btn-menu-carrera" data-id="${carrera.id_carrera}" title="Acciones">⋮</button>
          <div class="dropdown-menu-carrera hidden" data-id="${carrera.id_carrera}">
            <button class="menu-item-carrera btn-editar-carrera" data-id="${carrera.id_carrera}">
              <span class="material-icons">edit</span>
              Editar
            </button>
            <button class="menu-item-carrera btn-historial-carrera" data-id="${carrera.id_carrera}" data-nombre="${esc(carrera.descripcion)}">
              <span class="material-icons">history</span>
              Ver historial
            </button>
            <div class="menu-item-carrera-separador"></div>
            <button class="menu-item-carrera btn-cambiar-estado-carrera ${esActivo ? "danger" : "success"}"
              data-id="${carrera.id_carrera}" data-estado="${esc(carrera.estado_actual)}"
              data-nombre="${esc(carrera.descripcion)}" data-activos="${carrera.activos ?? 0}">
              <span class="material-icons">${esActivo ? 'block' : 'check_circle'}</span>
              ${esActivo ? 'Dar de baja' : 'Reactivar'}
            </button>
            ${totalAlumnos === 0 ? `
            <button class="menu-item-carrera btn-eliminar-carrera danger" data-id="${carrera.id_carrera}" data-nombre="${esc(carrera.descripcion)}">
              <span class="material-icons">delete</span>
              Eliminar
            </button>` : ""}
          </div>
        </td>
      `;
      tabla.appendChild(tr);
    });
  }

  // ===========================
  // CARGAR CARRERAS
  // ===========================
  async function cargarCarreras() {
    tabla.innerHTML = `
      <tr>
        <td colspan="6" style="text-align:center;padding:2rem;color:var(--text-muted);">
          Cargando...
        </td>
      </tr>`;

    try {
      const response = await authFetch(`${API}/carreras/`);
      if (!response) return;
      let carreras = await response.json();
      todasLasCarreras = carreras.results || carreras;
      filtrarYRender();
    } catch (error) {
      console.error("Error cargando carreras:", error);
      tabla.innerHTML = `<tr><td colspan="6" style="text-align:center;padding:2rem;color:#dc2626;">Error al cargar las carreras.</td></tr>`;
    }
  }

  // ===========================
  // BÚSQUEDA + FILTRO POR ESTADO
  // ===========================
  function filtrarYRender() {
    const q      = (document.getElementById("buscadorCarrera")?.value || "").toLowerCase().trim();
    const estado = document.getElementById("filtroEstadoCarrera")?.value || "all";

    let filtradas = todasLasCarreras;
    if (q) filtradas = filtradas.filter(c => c.descripcion.toLowerCase().includes(q));
    if (estado !== "all") filtradas = filtradas.filter(c => (c.estado_actual || "").toLowerCase() === estado.toLowerCase());

    renderTabla(filtradas);
  }

  document.getElementById("buscadorCarrera")?.addEventListener("input", filtrarYRender);
  document.getElementById("filtroEstadoCarrera")?.addEventListener("change", filtrarYRender);

  // ===========================
  // MENÚ ⋮ — abrir/cerrar
  // ===========================
  document.addEventListener("click", e => {
    if (!e.target.closest(".btn-menu-carrera") && !e.target.closest(".dropdown-menu-carrera")) {
      document.querySelectorAll(".dropdown-menu-carrera").forEach(m => m.classList.add("hidden"));
    }
  });

  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-menu-carrera");
    if (!btn) return;
    e.stopPropagation();

    const id       = btn.dataset.id;
    const dropdown = document.querySelector(`.dropdown-menu-carrera[data-id="${id}"]`);

    document.querySelectorAll(".dropdown-menu-carrera").forEach(m => {
      if (m !== dropdown) m.classList.add("hidden");
    });

    if (dropdown.classList.contains("hidden")) {
      // Sacar "hidden" ANTES de medir: con display:none offsetWidth da 0 y el
      // menú se abría fuera de pantalla (mismo bug corregido en Alumnos en la
      // Sesión 15). El menú es position:fixed → coordenadas de viewport.
      dropdown.classList.remove("hidden");
      const rect = btn.getBoundingClientRect();
      let left = rect.right - dropdown.offsetWidth;
      let top  = rect.bottom + 4;
      if (left + dropdown.offsetWidth > window.innerWidth - 8) left = window.innerWidth - dropdown.offsetWidth - 8;
      if (top + dropdown.offsetHeight > window.innerHeight - 8) top = rect.top - dropdown.offsetHeight - 4;
      dropdown.style.left = `${Math.max(8, left)}px`;
      dropdown.style.top  = `${top}px`;
    } else {
      dropdown.classList.add("hidden");
    }
  });

  // Editar
  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-editar-carrera");
    if (!btn) return;
    document.querySelectorAll(".dropdown-menu-carrera").forEach(m => m.classList.add("hidden"));
    abrirFormEditar(btn.dataset.id);
  });

  // Cambiar estado
  let _bajaCarreraId    = null;
  let _bajaCarreraActual = null;

  const modalBaja          = document.getElementById("modalBajaCarrera");
  const checkInactivar     = document.getElementById("checkInactivarAlumnos");
  const btnConfirmarBaja   = document.getElementById("btnConfirmarBaja");

  function cerrarModalBaja() {
    modalBaja.style.display = "none";
    checkInactivar.checked = false;
    _bajaCarreraId     = null;
    _bajaCarreraActual = null;
  }

  document.getElementById("btnCerrarBaja")?.addEventListener("click", cerrarModalBaja);
  document.getElementById("btnCancelarBaja")?.addEventListener("click", cerrarModalBaja);
  modalBaja?.addEventListener("click", e => { if (e.target === modalBaja) cerrarModalBaja(); });

  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-cambiar-estado-carrera");
    if (!btn) return;
    document.querySelectorAll(".dropdown-menu-carrera").forEach(m => m.classList.add("hidden"));

    const estadoActual = btn.dataset.estado;
    const esActivo     = (estadoActual || "").toLowerCase() === "activo";

    if (esActivo) {
      // Dar de baja → abrir modal custom con checkbox
      const bajaId = btn.dataset.id;
      if (!bajaId || bajaId === "null" || isNaN(bajaId)) return;
      _bajaCarreraId     = bajaId;
      _bajaCarreraActual = estadoActual;
      const activos = parseInt(btn.dataset.activos || "0", 10);
      document.getElementById("bajaCarreraNombre").textContent = btn.dataset.nombre || "La carrera";
      document.getElementById("bajaCarreraActivos").textContent =
        activos === 1 ? "1 alumno activo" : `${activos} alumnos activos`;
      const aviso = document.getElementById("bajaCarreraAviso");
      aviso.textContent = activos
        ? `Tiene ${activos} alumno${activos === 1 ? "" : "s"} activo${activos === 1 ? "" : "s"} cursándola.`
        : "No tiene alumnos activos.";
      aviso.classList.toggle("sin-activos", !activos);
      checkInactivar.disabled = !activos;
      modalBaja.style.display = "flex";
    } else {
      // Reactivar → confirmación simple
      const reactivarId = btn.dataset.id;
      if (!reactivarId || reactivarId === "null") return;
      showConfirm("¿Querés reactivar esta carrera?", "Confirmar").then(async ok => {
        if (!ok) return;
        try {
          const resp = await authFetch(`${API}/carreras/${reactivarId}/`, {
            method : "PATCH",
            headers: { "Content-Type": "application/json" },
            body   : JSON.stringify({ id_estado: 1 }),
          });
          if (resp && resp.ok) {
            showAlert("Carrera reactivada correctamente.", "success");
            await cargarCarreras();
          } else {
            showAlert("No se pudo reactivar la carrera.", "error");
          }
        } catch {
          showAlert("Error de conexión.", "error");
        }
      });
    }
  });

  btnConfirmarBaja?.addEventListener("click", async () => {
    if (!_bajaCarreraId || _bajaCarreraId === "null" || isNaN(_bajaCarreraId)) return;
    const idParaBaja       = _bajaCarreraId;   // capturar antes de que cerrarModalBaja lo resetee
    const inactivarAlumnos = checkInactivar.checked;
    cerrarModalBaja();

    try {
      const resp = await authFetch(`${API}/carreras/${idParaBaja}/`, {
        method:  "PATCH",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ id_estado: 2, inactivar_alumnos: inactivarAlumnos }),
      });
      if (resp && resp.ok) {
        const res = await resp.json().catch(() => ({}));
        const n = res.alumnos_inactivados || 0;
        const msg = inactivarAlumnos
          ? `Carrera dada de baja. Se inactivaron ${n} alumno${n === 1 ? "" : "s"}.`
          : "Carrera dada de baja correctamente.";
        showAlert(msg, "success");
        await cargarCarreras();
      } else {
        showAlert("No se pudo dar de baja la carrera.", "error");
      }
    } catch {
      showAlert("Error de conexión.", "error");
    }
  });

  // Eliminar (solo aparece si la carrera no tiene ningún alumno; el backend
  // además rechaza el borrado si tiene cuotas o pagos)
  document.addEventListener("click", async e => {
    const btn = e.target.closest(".btn-eliminar-carrera");
    if (!btn) return;
    document.querySelectorAll(".dropdown-menu-carrera").forEach(m => m.classList.add("hidden"));
    const ok = await showConfirm(`¿Eliminar definitivamente "${btn.dataset.nombre}"? Solo se puede porque no tiene alumnos ni pagos.`, "Eliminar carrera");
    if (!ok) return;
    const resp = await authFetch(`${API}/carreras/${btn.dataset.id}/`, { method: "DELETE" });
    if (resp && resp.ok) {
      showAlert("Carrera eliminada.", "success");
      await cargarCarreras();
    } else {
      const err = resp ? await resp.json().catch(() => ({})) : {};
      showAlert(err.error || "No se pudo eliminar la carrera.", "error");
    }
  });

  // ===========================
  // FORM — abrir nueva (modal, mismo patrón que el resto de la app)
  // ===========================
  function abrirFormNueva() {
    if (!form || !modalCarrera) return;
    form.reset();
    clearAllErrors();
    if (document.getElementById("carreraId")) document.getElementById("carreraId").value = "";
    if (title) title.textContent = "Nueva Carrera";

    colorSeleccionado = COLORES_CARRERA[0];
    modoCustom = false;
    if (hiddenColorInput) hiddenColorInput.value = colorSeleccionado;
    renderColorPicker();
    actualizarPreview();
    modalCarrera.style.display = "flex";
    setTimeout(() => nombreInput?.focus(), 100);
  }

  // ===========================
  // FORM — abrir editar
  // ===========================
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

      colorSeleccionado = carrera.color || COLORES_CARRERA[0];
      modoCustom = !COLORES_CARRERA.includes(colorSeleccionado);
      if (hiddenColorInput) hiddenColorInput.value = colorSeleccionado;
      renderColorPicker();
      actualizarPreview();
      if (title) title.textContent = "Modificar Carrera";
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

    if (descripcion.length < 3)                       { setError("descripcion", "Debe tener al menos 3 caracteres"); hayErrores = true; }
    if (!inscripcion || parseFloat(inscripcion) <= 0) { setError("inscripcion", "Debe ser mayor a 0");               hayErrores = true; }
    if (!cuota       || parseFloat(cuota) <= 0)       { setError("cuota",       "Debe ser mayor a 0");               hayErrores = true; }
    if (recargo !== "" && parseFloat(recargo) < 0)    { setError("recargo",     "No puede ser negativo");            hayErrores = true; }

    if (hayErrores) return;

    isSubmitting = true;
    const btnGuardar = form.querySelector(".btn-guardar-modal");
    const textoOriginal = btnGuardar?.textContent || "Guardar";
    if (btnGuardar) { btnGuardar.textContent = "Guardando..."; btnGuardar.disabled = true; }

    const idRaw = document.getElementById("carreraId").value;
    const id    = idRaw && idRaw !== "null" && !isNaN(idRaw) ? idRaw : null;
    const data = {
      descripcion,
      inscripcion: parseFloat(inscripcion),
      cuota:       parseFloat(cuota),
      color:       hiddenColorInput.value,
    };
    if (recargo !== "") data.recargo = parseFloat(recargo);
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
          else if (!["descripcion", "inscripcion", "cuota"].some(c => errData[c])) {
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
  modalHistorial?.addEventListener("click", e => {
    if (e.target === modalHistorial) cerrarHistorial();
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && modalHistorial.style.display !== "none") cerrarHistorial();
  });

  document.addEventListener("click", async e => {
    const btn = e.target.closest(".btn-historial-carrera");
    if (!btn) return;
    document.querySelectorAll(".dropdown-menu-carrera").forEach(m => m.classList.add("hidden"));

    const id     = btn.dataset.id;
    const nombre = btn.dataset.nombre;
    historialTitulo.textContent = `Historial de valores — ${nombre}`;
    historialContent.innerHTML  = `<p class="historial-empty">Cargando...</p>`;
    modalHistorial.style.display = "flex";

    try {
      const resp = await authFetch(`${API}/valores/?id_carrera=${id}`);
      if (!resp || !resp.ok) throw new Error();
      const valores = await resp.json();

      if (!valores.length) {
        historialContent.innerHTML = `<p class="historial-empty">Sin registros de valores para esta carrera.</p>`;
        return;
      }

      // Agrupar por concepto dinámicamente
      const grupos = {};
      valores.forEach(v => {
        const key = v.id_concepto_nombre || `Concepto ${v.id_concepto}`;
        if (!grupos[key]) grupos[key] = [];
        grupos[key].push(v);
      });

      function renderSeccion(titulo, registros) {
        const rows = registros.map((v, i) => {
          const fecha   = new Date(v.fecha_inicio + "T00:00:00").toLocaleDateString("es-AR", { day:"2-digit", month:"2-digit", year:"numeric" });
          const badge   = i === 0 ? `<span class="historial-vigente-badge">Vigente</span>` : "";
          const importe = `$${Number(v.importe).toLocaleString("es-AR", { minimumFractionDigits: 2 })}`;
          return `<tr>
            <td data-sort-value="${esc(v.fecha_inicio)}">${fecha}${badge}</td>
            <td style="font-weight:${i===0?'600':'400'}">${importe}</td>
          </tr>`;
        }).join("");
        return `
          <p class="historial-section-title">${titulo}</p>
          <table class="historial-table">
            <thead><tr><th>Fecha de vigencia</th><th>Importe</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>`;
      }

      historialContent.innerHTML = Object.entries(grupos)
        .map(([nombre, registros]) => renderSeccion(nombre, registros))
        .join("");

    } catch {
      historialContent.innerHTML = `<p class="historial-empty">No se pudo cargar el historial.</p>`;
    }
  });

  // ===========================
  // INICIO
  // ===========================
  cargarCarreras();
});
