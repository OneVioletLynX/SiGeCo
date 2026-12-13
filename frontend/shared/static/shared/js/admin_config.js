// Admin config: lógica de la pantalla (antes estaba dentro de la plantilla, NUC-26).
(function () {
  const API = window.API_BASE + "/config/api/";
  const REGEX_COLOR = /^#[0-9A-Fa-f]{6}$/;

  const inputColor       = document.getElementById("inputColor");
  const inputColorPicker = document.getElementById("inputColorPicker");

  // Contraste del color con el blanco (WCAG): el texto de los botones va en
  // blanco sobre este color, y los títulos van en este color sobre blanco.
  // Por debajo de 4,5 a 1 cuesta leerlo. Solo avisa: no impide guardar.
  function contrasteConBlanco(hex) {
    const canal = i => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    };
    const l = 0.2126 * canal(1) + 0.7152 * canal(3) + 0.0722 * canal(5);
    return 1.05 / (l + 0.05);
  }
  const avisoContraste = document.getElementById("avisoContrasteColor");
  function revisarContraste() {
    const color = inputColor.value.trim();
    if (!REGEX_COLOR.test(color)) { avisoContraste.hidden = true; return; }
    const ratio = contrasteConBlanco(color);
    avisoContraste.hidden = ratio >= 4.5;
    avisoContraste.textContent = `Color muy claro (contraste ${ratio.toFixed(1).replace(".", ",")} a 1; lo recomendado es 4,5 o más). ` +
      "El texto blanco de los botones y los títulos en este color se van a leer mal. Probá con un tono más oscuro.";
  }

  inputColorPicker.addEventListener("input", () => {
    inputColor.value = inputColorPicker.value.toUpperCase();
    revisarContraste();
  });
  inputColor.addEventListener("input", () => {
    if (REGEX_COLOR.test(inputColor.value)) inputColorPicker.value = inputColor.value;
    revisarContraste();
  });

  async function mensajeDeError(resp, fallback) {
    try {
      const data = await resp.json();
      return data.error || fallback;
    } catch {
      return `${fallback} (código ${resp.status})`;
    }
  }

  // Backup automático (ADM-06): avisa si está apagado, si falló o si no corrió hoy.
  async function cargarEstadoBackup() {
    const caja = document.getElementById("estadoBackup");
    const resumen = document.getElementById("backupResumen");
    const tabla = document.getElementById("tablaBackups");
    // El aviso solo aparece si hay algo que atender; si todo anda, se muestran las tarjetas.
    const poner = (tono, html) => {
      caja.hidden = false; caja.className = `aviso aviso-${tono}`; caja.innerHTML = `<span>${html}</span>`;
    };
    const tarjeta = (etiqueta, numero, contexto, atencion) => `
      <div class="kpi-card"><p class="etiqueta">${etiqueta}</p>
        <p class="numero${atencion ? " atencion" : ""}">${numero}</p><p class="contexto">${contexto}</p></div>`;
    try {
      const resp = await authFetch(window.API_BASE + "/usuarios/api/backup/estado/");
      if (!resp) return;
      if (!resp.ok) { poner("error", "<strong>No se pudo consultar.</strong> El estado de las copias no está disponible."); return; }
      const e = await resp.json();
      if (!e.activo) {
        poner("aviso", "<strong>Las copias automáticas están desactivadas.</strong> Quien administra el servidor tiene que indicar la carpeta (BACKUP_DIR en el .env del backend). Mientras tanto, descargá una copia a mano.");
        return;
      }
      const ultima = e.ultimas && e.ultimas[0];
      if (!e.ultima_ejecucion) {
        poner("aviso", "<strong>Todavía no se hizo ninguna copia automática.</strong> La primera se hace sola en el día.");
      } else if (e.ok === false) {
        poner("error", `<strong>La última copia automática falló</strong> (${escHtml(e.ultima_ejecucion)}): ${escHtml(e.detalle)}. Descargá una copia a mano y avisá a quien administra el servidor.`);
      } else {
        caja.hidden = true;
      }
      resumen.innerHTML =
        tarjeta("Estado", e.ok === false ? "Con error" : (e.ultima_ejecucion ? "Al día" : "Sin copias"),
                e.ok === false ? "Revisar el aviso de arriba" : "Se hace sola, una vez por día", e.ok === false) +
        tarjeta("Última copia", ultima ? escHtml(ultima.fecha) : "—",
                e.ultima_ejecucion ? `Revisado el ${escHtml(e.ultima_ejecucion)}` : "Todavía no corrió") +
        tarjeta("Copias guardadas", `${e.copias} de ${e.conservar}`, "Las más viejas se borran solas");
      resumen.hidden = false;
      if (e.ultimas && e.ultimas.length) {
        tabla.querySelector("tbody").innerHTML = e.ultimas.map(c =>
          `<tr><td>${escHtml(c.fecha)}</td><td class="num">${escHtml(c.tamano)}</td></tr>`).join("");
        tabla.hidden = false;
      }
      document.getElementById("backupCarpeta").innerHTML =
        ` Las copias automáticas están en <code>${escHtml(e.carpeta)}</code>.`;
    } catch {
      poner("error", "<strong>No se pudo consultar.</strong> Error de conexión.");
    }
  }
  cargarEstadoBackup();

  // Logo (ADM-27)
  const API_LOGO = window.API_BASE + "/config/logo/";
  function mostrarLogo(version) {
    const img = document.getElementById("logoImagen");
    img.hidden = !version;
    document.getElementById("logoVacio").hidden = !!version;
    document.getElementById("btnQuitarLogo").hidden = !version;
    document.getElementById("btnSubirLogo").innerHTML =
      `<span class="material-icons">upload</span> ${version ? "Cambiar logo" : "Subir logo"}`;
    if (version) img.src = `${API_LOGO}?v=${version}`; else img.removeAttribute("src");
  }
  async function refrescarMarca() {
    // La barra de arriba toma el logo nuevo sin recargar la página.
    try {
      const r = await fetch(API);
      if (r.ok) window.aplicarConfigInstituto?.(await r.json());
    } catch { /* se ve en la próxima pantalla */ }
  }
  const inputLogo = document.getElementById("inputLogo");
  const errorLogo = document.getElementById("errorLogo");
  document.getElementById("btnSubirLogo").addEventListener("click", () => inputLogo.click());
  inputLogo.addEventListener("change", async () => {
    const archivo = inputLogo.files[0];
    inputLogo.value = "";
    errorLogo.textContent = "";
    if (!archivo) return;
    if (!["image/png", "image/jpeg"].includes(archivo.type)) { errorLogo.textContent = "Tiene que ser una imagen PNG o JPG."; return; }
    if (archivo.size > 300 * 1024) { errorLogo.textContent = "La imagen pesa más de 300 KB. Achicala y volvé a subirla."; return; }
    const btn = document.getElementById("btnSubirLogo");
    const listo = botonOcupado(btn, "Subiendo…");
    const datos = new FormData();
    datos.append("logo", archivo);
    let version = null;
    try {
      const resp = await authFetch(API_LOGO, { method: "POST", body: datos });
      if (resp && !resp.ok) errorLogo.textContent = await mensajeDeError(resp, "No se pudo subir el logo.");
      else if (resp) version = (await resp.json()).logo_version;
    } catch {
      errorLogo.textContent = "No se pudo subir el logo: error de conexión.";
    }
    listo();
    if (version) {
      mostrarLogo(version);
      refrescarMarca();
      showAlert("Logo actualizado.", "success");
    }
  });
  document.getElementById("btnQuitarLogo").addEventListener("click", async () => {
    const ok = await showConfirm("Vuelve a verse el ícono de siempre en la barra y en los PDF.", "Quitar el logo", { aceptar: "Quitar", peligro: true });
    if (!ok) return;
    const resp = await authFetch(API_LOGO, { method: "DELETE" }).catch(() => null);
    if (!resp || !resp.ok) { showAlert("No se pudo quitar el logo.", "error"); return; }
    mostrarLogo(null);
    refrescarMarca();
    showAlert("Logo quitado.", "success");
  });

  async function cargarConfig() {
    try {
      const resp = await fetch(API);
      const data = await resp.json();
      document.getElementById("inputNombre").value = data.nombre || "";
      const color = data.color_primario || "#053D4E";
      inputColor.value = color.toUpperCase();
      if (REGEX_COLOR.test(color)) inputColorPicker.value = color;
      revisarContraste();
      document.getElementById("inputEmailContacto").value = data.email_contacto || "";
      document.getElementById("inputTelefono").value      = data.telefono || "";
      document.getElementById("inputSitioWeb").value      = data.sitio_web || "";
      document.getElementById("inputDireccion").value     = data.direccion || "";
      mostrarLogo(data.logo_version);
    } catch {
      showAlert("No se pudo cargar la configuración.", "error");
    }
  }

  function marcar(id, msg) {
    const campo = document.getElementById(id).closest(".field");
    campo.classList.toggle("has-error", !!msg);
    document.getElementById("error-" + id).textContent = msg || "";
  }

  document.getElementById("formConfig").addEventListener("submit", async e => {
    e.preventDefault();
    const nombre = document.getElementById("inputNombre").value.trim();
    const color  = inputColor.value.trim().toUpperCase();
    const email  = document.getElementById("inputEmailContacto").value.trim();
    const btn    = document.getElementById("btnGuardar");

    marcar("inputNombre", nombre ? "" : "Escribí el nombre del instituto.");
    marcar("inputColor", REGEX_COLOR.test(color) ? "" : "Escribí el color como #RRGGBB, por ejemplo #053D4E, o elegilo en el cuadro.");
    marcar("inputEmailContacto", !email || /^\S+@\S+\.\S+$/.test(email) ? "" : "Revisá el correo: falta la @ o el dominio.");
    if (document.querySelector("#formConfig .field.has-error")) return;

    const liberar = botonOcupado(btn, "Guardando…");

    try {
      const resp = await authFetch(API, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nombre, color_primario: color,
          email_contacto: document.getElementById("inputEmailContacto").value.trim(),
          telefono:       document.getElementById("inputTelefono").value.trim(),
          sitio_web:      document.getElementById("inputSitioWeb").value.trim(),
          direccion:      document.getElementById("inputDireccion").value.trim(),
        }),
      });
      if (!resp) return;
      if (!resp.ok) {
        showAlert(await mensajeDeError(resp, "No se pudo guardar la configuración."), "error");
        return;
      }

      // Barra superior y caché de la pestaña con lo guardado (ERR-036):
      // sin esto, la próxima pantalla volvía a mostrar el nombre viejo.
      const guardado = await resp.json().catch(() => null);
      window.aplicarConfigInstituto(guardado && guardado.nombre ? guardado : { nombre, color_primario: color });

      showAlert("Listo. Configuración guardada.", "success");
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  document.getElementById("btnBackup").addEventListener("click", async () => {
    const liberar = botonOcupado(document.getElementById("btnBackup"), "Generando…");
    try {
      const resp = await authFetch(window.API_BASE + "/usuarios/api/backup/");
      if (!resp) return;
      if (!resp.ok) {
        showAlert(await mensajeDeError(resp, "No se pudo generar la copia."), "error");
        return;
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      // El nombre lo pone el servidor con la hora local (toISOString daba UTC)
      const nombre = /filename="([^"]+)"/.exec(resp.headers.get("Content-Disposition") || "");
      a.download = nombre ? nombre[1] : `sigeco_backup_${hoyISO()}.sql`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showAlert("Listo. Copia descargada.", "success");
      cargarEstadoBackup();
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  cargarConfig();

  // ===== Cobros: vencimiento, ciclo y deuda histórica (COB-23) =====
  (function () {
    const API_PARAM = window.API_BASE + "/ctacte/parametros/";
    const form = document.getElementById("formCobros");
    if (!form) return;
    const $ = id => document.getElementById(id);
    const campos = ["inputDiaVencimiento", "inputHistorica", "inputMesFin"];
    const limpiar = () => campos.forEach(id => { $("error-" + id).textContent = ""; $(id).classList.remove("is-invalid"); });
    const marcar = (id, msg) => { $("error-" + id).textContent = msg; $(id).classList.add("is-invalid"); };

    async function cargar() {
      try {
        const resp = await authFetch(API_PARAM);
        if (!resp.ok) throw new Error();
        const p = await resp.json();
        $("inputDiaVencimiento").value = p.dia_vencimiento;
        $("inputMesInicio").value = p.mes_inicio_ciclo;
        $("inputMesFin").value = p.mes_fin_ciclo;
        $("inputHistorica").value = p.anio_deuda_historica ?? "";
      } catch (e) {
        showAlert("No se pudieron cargar los datos de cobros.", "error");
      }
    }

    form.addEventListener("submit", async ev => {
      ev.preventDefault();
      limpiar();
      const dia = parseInt($("inputDiaVencimiento").value, 10);
      const inicio = parseInt($("inputMesInicio").value, 10);
      const fin = parseInt($("inputMesFin").value, 10);
      const historica = $("inputHistorica").value.trim();
      let ok = true;
      if (!(dia >= 1 && dia <= 28)) { marcar("inputDiaVencimiento", "Elegí un día del 1 al 28."); ok = false; }
      if (inicio > fin) { marcar("inputMesFin", "El ciclo tiene que terminar después de empezar."); ok = false; }
      if (historica && !(parseInt(historica, 10) < new Date().getFullYear())) { marcar("inputHistorica", "Tiene que ser un año anterior al actual."); ok = false; }
      if (!ok) return;
      const btn = $("btnGuardarCobros");
      btn.disabled = true;
      try {
        const resp = await authFetch(API_PARAM, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dia_vencimiento: dia, mes_inicio_ciclo: inicio, mes_fin_ciclo: fin, anio_deuda_historica: historica || null }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) { showAlert(data.error || "No se pudieron guardar los datos de cobros.", "error"); return; }
        showAlert("Listo. Datos de cobros guardados.", "success");
      } catch (e) {
        showAlert("No se pudo conectar con el servidor.", "error");
      } finally {
        btn.disabled = false;
      }
    });

    cargar();
  })();
})();


