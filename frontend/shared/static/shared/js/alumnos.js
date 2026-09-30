// Auth global desde auth.js (cargado en base.html)

document.addEventListener("DOMContentLoaded", () => {

  if (!getToken()) { logout(); return; }

  const API = "http://127.0.0.1:8000/api";

  let filtroEstado   = "1";  // por defecto solo activos
  let filtroCarrera  = "all";
  let filtroBusqueda = "";
  let searchTimeout  = null;

  // ===============================
  // AVATAR CON INICIALES
  // ===============================
  const AVATAR_COLORS = [
    ["#e0f2fe","#0369a1"], ["#dcfce7","#16a34a"], ["#ede9fe","#7c3aed"],
    ["#fef3c7","#d97706"], ["#fce7f3","#db2777"], ["#fee2e2","#dc2626"],
    ["#f0fdf4","#15803d"], ["#eff6ff","#1d4ed8"],
  ];

  function avatarColor(texto) {
    let h = 0;
    for (let i = 0; i < texto.length; i++) h = texto.charCodeAt(i) + ((h << 5) - h);
    return AVATAR_COLORS[Math.abs(h) % AVATAR_COLORS.length];
  }

  function renderAvatar(nombre, apellido) {
    const ini  = ((apellido?.[0] ?? "") + (nombre?.[0] ?? "")).toUpperCase();
    const [bg, color] = avatarColor((apellido + nombre).toLowerCase());
    return `<div style="width:36px; height:36px; border-radius:50%; background:${bg};
      color:${color}; font-size:0.78rem; font-weight:800;
      display:flex; align-items:center; justify-content:center;
      flex-shrink:0; letter-spacing:0.03em;">${ini}</div>`;
  }

  // ===============================
  // FORMATEO VISUAL
  // ===============================
  // Chip neutro (mismo gris para todas las carreras) + puntito del color
  // propio de la carrera — evita que una fila con varias carreras de
  // colores distintos se vea "ruidosa" (se probó fondo sólido de color
  // antes; quedaba demasiado cargado con varias carreras en pantalla).
  function formatearChipCarreras(carreras) {
    if (!carreras || carreras.length === 0) return "-";
    return carreras.map(c => {
      if (!c.color) return `<span class="chip chip-carrera">${c.descripcion}</span>`;
      return `<span class="chip chip-carrera">
        <span class="dot" style="background:${c.color}"></span>${c.descripcion}
      </span>`;
    }).join(" ");
  }

  const ESTADOS_PALETA = {
    "activo":   { bg: "#E8F5E9", text: "#2E7D32" },
    "inactivo": { bg: "#FFEBEE", text: "#C62828" },
    "baja":     { bg: "#FFF3E0", text: "#EF6C00" },
  };

  function formatearChipEstado(estado) {
    if (!estado) return "-";
    const c = ESTADOS_PALETA[estado.toLowerCase()] || { bg: "#E0E0E0", text: "#424242" };
    return `<span class="chip" style="background:${c.bg}; color:${c.text}">
      <span class="dot" style="background:${c.text}"></span>${estado}
    </span>`;
  }

  // ===============================
  // TABLA + PAGINACIÓN
  // ===============================
  let alumnosData  = [];
  // Paginador global (shared/js/paginador.js), barra compacta como pie de tabla
  const pager = crearPaginador(document.getElementById("paginador"), {
    porPagina:    20,
    etiqueta:     "alumnos",
    claveStorage: "alumnos",
    onChange:     () => mostrarPagina(),
  });

  async function cargarAlumnos() {
    const tbody = document.querySelector("#tablaAlumnos tbody");
    if (tbody) tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;padding:2rem;color:var(--text-muted);">Cargando...</td></tr>`;

    let url = `${API}/alumnos/?`;
    // "Todos" se manda explícito: sin el parámetro, el backend devuelve solo
    // activos (el filtro "Todos" nunca mostraba los inactivos).
    url += `estado=${filtroEstado}&`;
    if (filtroCarrera !== "all") url += `carrera=${filtroCarrera}&`;
    if (filtroBusqueda)          url += `search=${encodeURIComponent(filtroBusqueda)}&`;

    const res = await authFetch(url);
    if (!res) return;
    const data = await res.json();
    if (!Array.isArray(data)) return;

    alumnosData  = data;
    ordenarDatos();
    pager.irA(1);
    mostrarPagina();
  }

  // ===============================
  // ORDEN POR COLUMNA (componente global shared/js/ordenador.js, modo manual)
  // ===============================
  // Se ordenan TODOS los resultados ya traídos (no solo la página visible).
  let ordenCampo = null;
  let ordenAsc   = true;

  function primeraCarrera(a) {
    return a.carreras?.[0] ?? { descripcion: a.carrera_nombre, estado: a.estado_nombre };
  }

  const CLAVES_ORDEN = {
    nombre:  a => `${a.apellido ?? ""} ${a.nombre ?? ""}`,
    carrera: a => primeraCarrera(a).descripcion ?? "",
    estado:  a => (a.carreras?.some(c => c.activa) ? "Activo" : primeraCarrera(a).estado) ?? "",
  };

  function ordenarDatos() {
    const clave = CLAVES_ORDEN[ordenCampo];
    if (!clave) return;
    // Primero por nombre (desempate), después por la columna elegida (orden estable)
    alumnosData = ordenarPor(ordenarPor(alumnosData, CLAVES_ORDEN.nombre, true), clave, ordenAsc);
  }

  habilitarOrden(document.getElementById("tablaAlumnos"), {
    onOrden: (campo, asc) => {
      ordenCampo = campo;
      ordenAsc   = asc;
      ordenarDatos();
      pager.irA(1);
      mostrarPagina();
    },
  });

  function mostrarPagina() {
    const tbody = document.querySelector("#tablaAlumnos tbody");
    if (!tbody) return;
    tbody.innerHTML = "";

    pager.setTotal(alumnosData.length);
    const pag = pager.recortar(alumnosData);

    if (!pag.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="5" style="text-align:center;padding:3rem;color:var(--text-muted);">
            <span class="material-icons" style="font-size:2.5rem;display:block;margin-bottom:0.5rem;opacity:0.4;">person_off</span>
            Sin alumnos para mostrar.
          </td>
        </tr>`;
      return;
    }

    pag.forEach(alumno => {
      const tr = document.createElement("tr");

      const carreras = alumno.carreras && alumno.carreras.length > 0
        ? alumno.carreras
        : [{ descripcion: alumno.carrera_nombre, color: alumno.carrera_color }];

      // Estado del alumno: "Activo" si cursa alguna carrera activa; si no, el
      // de su primera carrera (antes se miraba solo la primera, aunque otra
      // estuviera activa).
      const estadoNombre = alumno.carreras && alumno.carreras.length > 0
        ? (alumno.carreras.some(c => c.activa) ? "Activo" : alumno.carreras[0].estado)
        : alumno.estado_nombre;

      const esActivo = estadoNombre?.toLowerCase() === "activo";

      tr.style.cursor = "pointer";
      tr.dataset.id   = alumno.id_alumno;

      tr.innerHTML = `
        <td style="padding-right:0; width:48px;">${renderAvatar(alumno.nombre, alumno.apellido)}</td>
        <td>
          ${alumno.apellido}, ${alumno.nombre}
          <br><span style="font-size:0.78rem; color:var(--text-muted); font-weight:400;">DNI ${alumno.dni ?? ''}</span>
        </td>
        <td>${formatearChipCarreras(carreras)}</td>
        <td>${formatearChipEstado(estadoNombre)}</td>
        <td class="acciones-col">
          <div style="position:relative; display:inline-block;">
            <button class="btn-menu-alumno" data-id="${alumno.id_alumno}">
              ⋮
            </button>
            <div class="dropdown-menu-alumno hidden" data-id="${alumno.id_alumno}">

              <button class="menu-item-alumno btn-ver-ficha" data-id="${alumno.id_alumno}">
                <span class="material-icons">person</span>
                Ver ficha
              </button>

              <button class="menu-item-alumno btn-cobros" data-id="${alumno.id_alumno}">
                <span class="material-icons">payments</span>
                Ir a cobros
              </button>

              <button class="menu-item-alumno btn-editar" data-id="${alumno.id_alumno}">
                <span class="material-icons">edit</span>
                Editar datos
              </button>

              <button class="menu-item-alumno btn-agregar-carrera" data-id="${alumno.id_alumno}">
                <span class="material-icons">school</span>
                Agregar carrera
              </button>

              <div class="menu-item-alumno-separador"></div>

              <button class="menu-item-alumno btn-cambiar-estado ${esActivo ? 'danger' : 'success'}"
                data-id="${alumno.id_alumno}"
                data-estado="${estadoNombre}">
                <span class="material-icons">${esActivo ? 'block' : 'check_circle'}</span>
                ${esActivo ? 'Dar de baja' : 'Reactivar'}
              </button>

            </div>
          </div>
        </td>
      `;

      tbody.appendChild(tr);
    });

  }

  // ===============================
  // CLICK EN FILA → ir a ficha
  // ===============================
  document.addEventListener("click", e => {
    const fila = e.target.closest("#tablaAlumnos tbody tr");
    if (!fila) return;
    // Si el click fue en el menú tres puntos o dentro del dropdown, no navegar
    if (e.target.closest(".btn-menu-alumno") || e.target.closest(".dropdown-menu-alumno")) return;
    const id = fila.dataset.id;
    if (id) window.location.href = `/alumnos/${id}/`;
  });

  // ===============================
  // MENÚ TRES PUNTOS
  // ===============================
  document.addEventListener("click", e => {
    if (!e.target.closest(".btn-menu-alumno") && !e.target.closest(".dropdown-menu-alumno")) {
      document.querySelectorAll(".dropdown-menu-alumno").forEach(m => m.classList.add("hidden"));
    }
  });

  document.addEventListener("click", e => {
    const btnMenu = e.target.closest(".btn-menu-alumno");
    if (!btnMenu) return;
    e.stopPropagation();

    const id       = btnMenu.dataset.id;
    const dropdown = document.querySelector(`.dropdown-menu-alumno[data-id="${id}"]`);

    document.querySelectorAll(".dropdown-menu-alumno").forEach(m => {
      if (m !== dropdown) m.classList.add("hidden");
    });

    if (dropdown.classList.contains("hidden")) {
      // Sacar "hidden" ANTES de leer offsetWidth: mientras tiene display:none
      // offsetWidth siempre da 0, lo que posicionaba el menú fuera de pantalla.
      // El menú es position:fixed → coordenadas de la ventana, SIN sumar el
      // scroll (sumarlo lo mandaba fuera de pantalla con la página scrolleada).
      // Si no entra abajo, se abre hacia arriba.
      dropdown.classList.remove("hidden");
      const rect = btnMenu.getBoundingClientRect();
      let left = rect.right - dropdown.offsetWidth;
      let top  = rect.bottom + 4;
      if (left + dropdown.offsetWidth > window.innerWidth - 8) left = window.innerWidth - dropdown.offsetWidth - 8;
      if (top + dropdown.offsetHeight > window.innerHeight - 8) top = rect.top - dropdown.offsetHeight - 4;
      dropdown.style.left = `${Math.max(8, left)}px`;
      dropdown.style.top  = `${Math.max(8, top)}px`;
    } else {
      dropdown.classList.add("hidden");
    }
  });

  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-ver-ficha");
    if (!btn) return;
    window.location.href = `/alumnos/${btn.dataset.id}/`;
  });

  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-cobros");
    if (!btn) return;
    window.location.href = `/cobros/cobros/?alumno=${btn.dataset.id}`;
  });

  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-editar");
    if (!btn) return;
    window.location.href = `/alumnos/alumnos/nuevo/?editar=${btn.dataset.id}`;
  });

  // ===============================
  // MODAL AGREGAR CARRERA (sin salir de la grilla)
  // ===============================
  let acAlumnoActual = null;

  function acCargarAniosIngreso() {
    const select = document.getElementById("ac-nueva-carrera-anio");
    const anioActual = new Date().getFullYear();
    let opts = '<option value="" disabled selected>Año de ingreso</option>';
    for (let y = anioActual - 6; y <= anioActual + 1; y++) {
      opts += `<option value="${y}">${y}</option>`;
    }
    select.innerHTML = opts;
  }

  async function acCargarCarrerasDisponibles(excluirIds) {
    const select = document.getElementById("ac-nueva-carrera-select");
    select.innerHTML = '<option value="" disabled selected>Seleccionar carrera</option>';
    const resp = await authFetch(`${API}/carreras/?activas=1`);
    if (!resp) return;
    const carreras = await resp.json();
    carreras
      .filter(c => !excluirIds.includes(c.id_carrera))
      .forEach(c => {
        const option = document.createElement("option");
        option.value = c.id_carrera;
        option.textContent = c.descripcion;
        select.appendChild(option);
      });
  }

  async function abrirModalAgregarCarrera(id) {
    const resp = await authFetch(`${API}/alumnos/${id}/`);
    if (!resp || !resp.ok) return;
    const alumno = await resp.json();
    acAlumnoActual = alumno;

    document.getElementById("ac-alumno-nombre").textContent = `${alumno.apellido}, ${alumno.nombre}`;

    const carreras = alumno.carreras || [];
    const listaEl  = document.getElementById("ac-carreras-actuales-lista");
    listaEl.innerHTML = carreras.length === 0
      ? `<span style="color:var(--text-muted); font-size:0.85rem;">Sin carreras registradas.</span>`
      : carreras.map(c => `
          <span class="carrera-chip" style="background:${c.color || '#1E3A8A'}; color:#fff;">
            ${c.descripcion}
            <span style="opacity:0.75; font-weight:400;">${c.activa ? "Activa" : "Inactiva"}</span>
          </span>
        `).join("");

    const idsActuales = carreras.map(c => c.id_carrera);
    await acCargarCarrerasDisponibles(idsActuales);
    acCargarAniosIngreso();

    const msgEl = document.getElementById("ac-msg");
    if (msgEl) msgEl.innerHTML = "";

    document.getElementById("agregar-carrera-modal").style.display = "flex";
  }

  document.getElementById("ac-cerrar-btn")?.addEventListener("click", () => {
    document.getElementById("agregar-carrera-modal").style.display = "none";
  });

  document.getElementById("ac-agregar-btn")?.addEventListener("click", async () => {
    if (!acAlumnoActual) return;
    const carreraId   = parseInt(document.getElementById("ac-nueva-carrera-select").value);
    const anioIngreso = parseInt(document.getElementById("ac-nueva-carrera-anio").value);
    const msg         = document.getElementById("ac-msg");

    if (!carreraId)   { msg.innerHTML = `<span style="color:var(--color-danger);">Seleccioná una carrera.</span>`;       return; }
    if (!anioIngreso) { msg.innerHTML = `<span style="color:var(--color-danger);">Seleccioná el año de ingreso.</span>`; return; }

    const btn = document.getElementById("ac-agregar-btn");
    btn.disabled = true;
    msg.innerHTML = `<span style="color:var(--text-muted);">Guardando...</span>`;

    try {
      const resp = await authFetch(`${API}/carreras-cursadas/`, {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          alumno:       acAlumnoActual.id_alumno,
          carrera:      carreraId,
          id_estado:    1,
          anio_ingreso: anioIngreso,
        }),
      });

      if (resp && resp.ok) {
        msg.innerHTML = `<span style="color:var(--color-success-dark);">Carrera agregada correctamente.</span>`;
        cargarAlumnos();
        setTimeout(() => {
          document.getElementById("agregar-carrera-modal").style.display = "none";
        }, 900);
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

  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn-agregar-carrera");
    if (!btn) return;
    document.querySelectorAll(".dropdown-menu-alumno").forEach(m => m.classList.add("hidden"));
    abrirModalAgregarCarrera(btn.dataset.id);
  });

  document.addEventListener("click", async e => {
    const btn = e.target.closest(".btn-cambiar-estado");
    if (!btn) return;

    document.querySelectorAll(".dropdown-menu-alumno").forEach(m => m.classList.add("hidden"));

    const estadoActual = btn.dataset.estado?.toLowerCase();
    const esActivo     = estadoActual === "activo";
    const accion       = esActivo ? "dar de baja" : "reactivar";

    const ok = await showConfirm(`¿Querés ${accion} este alumno?`, "Confirmar");
    if (!ok) return;

    const r = await authFetch(`${API}/alumnos/${btn.dataset.id}/`, {
      method:  "PATCH",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ id_estado: esActivo ? 2 : 1 }),
    });

    if (r && r.ok) cargarAlumnos();
  });

  // ===============================
  // PAGINADOR
  // ===============================

  // ===============================
  // FILTROS
  // ===============================
  async function cargarFiltros() {
    try {
      const [resEstados, resCarreras] = await Promise.all([
        authFetch(`${API}/estados/`),
        authFetch(`${API}/carreras/`),
      ]);

      if (resEstados && resEstados.ok) {
        const estados = await resEstados.json();
        const sel = document.getElementById("filtroEstado");
        if (sel) {
          estados.forEach(e => {
            const opt = document.createElement("option");
            opt.value       = e.id_estado;
            opt.textContent = e.descripcion;
            sel.appendChild(opt);
          });
          sel.value = "1";  // pre-seleccionar Activo
        }
      }

      if (resCarreras && resCarreras.ok) {
        const carreras = await resCarreras.json();
        const sel = document.getElementById("filtroCarrera");
        if (sel) {
          carreras.forEach(c => {
            const opt = document.createElement("option");
            opt.value       = c.id_carrera;
            opt.textContent = c.descripcion;
            sel.appendChild(opt);
          });
        }
      }
    } catch (err) {
      console.error("Error cargando filtros:", err);
    }
  }

  document.getElementById("buscadorAlumno")?.addEventListener("input", e => {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
      filtroBusqueda = e.target.value.trim();
      cargarAlumnos();
    }, 300);
  });

  document.getElementById("filtroEstado")?.addEventListener("change", e => {
    filtroEstado = e.target.value;
    cargarAlumnos();
  });

  document.getElementById("filtroCarrera")?.addEventListener("change", e => {
    filtroCarrera = e.target.value;
    cargarAlumnos();
  });

  // ===============================
  // INICIO
  // ===============================
  if (document.getElementById("tablaAlumnos")) {
    (async () => {
      await cargarFiltros();

      // Preselección por querystring (?carrera=<id>) — usado por el link
      // "Ver alumnos" del módulo Carreras.
      const params = new URLSearchParams(window.location.search);
      const carreraUrl = params.get("carrera");
      if (carreraUrl) {
        const sel = document.getElementById("filtroCarrera");
        if (sel) sel.value = carreraUrl;
        filtroCarrera = carreraUrl;
      }

      cargarAlumnos();

      // ?agregar_carrera=<id> → viene del botón "Agregar carrera" del
      // formulario de edición: abrir el modal directo sobre la grilla.
      const agregarCarreraId = params.get("agregar_carrera");
      if (agregarCarreraId) {
        history.replaceState(null, "", window.location.pathname); // que F5 no lo reabra
        abrirModalAgregarCarrera(agregarCarreraId);
      }
    })();
  }

});
