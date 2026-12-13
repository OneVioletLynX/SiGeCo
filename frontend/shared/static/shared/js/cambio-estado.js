// Cambio de estado de cursadas (ALU-20 egreso, ALU-22 baja con motivo y
// fecha, ALU-24 en masa). Compartido por la ficha y el listado de Alumnos.
// La regla la decide el backend (POST /api/carreras-cursadas/estado/): al
// egresar o dar de baja se borran las cuotas pendientes que todavía no
// vencieron; antes de aplicar se muestra la vista previa con cuántas.
//
// window.abrirCambioEstado({
//   titulo,                       // texto del encabezado
//   destinos: [4, 2, 1],          // estados ofrecidos (4 egreso, 2 baja, 1 activo)
//   cursadas: [{alumno_id, carrera_id}],   // o bien
//   filtro: true,                 // muestra carrera, estado actual y año de ingreso
//   alAplicar: (respuesta) => {}  // se llama después de aplicar
// })
(function () {
  const API = () => window.API_BASE + "/api";
  const esc = t => window.escHtml(t);
  const NOMBRES = { 4: "Egresar", 2: "Dar de baja", 1: "Pasar a activo" };
  const ESTADOS_FILTRO = [[1, "Activo"], [5, "Ingresante"], [2, "Inactivo"], [4, "Egresado"]];
  let modal = null, opciones = null, motivosCargados = false;

  function armarModal() {
    modal = document.createElement("div");
    modal.className = "modal";
    modal.id = "modalCambioEstado";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "cambioEstadoTitulo");
    modal.style.display = "none";
    modal.innerHTML = `
      <div class="modal-content con-partes ancho">
        <div class="modal-header"><h2 class="modal-title" id="cambioEstadoTitulo">Cambiar estado</h2></div>
        <div class="modal-body">
          <div class="form-grid cols-3 oculto" id="ceFiltro">
            <div class="field">
              <label for="ceCarrera">Carrera <span class="required">*</span></label>
              <select id="ceCarrera" class="form-control"><option value="">Elegí una carrera</option></select>
            </div>
            <div class="field">
              <label for="ceEstadoActual">Estado actual</label>
              <select id="ceEstadoActual" class="form-control"><option value="">Cualquiera</option>
                ${ESTADOS_FILTRO.map(([v, n]) => `<option value="${v}">${n}</option>`).join("")}</select>
            </div>
            <div class="field">
              <label for="ceAnio">Año de ingreso</label>
              <input type="number" id="ceAnio" class="form-control" min="1990" max="2100" placeholder="Todos">
            </div>
          </div>
          <span class="error-msg" id="ce-error-cursadas"></span>
          <div class="form-grid cols-3">
            <div class="field">
              <label for="ceDestino">Qué hacer <span class="required">*</span></label>
              <select id="ceDestino" class="form-control"></select>
              <span class="error-msg" id="ce-error-estado"></span>
            </div>
            <div class="field" id="ceCampoMotivo">
              <label for="ceMotivo">Motivo de la baja <span class="required">*</span></label>
              <select id="ceMotivo" class="form-control"><option value="">Elegí un motivo</option></select>
              <span class="error-msg" id="ce-error-motivo_id"></span>
            </div>
            <div class="field" id="ceCampoFecha">
              <label for="ceFecha">Fecha</label>
              <input type="date" id="ceFecha" class="form-control">
              <span class="error-msg" id="ce-error-fecha"></span>
            </div>
          </div>
          <span class="helper">Al egresar o dar de baja se borran las cuotas pendientes que todavía no vencieron; la baja borra también la inscripción impaga. Las vencidas quedan como deuda. Al pasar a activo vuelve a generar cuotas.</span>
          <div id="cePrevia"></div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-ghost" id="ceCancelar">Cancelar</button>
          <button type="button" class="btn btn-secondary" id="cePreviaBtn">Ver qué cambia</button>
          <button type="button" class="btn btn-primary" id="ceAplicar" disabled>Aplicar</button>
        </div>
      </div>`;
    document.body.appendChild(modal);
    const $ = id => document.getElementById(id);
    const invalidar = () => { $("ceAplicar").disabled = true; $("cePrevia").innerHTML = ""; };
    modal.addEventListener("input", invalidar);
    modal.addEventListener("change", e => { invalidar(); if (e.target.id === "ceDestino") mostrarCampos(); });
    $("ceCancelar").addEventListener("click", cerrar);
    $("cePreviaBtn").addEventListener("click", () => pedir(false));
    $("ceAplicar").addEventListener("click", () => pedir(true));
  }

  function mostrarCampos() {
    const destino = Number(document.getElementById("ceDestino").value);
    document.getElementById("ceCampoMotivo").hidden = destino !== 2;
    document.getElementById("ceCampoFecha").hidden = destino === 1;
  }

  function cerrar() { modal.style.display = "none"; opciones = null; }

  async function cargarSelects() {
    if (!motivosCargados) {
      const r = await authFetch(`${API()}/motivos-baja/`);
      if (r && r.ok) {
        const motivos = await r.json();
        document.getElementById("ceMotivo").insertAdjacentHTML("beforeend",
          motivos.map(m => `<option value="${m.id}">${esc(m.descripcion)}</option>`).join(""));
        motivosCargados = true;
      }
    }
    const sel = document.getElementById("ceCarrera");
    if (opciones.filtro && sel.options.length === 1) {
      const r = await authFetch(`${API()}/carreras/`);
      if (r && r.ok) {
        const carreras = await r.json();
        sel.insertAdjacentHTML("beforeend", carreras.map(c =>
          `<option value="${c.id_carrera}">${esc(c.descripcion)}</option>`).join(""));
      }
    }
  }

  function datos(confirmar) {
    const $ = id => document.getElementById(id);
    const destino = Number($("ceDestino").value);
    const cuerpo = { estado: destino, confirmar };
    if (destino === 2) cuerpo.motivo_id = $("ceMotivo").value || null;
    if (destino !== 1 && $("ceFecha").value) cuerpo.fecha = $("ceFecha").value;
    if (opciones.filtro) {
      cuerpo.filtro = {
        carrera_id: $("ceCarrera").value || null,
        estado_actual: $("ceEstadoActual").value || null,
        anio_ingreso: $("ceAnio").value || null,
      };
    } else {
      cuerpo.cursadas = opciones.cursadas;
    }
    return cuerpo;
  }

  function mostrarErrores(errores) {
    for (const campo of ["cursadas", "estado", "motivo_id", "fecha"]) {
      const span = document.getElementById(`ce-error-${campo}`);
      if (span) span.textContent = (campo === "cursadas" ? (errores.cursadas || errores.filtro) : errores[campo]) || "";
    }
  }

  function vistaPrevia(d) {
    const cambian = d.detalle.filter(f => !f.no_aplica);
    const noCambian = d.detalle.filter(f => f.no_aplica);
    const insc = d.inscripciones_a_borrar || 0;
    const futuras = d.cuotas_a_borrar - insc;
    const partes = [];
    if (futuras) partes.push(futuras === 1 ? "1 cuota que todavía no venció" : `${futuras} cuotas que todavía no vencieron`);
    if (insc) partes.push(insc === 1 ? "1 inscripción sin pagar" : `${insc} inscripciones sin pagar`);
    const aviso = partes.length
      ? `<div class="aviso aviso-aviso">Se van a borrar ${partes.join(" y ")}.</div>` : "";
    const filas = d.detalle.map(f => `
      <tr>
        <td>${esc(f.alumno)}</td>
        <td>${esc(f.carrera)}</td>
        <td>${esc(f.estado_actual)}</td>
        <td>${f.no_aplica ? `<span class="dato-secundario">${esc(f.no_aplica)}</span>`
                          : '<span class="chip chip-ok"><span class="dot"></span>Cambia</span>'}</td>
        <td class="num">${f.cuotas_a_borrar || "—"}</td>
      </tr>`).join("");
    const resto = d.total > d.detalle.length ? `<p class="helper">Se muestran ${d.detalle.length} de ${d.total}.</p>` : "";
    return `
      <p class="fieldset-title">${cambian.length || d.aplicables} de ${d.total} cambian${noCambian.length ? `; ${noCambian.length} no` : ""}</p>
      ${aviso}
      <div><table><thead><tr><th>Alumno</th><th>Carrera</th><th>Estado actual</th><th>Resultado</th><th class="num">Cuotas que se borran</th></tr></thead>
      <tbody>${filas}</tbody></table></div>${resto}`;
  }

  async function pedir(confirmar) {
    const btn = document.getElementById(confirmar ? "ceAplicar" : "cePreviaBtn");
    btn.disabled = true;
    try {
      const resp = await authFetch(`${API()}/carreras-cursadas/estado/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos(confirmar)),
      });
      if (!resp) return;
      const d = await resp.json().catch(() => ({}));
      if (resp.status === 400 && !d.error) { mostrarErrores(d); return; }
      if (!resp.ok) { showAlert(d.error || "No se pudo cambiar el estado.", "error"); return; }
      mostrarErrores({});
      if (!confirmar) {
        document.getElementById("cePrevia").innerHTML = vistaPrevia(d);
        document.getElementById("ceAplicar").disabled = !d.aplicables;
        return;
      }
      showAlert(`Listo. ${d.mensaje}`, "success");
      const alAplicar = opciones.alAplicar;
      cerrar();
      if (alAplicar) alAplicar(d);
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      if (!confirmar) btn.disabled = false;
    }
  }

  window.abrirCambioEstado = async function (opts) {
    if (!modal) armarModal();
    opciones = opts;
    const $ = id => document.getElementById(id);
    $("cambioEstadoTitulo").textContent = opts.titulo || "Cambiar estado";
    $("ceDestino").innerHTML = (opts.destinos || [4, 2, 1])
      .map(v => `<option value="${v}">${NOMBRES[v]}</option>`).join("");
    $("ceFiltro").classList.toggle("oculto", !opts.filtro);
    $("ceMotivo").value = "";
    $("ceFecha").value = "";
    $("ceFecha").max = window.hoyISO();
    $("cePrevia").innerHTML = "";
    $("ceAplicar").disabled = true;
    mostrarErrores({});
    mostrarCampos();
    modal.style.display = "flex";
    await cargarSelects();
    $("ceDestino").focus();
  };
})();
