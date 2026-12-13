// Deudores: alumnos con cuotas adeudadas, con carrera, antigüedad de la
// deuda y contacto. Pagina, filtra y ordena en el servidor.
document.addEventListener("DOMContentLoaded", () => {
  if (!getToken()) { logout(); return; }

  const API = window.API_BASE;
  const $ = id => document.getElementById(id);
  const esc = escHtml;
  const tbody = document.querySelector("#tablaDeudores tbody");
  const COLUMNAS = 7;

  const inicial = new URLSearchParams(window.location.search);
  const filtros = { search: "", carrera: "", solo_vencidas: inicial.get("solo_vencidas") === "1" ? "1" : "", incluir_historica: "" };
  $("soloVencidas").checked = !!filtros.solo_vencidas;
  let ordering = "";

  const pager = crearPaginador($("paginador"), {
    porPagina: 20, etiqueta: "alumnos", claveStorage: "deudores", onChange: () => cargar(),
  });
  habilitarOrden($("tablaDeudores"), {
    onOrden: (campo, asc) => { ordering = (asc ? "" : "-") + campo; pager.irA(1); cargar(); },
  });

  function construirParams() {
    const p = new URLSearchParams();
    Object.entries(filtros).forEach(([k, v]) => { if (v) p.set(k, v); });
    if (ordering) p.set("ordering", ordering);
    return p;
  }
  function filaEstado(html) { tbody.innerHTML = `<tr><td colspan="${COLUMNAS}">${html}</td></tr>`; }
  function hayFiltros() { return Object.values(filtros).some(Boolean); }

  function atraso(dias) {
    if (!dias) return "En término";
    if (dias < 60) return `${dias} ${dias === 1 ? "día" : "días"} de atraso`;
    const meses = Math.round(dias / 30);
    if (meses < 24) return `${meses} meses de atraso`;
    return `${Math.floor(dias / 365)} años de atraso`;
  }

  async function cargar() {
    filaEstado(stateBox("cargando", "Cargando…", "Trayendo los alumnos con deuda."));
    const p = construirParams();
    p.set("limit", pager.porPagina);
    p.set("offset", pager.offset);
    const resp = await authFetch(`${API}/ctacte/deudores/?${p}`);
    if (!resp) return;
    if (!resp.ok) {
      $("resumen").textContent = "";
      filaEstado(stateBox("error", "No se pudo cargar la lista de deudores", "El servidor no respondió bien.", { accion: "reintentar", texto: "Reintentar" }));
      return;
    }
    const data = await resp.json();
    pager.setTotal(data.total || 0);
    $("resumen").innerHTML = data.total
      ? `<strong>${Number(data.total).toLocaleString("es-AR")}</strong> ${data.total === 1 ? "alumno" : "alumnos"} · <strong>${Number(data.cuotas_total).toLocaleString("es-AR")}</strong> ${data.cuotas_total === 1 ? "cuota adeudada" : "cuotas adeudadas"} · deuda total <strong>${fmtImporte(data.deuda_total)}</strong>`
      : "";
    const filas = data.resultados || [];
    if (!filas.length) {
      filaEstado(hayFiltros()
        ? stateBox("vacio", "Ningún alumno con deuda coincide con el filtro", "Probá con otra búsqueda o sacá algún filtro.", { accion: "limpiar", texto: "Limpiar filtros" })
        : stateBox("vacio", "Nadie debe cuotas", "Todos los alumnos están al día."));
      return;
    }
    tbody.innerHTML = filas.map(d => `
      <tr class="fila-enlace" data-alumno="${d.id_alumno}">
        <td>${esc(`${d.apellido}, ${d.nombre}`)}${d.dni ? `<span class="dato-secundario">DNI ${esc(d.dni)}</span>` : ""}</td>
        <td>${esc(d.carreras.join(" / ") || "—")}</td>
        <td class="num">${d.cuotas}${d.vencidas ? `<span class="dato-secundario">${d.vencidas} ${d.vencidas === 1 ? "vencida" : "vencidas"}</span>` : ""}</td>
        <td>${esc(d.desde || "—")}<span class="dato-secundario">${atraso(d.dias_atraso)}</span></td>
        <td>${esc(d.telefono || "—")}<span class="dato-secundario">${esc(d.email || "Sin correo")}</span></td>
        <td class="num"><strong>${fmtImporte(d.deuda)}</strong></td>
        <td class="acciones-fila">
          <a class="icon-btn" href="/cobros/cobros/?alumno=${d.id_alumno}" title="Cobrar" aria-label="Cobrar a ${esc(d.apellido)}"><span class="material-icons">payments</span></a>
          <a class="icon-btn" href="/cobros/estado-cuenta/${d.id_alumno}/" target="_blank" rel="noopener" title="Estado de cuenta" aria-label="Estado de cuenta de ${esc(d.apellido)}"><span class="material-icons">description</span></a>
        </td>
      </tr>`).join("");
  }

  tbody.addEventListener("click", e => {
    const accion = e.target.closest("[data-accion]");
    if (accion) {
      if (accion.dataset.accion === "reintentar") cargar();
      if (accion.dataset.accion === "limpiar") limpiar();
      return;
    }
    if (e.target.closest(".icon-btn")) return;
    const fila = e.target.closest("tr[data-alumno]");
    if (fila) window.location.href = `/cobros/cobros/?alumno=${fila.dataset.alumno}`;
  });

  function aplicar() { pager.irA(1); cargar(); }
  function limpiar() {
    filtros.search = filtros.carrera = filtros.solo_vencidas = filtros.incluir_historica = "";
    $("incluirHistorica").checked = false;
    $("buscador").value = "";
    $("filtroCarrera").value = "";
    $("soloVencidas").checked = false;
    aplicar();
  }
  $("btnLimpiar").addEventListener("click", limpiar);

  let timer;
  $("buscador").addEventListener("input", e => {
    clearTimeout(timer);
    timer = setTimeout(() => { filtros.search = e.target.value.trim(); aplicar(); }, 350);
  });
  $("filtroCarrera").addEventListener("change", e => { filtros.carrera = e.target.value; aplicar(); });
  $("soloVencidas").addEventListener("change", e => { filtros.solo_vencidas = e.target.checked ? "1" : ""; aplicar(); });
  $("incluirHistorica").addEventListener("change", e => { filtros.incluir_historica = e.target.checked ? "1" : ""; aplicar(); });

  $("btnExportar").addEventListener("click", async () => {
    const liberar = botonOcupado($("btnExportar"), "Generando…");
    try {
      const p = construirParams();
      p.set("formato", "csv");
      const resp = await authFetch(`${API}/ctacte/deudores/?${p}`);
      if (!resp || !resp.ok) { showAlert("No se pudo generar el archivo.", "error"); return; }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await resp.blob());
      a.download = `deudores_${hoyISO()}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(a.href);
    } finally {
      liberar();
    }
  });

  // Mensajería es otra sección: el botón solo se muestra a quien la tiene
  const permisos = JSON.parse(localStorage.getItem("sigeco_permisos") || "[]");
  if (!permisos.includes("mensajes")) $("btnAvisar").classList.add("oculto");

  (async () => {
    const resp = await authFetch(`${API}/api/carreras/`);
    if (!resp || !resp.ok) return;
    const sel = $("filtroCarrera");
    (await resp.json()).forEach(c => {
      const baja = c.id_estado && c.id_estado !== 1;
      sel.add(new Option(c.descripcion + (baja ? " (dada de baja)" : ""), c.id_carrera));
    });
  })();

  cargar();
});
