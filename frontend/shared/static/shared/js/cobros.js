// "Nuevo cobro": buscador de alumno, indicadores del día, últimos cobros,
// cuenta del alumno por año, selección de cuotas en orden y modales de pago
// y anulación.
//
// Toda la regla de cobro vive en el servidor (ctacte/services.py): qué
// cuotas se pueden pagar, cuánto valen, recargos y reparto de pagos
// parciales. Este archivo solo muestra, arma la selección y pide la
// cotización (/ctacte/cotizar-pago/) antes de registrar.
(function () {
  const API_BASE =
    window.API_BASE;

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
    const esc = escHtml;
    const bloqueBuscar     = $("bloqueBuscar");
    const bloqueAlumno     = $("bloqueAlumno");
    const buscadorAlumno   = $("buscadorAlumno");
    const alumnoResultados = $("alumnoResultados");
    const alumnoNombre     = $("alumnoNombre");
    const alumnoDatos      = $("alumnoDatos");
    const btnCerrarAlumno  = $("btnCerrarAlumno");
    const btnEstadoCuenta  = $("btnEstadoCuenta");
    const carreraTabs      = $("carreraTabs");
    const vistaInicio      = $("vistaInicio");
    const vistaAlumno      = $("vistaAlumno");
    const yearTabsWrap     = $("yearTabs");
    const resumenDeuda     = $("resumenDeuda");
    const cuotasRows       = $("cuotasRows");
    const btnPagar         = $("btnPagar");
    const btnPagarTexto    = $("btnPagarTexto");
    const btnImprimir      = $("btnImprimir");
    const btnEnviar        = $("btnEnviar");
    const btnAnular        = $("btnAnular");
    const menuEnviar       = $("menuEnviar");
    const modalPago        = $("modalPago");
    const cobroForm        = $("cobroForm");
    const metodoSelect     = $("metodoPago");
    const fechaPagoInput   = $("fechaPago");
    const fechaHelper      = $("fechaHelper");
    const campoNro         = $("campoNroComprobante");
    const labelNro         = $("labelNroComprobante");
    const nroInput         = $("nroComprobante");
    const nroHelper        = $("nroHelper");
    const recargoCheck     = $("recargo");
    const recargoEstado    = $("recargoEstado");
    const recargoHelper    = $("recargoHelper");
    const usarSaldoCheck   = $("usarSaldo");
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
    const AYUDA_IMPORTE = "Si cobrás menos del total, las cuotas se cubren de la más vieja a la más nueva y la última queda con saldo. Si cobrás de más, la diferencia queda a favor del alumno.";

    async function leerJSON(resp) {
      try { return await resp.json(); } catch { return {}; }
    }
    function plural(n, uno, varios) { return `${n} ${n === 1 ? uno : varios}`; }
    function recibo(n) { return n ? String(n).padStart(8, "0") : ""; }

    // "1.500,50" / "1500,5" / "1500.50" → 1500.5
    function leerImporte(texto) {
      let t = String(texto || "").replace(/[$\s]/g, "");
      if (!t) return NaN;
      if (t.includes(",")) t = t.replace(/\./g, "").replace(",", ".");
      else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");
      return /^\d+(\.\d+)?$/.test(t) ? Math.round(parseFloat(t) * 100) / 100 : NaN;
    }
    function escribirImporte(n) {
      return Number(n || 0).toLocaleString("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function mostrarError(el, msg) {
      el.textContent = msg || "";
      el.hidden = !msg;
    }
    function abrirModal(modal) { modal.style.display = "flex"; }
    function cerrarModal(modal) { modal.style.display = "none"; }
    document.querySelectorAll("[data-cerrar]").forEach(btn => {
      btn.addEventListener("click", () => cerrarModal($(btn.dataset.cerrar)));
    });
    [modalPago, modalAnular].forEach(modal => {
      modal.addEventListener("mousedown", e => { if (e.target === modal) cerrarModal(modal); });
    });
    document.addEventListener("keydown", e => {
      if (e.key !== "Escape") return;
      if (!$("confirmModal").classList.contains("hidden")) return;    // lo maneja showConfirm
      [modalAnular, modalPago].forEach(m => { if (m.style.display === "flex") cerrarModal(m); });
      cerrarResultados();
      menuEnviar.classList.add("hidden");
    });

    // ===========================
    // INDICADORES DEL DÍA
    // ===========================
    async function cargarStatsHoy() {
      const resp = await authFetch(`${API_BASE}/ctacte/resumen-hoy/`);
      if (!resp || !resp.ok) return;
      const data = await resp.json();
      $("statCantidadHoy").textContent = data.cobros_hoy;
      $("statRecaudadoHoy").textContent = fmtImporte(data.recaudado_hoy);
      $("statDeudoresVencidos").textContent = data.deudores_vencidos;
      $("statDeudoresAlDia").textContent = data.deudores_al_dia;
    }

    // ===========================
    // ÚLTIMOS COBROS (sin alumno elegido)
    // ===========================
    async function cargarUltimosCobros() {
      const wrap = $("ultimosCobros");
      wrap.innerHTML = `<tr><td colspan="5">${stateBox("cargando", "Cargando…", "Trayendo los últimos cobros.")}</td></tr>`;
      const resp = await authFetch(`${API_BASE}/ctacte/pagos/?limit=8`);
      if (!resp || !resp.ok) {
        wrap.innerHTML = `<tr><td colspan="5">${stateBox("error", "No se pudieron cargar los últimos cobros", "Revisá la conexión con el servidor.", { accion: "reintentar-ultimos", texto: "Reintentar" })}</td></tr>`;
        return;
      }
      const pagos = (await resp.json()).resultados || [];
      if (!pagos.length) {
        wrap.innerHTML = `<tr><td colspan="5">${stateBox("vacio", "Todavía no hay cobros", "Cuando registres el primero va a aparecer acá.")}</td></tr>`;
        return;
      }
      wrap.innerHTML = pagos.map(p => `
        <tr class="fila-enlace" data-alumno="${p.id_alumno || ""}" tabindex="0">
          <td>${fmtFecha(p.fecha_pago)}</td>
          <td>${esc(p.alumno_nombre || "—")}${p.nro_recibo ? `<span class="dato-secundario">Recibo ${recibo(p.nro_recibo)}</span>` : ""}</td>
          <td>${esc(p.carrera_nombre || "—")}</td>
          <td>${esc(metodoTexto(p.metodo))}</td>
          <td class="num">${fmtImporte(p.importe_total)}</td>
        </tr>`).join("");
    }
    // Los pagos anteriores al sistema no tienen método cargado
    function metodoTexto(desc) {
      return !desc || /no especificado/i.test(desc) ? "—" : desc;
    }
    $("ultimosCobros").addEventListener("click", e => {
      if (e.target.closest("[data-accion='reintentar-ultimos']")) { cargarUltimosCobros(); return; }
      const fila = e.target.closest("tr[data-alumno]");
      if (fila) abrirAlumnoPorId(fila.dataset.alumno);
    });
    $("ultimosCobros").addEventListener("keydown", e => {
      const fila = e.target.closest("tr[data-alumno]");
      if (fila && e.key === "Enter") { e.preventDefault(); abrirAlumnoPorId(fila.dataset.alumno); }
    });

    async function abrirAlumnoPorId(id) {
      if (!id) return;
      const r = await authFetch(`${API_BASE}/api/alumnos/${id}/`);
      if (!r || !r.ok) { showAlert("No se pudo abrir el alumno.", "error"); return; }
      await seleccionarAlumno(await r.json());
    }

    // ===========================
    // BUSCADOR DE ALUMNO (busca en TODOS los alumnos, no solo activos:
    // a un dado de baja o egresado también se le cobra la deuda)
    // ===========================
    let alumnosEncontrados = [];
    function cerrarResultados() { alumnoResultados.classList.add("oculto"); }

    let searchTimer;
    buscadorAlumno.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const q = buscadorAlumno.value.trim();
      if (q.length < 2) { cerrarResultados(); return; }
      searchTimer = setTimeout(() => buscarAlumnos(q), 250);
    });
    buscadorAlumno.addEventListener("keydown", e => {
      if (e.key === "Enter" && alumnosEncontrados.length === 1 && !alumnoResultados.classList.contains("oculto")) {
        e.preventDefault();
        seleccionarAlumno(alumnosEncontrados[0]);
      }
    });
    document.addEventListener("click", e => {
      if (!e.target.closest(".cobros-buscar-campo")) cerrarResultados();
    });

    function estadoGeneral(alumno) {
      const carreras = alumno.carreras || [];
      if (!carreras.length) return alumno.estado_nombre || "";
      return carreras.some(c => c.activa) ? "Activo" : (carreras[0].estado || "");
    }
    function chipEstadoAlumno(estado) {
      if (!estado || estado.toLowerCase() === "activo") return "";
      return ` <span class="chip chip-neutro">${esc(estado)}</span>`;
    }

    async function buscarAlumnos(q) {
      const resp = await authFetch(`${API_BASE}/api/alumnos/?search=${encodeURIComponent(q)}&estado=all`);
      if (!resp) return;
      alumnoResultados.classList.remove("oculto");
      if (!resp.ok) {
        alumnoResultados.innerHTML = `<div class="no-results">No se pudo buscar. Probá de nuevo.</div>`;
        return;
      }
      const data = await resp.json();
      alumnosEncontrados = (Array.isArray(data) ? data : (data.results || [])).slice(0, 30);
      if (!alumnosEncontrados.length) {
        alumnoResultados.innerHTML = `<div class="no-results">Ningún alumno coincide con «${esc(q)}».</div>`;
        return;
      }
      alumnoResultados.innerHTML = alumnosEncontrados.map(a => `
        <div class="suggestion-item" data-id="${a.id_alumno}">
          ${esc(`${a.apellido}, ${a.nombre}`)}${chipEstadoAlumno(estadoGeneral(a))}
          <span class="dato-secundario">${a.dni ? `DNI ${esc(a.dni)} · ` : ""}${esc(a.carrera_nombre || "Sin carrera")}</span>
        </div>`).join("");
    }
    alumnoResultados.addEventListener("mousedown", e => {
      const item = e.target.closest(".suggestion-item[data-id]");
      if (!item) return;
      e.preventDefault();
      const alumno = alumnosEncontrados.find(a => String(a.id_alumno) === item.dataset.id);
      if (alumno) seleccionarAlumno(alumno);
    });

    async function seleccionarAlumno(alumno) {
      alumnoSeleccionado = alumno;
      pagoSeleccionado = null;
      anioActivo = null;
      cerrarResultados();
      buscadorAlumno.value = "";

      alumnoNombre.innerHTML = `${esc(`${alumno.apellido}, ${alumno.nombre}`)}${chipEstadoAlumno(estadoGeneral(alumno))}`;
      btnEstadoCuenta.href = `/cobros/estado-cuenta/${alumno.id_alumno}/`;

      bloqueBuscar.classList.add("oculto");
      bloqueAlumno.classList.remove("oculto");
      vistaInicio.classList.add("oculto");
      vistaAlumno.classList.remove("oculto");

      const carreras = alumno.carreras || [];
      if (!carreras.length) {
        carreraTabs.classList.add("oculto");
        yearTabsWrap.innerHTML = "";
        resumenDeuda.className = "chip oculto";
        actualizarDatosAlumno();
        cuotasRows.innerHTML = `<tr><td colspan="7">${stateBox("vacio", "El alumno no tiene carreras", "Agregale una carrera desde su ficha para generarle cuotas.")}</td></tr>`;
        updateToolbarButtons();
        return;
      }

      // Carrera inicial: la primera activa (si no hay, la primera)
      carreraSeleccionadaId = (carreras.find(c => c.activa) || carreras[0]).id_carrera;
      if (carreras.length > 1) {
        renderCarreraTabs(carreras);
        carreraTabs.classList.remove("oculto");
      } else {
        carreraTabs.classList.add("oculto");
        carreraTabs.innerHTML = "";
      }
      actualizarDatosAlumno();
      await cargarMesesPendientes();
    }

    function actualizarDatosAlumno() {
      const a = alumnoSeleccionado;
      const actual = (a.carreras || []).find(c => c.id_carrera === carreraSeleccionadaId);
      alumnoDatos.textContent = [a.dni ? `DNI ${a.dni}` : "", actual ? actual.descripcion : ""].filter(Boolean).join(" · ");
    }

    function renderCarreraTabs(carreras) {
      carreraTabs.innerHTML = carreras.map(c => `
        <button type="button" data-id="${c.id_carrera}" class="${c.id_carrera === carreraSeleccionadaId ? "active" : ""}">
          <span class="dot" style="background:${esc(c.color || "")};"></span>
          ${esc(c.descripcion)}${c.activa ? "" : ` (${esc(c.estado || "")})`}
        </button>`).join("");
    }
    carreraTabs.addEventListener("click", async e => {
      const tab = e.target.closest("button[data-id]");
      if (!tab) return;
      carreraSeleccionadaId = parseInt(tab.dataset.id, 10);
      pagoSeleccionado = null;
      anioActivo = null;
      carreraTabs.querySelectorAll("button").forEach(b => b.classList.toggle("active", b === tab));
      actualizarDatosAlumno();
      await cargarMesesPendientes();
    });

    btnCerrarAlumno.addEventListener("click", () => {
      alumnoSeleccionado = null;
      carreraSeleccionadaId = null;
      pagoSeleccionado = null;
      ultimaDataMeses = null;

      bloqueAlumno.classList.add("oculto");
      bloqueBuscar.classList.remove("oculto");
      vistaAlumno.classList.add("oculto");
      vistaInicio.classList.remove("oculto");
      buscadorAlumno.focus();

      cargarUltimosCobros();
      cargarStatsHoy();
    });

    // ===========================
    // CUENTA DEL ALUMNO: pestañas de año + filas
    // ===========================
    function cuotasDeCarrera(anio) {
      return ((ultimaDataMeses && ultimaDataMeses.meses[anio]) || [])
        .filter(m => m.carrera === carreraSeleccionadaId);
    }

    async function cargarMesesPendientes() {
      cuotasRows.innerHTML = `<tr><td colspan="7">${stateBox("cargando", "Cargando…", "Trayendo las cuotas del alumno.")}</td></tr>`;
      const resp = await authFetch(`${API_BASE}/ctacte/pendientes/?alumno=${alumnoSeleccionado.id_alumno}`);
      if (!resp) return;
      // Antes un error del servidor se mostraba como "Sin cuotas generadas"
      if (!resp.ok) {
        ultimaDataMeses = null;
        yearTabsWrap.innerHTML = "";
        resumenDeuda.className = "chip oculto";
        cuotasRows.innerHTML = `<tr><td colspan="7">${stateBox("error", "No se pudieron cargar las cuotas", "El servidor no respondió bien. No significa que el alumno no tenga cuotas.", { accion: "reintentar-cuotas", texto: "Reintentar" })}</td></tr>`;
        updateToolbarButtons();
        return;
      }
      ultimaDataMeses = await resp.json();

      const anios = Object.keys(ultimaDataMeses.meses || {})
        .filter(anio => cuotasDeCarrera(anio).length)
        .sort((a, b) => b - a);

      if (!anios.length) {
        yearTabsWrap.innerHTML = "";
        resumenDeuda.className = "chip oculto";
        cuotasRows.innerHTML = `<tr><td colspan="7">${stateBox("vacio", "Sin cuotas para esta carrera", "Todavía no se le generó ninguna cuota.")}</td></tr>`;
        updateToolbarButtons();
        return;
      }

      yearTabsWrap.innerHTML = anios.map(a => {
        const deuda = cuotasDeCarrera(a).some(m => !m.pagado && !m.adelanto);
        return `<button type="button" data-year="${a}" class="${deuda ? "con-aviso" : ""}" title="${deuda ? "Tiene cuotas adeudadas" : "Sin deuda"}">${a}</button>`;
      }).join("");

      cuotasRows.innerHTML = anios.map(renderAnio).join("");

      recalcularBloqueos();
      updateToolbarButtons();
      actualizarResumenDeuda();

      // Año inicial: el de la cuota adeudada más vieja (es la que hay que
      // pagar primero); si no hay deuda, el más reciente.
      const conDeuda = anios.filter(a => cuotasDeCarrera(a).some(m => !m.pagado && !m.adelanto));
      const preferido = anioActivo && anios.includes(anioActivo)
        ? anioActivo
        : (conDeuda.length ? conDeuda[conDeuda.length - 1] : anios[0]);
      activarAnio(preferido);
    }
    cuotasRows.addEventListener("click", e => {
      if (e.target.closest("[data-accion='reintentar-cuotas']")) { cargarMesesPendientes(); return; }
      const enlace = e.target.closest(".cobros-pago-link");
      if (enlace) { seleccionarPago(enlace.dataset.pago); return; }
      const fila = e.target.closest("tr.cobros-cuota");
      if (fila) onClickRow(fila);
    });
    yearTabsWrap.addEventListener("click", e => {
      const tab = e.target.closest("button[data-year]");
      if (tab) activarAnio(tab.dataset.year);
    });

    function renderAnio(anio) {
      // De la más vieja a la más nueva: es el orden en que se pagan
      // (Inscripción primero, Diciembre al final).
      return cuotasDeCarrera(anio).slice().sort((a, b) => a.orden - b.orden)
        .map(m => renderRow(m, anio)).join("");
    }

    function chipEstado(m) {
      if (m.pagado) return `<span class="chip chip-ok"><span class="dot"></span>Pagada</span>`;
      if (m.adelanto) return `<span class="chip"><span class="dot"></span>Se puede adelantar</span>`;
      if (m.estado === "parcial") return `<span class="chip chip-aviso"><span class="dot"></span>Parcial</span>`;
      if (m.vencida || m.estado === "vencida") return `<span class="chip chip-error"><span class="dot"></span>Vencida</span>`;
      return `<span class="chip chip-aviso"><span class="dot"></span>Pendiente</span>`;
    }

    function renderRow(m, anio) {
      const paid = m.pagado;
      const pagos = m.pagos || [];
      // Un enlace por pago aplicado: así cualquiera se puede imprimir, enviar
      // o anular (la fila en sí selecciona el último).
      let detalle = "";
      if (pagos.length === 1 && paid) {
        const p = pagos[0];
        detalle = `${esc(metodoTexto(p.metodo))} · ${esc(p.fecha_pago || "")}${p.nro_recibo ? ` · Recibo ${recibo(p.nro_recibo)}` : ""}`;
      } else if (pagos.length) {
        detalle = `${paid ? "Pagada en" : "Lleva"} ${plural(pagos.length, "pago", "pagos")}: ` + pagos.map(p =>
          `<button type="button" class="cobros-pago-link" data-pago="${p.id_pago}" title="${esc(metodoTexto(p.metodo))}${p.nro_recibo ? ` · Recibo ${recibo(p.nro_recibo)}` : ""}">${esc(p.fecha_pago || "")} (${fmtImporte(p.importe)})</button>`
        ).join(" · ");
      }
      if (m.recargo_pagado > 0) detalle += `${detalle ? " · " : ""}Recargo cobrado ${fmtImporte(m.recargo_pagado)}`;

      return `
        <tr class="cobros-cuota" data-anio="${anio}" data-id_mes="${m.id_mes}" data-orden="${m.orden}"
            data-paid="${paid}" data-adelanto="${!!m.adelanto}" data-pago="${paid ? (m.id_pago || "") : ""}" data-saldo="${m.saldo}">
          <td class="col-check"><input type="checkbox" class="cuota-check" ${paid ? "checked disabled" : ""} tabindex="-1" aria-label="Elegir ${esc(m.descripcion)} ${anio}"></td>
          <td>${esc(m.descripcion)} ${anio}${detalle ? `<span class="dato-secundario">${detalle}</span>` : ""}</td>
          <td>${m.vencimiento ? esc(m.vencimiento) : "—"}</td>
          <td>${chipEstado(m)}</td>
          <td class="num">${fmtImporte(m.importe)}</td>
          <td class="num">${m.importe_pagado > 0 ? fmtImporte(m.importe_pagado) : "—"}</td>
          <td class="num">${paid ? "—" : `<strong>${fmtImporte(m.saldo)}</strong>`}</td>
        </tr>`;
    }

    function activarAnio(anio) {
      anioActivo = anio;
      yearTabsWrap.querySelectorAll("button").forEach(b => b.classList.toggle("active", b.dataset.year === anio));
      cuotasRows.querySelectorAll("tr.cobros-cuota").forEach(r => r.classList.toggle("oculto", r.dataset.anio !== anio));
    }

    function actualizarResumenDeuda() {
      const adeudadas = filasAdeudadas().filter(r => r.dataset.adelanto !== "true");
      if (!adeudadas.length) {
        resumenDeuda.className = "chip chip-ok";
        resumenDeuda.innerHTML = `<span class="dot"></span>Al día`;
        return;
      }
      const total = adeudadas.reduce((s, r) => s + parseFloat(r.dataset.saldo || 0), 0);
      resumenDeuda.className = "chip chip-error";
      resumenDeuda.innerHTML = `<span class="dot"></span>Debe ${plural(adeudadas.length, "cuota", "cuotas")} · ${fmtImporte(total)}`;
    }

    // ===========================
    // ORDEN DE COBRO: se paga de la cuota adeudada más vieja a la más nueva
    // (incluido el saldo de una parcial). La selección tiene que ser siempre
    // las N más viejas; el servidor lo vuelve a validar.
    // ===========================
    const claveFila = r => parseInt(r.dataset.anio, 10) * 100 + parseInt(r.dataset.orden, 10);

    function filasAdeudadas() {
      return Array.from(cuotasRows.querySelectorAll("tr.cobros-cuota[data-paid='false']"))
        .sort((a, b) => claveFila(a) - claveFila(b));
    }

    function recalcularBloqueos() {
      const adeudadas = filasAdeudadas();
      const nSel = adeudadas.filter(r => r.classList.contains("seleccionada")).length;
      adeudadas.forEach((r, i) => {
        // Se puede tocar: la siguiente a la selección, o la última seleccionada (para sacarla)
        const tocable = i === nSel || (nSel > 0 && i === nSel - 1);
        const bloqueada = !tocable && !r.classList.contains("seleccionada");
        r.classList.toggle("bloqueada", bloqueada);
        r.title = bloqueada ? "Primero se paga la cuota adeudada más vieja." : "";
        r.querySelector(".cuota-check").disabled = bloqueada;
      });
    }

    function marcarSeleccion(row, valor) {
      row.classList.toggle("seleccionada", valor);
      const cb = row.querySelector(".cuota-check");
      if (cb) cb.checked = valor;
    }

    function limpiarSeleccionPago() {
      cuotasRows.querySelectorAll("tr.seleccionada-pago").forEach(r => r.classList.remove("seleccionada-pago"));
      pagoSeleccionado = null;
    }

    function onClickRow(row) {
      if (row.dataset.paid === "true") {
        // Fila pagada: seleccionar/deseleccionar el pago completo
        const pagoId = row.dataset.pago;
        if (!pagoId) return;
        if (pagoSeleccionado === pagoId) { limpiarSeleccionPago(); updateToolbarButtons(); }
        else seleccionarPago(pagoId);
        return;
      }

      const adeudadas = filasAdeudadas();
      const idx = adeudadas.indexOf(row);
      const nSel = adeudadas.filter(r => r.classList.contains("seleccionada")).length;

      if (row.classList.contains("seleccionada")) {
        if (idx !== nSel - 1) {
          showAlert("Para sacar una cuota, empezá por la más nueva que marcaste.", "warning");
          return;
        }
        marcarSeleccion(row, false);
      } else {
        if (idx !== nSel) {
          const primera = adeudadas[nSel];
          showAlert(`Las cuotas se pagan en orden. Primero va ${primera.cells[1].firstChild.textContent.trim()}.`, "warning");
          if (primera.dataset.anio !== anioActivo) activarAnio(primera.dataset.anio);
          return;
        }
        limpiarSeleccionPago();
        marcarSeleccion(row, true);
      }
      recalcularBloqueos();
      updateToolbarButtons();
    }

    function seleccionarPago(pagoId) {
      // Elegir un pago deselecciona las cuotas a pagar (son acciones distintas)
      filasAdeudadas().forEach(r => marcarSeleccion(r, false));
      limpiarSeleccionPago();
      pagoSeleccionado = String(pagoId);
      cuotasRows.querySelectorAll(`tr.cobros-cuota[data-pago="${pagoSeleccionado}"]`).forEach(r => r.classList.add("seleccionada-pago"));
      // Un pago a cuenta no tiene fila "pagada": resaltar la fila de la cuota
      cuotasRows.querySelectorAll(`.cobros-pago-link[data-pago="${pagoSeleccionado}"]`).forEach(l => l.closest("tr").classList.add("seleccionada-pago"));
      recalcularBloqueos();
      updateToolbarButtons();
    }

    function filasSeleccionadas() {
      return filasAdeudadas().filter(r => r.classList.contains("seleccionada"));
    }
    function cuotasSeleccionadas() {
      return filasSeleccionadas()
        .map(r => ({ mes: parseInt(r.dataset.id_mes, 10), anio: parseInt(r.dataset.anio, 10) }));
    }

    function updateToolbarButtons() {
      const filas = filasSeleccionadas();
      btnPagar.disabled = !filas.length;
      const total = filas.reduce((s, r) => s + parseFloat(r.dataset.saldo || 0), 0);
      btnPagarTexto.textContent = filas.length
        ? `Pagar ${plural(filas.length, "cuota", "cuotas")} · ${fmtImporte(total)}`
        : "Pagar";
      [btnImprimir, btnEnviar, btnAnular].forEach(b => { b.disabled = !pagoSeleccionado; });
      $("btnSeleccionarAdeudadas").classList.toggle("oculto", !filasAdeudadas().length);
    }

    $("btnSeleccionarAdeudadas").addEventListener("click", () => {
      limpiarSeleccionPago();
      filasAdeudadas().forEach(r => marcarSeleccion(r, true));
      recalcularBloqueos();
      updateToolbarButtons();
    });

    // ===========================
    // MODAL: registrar pago
    // ===========================
    let cotizacionActual = null;

    async function cotizar() {
      detalleBody.innerHTML = `<tr><td colspan="4">Calculando…</td></tr>`;
      const resp = await authFetch(`${API_BASE}/ctacte/cotizar-pago/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
        body: JSON.stringify({
          id_alumno: alumnoSeleccionado.id_alumno,
          id_carrera: carreraSeleccionadaId,
          cuotas: cuotasSeleccionadas(),
          recargo: recargoCheck.checked,
          usar_saldo: usarSaldoCheck.checked,
        }),
      });
      if (!resp) return null;
      const data = await leerJSON(resp);
      if (!resp.ok) {
        cotizacionActual = null;
        detalleBody.innerHTML = `<tr><td colspan="4">—</td></tr>`;
        detalleTotal.textContent = "—";
        mostrarError(formError, data.error || "No se pudo calcular el importe.");
        actualizarBotonGuardar();
        return null;
      }
      cotizacionActual = data;
      detalleBody.innerHTML = data.items.map(i => `
        <tr>
          <td>${esc(i.descripcion)} ${i.anio}
            ${i.ya_pagado > 0 ? ' <span class="chip chip-aviso">Saldo</span>' : ""}
            ${i.atrasada ? ' <span class="chip chip-error">Atrasada</span>' : ""}</td>
          <td>${i.vencimiento ? esc(i.vencimiento) : "—"}</td>
          <td class="num">${fmtImporte(i.saldo)}</td>
          <td class="num">${i.recargo > 0 ? fmtImporte(i.recargo) : "—"}</td>
        </tr>`).join("");
      detalleTotal.textContent = fmtImporte(data.total);

      // Recargo: solo si la carrera tiene uno configurado y hay cuotas que lo llevan
      const sinRecargo = !(data.recargo_vigente > 0);
      recargoCheck.disabled = sinRecargo || !(data.recargo_posible > 0);
      if (recargoCheck.disabled) recargoCheck.checked = false;
      recargoEstado.textContent = recargoCheck.checked ? `Aplicar ${fmtImporte(data.total_recargos)}` : "No aplicar";
      recargoHelper.textContent = sinRecargo
        ? "La carrera no tiene recargo cargado. Se carga en Carreras."
        : !(data.recargo_posible > 0)
          ? "Ninguna de las cuotas elegidas lleva recargo."
          : recargoCheck.checked
            ? (data.recargo_tipo === "PORCENTAJE"
                ? `Es el ${String(data.recargo_vigente).replace(".", ",")} % de cada cuota atrasada.`
                : `Son ${fmtImporte(data.recargo_vigente)} por cada cuota atrasada.`)
            : `Corresponden ${fmtImporte(data.recargo_posible)} de recargo. Si no se aplica, queda registrado.`;

      // Fecha: tope hacia atrás para quien no es administrador
      fechaPagoInput.min = data.fecha_minima || "";
      fechaHelper.textContent = data.fecha_minima
        ? `Desde el ${fmtFecha(data.fecha_minima)}. Una fecha anterior la carga un administrador.`
        : "Podés elegir un día anterior si el pago se hizo antes.";

      // Saldo a favor de cobros anteriores en esta carrera (COB-25)
      const conSaldo = data.saldo_a_favor > 0;
      $("campoSaldoFavor").classList.toggle("oculto", !conSaldo);
      $("saldoFavorEstado").textContent = usarSaldoCheck.checked ? `Usar ${fmtImporte(data.saldo_usado)}` : "No usar";
      $("saldoFavorHelper").textContent = !conSaldo ? "" : usarSaldoCheck.checked
        ? `Tiene ${fmtImporte(data.saldo_a_favor)} a favor. Se descuentan ${fmtImporte(data.saldo_usado)}: quedan por cobrar ${fmtImporte(data.a_cobrar)}.`
        : `Tiene ${fmtImporte(data.saldo_a_favor)} a favor de cobros anteriores. Si no se usa, queda para otro cobro.`;

      importeInput.value = escribirImporte(data.a_cobrar);
      actualizarAvisoParcial();
      return data;
    }

    function importeIngresado() { return leerImporte(importeInput.value); }

    function actualizarBotonGuardar() {
      const importe = importeIngresado();
      $("btnGuardarPago").textContent = cotizacionActual && importe > 0
        ? `Registrar pago de ${fmtImporte(importe)}`
        : cotizacionActual && cotizacionActual.a_cobrar < 0.005 ? "Registrar con saldo a favor" : "Registrar pago";
    }

    function actualizarAvisoParcial() {
      actualizarBotonGuardar();
      $("errorImporte").textContent = "";
      importeInput.closest(".field").classList.remove("has-error");
      if (!cotizacionActual) return;
      const importe = importeIngresado() || 0;
      const aCobrar = cotizacionActual.a_cobrar;
      const esParcial = importe < aCobrar - 0.004 && (importe > 0 || cotizacionActual.saldo_usado > 0);
      const deMas = importe > aCobrar + 0.004;
      campoObservacion.classList.toggle("oculto", !esParcial && !deMas);
      importeHelper.classList.toggle("destacado", esParcial || deMas);
      if (deMas) { importeHelper.textContent = `Se cobran ${fmtImporte(importe - aCobrar)} de más: quedan a favor del alumno en esta carrera para el próximo cobro.`; return; }
      if (!esParcial) { importeHelper.textContent = AYUDA_IMPORTE; return; }
      importeHelper.textContent = `Pago parcial: ${textoReparto(importe)}.`;
    }

    // Simula el reparto (mismo criterio que el servidor: primero el recargo de
    // cada cuota que entra y después su saldo) para avisar el resultado.
    function textoReparto(importe) {
      let disponible = importe + (cotizacionActual.saldo_usado || 0);
      const completas = [], afuera = [];
      let parcial = null, sinRecargo = null;
      cotizacionActual.items.forEach(i => {
        if (sinRecargo) return;
        if (disponible <= 0) { afuera.push(i); return; }
        if (disponible <= i.recargo) { sinRecargo = i; return; }
        disponible -= i.recargo;
        const aplicado = Math.min(i.saldo, disponible);
        disponible -= aplicado;
        if (aplicado < i.saldo) parcial = { ...i, aplicado };
        else completas.push(i);
      });
      if (sinRecargo) return `el importe no alcanza a cubrir el recargo de ${sinRecargo.descripcion} ${sinRecargo.anio} y parte de su cuota`;
      const partes = [];
      if (completas.length) partes.push(`${plural(completas.length, "cuota completa", "cuotas completas")}`);
      if (parcial) partes.push(`${parcial.descripcion} ${parcial.anio} queda con saldo de ${fmtImporte(parcial.saldo - parcial.aplicado)}`);
      if (afuera.length) partes.push(`${afuera.length === 1 ? "1 cuota no entra" : `${afuera.length} cuotas no entran`} en este pago`);
      return partes.join(", ");
    }

    function actualizarCampoNro() {
      const desc = (metodoSelect.selectedOptions[0] && metodoSelect.selectedOptions[0].dataset.desc) || "";
      const esCheque = desc.includes("cheque");
      const pideNro = esCheque || desc.includes("transferencia");
      campoNro.classList.toggle("oculto", !pideNro);
      labelNro.textContent = esCheque ? "N.º de cheque" : "N.º de comprobante";
      nroHelper.textContent = esCheque
        ? "El número que figura en el cheque."
        : "El número de la transferencia. Es distinto del número de recibo, que lo pone el sistema.";
    }

    metodoSelect.addEventListener("change", () => {
      actualizarCampoNro();
      $("errorMetodo").textContent = "";
      metodoSelect.closest(".field").classList.remove("has-error");
    });
    recargoCheck.addEventListener("change", cotizar);
    usarSaldoCheck.addEventListener("change", cotizar);
    importeInput.addEventListener("input", actualizarAvisoParcial);
    importeInput.addEventListener("blur", () => {
      const n = importeIngresado();
      if (n > 0) importeInput.value = escribirImporte(n);
    });

    btnPagar.addEventListener("click", async () => {
      if (btnPagar.disabled) return;
      cobroForm.reset();
      mostrarError(formError, "");
      $("errorMetodo").textContent = "";
      $("errorImporte").textContent = "";
      cobroForm.querySelectorAll(".has-error").forEach(c => c.classList.remove("has-error"));
      fechaPagoInput.max = hoyISO();
      fechaPagoInput.value = hoyISO();
      actualizarCampoNro();
      campoObservacion.classList.add("oculto");
      const carrera = (alumnoSeleccionado.carreras || []).find(c => c.id_carrera === carreraSeleccionadaId);
      $("pagoAlumno").textContent = `${alumnoSeleccionado.apellido}, ${alumnoSeleccionado.nombre}${carrera ? ` · ${carrera.descripcion}` : ""}`;
      abrirModal(modalPago);
      await cotizar();
      metodoSelect.focus();
    });

    function errorDeCampo(idError, campo, msg) {
      $(idError).textContent = msg;
      campo.closest(".field").classList.add("has-error");
      campo.focus();
    }

    cobroForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      mostrarError(formError, "");

      if (!cotizacionActual) { mostrarError(formError, "No se pudo calcular el importe. Cerrá y volvé a elegir las cuotas."); return; }
      if (!metodoSelect.value) { errorDeCampo("errorMetodo", metodoSelect, "Elegí el método de pago."); return; }
      const importe = importeIngresado() || 0;
      const aCobrar = cotizacionActual.a_cobrar;
      const usado = cotizacionActual.saldo_usado || 0;
      if (importe < 0 || (!(importe > 0) && !(usado > 0))) { errorDeCampo("errorImporte", importeInput, "Escribí un importe mayor a $ 0,00."); return; }
      if (!(importe > 0) && aCobrar > 0.004) { errorDeCampo("errorImporte", importeInput, "El saldo a favor no alcanza: escribí el importe que se cobra."); return; }
      const deMas = importe > aCobrar + 0.004 ? importe - aCobrar : 0;
      if (fechaPagoInput.value && fechaPagoInput.value > hoyISO()) { mostrarError(formError, "La fecha de pago no puede ser futura."); return; }

      // Paso de confirmación: un cobro solo se deshace anulándolo
      const esParcial = importe < aCobrar - 0.004;
      const cuotas = cotizacionActual.items.map(i => `${i.descripcion} ${i.anio}`).join(", ");
      const lineas = [
        `Alumno: ${$("pagoAlumno").textContent}`,
        `Cuotas: ${cuotas}`,
        `Método: ${metodoSelect.selectedOptions[0].textContent.trim()}`,
        `Fecha de pago: ${fmtFecha(fechaPagoInput.value || hoyISO())}`,
        `Importe: ${fmtImporte(importe)}`,
      ];
      if (usado > 0) lineas.push(`Se usa saldo a favor: ${fmtImporte(usado)}.`);
      if (deMas > 0) lineas.push(`Quedan ${fmtImporte(deMas)} a favor del alumno para el próximo cobro.`);
      if (esParcial) lineas.push(`Es un pago parcial: ${textoReparto(importe)}.`);
      if (!recargoCheck.checked && cotizacionActual.recargo_posible > 0) {
        lineas.push(`No se cobra el recargo de ${fmtImporte(cotizacionActual.recargo_posible)} que corresponde por atraso.`);
      }
      lineas.push("", "Una vez registrado, solo se puede deshacer anulando el pago.");
      const confirmado = await showConfirm(lineas.join("\n"), "Confirmar el cobro", {
        aceptar: importe > 0 ? `Registrar pago de ${fmtImporte(importe)}` : "Registrar con saldo a favor", peligro: false,
      });
      if (!confirmado) return;

      const btnGuardar = $("btnGuardarPago");
      const liberar = botonOcupado(btnGuardar, "Registrando…");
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
            usar_saldo: usarSaldoCheck.checked && usado > 0,
            dejar_a_favor: deMas > 0,
            fecha_pago: fechaPagoInput.value || null,
            nro_comprobante: campoNro.classList.contains("oculto") ? null : nroInput.value.trim(),
            observacion: observacionInput.value.trim() || null,
          }),
        });
        if (!resp) return;
        const data = await leerJSON(resp);
        if (!resp.ok) {
          mostrarError(formError, data.error || "No se pudo registrar el pago.");
          showAlert("No se pudo registrar. Revisá el aviso del formulario.", "error");
          return;
        }

        const numero = data.nro_recibo ? ` Recibo N.º ${recibo(data.nro_recibo)}.` : "";
        const aFavor = data.saldo_a_favor_nuevo > 0 ? ` Quedaron ${fmtImporte(data.saldo_a_favor_nuevo)} a favor del alumno.` : "";
        showAlert((data.parcial
          ? `Listo. Pago parcial registrado: la cuota quedó con saldo.${numero}`
          : `Listo. Pago de ${fmtImporte(data.importe_total)} registrado.${numero}`) + aFavor, "success");
        cerrarModal(modalPago);
        await cargarMesesPendientes();
        cargarStatsHoy();
        if (data.id_pago) {
          seleccionarPago(data.id_pago);
          window.open(`/cobros/comprobante/${data.id_pago}/`, "_blank");
        }
      } catch (err) {
        console.error("Error registrando pago:", err);
        mostrarError(formError, "No hubo conexión con el servidor. Antes de reintentar, fijate en la cuenta del alumno si el pago quedó registrado.");
      } finally {
        liberar();
        actualizarBotonGuardar();
      }
    });

    // ===========================
    // IMPRIMIR / ENVIAR / ANULAR
    // ===========================
    btnImprimir.addEventListener("click", () => {
      if (!pagoSeleccionado) return;
      window.open(`/cobros/comprobante/${pagoSeleccionado}/`, "_blank");
    });

    btnEnviar.addEventListener("click", e => {
      if (!pagoSeleccionado) return;
      e.stopPropagation();
      const estabaOculto = menuEnviar.classList.contains("hidden");
      menuEnviar.classList.toggle("hidden");
      if (!estabaOculto) return;
      // Se mide después de mostrarlo (con display:none el ancho da 0)
      const rect = btnEnviar.getBoundingClientRect();
      menuEnviar.style.left = `${Math.max(8, rect.right - menuEnviar.offsetWidth)}px`;
      menuEnviar.style.top = `${rect.bottom + 4}px`;
    });
    document.addEventListener("click", e => {
      if (!e.target.closest("#menuEnviar")) menuEnviar.classList.add("hidden");
    });
    menuEnviar.addEventListener("click", async e => {
      const opcion = e.target.closest("button[data-canal]");
      if (!opcion || !pagoSeleccionado) return;
      menuEnviar.classList.add("hidden");
      const canal = opcion.dataset.canal;
      const nombre = `${alumnoSeleccionado.apellido}, ${alumnoSeleccionado.nombre}`;
      if (canal === "correo") {
        // Que se vea a qué dirección va antes de mandarlo (la base es real)
        const correo = (alumnoSeleccionado.email || "").trim();
        if (!correo) { showAlert(`${nombre} no tiene correo cargado. Cargalo en su ficha para mandarle el comprobante.`, "error"); return; }
        const ok = await showConfirm(
          `Se va a mandar el comprobante de ${nombre} a ${correo}.`,
          "Enviar comprobante por correo", { aceptar: "Enviar correo", peligro: false });
        if (!ok) return;
      }
      const resp = await authFetch(`${API_BASE}/ctacte/pagos/${pagoSeleccionado}/enviar/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
        body: JSON.stringify({ canal }),
      });
      if (!resp) return;
      const data = await leerJSON(resp);
      if (!resp.ok) { showAlert(data.error || "No se pudo enviar el comprobante.", "error"); return; }
      if (canal === "whatsapp") {
        window.open(data.url, "_blank");
        showAlert("Listo. Se abrió WhatsApp con el comprobante escrito: falta que lo envíes.", "info");
      } else {
        showAlert(`Listo. Comprobante enviado a ${data.destinatario}.`, "success");
      }
    });

    btnAnular.addEventListener("click", async () => {
      if (!pagoSeleccionado) return;
      const btn = $("btnConfirmarAnular");
      mostrarError($("anularError"), "");
      $("motivoAnulacion").value = "";
      $("anularResumen").textContent = "Buscando el pago…";
      btn.disabled = true;
      abrirModal(modalAnular);
      const resp = await authFetch(`${API_BASE}/ctacte/pagos/${pagoSeleccionado}/`);
      if (!resp || !resp.ok) {
        $("anularResumen").textContent = "";
        mostrarError($("anularError"), "No se pudo traer el pago. Cerrá y probá de nuevo.");
        return;
      }
      const p = await resp.json();
      const cuotas = (p.detalles || []).filter(d => d.concepto_nombre !== "Recargo")
        .map(d => `${d.mes_nombre} ${d.anio_pago}`).join(", ");
      const queEs = p.nro_recibo ? `el recibo N.º ${recibo(p.nro_recibo)}` : "el pago";
      $("anularResumen").textContent =
        `Vas a anular ${queEs} de ${fmtImporte(p.importe_total)} (${metodoTexto(p.metodo)}, ${fmtFecha(p.fecha_pago)}) de ${p.alumno_nombre}. `
        + `Vuelve a quedar adeudado: ${cuotas || "—"}.`;
      if (!p.puede_anular) {
        mostrarError($("anularError"), p.motivo_no_anular || "Este pago no se puede anular.");
        return;
      }
      btn.disabled = false;
      $("motivoAnulacion").focus();
    });

    $("motivoAnulacion").addEventListener("keydown", e => {
      if (e.key === "Enter") { e.preventDefault(); $("btnConfirmarAnular").click(); }
    });

    $("btnConfirmarAnular").addEventListener("click", async () => {
      const motivo = $("motivoAnulacion").value.trim();
      if (motivo.length < 3) {
        mostrarError($("anularError"), "Escribí el motivo de la anulación.");
        $("motivoAnulacion").focus();
        return;
      }
      const btn = $("btnConfirmarAnular");
      const liberar = botonOcupado(btn, "Anulando…");
      try {
        const resp = await authFetch(`${API_BASE}/ctacte/pagos/${pagoSeleccionado}/anular/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
          body: JSON.stringify({ motivo }),
        });
        if (!resp) return;
        const data = await leerJSON(resp);
        if (!resp.ok) { mostrarError($("anularError"), data.error || "No se pudo anular el pago."); return; }
        cerrarModal(modalAnular);
        pagoSeleccionado = null;
        const avisos = data.avisos || [];
        if (avisos.length) showAlert(`Pago anulado. ${avisos.join(" ")}`, "warning");
        else showAlert("Listo. Pago anulado: las cuotas volvieron a quedar adeudadas.", "success");
        await cargarMesesPendientes();
        cargarStatsHoy();
      } finally {
        liberar();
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
            const tab = carreraTabs.querySelector(`button[data-id="${carreraIdUrl}"]`);
            if (tab) tab.click();
          }
          return;
        }
      }
      cargarUltimosCobros();
      buscadorAlumno.focus();
    }
    init();
  });
})();
