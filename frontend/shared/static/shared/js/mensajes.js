// ==========================================
// Mensajería — pantalla con los componentes de design.md
// ==========================================
(() => {
"use strict";

const BASE_API = window.API_BASE;
const API = `${BASE_API}/mensajes/api/`;
const BUSCAR_ALUMNOS = `${BASE_API}/api/alumnos/?search=`;
const BUSCAR_CARRERAS = `${BASE_API}/api/carreras/?search=`;
const BUSCAR_LOCALIDADES = `${BASE_API}/api/localidades/buscar/?search=`;

function getCookie(name) {
    const v = document.cookie.split("; ").find(row => row.startsWith(name + "="));
    return v ? decodeURIComponent(v.split("=")[1]) : null;
}
const CSRF = () => ({ "X-CSRFToken": getCookie("csrftoken") || "" });
const JSON_HEADERS = () => ({ "Content-Type": "application/json", ...CSRF() });

const esc = window.escHtml;
const $ = id => document.getElementById(id);

// Texto con el que arranca un mensaje nuevo: el saludo lo escribe quien
// redacta (MSJ-01), con el dato del alumno ya puesto.
const SALUDO_INICIAL = "Hola {{ nombre }}:\n\n";

// Aviso de deuda (MSJ-10): el sistema arma el texto y los destinatarios;
// quien opera lo revisa y lo envía.
const AVISO_DEUDA = {
    asunto: "Cuotas pendientes en {{ carrera }}",
    texto: "Hola {{ nombre }}:\n\n"
        + "Te escribimos para avisarte que tenés cuotas pendientes de pago en {{ carrera }}: {{ cuotas_adeudadas }}.\n\n"
        + "El total adeudado es de {{ monto_adeudado }}, con vencimientos desde el {{ vencimiento }}.\n\n"
        + "Podés acercarte a la administración para regularizarlo. Si ya pagaste, no tengas en cuenta este mensaje.\n\n"
        + "Saludos.",
};

// Convierte la respuesta de error del backend en un texto para mostrar.
const NOMBRES_CAMPO = {
    titulo: "Asunto", descripcion: "Texto", fecha_envio: "Fecha y hora", tipo_envio: "Canal",
    plantilla: "Plantilla", filtros: "Filtros", destino_deudores: "Alumnos", destino_carrera: "Carreras",
    destinatarios: "Destinatarios", adjuntos: "Adjuntos", nombre: "Nombre", asunto: "Asunto", cuerpo_html: "Cuerpo",
};
async function leerError(res, porDefecto) {
    try {
        const data = await res.json();
        if (typeof data === "string") return data;
        if (data.error || data.detail) return String(data.error || data.detail);
        const partes = Object.entries(data).map(([campo, v]) =>
            `${NOMBRES_CAMPO[campo] || campo}: ${Array.isArray(v) ? v.join(" ") : v}`);
        if (partes.length) return partes.join(" ");
    } catch (e) { /* la respuesta no era JSON */ }
    return porDefecto;
}

function importeCorto(n) { return Number(n || 0).toLocaleString("es-AR"); }
function plural(n, uno, varios) { return `${n} ${n === 1 ? uno : varios}`; }
function tamanio(bytes) {
    return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toLocaleString("es-AR", { maximumFractionDigits: 1 })} MB`
        : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
function textoDemora(min) {
    const h = Math.floor(min / 60), m = min % 60;
    return h ? `${h} h${m ? ` ${m} min` : ""}` : `${m} min`;
}
// "2026-12-10T09:00" (datetime-local) <-> fecha del servidor
function aDatetimeLocal(iso) {
    if (!iso) return "";
    const d = new Date(iso.replace(" ", "T"));
    if (isNaN(d)) return "";
    d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
    return d.toISOString().slice(0, 16);
}

// ==========================================
// MODALES: abrir, cerrar, Escape y clic afuera (design.md §9)
// ==========================================
const abiertos = [];
function abrirModal(id) {
    const m = $(id);
    m.style.display = "flex";
    if (!abiertos.includes(id)) abiertos.push(id);
}
function cerrarModal(id) {
    $(id).style.display = "none";
    const i = abiertos.indexOf(id);
    if (i >= 0) abiertos.splice(i, 1);
    if (id === "modalEnvios") { enviosAbierto = null; cargar(estado.pagina, true); }
}
document.addEventListener("click", e => {
    const btn = e.target.closest("[data-cerrar]");
    if (btn) { cerrarModal(btn.dataset.cerrar); return; }
    if (e.target.classList && e.target.classList.contains("modal") && abiertos.includes(e.target.id)) cerrarModal(e.target.id);
});
document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || !abiertos.length) return;
    if ($("confirmModal") && $("confirmModal").style.display === "flex") return;   // lo maneja showConfirm
    cerrarModal(abiertos[abiertos.length - 1]);
});

// ==========================================
// ESTADO DEL MÓDULO: lista blanca, tope de Gmail, variables (MSJ-03, MSJ-05, MSJ-19)
// ==========================================
let infoModulo = { variables: [], puede_editar_plantillas: false };

async function cargarEstadoModulo() {
    try {
        const res = await authFetch(`${API}estado/`);
        if (!res || !res.ok) throw new Error("estado");
        infoModulo = await res.json();
    } catch (e) {
        console.error(e);
        return;
    }
    const avisos = [];
    if (infoModulo.lista_blanca_activa) {
        avisos.push(`<div class="aviso aviso-info"><span class="material-icons">science</span><div><strong>Modo prueba.</strong>
            Los mensajes solo salen a ${plural(infoModulo.lista_blanca_cantidad, "destinatario permitido", "destinatarios permitidos")}
            (configuración del servidor). El resto queda como fallido, con el motivo "Bloqueado".</div></div>`);
    }
    const cupo = infoModulo.cupo_restante_hoy, limite = infoModulo.limite_diario;
    if (cupo === 0) {
        avisos.push(`<div class="aviso aviso-error"><span class="material-icons">block</span><div><strong>Tope diario alcanzado.</strong>
            Hoy ya salieron ${importeCorto(limite)} correos, el máximo de la cuenta de Gmail. Los que se manden ahora salen solos mañana.</div></div>`);
    } else if (cupo < limite * 0.2) {
        avisos.push(`<div class="aviso aviso-aviso"><span class="material-icons">warning</span><div><strong>Quedan pocos correos hoy.</strong>
            Salieron ${importeCorto(infoModulo.enviados_hoy)} de ${importeCorto(limite)} (tope diario de Gmail): quedan ${importeCorto(cupo)}. Lo que no entre sale mañana.</div></div>`);
    }
    $("avisosMensajeria").innerHTML = avisos.join("");

    $("botonesVariables").innerHTML = infoModulo.variables
        .filter(v => v.clave !== "email")
        .map(v => `<button type="button" class="btn btn-ghost btn-sm" data-variable="${esc(v.clave)}">${esc(v.texto)}</button>`)
        .join("");
}

// ==========================================
// AUTOCOMPLETE con chips (selección múltiple)
// ==========================================
function crearAutocomplete({ inputId, suggId, chipId, url, idField, nombre }) {
    const input = $(inputId), sugg = $(suggId), chips = $(chipId);
    let elegidos = [];
    let timer;

    const pintar = () => {
        chips.innerHTML = "";
        elegidos.forEach((item, idx) => {
            const chip = document.createElement("span");
            chip.className = "chip-removable";
            chip.innerHTML = `${esc(item.name)} <button type="button" class="chip-removable-remove" aria-label="Quitar ${esc(item.name)}" title="Quitar"><span class="material-icons">close</span></button>`;
            chip.querySelector("button").onclick = () => { elegidos.splice(idx, 1); pintar(); destinatariosCambiaron(); };
            chips.appendChild(chip);
        });
    };

    input.addEventListener("input", e => {
        clearTimeout(timer);
        const q = e.target.value.trim();
        if (!q) { sugg.style.display = "none"; return; }
        timer = setTimeout(async () => {
            try {
                const res = await authFetch(url + encodeURIComponent(q));
                if (!res || !res.ok) throw new Error("busqueda");
                const data = await res.json();
                const items = Array.isArray(data) ? data : (data.results || []);
                sugg.innerHTML = "";
                if (!items.length) {
                    sugg.innerHTML = '<div class="suggestion-item sin-resultados">Sin resultados</div>';
                } else {
                    items.slice(0, 8).forEach(i => {
                        const id = i[idField], name = nombre(i);
                        const div = document.createElement("div");
                        div.className = "suggestion-item";
                        div.textContent = name;
                        div.onclick = () => {
                            if (!elegidos.some(s => String(s.id) === String(id))) { elegidos.push({ id, name }); pintar(); destinatariosCambiaron(); }
                            input.value = ""; sugg.style.display = "none";
                        };
                        sugg.appendChild(div);
                    });
                }
                sugg.style.display = "block";
            } catch (err) { console.error(err); }
        }, 300);
    });
    document.addEventListener("click", e => { if (!input.contains(e.target)) sugg.style.display = "none"; });

    return {
        ids: () => elegidos.map(s => s.id),
        set: items => { elegidos = items || []; pintar(); },
        limpiar: () => { elegidos = []; pintar(); input.value = ""; sugg.style.display = "none"; },
    };
}

const acAlumnos = crearAutocomplete({
    inputId: "input-alumnos", suggId: "sugg-alumnos", chipId: "chips-alumnos",
    url: BUSCAR_ALUMNOS, idField: "id_alumno", nombre: i => `${i.apellido}, ${i.nombre}`,
});
const acCarreras = crearAutocomplete({
    inputId: "input-carreras", suggId: "sugg-carreras", chipId: "chips-carreras",
    url: BUSCAR_CARRERAS, idField: "id_carrera", nombre: i => i.descripcion,
});
const acLocalidades = crearAutocomplete({
    inputId: "input-localidades", suggId: "sugg-localidades", chipId: "chips-localidades",
    url: BUSCAR_LOCALIDADES, idField: "id_loc", nombre: i => i.nombre,
});

// ==========================================
// FORMULARIO
// ==========================================
const form = $("formMensaje");
const inputAsunto = $("asunto"), inputTexto = $("texto"), inputFecha = $("fechaEnvio");
const selectPlantilla = $("plantilla");
let canal = "whatsapp";
let cuando = "ahora";
let editando = null;          // mensaje que se está editando (o null)
let adjuntos = [];            // [{id, nombre, tamanio}]
let ultimoCampoTexto = inputTexto;   // dónde van las variables: texto o asunto
let ultimaMuestra = [];       // destinatarios de la última consulta (para "Ver como")

function filtrosElegidos() {
    const f = {};
    if ($("filtroDeudores").checked) f.solo_deudores = true;
    if ($("filtroEgresados").checked) f.solo_egresados = true;
    const anio = $("filtroIngresanteAnio").value;
    if (anio) f.ingresante_anio = parseInt(anio, 10);
    const loc = acLocalidades.ids();
    if (loc.length) f.localidades = loc;
    return f;
}
function hayDestinatarios() {
    return acAlumnos.ids().length || acCarreras.ids().length || Object.keys(filtrosElegidos()).length;
}
function destinatariosCambiaron() {
    $("bloqueDestinatarios").hidden = true;
    limpiarError("destinatarios");
}
["filtroDeudores", "filtroEgresados", "filtroIngresanteAnio"].forEach(id => $(id).addEventListener("change", destinatariosCambiaron));

function setError(campo, texto) {
    const el = $(`error-${campo}`);
    if (el) el.textContent = texto;
    el?.closest(".field")?.classList.add("has-error");
}
function limpiarError(campo) {
    const el = $(`error-${campo}`);
    if (el) el.textContent = "";
    el?.closest(".field")?.classList.remove("has-error");
}
function limpiarErrores() {
    ["fechaEnvio", "destinatarios", "asunto", "texto", "adjuntos"].forEach(limpiarError);
    $("errorForm").hidden = true;
}

function marcarTabs(contenedor, atributo, valor) {
    contenedor.querySelectorAll(`[${atributo}]`).forEach(b => {
        const activo = b.getAttribute(atributo) === valor;
        b.classList.toggle("active", activo);
        b.setAttribute("aria-selected", activo ? "true" : "false");
    });
}

// Qué se ve según el canal y el "cuándo" (asunto, plantilla y adjuntos son solo de correo;
// WhatsApp sale en el momento, desde la lista de envío)
function aplicarCanal() {
    const esCorreo = canal === "correo";
    if (!esCorreo) cuando = "ahora";
    marcarTabs($("tabsCanal"), "data-canal", canal);
    marcarTabs($("tabsCuando"), "data-cuando", cuando);
    $("campoCuando").classList.toggle("oculto", !esCorreo);
    $("campoFecha").classList.toggle("oculto", !(esCorreo && cuando === "programado"));
    $("campoAsunto").classList.toggle("oculto", !esCorreo);
    $("campoPlantilla").classList.toggle("oculto", !esCorreo);
    $("campoAdjuntos").classList.toggle("oculto", !esCorreo);
    $("contactoDestinatarios").textContent = esCorreo ? "Email" : "Teléfono";
    $("ayudaCanal").textContent = esCorreo
        ? (cuando === "programado"
            ? "Sale solo a la hora elegida, si el servidor está prendido. Si está apagado, sale cuando se vuelva a prender."
            : "Sale apenas lo confirmás, desde la cuenta de correo del instituto.")
        : (infoModulo.whatsapp_automatico
            ? "Sale solo desde el número de WhatsApp del instituto."
            : "Se arma una lista con un botón por alumno: cada botón abre tu WhatsApp con el número y el texto listos.");
    // En la edición el canal y el "cuándo" no cambian
    $("tabsCanal").querySelectorAll("button").forEach(b => { b.disabled = !!editando; });
    $("tabsCuando").querySelectorAll("button").forEach(b => { b.disabled = !!editando; });
    $("bloqueDestinatarios").hidden = true;
    actualizarBotonGuardar();
    actualizarAyudaPlantilla();
}
$("tabsCanal").addEventListener("click", e => {
    const b = e.target.closest("[data-canal]");
    if (!b || b.disabled) return;
    canal = b.dataset.canal;
    aplicarCanal();
});
$("tabsCuando").addEventListener("click", e => {
    const b = e.target.closest("[data-cuando]");
    if (!b || b.disabled) return;
    cuando = b.dataset.cuando;
    aplicarCanal();
});

function actualizarBotonGuardar() {
    const btn = $("btnGuardarMensaje");
    if (editando) btn.textContent = "Guardar cambios";
    else if (canal === "whatsapp") btn.textContent = infoModulo.whatsapp_automatico ? "Enviar mensaje" : "Armar la lista de envío";
    else btn.textContent = cuando === "programado" ? "Programar envío" : "Enviar correo";
}

// Variables: un clic las inserta donde está el cursor (en el texto o en el asunto)
[inputTexto, inputAsunto].forEach(el => el.addEventListener("focus", () => { ultimoCampoTexto = el; }));
$("botonesVariables").addEventListener("click", e => {
    const b = e.target.closest("[data-variable]");
    if (!b) return;
    const campo = ultimoCampoTexto;
    const ins = `{{ ${b.dataset.variable} }}`;
    const ini = campo.selectionStart ?? campo.value.length, fin = campo.selectionEnd ?? campo.value.length;
    campo.value = campo.value.slice(0, ini) + ins + campo.value.slice(fin);
    campo.focus();
    campo.selectionStart = campo.selectionEnd = ini + ins.length;
});

// ---------- Plantillas en el selector ----------
let plantillas = [];
async function cargarPlantillas() {
    try {
        const res = await authFetch(`${API}plantillas/`);
        if (!res || !res.ok) throw new Error("plantillas");
        plantillas = await res.json();
    } catch (e) { console.error(e); plantillas = []; }
    const previo = selectPlantilla.value;
    selectPlantilla.innerHTML = '<option value="">Sin plantilla (texto simple)</option>' +
        plantillas.map(p => `<option value="${Number(p.id)}">${esc(p.nombre)}</option>`).join("");
    if (previo && plantillas.some(p => String(p.id) === previo)) selectPlantilla.value = previo;
    actualizarAyudaPlantilla();
}
function actualizarAyudaPlantilla() {
    const p = plantillas.find(x => String(x.id) === selectPlantilla.value);
    const ayuda = $("ayudaPlantilla");
    ayuda.classList.toggle("destacado", !!(p && !p.usa_mensaje));
    ayuda.textContent = !p
        ? "Sin plantilla, el correo sale con tu texto tal como lo escribís."
        : p.usa_mensaje
            ? "Tu texto va dentro de la plantilla, en el lugar que ella le reserva."
            : "Esta plantilla no tiene un lugar para tu texto: va al final del correo. Revisalo con \"Ver cómo queda\".";
}
selectPlantilla.addEventListener("change", actualizarAyudaPlantilla);

// ---------- Adjuntos (MSJ-17) ----------
function pintarAdjuntos() {
    $("listaAdjuntos").innerHTML = adjuntos.map(a => `
        <span class="adjunto">
          <span class="material-icons">description</span>
          <span class="adjunto-nombre">${esc(a.nombre)}</span>
          <span class="dato-secundario">${tamanio(a.tamanio)}</span>
          <button type="button" class="icon-btn sin-borde peligro" data-quitar-adjunto="${Number(a.id)}" title="Quitar ${esc(a.nombre)}" aria-label="Quitar ${esc(a.nombre)}">
            <span class="material-icons">close</span>
          </button>
        </span>`).join("");
}
$("btnAdjuntar").addEventListener("click", () => $("inputAdjuntos").click());
$("inputAdjuntos").addEventListener("change", async e => {
    const archivos = Array.from(e.target.files || []);
    e.target.value = "";
    limpiarError("adjuntos");
    for (const archivo of archivos) {
        if (adjuntos.length >= 5) { setError("adjuntos", "Se pueden adjuntar hasta 5 archivos por correo."); break; }
        const liberar = botonOcupado($("btnAdjuntar"), `Subiendo ${archivo.name}…`);
        try {
            const datos = new FormData();
            datos.append("archivo", archivo);
            const res = await authFetch(`${API}adjuntos/`, { method: "POST", headers: CSRF(), body: datos });
            if (!res) return;
            if (!res.ok) throw new Error(await leerError(res, `No se pudo subir ${archivo.name}.`));
            adjuntos.push(await res.json());
            pintarAdjuntos();
        } catch (err) {
            setError("adjuntos", `${archivo.name}: ${err.message}`);
        } finally {
            liberar();
        }
    }
});
$("listaAdjuntos").addEventListener("click", async e => {
    const b = e.target.closest("[data-quitar-adjunto]");
    if (!b) return;
    const id = Number(b.dataset.quitarAdjunto);
    const era = adjuntos.find(a => a.id === id);
    adjuntos = adjuntos.filter(a => a.id !== id);
    pintarAdjuntos();
    // Uno recién subido (todavía sin mensaje) se borra ya; el de un mensaje guardado, al guardar
    if (era && !era.guardado) {
        authFetch(`${API}adjuntos/${id}/`, { method: "DELETE", headers: CSRF() }).catch(() => {});
    }
});

// ---------- Abrir el formulario ----------
function abrirFormulario({ mensaje = null, aviso = null, avisoDeuda = false, soloDeudores = false } = {}) {
    editando = mensaje;
    form.reset();
    limpiarErrores();
    acAlumnos.limpiar(); acCarreras.limpiar(); acLocalidades.limpiar();
    adjuntos = [];
    ultimaMuestra = [];
    $("bloqueDestinatarios").hidden = true;

    if (mensaje) {
        $("tituloModalMensaje").textContent = "Editar mensaje";
        canal = mensaje.tipo_envio;
        cuando = mensaje.en_programado ? "programado" : "ahora";
        inputAsunto.value = mensaje.tipo_envio === "correo" ? mensaje.titulo : "";
        inputTexto.value = mensaje.descripcion;
        inputFecha.value = mensaje.en_programado ? aDatetimeLocal(mensaje.fecha_envio) : "";
        selectPlantilla.value = mensaje.plantilla || "";
        // Solo los alumnos elegidos a mano: el resto sale de carreras y filtros
        acAlumnos.set((mensaje.destino_manual_info || []).map(d => ({ id: d.id_alumno, name: `${d.apellido}, ${d.nombre}` })));
        acCarreras.set((mensaje.destino_carrera_info || []).map(c => ({ id: c.id_carrera, name: c.descripcion })));
        const f = mensaje.filtros || {};
        $("filtroDeudores").checked = !!f.solo_deudores;
        $("filtroEgresados").checked = !!f.solo_egresados;
        $("filtroIngresanteAnio").value = f.ingresante_anio || "";
        const nombres = Object.fromEntries((mensaje.localidades_info || []).map(l => [String(l.id_loc), l.nombre]));
        acLocalidades.set((f.localidades || []).map(id => ({ id, name: nombres[String(id)] || `Localidad ${id}` })));
        adjuntos = (mensaje.adjuntos_info || []).map(a => ({ ...a, guardado: true }));
    } else if (avisoDeuda) {
        $("tituloModalMensaje").textContent = "Aviso de deuda";
        canal = "correo"; cuando = "ahora";
        inputAsunto.value = AVISO_DEUDA.asunto;
        inputTexto.value = AVISO_DEUDA.texto;
        $("filtroDeudores").checked = true;
        aviso = "Están elegidos todos los alumnos con cuotas adeudadas. Podés acotarlo a una carrera, revisar a quiénes les llega y cómo queda antes de enviarlo.";
    } else {
        $("tituloModalMensaje").textContent = "Nuevo mensaje";
        canal = "whatsapp"; cuando = "ahora";
        inputTexto.value = SALUDO_INICIAL;
        if (soloDeudores) $("filtroDeudores").checked = true;
    }

    $("avisoForm").hidden = !aviso;
    $("avisoForm").textContent = aviso || "";
    pintarAdjuntos();
    aplicarCanal();
    abrirModal("modalMensaje");
    // Abre desde arriba (canal y destinatarios a la vista): antes el foco iba
    // al texto, que está al final, y el modal arrancaba desplazado hacia abajo.
    const cuerpo = $("modalMensaje").querySelector(".modal-body");
    if (cuerpo) cuerpo.scrollTop = 0;
    setTimeout(() => {
        const primero = cuerpo && cuerpo.querySelector("input:not([type=hidden]):not([disabled]), select, textarea, button");
        (primero || inputTexto).focus({ preventScroll: true });
        if (cuerpo) cuerpo.scrollTop = 0;
    }, 50);
}
$("btnNuevoMensaje").addEventListener("click", () => abrirFormulario());
$("btnAvisoDeuda").addEventListener("click", () => abrirFormulario({ avisoDeuda: true }));

// ---------- Datos que se mandan al servidor ----------
function datosDelFormulario() {
    return {
        // WhatsApp no lleva asunto: se guarda uno fijo para identificarlo en la grilla
        titulo: canal === "whatsapp" ? "Mensaje de WhatsApp" : inputAsunto.value.trim(),
        descripcion: inputTexto.value,
        tipo_envio: canal,
        fecha_envio: canal === "correo" && cuando === "programado" ? inputFecha.value : null,
        en_programado: canal === "correo" && cuando === "programado",
        destino_deudores: acAlumnos.ids(),
        destino_carrera: acCarreras.ids(),
        filtros: filtrosElegidos(),
        plantilla: canal === "correo" && selectPlantilla.value ? parseInt(selectPlantilla.value, 10) : null,
        adjuntos: canal === "correo" ? adjuntos.map(a => a.id) : [],
    };
}
function parametrosDestinatarios() {
    const p = new URLSearchParams();
    acAlumnos.ids().forEach(id => p.append("alumno", id));
    acCarreras.ids().forEach(id => p.append("carrera", id));
    const f = filtrosElegidos();
    if (f.solo_deudores) p.set("solo_deudores", "true");
    if (f.solo_egresados) p.set("solo_egresados", "true");
    if (f.ingresante_anio) p.set("ingresante_anio", f.ingresante_anio);
    (f.localidades || []).forEach(id => p.append("localidad", id));
    p.set("canal", canal);
    return p;
}

function validar() {
    limpiarErrores();
    let ok = true;
    if (!hayDestinatarios()) {
        setError("destinatarios", "Elegí al menos un alumno, una carrera o un grupo (por ejemplo, alumnos con cuotas adeudadas).");
        ok = false;
    }
    if (canal === "correo" && !inputAsunto.value.trim()) { setError("asunto", "Escribí el asunto del correo."); ok = false; }
    if (!inputTexto.value.trim() || inputTexto.value.trim() === SALUDO_INICIAL.trim()) {
        setError("texto", "Escribí el texto del mensaje."); ok = false;
    }
    if (canal === "correo" && cuando === "programado") {
        if (!inputFecha.value) { setError("fechaEnvio", "Elegí la fecha y la hora del envío."); ok = false; }
        else if (!editando && new Date(inputFecha.value) < new Date(Date.now() - 60000)) {
            setError("fechaEnvio", "La fecha ya pasó: elegí una fecha y hora que todavía no llegó."); ok = false;
        }
    }
    return ok;
}

// ---------- Ver destinatarios (MSJ-16, MSJ-18) ----------
async function consultarDestinatarios() {
    const res = await authFetch(`${API}preview-destinatarios/?${parametrosDestinatarios().toString()}`);
    if (!res) return null;
    if (!res.ok) throw new Error(await leerError(res, "No se pudo consultar a quiénes les llega."));
    const data = await res.json();
    ultimaMuestra = data.muestra || [];
    return data;
}

function lineasResumen(data) {
    const contacto = canal === "whatsapp" ? "teléfono completo (con código de área)" : "email";
    const lineas = [];
    if (data.sin_contacto > 0) lineas.push(`${plural(data.sin_contacto, "alumno no tiene", "alumnos no tienen")} ${contacto}: no ${data.sin_contacto === 1 ? "lo recibe" : "lo reciben"}.`);
    if (data.no_reciben > 0) lineas.push(`${plural(data.no_reciben, "alumno pidió", "alumnos pidieron")} no recibir mensajes: no se ${data.no_reciben === 1 ? "le manda" : "les manda"}.`);
    if (data.bloqueados_lista_blanca > 0) lineas.push(`Modo prueba: ${plural(data.bloqueados_lista_blanca, "destinatario no está", "destinatarios no están")} entre los permitidos y no ${data.bloqueados_lista_blanca === 1 ? "lo recibe" : "lo reciben"}.`);
    if (typeof data.cupo_restante_hoy === "number" && cuando === "ahora" && data.reciben > data.cupo_restante_hoy) {
        lineas.push(`Hoy quedan ${importeCorto(data.cupo_restante_hoy)} correos del tope diario de Gmail: el resto sale solo mañana.`);
    }
    return lineas;
}

$("btnVerDestinatarios").addEventListener("click", async () => {
    if (!hayDestinatarios()) {
        setError("destinatarios", "Elegí al menos un alumno, una carrera o un grupo para ver a quiénes les llega.");
        return;
    }
    const bloque = $("bloqueDestinatarios");
    bloque.hidden = false;
    $("resumenDestinatarios").innerHTML = stateBox("cargando", "Consultando…", "Buscando a los alumnos que coinciden.");
    $("cuerpoDestinatarios").innerHTML = "";
    bloque.scrollIntoView({ behavior: "smooth", block: "start" });
    try {
        const data = await consultarDestinatarios();
        if (!data) return;
        const lineas = lineasResumen(data);
        $("resumenDestinatarios").innerHTML = `
            <div class="aviso ${data.reciben > 0 ? "aviso-info" : "aviso-error"}"><div>
              <strong>${plural(data.reciben, "alumno lo recibe", "alumnos lo reciben")}</strong> de ${plural(data.total, "que coincide", "que coinciden")}.
              ${lineas.length ? `<ul class="lista-avisos">${lineas.map(l => `<li>${esc(l)}</li>`).join("")}</ul>` : ""}
            </div></div>`;
        const etiquetaContacto = canal === "whatsapp" ? "teléfono" : "email";
        $("cuerpoDestinatarios").innerHTML = data.muestra.length
            ? data.muestra.map(a => {
                const contacto = canal === "whatsapp" ? a.telefono : a.email;
                const celda = a.no_recibe ? '<span class="chip chip-neutro"><span class="dot"></span>Pidió no recibir</span>'
                    : contacto ? esc(contacto) : `<span class="chip chip-aviso"><span class="dot"></span>Sin ${etiquetaContacto}</span>`;
                return `<tr><td>${esc(`${a.apellido}, ${a.nombre}`)}</td><td>${celda}</td></tr>`;
            }).join("") + (data.total > data.muestra.length
                ? `<tr><td colspan="2" class="dato-secundario">y ${plural(data.total - data.muestra.length, "alumno más", "alumnos más")}</td></tr>` : "")
            : `<tr><td colspan="2">${stateBox("vacio", "Ningún alumno coincide.", "Revisá las carreras y los grupos elegidos.")}</td></tr>`;
    } catch (err) {
        $("resumenDestinatarios").innerHTML = stateBox("error", "No se pudo consultar.", err.message);
    }
});

// ---------- Ver cómo queda (MSJ-11) ----------
async function pintarVistaPrevia(alumnoId) {
    const cont = $("contenidoVistaPrevia");
    cont.innerHTML = stateBox("cargando", "Armando el mensaje…", "");
    try {
        const cuerpo = { ...datosDelFormulario(), alumno: alumnoId || null };
        const res = await authFetch(`${API}vista-previa/`, { method: "POST", headers: JSON_HEADERS(), body: JSON.stringify(cuerpo) });
        if (!res) return;
        if (!res.ok) throw new Error(await leerError(res, "No se pudo armar el mensaje."));
        const p = await res.json();
        const sel = $("alumnoVistaPrevia");
        if (!sel.options.length) {
            sel.innerHTML = `<option value="${Number(p.alumno.id_alumno)}">${esc(`${p.alumno.apellido}, ${p.alumno.nombre}`)}</option>`;
        }
        const adj = canal === "correo" && adjuntos.length
            ? `<p class="dato-secundario">Con ${plural(adjuntos.length, "archivo adjunto", "archivos adjuntos")}: ${adjuntos.map(a => esc(a.nombre)).join(", ")}.</p>` : "";
        if (canal === "whatsapp") {
            cont.innerHTML = `<div class="burbuja-wa">${esc(p.texto)}</div>`;
        } else {
            cont.innerHTML = `<p class="previa-asunto"><span class="field-label">Asunto</span>${esc(p.asunto) || "—"}</p>${adj}
                <iframe class="previa-correo" sandbox="" title="Cómo se ve el correo"></iframe>`;
            // sandbox vacío: el HTML de la plantilla no puede correr scripts ni tocar esta página
            cont.querySelector("iframe").srcdoc = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
                body{font-family:Arial,sans-serif;font-size:14px;color:#374151;margin:16px;line-height:1.5}</style></head><body>${p.html || esc(p.texto).replace(/\n/g, "<br>")}</body></html>`;
        }
    } catch (err) {
        cont.innerHTML = stateBox("error", "No se pudo armar el mensaje.", err.message);
    }
}
$("btnVerComoQueda").addEventListener("click", async () => {
    limpiarErrores();
    if (!inputTexto.value.trim()) { setError("texto", "Escribí el texto para ver cómo queda."); return; }
    if (!hayDestinatarios()) { setError("destinatarios", "Elegí al menos un destinatario para ver cómo le llega."); return; }
    const sel = $("alumnoVistaPrevia");
    sel.innerHTML = "";
    abrirModal("modalVistaPrevia");
    try {
        if (!ultimaMuestra.length) await consultarDestinatarios();
    } catch (e) { /* se usa el primero que encuentre el servidor */ }
    const opciones = ultimaMuestra.filter(a => !a.no_recibe);
    sel.innerHTML = opciones.map(a => `<option value="${Number(a.id_alumno)}">${esc(`${a.apellido}, ${a.nombre}`)}</option>`).join("");
    pintarVistaPrevia(sel.value || null);
});
$("alumnoVistaPrevia").addEventListener("change", e => pintarVistaPrevia(e.target.value));

