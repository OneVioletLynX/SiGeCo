// Ficha del alumno: documentación (ALU-28). PDF o imágenes que se suben,
// se ven y se borran (borrar: Administración y Secretaría).
(function () {
  const raiz = document.querySelector(".ficha-page");
  if (!raiz) return;
  const API = `${window.API_BASE}/api/alumnos/${raiz.dataset.alumno}/documentos/`;
  const $ = id => document.getElementById(id);
  const tbody = $("documentos-contenido");
  const fila = html => `<tr><td colspan="4">${html}</td></tr>`;
  const modal = $("modalDocumento");
  let puedeBorrar = false;
  let documentos = [];

  const tamanio = n => n >= 1048576 ? `${(n / 1048576).toFixed(1).replace(".", ",")} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;

  async function cargar() {
    tbody.innerHTML = fila(stateBox("cargando", "Cargando…", "Trayendo la documentación."));
    try {
      const resp = await authFetch(API);
      if (!resp) return;
      if (!resp.ok) throw new Error();
      const data = await resp.json();
      puedeBorrar = data.puede_borrar;
      documentos = data.documentos;
      $("documentoTipo").innerHTML = '<option value="">Elegí…</option>' +
        data.tipos.map(t => `<option value="${escHtml(t.valor)}">${escHtml(t.texto)}</option>`).join("");
      if (!documentos.length) {
        tbody.innerHTML = fila(stateBox("vacio", "Sin documentación cargada.", "Subí el DNI, el título secundario o constancias con Agregar documento."));
        return;
      }
      tbody.innerHTML = documentos.map(d => `
        <tr>
          <td>${escHtml(d.tipo_texto)}${d.descripcion ? ` · ${escHtml(d.descripcion)}` : ""}<span class="dato-secundario">${escHtml(d.nombre)}</span></td>
          <td class="num">${tamanio(d.tamanio)}</td>
          <td>${fmtFecha(d.fecha)}<span class="dato-secundario">${escHtml(d.subido_por)}</span></td>
          <td class="acciones-fila">
            <button type="button" class="icon-btn" data-ver="${d.id}" title="Ver" aria-label="Ver ${escHtml(d.tipo_texto)}"><span class="material-icons">visibility</span></button>
            <button type="button" class="icon-btn" data-bajar="${d.id}" title="Descargar" aria-label="Descargar ${escHtml(d.tipo_texto)}"><span class="material-icons">download</span></button>
            ${puedeBorrar ? `<button type="button" class="icon-btn" data-borrar="${d.id}" title="Borrar" aria-label="Borrar ${escHtml(d.tipo_texto)}"><span class="material-icons">delete</span></button>` : ""}
          </td>
        </tr>`).join("");
    } catch {
      tbody.innerHTML = fila(stateBox("error", "No se pudo cargar la documentación.", "Revisá la conexión y volvé a intentar.", { accion: "reintentar-docs", texto: "Reintentar" }));
    }
  }

  async function ver(id) {
    // Se pide con la sesión y se abre en otra pestaña (no hay dirección pública)
    const pestaña = window.open("", "_blank");
    try {
      const resp = await authFetch(`${API}${id}/`);
      if (!resp || !resp.ok) throw new Error();
      const url = URL.createObjectURL(await resp.blob());
      if (pestaña) pestaña.location.href = url; else window.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch {
      if (pestaña) pestaña.close();
      showAlert("No se pudo abrir el documento.", "error");
    }
  }

  async function borrar(id, boton) {
    const d = documentos.find(x => String(x.id) === String(id));
    const ok = await showConfirm(`Se borra ${d ? `"${d.nombre}" (${d.tipo_texto})` : "el documento"} y no se puede recuperar.`,
                                 "Borrar documento", { aceptar: "Borrar documento" });
    if (!ok) return;
    const liberar = botonOcupado(boton, "…");
    try {
      const resp = await authFetch(`${API}${id}/`, { method: "DELETE" });
      if (!resp) return;
      if (resp.ok) { showAlert("Listo. Documento borrado.", "success"); cargar(); }
      else showAlert((await resp.json().catch(() => ({}))).error || "No se pudo borrar el documento.", "error");
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  }

  tbody.addEventListener("click", e => {
    if (e.target.closest("[data-accion=reintentar-docs]")) { cargar(); return; }
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.ver) ver(b.dataset.ver);
    if (b.dataset.bajar) {
      const d = documentos.find(x => String(x.id) === b.dataset.bajar);
      descargarArchivo(`${API}${b.dataset.bajar}/?descargar=1`, d ? d.nombre : "documento", b);
    }
    if (b.dataset.borrar) borrar(b.dataset.borrar, b);
  });

  // ---- Modal para subir ----
  function limpiar() {
    ["documentoTipo", "documentoArchivo"].forEach(id => {
      $(id).closest(".field").classList.remove("has-error");
      $("error-" + id).textContent = "";
    });
  }
  function marcar(id, msg) { $(id).closest(".field").classList.add("has-error"); $("error-" + id).textContent = msg; }
  const cerrar = () => { modal.style.display = "none"; };
  $("btnAgregarDocumento").addEventListener("click", () => {
    $("formDocumento").reset();
    limpiar();
    modal.style.display = "flex";
    setTimeout(() => $("documentoTipo").focus(), 50);
  });
  $("btnCancelarDocumento").addEventListener("click", cerrar);
  modal.addEventListener("click", e => { if (e.target === modal) cerrar(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && modal.style.display === "flex") cerrar(); });

  $("formDocumento").addEventListener("submit", async e => {
    e.preventDefault();
    limpiar();
    const tipo = $("documentoTipo").value;
    const archivo = $("documentoArchivo").files[0];
    let ok = true;
    if (!tipo) { marcar("documentoTipo", "Elegí qué documento es."); ok = false; }
    if (!archivo) { marcar("documentoArchivo", "Elegí el archivo."); ok = false; }
    else if (!/\.(pdf|jpe?g|png)$/i.test(archivo.name)) { marcar("documentoArchivo", "Solo PDF, JPG o PNG."); ok = false; }
    else if (archivo.size > 5 * 1048576) { marcar("documentoArchivo", "Pesa más de 5 MB."); ok = false; }
    if (!ok) return;

    const datos = new FormData();
    datos.append("archivo", archivo);
    datos.append("tipo", tipo);
    datos.append("descripcion", $("documentoDescripcion").value.trim());
    const liberar = botonOcupado($("btnGuardarDocumento"), "Subiendo…");
    try {
      const resp = await authFetch(API, { method: "POST", body: datos });
      if (!resp) return;
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        const campos = { archivo: "documentoArchivo", tipo: "documentoTipo" };
        Object.entries(data.errores || {}).forEach(([k, msg]) => campos[k] && marcar(campos[k], msg));
        if (!data.errores) showAlert(data.error || "No se pudo subir el documento.", "error");
        return;
      }
      cerrar();
      showAlert("Listo. Documento agregado.", "success");
      cargar();
    } catch {
      showAlert("No se pudo conectar con el servidor.", "error");
    } finally {
      liberar();
    }
  });

  cargar();
})();
