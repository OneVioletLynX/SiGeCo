// Admin permisos: lógica de la pantalla (antes estaba dentro de la plantilla, NUC-26).
(async function () {
  const SECCION_LABELS = {
    cobros: "Cobros", alumnos: "Alumnos", carreras: "Carreras", mensajes: "Mensajería",
    reportes: "Reportes", estadisticas: "Estadísticas", administracion: "Administración",
  };
  const ROL_LABELS = { ADMIN: "Administrador", SECRETARIA: "Secretaria", COORDINADOR: "Coordinador" };

  const tabla = document.getElementById("tablaPermisos");
  const tbody = tabla.querySelector("tbody");
  tbody.innerHTML = `<tr><td>${stateBox("cargando", "Cargando…", "Trayendo los permisos de cada rol.")}</td></tr>`;
  let datos;
  try {
    const resp = await authFetch(window.API_BASE + "/usuarios/api/permisos-matriz/");
    if (!resp) return;
    if (!resp.ok) throw new Error();
    datos = await resp.json();
  } catch {
    tbody.innerHTML = `<tr><td>${stateBox("error", "No se pudieron cargar los permisos.", "Recargá la página para volver a intentar.")}</td></tr>`;
    return;
  }
  const { roles, secciones, matriz } = datos;

  tabla.querySelector("thead tr").innerHTML =
    `<th>Sección</th>` + roles.map(r => `<th>${escHtml(ROL_LABELS[r] || r)}</th>`).join("");

  tabla.querySelector("tbody").innerHTML = secciones.map(s => `
    <tr>
      <td>${escHtml(SECCION_LABELS[s] || s)}</td>
      ${roles.map(r => {
        const tiene = (matriz[r] || []).includes(s);
        return `<td>${tiene ? '<span class="chip chip-ok"><span class="dot"></span>Puede entrar</span>' : '<span class="chip chip-neutro"><span class="dot"></span>Sin acceso</span>'}</td>`;
      }).join("")}
    </tr>
  `).join("");
})();
