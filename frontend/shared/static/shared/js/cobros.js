// --- "Nuevo Cobro" — buscador/switcher, stats de hoy, últimos cobros, tabs de
// año, selección consecutiva de cuotas y modal de registrar pago. Rediseño
// 2026-08-31 (ver sigeco.md, análisis módulo Cobros) — la lógica de negocio
// (orden consecutivo, cálculo de importes contra valores vigentes, concepto
// especial de inscripción) es la misma que ya estaba probada en producción,
// solo se retargeteó a la estructura visual nueva.
(function () {
  const metaApi = document.querySelector('meta[name="api-base"]');
  const API_BASE =
    (window.API_BASE && String(window.API_BASE).trim()) ||
    (metaApi ? metaApi.content.trim() : "") ||
    "http://127.0.0.1:8000";

  const CONCEPTO_CUOTA_ID = 1;
  const CONCEPTO_INSCRIPCION_ID = 4; // valores_concepto: 1=Importe cuota, 4=Inscripcion (2 es "Recargo" — bug real corregido acá)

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
    let ultimoPagadoGlobal = null;
    let ultimaDataMeses = null;
    let anioActivo = null;

    const alumnoSwitcher   = document.getElementById("alumnoSwitcher");
    const alumnoDropdown   = document.getElementById("alumnoDropdown");
    const buscadorAlumno   = document.getElementById("buscadorAlumno");
    const alumnoResultados = document.getElementById("alumnoResultados");
    const alumnoAvatar     = document.getElementById("alumnoAvatar");
    const alumnoNombre     = document.getElementById("alumnoNombre");
    const alumnoCarrera    = document.getElementById("alumnoCarrera");
    const btnCerrarAlumno  = document.getElementById("btnCerrarAlumno");
    const carreraChipsWrap = document.getElementById("carreraChips");
    const vistaInicio      = document.getElementById("vistaInicio");
    const vistaAlumno      = document.getElementById("vistaAlumno");
    const toolbar          = document.getElementById("toolbar");
    const cardHeaderTitulo = document.getElementById("cardHeaderTitulo");
    const btnSeleccionarAdeudadas = document.getElementById("btnSeleccionarAdeudadas");
    const yearTabsWrap      = document.getElementById("yearTabs");
    const pendienteBadge    = document.getElementById("pendienteBadge");
    const cuotasRows        = document.getElementById("cuotasRows");
    const btnPagar          = document.getElementById("btnPagar");
    const btnImprimir       = document.getElementById("btnImprimir");
    const btnEliminar       = document.getElementById("btnEliminar");
    const modalPago         = document.getElementById("modalPago");
    const cobroForm         = document.getElementById("cobroForm");
    const metodoSelect      = document.getElementById("metodoPago");
    const campoTransferencia = document.getElementById("campoTransferencia");
    const campoCheque        = document.getElementById("campoCheque");
    const importeTotalInput  = document.getElementById("importeTotal");
    const formError          = document.getElementById("formError");

    // ===========================
    // AVATAR / CHIPS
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
      return "$" + Number(n || 0).toLocaleString("es-AR", { minimumFractionDigits: 0 });
    }
    function aclararColor(hex, factor) {
      hex = (hex || "1E3A8A").replace("#", "");
      const r = Math.min(255, parseInt(hex.substring(0, 2), 16) + factor);
      const g = Math.min(255, parseInt(hex.substring(2, 4), 16) + factor);
      const b = Math.min(255, parseInt(hex.substring(4, 6), 16) + factor);
      return `rgb(${r},${g},${b})`;
    }

    // ===========================
    // STATS DE HOY
    // ===========================
    async function cargarStatsHoy() {
      const resp = await authFetch(`${API_BASE}/ctacte/resumen-hoy/`);
      if (!resp || !resp.ok) return;
      const data = await resp.json();
      document.getElementById("statCantidadHoy").textContent = data.cobros_hoy;
      document.getElementById("statRecaudadoHoy").textContent = fmtARS(data.recaudado_hoy);
      document.getElementById("statDeudores").textContent = data.deudores;
    }

    // ===========================
    // ÚLTIMOS COBROS (vista inicio)
    // ===========================
    async function cargarUltimosCobros() {
      const wrap = document.getElementById("ultimosCobros");
      const resp = await authFetch(`${API_BASE}/ctacte/pagos/?limit=8`);
      if (!resp || !resp.ok) {
        wrap.innerHTML = `<div class="cobro2-ultimos-empty">No se pudieron cargar los últimos cobros.</div>`;
        return;
      }
      const pagos = await resp.json();
      if (!Array.isArray(pagos) || !pagos.length) {
        wrap.innerHTML = `<div class="cobro2-ultimos-empty">Todavía no hay cobros registrados.</div>`;
        return;
      }
      wrap.innerHTML = pagos.map(p => {
        const carreraNombre = (p.detalles && p.detalles[0] && p.detalles[0].carrera_nombre) || "";
        const fecha = p.fecha_pago ? new Date(p.fecha_pago).toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit", year: "numeric" }) : "";
        return `
          <button type="button" class="cobro2-ultimo-item" data-alumno="${p.id_alumno || ""}">
            <div class="cobro2-switcher-avatar" style="width:34px;height:34px;font-size:0.7rem;background:${avatarColor(p.alumno_nombre || "")};color:#fff;">${getInitials("", p.alumno_nombre)}</div>
            <div class="cobro2-ultimo-info">
              <p class="nombre">${p.alumno_nombre || "—"}</p>
              <p class="carrera">${carreraNombre}</p>
            </div>
            <span class="cobro2-chip metodo-${metodoClase(p.metodo)}">${p.metodo || "—"}</span>
            <span class="cobro2-ultimo-importe">${fmtARS(p.importe_total)}</span>
            <span class="cobro2-ultimo-fecha">${fecha}</span>
          </button>
        `;
      }).join("");
      wrap.querySelectorAll(".cobro2-ultimo-item").forEach(btn => {
        btn.addEventListener("click", async () => {
          const id = btn.dataset.alumno;
          if (!id) return;
          const r = await authFetch(`${API_BASE}/api/alumnos/${id}/`);
          if (!r || !r.ok) return;
          const alumno = await r.json();
          await seleccionarAlumno(alumno);
        });
      });
    }

    // Acceso rápido a deudores: todavía no hay un filtro dedicado en el
    // buscador de alumnos — se deja el chip como entrada al buscador con un
    // aviso, en vez de simular un filtro que no existe realmente.
    document.getElementById("chipDeudores").addEventListener("click", () => {
      abrirDropdown();
      showAlert("Buscá el alumno por nombre, apellido o DNI — el filtro directo por deudores todavía no está implementado en este buscador.", "warning");
    });

    // ===========================
    // SWITCHER DE ALUMNO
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

    async function buscarAlumnos(q) {
      const resp = await authFetch(`${API_BASE}/api/alumnos/?search=${encodeURIComponent(q)}&estado=1`);
      if (!resp) return;
      const data = await resp.json();
      const alumnos = Array.isArray(data) ? data : (data.results || []);
      if (!alumnos.length) {
        alumnoResultados.innerHTML = `<div class="cobro2-dropdown-resultado" style="cursor:default;color:var(--text-muted);">Sin resultados</div>`;
        return;
      }
      alumnoResultados.innerHTML = alumnos.map(a => `
        <button type="button" class="cobro2-dropdown-resultado" data-id="${a.id_alumno}">
          <div class="nombre">${a.apellido}, ${a.nombre}</div>
          <div class="carrera">${a.carrera_nombre || ""}</div>
        </button>
      `).join("");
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

      alumnoSwitcher.classList.remove("sin-seleccion");
      alumnoAvatar.textContent = getInitials(alumno.nombre, alumno.apellido);
      alumnoNombre.textContent = `${alumno.apellido}, ${alumno.nombre}`;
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
        cuotasRows.innerHTML = `<p style="color:var(--text-muted); padding:12px;">El alumno no tiene carreras activas.</p>`;
        yearTabsWrap.innerHTML = "";
        pendienteBadge.textContent = "";
        return;
      }

      if (carreras.length > 1) {
        renderCarreraChips(carreras);
        carreraChipsWrap.classList.remove("oculto");
        carreraSeleccionadaId = carreras[0].id_carrera;
      } else {
        carreraChipsWrap.classList.add("oculto");
        carreraChipsWrap.innerHTML = "";
        carreraSeleccionadaId = carreras[0].id_carrera;
      }

      await cargarMesesPendientes();
    }

    function renderCarreraChips(carreras) {
      carreraChipsWrap.innerHTML = carreras.map(c => `
        <button type="button" class="cobro2-carrera-chip" data-id="${c.id_carrera}">
          <span class="dot" style="background:${c.color || '#1E3A8A'};"></span>
          ${c.descripcion}
        </button>
      `).join("");
      marcarCarreraActiva();
      carreraChipsWrap.querySelectorAll(".cobro2-carrera-chip").forEach(chip => {
        chip.addEventListener("click", async () => {
          carreraSeleccionadaId = parseInt(chip.dataset.id, 10);
          marcarCarreraActiva();
          await cargarMesesPendientes();
        });
      });
    }
    function marcarCarreraActiva() {
      carreraChipsWrap.querySelectorAll(".cobro2-carrera-chip").forEach(chip => {
        chip.classList.toggle("active", parseInt(chip.dataset.id, 10) === carreraSeleccionadaId);
      });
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
    // CARGAR MESES PENDIENTES + RENDER (tabs de año + filas)
    // ===========================
    async function cargarMesesPendientes() {
      cuotasRows.innerHTML = `<div style="padding:20px; color:var(--text-muted);">Cargando cuotas…</div>`;
      const resp = await authFetch(`${API_BASE}/ctacte/pendientes/?alumno=${alumnoSeleccionado.id_alumno}`);
      if (!resp) return;
      const data = await resp.json();
      ultimaDataMeses = data;
      ultimoPagadoGlobal = data.ultimo_pagado;

      const aniosConDatos = Object.keys(data.meses)
        .filter(anio => (data.meses[anio] || []).some(m =>
          m.carrera === carreraSeleccionadaId && !(m.id_mes == 1 && parseInt(anio) !== data.anio_ingreso)
        ))
        .sort((a, b) => b - a);

      if (!aniosConDatos.length) {
        yearTabsWrap.innerHTML = "";
        cuotasRows.innerHTML = `<p style="color:var(--text-muted); padding:12px;">Sin cuotas generadas para esta carrera.</p>`;
        pendienteBadge.textContent = "";
        return;
      }

      yearTabsWrap.innerHTML = aniosConDatos.map(a => `<button type="button" class="cobro2-year-tab" data-year="${a}">${a}</button>`).join("");
      yearTabsWrap.querySelectorAll(".cobro2-year-tab").forEach(btn => {
        btn.addEventListener("click", () => activarAnio(btn.dataset.year));
      });

      cuotasRows.innerHTML = aniosConDatos.map(anio => renderYearGroup(anio, data)).join("");

      // Toggle colapso por año: escuchar clicks (delegado, ya que las filas se generan por año)
      document.querySelectorAll(".cobro2-row").forEach(row => {
        row.addEventListener("click", (e) => {
          if (e.target.tagName === "INPUT") return;
          onClickRow(row);
        });
      });

      recalcularBloqueos();
      updateToolbarButtons();

      const anioPreferido = anioActivo && aniosConDatos.includes(anioActivo) ? anioActivo : aniosConDatos[0];
      activarAnio(anioPreferido);
    }

    function renderYearGroup(anio, data) {
      const meses = (data.meses[anio] || [])
        .filter(m => m.carrera === carreraSeleccionadaId)
        .filter(m => !(m.id_mes == 1 && parseInt(anio) !== data.anio_ingreso));

      // Diciembre primero, Enero último — igual criterio visual que el resto del rediseño.
      const rows = meses.slice().reverse();

      const blocks = [];
      rows.forEach((m, idx) => {
        const prev = rows[idx - 1];
        const cont = m.id_pago && prev && prev.id_pago === m.id_pago;
        if (cont) blocks[blocks.length - 1].push(m);
        else blocks.push([m]);
      });

      const bloques = blocks.map(block => `
        <div class="cobro2-block">
          ${block.map(m => renderRow(m, anio)).join("")}
        </div>
      `).join("");

      return `<div class="cobro2-year-group oculto" data-year-group="${anio}">${bloques}</div>`;
    }

    function renderRow(m, anio) {
      const paid = m.estado === "pagada";
      const chip = paid
        ? `<span class="cobro2-chip metodo-${metodoClase(m.metodo)}">${m.metodo || "—"}</span>`
        : `<span class="cobro2-chip metodo-pendiente">Pendiente</span>`;
      const detalle = paid && m.fecha_pago ? `<p class="detalle">${m.fecha_pago}</p>` : "";
      return `
        <div class="cobro2-row" data-anio="${anio}" data-id_mes="${m.id_mes}" data-paid="${paid}" data-pago="${m.id_pago || ""}">
          <input type="checkbox" class="cuota-check" ${paid ? "checked disabled" : ""}>
          <div class="cobro2-row-mes">
            <p class="nombre">${m.descripcion}</p>
            ${detalle}
          </div>
          ${chip}
          <span class="cobro2-row-importe">${fmtARS(m.importe)}</span>
        </div>
      `;
    }

    function activarAnio(anio) {
      anioActivo = anio;
      yearTabsWrap.querySelectorAll(".cobro2-year-tab").forEach(b => b.classList.toggle("active", b.dataset.year === anio));
      cuotasRows.querySelectorAll(".cobro2-year-group").forEach(g => g.classList.toggle("oculto", g.dataset.yearGroup !== anio));
      actualizarBadgePendientes(anio);
    }

    function actualizarBadgePendientes(anio) {
      const rows = Array.from(document.querySelectorAll(`.cobro2-row[data-anio="${anio}"]`));
      const pendientes = rows.filter(r => r.dataset.paid === "false");
      if (!pendientes.length) {
        pendienteBadge.textContent = "Al día";
        pendienteBadge.className = "cobro2-badge al-dia";
      } else {
        const total = pendientes.reduce((s, r) => s + (parseFloat(r.querySelector(".cobro2-row-importe").textContent.replace(/[^\d.,-]/g, "").replace(",", "")) || 0), 0);
        pendienteBadge.textContent = `${pendientes.length} cuota${pendientes.length > 1 ? "s" : ""} pendiente${pendientes.length > 1 ? "s" : ""}`;
        pendienteBadge.className = "cobro2-badge pendiente";
      }
    }

    // ===========================
    // BLOQUEO DE MESES (orden estrictamente consecutivo — regla real)
    // ===========================
    function recalcularBloqueos() {
      document.querySelectorAll(".cobro2-row").forEach(r => r.classList.remove("bloqueado"));

      const todosPendientes = Array.from(document.querySelectorAll(".cobro2-row[data-paid='false']"))
        .map(r => parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes))
        .sort((a, b) => a - b);

      if (!todosPendientes.length) return;

      const seleccionados = document.querySelectorAll(".cobro2-row.seleccionada");

      if (seleccionados.length === 0) {
        if (!ultimoPagadoGlobal) {
          const primero = todosPendientes[0];
          document.querySelectorAll(".cobro2-row[data-paid='false']").forEach(r => {
            const val = parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes);
            if (val !== primero) r.classList.add("bloqueado");
          });
          return;
        }
        const { anio, mes } = ultimoPagadoGlobal;
        let sigAnio, sigMes;
        if (mes === 1)       { sigAnio = anio;     sigMes = 2; }
        else if (mes === 11) { sigAnio = anio + 1; sigMes = 2; }
        else                 { sigAnio = anio;     sigMes = mes + 1; }
        const sigVal = sigAnio * 100 + sigMes;
        const habilitado = todosPendientes.includes(sigVal) ? sigVal : todosPendientes[0];
        document.querySelectorAll(".cobro2-row[data-paid='false']").forEach(r => {
          const val = parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes);
          if (val !== habilitado) r.classList.add("bloqueado");
        });
        return;
      }

      const valores = Array.from(seleccionados)
        .map(r => parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes))
        .sort((a, b) => b - a);
      const anioUlt = Math.floor(valores[0] / 100);
      const mesUlt  = valores[0] % 100;

      let sigAnio, sigMes;
      if (mesUlt === 1)       { sigAnio = anioUlt;     sigMes = 2; }
      else if (mesUlt === 11) { sigAnio = anioUlt + 1; sigMes = 2; }
      else                    { sigAnio = anioUlt;     sigMes = mesUlt + 1; }
      const sigVal = sigAnio * 100 + sigMes;

      const pendientesNoSel = Array.from(document.querySelectorAll(".cobro2-row[data-paid='false']:not(.seleccionada)"))
        .map(r => parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes))
        .sort((a, b) => a - b);

      const habilitado = pendientesNoSel.includes(sigVal) ? sigVal : (pendientesNoSel[0] || null);

      document.querySelectorAll(".cobro2-row[data-paid='false']:not(.seleccionada)").forEach(r => {
        const val = parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes);
        if (val !== habilitado) r.classList.add("bloqueado");
      });
    }

    function seleccionConsecutivaValida() {
      const seleccionados = Array.from(document.querySelectorAll(".cobro2-row.seleccionada"));
      if (seleccionados.length <= 1) return true;

      const valores = seleccionados.map(r => parseInt(r.dataset.anio) * 100 + parseInt(r.dataset.id_mes)).sort((a, b) => a - b);
      for (let i = 1; i < valores.length; i++) {
        const anioAnt = Math.floor(valores[i - 1] / 100), mesAnt = valores[i - 1] % 100;
        const anioAct = Math.floor(valores[i] / 100), mesAct = valores[i] % 100;
        let expAnio, expMes;
        if (mesAnt === 1) { expAnio = anioAnt; expMes = 2; }
        else if (mesAnt === 11) { expAnio = anioAnt + 1; expMes = 2; }
        else { expAnio = anioAnt; expMes = mesAnt + 1; }
        if (anioAct !== expAnio || mesAct !== expMes) return false;
      }
      return true;
    }

    // ===========================
    // CLICK EN FILA
    // ===========================
    function onClickRow(row) {
      const paid = row.dataset.paid === "true";

      if (row.classList.contains("bloqueado")) {
        row.classList.add("cobro2-vibrar");
        setTimeout(() => row.classList.remove("cobro2-vibrar"), 300);
        showAlert("Los meses se pagan en orden consecutivo.", "warning");
        return;
      }

      if (!paid) {
        document.querySelectorAll(".cobro2-row.seleccionada-pago").forEach(r => r.classList.remove("seleccionada-pago"));
        pagoSeleccionado = null;
        updateToolbarButtons();

        row.classList.toggle("seleccionada");
        const check = row.querySelector(".cuota-check");
        if (check) check.checked = row.classList.contains("seleccionada");

        if (!seleccionConsecutivaValida()) {
          row.classList.toggle("seleccionada");
          if (check) check.checked = row.classList.contains("seleccionada");
          row.classList.add("cobro2-vibrar");
          setTimeout(() => row.classList.remove("cobro2-vibrar"), 300);
          showAlert("Solo podés seleccionar meses consecutivos.", "warning");
          return;
        }

        refreshBlocks();
        recalcularBloqueos();
        actualizarImporteAuto();
        updateToolbarButtons();
        return;
      }

      // Fila pagada: seleccionar/deseleccionar todo el grupo del mismo pago.
      document.querySelectorAll(".cobro2-row.seleccionada").forEach(r => {
        r.classList.remove("seleccionada");
        const cb = r.querySelector(".cuota-check");
        if (cb) cb.checked = false;
      });
      refreshBlocks();
      recalcularBloqueos();
      actualizarImporteAuto();

      const pagoId = row.dataset.pago;
      if (!pagoId) return;

      const yaSeleccionado = row.classList.contains("seleccionada-pago");
      document.querySelectorAll(".cobro2-row.seleccionada-pago").forEach(r => r.classList.remove("seleccionada-pago"));

      if (!yaSeleccionado) {
        document.querySelectorAll(`.cobro2-row[data-pago="${pagoId}"]`).forEach(r => r.classList.add("seleccionada-pago"));
        pagoSeleccionado = pagoId;
      } else {
        pagoSeleccionado = null;
      }
      refreshBlocks();
      updateToolbarButtons();
    }

    function refreshBlocks() {
      document.querySelectorAll(".cobro2-block").forEach(block => {
        const activa = block.querySelector(".cobro2-row.seleccionada, .cobro2-row.seleccionada-pago");
        block.classList.toggle("seleccionado", !!activa);
      });
    }

    function updateToolbarButtons() {
      const hayPendienteSel = document.querySelector(".cobro2-row.seleccionada[data-paid='false']");
      const hayPagoSel = !!pagoSeleccionado;
      btnPagar.classList.toggle("activo", !!hayPendienteSel);
      btnImprimir.classList.toggle("activo", hayPagoSel);
      btnEliminar.classList.toggle("activo", hayPagoSel);
    }

    // ===========================
    // SELECCIONAR ADEUDADAS (selecciona toda la racha de deuda paga-ble)
    // ===========================
    btnSeleccionarAdeudadas.addEventListener("click", () => {
      let avanzo = true;
      while (avanzo) {
        avanzo = false;
        recalcularBloqueos();
        document.querySelectorAll(".cobro2-row[data-paid='false']:not(.bloqueado):not(.seleccionada)").forEach(row => {
          row.classList.add("seleccionada");
          const cb = row.querySelector(".cuota-check");
          if (cb) cb.checked = true;
          avanzo = true;
        });
      }
      refreshBlocks();
      recalcularBloqueos();
      actualizarImporteAuto();
      updateToolbarButtons();
    });

    // ===========================
    // SUMAR IMPORTES (valores vigentes)
    // ===========================
    async function actualizarImporteAuto() {
      const seleccionados = document.querySelectorAll(".cobro2-row.seleccionada");
      if (!seleccionados.length) { importeTotalInput.value = ""; return; }

      let total = 0;
      for (const r of seleccionados) {
        const anio = parseInt(r.dataset.anio);
        const idMes = parseInt(r.dataset.id_mes);
        const concepto = idMes === 1 ? CONCEPTO_INSCRIPCION_ID : CONCEPTO_CUOTA_ID;
        const mesRef = idMes >= 3 ? idMes : 1;
        const fechaRef = `${anio}-${String(mesRef).padStart(2, "0")}-01`;

        const resp = await authFetch(`${API_BASE}/api/valores/vigente/?carrera=${carreraSeleccionadaId}&concepto=${concepto}&fecha=${fechaRef}`);
        if (!resp || !resp.ok) continue;
        const data = await resp.json();
        total += parseFloat(data.importe) || 0;
      }
      importeTotalInput.value = total.toFixed(2);
    }

    // ===========================
    // MÉTODO DE PAGO (campos condicionales por descripción, no por ID)
    // ===========================
    metodoSelect.addEventListener("change", () => {
      const opt = metodoSelect.selectedOptions[0];
      const desc = (opt && opt.dataset.desc) || "";
      campoTransferencia.classList.toggle("oculto", !desc.includes("transferencia"));
      campoCheque.classList.toggle("oculto", !desc.includes("cheque"));
    });

    // ===========================
    // MODAL: registrar pago
    // ===========================
    btnPagar.addEventListener("click", () => {
      if (!btnPagar.classList.contains("activo")) return;
      formError.style.display = "none";
      cobroForm.reset();
      importeTotalInput.value = document.querySelector(".cobro2-row.seleccionada[data-paid='false']") ? importeTotalInput.value : "";
      actualizarImporteAuto();
      modalPago.style.display = "flex";
    });
    window.cerrarModalPago = function () { modalPago.style.display = "none"; };
    modalPago.addEventListener("click", (e) => { if (e.target === modalPago) modalPago.style.display = "none"; });

    // ===========================
    // IMPRIMIR / ELIMINAR
    // ===========================
    btnImprimir.addEventListener("click", () => {
      if (!pagoSeleccionado) return;
      window.open(`/cobros/comprobante/${pagoSeleccionado}/`, "_blank");
    });

    btnEliminar.addEventListener("click", async () => {
      if (!pagoSeleccionado) return;
      const ok = await showConfirm("¿Eliminar el pago completo? Las cuotas vuelven a quedar pendientes.", "Eliminar pago");
      if (!ok) return;

      const resp = await authFetch(`${API_BASE}/ctacte/pagos/${pagoSeleccionado}/`, {
        method: "DELETE",
        headers: { "X-CSRFToken": csrftoken },
      });
      if (resp && resp.ok) {
        pagoSeleccionado = null;
        showAlert("Pago eliminado correctamente.");
        await cargarMesesPendientes();
        cargarStatsHoy();
      } else {
        showAlert("No se pudo eliminar el pago.", "error");
      }
    });

    // ===========================
    // REGISTRAR PAGO
    // ===========================
    cobroForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      formError.style.display = "none";

      const mesesMarcados = document.querySelectorAll(".cobro2-row.seleccionada[data-paid='false']");
      if (!mesesMarcados.length) { showAlert("Seleccioná al menos un mes.", "warning"); return; }
      if (!metodoSelect.value) { showAlert("Seleccioná un método de pago.", "warning"); return; }
      if (!carreraSeleccionadaId) { showAlert("Seleccioná una carrera primero.", "warning"); return; }

      const meses = [];
      for (const r of mesesMarcados) {
        const idMes = parseInt(r.dataset.id_mes);
        const anio = parseInt(r.dataset.anio);
        const concepto = idMes === 1 ? CONCEPTO_INSCRIPCION_ID : CONCEPTO_CUOTA_ID;
        const mesRef = idMes >= 3 ? idMes : 1;
        const fechaRef = `${anio}-${String(mesRef).padStart(2, "0")}-01`;

        let importeMes = 0;
        try {
          const resp = await authFetch(`${API_BASE}/api/valores/vigente/?carrera=${carreraSeleccionadaId}&concepto=${concepto}&fecha=${fechaRef}`);
          if (resp && resp.ok) importeMes = parseFloat((await resp.json()).importe) || 0;
        } catch (_) {}

        meses.push({ carrera: carreraSeleccionadaId, mes: idMes, anio, concepto, importe: importeMes });
      }

      const importeTotal = meses.reduce((acc, m) => acc + m.importe, 0);
      if (importeTotal <= 0) {
        showAlert("No se pudo calcular el importe. Verificá los valores configurados.", "warning");
        return;
      }

      const btnGuardar = document.getElementById("btnGuardarPago");
      btnGuardar.disabled = true;

      try {
        const resp = await authFetch(`${API_BASE}/ctacte/registrar-pago/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
          body: JSON.stringify({
            id_alumno: alumnoSeleccionado.id_alumno,
            id_metodo_pago: parseInt(metodoSelect.value),
            meses,
            importe_total: importeTotal,
          }),
        });
        if (!resp) return;
        const data = await resp.json();

        if (!resp.ok || data.error) {
          formError.textContent = data.error || "No se pudo registrar el pago.";
          formError.style.display = "block";
          return;
        }

        showAlert("Pago registrado correctamente.", "success");
        cerrarModalPago();
        await cargarMesesPendientes();
        cargarStatsHoy();

        if (data.id_pago) window.open(`/cobros/comprobante/${data.id_pago}/`, "_blank");
      } catch (err) {
        console.error("Error registrando pago:", err);
        formError.textContent = "Error al guardar el pago.";
        formError.style.display = "block";
      } finally {
        btnGuardar.disabled = false;
      }
    });

    // ===========================
    // PRESELECCIÓN POR URL (?alumno=&carrera=) — usado por "Ir a cobros" desde Alumnos
    // ===========================
    const params = new URLSearchParams(window.location.search);
    const alumnoIdUrl = params.get("alumno");
    const carreraIdUrl = params.get("carrera");

    async function init() {
      cargarStatsHoy();
      if (alumnoIdUrl) {
        const resp = await authFetch(`${API_BASE}/api/alumnos/${alumnoIdUrl}/`);
        if (resp && resp.ok) {
          const alumno = await resp.json();
          await seleccionarAlumno(alumno);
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