// ---------- Guardar: confirmación con el resumen y después el envío ----------
form.addEventListener("submit", async e => {
    e.preventDefault();
    if (!validar()) {
        showAlert("Faltan datos. Revisá los campos marcados.", "error");
        return;
    }
    if (editando) { guardar(); return; }

    // Mensaje nuevo: antes de mandar nada, resumen de a quiénes les llega
    const liberar = botonOcupado($("btnGuardarMensaje"), "Revisando…");
    let data;
    try {
        data = await consultarDestinatarios();
    } catch (err) {
        $("errorForm").hidden = false;
        $("errorForm").textContent = err.message;
        return;
    } finally {
        liberar();
    }
    if (!data) return;

    const lineas = lineasResumen(data);
    const asunto = inputAsunto.value.trim();
    let que, boton;
    if (canal === "whatsapp") {
        que = infoModulo.whatsapp_automatico
            ? `Se va a mandar el WhatsApp a <strong>${plural(data.reciben, "alumno", "alumnos")}</strong> desde el número del instituto.`
            : `Se arma la lista de envío con <strong>${plural(data.reciben, "alumno", "alumnos")}</strong>. Después mandás cada uno desde tu WhatsApp.`;
        boton = infoModulo.whatsapp_automatico ? `Enviar a ${plural(data.reciben, "alumno", "alumnos")}` : "Armar la lista de envío";
    } else if (cuando === "programado") {
        const f = new Date(inputFecha.value);
        que = `El correo <strong>${esc(asunto)}</strong> sale el ${fmtFecha(f)} a las ${fmtHora(f)} a <strong>${plural(data.reciben, "alumno", "alumnos")}</strong>.`;
        boton = "Programar envío";
    } else {
        que = `Se manda ahora el correo <strong>${esc(asunto)}</strong> a <strong>${plural(data.reciben, "alumno", "alumnos")}</strong>.`;
        boton = `Enviar a ${plural(data.reciben, "alumno", "alumnos")}`;
    }
    if (canal === "correo" && adjuntos.length) que += ` Lleva ${plural(adjuntos.length, "archivo adjunto", "archivos adjuntos")}.`;

    $("tituloConfirmarEnvio").textContent = canal === "whatsapp" ? "Confirmar el WhatsApp" : (cuando === "programado" ? "Confirmar la programación" : "Confirmar el envío");
    $("cuerpoConfirmarEnvio").innerHTML = data.reciben > 0
        ? `<p>${que}</p>${lineas.length ? `<div class="aviso aviso-aviso"><ul class="lista-avisos">${lineas.map(l => `<li>${esc(l)}</li>`).join("")}</ul></div>` : ""}
           <p class="helper">Una vez enviado no se puede deshacer.</p>`
        : `<div class="aviso aviso-error"><div><strong>Nadie lo va a recibir.</strong> De ${plural(data.total, "alumno que coincide", "alumnos que coinciden")}, ninguno tiene ${canal === "whatsapp" ? "teléfono completo" : "email"} o todos pidieron no recibir mensajes.</div></div>
           ${lineas.length ? `<ul class="lista-avisos">${lineas.map(l => `<li>${esc(l)}</li>`).join("")}</ul>` : ""}`;
    const btn = $("btnConfirmarEnvio");
    btn.textContent = boton;
    btn.disabled = data.reciben <= 0;
    abrirModal("modalConfirmarEnvio");
    btn.focus();
});
$("btnConfirmarEnvio").addEventListener("click", async () => {
    await guardar($("btnConfirmarEnvio"));
});

