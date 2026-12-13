// Ayudas de las pantallas sin sesión (ingreso y contraseñas). No cargan
// script.js ni auth.js: no hay sesión, y esto es lo único que necesitan.
window.Acceso = {
  esc(t) {
    return String(t ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[m]);
  },

  // Aviso arriba del formulario: tipo error | ok | info | aviso
  aviso(id, tipo, titulo, texto) {
    const el = document.getElementById(id);
    el.className = `aviso aviso-${tipo}`;
    el.setAttribute("role", tipo === "error" ? "alert" : "status");
    el.innerHTML = `<span><strong>${this.esc(titulo)}</strong> ${this.esc(texto || "")}</span>`;
    el.hidden = false;
  },

  // Error debajo de un campo (design.md §6)
  errorCampo(idCampo, texto) {
    const input = document.getElementById(idCampo);
    const field = input.closest(".field");
    field.classList.add("has-error");
    input.setAttribute("aria-invalid", "true");
    const msg = document.getElementById(`error-${idCampo}`);
    if (msg) { msg.textContent = texto; input.setAttribute("aria-describedby", msg.id); }
    if (!document.querySelector(".has-error .form-control:focus")) input.focus();
  },

  limpiar(form, idAviso) {
    form.querySelectorAll(".field.has-error").forEach(f => f.classList.remove("has-error"));
    form.querySelectorAll("[aria-invalid]").forEach(i => i.removeAttribute("aria-invalid"));
    form.querySelectorAll(".error-msg").forEach(m => { m.textContent = ""; });
    if (idAviso) document.getElementById(idAviso).hidden = true;
  },

  ocupado(btn, texto) {
    const original = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = texto;
    return () => { btn.disabled = false; btn.innerHTML = original; };
  },

  // Botón de ojo para mostrar u ocultar la contraseña
  botonVerClave(idBoton, idCampo) {
    const btn = document.getElementById(idBoton), input = document.getElementById(idCampo);
    if (!btn || !input) return;
    btn.addEventListener("click", () => {
      const ver = input.type === "password";
      input.type = ver ? "text" : "password";
      const texto = ver ? "Ocultar contraseña" : "Mostrar contraseña";
      btn.title = texto;
      btn.setAttribute("aria-label", texto);
      btn.setAttribute("aria-pressed", String(ver));
      btn.querySelector(".material-icons").textContent = ver ? "visibility_off" : "visibility";
    });
  },
};
