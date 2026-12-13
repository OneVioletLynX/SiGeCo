document.addEventListener("DOMContentLoaded", async () => {

  if (!window.getToken()) { window.logout(); return; }

  const API               = window.API_BASE + "/api";
  const PROVINCIA_DEFAULT = 14;
  const LOCALIDAD_DEFAULT = 3622;

  const provinciaSelect = document.getElementById("provincia");
  const localidadSelect = document.getElementById("ciudad");
  const form            = document.getElementById("alumnoForm");
  if (!form) return;

  // ===========================
  // DETECTAR MODO: alta o edición
  // ===========================
  const params     = new URLSearchParams(window.location.search);
  const editarId   = params.get("editar");   // ?editar=ID → modo edición
  const modoEditar = !!editarId;

  let alumnoEditando = null;

  // Títulos según el modo
  if (modoEditar) {
    document.getElementById("formTitulo").textContent = "Editar alumno";
    document.getElementById("formContexto").innerHTML =
      'Los campos con <span class="required">*</span> son obligatorios. La carrera se agrega o se quita abajo, en Datos académicos.';
    document.title = "Editar alumno | Alumnos";
    document.getElementById("btnGuardar").textContent = "Guardar cambios";
    document.getElementById("btnCancelar").href = `/alumnos/${editarId}/`;
  }

  // En modo edición, Datos académicos muestra el legajo (editable) y las
  // carreras que cursa. Los campos de carrera/año del alta se sacan del DOM:
  // cambiar la carrera desde acá borraría la cursada vieja (ver
  // AlumnoSerializer.update) y un alumno puede cursar varias.
  if (modoEditar) {
    document.querySelectorAll(".solo-alta").forEach(el => el.remove());
    document.getElementById("academicoEdicion").hidden = false;
    document.getElementById("ayudaLegajo")?.remove();
    // Al editar, la altura no es obligatoria: se saca el asterisco del label
    document.getElementById("requiredNumero")?.remove();
  }

  // ===========================
  // LIMPIAR ERRORES EN TIEMPO REAL
  // ===========================
  let dniTimeout   = null;
  let emailTimeout = null;

  form.querySelectorAll("input, select").forEach(input => {
    input.addEventListener("input", () => {
      const name  = input.name;
      const value = input.value.trim();
      switch (name) {
        case "dni":      if (/^[0-9]{8}$/.test(value))     limpiarErrorCampo("dni");      break;
        case "email":    if (/^\S+@\S+\.\S+$/.test(value)) limpiarErrorCampo("email");    break;
        case "prefijo":  if (/^[0-9]{2,5}$/.test(value))   limpiarErrorCampo("prefijo");  break;
        case "telefono": if (/^[1-9][0-9]{5,7}$/.test(value)) limpiarErrorCampo("telefono"); break;
        default:         if (value !== "")                  limpiarErrorCampo(name);       break;
      }
    });
  });

  // ===========================
  // BLUR VALIDATION
  // ===========================
  const blurRules = [
    { name: "nombre",           test: v => v.length >= 2,                         msg: "Escribí el nombre (al menos 2 letras)." },
    { name: "apellido",         test: v => v.length >= 2,                         msg: "Escribí el apellido (al menos 2 letras)." },
    { name: "cuit",             test: v => /^[0-9]{11}$/.test(v),               msg: "El CUIT tiene 11 dígitos, sin guiones." },
    { name: "fecha_nacimiento", test: v => v !== "" && new Date(v) < new Date(),  msg: "Elegí una fecha anterior a hoy." },
    { name: "direccion",        test: v => v.length >= 2,                         msg: "Escribí la calle (al menos 2 letras)." },
    { name: "numero",           test: v => /^[0-9]+$/.test(v),                   msg: "La altura va solo con números." },
    { name: "prefijo",          test: v => /^[1-9][0-9]{1,3}$/.test(v),         msg: "La característica va sin el 0: de 2 a 4 dígitos." },
    { name: "telefono",         test: v => /^[1-9][0-9]{5,7}$/.test(v),         msg: "El celular va sin la característica ni el 15: de 6 a 8 dígitos, sin 0 adelante." },
  ];

  blurRules.forEach(({ name, test, msg }) => {
    const input = form.querySelector(`[name="${name}"]`);
    if (!input) return;
    input.addEventListener("blur", () => {
      const value = input.value.trim();
      if (value === "" && CAMPOS_OPCIONALES.includes(name)) {
        limpiarErrorCampo(name);
      } else if (value === "") {
        setError(name, "Completá este campo.");
      } else if (!test(value)) {
        setError(name, msg);
      } else {
        limpiarErrorCampo(name);
      }
    });
    // El error se borra al escribir, no al entrar: al guardar, el foco va al primer campo con error
    // y el mensaje tiene que seguir a la vista.
    input.addEventListener("input", () => limpiarErrorCampo(name));
  });

  // Un select con error (carrera, año de ingreso…) lo borra al elegir una opción
  form.querySelectorAll("select[name]").forEach(sel => {
    sel.addEventListener("change", () => { if (sel.value) limpiarErrorCampo(sel.name); });
  });

  // ===========================
  // PREVIEW TELÉFONO
  // ===========================
  const previewTel     = document.getElementById("preview-telefono");
  const prefijoInp     = form.querySelector('[name="prefijo"]');
  const telefonoInp    = form.querySelector('[name="telefono"]');
  function actualizarPreviewTel() {
    if (!previewTel) return;
    const pre = (prefijoInp?.value || "").trim();
    const tel = (telefonoInp?.value || "").trim();
    previewTel.textContent = (pre && tel) ? `Va a quedar así: (${pre}) ${tel}.` : "Sin la característica ni el 15.";
  }
  prefijoInp?.addEventListener("input",  actualizarPreviewTel);
  telefonoInp?.addEventListener("input", actualizarPreviewTel);

  // ===========================
  // AUTOSAVE BORRADOR
  // ===========================
  const DRAFT_KEY = "sigeco_alumno_draft";

  function guardarBorrador() {
    if (modoEditar) return;
    const data = {};
    form.querySelectorAll("input[name], select[name]").forEach(el => {
      if (el.name !== "csrfmiddlewaretoken") data[el.name] = el.value;
    });
    localStorage.setItem(DRAFT_KEY, JSON.stringify(data));
  }

  function mostrarBannerBorrador(data) {
    const banner = document.createElement("div");
    banner.id = "draft-banner";
    banner.className = "aviso aviso-info";
    banner.innerHTML = `
      <span><strong>Hay un borrador guardado.</strong> Es lo que quedó cargado la última vez sin guardar.</span>
      <span class="aviso-accion">
        <button type="button" class="btn btn-ghost btn-sm" id="draft-descartar">Descartar</button>
        <button type="button" class="btn btn-secondary btn-sm" id="draft-restaurar">Restaurar</button>
      </span>`;
    form.insertBefore(banner, form.firstElementChild?.nextElementSibling || form.firstChild);

    document.getElementById("draft-restaurar").addEventListener("click", () => {
      Object.entries(data).forEach(([name, value]) => {
        const el = form.querySelector(`[name="${name}"]`);
        if (el) el.value = value;
      });
      banner.remove();
      actualizarPreviewTel();
    });
    document.getElementById("draft-descartar").addEventListener("click", () => {
      localStorage.removeItem(DRAFT_KEY);
      banner.remove();
    });
  }

  if (!modoEditar) {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (raw) {
      try { mostrarBannerBorrador(JSON.parse(raw)); } catch {}
    }
  }

  let draftTimer = null;
  form.addEventListener("input", () => {
    clearTimeout(draftTimer);
    draftTimer = setTimeout(guardarBorrador, 1500);
  });

  let isSubmitting = false;

  const apellidoInput     = form.querySelector('[name="apellido"]');
  const dniInput          = form.querySelector('[name="dni"]');
  const legajoInput       = form.querySelector('[name="legajo"]');
  let legajoEditadoManual = false;

  // legajoInput vive en el paso Académico, removido del DOM en modo edición.
  legajoInput?.addEventListener("input", () => { legajoEditadoManual = true; });

  function generarLegajoAutomatico() {
    if (legajoEditadoManual || modoEditar) return;
    const apellido = apellidoInput.value.trim();
    const dni      = dniInput.value.trim();
    if (apellido && dni && /^[0-9]{7,8}$/.test(dni)) {
      legajoInput.value = `${apellido.charAt(0).toUpperCase()}-${dni}`;
    }
  }

  apellidoInput.addEventListener("input", generarLegajoAutomatico);
  dniInput.addEventListener("input",      generarLegajoAutomatico);

  // ===========================
  // CARGAR AÑOS INGRESO
  // ===========================
  function cargarAniosIngreso(selectId = null) {
    const select = selectId
      ? document.getElementById(selectId)
      : document.querySelector('[name="anio_ingreso"]');
    if (!select) return;
    const anioActual = new Date().getFullYear();
    let opts = '<option value="" disabled hidden selected>Elegir…</option>';
    for (let y = anioActual - 6; y <= anioActual + 1; y++) {
      opts += `<option value="${y}">${y}</option>`;
    }
    select.innerHTML = opts;
    if (!selectId) select.value = anioActual;
  }

  // ===========================
  // PROVINCIAS Y LOCALIDADES
  // ===========================
  async function cargarProvincias(provinciaSeleccionada = null, localidadSeleccionada = null) {
    if (!provinciaSelect) return;
    provinciaSelect.innerHTML = `<option value="" selected disabled hidden></option>`;
    try {
      const response   = await authFetch(`${API}/provincias/`);
      if (!response) return;
      const provincias = await response.json();
      provincias.forEach(prov => {
        const option       = document.createElement("option");
        option.value       = prov.id_prov;
        option.textContent = prov.nombre;
        provinciaSelect.appendChild(option);
      });
      const provId = provinciaSeleccionada || PROVINCIA_DEFAULT;
      provinciaSelect.value = provId;
      await cargarLocalidades(provId, localidadSeleccionada);
    } catch (error) {
      console.error("Error cargando provincias:", error);
    }
  }

  async function cargarLocalidades(provinciaId, localidadSeleccionada = null) {
    if (!localidadSelect) return;
    localidadSelect.innerHTML = `<option value="" selected disabled hidden></option>`;
    if (!provinciaId) return;
    try {
      const response    = await authFetch(`${API}/localidades/?provincia=${provinciaId}`);
      if (!response) return;
      const localidades = await response.json();
      localidades.forEach(loc => {
        const option       = document.createElement("option");
        option.value       = loc.id_loc;
        option.textContent = loc.nombre;
        localidadSelect.appendChild(option);
      });
      if (localidadSeleccionada) {
        localidadSelect.value = localidadSeleccionada;
      } else if (parseInt(provinciaId) === PROVINCIA_DEFAULT) {
        localidadSelect.value = LOCALIDAD_DEFAULT;
      }
    } catch (error) {
      console.error("Error cargando localidades:", error);
    }
  }

  provinciaSelect.addEventListener("change", e => {
    cargarLocalidades(e.target.value);
    limpiarErrorCampo("provincia");
  });
  localidadSelect.addEventListener("change", () => limpiarErrorCampo("ciudad"));

  // ===========================
  // CARRERAS
  // ===========================
  async function cargarCarreras(selectId = "id_carrera", excluirIds = []) {
    const select = document.getElementById(selectId);
    if (!select) return;
    select.innerHTML = `<option value="" selected disabled hidden>Elegir…</option>`;
    try {
      const response = await authFetch(`${API}/carreras/?activas=1`);
      if (!response) return;
      const carreras  = await response.json();
      carreras
        .filter(c => !excluirIds.includes(c.id_carrera))
        .forEach(carrera => {
          const option       = document.createElement("option");
          option.value       = carrera.id_carrera;
          option.textContent = carrera.descripcion;
          select.appendChild(option);
        });
    } catch (error) {
      console.error("Error cargando carreras:", error);
    }
  }

  // ===========================
  // CARRERAS DEL ALUMNO (paso Académico, solo en edición)
  // ===========================
  // Escapado único de script.js (NUC-26): este escapa también las comillas,
  // que la copia local con textContent dejaba pasar (rompía los atributos).
  function escaparHtml(t) { return window.escHtml(t); }

  // Mismo tono que en el listado y la ficha (design.md §7)
  function chipEstadoCursada(estado) {
    const e = (estado || "").toLowerCase();
    const tono = e === "activo" ? "chip-ok" : e === "ingresante" ? "chip-info" : "chip-neutro";
    return `<span class="chip ${tono}"><span class="dot"></span>${escaparHtml(estado || "—")}</span>`;
  }

  const colorValido = c => /^#[0-9a-fA-F]{6}$/.test(c || "");
  function chipCarrera(c) {
    const dot = colorValido(c.color) ? `<span class="dot" style="background:${c.color}"></span>` : "";
    return `<span class="chip chip-carrera">${dot}${escaparHtml(c.descripcion)}</span>`;
  }

  function renderCarrerasAlumno(carreras) {
    const tbody = document.querySelector("#tablaCarrerasAlumno tbody");
    if (!tbody) return;
    if (!carreras.length) {
      tbody.innerHTML = `<tr><td colspan="4">${stateBox("vacio", "Todavía no cursa ninguna carrera.", "Agregala con el botón de arriba.")}</td></tr>`;
      return;
    }
    // Se puede quitar mientras no esté Finalizada (egresado) ni ya quitada
    const quitable = c => !["finalizado", "eliminado", "inactivo"].includes((c.estado || "").toLowerCase());
    tbody.innerHTML = carreras.map(c => `
      <tr>
        <td>${chipCarrera(c)}</td>
        <td>${chipEstadoCursada(c.estado)}</td>
        <td class="num">${c.anio_ingreso ?? "—"}</td>
        <td class="acciones-fila">${quitable(c)
          ? `<button type="button" class="btn btn-danger-soft btn-sm btn-quitar-carrera" data-id="${c.id_carrera}" data-nombre="${escaparHtml(c.descripcion)}">Quitar carrera</button>`
          : ""}</td>
      </tr>`).join("");
    tbody.querySelectorAll(".btn-quitar-carrera").forEach(btn => {
      btn.addEventListener("click", async () => {
        const r = await quitarCarrera(editarId, btn.dataset.id, btn.dataset.nombre);
        if (!r) return;
        const resp = await authFetch(`${API}/alumnos/${editarId}/`);
        if (resp && resp.ok) renderCarrerasAlumno((await resp.json()).carreras || []);
      });
    });
  }

  // "Agregar carrera" abre el modal de la grilla de Alumnos. Si hay cambios
  // sin guardar en el formulario, se avisa antes de salir.
  let formModificado = false;
  if (modoEditar) {
    form.addEventListener("input",  () => { formModificado = true; });
    form.addEventListener("change", () => { formModificado = true; });
    document.getElementById("btnAgregarCarreraForm")?.addEventListener("click", async () => {
      if (formModificado) {
        const ok = await showConfirm(
          "Tenés cambios sin guardar en el formulario. Si seguís, se van a perder.",
          "Agregar carrera",
          { aceptar: "Salir sin guardar" }
        );
        if (!ok) return;
      }
      window.location.href = `/alumnos/alumnos/?agregar_carrera=${editarId}`;
    });
  }

  // ===========================
  // PRECARGAR DATOS EN MODO EDICIÓN
  // ===========================
  async function cargarDatosAlumno(id) {
    try {
      const resp = await authFetch(`${API}/alumnos/${id}/`);
      if (!resp || !resp.ok) return;
      const alumno = await resp.json();
      alumnoEditando = alumno;

      // Datos personales
      form.querySelector('[name="nombre"]').value          = alumno.nombre          || "";
      form.querySelector('[name="apellido"]').value        = alumno.apellido        || "";
      form.querySelector('[name="dni"]').value             = alumno.dni             || "";
      form.querySelector('[name="cuit"]').value            = alumno.cuit            || "";
      form.querySelector('[name="fecha_nacimiento"]').value = alumno.fecha_nacimiento || "";
      form.querySelector('[name="genero"]').value          = alumno.genero          || "";
      const legajoEl = form.querySelector('[name="legajo"]');
      if (legajoEl) legajoEl.value = alumno.legajo || "";
      legajoEditadoManual = true; // No generar legajo automático
      renderCarrerasAlumno(alumno.carreras || []);

      // Contacto
      form.querySelector('[name="direccion"]').value  = alumno.direccion  || "";
      form.querySelector('[name="numero"]').value     = alumno.numero     || "";
      form.querySelector('[name="departamento"]').value = alumno.departamento || "";
      form.querySelector('[name="piso"]').value       = alumno.piso       || "";
      form.querySelector('[name="prefijo"]').value    = alumno.prefijo    || "";
      form.querySelector('[name="telefono"]').value   = alumno.telefono   || "";
      form.querySelector('[name="email"]').value      = alumno.email      || "";
      // Otros datos (ALU-23)
      for (const campo of ["nacionalidad", "telefono_alternativo", "contacto_emergencia", "telefono_emergencia", "observaciones"]) {
        const el = form.querySelector(`[name="${campo}"]`);
        if (el) el.value = alumno[campo] || "";
      }

      // Provincia y localidad del alumno (ERR-006: antes se cargaban siempre
      // las localidades de la provincia por defecto y, si el alumno era de
      // otra, al guardar se perdían provincia y localidad).
      await cargarProvincias(alumno.provincia || null, alumno.ciudad || null);

    } catch (err) {
      console.error("Error cargando datos del alumno:", err);
    }
  }

  // ===========================
  // ERRORES
  // ===========================
  function limpiarErrores() {
    document.querySelectorAll(".error-msg").forEach(e => e.innerText = "");
    document.querySelectorAll(".field").forEach(f => f.classList.remove("has-error"));
  }

  function setError(name, msg) {
    const span    = document.getElementById("error-" + name);
    const input   = form.querySelector(`[name="${name}"]`);
    if (!input) return;
    const wrapper = input.closest(".field");
    if (span) span.innerText = msg;
    if (wrapper) wrapper.classList.add("has-error");
  }

  function limpiarErrorCampo(name) {
    const span    = document.getElementById("error-" + name);
    const input   = form.querySelector(`[name="${name}"]`);
    if (!input) return;
    const wrapper = input.closest(".field");
    if (span)    span.innerText = "";
    if (wrapper) wrapper.classList.remove("has-error");
  }

  // ===========================
  // MODAL DNI — alumno existente
  // ===========================
  let alumnoEncontrado = null;

  async function mostrarModalDNI(alumno) {
    alumnoEncontrado = alumno;
    const modal = document.getElementById("dni-modal");
    if (!modal) return;

    document.getElementById("dni-alumno-info").innerHTML = `
      <p><strong>${escaparHtml(alumno.apellido)}, ${escaparHtml(alumno.nombre)}</strong></p>
      <p class="helper">DNI ${escaparHtml(alumno.dni)} · Legajo ${escaparHtml(alumno.legajo || "—")} · ${escaparHtml(alumno.email || "sin correo")}</p>`;

    const carreras = alumno.carreras || [];
    document.getElementById("carreras-actuales-lista").innerHTML = carreras.length
      ? carreras.map(c => chipCarrera({ ...c, descripcion: `${c.descripcion} · ${c.estado || (c.activa ? "Activa" : "Inactiva")}` })).join("")
      : `<p class="helper">Todavía no cursa ninguna carrera.</p>`;

    const idsActuales = carreras.map(c => c.id_carrera);
    const respCarreras = await authFetch(`${API}/carreras/?activas=1`);
    const todasCarreras = respCarreras && respCarreras.ok ? await respCarreras.json() : [];
    const disponibles = todasCarreras.filter(c => !idsActuales.includes(c.id_carrera));

    const seccionAgregar = modal.querySelector(".agregar-carrera-section");
    const btnAgregar = document.getElementById("agregar-carrera-btn");
    const msgEl = document.getElementById("msgAgregarCarrera");
    msgEl.hidden = true;
    if (!disponibles.length) {
      seccionAgregar.hidden = true;
      btnAgregar.hidden = true;
      msgEl.className = "aviso aviso-info";
      msgEl.textContent = "Ya está inscripto en todas las carreras abiertas.";
      msgEl.hidden = false;
    } else {
      seccionAgregar.hidden = false;
      btnAgregar.hidden = false;
      cargarCarreras("nueva-carrera-select", idsActuales);
      cargarAniosIngreso("nueva-carrera-anio");
    }
    modal.style.display = "flex";
  }

  function avisoModalDNI(texto, tipo) {
    const msg = document.getElementById("msgAgregarCarrera");
    msg.className = "aviso " + (tipo === "ok" ? "aviso-ok" : "aviso-error");
    msg.textContent = texto;
    msg.hidden = false;
  }

  document.getElementById("ver-ficha-btn")?.addEventListener("click", () => {
    if (alumnoEncontrado) window.location.href = `/alumnos/${alumnoEncontrado.id_alumno}/`;
  });

  function cerrarModalDNI() {
    document.getElementById("dni-modal").style.display = "none";
    alumnoEncontrado = null;
  }
  document.getElementById("cerrar-modal-btn")?.addEventListener("click", cerrarModalDNI);
  document.getElementById("cerrar-modal-x")?.addEventListener("click", cerrarModalDNI);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && document.getElementById("dni-modal").style.display === "flex") cerrarModalDNI();
  });

  document.getElementById("agregar-carrera-btn")?.addEventListener("click", async () => {
    if (!alumnoEncontrado) return;

    const carreraId   = parseInt(document.getElementById("nueva-carrera-select").value);
    const anioIngreso = parseInt(document.getElementById("nueva-carrera-anio").value);
    const msg         = document.getElementById("msgAgregarCarrera");

    if (!carreraId)   { avisoModalDNI("Elegí la carrera."); return; }
    if (!anioIngreso) { avisoModalDNI("Elegí el año de ingreso."); return; }
    msg.hidden = true;

    const liberar = botonOcupado(document.getElementById("agregar-carrera-btn"), "Agregando…");
    try {
      const resp = await authFetch(`${API}/carreras-cursadas/`, {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          alumno:       alumnoEncontrado.id_alumno,
          carrera:      carreraId,
          id_estado:    1,
          anio_ingreso: anioIngreso,
        }),
      });

      if (resp && resp.ok) {
        const alta = await resp.json().catch(() => ({}));
        const r2 = await authFetch(`${API}/alumnos/${alumnoEncontrado.id_alumno}/`);
        if (r2 && r2.ok) await mostrarModalDNI(await r2.json());
        // CAR-07: la carrera se agregó, pero la cuota de inscripción no salió bien
        if (alta.aviso) avisoModalDNI("Carrera agregada. " + alta.aviso);
        else avisoModalDNI("Listo. Carrera agregada.", "ok");
      } else if (resp) {
        const err = await resp.json().catch(() => ({}));
        avisoModalDNI(err.detail || err.error || (err.non_field_errors || [])[0] || "No se pudo agregar la carrera.");
      }
    } catch (e) {
      avisoModalDNI("No se pudo conectar con el servidor.");
    } finally {
      liberar();
    }
  });

  // ===========================
  // MODAL INSCRIPCION
  // ===========================
  function mostrarModalInscripcion(alumnoId, carreraId, nombreAlumno, nombreCarrera) {
    const modal = document.getElementById("inscripcion-modal");
    if (!modal) return;
    document.getElementById("inscripcion-alumno-nombre").textContent  = nombreAlumno;
    document.getElementById("inscripcion-carrera-nombre").textContent = nombreCarrera;
    modal.style.display = "flex";

    document.getElementById("inscripcion-pagar-btn").onclick = () => {
      modal.style.display = "none";
      window.location.href = `/cobros/cobros/?alumno=${alumnoId}&carrera=${carreraId}`;
    };

    document.getElementById("inscripcion-despues-btn").onclick = () => {
      modal.style.display = "none";
      window.location.href = "/alumnos/alumnos/";
    };
  }

  // ===========================
  // VALIDACIÓN
  // ===========================
  // Al editar, la altura también es opcional (hay alumnos cargados sin ella)
  const CAMPOS_OPCIONALES = modoEditar
    ? ["genero", "departamento", "piso", "legajo", "numero", "cuit"]
    : ["genero", "departamento", "piso", "legajo", "cuit"];   // CUIT opcional (ALU-32)

  const FORMATOS_CAMPO = {
    dni:              { test: v => /^[0-9]{7,8}$/.test(v),   msg: "El DNI tiene 7 u 8 dígitos, sin puntos." },
    cuit:             { test: v => /^[0-9]{11}$/.test(v),    msg: "El CUIT tiene 11 dígitos, sin guiones." },
    email:            { test: v => /^\S+@\S+\.\S+$/.test(v), msg: "Revisá el correo: falta la @ o el dominio." },
    prefijo:          { test: v => /^[1-9][0-9]{1,3}$/.test(v), msg: "La característica va sin el 0: de 2 a 4 dígitos." },
    telefono:         { test: v => /^[1-9][0-9]{5,7}$/.test(v), msg: "El celular va sin la característica ni el 15: de 6 a 8 dígitos, sin 0 adelante." },
    numero:           { test: v => /^[0-9]+$/.test(v),       msg: "La altura va solo con números." },
    fecha_nacimiento: { test: v => new Date(v) < new Date(), msg: "Elegí una fecha anterior a hoy." },
  };

  function validarCampo(nombreCampo) {
    const input = form.querySelector(`[name="${nombreCampo}"]`);
    if (!input) return true;
    const valor = input.value.trim();

    if (!valor) {
      if (CAMPOS_OPCIONALES.includes(nombreCampo)) { limpiarErrorCampo(nombreCampo); return true; }
      setError(nombreCampo, "Completá este campo.");
      return false;
    }

    const regla = FORMATOS_CAMPO[nombreCampo];
    if (regla && !regla.test(valor)) {
      setError(nombreCampo, regla.msg);
      return false;
    }

    limpiarErrorCampo(nombreCampo);
    return true;
  }

  function validarPaso(campos) {
    let valido = true;
    campos.forEach(nombreCampo => {
      if (!validarCampo(nombreCampo)) valido = false;
    });
    return valido;
  }

  function validar() {
    limpiarErrores();

    // En modo edición no se validan los campos académicos
    const camposObligatorios = modoEditar
      ? ["nombre", "apellido", "dni", "cuit", "fecha_nacimiento", "direccion", "prefijo", "telefono", "email"]
      :["nombre", "apellido", "dni", "cuit", "fecha_nacimiento", "direccion", "numero", "prefijo", "telefono", "email", "id_carrera", "anio_ingreso"];

    return validarPaso(camposObligatorios);
  }

  // ===========================
  // SUBMIT
  // ===========================
  const btnGuardar = document.getElementById("btnGuardar");

  // Errores de validación del backend (DNI/CUIT/email/legajo repetidos, etc.):
  // se marcan en su campo y se lleva la vista al primero.
  function mostrarErroresServidor(error) {
    Object.entries(error || {}).forEach(([campo, msgs]) => {
      setError(campo, Array.isArray(msgs) ? msgs[0] : msgs);
    });
    irAlPrimerError();
    showAlert("No se pudo guardar. Revisá los datos marcados.", "error");
  }

  function irAlPrimerError() {
    const campo = form.querySelector(".field.has-error");
    if (!campo) return;
    campo.scrollIntoView({ behavior: "smooth", block: "center" });
    campo.querySelector("input, select")?.focus({ preventScroll: true });
  }

  form.addEventListener("submit", async e => {
    e.preventDefault();

    if (isSubmitting) return;
    isSubmitting = true;

    if (!validar()) { isSubmitting = false; irAlPrimerError(); return; }

    const liberarGuardar = botonOcupado(btnGuardar, "Guardando…");

    const data = Object.fromEntries(new FormData(form));
    ["direccion", "numero", "departamento", "piso"].forEach(campo => {
      if (!data[campo]) delete data[campo];
    });
    // Al editar, borrar altura/departamento/piso tiene que vaciarlos en la base (no dejar el anterior)
    if (modoEditar) {
      ["numero", "departamento", "piso"].forEach(campo => {
        if (!(campo in data)) data[campo] = null;
      });
    }
    // Legajo es único: vacío se manda como null (un "" repetido chocaría con otro alumno),
    // también en el alta — ahí el segundo alumno sin legajo terminaba en un 500.
    if ("legajo" in data && !data.legajo.trim()) data.legajo = null;
    if ("cuit" in data && !data.cuit.trim()) data.cuit = null;   // también único; ahora es opcional (ALU-32)
    delete data.provincia;
    if (data.id_carrera)   data.id_carrera   = parseInt(data.id_carrera);
    if (data.anio_ingreso) data.anio_ingreso  = parseInt(data.anio_ingreso);

    try {
      let response;

      if (modoEditar) {
        // PATCH — actualizar alumno existente
        // Preservar el estado actual del alumno al editar
        if (!data.id_estado && alumnoEditando?.estado_actual) {
          data.id_estado = alumnoEditando.estado_actual;
        }

        response = await authFetch(`${API}/alumnos/${editarId}/`, {
          method:  "PATCH",
          headers: { "Content-Type": "application/json" },
          body:    JSON.stringify(data),
        });

        if (response && response.ok) {
          localStorage.removeItem(DRAFT_KEY);
          showAlert("Listo. Datos del alumno guardados.", "success");
          setTimeout(() => window.location.href = `/alumnos/${editarId}/`, 1200);
        } else if (response) {
          mostrarErroresServidor(await response.json());
        }

      } else {
        // POST — crear alumno nuevo
        response = await authFetch(`${API}/alumnos/`, {
          method:  "POST",
          headers: { "Content-Type": "application/json" },
          body:    JSON.stringify(data),
        });

        if (response && response.ok) {
          localStorage.removeItem(DRAFT_KEY);
          const alumno = await response.json();
          const carreraSelect = document.getElementById("id_carrera");
          const nombreCarrera = carreraSelect?.options[carreraSelect.selectedIndex]?.text || "";
          mostrarModalInscripcion(
            alumno.id_alumno, data.id_carrera,
            `${alumno.apellido}, ${alumno.nombre}`, nombreCarrera
          );
        } else if (response) {
          mostrarErroresServidor(await response.json());
        }
      }

    } catch (err) {
      console.error("Error de conexión:", err);
      showAlert("No se pudo conectar con el servidor. Los datos siguen cargados: volvé a intentar.", "error");
    } finally {
      isSubmitting = false;
      liberarGuardar();
    }
  });

  // ===========================
  // VALIDACIÓN EN TIEMPO REAL
  // ===========================
  const emailInput = form.querySelector('[name="email"]');
  emailInput?.addEventListener("input", () => {
    const email = emailInput.value.trim();
    clearTimeout(emailTimeout);
    if (!/^\S+@\S+\.\S+$/.test(email)) return;
    emailTimeout = setTimeout(async () => {
      // estado=all: también los dados de baja (ERR-004; el servidor igual lo rechaza)
      const response = await authFetch(`${API}/alumnos/?estado=all&email=${encodeURIComponent(email)}`);
      if (!response) return;
      const alumnos  = await response.json();
      if (Array.isArray(alumnos) && alumnos.length > 0) {
        // En modo edición ignorar si el email es del mismo alumno
        if (modoEditar && alumnos[0].id_alumno === parseInt(editarId)) return;
        setError("email", "Ya hay otro alumno con ese correo.");
      } else {
        limpiarErrorCampo("email");
      }
    }, 400);
  });

  // Solo verificar DNI duplicado en modo alta
  if (!modoEditar) {
    dniInput?.addEventListener("input", () => {
      const dni = dniInput.value.trim();
      clearTimeout(dniTimeout);
      if (!/^[0-9]{8}$/.test(dni)) return;
      dniTimeout = setTimeout(async () => {
        const response = await authFetch(`${API}/alumnos/?estado=all&dni=${dni}`);
        if (!response) return;
        const alumnos  = await response.json();
        if (Array.isArray(alumnos) && alumnos.length > 0) {
          mostrarModalDNI(alumnos[0]);
        }
      }, 400);
    });
  }

  // ===========================
  // INICIALIZAR
  // ===========================
  if (modoEditar) {
    await cargarDatosAlumno(editarId);
    formModificado = false; // la precarga (provincia/localidad) no cuenta como cambio del usuario
  } else {
    await cargarProvincias();
    cargarCarreras();
    cargarAniosIngreso();
  }
});