async function guardar(botonConfirmar = null) {
    const btn = botonConfirmar || $("btnGuardarMensaje");
    const liberar = botonOcupado(btn, editando ? "Guardando…" : "Enviando…");
    const url = editando ? `${API}${editando.id}/` : API;
    try {
        const res = await authFetch(url, { method: editando ? "PUT" : "POST", headers: JSON_HEADERS(), body: JSON.stringify(datosDelFormulario()) });
        if (!res) return;
        if (!res.ok) throw new Error(await leerError(res, "No se pudo guardar el mensaje."));
        const data = await res.json();
        const eraEdicion = !!editando;
        if (botonConfirmar) cerrarModal("modalConfirmarEnvio");
        cerrarModal("modalMensaje");
        await cargar(eraEdicion ? estado.pagina : 1);

        if (data.estado_envio === "fallido" && !data.envios_resumen) {
            showAlert("Se guardó, pero nadie lo va a recibir. Ningún destinatario tiene contacto para este canal.", "error");
        } else if (data.envio_asistido && data.envios_resumen && data.envios_resumen.pendientes > 0) {
            showAlert("Lista armada. Mandá cada WhatsApp desde la lista.", "success");
            verEnvios(data.id);
        } else if (eraEdicion) {
            showAlert("Listo. Se guardaron los cambios.", "success");
        } else {
            showAlert(data.en_programado ? "Listo. El correo quedó programado." : "Listo. El correo se está enviando.", "success");
        }
    } catch (err) {
        if (botonConfirmar) cerrarModal("modalConfirmarEnvio");
        $("errorForm").hidden = false;
        $("errorForm").textContent = err.message;
        showAlert(`No se pudo guardar. ${err.message}`, "error");
    } finally {
        liberar();
    }
}

