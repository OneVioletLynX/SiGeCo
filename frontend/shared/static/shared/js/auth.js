// Funciones de autenticación globales — cargadas desde base.html antes que los scripts de página
//
// La sesión (tokens JWT) viaja en cookies HttpOnly que pone el backend al
// entrar y al renovar: ningún script las puede leer (ADM-04). Por eso acá no
// se maneja ningún token: los pedidos van con `credentials: "include"` y el
// navegador manda las cookies solo. En localStorage quedan solo datos para la
// pantalla (rol, nombre, permisos); el servidor controla los permisos igual.

const API_SESION = window.API_BASE + "";

// Hay sesión iniciada en este navegador (no dice si sigue vigente: eso lo
// responde el servidor). Se llama getToken por compatibilidad con las
// pantallas, que lo usan solo para saber si hay que mandar al login.
window.haySesion = function () {
  return !!localStorage.getItem("sigeco_rol");
};
window.getToken = function () {
  return window.haySesion() ? "cookie" : "";
};

window.limpiarSesionLocal = function () {
  ["sigeco_access", "sigeco_refresh", "sigeco_rol", "sigeco_nombre", "sigeco_permisos", "sigeco_ultima_actividad"]
    .forEach(k => localStorage.removeItem(k));
};

// ADM-28: cierre de sesión por inactividad. La última actividad (clic, tecla,
// movimiento, desplazamiento) se guarda en localStorage, así cuenta para todas
// las pestañas abiertas. Los pedidos automáticos de fondo no cuentan.
// 30 minutos (pedido del curso, nov-2025; antes 60). Si cambia, cambiar
// también MINUTOS_INACTIVIDAD en login.html.
window.MINUTOS_INACTIVIDAD = 30;
window.sesionInactiva = function () {
  const ultima = Number(localStorage.getItem("sigeco_ultima_actividad") || 0);
  return !!ultima && Date.now() - ultima > window.MINUTOS_INACTIVIDAD * 60000;
};
window.cerrarPorInactividad = async function () {
  if (window._saliendo) return;
  window._saliendo = true;
  window.limpiarSesionLocal();
  try {
    await fetch(`${API_SESION}/usuarios/api/logout/`, { method: "POST", credentials: "include" });
  } catch { /* sin conexión: las cookies vencen solas */ }
  window.location.href = "/?sesion=inactividad";
};

window.logout = async function () {
  // Si ya se está saliendo por inactividad, no pisar esa redirección (que
  // lleva el aviso) con la de un pedido de la pantalla que quedó sin sesión.
  if (window._saliendo) return;
  window._saliendo = true;
  window.limpiarSesionLocal();
  try {
    await fetch(`${API_SESION}/usuarios/api/logout/`, { method: "POST", credentials: "include" });
  } catch { /* sin conexión: las cookies vencen solas */ }
  window.location.href = "/";
};

// Semáforo: evita múltiples refreshes simultáneos
window._refreshPromise = null;

window.tryRefreshToken = async function () {
  if (window._refreshPromise) return window._refreshPromise;

  window._refreshPromise = (async () => {
    try {
      const resp = await fetch(`${API_SESION}/api/token/refresh/`, {
        method:      "POST",
        credentials: "include",
      });
      return resp.ok;
    } catch {
      return false;
    } finally {
      window._refreshPromise = null;
    }
  })();

  return window._refreshPromise;
};

window.authFetch = async function (url, options = {}) {
  if (!window.haySesion()) { window.logout(); return; }

  const pedir = () => fetch(url, { ...options, credentials: "include" });

  let resp = await pedir();

  if (resp.status === 401) {
    const refreshed = await window.tryRefreshToken();
    if (!refreshed) { window.logout(); return; }
    resp = await pedir();
    if (resp.status === 401) { window.logout(); return; }
  }

  return resp;
};
