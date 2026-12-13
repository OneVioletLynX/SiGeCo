// Armado común de todas las pantallas con sesión (base.html): acceso por rol,
// menú lateral (colapsable en escritorio, desplegable en pantallas chicas),
// datos del instituto y buscador de alumnos de la barra superior.
(function () {
  const raiz = document.documentElement;
  const $ = id => document.getElementById(id);

  // =====================================================================
  // Acceso por rol. La sesión está en cookies HttpOnly (ADM-04): acá solo se
  // leen los datos de pantalla. El middleware del frontend ya validó la
  // cookie al servir la página; el ocultamiento del menú es solo visual.
  // =====================================================================
  const nombre   = localStorage.getItem("sigeco_nombre") || "";
  const rol      = localStorage.getItem("sigeco_rol");
  const permisos = JSON.parse(localStorage.getItem("sigeco_permisos") || "[]");

  if (!rol) { window.logout(); return; }

  // ADM-28: si la última actividad (en cualquier pestaña) fue hace más de 60
  // minutos, se cierra la sesión; si no, se cuenta cada uso de la pantalla.
  if (window.sesionInactiva()) { window.cerrarPorInactividad(); return; }
  (function vigilarInactividad() {
    let marcado = 0;
    const marcar = () => {
      const ahora = Date.now();
      if (ahora - marcado < 15000) return;        // no escribir en cada movimiento
      marcado = ahora;
      try { localStorage.setItem("sigeco_ultima_actividad", String(ahora)); } catch (_) {}
    };
    marcar();
    ["click", "keydown", "mousemove", "wheel", "scroll", "touchstart"].forEach(ev =>
      document.addEventListener(ev, marcar, { passive: true, capture: true }));
    setInterval(() => { if (window.sesionInactiva()) window.cerrarPorInactividad(); }, 60000);
  })();

  // Nombre y rol de la barra (NUC-45): el rol con su nombre completo, y sin
  // repetirlo si el usuario se llama igual que su rol ("Admin / Admin").
  const ROLES = { ADMIN: "Administración", SECRETARIA: "Secretaría", COORDINADOR: "Coordinación" };
  const rolTexto = ROLES[rol] || (rol.charAt(0) + rol.slice(1).toLowerCase());
  $("headerNombreUsuario").textContent = nombre || rolTexto;
  $("headerRolUsuario").textContent = nombre && nombre.toLowerCase() !== rol.toLowerCase() ? rolTexto : "";

  document.querySelectorAll("[data-seccion]").forEach(el => {
    if (permisos.includes(el.getAttribute("data-seccion"))) el.style.display = el.dataset.display || "block";
  });
  const buscador = $("buscadorGlobal");
  if (buscador && permisos.includes("alumnos")) buscador.style.display = "flex";

  const mapaSecciones = {
    "/cobros/":                "cobros",
    "/alumnos/":               "alumnos",
    "/carreras/":              "carreras",
    "/mensajes/":              "mensajes",
    "/reportes/estadisticas/": "estadisticas",
    "/reportes/":              "reportes",
    "/administracion/":        "administracion",
  };
  const ruta = window.location.pathname;
  const seccionRuta = Object.entries(mapaSecciones).find(([prefijo]) => ruta.startsWith(prefijo));
  if (seccionRuta && !permisos.includes(seccionRuta[1])) { window.location.href = "/inicio/"; return; }

  $("btnLogout").addEventListener("click", e => { e.preventDefault(); window.logout(); });

  // =====================================================================
  // Menú lateral
  // =====================================================================
  const sidebar = $("sidebar"), velo = $("menuVelo"), btnMenu = $("btnMenu");
  const esChica = () => window.matchMedia("(max-width: 1023px)").matches;

  // Ítem activo: el href más largo que coincide con la ruta, para no marcar
  // dos secciones a la vez ("/reportes/" y "/reportes/estadisticas/").
  const links = Array.from(sidebar.querySelectorAll("a.sidebar-link"));
  let mejor = null;
  links.forEach(a => {
    const href = a.getAttribute("href");
    if (href && ruta.startsWith(href) && (!mejor || href.length > mejor.getAttribute("href").length)) mejor = a;
  });
  if (mejor) {
    mejor.classList.add("activo");
    mejor.setAttribute("aria-current", "page");
    const sub = mejor.closest(".submenu");
    if (sub) {
      sub.hidden = false;
      const toggle = sub.previousElementSibling;
      toggle.classList.add("activo");
      toggle.setAttribute("aria-expanded", "true");
    }
  }

  // Con el menú achicado solo se ven los íconos: el nombre va en el title.
  links.concat(Array.from(sidebar.querySelectorAll("button.sidebar-link"))).forEach(el => {
    const texto = el.querySelector(".texto");
    if (texto && !el.title) el.title = texto.textContent.trim();
  });

  // Submenú de Administración. Achicado, el botón lleva directo al Resumen.
  sidebar.querySelectorAll(".submenu-toggle").forEach(btn => {
    btn.addEventListener("click", () => {
      if (raiz.classList.contains("menu-colapsado") && !esChica()) {
        window.location.href = btn.dataset.href;
        return;
      }
      const sub = $(btn.dataset.submenu);
      sub.hidden = !sub.hidden;
      btn.setAttribute("aria-expanded", String(!sub.hidden));
    });
  });

  function actualizarBotones() {
    const colapsado = raiz.classList.contains("menu-colapsado");
    const abierto = esChica() ? raiz.classList.contains("menu-abierto") : !colapsado;
    btnMenu.setAttribute("aria-expanded", String(abierto));
    const btnColapsar = $("btnColapsar");
    const texto = colapsado ? "Agrandar menú" : "Achicar menú";
    btnColapsar.querySelector(".material-icons").textContent = colapsado ? "chevron_right" : "chevron_left";
    btnColapsar.querySelector(".texto").textContent = texto;
    btnColapsar.title = texto;
    btnColapsar.setAttribute("aria-label", texto);
  }

  function alternarColapsado() {
    const colapsado = raiz.classList.toggle("menu-colapsado");
    try { localStorage.setItem("sigeco_menu_colapsado", colapsado ? "1" : "0"); } catch (_) {}
    actualizarBotones();
  }

  function abrirMovil(abrir) {
    raiz.classList.toggle("menu-abierto", abrir);
    velo.hidden = !abrir;
    actualizarBotones();
    if (abrir) (sidebar.querySelector(".sidebar-link.activo") || sidebar.querySelector(".sidebar-link")).focus();
  }

  btnMenu.addEventListener("click", () => {
    if (esChica()) abrirMovil(!raiz.classList.contains("menu-abierto"));
    else alternarColapsado();
  });
  $("btnColapsar").addEventListener("click", alternarColapsado);
  velo.addEventListener("click", () => abrirMovil(false));
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && raiz.classList.contains("menu-abierto")) { abrirMovil(false); btnMenu.focus(); }
  });
  window.matchMedia("(max-width: 1023px)").addEventListener("change", () => abrirMovil(false));
  actualizarBotones();

  // =====================================================================
  // Datos del instituto: nombre en la barra y color principal (design.md
  // §13, idea g). Se muestra lo guardado en la pestaña para no parpadear y
  // se vuelve a pedir siempre, así un cambio hecho en Configuración (en esta
  // u otra pestaña) se ve en la próxima pantalla (ERR-036).
  // =====================================================================
  function aplicarConfig(c) {
    if (!c) return;
    if (c.nombre) $("nombreInstituto").textContent = c.nombre;
    if (/^#[0-9a-fA-F]{6}$/.test(c.color_primario || "")) window.colorInstituto(c.color_primario);
    // Logo (ADM-27): reemplaza al ícono de la marca; sin logo vuelve el ícono.
    const marca = document.querySelector(".app-marca");
    if (marca) {
      let img = marca.querySelector(".app-logo");
      const icono = marca.querySelector(".material-icons");
      if (c.logo_version) {
        if (!img) {
          img = document.createElement("img");
          img.className = "app-logo";
          img.alt = "";
          img.addEventListener("error", () => { img.remove(); if (icono) icono.hidden = false; });
          marca.insertBefore(img, marca.firstChild);
        }
        img.src = `${window.API_BASE}/config/logo/?v=${encodeURIComponent(c.logo_version)}`;
        if (icono) icono.hidden = true;
      } else {
        if (img) img.remove();
        if (icono) icono.hidden = false;
      }
    }
  }
  window.aplicarConfigInstituto = function (c) {
    try { sessionStorage.setItem("sigeco_config", JSON.stringify(c)); } catch (_) {}
    aplicarConfig(c);
  };
  try { aplicarConfig(JSON.parse(sessionStorage.getItem("sigeco_config") || "null")); } catch (_) {}
  authFetch(window.API_BASE + "/config/api/")
    .then(r => (r && r.ok ? r.json() : null))
    .then(c => { if (c) window.aplicarConfigInstituto(c); })
    .catch(() => {});

  // =====================================================================
  // Buscador de alumnos de la barra (NUC-44).
  // =====================================================================
  const input = $("buscadorGlobalInput"), lista = $("buscadorGlobalResultados");
  if (!input || !permisos.includes("alumnos")) return;

  let pedido = 0, temporizador = null, elegido = -1, opciones = [];

  function cerrar() {
    lista.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    elegido = -1;
  }
  function marcar(i) {
    opciones.forEach((li, j) => li.classList.toggle("activa", j === i));
    elegido = i;
    if (opciones[i]) {
      input.setAttribute("aria-activedescendant", opciones[i].id);
      opciones[i].scrollIntoView({ block: "nearest" });
    }
  }
  function mostrar(html) {
    lista.innerHTML = html;
    lista.hidden = false;
    input.setAttribute("aria-expanded", "true");
    opciones = Array.from(lista.querySelectorAll("[role=option]"));
    elegido = -1;
  }

  async function buscar(texto) {
    const n = ++pedido;
    mostrar(`<li class="buscador-estado">Buscando…</li>`);
    try {
      const url = `${window.API_BASE}/api/alumnos/?estado=all&limite=8&search=${encodeURIComponent(texto)}`;
      const resp = await authFetch(url);
      if (n !== pedido || !resp) return;
      if (!resp.ok) throw new Error(resp.status);
      const alumnos = await resp.json();
      const todos = `/alumnos/alumnos/?buscar=${encodeURIComponent(texto)}`;
      if (!alumnos.length) {
        mostrar(`<li class="buscador-estado">Ningún alumno coincide con “${escHtml(texto)}”.</li>`);
        return;
      }
      mostrar(alumnos.map((a, i) => {
        const carreras = (a.carreras || []).filter(c => c.activa).map(c => c.descripcion);
        const detalle = [a.dni ? `DNI ${a.dni}` : "", carreras.join(", ") || a.estado_nombre || ""].filter(Boolean).join(" · ");
        return `<li role="option" id="buscador-op-${i}" data-href="/alumnos/${encodeURIComponent(a.id_alumno)}/">
          <span class="nombre">${escHtml(a.apellido)}, ${escHtml(a.nombre)}</span>
          <span class="dato-secundario">${escHtml(detalle)}</span></li>`;
      }).join("") + `<li role="option" id="buscador-op-todos" class="ver-todos" data-href="${escHtml(todos)}">Ver todos los resultados en Alumnos</li>`);
    } catch (err) {
      if (n === pedido) mostrar(`<li class="buscador-estado error">No se pudo buscar. Probá de nuevo.</li>`);
    }
  }

  input.addEventListener("input", () => {
    clearTimeout(temporizador);
    const texto = input.value.trim();
    if (texto.length < 2) { pedido++; cerrar(); return; }
    temporizador = setTimeout(() => buscar(texto), 250);
  });
  input.addEventListener("keydown", e => {
    if (e.key === "ArrowDown" && opciones.length) { e.preventDefault(); marcar((elegido + 1) % opciones.length); }
    else if (e.key === "ArrowUp" && opciones.length) { e.preventDefault(); marcar((elegido - 1 + opciones.length) % opciones.length); }
    else if (e.key === "Enter") {
      e.preventDefault();
      // Sin elegir con las flechas: si hay un solo alumno, su ficha; si no,
      // la lista completa en Alumnos.
      const op = opciones[elegido] || (opciones.length === 2 ? opciones[0] : opciones[opciones.length - 1]);
      if (op) window.location.href = op.dataset.href;
    } else if (e.key === "Escape") { cerrar(); input.blur(); }
  });
  lista.addEventListener("mousedown", e => {
    const op = e.target.closest("[role=option]");
    if (op) { e.preventDefault(); window.location.href = op.dataset.href; }
  });
  input.addEventListener("blur", () => setTimeout(cerrar, 100));
  input.addEventListener("focus", () => { if (input.value.trim().length >= 2 && lista.innerHTML) { lista.hidden = false; input.setAttribute("aria-expanded", "true"); } });
  // ---- Filas que se abren con un clic, también con teclado (NUC-46) ----
  // Las tablas marcan con .fila-enlace las filas que llevan a otra pantalla o
  // abren un detalle. Acá se vuelven alcanzables con Tab y se abren con Enter
  // o Espacio, simulando el clic que ya escucha cada pantalla. Si la pantalla
  // ya atendió la tecla (preventDefault), no se repite.
  function filasConTeclado(raiz) {
    raiz.querySelectorAll?.("tr.fila-enlace:not([tabindex])").forEach(tr => tr.setAttribute("tabindex", "0"));
  }
  filasConTeclado(document);
  new MutationObserver(cambios => {
    cambios.forEach(c => c.addedNodes.forEach(n => {
      if (n.nodeType !== 1) return;
      if (n.matches("tr.fila-enlace:not([tabindex])")) n.setAttribute("tabindex", "0");
      filasConTeclado(n);
    }));
  }).observe(document.getElementById("contenido") || document.body, { childList: true, subtree: true });

  document.addEventListener("keydown", e => {
    if (e.defaultPrevented || (e.key !== "Enter" && e.key !== " ")) return;
    const tr = e.target;
    if (!(tr instanceof HTMLTableRowElement) || !tr.classList.contains("fila-enlace")) return;
    e.preventDefault();
    tr.click();
  });
  // ---- Foco dentro de los modales (NUC-46) ----
  // Con un modal abierto, Tab y Shift+Tab giran entre sus controles y no se
  // escapan a la pantalla de atrás. Si hay dos abiertos (una confirmación
  // sobre un formulario: la confirmación va al final de base.html), manda el
  // último del documento.
  const ENFOCABLES = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
    'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  document.addEventListener("keydown", e => {
    if (e.key !== "Tab" || e.defaultPrevented) return;
    const abiertos = [...document.querySelectorAll(".modal, .confirm-overlay")].filter(m => getComputedStyle(m).display !== "none");
    const modal = abiertos[abiertos.length - 1];
    if (!modal) return;
    const controles = [...modal.querySelectorAll(ENFOCABLES)].filter(el => el.offsetParent !== null || el === document.activeElement);
    if (!controles.length) return;
    const primero = controles[0], ultimo = controles[controles.length - 1];
    const adentro = modal.contains(document.activeElement);
    if (!adentro || (e.shiftKey && document.activeElement === primero)) {
      e.preventDefault();
      (e.shiftKey ? ultimo : primero).focus();
    } else if (!e.shiftKey && document.activeElement === ultimo) {
      e.preventDefault();
      primero.focus();
    }
  });
})();