// ==========================================
// GRILLA
// ==========================================
const tbody = $("cuerpoMensajes");
const COLUMNAS = 7;
let filas = {};
let timerRefresco = null;
let ultimaCarga = 0;   // para descartar respuestas que llegan después de una carga más nueva
const estado = { pagina: 1, canal: "", estado: "", buscar: "", orden: "" };

const pager = crearPaginador($("paginador"), {
    porPagina: 20,
    etiqueta: "mensajes",
    claveStorage: "mensajes",
    embebido: true,
    onChange: () => cargar(pager.pagina),
});
// Orden por columna: la grilla pagina en el servidor, así que ordena el backend
habilitarOrden($("tablaMensajes"), {
    onOrden: (campo, asc) => { estado.orden = (asc ? "" : "-") + campo; cargar(1); },
});

function filaEstado(html) { return `<tr><td colspan="${COLUMNAS}">${html}</td></tr>`; }

async function cargar(pagina = 1, silencioso = false) {
    clearTimeout(timerRefresco);
    const carga = ++ultimaCarga;
    pager.irA(pagina);
    if (!silencioso) tbody.innerHTML = filaEstado(stateBox("cargando", "Cargando…", "Trayendo los mensajes."));
    try {
        const url = new URL(API, window.location.origin);
        if (estado.canal) url.searchParams.set("tipo_envio", estado.canal);
        if (estado.estado) url.searchParams.set("estado", estado.estado);
        if (estado.buscar) url.searchParams.set("search", estado.buscar);
        if (estado.orden) url.searchParams.set("ordering", estado.orden);
        url.searchParams.set("page", pager.pagina);
        url.searchParams.set("page_size", pager.porPagina);

        const res = await authFetch(url);
        if (!res) return;
        if (!res.ok) throw new Error(await leerError(res, "No se pudieron cargar los mensajes."));
        const data = await res.json();
        if (carga !== ultimaCarga) return;
        estado.pagina = pager.pagina;
        pager.setTotal(data.count || 0);
        pintarGrilla(data.results || []);

        // Mientras algo se está enviando, la grilla se actualiza sola
        if ((data.results || []).some(f => f.estado_envio === "procesando")) {
            timerRefresco = setTimeout(() => cargar(estado.pagina, true), 4000);
        }
    } catch (err) {
        console.error(err);
        if (silencioso || carga !== ultimaCarga) return;
        tbody.innerHTML = filaEstado(stateBox("error", "No se pudieron cargar los mensajes.", "Revisá la conexión y volvé a intentar.",
            { accion: "reintentar", texto: "Reintentar" }));
    }
}