// ---- Motivos de baja (ALU-22) ----
(function () {
  const API = window.API_BASE + "/api/motivos-baja/";
  const cuerpo = document.querySelector("#tablaMotivos tbody");
  if (!cuerpo) return;
  const esc = t => window.escHtml(t);

  async function cargar() {
    const r = await authFetch(`${API}?todos=1`);
    if (!r || !r.ok) { cuerpo.innerHTML = `<tr><td colspan="3">${stateBox("error", "No se pudieron cargar los motivos.")}</td></tr>`; return; }
    const motivos = await r.json();
    cuerpo.innerHTML = motivos.length ? motivos.map(m => `
      <tr>
        <td>${esc(m.descripcion)}</td>
        <td><span class="chip ${m.activo ? "chip-ok" : "chip-neutro"}"><span class="dot"></span>${m.activo ? "Activado" : "Desactivado"}</span></td>
        <td class="acciones-fila">
          <button type="button" class="icon-btn" data-accion="renombrar" data-id="${m.id}" data-texto="${esc(m.descripcion)}" title="Renombrar" aria-label="Renombrar ${esc(m.descripcion)}"><span class="material-icons">edit</span></button>
          <button type="button" class="icon-btn" data-accion="activo" data-id="${m.id}" data-activo="${m.activo}" title="${m.activo ? "Desactivar" : "Activar"}" aria-label="${m.activo ? "Desactivar" : "Activar"} ${esc(m.descripcion)}"><span class="material-icons">${m.activo ? "block" : "check_circle"}</span></button>
          ${m.en_uso ? `<button type="button" class="icon-btn" disabled title="No se puede borrar: ya se usó en alguna baja. Se puede desactivar." aria-label="No se puede borrar ${esc(m.descripcion)}: ya se usó"><span class="material-icons">delete</span></button>` : `<button type="button" class="icon-btn peligro" data-accion="borrar" data-id="${m.id}" data-texto="${esc(m.descripcion)}" title="Borrar" aria-label="Borrar ${esc(m.descripcion)}"><span class="material-icons">delete</span></button>`}
        </td>
      </tr>`).join("") : `<tr><td colspan="3">${stateBox("vacio", "No hay motivos cargados.")}</td></tr>`;
  }

  async function enviar(url, metodo, cuerpoJson) {
    const r = await authFetch(url, { method: metodo, headers: { "Content-Type": "application/json" },
                                     body: cuerpoJson ? JSON.stringify(cuerpoJson) : undefined });
    if (!r) return null;
    const d = r.status === 204 ? {} : await r.json().catch(() => ({}));
    if (!r.ok) { showAlert(d.error || d.descripcion || "No se pudo guardar el motivo.", "error"); return null; }
    return d;
  }

  cuerpo.addEventListener("click", async e => {
    const btn = e.target.closest("button[data-accion]");
    if (!btn) return;
    const url = `${API}${btn.dataset.id}/`;
    if (btn.dataset.accion === "renombrar") {
      const fila = btn.closest("tr");
      const celda = fila.cells[0];
      celda.innerHTML = `<input type="text" class="form-control" maxlength="60" value="${esc(btn.dataset.texto)}" aria-label="Nuevo nombre del motivo">`;
      const input = celda.querySelector("input");
      input.focus();
      let hecho = false;  // Enter y el blur posterior no tienen que guardar dos veces
      const guardar = async () => {
        if (hecho) return;
        hecho = true;
        const texto = input.value.trim();
        if (texto && texto !== btn.dataset.texto && await enviar(url, "PATCH", { descripcion: texto })) showAlert("Listo. Motivo renombrado.", "success");
        cargar();
      };
      input.addEventListener("keydown", ev => { if (ev.key === "Enter") guardar(); if (ev.key === "Escape") { hecho = true; cargar(); } });
      input.addEventListener("blur", guardar, { once: true });
    } else if (btn.dataset.accion === "activo") {
      if (await enviar(url, "PATCH", { activo: btn.dataset.activo !== "true" })) cargar();
    } else if (btn.dataset.accion === "borrar") {
      const ok = await showConfirm(`Vas a borrar el motivo "${btn.dataset.texto}". No se usó nunca.`, "Borrar motivo", { aceptar: "Borrar", peligro: true });
      if (ok && await enviar(url, "DELETE")) { showAlert("Listo. Motivo borrado.", "success"); cargar(); }
    }
  });

  document.getElementById("formMotivo").addEventListener("submit", async e => {
    e.preventDefault();
    const input = document.getElementById("inputMotivo");
    const error = document.getElementById("error-inputMotivo");
    error.textContent = "";
    const texto = input.value.trim();
    if (!texto) { error.textContent = "Escribí el motivo."; input.focus(); return; }
    const r = await authFetch(API, { method: "POST", headers: { "Content-Type": "application/json" },
                                     body: JSON.stringify({ descripcion: texto }) });
    if (!r) return;
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { error.textContent = d.descripcion || d.error || "No se pudo agregar."; return; }
    input.value = "";
    showAlert("Listo. Motivo agregado.", "success");
    cargar();
  });

  cargar();
})();
