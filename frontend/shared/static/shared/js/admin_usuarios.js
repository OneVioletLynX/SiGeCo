// Admin usuarios: lógica de la pantalla (antes estaba dentro de la plantilla, NUC-26).
(function () {
  const API = window.API_BASE + "/usuarios/api/usuarios/";
  let usuariosPorId = {};
  const $ = id => document.getElementById(id);
  const tbody = $("tablaUsuarios");
  const fila = html => `<tr><td colspan="7">${html}</td></tr>`;

  const ROLES = { ADMIN: "Administrador", SECRETARIA: "Secretaria", COORDINADOR: "Coordinador" };
  const AYUDA_ROL = {
    ADMIN: "Todo el sistema, también Administración.",
    SECRETARIA: "Todo menos Administración.",
    COORDINADOR: "Todo menos Cobros y Administración.",
  };

  async function mensajeDeError(resp, fallback) {
    try { return (await resp.json()).error || fallback; }
    catch { return fallback; }
  }

  async function cargarUsuarios() {
    tbody.innerHTML = fila(stateBox("cargando", "Cargando…", "Trayendo los usuarios."));
    try {
      const resp = await authFetch(API);
      if (!resp) return;
      if (!resp.ok) throw new Error();
      const usuarios = await resp.json();
      usuariosPorId = Object.fromEntries(usuarios.map(u => [u.id, u]));
      if (!usuarios.length) {
        tbody.innerHTML = fila(stateBox("vacio", "Todavía no hay usuarios.", "Crealos con Nuevo usuario."));
        return;
      }
      // Rol en gris para todos (design.md §7)
      tbody.innerHTML = usuarios.map(u => `
        <tr>
          <td>${escHtml(u.apellido)}, ${escHtml(u.nombre)}<span class="dato-secundario">${escHtml(u.email || "Sin correo")}</span></td>
          <td>${escHtml(u.username)}</td>
          <td><span class="chip chip-neutro">${escHtml(ROLES[u.rol] || u.rol)}</span>${u.soy_yo ? '<span class="dato-secundario">Sos vos</span>' : ""}</td>
          <td>${u.activo
              ? '<span class="chip chip-ok"><span class="dot"></span>Activo</span>'
              : '<span class="chip chip-error"><span class="dot"></span>Inactivo</span>'}</td>
          <td>${u.ultimo_ingreso ? `${fmtFecha(u.ultimo_ingreso)}<span class="dato-secundario">${fmtHora(u.ultimo_ingreso)}</span>` : "Nunca"}</td>
          <td>${escHtml(u.creado || "—")}</td>
          <td class="acciones-fila">
            <button type="button" class="icon-btn btn-menu-usuario" data-id="${u.id}" title="Acciones" aria-label="Acciones del usuario">
              <span class="material-icons">more_vert</span>
            </button>
          </td>
        </tr>`).join("");
    } catch {
      tbody.innerHTML = fila(stateBox("error", "No se pudieron cargar los usuarios.", "Revisá la conexión y volvé a intentar.", { accion: "reintentar", texto: "Reintentar" }));
    }
  }

  // ---- Menú único de acciones (design.md §8) ----
  const menu = $("menuUsuario");
  let usuarioMenu = null;
  const cerrarMenu = () => menu.classList.add("hidden");

  tbody.addEventListener("click", e => {
    if (e.target.closest("[data-accion=reintentar]")) { cargarUsuarios(); return; }
    const btn = e.target.closest(".btn-menu-usuario");
    if (!btn) return;
    e.stopPropagation();
    const mismo = usuarioMenu && String(usuarioMenu.id) === btn.dataset.id && !menu.classList.contains("hidden");
    cerrarMenu();
    if (mismo) return;
    usuarioMenu = usuariosPorId[btn.dataset.id];
    // Sobre uno mismo no hay "Cerrar su sesión" ni desactivar (ADM-11);
    // activar o desactivar según el estado (ADM-21)
    menu.querySelector("[data-accion=sesion]").hidden = usuarioMenu.soy_yo || !usuarioMenu.activo;
    menu.querySelector("[data-accion=desactivar]").hidden = usuarioMenu.soy_yo || !usuarioMenu.activo;
    menu.querySelector("[data-accion=activar]").hidden = usuarioMenu.activo;
    menu.classList.remove("hidden");
    const rect = btn.getBoundingClientRect();
    let top = rect.bottom + 4;
    if (top + menu.offsetHeight > window.innerHeight - 8) top = rect.top - menu.offsetHeight - 4;
    menu.style.left = `${Math.max(8, rect.right - menu.offsetWidth)}px`;
    menu.style.top  = `${top}px`;
  });
  document.addEventListener("click", e => { if (!e.target.closest("#menuUsuario")) cerrarMenu(); });
  window.addEventListener("scroll", cerrarMenu, true);
  menu.addEventListener("click", e => {
    const item = e.target.closest("button[data-accion]");
    if (!item || !usuarioMenu) return;
    cerrarMenu();
    if (item.dataset.accion === "editar")   abrirEditar(usuarioMenu);
    if (item.dataset.accion === "sesion")   cerrarSesionUsuario(usuarioMenu);
    if (item.dataset.accion === "desactivar") desactivarUsuario(usuarioMenu);
    if (item.dataset.accion === "activar")    activarUsuario(usuarioMenu);
  });

  // ---- Modal ----
  const modal = $("modalForm");
  const abrirModal  = () => { modal.style.display = "flex"; setTimeout(() => $("formNombre").focus(), 50); };
  const cerrarModal = () => { modal.style.display = "none"; };
  modal.querySelectorAll("[data-cerrar]").forEach(b => b.addEventListener("click", cerrarModal));
  modal.addEventListener("click", e => { if (e.target === modal) cerrarModal(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && modal.style.display === "flex") cerrarModal(); });

  const CAMPOS = ["formNombre", "formApellido", "formUsername", "formEmail", "formPassword", "formPassword2"];
  function limpiarErrores() {
    CAMPOS.forEach(c => { $(c).closest(".field").classList.remove("has-error"); $("error-" + c).textContent = ""; });
  }
  function marcar(campo, msg) {
    $(campo).closest(".field").classList.add("has-error");
    $("error-" + campo).textContent = msg;
  }

  function actualizarAyudaRol() { $("ayudaRol").textContent = AYUDA_ROL[$("formRol").value] || ""; }
  $("formRol").addEventListener("change", actualizarAyudaRol);

  function prepararModal(u) {
    limpiarErrores();
    $("formUserId").value   = u ? u.id : "";
    $("formNombre").value   = u ? u.nombre : "";
    $("formApellido").value = u ? u.apellido : "";
    $("formUsername").value = u ? u.username : "";
    $("formEmail").value    = u ? (u.email || "") : "";
    $("formRol").value      = u ? u.rol : "SECRETARIA";
    $("formPassword").value = "";
    $("formPassword2").value = "";
    // Uno mismo no se cambia el rol (ADM-11): el servidor también lo frena
    $("formRol").disabled = !!(u && u.soy_yo);
    $("labelPassword").innerHTML = u ? "Contraseña nueva" : 'Contraseña <span class="required">*</span>';
    $("ayudaPassword").textContent = u ? "Dejala vacía para no cambiarla. Si la cambiás, al menos 8 caracteres." : "Al menos 8 caracteres.";
    $("modalFormTitle").textContent = u ? "Editar usuario" : "Nuevo usuario";
    $("btnGuardarUsuario").textContent = u ? "Guardar cambios" : "Crear usuario";
    actualizarAyudaRol();
    abrirModal();
  }
  $("btnNuevoUsuario").addEventListener("click", () => prepararModal(null));
  function abrirEditar(u) { prepararModal(u); }

  $("formUsuario").addEventListener("submit", async e => {
    e.preventDefault();
    limpiarErrores();
    const id       = $("formUserId").value;
    const nombre   = $("formNombre").value.trim();
    const apellido = $("formApellido").value.trim();
    const username = $("formUsername").value.trim();
    const email    = $("formEmail").value.trim();
    const rol      = $("formRol").value;
    const password = $("formPassword").value;

    let ok = true;
    if (!nombre)   { marcar("formNombre", "Escribí el nombre."); ok = false; }
    if (!apellido) { marcar("formApellido", "Escribí el apellido."); ok = false; }
    if (!username) { marcar("formUsername", "Escribí el nombre de usuario."); ok = false; }
    if (email && !/^\S+@\S+\.\S+$/.test(email)) { marcar("formEmail", "Revisá el correo: falta la @ o el dominio."); ok = false; }
    if (!id && !password) { marcar("formPassword", "Escribí una contraseña para el usuario nuevo."); ok = false; }
    if (password && password.length < 8) { marcar("formPassword", "La contraseña tiene que tener al menos 8 caracteres."); ok = false; }
    else if (password && password !== $("formPassword2").value) { marcar("formPassword2", "Las dos contraseñas no coinciden: escribí la misma."); ok = false; }
    if (!ok) return;

    const body = { nombre, apellido, username, rol, email };
    if (password) body.password = password;

    const liberar = botonOcupado($("btnGuardarUsuario"), "Guardando…");
    try {
      const resp = await authFetch(id ? API + id + "/" : API, {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!resp) return;
      if (!resp.ok) { showAlert(await mensajeDeError(resp, "No se pudo guardar el usuario."), "error"); return; }
      const data = await resp.json().catch(() => ({}));
      cerrarModal();
      showAlert(data.mensaje || (id ? "Listo. Usuario guardado." : "Listo. Usuario creado."), "success");
      cargarUsuarios();
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  async function desactivarUsuario(u) {
    const ok = await showConfirm(`${u.nombre} ${u.apellido} (${u.username}) no va a poder entrar y se cierra su sesión. Sus acciones siguen en Auditoría. Lo podés volver a activar cuando quieras.`,
                                 "Desactivar usuario", { aceptar: "Desactivar usuario" });
    if (!ok) return;
    try {
      const resp = await authFetch(API + u.id + "/", { method: "DELETE" });
      if (!resp) return;
      const data = await resp.json().catch(() => ({}));
      showAlert(data.mensaje || data.error || (resp.ok ? "Listo. Usuario desactivado." : "No se pudo desactivar el usuario."), resp.ok ? "success" : "error");
      cargarUsuarios();
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    }
  }

  async function activarUsuario(u) {
    try {
      const resp = await authFetch(API + u.id + "/", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: true }),
      });
      if (!resp) return;
      if (resp.ok) showAlert(`Listo. ${u.username} puede volver a entrar.`, "success");
      else showAlert(await mensajeDeError(resp, "No se pudo activar el usuario."), "error");
      cargarUsuarios();
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    }
  }

  async function cerrarSesionUsuario(u) {
    const ok = await showConfirm(`${u.nombre} ${u.apellido} va a tener que volver a entrar en todos sus dispositivos.`,
                                 "Cerrar su sesión", { aceptar: "Cerrar su sesión", peligro: false });
    if (!ok) return;
    try {
      const resp = await authFetch(API + u.id + "/", { method: "POST" });
      if (!resp) return;
      const data = await resp.json().catch(() => ({}));
      showAlert(data.mensaje || data.error || (resp.ok ? "Listo. Sesión cerrada." : "No se pudo cerrar la sesión."), resp.ok ? "success" : "error");
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    }
  }

  cargarUsuarios();
})();