// Estado que ve el usuario: [texto, tono del chip] (design.md §7)
function estadoMensaje(m) {
    const r = m.envios_resumen;
    switch (m.estado_envio) {
        case "enviado": return ["Enviado", "chip-ok"];
        case "parcial": return ["Parcial", "chip-aviso"];
        case "fallido": return [r ? "Fallido" : "Sin destinatarios", "chip-error"];
        case "procesando": return ["Enviando", "chip-aviso"];
        default:
            if (!r) return ["Sin envíos", "chip-neutro"];
            if (m.envio_asistido) return ["Por enviar", "chip-aviso"];
            return [m.en_programado ? "Programado" : "En cola", "chip-info"];
    }
}

function pintarGrilla(lista) {
    filas = {};
    if (!lista.length) {
        const conFiltro = estado.canal || estado.estado || estado.buscar;
        tbody.innerHTML = filaEstado(conFiltro
            ? stateBox("vacio", "Ningún mensaje coincide con el filtro.", "Probá con otro texto, canal o estado.", { accion: "limpiar", texto: "Limpiar filtros" })
            : stateBox("vacio", "Todavía no hay mensajes.", "Con \"Nuevo mensaje\" mandás un aviso por correo o por WhatsApp."));
        return;
    }
    tbody.innerHTML = lista.map(m => {
        filas[m.id] = m;
        const [estadoTxt, tono] = estadoMensaje(m);
        const r = m.envios_resumen;
        const fecha = m.fecha_envio ? m.fecha_envio.replace(" ", "T") : null;

        let demora = "";
        if (m.demora_minutos) {
            demora = (r && r.pendientes > 0 && !r.enviados)
                ? `<span class="dato-secundario texto-aviso" title="El envío lo hace el servidor: si está apagado, sale cuando se vuelva a prender.">Atrasado ${textoDemora(m.demora_minutos)}</span>`
                : `<span class="dato-secundario texto-aviso" title="El servidor estaba apagado a la hora programada.">Salió ${textoDemora(m.demora_minutos)} tarde</span>`;
        }

        const asunto = m.tipo_envio === "whatsapp" ? "" : `<span class="celda-asunto">${esc(m.titulo)}</span>`;
        const adjuntosTxt = (m.adjuntos_info || []).length
            ? ` <span class="material-icons icono-adjunto" title="${esc(plural(m.adjuntos_info.length, "archivo adjunto", "archivos adjuntos"))}">attach_file</span>` : "";
        const destinatarios = (m.destinatarios_resumen || []).map(t => `<span class="linea">${esc(t)}</span>`).join("") || "—";

        let envios = "—";
        if (r) {
            envios = `<button type="button" class="btn btn-ghost btn-sm" data-accion="envios" title="Ver los destinatarios">${Number(r.enviados)}/${Number(r.total)}</button>`;
            if (m.envio_asistido && r.pendientes > 0) {
                envios += `<button type="button" class="btn btn-primary btn-sm" data-accion="lista-wa" title="Abrir la lista de envío"><span class="material-icons">send</span> Enviar</button>`;
            }
        }

        return `<tr data-id="${Number(m.id)}">
          <td data-sort-value="${esc(m.fecha_envio || "")}">${fmtFecha(fecha)}<span class="dato-secundario">${fmtHora(fecha)}</span>${demora}</td>
          <td class="celda-mensaje">${asunto}${adjuntosTxt}<span class="dato-secundario texto-corto" title="${esc(m.descripcion)}">${esc(m.descripcion)}</span></td>
          <td><span class="chip chip-neutro">${m.tipo_envio === "whatsapp" ? "WhatsApp" : "Correo"}</span></td>
          <td class="celda-destinatarios">${destinatarios}</td>
          <td><span class="chip ${tono}"><span class="dot"></span>${estadoTxt}</span></td>
          <td class="num celda-envios">${envios}</td>
          <td class="acciones-fila">
            <button type="button" class="icon-btn" data-accion="menu" title="Acciones" aria-label="Acciones del mensaje">
              <span class="material-icons">more_vert</span>
            </button>
          </td>
        </tr>`;
    }).join("");
}

