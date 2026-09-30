document.addEventListener("DOMContentLoaded", async () => {

  if (!window.getToken()) { window.logout(); return; }

  const API               = "http://127.0.0.1:8000/api";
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

  // Título y botón volver
  if (modoEditar) {
    const h1 = document.getElementById("formTitulo");
    if (h1) h1.textContent = "Editar Alumno";
  }
  document.getElementById("btnVolver")?.addEventListener("click", () => {
    if (history.length > 1) history.back();
    else window.location.href = "/alumnos/alumnos/";
  });

  // ===========================
  // WIZARD (pasos del formulario)
  // ===========================
  // En modo edición el paso Académico muestra el legajo (editable) y las
  // carreras que cursa (solo lectura). Los campos de carrera/año del alta se
  // sacan del DOM: cambiar la carrera desde acá borraría la cursada vieja
  // (ver AlumnoSerializer.update) y un alumno puede cursar varias.
  if (modoEditar) {
    document.querySelectorAll("#pasoAcademico .solo-alta").forEach(el => el.remove());
    document.getElementById("academicoEdicion").hidden = false;
    // Al editar, la altura no es obligatoria: se saca el asterisco del label
    document.getElementById("requiredNumero")?.remove();
  }

  const pasos   = Array.from(form.querySelectorAll(".form-step"));
  const stepper = Array.from(document.querySelectorAll(".form-stepper-step"));
  const btnAtras     = document.getElementById("btnAtras");
  const btnSiguiente = document.getElementById("btnSiguiente");

  const CAMPOS_POR_PASO = [
    ["nombre", "apellido", "dni", "cuit", "fecha_nacimiento", "genero"],
    ["provincia", "ciudad", "direccion", "numero", "departamento", "piso", "prefijo", "telefono", "email"],
    ["legajo", "id_carrera", "anio_ingreso"],
  ];

  let pasoActual = 0;

  function irAPaso(indice) {
    pasos.forEach((p, i) => p.classList.toggle("active", i === indice));
    stepper.forEach((s, i) => {
      s.classList.toggle("active", i === indice);
      s.classList.toggle("done", i < indice);
    });
    pasoActual = indice;

    if (btnAtras) btnAtras.style.display = indice === 0 ? "none" : "";
    const esUltimoPaso = indice === pasos.length - 1;
    if (btnSiguiente) btnSiguiente.style.display = esUltimoPaso ? "none" : "";
    if (btnGuardar)   btnGuardar.style.display   = esUltimoPaso ? "" : "none";

    form.closest(".form-page")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  btnAtras?.addEventListener("click", () => {
    if (pasoActual > 0) irAPaso(pasoActual - 1);
  });

  btnSiguiente?.addEventListener("click", () => {
    if (validarPaso(CAMPOS_POR_PASO[pasoActual] || [])) {
      irAPaso(pasoActual + 1);
    }
  });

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
        case "telefono": if (/^[0-9]{6,15}$/.test(value))  limpiarErrorCampo("telefono"); break;
        default:         if (value !== "")                  limpiarErrorCampo(name);       break;
      }
    });
  });

  // ===========================
  // BLUR VALIDATION
  // ===========================
  const blurRules = [
    { name: "nombre",           test: v => v.length >= 2,                         msg: "Ingresá el nombre" },
    { name: "apellido",         test: v => v.length >= 2,                         msg: "Ingresá el apellido" },
    { name: "cuit",             test: v => /^[0-9]{11}$/.test(v),               msg: "Debe tener 11 dígitos sin guiones" },
    { name: "fecha_nacimiento", test: v => v !== "" && new Date(v) < new Date(),  msg: "Fecha inválida" },
    { name: "direccion",        test: v => v.length >= 2,                         msg: "Ingresá la dirección" },
    { name: "numero",           test: v => /^[0-9]+$/.test(v),                   msg: "Solo números" },
    { name: "prefijo",          test: v => /^[0-9]{2,5}$/.test(v),              msg: "Prefijo inválido (2-5 dígitos)" },
    { name: "telefono",         test: v => /^[0-9]{6,10}$/.test(v),             msg: "Teléfono inválido" },
  ];

  blurRules.forEach(({ name, test, msg }) => {
    const input = form.querySelector(`[name="${name}"]`);
    if (!input) return;
    input.addEventListener("blur", () => {
      const value = input.value.trim();
      if (value === "" && CAMPOS_OPCIONALES.includes(name)) {
        limpiarErrorCampo(name);
      } else if (value === "") {
        setError(name, "Campo obligatorio");
      } else if (!test(value)) {
        setError(name, msg);
      } else {
        limpiarErrorCampo(name);
      }
    });
    input.addEventListener("focus", () => limpiarErrorCampo(name));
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
    previewTel.textContent = (pre && tel) ? `(${pre}) ${tel}` : "ejemplo: 641684";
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
    banner.style.cssText = [
      "background:var(--color-warning-light)", "border:1px solid var(--color-warning)", "border-radius:8px",
      "padding:10px 16px", "margin-bottom:1rem", "display:flex",
      "align-items:center", "justify-content:space-between",
      "font-size:0.875rem", "color:var(--color-warning-dark)",
    ].join(";");
    banner.innerHTML = `
      <span>Hay un borrador guardado. ¿Querés restaurarlo?</span>
      <div style="display:flex;gap:8px;">
        <button type="button" id="draft-restaurar" style="background:var(--color-warning);color:#fff;border:none;border-radius:6px;padding:4px 12px;cursor:pointer;font-weight:700;font-size:0.82rem;">Restaurar</button>
        <button type="button" id="draft-descartar" style="background:transparent;border:none;color:var(--color-warning-dark);cursor:pointer;font-size:0.82rem;text-decoration:underline;">Descartar</button>
      </div>`;
    form.insertBefore(banner, form.firstChild);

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
    let opts = '<option value="" disabled hidden></option>';
    for (let y = anioActual - 6; y <= anioActual + 1; y++) {
      opts += `<option value="${y}">${y}</option>`;
    }
    select.innerHTML = opts;
    if (!selectId) select.value = anioActual;
  }

  // ===========================
  // PROVINCIAS Y LOCALIDADES
  // ===========================
  async function cargarProvincias(provinciaSeleccionada = null) {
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
      await cargarLocalidades(provId);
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
    select.innerHTML = `<option value="" selected disabled hidden>Seleccionar</option>`;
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
  function escaparHtml(t) {
    const d = document.createElement("div");
    d.textContent = t ?? "";
    return d.innerHTML;
  }

  function chipEstadoCursada(estado) {
    const e = (estado || "").toLowerCase();
    const clase = e === "activo" ? "estado-activo"
                : (e === "inactivo" || e === "eliminado") ? "estado-inactivo"
                : "estado-neutro";
    return `<span class="chip chip-estado-cursada ${clase}"><span class="dot"></span>${escaparHtml(estado || "—")}</span>`;
  }

  function renderCarrerasAlumno(carreras) {
    const tbody = document.querySelector("#tablaCarrerasAlumno tbody");
    if (!tbody) return;
    if (!carreras.length) {
      tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;padding:1.5rem;color:var(--text-muted);">No cursa ninguna carrera.</td></tr>`;
      return;
    }
    // Se puede quitar mientras no esté Finalizada (egresado) ni ya quitada
    const quitable = c => !["finalizado", "eliminado", "inactivo"].includes((c.estado || "").toLowerCase());
    tbody.innerHTML = carreras.map(c => `
      <tr>
        <td><span class="chip chip-carrera"><span class="dot" style="background:${escaparHtml(c.color || "var(--text-muted)")}"></span>${escaparHtml(c.descripcion)}</span></td>
        <td>${chipEstadoCursada(c.estado)}</td>
        <td>${c.anio_ingreso ?? "—"}</td>
        <td class="acciones-col">${quitable(c)
          ? `<button type="button" class="btn-quitar-carrera" data-id="${c.id_carrera}" data-nombre="${escaparHtml(c.descripcion)}" title="Quitar carrera">
               <span class="material-icons">remove_circle_outline</span>
             </button>`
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
          "Agregar carrera"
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

      // Provincia y localidad — cargar correctamente
      await cargarProvincias();
      if (alumno.ciudad) {
        localidadSelect.value = alumno.ciudad;
      }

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
      <div class="nombre-alumno">${alumno.apellido}, ${alumno.nombre}</div>
      <div class="dato-alumno">DNI: ${alumno.dni}</div>
      <div class="dato-alumno">Legajo: ${alumno.legajo || "—"}</div>
      <div class="dato-alumno">Email: ${alumno.email || "—"}</div>
    `;

    const carreras = alumno.carreras || [];
    const listaEl  = document.getElementById("carreras-actuales-lista");

    if (carreras.length === 0) {
      listaEl.innerHTML = `<span style="color:var(--text-muted); font-size:0.85rem;">Sin carreras registradas.</span>`;
    } else {
      listaEl.innerHTML = carreras.map(c => {
        return `
          <span class="carrera-chip" style="background:${c.color || '#1E3A8A'}; color:#fff;">
            ${c.descripcion}
            <span style="opacity:0.75; font-weight:400;">${c.activa ? "Activa" : "Inactiva"}</span>
          </span>
        `;
      }).join("");
    }

const idsActuales = carreras.map(c => c.id_carrera);

// Verificar si hay carreras disponibles para agregar
const respCarreras = await authFetch(`${API}/carreras/?activas=1`);
const todasCarreras = respCarreras ? await respCarreras.json() : [];
const disponibles = todasCarreras.filter(c => !idsActuales.includes(c.id_carrera));

const seccionAgregar = document.querySelector(".agregar-carrera-section");

if (disponibles.length === 0) {
  seccionAgregar.innerHTML = `
    <p style="color:var(--text-muted); font-size:0.88rem; text-align:center; padding:0.5rem 0;">
      El alumno ya está inscripto en todas las carreras disponibles.
    </p>
  `;
  const btnAgregar = document.getElementById("agregar-carrera-btn");
  if (btnAgregar) btnAgregar.style.display = "none";
} else {
  cargarCarreras("nueva-carrera-select", idsActuales);
  cargarAniosIngreso("nueva-carrera-anio");
  const btnAgregar = document.getElementById("agregar-carrera-btn");
  if (btnAgregar) btnAgregar.style.display = "";
}

const msgEl = document.getElementById("msgAgregarCarrera");
if (msgEl) msgEl.innerHTML = "";
modal.style.display = "flex";
  }

  document.getElementById("ver-ficha-btn")?.addEventListener("click", () => {
    if (alumnoEncontrado) window.location.href = `/alumnos/${alumnoEncontrado.id_alumno}/`;
  });

  document.getElementById("cerrar-modal-btn")?.addEventListener("click", () => {
    const modal = document.getElementById("dni-modal");
    if (modal) modal.style.display = "none";
    alumnoEncontrado = null;
  });

  document.getElementById("agregar-carrera-btn")?.addEventListener("click", async () => {
    if (!alumnoEncontrado) return;

    const carreraId   = parseInt(document.getElementById("nueva-carrera-select").value);
    const anioIngreso = parseInt(document.getElementById("nueva-carrera-anio").value);
    const msg         = document.getElementById("msgAgregarCarrera");

    if (!carreraId)   { msg.innerHTML = `<span style="color:var(--color-danger);">Seleccioná una carrera.</span>`;       return; }
    if (!anioIngreso) { msg.innerHTML = `<span style="color:var(--color-danger);">Seleccioná el año de ingreso.</span>`; return; }

    const btn = document.getElementById("agregar-carrera-btn");
    btn.disabled = true;
    msg.innerHTML = `<span style="color:var(--text-muted);">Guardando...</span>`;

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
        msg.innerHTML = `<span style="color:var(--color-success-dark);">Carrera agregada correctamente.</span>`;
        setTimeout(async () => {
          const r2 = await authFetch(`${API}/alumnos/${alumnoEncontrado.id_alumno}/`);
          if (r2 && r2.ok) {
            alumnoEncontrado = await r2.json();
            mostrarModalDNI(alumnoEncontrado);
            document.getElementById("msgAgregarCarrera").innerHTML =
              `<span style="color:var(--color-success-dark);">Carrera agregada correctamente.</span>`;
          }
        }, 800);
      } else if (resp) {
        const err = await resp.json();
        msg.innerHTML = `<span style="color:var(--color-danger);">${err.detail || err.error || "No se pudo agregar la carrera."}</span>`;
      }
    } catch (e) {
      msg.innerHTML = `<span style="color:var(--color-danger);">Error de conexión.</span>`;
    } finally {
      btn.disabled = false;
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
    ? ["genero", "departamento", "piso", "legajo", "numero"]
    : ["genero", "departamento", "piso", "legajo"];

  const FORMATOS_CAMPO = {
    dni:              { test: v => /^[0-9]{7,8}$/.test(v),   msg: "Debe tener 7 u 8 dígitos" },
    cuit:             { test: v => /^[0-9]{11}$/.test(v),    msg: "Debe tener 11 dígitos sin guiones" },
    email:            { test: v => /^\S+@\S+\.\S+$/.test(v), msg: "Correo inválido" },
    prefijo:          { test: v => /^[0-9]{2,5}$/.test(v),   msg: "Prefijo inválido" },
    telefono:         { test: v => /^[0-9]{6,15}$/.test(v),  msg: "Teléfono inválido" },
    numero:           { test: v => /^[0-9]+$/.test(v),       msg: "Solo números" },
    fecha_nacimiento: { test: v => new Date(v) < new Date(), msg: "Fecha inválida" },
  };

  function validarCampo(nombreCampo) {
    const input = form.querySelector(`[name="${nombreCampo}"]`);
    if (!input) return true;
    const valor = input.value.trim();

    if (!valor) {
      if (CAMPOS_OPCIONALES.includes(nombreCampo)) { limpiarErrorCampo(nombreCampo); return true; }
      setError(nombreCampo, "Campo obligatorio");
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

  form.addEventListener("submit", async e => {
    e.preventDefault();

    // Si el Enter en un input dispara el submit implícito del navegador
    // estando en un paso intermedio, avanzar en vez de enviar.
    if (pasoActual !== pasos.length - 1) {
      btnSiguiente?.click();
      return;
    }

    if (isSubmitting) return;
    isSubmitting = true;

    if (!validar()) { isSubmitting = false; return; }

    if (btnGuardar) { btnGuardar.textContent = "Guardando..."; btnGuardar.disabled = true; }

    const data = Object.fromEntries(new FormData(form));
    ["direccion", "numero", "departamento", "piso"].forEach(campo => {
      if (!data[campo]) delete data[campo];
    });
    // Al editar, borrar la altura tiene que vaciarla en la base (no dejar la anterior)
    if (modoEditar && !("numero" in data)) data.numero = null;
    // Legajo es único: vacío se manda como null (un "" repetido chocaría con otro alumno)
    if (modoEditar && "legajo" in data && !data.legajo.trim()) data.legajo = null;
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
          showAlert("Datos actualizados correctamente", "success");
          setTimeout(() => window.location.href = `/alumnos/${editarId}/`, 1200);
        } else if (response) {
          const error = await response.json();
          if (error.email) setError("email", error.email[0]);
          if (error.dni)   setError("dni",   error.dni[0]);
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
          const error = await response.json();
          if (error.email) setError("email", error.email[0]);
          if (error.dni)   setError("dni",   error.dni[0]);
        }
      }

    } catch (err) {
      console.error("Error de conexión:", err);
    } finally {
      isSubmitting = false;
      if (btnGuardar) { btnGuardar.textContent = "Guardar"; btnGuardar.disabled = false; }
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
      const response = await authFetch(`${API}/alumnos/?email=${email}`);
      if (!response) return;
      const alumnos  = await response.json();
      if (Array.isArray(alumnos) && alumnos.length > 0) {
        // En modo edición ignorar si el email es del mismo alumno
        if (modoEditar && alumnos[0].id_alumno === parseInt(editarId)) return;
        setError("email", "Ya existe un alumno con este correo");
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
        const response = await authFetch(`${API}/alumnos/?dni=${dni}`);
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
  irAPaso(0);
});