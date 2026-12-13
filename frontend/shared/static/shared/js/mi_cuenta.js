// Mi cuenta: datos propios (ADM-23) y cambio de contraseña con la actual (ADM-20).
(function () {
  const API = window.API_BASE + "/usuarios/api/mi-cuenta/";
  const ROLES = { ADMIN: "Administrador", SECRETARIA: "Secretaria", COORDINADOR: "Coordinador" };
  const $ = id => document.getElementById(id);
  const btnEnlace = $("btnCambiarPassword");

  function limpiar(form) {
    form.querySelectorAll(".field.has-error").forEach(f => f.classList.remove("has-error"));
    form.querySelectorAll(".error-msg").forEach(m => { m.textContent = ""; });
  }
  function marcar(id, msg) {
    $(id).closest(".field").classList.add("has-error");
    $("error-" + id).textContent = msg;
  }

  function mostrarCorreo(email) {
    $("avisoSinCorreo").hidden = !!email;
    btnEnlace.disabled = !email;
  }

  async function cargar() {
    try {
      const resp = await authFetch(API);
      if (!resp) return;
      if (!resp.ok) throw new Error();
      const u = await resp.json();
      $("cuentaNombre").value = u.nombre || "";
      $("cuentaApellido").value = u.apellido || "";
      $("cuentaEmail").value = u.email || "";
      $("cuentaUsername").textContent = u.username;
      // Rol en gris para todos (design.md §7)
      $("cuentaRolBadge").textContent = ROLES[u.rol] || u.rol;
      mostrarCorreo(u.email);
    } catch {
      showAlert("No se pudieron cargar tus datos. Recargá la página.", "error");
    }
  }

  $("formDatos").addEventListener("submit", async e => {
    e.preventDefault();
    const form = e.currentTarget;
    limpiar(form);
    const nombre = $("cuentaNombre").value.trim();
    const apellido = $("cuentaApellido").value.trim();
    const email = $("cuentaEmail").value.trim();
    let ok = true;
    if (!nombre)   { marcar("cuentaNombre", "Escribí tu nombre."); ok = false; }
    if (!apellido) { marcar("cuentaApellido", "Escribí tu apellido."); ok = false; }
    if (email && !/^\S+@\S+\.\S+$/.test(email)) { marcar("cuentaEmail", "Revisá el correo: falta la @ o el dominio."); ok = false; }
    if (!ok) return;

    const liberar = botonOcupado($("btnGuardarDatos"), "Guardando…");
    try {
      const resp = await authFetch(API, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nombre, apellido, email }),
      });
      if (!resp) return;
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        const campos = { nombre: "cuentaNombre", apellido: "cuentaApellido", email: "cuentaEmail" };
        Object.entries(data.errores || {}).forEach(([k, msg]) => campos[k] && marcar(campos[k], msg));
        showAlert(data.error || "No se pudieron guardar tus datos.", "error");
        return;
      }
      mostrarCorreo(data.email);
      // El nombre de la barra superior sale de localStorage (layout.js)
      localStorage.setItem("sigeco_nombre", data.nombre);
      const enLaBarra = document.getElementById("headerNombreUsuario");
      if (enLaBarra) enLaBarra.textContent = data.nombre;
      showAlert(data.mensaje || "Listo. Tus datos quedaron guardados.", "success");
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  $("formClave").addEventListener("submit", async e => {
    e.preventDefault();
    const form = e.currentTarget;
    limpiar(form);
    const actual = $("claveActual").value;
    const nueva = $("claveNueva").value;
    let ok = true;
    if (!actual) { marcar("claveActual", "Escribí tu contraseña actual."); ok = false; }
    if (nueva.length < 8) { marcar("claveNueva", "La contraseña tiene que tener al menos 8 caracteres."); ok = false; }
    else if (nueva !== $("claveNueva2").value) { marcar("claveNueva2", "Las dos contraseñas no coinciden: escribí la misma."); ok = false; }
    if (!ok) return;

    const liberar = botonOcupado($("btnCambiarClave"), "Cambiando…");
    try {
      const resp = await authFetch(API + "contrasena/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ actual, nueva }),
      });
      if (!resp) return;
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        const campos = { actual: "claveActual", nueva: "claveNueva" };
        Object.entries(data.errores || {}).forEach(([k, msg]) => campos[k] && marcar(campos[k], msg));
        showAlert(data.error || "No se pudo cambiar la contraseña.", "error");
        return;
      }
      form.reset();
      showAlert(data.mensaje || "Listo. Cambiaste tu contraseña.", "success");
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  btnEnlace.addEventListener("click", async () => {
    const liberar = botonOcupado(btnEnlace, "Enviando…");
    try {
      const resp = await authFetch(window.API_BASE + "/usuarios/api/password/solicitar-cambio/", { method: "POST" });
      if (!resp) return;
      const data = await resp.json().catch(() => ({}));
      showAlert(data.mensaje || data.error || (resp.ok ? "Listo. Revisá tu correo." : "No se pudo mandar el enlace."), resp.ok ? "success" : "error");
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  cargar();
})();
