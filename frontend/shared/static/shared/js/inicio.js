// Inicio: tablero de entrada. Muestra lo de hoy y del mes según los permisos
// del rol, accesos rápidos y (solo ADMIN) la actividad reciente.
(function () {
  const API = window.API_BASE + "";
  const permisos = JSON.parse(localStorage.getItem("sigeco_permisos") || "[]");
  const puede = s => permisos.includes(s);
  const $ = id => document.getElementById(id);

  // Lo que depende del permiso se muestra recién acá (sale oculto del HTML).
  document.querySelectorAll("[data-permiso]").forEach(el => {
    if (puede(el.dataset.permiso)) el.classList.remove("oculto");
  });

  // ---- Encabezado ----
  const nombre = (localStorage.getItem("sigeco_nombre") || "").trim().split(/\s+/)[0];
  if (nombre) $("inicioSaludo").textContent = `Hola, ${nombre}`;
  const fecha = new Date().toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  $("inicioFecha").textContent = fecha.charAt(0).toUpperCase() + fecha.slice(1) + ".";

  const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

  // ---- Este mes (los tres roles) ----
  async function cargarMes() {
    try {
      const resp = await authFetch(`${API}/ctacte/resumen-mes/`);
      if (!resp) return;
      if (!resp.ok) throw new Error(resp.status);
      const d = await resp.json();
      $("tituloMes").textContent = `Este mes: ${d.mes} ${d.anio}`;

      if (!d.ya_generadas) {
        $("kpiPagadas").textContent = "—";
        $("kpiPendientes").textContent = "—";
        $("kpiPagadasContexto").textContent = "Todavía no hay cuotas de este mes";
        $("kpiPendientesContexto").textContent = !d.es_mes_de_cuota ? "En enero y febrero no se cobran cuotas"
          : d.hay_cursadas ? "Se generan solas cada día" : "Todavía no hay alumnos cursando";
        if (d.es_mes_de_cuota && d.hay_cursadas) {
          $("avisoCuotasTexto").innerHTML = `<strong>Atención.</strong> Las cuotas de ${escHtml(d.mes)} todavía no se generaron. ` +
            "El sistema las genera solo cada día; si siguen sin aparecer, se pueden generar desde el Listado de Cobros.";
          $("avisoCuotas").hidden = false;
        }
      } else {
        $("kpiPagadas").textContent = `${d.cuotas_pagadas} de ${d.cuotas_total}`;
        const pct = d.cuotas_total ? Math.round(d.cuotas_pagadas * 100 / d.cuotas_total) : 0;
        $("kpiPagadasContexto").textContent = `${pct} % de las cuotas del mes`;
        const pend = $("kpiPendientes");
        pend.textContent = d.cuotas_pendientes;
        // Se cuentan las vencidas cuota por cuota: la primera cuota de quien se
        // inscribió pasado el vencimiento vence el mes siguiente.
        const venc = d.cuotas_vencidas || 0, enTermino = d.cuotas_pendientes - venc;
        pend.classList.toggle("atencion", venc > 0);
        $("kpiPendientesContexto").textContent =
          !d.cuotas_pendientes ? "Todas pagadas"
          : !venc ? "Todavía en término"
          : !enTermino ? "Ya vencidas: llevan recargo"
          : `${venc} ${venc === 1 ? "vencida" : "vencidas"} y ${enTermino} en término`;
      }

      if (d.es_mes_de_cuota) {
        $("kpiVencimiento").textContent = fmtFecha(d.vencimiento);
        const dias = Math.round((new Date(d.vencimiento + "T00:00:00") - new Date(hoyISO() + "T00:00:00")) / 86400000);
        $("kpiVencimientoContexto").textContent = d.vencidas
          ? `Ya venció; la próxima vence el ${fmtFecha(d.proximo_vencimiento)}`
          : dias === 0 ? "Vence hoy" : `Faltan ${plural(dias, "día", "días")}`;
      } else {
        $("kpiVencimiento").textContent = "—";
        $("kpiVencimientoContexto").textContent = `Las cuotas se cobran ${d.ciclo || "de marzo a diciembre"}`;
      }
    } catch (err) {
      $("kpiPagadasContexto").textContent = "No se pudo cargar el resumen del mes";
    }
  }

  // ---- Hoy y lo cobrado en el mes (solo Cobros) ----
  async function cargarCobros() {
    try {
      const resp = await authFetch(`${API}/ctacte/resumen-hoy/`);
      if (!resp) return;
      if (!resp.ok) throw new Error(resp.status);
      const d = await resp.json();
      $("kpiRecaudadoHoy").textContent = fmtImporte(d.recaudado_hoy);
      $("kpiCobrosHoy").textContent = d.cobros_hoy ? `${plural(d.cobros_hoy, "cobro", "cobros")}; ver la caja del día` : "Sin cobros todavía; ver la caja";
      $("kpiDeudoresVencidos").textContent = d.deudores_vencidos;
      $("kpiDeudoresAlDia").textContent = d.deudores_al_dia;
      $("kpiRecaudadoMes").textContent = fmtImporte(d.recaudado_mes);
      $("kpiCobrosMes").textContent = `${plural(d.cobros_mes, "cobro", "cobros")}, sin contar anulados`;
    } catch (err) {
      $("kpiCobrosHoy").textContent = "No se pudo cargar";
      $("kpiCobrosMes").textContent = "No se pudo cargar";
    }
  }

  // ---- Actividad reciente (solo ADMIN: /api/auditoria/ es de administración) ----
  const ICONOS = {
    ALTA:         { icono: "add_circle",    tono: "ok" },
    MODIFICACION: { icono: "edit",          tono: "info" },
    BAJA:         { icono: "remove_circle", tono: "error" },
    COBRO:        { icono: "payments",      tono: "ok" },
    ANULACION:    { icono: "money_off",     tono: "error" },
  };

  function cuando(iso) {
    const fecha = new Date(iso);
    const diff = Math.floor((Date.now() - fecha) / 1000);
    if (diff < 60) return "hace un momento";
    if (diff < 3600) return `hace ${Math.floor(diff / 60)} min`;
    if (fmtFecha(iso) === fmtFecha(new Date())) return `hoy, ${fmtHora(iso)}`;
    return `${fmtFecha(iso)}, ${fmtHora(iso)}`;
  }

  async function cargarActividad() {
    const lista = $("activityFeed"), estado = $("activityEstado");
    estado.innerHTML = stateBox("cargando", "Cargando…", "Trayendo la actividad reciente.");
    try {
      const resp = await authFetch(`${API}/api/auditoria/?limit=8&sin_ingresos=1`);
      if (!resp) return;
      if (!resp.ok) throw new Error(resp.status);
      const registros = (await resp.json()).resultados || [];
      lista.innerHTML = registros.map(r => {
        const cfg = ICONOS[r.accion] || { icono: "history", tono: "neutro" };
        const meta = [r.usuario_nombre, cuando(r.fecha)].filter(Boolean).map(escHtml).join(" · ");
        return `<li class="feed-item">
          <span class="feed-icono tono-${cfg.tono}"><span class="material-icons">${cfg.icono}</span></span>
          <div class="feed-cuerpo"><p class="feed-texto">${escHtml(r.descripcion)}</p><p class="feed-meta">${meta}</p></div>
        </li>`;
      }).join("");
      estado.innerHTML = registros.length ? "" : stateBox("vacio", "Sin actividad", "Todavía no hay movimientos registrados.");
    } catch (err) {
      estado.innerHTML = stateBox("error", "No se pudo cargar", "No se pudo traer la actividad reciente.", { accion: "reintentar", texto: "Reintentar" });
    }
  }
  $("activityEstado").addEventListener("click", e => {
    if (e.target.closest('[data-accion="reintentar"]')) cargarActividad();
  });

  cargarMes();
  if (puede("cobros")) cargarCobros();
  if (puede("administracion")) cargarActividad();
})();
