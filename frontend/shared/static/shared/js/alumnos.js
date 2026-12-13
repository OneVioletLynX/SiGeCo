// Auth global desde auth.js (cargado en base.html)

document.addEventListener("DOMContentLoaded", () => {

  if (!getToken()) { logout(); return; }

  const API = window.API_BASE + "/api";

  let filtroEstado   = "1";  // por defecto solo activos
  let filtroCarrera  = "all";
  let filtroBusqueda = "";
  let searchTimeout  = null;

  // Deuda vencida en el listado (ALU-26): solo para roles con Cobros
  const verDeuda = JSON.parse(localStorage.getItem("sigeco_permisos") || "[]").includes("cobros");
  if (verDeuda) document.querySelectorAll("#tablaAlumnos .col-deuda").forEach(th => th.classList.remove("oculto"));
  const COLUMNAS = verDeuda ? 7 : 6;

  // ===============================
  // FORMATO VISUAL (design.md §7)
  // ===============================
  // Escapado único de script.js (NUC-26): este escapa también las comillas,
  // que la copia local con textContent dejaba pasar (rompía los atributos).
  function esc(t) { return window.escHtml(t); }

  const colorValido = c => /^#[0-9a-fA-F]{6}$/.test(c || "");

  // Chip gris con el punto del color propio de la carrera
  function formatearChipCarreras(carreras) {
    const lista = (carreras || []).filter(c => c.descripcion);
    if (!lista.length) return "—";
    return lista.map(c => {
      const dot = colorValido(c.color) ? `<span class="dot" style="background:${c.color}"></span>` : "";
      return `<span class="chip chip-carrera">${dot}${esc(c.descripcion)}</span>`;
    }).join("");
  }

  // Un estado, siempre el mismo tono en todas las pantallas
  const TONO_ESTADO = { activo: "chip-ok", ingresante: "chip-info" };
  function formatearChipEstado(estado) {
    if (!estado) return "—";
    const tono = TONO_ESTADO[estado.toLowerCase()] || "chip-neutro";
    return `<span class="chip ${tono}"><span class="dot"></span>${esc(estado)}</span>`;
  }

  function filaEstado(html) {
    return `<tr><td colspan="${COLUMNAS}">${html}</td></tr>`;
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
    onChange:     () => cargarAlumnos(false),
  });

  // ALU-02: el servidor pagina y ordena; acá se pide solo la página visible.
  // `alInicio` (por defecto) vuelve a la primera página: al filtrar u ordenar.
  let pedidoActual = 0;
  async function cargarAlumnos(alInicio = true) {
    const tbody = document.querySelector("#tablaAlumnos tbody");
    if (tbody) tbody.innerHTML = filaEstado(stateBox("cargando", "Cargando…", "Trayendo los alumnos."));
    if (alInicio) pager.irA(1);
    const estePedido = ++pedidoActual;

    let url = `${API}/alumnos/?`;
    // "Todos" se manda explícito: sin el parámetro, el backend devuelve solo
    // activos (el filtro "Todos" nunca mostraba los inactivos).
    url += `estado=${filtroEstado}&`;
    if (filtroCarrera !== "all") url += `carrera=${filtroCarrera}&`;
    if (filtroBusqueda)          url += `search=${encodeURIComponent(filtroBusqueda)}&`;
    if (verDeuda)                url += "con_deuda=1&";
    url += `por_pagina=${pager.porPagina}&desde=${pager.offset}&`;
    if (ordenCampo) url += `orden=${ordenCampo}&dir=${ordenAsc ? "asc" : "desc"}&`;

    let data = null;
    try {
      const res = await authFetch(url);
      if (!res) return;
      data = res.ok ? await res.json() : null;
    } catch { data = null; }
    if (estePedido !== pedidoActual) return;     // llegó tarde: ya se pidió otra página
    if (!data || !Array.isArray(data.resultados)) {
      if (tbody) tbody.innerHTML = filaEstado(stateBox("error", "No se pudieron cargar los alumnos.",
        "Revisá la conexión y volvé a intentar.", { accion: "reintentar", texto: "Reintentar" }));
      pager.setTotal(0);
      return;
    }

    alumnosData = data.resultados;
    pager.setTotal(data.total);
    mostrarPagina();
  }

  // ===============================
  // ORDEN POR COLUMNA (componente global shared/js/ordenador.js, modo manual)
  // ===============================
  // El orden lo aplica el servidor sobre todos los alumnos del filtro (ALU-02).
  let ordenCampo = null;
  let ordenAsc   = true;

  // Año de ingreso de la cursada activa (o de la primera, si no tiene activa)
  function anioIngreso(a) {
    const c = (a.carreras || []).find(c => c.activa) || (a.carreras || [])[0];
    return c?.anio_ingreso ?? null;
  }

  function contacto(a) {
    const tel = a.telefono ? (a.prefijo ? `(${a.prefijo}) ${a.telefono}` : String(a.telefono)) : "";
    if (!tel && !a.email) return '<span class="dato-secundario">Sin datos</span>';
    return `${esc(tel || "—")}${a.email ? `<span class="dato-secundario">${esc(a.email)}</span>` : ""}`;
  }

  function celdaDeuda(a) {
    if (!verDeuda) return "";
    const saldo = Number(a.deuda_vencida || 0);
    const n = a.cuotas_vencidas || 0;
    const valor = saldo > 0
      ? `<span class="deuda-monto">${fmtImporte(saldo)}</span><span class="dato-secundario">${n} cuota${n === 1 ? "" : "s"}</span>`
      : '<span class="dato-secundario">Al día</span>';
    return `<td class="num">${valor}</td>`;
  }

  habilitarOrden(document.getElementById("tablaAlumnos"), {
    onOrden: (campo, asc) => {
      ordenCampo = campo;
      ordenAsc   = asc;
      cargarAlumnos();
    },
  });

  function mostrarPagina() {
    const tbody = document.querySelector("#tablaAlumnos tbody");
    if (!tbody) return;
    tbody.innerHTML = "";

    const pag = alumnosData;

    if (!pag.length) {
      tbody.innerHTML = filaEstado(stateBox("vacio", "Ningún alumno coincide con el filtro.",
        "Probá con otro nombre, estado o carrera.", { accion: "limpiar", texto: "Limpiar filtros" }));
      return;
    }

    tbody.innerHTML = pag.map(alumno => {
      const carreras = alumno.carreras && alumno.carreras.length > 0
        ? alumno.carreras
        : [{ descripcion: alumno.carrera_nombre, color: alumno.carrera_color }];

      // Estado del alumno: "Activo" si cursa alguna carrera activa; si no, el
      // de su "carrera actual" (el servidor elige ingresante antes que
      // eliminada o inactiva, ALU-06).
      const estadoNombre = alumno.carreras?.some(c => c.activa) ? "Activo" : alumno.estado_nombre;

      return `<tr class="fila-enlace" data-id="${alumno.id_alumno}">
        <td>${esc(alumno.apellido)}, ${esc(alumno.nombre)}
          <span class="dato-secundario">DNI ${esc(alumno.dni ?? "—")}</span></td>
        <td class="col-secundaria">${contacto(alumno)}</td>
        <td>${formatearChipCarreras(carreras)}</td>
        <td class="num col-secundaria">${esc(anioIngreso(alumno) ?? "—")}</td>
        <td>${formatearChipEstado(estadoNombre)}</td>
        ${celdaDeuda(alumno)}
        <td class="acciones-fila">
          <button type="button" class="icon-btn btn-menu-alumno" data-id="${alumno.id_alumno}" title="Acciones" aria-label="Acciones del alumno">
            <span class="material-icons">more_vert</span>
          </button>
        </td>
      </tr>`;
    }).join("");
  }

  // ===============================
  // CLIC EN FILA → ficha; MENÚ ÚNICO DE ACCIONES (design.md §8)
  // ===============================
  const menu = document.getElementById("menuAlumno");
  let alumnoMenu = null;
  function cerrarMenu() { menu.classList.add("hidden"); }

  document.querySelector("#tablaAlumnos tbody")?.addEventListener("click", e => {
    const accion = e.target.closest(".state-box [data-accion]");
    if (accion) {
      if (accion.dataset.accion === "limpiar") limpiarFiltros();
      if (accion.dataset.accion === "reintentar") cargarAlumnos();
      return;
    }
    const btn = e.target.closest(".btn-menu-alumno");
    if (btn) {
      e.stopPropagation();
      const mismo = alumnoMenu && String(alumnoMenu.id_alumno) === btn.dataset.id && !menu.classList.contains("hidden");
      cerrarMenu();
      if (mismo) return;
      alumnoMenu = alumnosData.find(a => String(a.id_alumno) === btn.dataset.id);
      if (!alumnoMenu) return;
      // Qué acción de estado ofrecer, con la misma regla que el servidor
      // (ERR-040): baja si cursa alguna carrera activa (1) o ingresante (5);
      // reactivar si no y tiene alguna inactiva (2); egresados o eliminados, ninguna.
      const ids = (alumnoMenu.carreras || []).map(c => Number(c.estado_id));
      const puedeBaja = ids.some(i => i === 1 || i === 5);
      document.getElementById("menuAlumnoBaja").style.display = puedeBaja ? "" : "none";
      document.getElementById("menuAlumnoReactivar").style.display = !puedeBaja && ids.includes(2) ? "" : "none";
      // Se mide después de mostrarlo (con display:none el ancho da 0)
      menu.classList.remove("hidden");
      const rect = btn.getBoundingClientRect();
      let top = rect.bottom + 4;
      if (top + menu.offsetHeight > window.innerHeight - 8) top = rect.top - menu.offsetHeight - 4;
      menu.style.left = `${Math.max(8, rect.right - menu.offsetWidth)}px`;
      menu.style.top  = `${Math.max(8, top)}px`;
      return;
    }
    const fila = e.target.closest("tr[data-id]");
    if (fila) window.location.href = `/alumnos/${fila.dataset.id}/`;
  });
  document.addEventListener("click", e => { if (!e.target.closest("#menuAlumno")) cerrarMenu(); });
  window.addEventListener("scroll", cerrarMenu, true);

  menu.addEventListener("click", e => {
    const item = e.target.closest("button[data-accion]");
    if (!item || !alumnoMenu) return;
    cerrarMenu();
    const id = alumnoMenu.id_alumno;
    switch (item.dataset.accion) {
      case "ficha":     window.location.href = `/alumnos/${id}/`; break;
      case "cobros":    window.location.href = `/cobros/cobros/?alumno=${id}`; break;
      case "editar":    window.location.href = `/alumnos/alumnos/nuevo/?editar=${id}`; break;
      case "carrera":   abrirModalAgregarCarrera(id); break;
      case "baja":      darDeBaja(alumnoMenu); break;
      case "reactivar": cambiarEstado(alumnoMenu, false); break;
    }
  });

  // ===============================
  // MODAL AGREGAR CARRERA (sin salir de la grilla)
  // ===============================
  let acAlumnoActual = null;

  function acCargarAniosIngreso() {
    const select = document.getElementById("ac-nueva-carrera-anio");
    const anioActual = new Date().getFullYear();
    let opts = '<option value="" disabled selected>Elegir…</option>';
    for (let y = anioActual - 6; y <= anioActual + 1; y++) {
      opts += `<option value="${y}">${y}</option>`;
    }
    select.innerHTML = opts;
  }

  async function acCargarCarrerasDisponibles(excluirIds) {
    const select = document.getElementById("ac-nueva-carrera-select");
    select.innerHTML = '<option value="" disabled selected>Elegir…</option>';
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
      ? `<p class="helper">Todavía no cursa ninguna carrera.</p>`
      : carreras.map(c => {
          const dot = colorValido(c.color) ? `<span class="dot" style="background:${c.color}"></span>` : "";
          return `<span class="chip chip-carrera">${dot}${esc(c.descripcion)} · ${esc(c.estado || (c.activa ? "Activa" : "Inactiva"))}</span>`;
        }).join("");

    const idsActuales = carreras.map(c => c.id_carrera);
    await acCargarCarrerasDisponibles(idsActuales);
    acCargarAniosIngreso();

    const msgEl = document.getElementById("ac-msg");
    if (msgEl) { msgEl.hidden = true; msgEl.textContent = ""; }

    document.getElementById("agregar-carrera-modal").style.display = "flex";
  }

  const modalAC = document.getElementById("agregar-carrera-modal");
  function cerrarModalAC() { modalAC.style.display = "none"; }
  modalAC?.querySelectorAll("[data-cerrar-ac]").forEach(b => b.addEventListener("click", cerrarModalAC));
  modalAC?.addEventListener("click", e => { if (e.target === modalAC) cerrarModalAC(); });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && modalAC.style.display === "flex") cerrarModalAC();
  });

  document.getElementById("ac-agregar-btn")?.addEventListener("click", async () => {
    if (!acAlumnoActual) return;
    const carreraId   = parseInt(document.getElementById("ac-nueva-carrera-select").value);
    const anioIngreso = parseInt(document.getElementById("ac-nueva-carrera-anio").value);
    const msg         = document.getElementById("ac-msg");

    const avisar = texto => { msg.textContent = texto; msg.hidden = false; };

    if (!carreraId)   { avisar("Elegí la carrera."); return; }
    if (!anioIngreso) { avisar("Elegí el año de ingreso."); return; }
    msg.hidden = true;

    const liberar = botonOcupado(document.getElementById("ac-agregar-btn"), "Agregando…");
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
        const alta = await resp.json().catch(() => ({}));
        cerrarModalAC();
        // CAR-07: la carrera se agregó, pero la cuota de inscripción no salió bien
        if (alta.aviso) showAlert("Carrera agregada. " + alta.aviso, "warning");
        else showAlert("Listo. Carrera agregada.", "success");
        cargarAlumnos();
      } else if (resp) {
        const err = await resp.json().catch(() => ({}));
        avisar(err.detail || err.error || (err.non_field_errors || [])[0] || "No se pudo agregar la carrera.");
      }
    } catch (e) {
      avisar("No se pudo conectar con el servidor.");
    } finally {
      liberar();
    }
  });

  // ---- Baja con motivo y fecha (ALU-22): en todas las carreras en curso ----
  function darDeBaja(alumno) {
    const cursadas = (alumno.carreras || []).filter(c => [1, 5].includes(Number(c.estado_id)))
      .map(c => ({ alumno_id: alumno.id_alumno, carrera_id: c.id_carrera }));
    abrirCambioEstado({
      titulo: `Dar de baja a ${alumno.apellido}, ${alumno.nombre}`,
      destinos: [2], cursadas, alAplicar: () => cargarAlumnos(),
    });
  }
  // ---- Cambio masivo (ALU-24): egresar una cohorte, ingresantes a activos ----
  document.getElementById("btnCambioMasivo")?.addEventListener("click", () => abrirCambioEstado({
    titulo: "Cambio masivo de estado", destinos: [1, 4, 2], filtro: true, alAplicar: () => cargarAlumnos(),
  }));

  // ---- Exportar el listado (ALU-25): el Excel de Reportes con los filtros de la pantalla ----
  const descargar = window.descargarArchivo;
  document.getElementById("btnExportarAlumnos")?.addEventListener("click", e => {
    const p = new URLSearchParams();
    if (filtroEstado !== "all") p.set("estado", filtroEstado);
    if (filtroCarrera !== "all") p.set("carrera", filtroCarrera);
    if (filtroBusqueda) p.set("search", filtroBusqueda);
    descargar(`${API}/reportes/exportar/alumnos/?${p}`, "alumnos.xlsx", e.currentTarget);
  });

  // ---- Importar (ALU-25): plantilla, revisión y alta de las filas correctas ----
  const modalImportar = document.getElementById("modalImportar");
  const archivoImportar = document.getElementById("archivoImportar");
  const btnConfirmarImportar = document.getElementById("btnConfirmarImportar");
  const NOMBRE_CAMPO = { apellido: "Apellido", nombre: "Nombre", dni: "DNI", fecha_nacimiento: "Fecha de nacimiento",
    email: "Correo", prefijo: "Característica", telefono: "Celular", direccion: "Calle", numero: "Altura",
    piso: "Piso", departamento: "Departamento", localidad: "Localidad", cuit: "CUIT", genero: "Género",
    nacionalidad: "Nacionalidad", carrera: "Carrera", id_carrera: "Carrera", anio_ingreso: "Año de ingreso",
    estado: "Estado", legajo: "Legajo" };
  function reiniciarImportar() {
    document.getElementById("importarPrevia").innerHTML = "";
    document.getElementById("error-archivoImportar").textContent = "";
    archivoImportar.closest(".field").classList.remove("has-error");
    btnConfirmarImportar.disabled = true;
    btnConfirmarImportar.textContent = "Importar";
  }
  document.getElementById("btnImportarAlumnos")?.addEventListener("click", () => {
    archivoImportar.value = "";
    reiniciarImportar();
    modalImportar.style.display = "flex";
  });
  document.getElementById("btnCancelarImportar")?.addEventListener("click", () => { modalImportar.style.display = "none"; });
  archivoImportar?.addEventListener("change", reiniciarImportar);
  document.getElementById("btnPlantilla")?.addEventListener("click", e =>
    descargar(`${API}/alumnos/plantilla/`, "plantilla_alumnos.xlsx", e.currentTarget));

  async function enviarImportacion(confirmar, boton) {
    const error = document.getElementById("error-archivoImportar");
    // El campo se marca en rojo junto con el mensaje (design.md §6, Sesión 78)
    const marcar = texto => { error.textContent = texto; archivoImportar.closest(".field").classList.add("has-error"); };
    if (!archivoImportar.files.length) { marcar("Elegí el archivo de la plantilla."); return null; }
    const datos = new FormData();
    datos.append("archivo", archivoImportar.files[0]);
    if (confirmar) datos.append("confirmar", "1");
    const liberar = botonOcupado(boton, confirmar ? "Importando…" : "Revisando…");
    try {
      const resp = await authFetch(`${API}/alumnos/importar/`, { method: "POST", body: datos });
      if (!resp) return null;
      const d = await resp.json().catch(() => ({}));
      if (!resp.ok) { marcar(d.error || "No se pudo leer el archivo."); return null; }
      return d;
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
      return null;
    } finally {
      liberar();
    }
  }
  document.getElementById("btnRevisarImportar")?.addEventListener("click", async e => {
    const d = await enviarImportacion(false, e.currentTarget);
    if (!d) return;
    const conError = d.filas.filter(f => Object.keys(f.errores).length);
    const filas = conError.map(f => `
      <tr>
        <td class="num">${f.fila}</td>
        <td>${esc(f.alumno)}<span class="dato-secundario">DNI ${esc(f.dni || "—")}</span></td>
        <td>${Object.entries(f.errores).map(([c, m]) => `<strong>${esc(NOMBRE_CAMPO[c] || c)}:</strong> ${esc(m)}`).join("<br>")}</td>
      </tr>`).join("");
    document.getElementById("importarPrevia").innerHTML = `
      <div class="aviso ${d.validas ? "aviso-ok" : "aviso-error"}">${d.validas} de ${d.total} fila(s) están bien${d.con_errores ? `; ${d.con_errores} tienen errores y no se van a importar` : ""}.</div>
      ${filas ? `<table><thead><tr><th class="num">Fila</th><th>Alumno</th><th>Qué corregir</th></tr></thead><tbody>${filas}</tbody></table>` : ""}`;
    btnConfirmarImportar.disabled = !d.validas;
    btnConfirmarImportar.textContent = d.validas ? `Importar ${d.validas} alumno(s)` : "Importar";
  });
  btnConfirmarImportar?.addEventListener("click", async e => {
    const d = await enviarImportacion(true, e.currentTarget);
    if (!d) return;
    showAlert(`Listo. ${d.mensaje}`, "success");
    modalImportar.style.display = "none";
    cargarAlumnos();
  });

  // ---- Reactivar: la confirmación dice qué pasa ----
  async function cambiarEstado(alumno, esBaja) {
    const nombre = `${alumno.apellido}, ${alumno.nombre}`;
    const mensaje = esBaja
      ? `Vas a dar de baja a ${nombre} en todas sus carreras activas. Deja de generar cuotas nuevas y conserva la deuda que ya tiene.`
      : `Vas a reactivar a ${nombre} en sus carreras inactivas que sigan abiertas. Vuelve a generar cuotas.`;
    const ok = await showConfirm(mensaje, esBaja ? "Dar de baja al alumno" : "Reactivar alumno",
      { aceptar: esBaja ? "Dar de baja" : "Reactivar alumno", peligro: esBaja });
    if (!ok) return;

    const r = await authFetch(`${API}/alumnos/${alumno.id_alumno}/`, {
      method:  "PATCH",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ id_estado: esBaja ? 2 : 1 }),
    });
    if (!r) return;
    const datos = await r.json().catch(() => ({}));
    if (!r.ok) { showAlert(datos.error || "No se pudo cambiar el estado del alumno.", "error"); return; }
    showAlert(esBaja ? "Listo. Alumno dado de baja." : "Listo. Alumno reactivado.", "success");
    cargarAlumnos();
  }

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
          // Las dadas de baja van al final y marcadas (ALU-34): siguen
          // sirviendo para encontrar a sus alumnos, pero no se confunden.
          const activa = c => c.id_estado === 1;
          [...carreras].sort((a, b) => activa(b) - activa(a)).forEach(c => {
            const opt = document.createElement("option");
            opt.value       = c.id_carrera;
            opt.textContent = activa(c) ? c.descripcion : `${c.descripcion} (dada de baja)`;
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

  function limpiarFiltros() {
    document.getElementById("buscadorAlumno").value = "";
    document.getElementById("filtroEstado").value = "1";
    document.getElementById("filtroCarrera").value = "all";
    filtroBusqueda = ""; filtroEstado = "1"; filtroCarrera = "all";
    cargarAlumnos();
  }
  document.getElementById("btnLimpiarFiltros")?.addEventListener("click", limpiarFiltros);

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

      // ?buscar=<texto> → "Ver todos" del buscador de la barra superior
      const buscarUrl = params.get("buscar");
      if (buscarUrl) {
        const input = document.getElementById("buscadorAlumno");
        if (input) input.value = buscarUrl;
        filtroBusqueda = buscarUrl.trim();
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