// ---------- Menú de acciones de la fila ----------
const menu = $("menuMensaje");
let filaMenu = null;
function cerrarMenu() { menu.classList.add("hidden"); }

tbody.addEventListener("click", e => {
    const accionEstado = e.target.closest(".state-box [data-accion]");
    if (accionEstado) {
        if (accionEstado.dataset.accion === "limpiar") limpiarFiltros();
        if (accionEstado.dataset.accion === "reintentar") cargar(estado.pagina);
        return;
    }
    const btn = e.target.closest("[data-accion]");
    if (!btn) return;
    const m = filas[btn.closest("tr").dataset.id];
    if (!m) return;
    if (btn.dataset.accion === "envios" || btn.dataset.accion === "lista-wa") { verEnvios(m.id); return; }
    if (btn.dataset.accion !== "menu") return;

    e.stopPropagation();
    const mismo = filaMenu && filaMenu.id === m.id && !menu.classList.contains("hidden");
    cerrarMenu();
    if (mismo) return;
    filaMenu = m;
    const r = m.envios_resumen;
    $("menuListaWa").style.display = m.envio_asistido && r && r.pendientes > 0 ? "" : "none";
    $("menuReenviar").style.display = r && r.fallidos > 0 && m.estado_envio !== "procesando" ? "" : "none";
    // Solo se edita lo que todavía no empezó a salir
    const yaSalio = r && (r.enviados > 0 || r.fallidos > 0) || m.estado_envio === "procesando";
    $("menuEditar").style.display = yaSalio ? "none" : "";
    $("menuReenviar").innerHTML = `<span class="material-icons">refresh</span> Reintentar ${r && r.fallidos === 1 ? "el fallido" : "los fallidos"}`;

    menu.classList.remove("hidden");   // se mide después de mostrarlo
    const rect = btn.getBoundingClientRect();
    let top = rect.bottom + 4;
    if (top + menu.offsetHeight > window.innerHeight - 8) top = rect.top - menu.offsetHeight - 4;
    menu.style.left = `${Math.max(8, rect.right - menu.offsetWidth)}px`;
    menu.style.top = `${top}px`;
});
document.addEventListener("click", e => { if (!e.target.closest("#menuMensaje")) cerrarMenu(); });
window.addEventListener("scroll", cerrarMenu, true);

