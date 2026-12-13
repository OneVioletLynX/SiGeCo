// Aviso global. Si el mensaje empieza con una frase corta terminada en punto
// ("Listo.", "No se pudo guardar.") y sigue con más texto, esa frase va en
// negrita (design.md §10). Siempre como texto: nunca interpreta HTML.
window.showAlert = function(message, type = "default") {
    const alertBox = document.getElementById("customAlert");
    const alertMsg = document.getElementById("customAlertMessage");

    const texto = String(message ?? "");
    const partes = texto.match(/^([^.!?]{2,32}[.!?])\s+(\S[\s\S]*)$/);
    alertMsg.textContent = "";
    if (partes) {
        const fuerte = document.createElement("strong");
        fuerte.textContent = partes[1];
        alertMsg.append(fuerte, " " + partes[2]);
    } else {
        alertMsg.textContent = texto;
    }

    alertBox.className = "custom-alert";
    if (type !== "default") alertBox.classList.add(type);
    alertBox.classList.add("show");

    clearTimeout(window.showAlert._timer);
    window.showAlert._timer = setTimeout(() => {
        alertBox.classList.remove("show");
    }, Math.min(6000, Math.max(2500, texto.length * 55)));
};

// Confirmación global. `opciones`:
//   aceptar: texto del botón que confirma (un verbo con su objeto)
//   cancelar: texto del botón que cancela
//   peligro: true (por defecto) pinta el botón de rojo; false, primario
// El mensaje puede traer saltos de línea. Escape cancela; Enter confirma.
window.showConfirm = function(message, title = "Confirmación", opciones = {}) {
    return new Promise(resolve => {
        const modal = document.getElementById("confirmModal");
        const msg = document.getElementById("confirmMessage");
        const ttl = document.getElementById("confirmTitle");
        const cancel = document.getElementById("confirmCancel");
        const accept = document.getElementById("confirmAccept");

        msg.textContent = message;
        ttl.textContent = title;
        accept.textContent = opciones.aceptar || "Confirmar";
        cancel.textContent = opciones.cancelar || "Cancelar";
        accept.className = "btn " + (opciones.peligro === false ? "btn-primary" : "btn-danger");

        modal.classList.remove("hidden");
        modal.style.display = "flex";
        accept.focus();

        const onKey = e => {
            // Se corta acá (fase de captura): si no, el mismo Escape cerraba
            // también el modal que estaba abajo de la confirmación.
            if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cerrar(false); }
        };
        const cerrar = valor => {
            document.removeEventListener("keydown", onKey, true);
            modal.style.display = "none";
            modal.classList.add("hidden");
            resolve(valor);
        };
        document.addEventListener("keydown", onKey, true);

        cancel.onclick = () => cerrar(false);
        accept.onclick = () => cerrar(true);
    });
};

// ---------------------------------------------------------------------
// Formatos únicos del sistema (design.md §12)
// ---------------------------------------------------------------------
// $ 80.000,00
window.fmtImporte = function(n) {
    return "$ " + Number(n || 0).toLocaleString("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
};
// 08/12/2026 a partir de una fecha ISO (o un Date)
window.fmtFecha = function(valor) {
    if (!valor) return "—";
    const soloFecha = /^\d{4}-\d{2}-\d{2}$/.test(valor) ? valor + "T00:00:00" : valor;
    const d = valor instanceof Date ? valor : new Date(soloFecha);
    if (isNaN(d)) return "—";
    return d.toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit", year: "numeric" });
};
// 21:38
window.fmtHora = function(valor) {
    if (!valor) return "—";
    const d = valor instanceof Date ? valor : new Date(valor);
    if (isNaN(d)) return "—";
    return d.toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit", hour12: false });
};
// Fecha de hoy en formato ISO (AAAA-MM-DD), en hora local
window.hoyISO = function() {
    const d = new Date();
    d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
    return d.toISOString().slice(0, 10);
};
// Escapa texto para insertarlo en HTML o en un atributo
window.escHtml = function(t) {
    return String(t ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[m]);
};
// Bloque de estado de una lista: vacio | cargando | error (design.md §10)
window.stateBox = function(tipo, titulo, detalle, boton) {
    const btn = boton ? `<br><button type="button" class="btn btn-secondary btn-sm" data-accion="${escHtml(boton.accion)}">${escHtml(boton.texto)}</button>` : "";
    return `<div class="state-box${tipo === "error" ? " error" : ""}"><p class="titulo">${escHtml(titulo)}</p><p>${escHtml(detalle || "")}</p>${btn}</div>`;
};
// Botón en estado "guardando": se deshabilita y cambia su texto hasta que
// se llama a la función que devuelve.
window.botonOcupado = function(btn, texto) {
    const original = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = texto;
    return () => { btn.disabled = false; btn.innerHTML = original; };
};


// Botón de ojo de los campos de contraseña (.campo-clave con un botón
// data-ver-clave): muestra u oculta lo escrito. Mismo comportamiento que
// Acceso.botonVerClave de las pantallas sin sesión.
document.addEventListener("click", e => {
  const btn = e.target.closest("[data-ver-clave]");
  if (!btn) return;
  const input = btn.closest(".campo-clave")?.querySelector("input");
  if (!input) return;
  const ver = input.type === "password";
  input.type = ver ? "text" : "password";
  const texto = ver ? "Ocultar contraseña" : "Mostrar contraseña";
  btn.title = texto;
  btn.setAttribute("aria-label", texto);
  btn.setAttribute("aria-pressed", String(ver));
  btn.querySelector(".material-icons").textContent = ver ? "visibility_off" : "visibility";
});

// Descarga un archivo de la API (con la sesión) y lo guarda con `nombre`.
// El botón queda ocupado mientras se genera.
window.descargarArchivo = async function (url, nombre, boton) {
  const liberar = boton ? botonOcupado(boton, "Generando…") : () => {};
  try {
    const resp = await authFetch(url);
    if (!resp || !resp.ok) { showAlert("No se pudo generar el archivo. Volvé a intentar en un momento.", "error"); return; }
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(await resp.blob());
    enlace.download = nombre;
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    URL.revokeObjectURL(enlace.href);
  } catch {
    showAlert("No se pudo generar el archivo. Revisá la conexión.", "error");
  } finally {
    liberar();
  }
};
