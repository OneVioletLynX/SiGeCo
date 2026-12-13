// Caja del día: cobros cargados en una fecha, totales por método de pago y
// por persona, y anulaciones hechas ese día. Se imprime con el navegador.
document.addEventListener("DOMContentLoaded", () => {
  if (!getToken()) { logout(); return; }

  const API = window.API_BASE;
  const $ = id => document.getElementById(id);
  const esc = escHtml;
  const recibo = n => (n ? String(n).padStart(8, "0") : "—");
  const metodoTexto = d => (!d || /no especificado/i.test(d) ? "—" : d);
  const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

  $("fecha").max = hoyISO();
  $("fecha").value = hoyISO();

  function filaTotal(etiqueta, cantidad, total) {
    return `<tr class="cobros-caja-total"><td>${etiqueta}</td><td class="num">${cantidad}</td><td class="num">${fmtImporte(total)}</td></tr>`;
  }

  async function cargar() {
    const fecha = $("fecha").value || hoyISO();
    const cobrador = $("cobrador").value;
    $("cajaContenido").classList.add("oculto");
    $("estado").innerHTML = stateBox("cargando", "Cargando…", "Trayendo la caja del día.");

    const p = new URLSearchParams({ fecha });
    if (cobrador) p.set("cobrador", cobrador);
    const resp = await authFetch(`${API}/ctacte/caja/?${p}`);
    if (!resp) return;
    if (!resp.ok) {
      $("estado").innerHTML = stateBox("error", "No se pudo cargar la caja", "El servidor no respondió bien.", { accion: "reintentar", texto: "Reintentar" });
      return;
    }
    const data = await resp.json();

    // El filtro "Cobrado por" ofrece a quienes cobraron ese día
    const sel = $("cobrador");
    sel.length = 1;
    data.cobradores.forEach(n => sel.add(new Option(n, n)));
    if (cobrador && !data.cobradores.includes(cobrador)) sel.add(new Option(cobrador, cobrador));
    sel.value = cobrador;

    $("encabezadoImpresion").textContent =
      `Caja del ${fmtFecha(data.fecha)}${cobrador ? ` · Cobrado por ${cobrador}` : ""} · Impreso el ${fmtFecha(new Date())} a las ${fmtHora(new Date())}`;

    if (!data.pagos.length && !data.anulaciones.length) {
      $("estado").innerHTML = stateBox("vacio", `No hay cobros el ${fmtFecha(data.fecha)}`,
        cobrador ? `${cobrador} no registró cobros ese día.` : "Ese día no se registró ningún cobro.");
      return;
    }
    $("estado").innerHTML = "";
    $("cajaContenido").classList.remove("oculto");

    $("kpiCantidad").textContent = data.cantidad;
    $("kpiCantidadContexto").textContent = fmtFecha(data.fecha);
    $("kpiTotal").textContent = fmtImporte(data.total);
    const totalAnulado = data.anulaciones.reduce((s, a) => s + a.importe, 0);
    $("kpiAnulaciones").textContent = data.anulaciones.length;
    $("kpiAnulaciones").classList.toggle("atencion", data.anulaciones.length > 0);
    $("kpiAnulacionesContexto").textContent = data.anulaciones.length ? `Por ${fmtImporte(totalAnulado)}` : "Ninguna";

    $("porMetodo").innerHTML = data.por_metodo.map(m =>
      `<tr><td>${esc(metodoTexto(m.metodo))}</td><td class="num">${m.cantidad}</td><td class="num">${fmtImporte(m.total)}</td></tr>`
    ).join("") + filaTotal("Total", data.cantidad, data.total);

    $("porCobrador").innerHTML = data.por_cobrador.map(c =>
      `<tr><td>${esc(c.cobrador)}</td><td class="num">${c.cantidad}</td><td class="num">${fmtImporte(c.total)}</td></tr>`
    ).join("") + filaTotal("Total", data.cantidad, data.total);

    $("pagos").innerHTML = data.pagos.length
      ? data.pagos.map(pago => `
        <tr class="${pago.anulado ? "fila-apagada" : ""}">
          <td>${esc(pago.hora)}</td>
          <td>${recibo(pago.nro_recibo)}</td>
          <td>${esc(pago.alumno)}${pago.anulado ? ' <span class="chip chip-error"><span class="dot"></span>Anulado</span>' : ""}${pago.fecha_pago ? `<span class="dato-secundario">Pago con fecha ${esc(pago.fecha_pago)}</span>` : ""}</td>
          <td>${esc(metodoTexto(pago.metodo))}${pago.nro_comprobante ? `<span class="dato-secundario">N.º ${esc(pago.nro_comprobante)}</span>` : ""}</td>
          <td>${esc(pago.registrado_por || "—")}</td>
          <td class="num"><strong class="tachado">${fmtImporte(pago.importe)}</strong></td>
        </tr>`).join("")
      : `<tr><td colspan="6">${stateBox("vacio", "Sin cobros este día", "Solo hubo anulaciones.")}</td></tr>`;

    $("bloqueAnulaciones").classList.toggle("oculto", !data.anulaciones.length);
    $("anulaciones").innerHTML = data.anulaciones.map(a => `
      <tr>
        <td>${recibo(a.nro_recibo)}</td>
        <td>${esc(a.alumno)}</td>
        <td>${esc(a.motivo || "—")}</td>
        <td>${esc(a.anulado_por || "—")}</td>
        <td class="num">${fmtImporte(a.importe)}</td>
      </tr>`).join("");
  }

  $("estado").addEventListener("click", e => {
    if (e.target.closest("[data-accion='reintentar']")) cargar();
  });
  $("fecha").addEventListener("change", () => { $("cobrador").value = ""; cargar(); });
  $("cobrador").addEventListener("change", cargar);
  $("btnHoy").addEventListener("click", () => { $("fecha").value = hoyISO(); $("cobrador").value = ""; cargar(); });
  $("btnImprimir").addEventListener("click", () => window.print());

  cargar();
});