menu.addEventListener("click", e => {
    const item = e.target.closest("button[data-accion]");
    if (!item || !filaMenu) return;
    cerrarMenu();
    const m = filaMenu;
    switch (item.dataset.accion) {
        case "envios":
        case "lista-wa": verEnvios(m.id); break;
        case "reenviar": reenviarFallidos(m); break;
        case "editar": abrirFormulario({ mensaje: m }); break;
        case "eliminar": eliminar(m); break;
    }
});

async function reenviarFallidos(m) {
    const n = m.envios_resumen.fallidos;
    const ok = await showConfirm(
        `Se vuelve a intentar ${n === 1 ? "el envío que falló" : `los ${n} envíos que fallaron`} de "${m.titulo}". A quienes ya les llegó no se les manda de nuevo.`,
        "Reintentar los fallidos", { aceptar: n === 1 ? "Reintentar el envío" : `Reintentar ${n} envíos`, peligro: false });
    if (!ok) return;
    try {
        const res = await authFetch(`${API}${m.id}/reenviar-fallidos/`, { method: "POST", headers: CSRF() });
        if (!res) return;
        if (!res.ok) throw new Error(await leerError(res, "No se pudo reintentar."));
        const data = await res.json();
        showAlert(data.reenviados ? `Listo. Se reintentan ${plural(data.reenviados, "envío", "envíos")}.` : "No hay envíos para reintentar.",
            data.reenviados ? "success" : "default");
        cargar(estado.pagina);
    } catch (err) {
        showAlert(`No se pudo reintentar. ${err.message}`, "error");
    }
}

async function eliminar(m) {
    const ok = await showConfirm(
        `Se elimina "${m.titulo}" con el registro de a quiénes se mandó${(m.adjuntos_info || []).length ? " y sus archivos adjuntos" : ""}. Lo que ya salió no se puede recuperar de los alumnos.`,
        "Eliminar el mensaje", { aceptar: "Eliminar mensaje" });
    if (!ok) return;
    const res = await authFetch(`${API}${m.id}/`, { method: "DELETE", headers: CSRF() });
    if (!res) return;
    if (!res.ok) { showAlert(`No se pudo eliminar. ${await leerError(res, "")}`, "error"); return; }
    showAlert("Listo. Se eliminó el mensaje.", "success");
    cargar(estado.pagina);
}

// ---------- Filtros de la grilla ----------
$("filtroCanal").addEventListener("change", e => { estado.canal = e.target.value; cargar(1); });
$("filtroEstado").addEventListener("change", e => { estado.estado = e.target.value; cargar(1); });
let timerBuscar;
$("buscarMensaje").addEventListener("input", e => {
    clearTimeout(timerBuscar);
    timerBuscar = setTimeout(() => { estado.buscar = e.target.value.trim(); cargar(1); }, 400);
});
function limpiarFiltros() {
    $("filtroCanal").value = ""; $("filtroEstado").value = ""; $("buscarMensaje").value = "";
    estado.canal = ""; estado.estado = ""; estado.buscar = "";
    cargar(1);
}
$("btnLimpiarFiltros").addEventListener("click", limpiarFiltros);

// ==========================================
// DESTINATARIOS DE UN MENSAJE / LISTA DE ENVÍO DE WHATSAPP
// ==========================================
const cuerpoEnvios = $("cuerpoEnvios");
let enviosAbierto = null;   // { mensaje, envios }

const CHIP_ENVIO = {
    enviado: '<span class="chip chip-ok"><span class="dot"></span>Enviado</span>',
    fallido: '<span class="chip chip-error"><span class="dot"></span>Fallido</span>',
    pendiente: '<span class="chip chip-aviso"><span class="dot"></span>Pendiente</span>',
    procesando: '<span class="chip chip-aviso"><span class="dot"></span>Enviando</span>',
};

function pintarEnvios() {
    const { mensaje, envios } = enviosAbierto;
    const esWa = mensaje.tipo_envio === "whatsapp";
    const asistido = !!mensaje.envio_asistido;
    $("tituloEnvios").textContent = asistido ? "Lista de envío por WhatsApp" : `Destinatarios de "${mensaje.titulo}"`;
    $("contactoEnvios").textContent = esWa ? "Teléfono" : "Email";
    $("accionEnvios").textContent = asistido ? "Enviar" : "Detalle";

    const enviados = envios.filter(e => e.estado === "enviado").length;
    const ayuda = $("ayudaEnvios");
    ayuda.hidden = false;
    ayuda.innerHTML = asistido
        ? `<div><strong>${enviados} de ${envios.length} enviados.</strong> Cada botón abre tu WhatsApp con el número y el texto listos: apretá Enviar ahí. El alumno queda marcado como enviado; si no lo mandaste, usá Deshacer.</div>`
        : `<div><strong>${enviados} de ${envios.length} enviados.</strong></div>`;

    if (!envios.length) {
        cuerpoEnvios.innerHTML = `<tr><td colspan="4">${stateBox("vacio", "Este mensaje no tiene envíos.", "Ningún destinatario tenía contacto para este canal.")}</td></tr>`;
        return;
    }
    cuerpoEnvios.innerHTML = envios.map(e => {
        const contacto = esWa ? (e.telefono ? `+${e.telefono}` : "") : e.email;
        let accion = e.error ? `<span class="texto-error">${esc(e.error)}</span>` : "";
        if (e.bloqueado) {
            accion = '<span class="texto-error">Bloqueado: no está entre los destinatarios permitidos (modo prueba).</span>';
        } else if (asistido && e.estado === "enviado") {
            accion = `<span class="dato-secundario">${fmtFecha(e.fecha_envio)} ${fmtHora(e.fecha_envio)}</span>
                <button type="button" class="btn btn-ghost btn-sm" data-envio="${Number(e.id)}" data-marcar="no">Deshacer</button>`;
        } else if (asistido && (e.estado === "pendiente" || e.estado === "fallido")) {
            accion = `<button type="button" class="btn btn-primary btn-sm" data-envio="${Number(e.id)}" data-marcar="si">
                <span class="material-icons">send</span> Abrir WhatsApp</button>`;
        } else if (e.estado === "enviado") {
            accion = `<span class="dato-secundario">${fmtFecha(e.fecha_envio)} ${fmtHora(e.fecha_envio)}</span>`;
        }
        return `<tr>
          <td>${esc(e.alumno_nombre || "—")}</td>
          <td>${contacto ? esc(contacto) : "—"}</td>
          <td>${CHIP_ENVIO[e.estado] || esc(e.estado)}</td>
          <td class="num celda-accion-envio">${accion}</td>
        </tr>`;
    }).join("");
}

async function verEnvios(id) {
    const mensaje = filas[id];
    if (!mensaje) return;
    enviosAbierto = { mensaje, envios: [] };
    $("ayudaEnvios").hidden = true;
    $("tituloEnvios").textContent = "Destinatarios";
    cuerpoEnvios.innerHTML = `<tr><td colspan="4">${stateBox("cargando", "Cargando…", "Trayendo a quiénes se mandó.")}</td></tr>`;
    abrirModal("modalEnvios");
    try {
        const res = await authFetch(`${API}${id}/envios/`);
        if (!res) return;
        if (!res.ok) throw new Error("envios");
        enviosAbierto.envios = await res.json();
        pintarEnvios();
    } catch (e) {
        cuerpoEnvios.innerHTML = `<tr><td colspan="4">${stateBox("error", "No se pudo cargar el detalle.", "Cerralo y volvé a intentar.")}</td></tr>`;
    }
}

