// --- "Nuevo Cobro" — buscador/switcher, stats de hoy, últimos cobros,
// deudores, tabs de año, selección de cuotas en orden y modales de pago y
// anulación.
//
// Desde 2026-09-29 (ver sigeco.md, tanda Cobros + Carreras) toda la regla de
// cobro vive en el backend (ctacte/services.py): qué cuotas se pueden pagar,
// cuánto valen, recargos y reparto de pagos parciales. Este archivo solo
// muestra, arma la selección y pide la cotización (/ctacte/cotizar-pago/)
// antes de registrar. Antes los importes los decidía el navegador.
(function () {
  const metaApi = document.querySelector('meta[name="api-base"]');
  const API_BASE =
    (window.API_BASE && String(window.API_BASE).trim()) ||
    (metaApi ? metaApi.content.trim() : "") ||
    "http://127.0.0.1:8000";

  function getCookie(name) {
    const v = document.cookie.split('; ').find(row => row.startsWith(name + '='));
    return v ? decodeURIComponent(v.split('=')[1]) : null;
  }
  const csrftoken = getCookie('csrftoken');

  if (!getToken()) { logout(); return; }

  document.addEventListener("DOMContentLoaded", () => {

    let alumnoSeleccionado = null;
    let carreraSeleccionadaId = null;
    let pagoSeleccionado = null;
    let ultimaDataMeses = null;
    let anioActivo = null;

    const $ = id => document.getElementById(id);
    const alumnoSwitcher   = $("alumnoSwitcher");
    const alumnoDropdown   = $("alumnoDropdown");
    const buscadorAlumno   = $("buscadorAlumno");
    const alumnoResultados = $("alumnoResultados");
    const alumnoAvatar     = $("alumnoAvatar");
    const alumnoNombre     = $("alumnoNombre");
    const alumnoCarrera    = $("alumnoCarrera");
    const btnCerrarAlumno  = $("btnCerrarAlumno");
    const carreraChipsWrap = $("carreraChips");
    const vistaInicio      = $("vistaInicio");
    const vistaAlumno      = $("vistaAlumno");
    const toolbar          = $("toolbar");
    const cardHeaderTitulo = $("cardHeaderTitulo");
    const btnSeleccionarAdeudadas = $("btnSeleccionarAdeudadas");
    const yearTabsWrap     = $("yearTabs");
    const pendienteBadge   = $("pendienteBadge");
    const cuotasRows       = $("cuotasRows");
    const btnPagar         = $("btnPagar");
    const btnImprimir      = $("btnImprimir");
    const btnAnular        = $("btnAnular");
    const modalPago        = $("modalPago");
    const cobroForm        = $("cobroForm");
    const metodoSelect     = $("metodoPago");
    const fechaPagoInput   = $("fechaPago");
    const campoNro         = $("campoNroComprobante");
    const labelNro         = $("labelNroComprobante");
    const nroInput         = $("nroComprobante");
    const recargoCheck     = $("recargo");
    const recargoHelper    = $("recargoHelper");
    const importeInput     = $("importeTotal");
    const importeHelper    = $("importeHelper");
    const campoObservacion = $("campoObservacion");
    const observacionInput = $("observacion");
    const formError        = $("formError");
    const detalleBody      = $("detallePagoBody");
    const detalleTotal     = $("detallePagoTotal");
    const modalAnular      = $("modalAnular");

    // ===========================
    // UTILIDADES
    // ===========================
    const AVATAR_COLORS = [
      "#4f46e5","#0891b2","#059669","#d97706","#dc2626",
      "#7c3aed","#db2777","#0284c7","#16a34a","#ca8a04"
    ];
    function avatarColor(name) {
      let h = 0;
      for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) & 0xffff;
      return AVATAR_COLORS[h % AVATAR_COLORS.length];
    }
    function getInitials(nombre, apellido) {
      const n = (nombre || "").trim(), a = (apellido || "").trim();
      return ((a[0] || "") + (n[0] || "")).toUpperCase() || "?";
    }
    function metodoClase(desc) {
      const d = (desc || "").toLowerCase();
      if (d.includes("efectivo")) return "efectivo";
      if (d.includes("transferencia")) return "transferencia";
      if (d.includes("cheque")) return "cheque";
      return "otro";
    }
    function fmtARS(n) {
      return "$" + Number(n || 0).toLocaleString("es-AR", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
    }
    function esc(t) {
      const d = document.createElement("div");
      d.textContent = t ?? "";
      return d.innerHTML;
    }
    function hoyISO() {
      const d = new Date();
      d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
      return d.toISOString().slice(0, 10);
    }
    async function leerJSON(resp) {
      try { return await resp.json(); } catch { return {}; }
    }

    // ===========================
    // STATS DE HOY
    // ===========================
    async function cargarStatsHoy() {
      const resp = await authFetch(`${API_BASE}/ctacte/resumen-hoy/`);
      if (!resp || !resp.ok) return;
      const data = await resp.json();
      $("statCantidadHoy").textContent = data.cobros_hoy;
      $("statRecaudadoHoy").textContent = fmtARS(data.recaudado_hoy);
      $("statDeudores").textContent = data.deudores;
    }

    // ===========================
    // ÚLTIMOS COBROS (vista inicio)
    // ===========================
    async function cargarUltimosCobros() {
      const wrap = $("ultimosCobros");
      const resp = await authFetch(`${API_BASE}/ctacte/pagos/?limit=8`);
      if (!resp || !resp.ok) {
        wrap.innerHTML = `<div class="cobro2-ultimos-empty">No se pudieron cargar los últimos cobros.</div>`;
        return;
      }
      const pagos = (await resp.json()).resultados || [];
      if (!pagos.length) {
        wrap.innerHTML = `<div class="cobro2-ultimos-empty">Todavía no hay cobros registrados.</div>`;
        return;
      }
      wrap.innerHTML = pagos.map(p => {
        const carreraNombre = (p.detalles && p.detalles[0] && p.detalles[0].carrera_nombre) || "";
        const fecha = p.fecha_pago ? new Date(p.fecha_pago).toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit", year: "numeric" }) : "";
        return `
          <button type="button" class="cobro2-ultimo-item" data-alumno="${p.id_alumno || ""}">
            <div class="cobro2-switcher-avatar" style="width:34px;height:34px;font-size:0.7rem;background:${avatarColor(p.alumno_nombre || "")};color:#fff;">${esc(getInitials("", p.alumno_nombre))}</div>
            <div class="cobro2-ultimo-info">
              <p class="nombre">${esc(p.alumno_nombre || "—")}</p>
              <p class="carrera">${esc(carreraNombre)}</p>
            </div>
            <span class="cobro2-chip metodo-${metodoClase(p.metodo)}">${esc(p.metodo || "—")}</span>
            <span class="cobro2-ultimo-importe">${fmtARS(p.importe_total)}</span>
            <span class="cobro2-ultimo-fecha">${fecha}</span>
          </button>`;
      }).join("");
      wrap.querySelectorAll(".cobro2-ultimo-item").forEach(btn => {
        btn.addEventListener("click", () => abrirAlumnoPorId(btn.dataset.alumno));
      });
    }

    async function abrirAlumnoPorId(id) {
      if (!id) return;
      const r = await authFetch(`${API_BASE}/api/alumnos/${id}/`);
      if (!r || !r.ok) return;
      await seleccionarAlumno(await r.json());
    }

    // ===========================
    // DEUDORES (acceso "N alumnos con cuotas pendientes")
    // ===========================
    const panelUltimos  = $("panelUltimos");
    const panelDeudores = $("panelDeudores");
    const listaDeudores = $("listaDeudores");
    const buscadorDeudores = $("buscadorDeudores");
    let filtroDeudores = "";

    const pagerDeudores = crearPaginador($("paginadorDeudores"), {
      porPagina: 10, etiqueta: "alumnos", claveStorage: "deudores", embebido: true,
      onChange: () => cargarDeudores(),
    });

    async function cargarDeudores() {
      listaDeudores.innerHTML = `<div class="cobro2-ultimos-loading">Cargando…</div>`;
      const url = new URL(`${API_BASE}/ctacte/deudores/`);
      url.searchParams.set("limit", pagerDeudores.porPagina);
      url.searchParams.set("offset", pagerDeudores.offset);
      if (filtroDeudores) url.searchParams.set("search", filtroDeudores);
      const resp = await authFetch(url.toString());
      if (!resp || !resp.ok) {
        listaDeudores.innerHTML = `<div class="cobro2-ultimos-empty">No se pudo cargar la lista de deudores.</div>`;
        return;
      }
      const data = await resp.json();
      pagerDeudores.setTotal(data.total || 0);
      const filas = data.resultados || [];
      if (!filas.length) {
        listaDeudores.innerHTML = `<div class="cobro2-ultimos-empty">No hay alumnos con deuda${filtroDeudores ? " para ese filtro" : ""}.</div>`;
        return;
      }
      listaDeudores.innerHTML = filas.map(d => {
        const nombre = `${d.apellido}, ${d.nombre}`;
        return `
          <button type="button" class="cobro2-ultimo-item" data-alumno="${d.id_alumno}">
            <div class="cobro2-switcher-avatar" style="width:34px;height:34px;font-size:0.7rem;background:${avatarColor(nombre)};color:#fff;">${esc(getInitials(d.nombre, d.apellido))}</div>
            <div class="cobro2-ultimo-info">
              <p class="nombre">${esc(nombre)}</p>
              <p class="carrera">DNI ${esc(d.dni || "—")} · ${d.cuotas} cuota${d.cuotas === 1 ? "" : "s"} adeudada${d.cuotas === 1 ? "" : "s"}</p>
            </div>
            <span></span>
            <span class="cobro2-ultimo-importe deuda">${fmtARS(d.deuda)}</span>
            <span class="material-icons cobro2-ultimo-fecha">chevron_right</span>
          </button>`;
      }).join("");
      listaDeudores.querySelectorAll(".cobro2-ultimo-item").forEach(btn => {
        btn.addEventListener("click", () => abrirAlumnoPorId(btn.dataset.alumno));
      });
    }

    function mostrarDeudores() {
      if (alumnoSeleccionado) btnCerrarAlumno.click();
      panelUltimos.classList.add("oculto");
      panelDeudores.classList.remove("oculto");
      pagerDeudores.irA(1);
      cargarDeudores();
    }
    $("chipDeudores").addEventListener("click", mostrarDeudores);
    $("btnVolverUltimos").addEventListener("click", () => {
      panelDeudores.classList.add("oculto");
      panelUltimos.classList.remove("oculto");
    });
    let timerDeudores;
    buscadorDeudores.addEventListener("input", () => {
      clearTimeout(timerDeudores);
      timerDeudores = setTimeout(() => {
        filtroDeudores = buscadorDeudores.value.trim();
        pagerDeudores.irA(1);
        cargarDeudores();
      }, 300);
    });

    // ===========================
    // SWITCHER DE ALUMNO (busca en TODOS los alumnos, no solo activos:
    // a un dado de baja o egresado también se le cobra la deuda)
    // ===========================
    function abrirDropdown() {
      alumnoDropdown.style.display = "block";
      buscadorAlumno.value = "";
      alumnoResultados.innerHTML = "";
      buscadorAlumno.focus();
    }
    function cerrarDropdown() { alumnoDropdown.style.display = "none"; }

    alumnoSwitcher.addEventListener("click", () => {
      if (alumnoDropdown.style.display === "block") cerrarDropdown();
      else abrirDropdown();
    });
    document.addEventListener("click", (e) => {
      if (!alumnoSwitcher.contains(e.target) && !alumnoDropdown.contains(e.target)) cerrarDropdown();
    });

    let searchTimer;
    buscadorAlumno.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const q = buscadorAlumno.value.trim();
      if (q.length < 2) { alumnoResultados.innerHTML = ""; return; }
      searchTimer = setTimeout(() => buscarAlumnos(q), 250);
    });

    function estadoGeneral(alumno) {
      const carreras = alumno.carreras || [];
      if (!carreras.length) return alumno.estado_nombre || "";
      return carreras.some(c => c.activa) ? "Activo" : (carreras[0].estado || "");
    }

    async function buscarAlumnos(q) {
      const resp = await authFetch(`${API_BASE}/api/alumnos/?search=${encodeURIComponent(q)}&estado=all`);
      if (!resp) return;
      const data = await resp.json();
      const alumnos = (Array.isArray(data) ? data : (data.results || [])).slice(0, 30);
      if (!alumnos.length) {
        alumnoResultados.innerHTML = `<div class="cobro2-dropdown-resultado" style="cursor:default;color:var(--text-muted);">Sin resultados</div>`;
        return;
      }
      alumnoResultados.innerHTML = alumnos.map(a => {
        const estado = estadoGeneral(a);
        const etiqueta = estado && estado.toLowerCase() !== "activo"
          ? `<span class="cobro2-estado-alumno">${esc(estado)}</span>` : "";
        return `
          <button type="button" class="cobro2-dropdown-resultado" data-id="${a.id_alumno}">
            <div class="nombre">${esc(`${a.apellido}, ${a.nombre}`)} ${etiqueta}</div>
            <div class="carrera">${esc(a.carrera_nombre || "")}</div>
          </button>`;
      }).join("");
      alumnoResultados.querySelectorAll(".cobro2-dropdown-resultado[data-id]").forEach(btn => {
        btn.addEventListener("mousedown", (e) => {
          e.preventDefault();
          const alumno = alumnos.find(a => String(a.id_alumno) === btn.dataset.id);
          if (alumno) seleccionarAlumno(alumno);
        });
      });
    }

    async function seleccionarAlumno(alumno) {
      alumnoSeleccionado = alumno;
      pagoSeleccionado = null;
      cerrarDropdown();

      const estado = estadoGeneral(alumno);
      alumnoSwitcher.classList.remove("sin-seleccion");
      alumnoAvatar.textContent = getInitials(alumno.nombre, alumno.apellido);
      alumnoNombre.innerHTML = `${esc(`${alumno.apellido}, ${alumno.nombre}`)}${
        estado && estado.toLowerCase() !== "activo" ? ` <span class="cobro2-estado-alumno">${esc(estado)}</span>` : ""}`;
      alumnoCarrera.textContent = (alumno.carreras && alumno.carreras[0] && alumno.carreras[0].descripcion) || "";

      vistaInicio.classList.add("oculto");
      vistaAlumno.classList.remove("oculto");
      toolbar.classList.remove("oculto");
      btnSeleccionarAdeudadas.classList.remove("oculto");
      btnCerrarAlumno.classList.remove("oculto");
      cardHeaderTitulo.textContent = "CUOTAS";

      const carreras = alumno.carreras || [];
      if (!carreras.length) {
        carreraChipsWrap.classList.add("oculto");
        cuotasRows.innerHTML = `<p style="color:var(--text-muted); padding:12px;">El alumno no tiene carreras.</p>`;
        yearTabsWrap.innerHTML = "";
        pendienteBadge.textContent = "";
        return;
      }

      // Carrera inicial: la primera activa (si no hay, la primera)
      carreraSeleccionadaId = (carreras.find(c => c.activa) || carreras[0]).id_carrera;
      marcarCarreraActiva();
      if (carreras.length > 1) {
        renderCarreraChips(carreras);
        carreraChipsWrap.classList.remove("oculto");
      } else {
        carreraChipsWrap.classList.add("oculto");
        carreraChipsWrap.innerHTML = "";
      }

      await cargarMesesPendientes();
    }

    function renderCarreraChips(carreras) {
      carreraChipsWrap.innerHTML = carreras.map(c => `
        <button type="button" class="cobro2-carrera-chip" data-id="${c.id_carrera}">
          <span class="dot" style="background:${esc(c.color || "#1E3A8A")};"></span>
          ${esc(c.descripcion)}
          ${c.activa ? "" : `<span class="cobro2-carrera-chip-estado">${esc(c.estado || "")}</span>`}
        </button>`).join("");
      marcarCarreraActiva();
      carreraChipsWrap.querySelectorAll(".cobro2-carrera-chip").forEach(chip => {
        chip.addEventListener("click", async () => {
          carreraSeleccionadaId = parseInt(chip.dataset.id, 10);
          pagoSeleccionado = null;
          marcarCarreraActiva();
          await cargarMesesPendientes();
        });
      });
    }
    function marcarCarreraActiva() {
      carreraChipsWrap.querySelectorAll(".cobro2-carrera-chip").forEach(chip => {
        chip.classList.toggle("active", parseInt(chip.dataset.id, 10) === carreraSeleccionadaId);
      });
      // Debajo del nombre: la carrera que se está viendo (no siempre la primera)
      const actual = (alumnoSeleccionado?.carreras || []).find(c => c.id_carrera === carreraSeleccionadaId);
      if (actual) alumnoCarrera.textContent = actual.descripcion;
    }

    btnCerrarAlumno.addEventListener("click", () => {
      alumnoSeleccionado = null;
      carreraSeleccionadaId = null;
      pagoSeleccionado = null;
      ultimaDataMeses = null;

      alumnoSwitcher.classList.add("sin-seleccion");
      alumnoAvatar.innerHTML = '<span class="material-icons" style="font-size:20px;">search</span>';
      alumnoNombre.textContent = "Buscar alumno...";
      alumnoCarrera.textContent = "Nombre, apellido o documento";

      vistaAlumno.classList.add("oculto");
      vistaInicio.classList.remove("oculto");
      toolbar.classList.add("oculto");
      btnSeleccionarAdeudadas.classList.add("oculto");
      btnCerrarAlumno.classList.add("oculto");
      carreraChipsWrap.classList.add("oculto");
      cardHeaderTitulo.textContent = "BUSCAR ALUMNO";

      cargarUltimosCobros();
      cargarStatsHoy();
    });

    // ===========================
    // CUENTA CORRIENTE: tabs de año + filas
    // ===========================
    function cuotasDeCarrera(anio) {
      return ((ultimaDataMeses && ultimaDataMeses.meses[anio]) || [])
        .filter(m => m.carrera === carreraSeleccionadaId);
    }

    async function cargarMesesPendientes() {
      cuotasRows.innerHTML = `<div style="padding:20px; color:var(--text-muted);">Cargando cuotas…</div>`;
      const resp = await authFetch(`${API_BASE}/ctacte/pendientes/?alumno=${alumnoSeleccionado.id_alumno}`);
      if (!resp) return;
      ultimaDataMeses = await resp.json();

      const anios = Object.keys(ultimaDataMeses.meses || {})
        .filter(anio => cuotasDeCarrera(anio).length)
        .sort((a, b) => b - a);

      if (!anios.length) {
        yearTabsWrap.innerHTML = "";
        cuotasRows.innerHTML = `<p style="color:var(--text-muted); padding:12px;">Sin cuotas generadas para esta carrera.</p>`;
        pendienteBadge.textContent = "";
        pendienteBadge.className = "cobro2-badge";
        updateToolbarButtons();
        return;
      }

      yearTabsWrap.innerHTML = anios.map(a => `<button type="button" class="cobro2-year-tab" data-year="${a}">${a}</button>`).join("");
      yearTabsWrap.querySelectorAll(".cobro2-year-tab").forEach(btn => {
        btn.addEventListener("click", () => activarAnio(btn.dataset.year));
      });

      cuotasRows.innerHTML = anios.map(renderYearGroup).join("");

      cuotasRows.querySelectorAll(".cobro2-row").forEach(row => {
        row.addEventListener("click", (e) => {
          if (e.target.closest(".cobro2-row-pago-link")) return;
          onClickRow(row);
        });
      });
      cuotasRows.querySelectorAll(".cobro2-row-pago-link").forEach(link => {
        link.addEventListener("click", (e) => {
          e.stopPropagation();
          seleccionarPago(link.dataset.pago);
        });
      });

      marcarAnioConDeuda();
      recalcularBloqueos();
      updateToolbarButtons();

      const anioPreferido = anioActivo && anios.includes(anioActivo) ? anioActivo : anios[0];
      activarAnio(anioPreferido);
    }

    function renderYearGroup(anio) {
      // Más nueva arriba (Diciembre primero, Inscripción al final)
      const rows = cuotasDeCarrera(anio).slice().sort((a, b) => b.orden - a.orden);

      // Filas pagadas en un mismo pago se agrupan en una tarjeta
      const blocks = [];
      rows.forEach((m, idx) => {
        const prev = rows[idx - 1];
        const cont = m.pagado && m.id_pago && prev && prev.pagado && prev.id_pago === m.id_pago;
        if (cont) blocks[blocks.length - 1].push(m);
        else blocks.push([m]);
      });

      const bloques = blocks.map(block => `
        <div class="cobro2-block">${block.map(m => renderRow(m, anio)).join("")}</div>
      `).join("");
      return `<div class="cobro2-year-group oculto" data-year-group="${anio}">${bloques}</div>`;
    }

    function renderRow(m, anio) {
      const estado = m.estado;                 // pagada | pendiente | vencida | parcial
      const paid = m.pagado;
      let chip;
      if (paid) chip = `<span class="cobro2-chip metodo-${metodoClase(m.metodo)}">${esc(m.metodo || "—")}</span>`;
      else if (estado === "parcial") chip = `<span class="cobro2-chip estado-parcial">Parcial</span>`;
      else if (estado === "vencida") chip = `<span class="cobro2-chip metodo-pendiente">Vencida</span>`;
      else chip = `<span class="cobro2-chip estado-pendiente">Pendiente</span>`;

      let detalle = "";
      if (paid && m.fecha_pago) detalle = `<p class="detalle">${esc(m.fecha_pago)}</p>`;
      // Cuota pagada en varias partes (parcial + saldo): un enlace por pago,
      // así cualquiera de ellos se puede imprimir o anular (la fila en sí
      // solo selecciona el último).
      if (paid && m.pagos && m.pagos.length > 1) {
        detalle = `<p class="detalle">Pagada en ${m.pagos.length} pagos: ${m.pagos.map(p =>
          `<button type="button" class="cobro2-row-pago-link" data-pago="${p.id_pago}" title="${esc(p.metodo || "")} ${fmtARS(p.importe)}">${esc(p.fecha_pago || "")} (${fmtARS(p.importe)})</button>`
        ).join(" · ")}</p>`;
      }
      if (estado === "parcial" && m.pagos && m.pagos.length) {
        detalle = `<p class="detalle">Pagado ${fmtARS(m.importe_pagado)} de ${fmtARS(m.importe)} ·
          <button type="button" class="cobro2-row-pago-link" data-pago="${m.id_pago}">ver pago</button></p>`;
      }

      const importe = paid ? m.importe : m.saldo;
      return `
        <div class="cobro2-row" data-anio="${anio}" data-id_mes="${m.id_mes}" data-orden="${m.orden}"
             data-paid="${paid}" data-pago="${paid ? (m.id_pago || "") : ""}">
          <input type="checkbox" class="cuota-check" ${paid ? "checked disabled" : ""} tabindex="-1">
          <div class="cobro2-row-mes">
            <p class="nombre">${esc(m.descripcion)}</p>
            ${detalle}
          </div>
          ${chip}
          <span class="cobro2-row-importe">${fmtARS(importe)}${estado === "parcial" ? '<span class="cobro2-row-saldo-label">saldo</span>' : ""}</span>
        </div>`;
    }

    function activarAnio(anio) {
      anioActivo = anio;
      yearTabsWrap.querySelectorAll(".cobro2-year-tab").forEach(b => b.classList.toggle("active", b.dataset.year === anio));
      cuotasRows.querySelectorAll(".cobro2-year-group").forEach(g => g.classList.toggle("oculto", g.dataset.yearGroup !== anio));
      actualizarBadgePendientes(anio);
    }

    function marcarAnioConDeuda() {
      yearTabsWrap.querySelectorAll(".cobro2-year-tab").forEach(b => {
        const deuda = cuotasDeCarrera(b.dataset.year).some(m => !m.pagado);
        b.classList.toggle("con-deuda", deuda);
      });
    }

    function actualizarBadgePendientes(anio) {
      const pendientes = cuotasDeCarrera(anio).filter(m => !m.pagado);
      if (!pendientes.length) {
        pendienteBadge.textContent = "Al día";
        pendienteBadge.className = "cobro2-badge al-dia";
      } else {
        const total = pendientes.reduce((s, m) => s + (m.saldo || 0), 0);
        pendienteBadge.textContent = `${pendientes.length} cuota${pendientes.length > 1 ? "s" : ""} adeudada${pendientes.length > 1 ? "s" : ""} · ${fmtARS(total)}`;
        pendienteBadge.className = "cobro2-badge pendiente";
      }
    }

    // ===========================
    // ORDEN DE COBRO: se paga de la cuota adeudada más vieja a la más nueva
    // (incluido el saldo de una parcial). La selección tiene que ser siempre
    // las N más viejas — el backend lo vuelve a validar.
    // ===========================
    const claveFila = r => parseInt(r.dataset.anio, 10) * 100 + parseInt(r.dataset.orden, 10);

    function filasAdeudadas() {
      return Array.from(cuotasRows.querySelectorAll(".cobro2-row[data-paid='false']"))
        .sort((a, b) => claveFila(a) - claveFila(b));
    }

    function recalcularBloqueos() {
      const adeudadas = filasAdeudadas();
      const nSel = adeudadas.filter(r => r.classList.contains("seleccionada")).length;
      adeudadas.forEach((r, i) => {
        // Se puede tocar: la siguiente a la selección, o la última seleccionada (para sacarla)
        const tocable = i === nSel || (nSel > 0 && i === nSel - 1);
        r.classList.toggle("bloqueado", !tocable && !r.classList.contains("seleccionada"));
      });
    }

    function marcarSeleccion(row, valor) {
      row.classList.toggle("seleccionada", valor);
      const cb = row.querySelector(".cuota-check");
      if (cb) cb.checked = valor;
    }

    function limpiarSeleccionPago() {
      cuotasRows.querySelectorAll(".cobro2-row.seleccionada-pago").forEach(r => r.classList.remove("seleccionada-pago"));
      pagoSeleccionado = null;
    }

    function onClickRow(row) {
      const paid = row.dataset.paid === "true";

      if (paid) {
        // Fila pagada: seleccionar/deseleccionar el pago completo
        const pagoId = row.dataset.pago;
        if (!pagoId) return;
        if (pagoSeleccionado === pagoId) limpiarSeleccionPago();
        else seleccionarPago(pagoId);
        refreshBlocks();
        updateToolbarButtons();
        return;
      }

      const adeudadas = filasAdeudadas();
      const idx = adeudadas.indexOf(row);
      const nSel = adeudadas.filter(r => r.classList.contains("seleccionada")).length;

      if (row.classList.contains("seleccionada")) {
        if (idx !== nSel - 1) {
          vibrar(row, "Para sacar una cuota, empezá por la más nueva seleccionada.");
          return;
        }
        marcarSeleccion(row, false);
      } else {
        if (idx !== nSel) {
          vibrar(row, "Las cuotas se pagan en orden: primero la más vieja adeudada.");
          return;
        }
        limpiarSeleccionPago();
        marcarSeleccion(row, true);
      }
      refreshBlocks();
      recalcularBloqueos();
      updateToolbarButtons();
    }

    function vibrar(row, msg) {
      row.classList.add("cobro2-vibrar");
      setTimeout(() => row.classList.remove("cobro2-vibrar"), 300);
      showAlert(msg, "warning");
    }

    function seleccionarPago(pagoId) {
      // Elegir un pago deselecciona las cuotas a pagar (son acciones distintas)
      filasAdeudadas().forEach(r => marcarSeleccion(r, false));
      limpiarSeleccionPago();
      pagoSeleccionado = String(pagoId);
      cuotasRows.querySelectorAll(`.cobro2-row[data-pago="${pagoSeleccionado}"]`).forEach(r => r.classList.add("seleccionada-pago"));
      // Un pago parcial no tiene fila "pagada": resaltar la fila de la cuota
      cuotasRows.querySelectorAll(`.cobro2-row-pago-link[data-pago="${pagoSeleccionado}"]`).forEach(l => l.closest(".cobro2-row").classList.add("seleccionada-pago"));
      recalcularBloqueos();
      refreshBlocks();
      updateToolbarButtons();
    }

    function refreshBlocks() {
      cuotasRows.querySelectorAll(".cobro2-block").forEach(block => {
        const activa = block.querySelector(".cobro2-row.seleccionada, .cobro2-row.seleccionada-pago");
        block.classList.toggle("seleccionado", !!activa);
      });
    }

    function cuotasSeleccionadas() {
      return filasAdeudadas()
        .filter(r => r.classList.contains("seleccionada"))
        .map(r => ({ mes: parseInt(r.dataset.id_mes, 10), anio: parseInt(r.dataset.anio, 10) }));
    }

    function updateToolbarButtons() {
      const hayCuotas = cuotasSeleccionadas().length > 0;
      btnPagar.classList.toggle("activo", hayCuotas);
      btnImprimir.classList.toggle("activo", !!pagoSeleccionado);
      btnAnular.classList.toggle("activo", !!pagoSeleccionado);
    }

    btnSeleccionarAdeudadas.addEventListener("click", () => {
      limpiarSeleccionPago();
      filasAdeudadas().forEach(r => marcarSeleccion(r, true));
      refreshBlocks();
      recalcularBloqueos();
      updateToolbarButtons();
    });

    // ===========================
    // MODAL: registrar pago
    // ===========================
    let cotizacionActual = null;

    function mostrarError(el, msg) {
      el.textContent = msg;
      el.style.display = msg ? "block" : "none";
    }

    async function cotizar() {
      detalleBody.innerHTML = `<tr><td colspan="3" class="cobro2-detalle-cargando">Calculando…</td></tr>`;
      const resp = await authFetch(`${API_BASE}/ctacte/cotizar-pago/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
        body: JSON.stringify({
          id_alumno: alumnoSeleccionado.id_alumno,
          id_carrera: carreraSeleccionadaId,
          cuotas: cuotasSeleccionadas(),
          recargo: recargoCheck.checked,
        }),
      });
      if (!resp) return null;
      const data = await leerJSON(resp);
      if (!resp.ok) {
        cotizacionActual = null;
        detalleBody.innerHTML = `<tr><td colspan="3" class="cobro2-detalle-cargando">—</td></tr>`;
        detalleTotal.textContent = "—";
        mostrarError(formError, data.error || "No se pudo calcular el importe.");
        return null;
      }
      cotizacionActual = data;
      detalleBody.innerHTML = data.items.map(i => `
        <tr>
          <td>${esc(i.descripcion)} ${i.anio}${i.ya_pagado > 0 ? ' <span class="cobro2-detalle-nota">(saldo)</span>' : ""}${i.atrasada ? ' <span class="cobro2-detalle-nota atrasada">atrasada</span>' : ""}</td>
          <td class="num">${fmtARS(i.saldo)}</td>
          <td class="num">${i.recargo > 0 ? fmtARS(i.recargo) : "—"}</td>
        </tr>`).join("");
      detalleTotal.textContent = fmtARS(data.total);

      // Recargo: solo si la carrera tiene uno configurado y hay cuotas atrasadas
      const sinRecargo = !(data.recargo_vigente > 0);
      recargoCheck.disabled = sinRecargo || !data.hay_atrasadas;
      if (recargoCheck.disabled) recargoCheck.checked = false;
      recargoHelper.textContent = sinRecargo
        ? "La carrera no tiene recargo configurado (se carga en Carreras → Editar)."
        : !data.hay_atrasadas
          ? "Ninguna de las cuotas seleccionadas está atrasada."
          : `Suma ${fmtARS(data.recargo_vigente)} por cada cuota atrasada.`;

      importeInput.max = data.total;
      importeInput.value = data.total.toFixed(2);
      actualizarAvisoParcial();
      return data;
    }

    function actualizarAvisoParcial() {
      if (!cotizacionActual) return;
      const importe = parseFloat(importeInput.value) || 0;
      const total = cotizacionActual.total;
      const esParcial = importe > 0 && importe < total - 0.004;
      campoObservacion.classList.toggle("oculto", !esParcial);
      if (!esParcial) {
        importeHelper.textContent = "Si cobrás menos del total, las cuotas se cubren de la más vieja a la más nueva y la última queda con saldo.";
        importeHelper.classList.remove("aviso");
        return;
      }
      // Simular el reparto (mismo criterio que el backend) para avisar el resultado
      let disponible = importe - cotizacionActual.total_recargos;
      if (disponible < 0) {
        importeHelper.textContent = "El importe no alcanza a cubrir los recargos.";
        importeHelper.classList.add("aviso");
        return;
      }
      const completas = [], afuera = [];
      let parcial = null;
      cotizacionActual.items.forEach(i => {
        if (disponible <= 0) { afuera.push(i); return; }
        const aplicado = Math.min(i.saldo, disponible);
        disponible -= aplicado;
        if (aplicado < i.saldo) parcial = { ...i, aplicado };
        else completas.push(i);
      });
      const partes = [];
      if (completas.length) partes.push(`${completas.length} cuota${completas.length > 1 ? "s" : ""} completa${completas.length > 1 ? "s" : ""}`);
      if (parcial) partes.push(`${parcial.descripcion} ${parcial.anio} queda con saldo ${fmtARS(parcial.saldo - parcial.aplicado)}`);
      if (afuera.length) partes.push(`${afuera.length} no entra${afuera.length > 1 ? "n" : ""} en este pago`);
      importeHelper.textContent = `Pago parcial: ${partes.join(" · ")}.`;
      importeHelper.classList.add("aviso");
    }

    function actualizarCampoNro() {
      const desc = (metodoSelect.selectedOptions[0] && metodoSelect.selectedOptions[0].dataset.desc) || "";
      const esCheque = desc.includes("cheque");
      const pideNro = esCheque || desc.includes("transferencia");
      campoNro.classList.toggle("oculto", !pideNro);
      labelNro.textContent = esCheque ? "N.º de cheque" : "N.º de comprobante";
      nroInput.placeholder = esCheque ? "Ej: 00045678" : "Ej: 000123456";
    }

    metodoSelect.addEventListener("change", actualizarCampoNro);
    recargoCheck.addEventListener("change", cotizar);
    importeInput.addEventListener("input", actualizarAvisoParcial);

    btnPagar.addEventListener("click", async () => {
      if (!btnPagar.classList.contains("activo")) return;
      cobroForm.reset();
      mostrarError(formError, "");
      fechaPagoInput.max = hoyISO();
      fechaPagoInput.value = hoyISO();
      actualizarCampoNro();
      campoObservacion.classList.add("oculto");
      modalPago.style.display = "flex";
      await cotizar();
    });
    window.cerrarModalPago = function () { modalPago.style.display = "none"; };
    modalPago.addEventListener("click", (e) => { if (e.target === modalPago) cerrarModalPago(); });

    cobroForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      mostrarError(formError, "");

      if (!metodoSelect.value) { mostrarError(formError, "Seleccioná un método de pago."); return; }
      if (!cotizacionActual) { mostrarError(formError, "No se pudo calcular el importe."); return; }
      const importe = parseFloat(importeInput.value);
      if (!(importe > 0)) { mostrarError(formError, "Ingresá un importe mayor a $0."); return; }
      if (importe > cotizacionActual.total + 0.004) { mostrarError(formError, `El importe no puede superar el total (${fmtARS(cotizacionActual.total)}).`); return; }
      if (fechaPagoInput.value && fechaPagoInput.value > hoyISO()) { mostrarError(formError, "La fecha de pago no puede ser futura."); return; }

      const btnGuardar = $("btnGuardarPago");
      btnGuardar.disabled = true;
      try {
        const resp = await authFetch(`${API_BASE}/ctacte/registrar-pago/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
          body: JSON.stringify({
            id_alumno: alumnoSeleccionado.id_alumno,
            id_carrera: carreraSeleccionadaId,
            id_metodo_pago: parseInt(metodoSelect.value, 10),
            cuotas: cuotasSeleccionadas(),
            recargo: recargoCheck.checked,
            importe,
            fecha_pago: fechaPagoInput.value || null,
            nro_comprobante: campoNro.classList.contains("oculto") ? null : nroInput.value.trim(),
            observacion: observacionInput.value.trim() || null,
          }),
        });
        if (!resp) return;
        const data = await leerJSON(resp);
        if (!resp.ok) {
          mostrarError(formError, data.error || "No se pudo registrar el pago.");
          return;
        }

        showAlert(data.parcial ? "Pago parcial registrado. La cuota quedó con saldo pendiente." : "Pago registrado correctamente.", "success");
        cerrarModalPago();
        await cargarMesesPendientes();
        cargarStatsHoy();
        if (data.id_pago) window.open(`/cobros/comprobante/${data.id_pago}/`, "_blank");
      } catch (err) {
        console.error("Error registrando pago:", err);
        mostrarError(formError, "Error de conexión al guardar el pago.");
      } finally {
        btnGuardar.disabled = false;
      }
    });

    // ===========================
    // IMPRIMIR / ANULAR
    // ===========================
    btnImprimir.addEventListener("click", () => {
      if (!pagoSeleccionado) return;
      window.open(`/cobros/comprobante/${pagoSeleccionado}/`, "_blank");
    });

    btnAnular.addEventListener("click", async () => {
      if (!pagoSeleccionado) return;
      mostrarError($("anularError"), "");
      $("motivoAnulacion").value = "";
      $("anularResumen").textContent = `Pago #${pagoSeleccionado}…`;
      modalAnular.style.display = "flex";
      $("motivoAnulacion").focus();
      const resp = await authFetch(`${API_BASE}/ctacte/pagos/${pagoSeleccionado}/`);
      if (resp && resp.ok) {
        const p = await resp.json();
        const cuotas = (p.detalles || []).map(d => `${d.mes_nombre} ${d.anio_pago}${d.concepto_nombre === "Recargo" ? " (recargo)" : ""}`).join(", ");
        $("anularResumen").textContent = `Pago #${p.id_pago} por ${fmtARS(p.importe_total)} (${p.metodo}) — ${cuotas}.`;
      }
    });
    window.cerrarModalAnular = function () { modalAnular.style.display = "none"; };
    modalAnular.addEventListener("click", (e) => { if (e.target === modalAnular) cerrarModalAnular(); });

    $("btnConfirmarAnular").addEventListener("click", async () => {
      const motivo = $("motivoAnulacion").value.trim();
      if (motivo.length < 3) { mostrarError($("anularError"), "Indicá el motivo de la anulación."); return; }
      const btn = $("btnConfirmarAnular");
      btn.disabled = true;
      try {
        const resp = await authFetch(`${API_BASE}/ctacte/pagos/${pagoSeleccionado}/anular/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
          body: JSON.stringify({ motivo }),
        });
        if (!resp) return;
        const data = await leerJSON(resp);
        if (!resp.ok) { mostrarError($("anularError"), data.error || "No se pudo anular el pago."); return; }
        cerrarModalAnular();
        pagoSeleccionado = null;
        showAlert("Pago anulado. Las cuotas volvieron a quedar adeudadas.", "success");
        await cargarMesesPendientes();
        cargarStatsHoy();
      } finally {
        btn.disabled = false;
      }
    });

    // ===========================
    // PRESELECCIÓN POR URL (?alumno=&carrera=) — "Ir a cobros" desde Alumnos
    // ===========================
    const params = new URLSearchParams(window.location.search);
    const alumnoIdUrl = params.get("alumno");
    const carreraIdUrl = params.get("carrera");

    async function init() {
      cargarStatsHoy();
      if (alumnoIdUrl) {
        const resp = await authFetch(`${API_BASE}/api/alumnos/${alumnoIdUrl}/`);
        if (resp && resp.ok) {
          await seleccionarAlumno(await resp.json());
          if (carreraIdUrl) {
            const chip = carreraChipsWrap.querySelector(`.cobro2-carrera-chip[data-id="${carreraIdUrl}"]`);
            if (chip) chip.click();
          }
          return;
        }
      }
      cargarUltimosCobros();
    }
    init();
  });
})();
