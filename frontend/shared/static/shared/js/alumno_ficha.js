// Ficha del alumno: carreras, historial y mensajes (antes estaba dentro de la
// plantilla, NUC-26). El id del alumno viene en data-alumno de .ficha-page.
(function () {
  const alumnoId = document.querySelector(".ficha-page").dataset.alumno;

  const permisos = JSON.parse(localStorage.getItem("sigeco_permisos") || "[]");
  const puedeCobrar = permisos.includes("cobros");
  document.querySelectorAll(".ficha-page [data-permiso]").forEach(el => {
    if (permisos.includes(el.dataset.permiso)) el.classList.remove("oculto");
  });

  // ---- Cuenta (ALU-21): deuda, cuotas adeudadas y últimos pagos ----
  // Solo para roles con Cobros: usa las mismas rutas que Nuevo cobro.
  const MAX_CUOTAS = 12;

  async function cargarCuenta() {
    const cont = document.getElementById("cuentaContenido");
    cont.innerHTML = stateBox("cargando", "Cargando…", "Trayendo las cuotas y los pagos.");
    let cuenta, pagos;
    try {
      const [rc, rp] = await Promise.all([
        authFetch(`${window.API_BASE}/ctacte/pendientes/?alumno=${alumnoId}`),
        authFetch(`${window.API_BASE}/ctacte/pagos/?alumno=${alumnoId}&limit=5`),
      ]);
      if (!rc.ok || !rp.ok) throw new Error();
      cuenta = await rc.json();
      pagos = await rp.json();
    } catch (e) {
      cont.innerHTML = stateBox("error", "No se pudo cargar la cuenta.", "Revisá la conexión y volvé a intentar.", { accion: "reintentar", texto: "Reintentar" });
      return;
    }

    const carreras = {};
    (cuenta.carreras || []).forEach(c => { carreras[c.id_carrera] = c; });
    const adeudadas = [];
    Object.entries(cuenta.meses || {}).forEach(([anio, meses]) => {
      meses.forEach(m => { if (!m.adelanto && !m.pagado && m.saldo > 0) adeudadas.push({ ...m, anio: Number(anio) }); });
    });
    adeudadas.sort((a, b) => a.anio - b.anio || a.orden - b.orden);
    const deuda = adeudadas.reduce((t, m) => t + m.saldo, 0);
    const vencidas = adeudadas.filter(m => m.vencida);
    const vencido = vencidas.reduce((t, m) => t + m.saldo, 0);
    const ultimo = (pagos.resultados || [])[0];

    const kpi = (etiqueta, numero, contexto, atencion) => `
      <div class="kpi-card"><p class="etiqueta">${escHtml(etiqueta)}</p>
        <p class="numero${atencion ? " atencion" : ""}">${escHtml(numero)}</p>
        <p class="contexto">${escHtml(contexto)}</p></div>`;
    const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

    let html = `<div class="kpi-fila">
      ${kpi("Deuda total", fmtImporte(deuda), adeudadas.length ? plural(adeudadas.length, "cuota adeudada", "cuotas adeudadas") : "Está al día", false)}
      ${kpi("Vencido", fmtImporte(vencido), vencidas.length ? plural(vencidas.length, "cuota vencida", "cuotas vencidas") + " (sin recargo)" : "Nada vencido", vencido > 0)}
      ${kpi("Último pago", ultimo ? fmtImporte(ultimo.importe_total) : "—", ultimo ? fmtFecha(ultimo.fecha_pago) + (ultimo.nro_recibo ? " · Recibo " + ultimo.nro_recibo : "") : "Todavía no pagó nada", false)}
      ${(() => {   // COB-25: saldo a favor de cobros anteriores, solo si hay
        const conSaldo = (cuenta.carreras || []).filter(c => c.saldo_a_favor > 0);
        if (!conSaldo.length) return "";
        const total = conSaldo.reduce((t, c) => t + c.saldo_a_favor, 0);
        return kpi("Saldo a favor", fmtImporte(total), conSaldo.map(c => c.descripcion).join(", ") + ": se usa en el próximo cobro", false);
      })()}
    </div>`;

    const chipCarrera = id => {
      const c = carreras[id];
      if (!c) return "—";
      const color = /^#[0-9a-fA-F]{3,8}$/.test(c.color || "") ? c.color : "transparent";
      return `<span class="chip chip-carrera"><span class="dot" style="background:${color}"></span>${escHtml(c.descripcion)}</span>`;
    };

    if (adeudadas.length) {
      const filas = adeudadas.slice(0, MAX_CUOTAS).map(m => `
        <tr>
          <td>${escHtml(m.descripcion)} ${m.anio}</td>
          <td>${chipCarrera(m.carrera)}</td>
          <td>${escHtml(m.vencimiento || "—")}${m.vencida ? ' <span class="chip chip-error"><span class="dot"></span>Vencida</span>' : ""}</td>
          <td class="num">${fmtImporte(m.saldo)}${m.importe_pagado > 0 ? `<span class="dato-secundario">Pagado ${fmtImporte(m.importe_pagado)} de ${fmtImporte(m.importe)}</span>` : ""}</td>
        </tr>`).join("");
      const resto = adeudadas.length - MAX_CUOTAS;
      html += `<p class="subtitulo">Cuotas adeudadas, de la más vieja a la más nueva</p>
        <table class="tabla-cuenta"><thead><tr><th>Cuota</th><th>Carrera</th><th>Vencimiento</th><th class="num">Saldo</th></tr></thead>
        <tbody>${filas}</tbody></table>
        ${resto > 0 ? `<p class="dato-secundario">Y ${plural(resto, "cuota más", "cuotas más")}. El detalle completo está en el estado de cuenta.</p>` : ""}`;
    }

    if ((pagos.resultados || []).length) {
      const filas = pagos.resultados.map(p => `
        <tr>
          <td>${fmtFecha(p.fecha_pago)}</td>
          <td>${p.nro_recibo ? escHtml(p.nro_recibo) : "—"}</td>
          <td>${escHtml(p.metodo || "—")}</td>
          <td class="num">${fmtImporte(p.importe_total)}</td>
          <td class="acciones-fila"><a class="btn btn-secondary btn-sm" target="_blank" rel="noopener" href="/cobros/comprobante/${encodeURIComponent(p.id_pago)}/">Comprobante</a></td>
        </tr>`).join("");
      html += `<p class="subtitulo">Últimos pagos${pagos.total > 5 ? ` (5 de ${pagos.total})` : ""}</p>
        <table class="tabla-cuenta"><thead><tr><th>Fecha</th><th>Recibo</th><th>Método</th><th class="num">Importe</th><th class="num">Acciones</th></tr></thead>
        <tbody>${filas}</tbody></table>`;
    }
    cont.innerHTML = html;
  }

  if (puedeCobrar) {
    cargarCuenta();
    document.getElementById("cuentaContenido").addEventListener("click", e => {
      if (e.target.closest('[data-accion="reintentar"]')) cargarCuenta();
    });
  }

  // ---- Exportar el historial de estados (Sesión 78): lo que muestra la tabla, en CSV ----
  document.getElementById("btnExportarHistorialEstados")?.addEventListener("click", () => {
    const filas = [...document.querySelectorAll("#tablaHistorialEstados tbody tr")]
      .filter(tr => !tr.querySelector(".state-box"));
    if (!filas.length) {
      showAlert("Este alumno todavía no tiene cambios de estado para exportar.", "warning");
      return;
    }
    // Vacío en vez de "—" (igual que el CSV de Carreras)
    const celda = td => { const v = td.innerText.replace(/\s+/g, " ").trim(); return v === "—" ? "" : v; };
    const datos = filas.map(tr => {
      const [fecha, carrera, cambio, motivo, usuario] = [...tr.cells];
      const [dia, hora] = fecha.innerText.trim().split(/\s+/);
      return [dia, hora || "", celda(carrera), celda(cambio), celda(motivo), celda(usuario)];
    });
    const nombre = document.querySelector(".page-header h1")?.innerText.trim() || `alumno ${alumnoId}`;
    const texto = [[`Historial de estados: ${nombre}`], [],
                   ["Fecha", "Hora", "Carrera", "Cambio", "Motivo", "Usuario"], ...datos]
      // ";" porque Excel en es-AR usa la coma decimal; BOM para los acentos (igual que Carreras)
      .map(f => f.map(v => `"${String(v ?? "").replace(/"/g, '""')}"`).join(";")).join("\n");
    const url = URL.createObjectURL(new Blob(["\ufeff" + texto], { type: "text/csv;charset=utf-8;" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `historial_estados_${alumnoId}_${hoyISO()}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  });

  // ---- Acciones de cada carrera: menú de tres puntos (design.md §9) ----
  // Egresar, dar de baja o pasar a activo (ALU-20 / ALU-22; shared/js/cambio-estado.js),
  // beca (COB-22, solo ADMIN y SECRETARIA) y quitar carrera (shared/js/quitar-carrera.js).
  const DESTINOS = { 1: [4, 2], 5: [1, 2], 2: [1], 4: [1] };
  const rolFicha = localStorage.getItem("sigeco_rol");
  const puedeBeca = rolFicha === "ADMIN" || rolFicha === "SECRETARIA";
  let abrirBeca = null;  // lo define el bloque de Beca de abajo
  const menuCarrera = document.getElementById("menuCarreraFicha");
  let carreraMenu = null;
  const cerrarMenuCarrera = () => menuCarrera.classList.add("hidden");

  document.querySelectorAll("#tablaCarrerasFicha .btn-menu-carrera").forEach(btn => {
    btn.addEventListener("click", e => {
      e.stopPropagation();
      const mismo = carreraMenu === btn && !menuCarrera.classList.contains("hidden");
      cerrarMenuCarrera();
      if (mismo) return;
      carreraMenu = btn;
      const enCurso = btn.dataset.estado === "1" || btn.dataset.estado === "5";
      menuCarrera.querySelector('[data-accion="beca"]').hidden = !(enCurso && puedeBeca);
      menuCarrera.querySelector('[data-accion="quitar"]').hidden = !enCurso;
      // Se mide después de mostrarlo (con display:none el ancho da 0)
      menuCarrera.classList.remove("hidden");
      const rect = btn.getBoundingClientRect();
      let top = rect.bottom + 4;
      if (top + menuCarrera.offsetHeight > window.innerHeight - 8) top = rect.top - menuCarrera.offsetHeight - 4;
      menuCarrera.style.left = `${Math.max(8, rect.right - menuCarrera.offsetWidth)}px`;
      menuCarrera.style.top = `${Math.max(8, top)}px`;
    });
  });
  document.addEventListener("click", e => { if (!e.target.closest("#menuCarreraFicha")) cerrarMenuCarrera(); });
  window.addEventListener("scroll", cerrarMenuCarrera, true);

  menuCarrera.addEventListener("click", async e => {
    const item = e.target.closest("button[data-accion]");
    if (!item || !carreraMenu) return;
    cerrarMenuCarrera();
    const { id, nombre, estado, beca } = carreraMenu.dataset;
    if (item.dataset.accion === "estado") {
      abrirCambioEstado({
        titulo: `Cambiar estado en ${nombre}`,
        destinos: DESTINOS[estado] || [1],
        cursadas: [{ alumno_id: Number(alumnoId), carrera_id: Number(id) }],
        alAplicar: () => setTimeout(() => window.location.reload(), 900),
      });
    } else if (item.dataset.accion === "beca" && abrirBeca) {
      abrirBeca(id, nombre, beca);
    } else if (item.dataset.accion === "quitar") {
      const r = await quitarCarrera(alumnoId, id, nombre);
      if (r) setTimeout(() => window.location.reload(), 900);
    }
  });

  (function () {

    // Mismo tono para la misma acción en todo el sistema (design.md §7)
    const ACCIONES = {
      ALTA:         ["Alta", "chip-ok"],
      MODIFICACION: ["Modificación", "chip-info"],
      BAJA:         ["Baja", "chip-error"],
      COBRO:        ["Cobro", "chip-ok"],
      ANULACION:    ["Anulación", "chip-error"],
    };

    async function cargarHistorial() {
      const cont = document.getElementById("historial-contenido");
      const fila = html => `<tr><td colspan="4">${html}</td></tr>`;
      cont.innerHTML = fila(stateBox("cargando", "Cargando…", "Trayendo los cambios del alumno."));
      let data;
      try {
        const res = await authFetch(`${window.API_BASE}/api/auditoria/?entidad=alumno&entidad_id=${alumnoId}&limit=50`);
        if (!res) return;
        if (!res.ok) throw new Error();
        data = (await res.json()).resultados || [];
      } catch {
        cont.innerHTML = fila(stateBox("error", "No se pudo cargar el historial.", "Volvé a intentar.", { accion: "reintentar", texto: "Reintentar" }));
        return;
      }
      if (!data.length) {
        cont.innerHTML = fila(stateBox("vacio", "Sin cambios registrados.", "Acá aparecen el alta, las ediciones, las bajas y los cobros del alumno."));
        return;
      }
      cont.innerHTML = data.map(r => {
        const [texto, tono] = ACCIONES[r.accion] || [r.accion, "chip-neutro"];
        return `<tr>
          <td data-sort-value="${escHtml(r.fecha)}">${fmtFecha(r.fecha)}<span class="dato-secundario">${fmtHora(r.fecha)}</span></td>
          <td><span class="chip ${tono}"><span class="dot"></span>${escHtml(texto)}</span></td>
          <td>${escHtml(r.descripcion)}</td>
          <td>${escHtml(r.usuario_nombre || "—")}</td>
        </tr>`;
      }).join("");
    }

    document.getElementById("historial-contenido").addEventListener("click", e => {
      if (e.target.closest("[data-accion=reintentar]")) cargarHistorial();
    });

    // ---------- Mensajes que recibió y si quiere recibirlos (MSJ-14, MSJ-18) ----------
    const CHIP_ENVIO = {
      enviado:    ["Enviado", "chip-ok"],
      fallido:    ["Fallido", "chip-error"],
      pendiente:  ["Pendiente", "chip-aviso"],
      procesando: ["Enviando", "chip-aviso"],
    };
    const urlMensajes = `${window.API_BASE}/mensajes/api/alumnos/${alumnoId}/`;
    const interruptor = document.getElementById("recibeMensajes");

    function pintarMensajes(data) {
      const cont = document.getElementById("mensajes-contenido");
      interruptor.checked = !!data.recibe;
      interruptor.disabled = false;
      const aviso = document.getElementById("avisoBajaMensajes");
      aviso.hidden = data.recibe;
      if (!data.recibe && data.baja) {
        const quien = data.baja.origen === "alumno"
          ? "Lo pidió el alumno desde el enlace de un correo"
          : `Lo registró ${escHtml(data.baja.registrado_por || "el personal")}`;
        aviso.innerHTML = `<div><strong>No recibe mensajes.</strong> ${quien} el ${fmtFecha(data.baja.fecha)}. Los comprobantes de pago le siguen llegando.</div>`;
      }
      if (!data.envios.length) {
        cont.innerHTML = `<tr><td colspan="4">${stateBox("vacio", "Todavía no se le mandó ningún mensaje.", "Acá aparecen los correos y WhatsApp de Mensajería.")}</td></tr>`;
        return;
      }
      cont.innerHTML = data.envios.map(e => {
        const [texto, tono] = CHIP_ENVIO[e.estado] || [e.estado, "chip-neutro"];
        const fecha = e.fecha ? String(e.fecha).replace(" ", "T") : null;
        return `<tr>
          <td>${fmtFecha(fecha)}<span class="dato-secundario">${fmtHora(fecha)}</span></td>
          <td>${escHtml(e.titulo)}${e.error ? `<span class="dato-secundario">${escHtml(e.error)}</span>` : ""}</td>
          <td><span class="chip chip-neutro">${e.canal === "whatsapp" ? "WhatsApp" : "Correo"}</span></td>
          <td><span class="chip ${tono}"><span class="dot"></span>${escHtml(texto)}</span></td>
        </tr>`;
      }).join("");
    }

    async function cargarMensajes() {
      const cont = document.getElementById("mensajes-contenido");
      cont.innerHTML = `<tr><td colspan="4">${stateBox("cargando", "Cargando…", "Trayendo los mensajes del alumno.")}</td></tr>`;
      try {
        const res = await authFetch(urlMensajes);
        if (!res) return;
        if (!res.ok) throw new Error();
        pintarMensajes(await res.json());
      } catch {
        cont.innerHTML = `<tr><td colspan="4">${stateBox("error", "No se pudieron cargar los mensajes.", "Volvé a intentar.", { accion: "reintentar", texto: "Reintentar" })}</td></tr>`;
      }
    }
    document.getElementById("mensajes-contenido").addEventListener("click", e => {
      if (e.target.closest("[data-accion=reintentar]")) cargarMensajes();
    });

    interruptor.addEventListener("change", async () => {
      const recibe = interruptor.checked;
      if (!recibe) {
        const ok = await showConfirm(
          "No se le va a mandar ningún aviso por correo ni por WhatsApp desde Mensajería, aunque quede dentro de un grupo. Los comprobantes de pago le siguen llegando.",
          "Dejar de mandarle mensajes", { aceptar: "No mandarle más" });
        if (!ok) { interruptor.checked = true; return; }
      }
      interruptor.disabled = true;
      try {
        const token = (document.cookie.split("; ").find(c => c.startsWith("csrftoken=")) || "").split("=")[1] || "";
        const res = await authFetch(urlMensajes, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": decodeURIComponent(token) },
          body: JSON.stringify({ recibe }),
        });
        if (!res) return;
        if (!res.ok) throw new Error();
        pintarMensajes(await res.json());
        showAlert(recibe ? "Listo. Vuelve a recibir mensajes." : "Listo. No se le van a mandar más mensajes.", "success");
      } catch {
        interruptor.checked = !recibe;
        interruptor.disabled = false;
        showAlert("No se pudo guardar el cambio. Volvé a intentar.", "error");
      }
    });

    // auth.js y script.js se cargan en base.html después del bloque content
    cargarHistorial(); cargarMensajes();  // el script va al final de la página
  })();

  // ---- Beca por cursada (COB-22): solo Administración y Secretaría ----
  (function () {
    const rol = localStorage.getItem("sigeco_rol");
    if (rol !== "ADMIN" && rol !== "SECRETARIA") return;
    const modal = document.getElementById("modalBeca");
    const input = document.getElementById("becaPorcentaje");
    const error = document.getElementById("error-becaPorcentaje");
    let carreraId = null;
    abrirBeca = (id, nombre, beca) => {
      carreraId = id;
      document.getElementById("becaTitulo").textContent = `Beca en ${nombre}`;
      input.value = (beca || "0").replace(",", ".");
      error.textContent = ""; input.classList.remove("is-invalid");
      modal.style.display = "flex";
      setTimeout(() => input.focus(), 50);
    };
    const cerrar = () => { modal.style.display = "none"; carreraId = null; };
    document.getElementById("btnCancelarBeca").addEventListener("click", cerrar);
    document.getElementById("formBeca").addEventListener("submit", async ev => {
      ev.preventDefault();
      const valor = parseFloat(String(input.value).replace(",", "."));
      if (isNaN(valor) || valor < 0 || valor > 100) {
        error.textContent = "Cargá un porcentaje de 0 a 100."; input.classList.add("is-invalid"); return;
      }
      const liberar = botonOcupado(document.getElementById("btnGuardarBeca"), "Guardando…");
      try {
        const resp = await authFetch(`${window.API_BASE}/api/carreras-cursadas/${alumnoId}/${carreraId}/`, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ beca_porcentaje: valor }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) { error.textContent = data.error || "No se pudo guardar la beca."; return; }
        cerrar();
        showAlert("Listo. " + (data.mensaje || "Beca guardada."), "success");
        setTimeout(() => window.location.reload(), 1200);
      } catch (e) {
        error.textContent = "No se pudo conectar con el servidor.";
      } finally {
        liberar();
      }
    });
  })();
})();