// Lista de envío asistido: abrir WhatsApp y dejar constancia / deshacer
cuerpoEnvios.addEventListener("click", async e => {
    const btn = e.target.closest("[data-envio]");
    if (!btn || btn.disabled || !enviosAbierto) return;
    const envio = enviosAbierto.envios.find(x => String(x.id) === btn.dataset.envio);
    if (!envio) return;
    const marcar = btn.dataset.marcar === "si";
    if (marcar) {
        if (!envio.telefono) { showAlert("Este alumno no tiene un teléfono válido.", "error"); return; }
        // Se abre en el mismo clic: si se abriera después de esperar al servidor, el navegador lo bloquea
        window.open(`https://wa.me/${encodeURIComponent(envio.telefono)}?text=${encodeURIComponent(envio.texto || "")}`, "_blank");
    }
    btn.disabled = true;
    try {
        const res = await authFetch(`${API}envios/${envio.id}/marcar/`, {
            method: "POST", headers: JSON_HEADERS(), body: JSON.stringify({ enviado: marcar }),
        });
        if (!res) return;
        if (!res.ok) throw new Error(await leerError(res, "No se pudo registrar el envío."));
        const data = await res.json();
        Object.assign(envio, data.envio);
        enviosAbierto.mensaje.estado_envio = data.mensaje.estado_envio;
        enviosAbierto.mensaje.envios_resumen = data.mensaje.envios_resumen;
        pintarEnvios();
    } catch (err) {
        showAlert(`No se pudo registrar. ${err.message}`, "error");
        btn.disabled = false;
    }
});

// ==========================================
// PLANTILLAS DE CORREO (MSJ-15)
// ==========================================
function pintarPlantillas() {
    const admin = !!infoModulo.puede_editar_plantillas;
    $("formPlantilla").classList.toggle("oculto", !admin);
    $("btnGuardarPlantilla").classList.toggle("oculto", !admin);
    $("avisoPlantillasSoloAdmin").hidden = admin;
    $("cuerpoPlantillas").innerHTML = plantillas.length
        ? plantillas.map(p => `<tr>
            <td>${esc(p.nombre)}</td>
            <td><span class="texto-corto">${esc(p.asunto)}</span></td>
            <td>${p.usa_mensaje ? '<span class="chip chip-ok"><span class="dot"></span>En su lugar</span>'
                : '<span class="chip chip-aviso" title="La plantilla no tiene {{ mensaje }}: el texto va al final."><span class="dot"></span>Al final</span>'}</td>
            <td class="acciones-fila">${admin ? `
              <button type="button" class="icon-btn" data-editar-plantilla="${Number(p.id)}" title="Editar" aria-label="Editar ${esc(p.nombre)}"><span class="material-icons">edit</span></button>
              <button type="button" class="icon-btn peligro" data-borrar-plantilla="${Number(p.id)}" title="Eliminar" aria-label="Eliminar ${esc(p.nombre)}"><span class="material-icons">delete</span></button>` : "—"}
            </td></tr>`).join("")
        : `<tr><td colspan="4">${stateBox("vacio", "Todavía no hay plantillas.", admin ? "Creá la primera abajo." : "Las crea un administrador.")}</td></tr>`;
}
function limpiarFormPlantilla() {
    $("formPlantilla").reset();
    $("plantillaId").value = "";
    ["plantillaNombre", "plantillaAsunto", "plantillaCuerpo"].forEach(limpiarError);
    $("tituloFormPlantilla").textContent = "Nueva plantilla";
    $("btnGuardarPlantilla").textContent = "Crear plantilla";
    $("btnCancelarPlantilla").classList.add("oculto");
}
$("btnPlantillas").addEventListener("click", async () => {
    limpiarFormPlantilla();
    await cargarPlantillas();
    pintarPlantillas();
    abrirModal("modalPlantillas");
});
$("btnCancelarPlantilla").addEventListener("click", limpiarFormPlantilla);
$("cuerpoPlantillas").addEventListener("click", async e => {
    const editar = e.target.closest("[data-editar-plantilla]");
    const borrar = e.target.closest("[data-borrar-plantilla]");
    if (editar) {
        const p = plantillas.find(x => String(x.id) === editar.dataset.editarPlantilla);
        if (!p) return;
        $("plantillaId").value = p.id;
        $("plantillaNombre").value = p.nombre;
        $("plantillaAsunto").value = p.asunto;
        $("plantillaCuerpo").value = p.cuerpo_html;
        $("tituloFormPlantilla").textContent = `Editar "${p.nombre}"`;
        $("btnGuardarPlantilla").textContent = "Guardar plantilla";
        $("btnCancelarPlantilla").classList.remove("oculto");
        $("plantillaNombre").focus();
    }
    if (borrar) {
        const p = plantillas.find(x => String(x.id) === borrar.dataset.borrarPlantilla);
        if (!p) return;
        const ok = await showConfirm(`Se elimina la plantilla "${p.nombre}". Los mensajes que ya la usaron quedan como texto simple.`,
            "Eliminar la plantilla", { aceptar: "Eliminar plantilla" });
        if (!ok) return;
        const res = await authFetch(`${API}plantillas/${p.id}/`, { method: "DELETE", headers: CSRF() });
        if (!res) return;
        if (!res.ok) { showAlert(`No se pudo eliminar. ${await leerError(res, "")}`, "error"); return; }
        showAlert("Listo. Se eliminó la plantilla.", "success");
        limpiarFormPlantilla();
        await cargarPlantillas();
        pintarPlantillas();
    }
});
$("formPlantilla").addEventListener("submit", async e => {
    e.preventDefault();
    const campos = { plantillaNombre: "Escribí el nombre de la plantilla.", plantillaAsunto: "Escribí el asunto.", plantillaCuerpo: "Escribí el cuerpo de la plantilla." };
    let ok = true;
    Object.entries(campos).forEach(([id, msg]) => {
        limpiarError(id);
        if (!$(id).value.trim()) { setError(id, msg); ok = false; }
    });
    if (!ok) return;
    const id = $("plantillaId").value;
    const liberar = botonOcupado($("btnGuardarPlantilla"), "Guardando…");
    try {
        const res = await authFetch(id ? `${API}plantillas/${id}/` : `${API}plantillas/`, {
            method: id ? "PUT" : "POST", headers: JSON_HEADERS(),
            body: JSON.stringify({ nombre: $("plantillaNombre").value.trim(), asunto: $("plantillaAsunto").value.trim(), cuerpo_html: $("plantillaCuerpo").value }),
        });
        if (!res) return;
        if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            if (data.nombre) setError("plantillaNombre", [].concat(data.nombre).join(" ").replace("plantilla email with this nombre already exists.", "Ya hay una plantilla con ese nombre."));
            if (data.asunto) setError("plantillaAsunto", [].concat(data.asunto).join(" "));
            if (data.cuerpo_html) setError("plantillaCuerpo", [].concat(data.cuerpo_html).join(" "));
            throw new Error(data.detail || data.error || "Revisá los campos marcados.");
        }
        showAlert(id ? "Listo. Se guardó la plantilla." : "Listo. Se creó la plantilla.", "success");
        liberar();
        limpiarFormPlantilla();
        await cargarPlantillas();
        pintarPlantillas();
        return;
    } catch (err) {
        showAlert(`No se pudo guardar la plantilla. ${err.message}`, "error");
    }
    liberar();
});

// ==========================================
// ARRANQUE
// ==========================================
(async () => {
    await cargarEstadoModulo();
    cargarPlantillas();
    cargar(1);

    // Llegada desde Cobros → Deudores ("Avisar a los deudores"): abre el
    // aviso de deuda armado. No envía nada por sí solo.
    if (new URLSearchParams(window.location.search).get("nuevo") === "deudores") {
        history.replaceState(null, "", window.location.pathname);
        abrirFormulario({ avisoDeuda: true });
    }
})();

})();
