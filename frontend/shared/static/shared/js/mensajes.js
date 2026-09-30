// ==========================================
// CONFIGURACIÓN & HELPERS
// ==========================================

// Detectamos la base del backend (como en cobros.js / alumnos.js)
const metaApi = document.querySelector('meta[name="api-base"]');
const BASE_API =
  (window.API_BASE && String(window.API_BASE).trim()) ||
  (metaApi ? metaApi.content.trim() : "") ||
  "http://127.0.0.1:8000";

// Endpoints reales del backend
const API_BASE = `${BASE_API}/mensajes/api/`;
const SEARCH_ALUMNOS = `${BASE_API}/api/alumnos/?search=`;
const SEARCH_CARRERAS = `${BASE_API}/api/carreras/?search=`;
const SEARCH_LOCALIDADES = `${BASE_API}/api/localidades/buscar/?search=`;
const PREVIEW_DESTINATARIOS = `${API_BASE}preview-destinatarios/`;
const PLANTILLAS_API = `${API_BASE}plantillas/`;

function getCookie(name) {
    const v = document.cookie.split('; ').find(row => row.startsWith(name + '='));
    return v ? decodeURIComponent(v.split('=')[1]) : null;
}
const csrftoken = getCookie('csrftoken');

// ==========================================
// AUTH: usa getToken/logout/authFetch globales de shared/js/auth.js (cargado en base.html)
// ==========================================
if (!getToken()) { logout(); }

function toDatetimeLocal(isoString) {
    if (!isoString) return '';
    const date = new Date(isoString);
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    return date.toISOString().slice(0, 16);
}

function formatDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return isNaN(d) ? iso : d.toLocaleDateString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function escapeHtml(text) {
    if (!text) return "";
    return String(text).replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' })[m]);
}

// NOTIFICACIONES Y CONFIRMACIONES: reusa showAlert/showConfirm globales de shared/js/script.js

// ==========================================
// LÓGICA WHATSAPP
// ==========================================
function abrirWhatsApp(telefono, mensaje) {
    if (!telefono || telefono == 0) return;
    let t = String(telefono).replace(/\D/g, '');
    if (!t.startsWith('54')) t = '549' + t;
    const url = `https://wa.me/${t}?text=${encodeURIComponent(mensaje)}`;
    window.open(url, '_blank');
}

// ==========================================
// ESTADO Y MODOS
// ==========================================
let appState = { mode: 'normal', page: 1, filter: '', search: '' };
const btnEdit = document.getElementById('btn-toggle-edit');
const btnDel = document.getElementById('btn-toggle-delete');
const body = document.body;

function setMode(newMode) {
    btnEdit.classList.remove('active-edit');
    btnDel.classList.remove('active-delete');
    body.classList.remove('mode-edit', 'mode-delete');

    if (appState.mode === newMode) {
        appState.mode = 'normal';
    } else {
        appState.mode = newMode;
        if (newMode === 'edit') {
            btnEdit.classList.add('active-edit');
            body.classList.add('mode-edit');
            showAlert('Modo Edición: Toca un mensaje para editar', 'success');
        }
        if (newMode === 'delete') {
            btnDel.classList.add('active-delete');
            body.classList.add('mode-delete');
            showAlert('Modo Eliminación: Toca para borrar', 'error');
        }
    }
}

btnEdit.addEventListener('click', () => setMode('edit'));
btnDel.addEventListener('click', () => setMode('delete'));

// ==========================================
// AUTOCOMPLETE
// ==========================================
function initAutocomplete(opts) {
    const input = document.getElementById(opts.inputId);
    const suggBox = document.getElementById(opts.suggId);
    const chipBox = document.getElementById(opts.chipId);
    let selected = [];
    let timer;

    const render = () => {
        chipBox.innerHTML = '';
        selected.forEach((item, idx) => {
            const chip = document.createElement('div');
            chip.className = 'chip-removable';
            chip.innerHTML = `${item.name} <button type="button" class="chip-removable-remove">×</button>`;
            chip.querySelector('button').onclick = () => { selected.splice(idx, 1); render(); };
            chipBox.appendChild(chip);
        });
    };

    input.addEventListener('input', (e) => {
        clearTimeout(timer);
        const q = e.target.value.trim();
        if (!q) { suggBox.style.display = 'none'; return; }
        timer = setTimeout(async () => {
            try {
                const res = await authFetch(opts.url + encodeURIComponent(q));
                const data = await res.json();
                const items = Array.isArray(data) ? data : (data.results || []);
                suggBox.innerHTML = '';
                if (!items.length) {
                    suggBox.innerHTML = '<div class="suggestion-item" style="color:#999">Sin resultados</div>';
                } else {
                    items.slice(0, 6).forEach(i => {
                        const id = i[opts.idField];
                        const name = opts.formatName(i);
                        const div = document.createElement('div');
                        div.className = 'suggestion-item';
                        div.textContent = name;
                        div.onclick = () => {
                            if (!selected.some(s => String(s.id) === String(id))) { selected.push({ id, name }); render(); }
                            input.value = ''; suggBox.style.display = 'none';
                        };
                        suggBox.appendChild(div);
                    });
                }
                suggBox.style.display = 'block';
            } catch (e) { console.error(e); }
        }, 300);
    });

    document.addEventListener('click', e => { if (!input.contains(e.target)) suggBox.style.display = 'none'; });

    return {
        getIds: () => selected.map(s => s.id),
        set: (items) => { selected = items || []; render(); },
        clear: () => { selected = []; render(); input.value = ''; suggBox.style.display = 'none'; }
    };
}

const acAlumnos = initAutocomplete({
    inputId: 'input-alumnos', suggId: 'sugg-alumnos', chipId: 'chips-alumnos',
    url: SEARCH_ALUMNOS, idField: 'id_alumno', formatName: i => `${i.apellido}, ${i.nombre}`
});
const acCarreras = initAutocomplete({
    inputId: 'input-carreras', suggId: 'sugg-carreras', chipId: 'chips-carreras',
    url: SEARCH_CARRERAS, idField: 'id_carrera', formatName: i => i.descripcion
});
const acLocalidades = initAutocomplete({
    inputId: 'input-localidades', suggId: 'sugg-localidades', chipId: 'chips-localidades',
    url: SEARCH_LOCALIDADES, idField: 'id_loc', formatName: i => i.nombre
});

// ==========================================
// FILTROS ADICIONALES DE DESTINATARIOS
// ==========================================
function getFiltrosAdicionales() {
    const filtros = {};
    if (document.getElementById('filtro-deudores').checked) filtros.solo_deudores = true;
    if (document.getElementById('filtro-egresados').checked) filtros.solo_egresados = true;
    const anio = document.getElementById('filtro-ingresante-anio').value;
    if (anio) filtros.ingresante_anio = parseInt(anio, 10);
    const localidades = acLocalidades.getIds();
    if (localidades.length) filtros.localidades = localidades;
    return filtros;
}

function resetFiltrosAdicionales() {
    document.getElementById('filtro-deudores').checked = false;
    document.getElementById('filtro-egresados').checked = false;
    document.getElementById('filtro-ingresante-anio').value = '';
    acLocalidades.clear();
    document.getElementById('preview-destinatarios-box').style.display = 'none';
    document.getElementById('preview-destinatarios-body').innerHTML = '';
}

document.getElementById('btn-preview-destinatarios').addEventListener('click', async () => {
    const box = document.getElementById('preview-destinatarios-box');
    const resumenEl = document.getElementById('preview-destinatarios-resumen');
    const bodyEl = document.getElementById('preview-destinatarios-body');
    box.style.display = 'block';
    resumenEl.textContent = 'Consultando...';
    bodyEl.innerHTML = '';

    const canal = selectTipo.disabled ? 'correo' : selectTipo.value;
    const contactoLabel = canal === 'whatsapp' ? 'Teléfono' : 'Email';
    document.getElementById('preview-destinatarios-contacto-header').textContent = contactoLabel;

    const params = new URLSearchParams();
    acAlumnos.getIds().forEach(id => params.append('alumno', id));
    acCarreras.getIds().forEach(id => params.append('carrera', id));
    const filtros = getFiltrosAdicionales();
    if (filtros.solo_deudores) params.set('solo_deudores', 'true');
    if (filtros.solo_egresados) params.set('solo_egresados', 'true');
    if (filtros.ingresante_anio) params.set('ingresante_anio', filtros.ingresante_anio);
    (filtros.localidades || []).forEach(id => params.append('localidad', id));
    params.set('canal', canal);

    try {
        const res = await authFetch(`${PREVIEW_DESTINATARIOS}?${params.toString()}`);
        const data = await res.json();

        let resumen = `<strong>${data.total}</strong> destinatario(s) coinciden con los filtros.`;
        if (data.sin_email > 0) resumen += ` <span class="warn">${data.sin_email} sin ${contactoLabel.toLowerCase()} registrado.</span>`;
        if (typeof data.cupo_restante_hoy === 'number' && data.total > data.cupo_restante_hoy) {
            resumen += ` <span class="warn">Cupo diario de correos: quedan ${data.cupo_restante_hoy} hoy — el resto se enviará automáticamente mañana.</span>`;
        }
        resumenEl.innerHTML = resumen;

        if (!data.muestra.length) {
            bodyEl.innerHTML = '<tr><td colspan="2" style="text-align:center; color:var(--text-muted);">Sin destinatarios</td></tr>';
        } else {
            bodyEl.innerHTML = data.muestra.map(a => {
                const contacto = canal === 'whatsapp' ? a.telefono : a.email;
                return `
        <tr>
          <td>${escapeHtml(`${a.apellido}, ${a.nombre}`)}</td>
          <td>${contacto ? escapeHtml(String(contacto)) : `<span class="sin-email">Sin ${contactoLabel.toLowerCase()}</span>`}</td>
        </tr>
      `;
            }).join('') + (data.total > data.muestra.length
                ? `<tr><td colspan="2" style="text-align:center; color:var(--text-muted);">y ${data.total - data.muestra.length} más…</td></tr>`
                : '');
        }
    } catch (e) {
        resumenEl.textContent = 'No se pudo obtener la vista previa.';
    }
});

// ==========================================
// PLANTILLAS DE EMAIL
// ==========================================
const plantillaSelect = document.getElementById('plantilla_select');
let plantillasCache = [];

async function cargarPlantillas() {
    try {
        const res = await authFetch(PLANTILLAS_API);
        plantillasCache = await res.json();
        const valorPrevio = plantillaSelect.value;
        plantillaSelect.innerHTML = '<option value="">Sin plantilla (texto plano)</option>' +
            plantillasCache.map(p => `<option value="${p.id}">${escapeHtml(p.nombre)}</option>`).join('');
        if (valorPrevio && plantillasCache.some(p => String(p.id) === valorPrevio)) plantillaSelect.value = valorPrevio;
    } catch (e) { console.error(e); }
}
cargarPlantillas();

function abrirGestionPlantillas() {
    renderListaPlantillas();
    document.getElementById('plantillas-modal').style.display = 'flex';
}
function closePlantillasModal() { document.getElementById('plantillas-modal').style.display = 'none'; }

function renderListaPlantillas() {
    const body = document.getElementById('plantillas-lista-body');
    if (!plantillasCache.length) {
        body.innerHTML = '<tr><td colspan="3" style="text-align:center; color:var(--text-muted);">No hay plantillas creadas todavía.</td></tr>';
        return;
    }
    body.innerHTML = plantillasCache.map(p => `
    <tr>
      <td>${escapeHtml(p.nombre)}</td>
      <td><div style="max-width:280px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(p.asunto)}</div></td>
      <td>
        <button type="button" class="btn-wa-inline" title="Editar" onclick="editarPlantilla(${p.id})"><span class="material-icons">edit</span></button>
        <button type="button" class="btn-wa-inline" title="Eliminar" onclick="eliminarPlantilla(${p.id})" style="border-color:var(--color-danger); color:var(--color-danger); background:var(--color-danger-light);"><span class="material-icons">delete</span></button>
      </td>
    </tr>
  `).join('');
}

function editarPlantilla(id) {
    const p = plantillasCache.find(x => x.id === id);
    if (!p) return;
    document.getElementById('plantilla-edit-id').value = p.id;
    document.getElementById('plantilla-nombre').value = p.nombre;
    document.getElementById('plantilla-asunto').value = p.asunto;
    document.getElementById('plantilla-cuerpo').value = p.cuerpo_html;
    document.getElementById('btn-plantilla-guardar').textContent = 'Guardar cambios';
    document.getElementById('btn-plantilla-cancelar-edicion').style.display = 'inline-flex';
}

function cancelarEdicionPlantilla() {
    document.getElementById('plantilla-form').reset();
    document.getElementById('plantilla-edit-id').value = '';
    document.getElementById('btn-plantilla-guardar').textContent = 'Crear plantilla';
    document.getElementById('btn-plantilla-cancelar-edicion').style.display = 'none';
}

async function eliminarPlantilla(id) {
    const ok = await showConfirm('¿Seguro que deseas eliminar esta plantilla?', 'Eliminar Plantilla');
    if (!ok) return;
    await authFetch(`${PLANTILLAS_API}${id}/`, { method: 'DELETE' });
    showAlert('Plantilla eliminada correctamente');
    await cargarPlantillas();
    renderListaPlantillas();
}

document.getElementById('plantilla-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const id = document.getElementById('plantilla-edit-id').value;
    const payload = {
        nombre: document.getElementById('plantilla-nombre').value,
        asunto: document.getElementById('plantilla-asunto').value,
        cuerpo_html: document.getElementById('plantilla-cuerpo').value,
    };
    const url = id ? `${PLANTILLAS_API}${id}/` : PLANTILLAS_API;
    const method = id ? 'PUT' : 'POST';

    try {
        const res = await authFetch(url, {
            method,
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error('Error al guardar la plantilla');
        showAlert(id ? 'Plantilla actualizada' : 'Plantilla creada', 'success');
        cancelarEdicionPlantilla();
        await cargarPlantillas();
        renderListaPlantillas();
    } catch (err) {
        showAlert(err.message, 'error');
    }
});

// ==========================================
// CRUD & FORMULARIO
// ==========================================
const form = document.getElementById('mensaje-form');
const containerFecha = document.getElementById('container-fecha');
const containerTitulo = document.getElementById('container-titulo');
const inputFecha = document.getElementById('fecha_envio');
const inputTitulo = document.getElementById('titulo');
const inputDesc = document.getElementById('descripcion');
const selectTipo = document.getElementById('tipo_envio');
let isScheduled = false;

// Modales
function closeTipoModal() { document.getElementById('tipo-modal').style.display = 'none'; }
function closeMainModal() { document.getElementById('main-modal').style.display = 'none'; }

document.getElementById('fab-btn').addEventListener('click', () => { document.getElementById('tipo-modal').style.display = 'flex'; });

document.getElementById('btn-choice-instant').addEventListener('click', () => { isScheduled = false; setupForm(false); });
document.getElementById('btn-choice-scheduled').addEventListener('click', () => { isScheduled = true; setupForm(true); });

// EVENTO: Cambio de tipo en el modal (Ocultar Título y Fecha)
selectTipo.addEventListener('change', (e) => {
    const val = e.target.value;

    // Reset de estilos de validación
    inputTitulo.classList.remove('has-error');
    inputFecha.classList.remove('has-error');

    if (val === 'whatsapp') {
        // WhatsApp: Ocultar todo
        containerFecha.classList.add('oculto');
        containerTitulo.classList.add('oculto');
        inputFecha.required = false; inputFecha.value = '';
        inputTitulo.required = false;
        isScheduled = false;
    } else {
        // Correo: Mostrar título siempre
        containerTitulo.classList.remove('oculto');
        inputTitulo.required = true;

        // Fecha depende si era programado
        if (form.dataset.esProgramado === 'true') {
            containerFecha.classList.remove('oculto');
            inputFecha.required = true;
            isScheduled = true;
        } else {
            containerFecha.classList.add('oculto');
            inputFecha.required = false;
        }
    }
});

function setupForm(scheduled, editData = null) {
    closeTipoModal();
    document.getElementById('main-modal').style.display = 'flex';
    document.getElementById('form-error').style.display = 'none';
    form.dataset.esProgramado = scheduled ? 'true' : 'false';

    // Limpiar validaciones visuales previas
    const inputs = form.querySelectorAll('input, textarea, select');
    inputs.forEach(i => i.classList.remove('has-error'));

    if (!editData) {
        form.reset();
        acAlumnos.clear(); acCarreras.clear();
        resetFiltrosAdicionales();
        plantillaSelect.value = '';
        delete form.dataset.editId;
        document.getElementById('main-modal-title').textContent = 'Nuevo Mensaje';
    } else {
        document.getElementById('main-modal-title').textContent = `Editar Mensaje #${editData.id}`;
        form.dataset.editId = editData.id;
        inputTitulo.value = editData.titulo;
        inputDesc.value = editData.descripcion;
        const als = (editData.destino_deudores_info || []).map(d => ({ id: d.id_alumno, name: `${d.apellido}, ${d.nombre}` }));
        const crs = (editData.destino_carrera_info || []).map(c => ({ id: c.id_carrera, name: c.descripcion }));
        acAlumnos.set(als); acCarreras.set(crs);

        resetFiltrosAdicionales();
        const filtros = editData.filtros || {};
        document.getElementById('filtro-deudores').checked = !!filtros.solo_deudores;
        document.getElementById('filtro-egresados').checked = !!filtros.solo_egresados;
        document.getElementById('filtro-ingresante-anio').value = filtros.ingresante_anio || '';
        if (filtros.localidades && filtros.localidades.length) {
            acLocalidades.set(filtros.localidades.map(id => ({ id, name: `Localidad #${id}` })));
        }
        plantillaSelect.value = editData.plantilla || '';
    }

    if (scheduled) {
        containerFecha.classList.remove('oculto');
        containerTitulo.classList.remove('oculto');
        inputFecha.required = true;
        inputTitulo.required = true;
        selectTipo.innerHTML = `<option value="correo" selected>Correo Electrónico</option>`;
        selectTipo.disabled = true;
        if (editData && editData.fecha_envio) inputFecha.value = toDatetimeLocal(editData.fecha_envio);
    } else {
        // Modo Instantáneo
        containerFecha.classList.add('oculto');
        inputFecha.required = false;
        inputFecha.value = '';

        selectTipo.disabled = false;
        selectTipo.innerHTML = `
      <option value="whatsapp">WhatsApp (Instantáneo)</option>
      <option value="correo">Correo Electrónico</option>
    `;

        if (editData) {
            selectTipo.value = editData.tipo_envio;
            // Disparar evento para ajustar visibilidad según lo que tenga el mensaje editado
            selectTipo.dispatchEvent(new Event('change'));
        } else {
            // Default a WhatsApp al abrir instantáneo nuevo
            selectTipo.value = 'whatsapp';
            selectTipo.dispatchEvent(new Event('change'));
        }
    }
}

// SUBMIT CON VALIDACIÓN VISUAL
form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btnSave = document.getElementById('btn-save');

    // 1. Validación manual
    let isValid = true;
    const tipoFinal = selectTipo.disabled ? 'correo' : selectTipo.value;

    // Validar Título solo si es Correo
    if (tipoFinal === 'correo' && !inputTitulo.value.trim()) {
        inputTitulo.classList.add('has-error');
        isValid = false;
    } else {
        inputTitulo.classList.remove('has-error');
    }

    // Validar Descripción siempre
    if (!inputDesc.value.trim()) {
        inputDesc.classList.add('has-error');
        isValid = false;
    } else {
        inputDesc.classList.remove('has-error');
    }

    if (!isValid) {
        showAlert('Por favor completa los campos marcados en rojo', 'error');
        return;
    }

    btnSave.disabled = true;
    btnSave.textContent = 'Guardando...';

    // Si es WhatsApp, el título va vacío visualmente pero el backend puede requerirlo.
    // Ponemos uno por defecto.
    const tituloFinal = (tipoFinal === 'whatsapp') ? 'Mensaje WhatsApp' : inputTitulo.value;

    const payload = {
        titulo: tituloFinal,
        descripcion: inputDesc.value,
        tipo_envio: tipoFinal,
        fecha_envio: inputFecha.value || null,
        en_programado: isScheduled,
        estado_envio: isScheduled ? 'pendiente' : 'enviado',
        destino_deudores: acAlumnos.getIds(),
        destino_carrera: acCarreras.getIds(),
        filtros: (tipoFinal === 'correo') ? getFiltrosAdicionales() : {},
        plantilla: (tipoFinal === 'correo' && plantillaSelect.value) ? parseInt(plantillaSelect.value, 10) : null
    };

    const editId = form.dataset.editId;
    const url = editId ? `${API_BASE}${editId}/` : API_BASE;
    const method = editId ? 'PUT' : 'POST';

    try {
        const res = await authFetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify(payload)
        });

        if (!res.ok) throw new Error('Error al guardar');
        const data = await res.json();

        showAlert(editId ? 'Actualizado correctamente' : 'Creado con éxito');
        closeMainModal();
        loadData(appState.page);

        // Auto envío WhatsApp
        if (!editId && tipoFinal === 'whatsapp' && !isScheduled) {
            if (data.destino_deudores_info && data.destino_deudores_info.length > 0) {
                setTimeout(() => {
                    if (confirm(`Se guardó el registro. ¿Abrir WhatsApp para enviar a ${data.destino_deudores_info.length} personas?`)) {
                        data.destino_deudores_info.forEach(d => abrirWhatsApp(d.telefono, data.descripcion));
                    }
                }, 500);
            }
        }

    } catch (err) {
        showAlert(err.message, 'error');
    } finally {
        btnSave.disabled = false;
        btnSave.textContent = 'Guardar Mensaje';
    }
});

// ==========================================
// CARGA DE DATOS & RENDER
// ==========================================
const tbody = document.getElementById('mensajes-body');
let cacheData = {};

// Paginador global (shared/js/paginador.js), modo server-side
const pager = crearPaginador(document.getElementById('paginador'), {
    porPagina:    20,
    etiqueta:     'mensajes',
    claveStorage: 'mensajes',
    embebido:     true,
    onChange:     () => loadData(pager.pagina),
});

// Orden por columna (componente global shared/js/ordenador.js, modo manual):
// la grilla pagina en el servidor, así que el orden lo aplica el backend.
habilitarOrden(document.getElementById('tablaMensajes'), {
    onOrden: (campo, asc) => {
        appState.ordering = (asc ? '' : '-') + campo;
        loadData(1);
    },
});

async function loadData(page = 1) {
    pager.irA(page);
    tbody.innerHTML = '<tr><td colspan="8" style="text-align:center; padding:20px; color:#999;">Cargando...</td></tr>';
    try {
        const url = new URL(API_BASE, window.location.origin);
        if (appState.filter) url.searchParams.set('tipo_envio', appState.filter);
        if (appState.search) url.searchParams.set('search', appState.search);
        url.searchParams.set('page', pager.pagina);
        url.searchParams.set('page_size', pager.porPagina);
        if (appState.ordering) url.searchParams.set('ordering', appState.ordering);

        const res = await authFetch(url);
        const data = await res.json();
        renderTable(data.results || []);

        appState.page = pager.pagina;
        pager.setTotal(data.count || 0);
        document.getElementById('mensajes-empty').style.display = (data.results || []).length ? 'none' : 'block';
    } catch (err) { console.error(err); }
}

function renderTable(rows) {
    tbody.innerHTML = '';
    cacheData = {};

    rows.forEach(row => {
        cacheData[row.id] = row;
        const tr = document.createElement('tr');
        tr.dataset.id = row.id;

        let badge = row.tipo_envio === 'whatsapp'
            ? `<span class="badge badge-whatsapp">WhatsApp</span>`
            : `<span class="badge badge-email">Email</span>`;

        let alumnosHtml = '';
        if (row.destino_deudores_info) {
            alumnosHtml = row.destino_deudores_info.map(d => {
                const name = escapeHtml(`${d.apellido}, ${d.nombre}`);
                let btn = '';
                // BOTÓN ENVIAR AHORA (Alineado a la derecha con flex)
                if (row.tipo_envio === 'whatsapp') {
                    const msgSafe = (row.descripcion || '').replace(/'/g, "\\'");
                    btn = `<button class="btn-wa-inline" onclick="event.stopPropagation(); abrirWhatsApp('${d.telefono}', '${msgSafe}')" title="Enviar ahora">
            <span class="material-icons">send</span>
          </button>`;
                }
                return `<div class="alumno-cell-row">
            <span>${name}</span>
            ${btn}
        </div>`;
            }).join('');
            if (alumnosHtml) alumnosHtml = `<div class="alumnos-cell-list">${alumnosHtml}</div>`;
        }

        const carreras = (row.destino_carrera_info || []).map(c => c.descripcion).join(', ');

        let enviosHtml = '<span style="color:var(--text-muted);">—</span>';
        if (row.envios_resumen) {
            const r = row.envios_resumen;
            enviosHtml = `<button type="button" class="btn-link-envios" title="Ver detalle de envíos" onclick="event.stopPropagation(); verDetalleEnvios(${row.id})">${r.enviados}/${r.total}</button>`;
            if (r.fallidos > 0) {
                enviosHtml += ` <button class="btn-wa-inline" title="Reenviar ${r.fallidos} fallido(s)" onclick="event.stopPropagation(); reenviarFallidos(${row.id})">
          <span class="material-icons">refresh</span>
        </button>`;
            }
        }

        tr.innerHTML = `
      <td><span style="color:var(--text-muted); font-weight:600;">#${row.id}</span></td>
      <td>${escapeHtml(row.titulo)}</td>
      <td><div style="max-width:250px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(row.descripcion)}</div></td>
      <td>${badge}</td>
      <td>${formatDate(row.fecha_envio)}</td>
      <td>${alumnosHtml}</td>
      <td>${escapeHtml(carreras)}</td>
      <td>${enviosHtml}</td>
    `;

        tr.addEventListener('click', (e) => {
            if (e.target.closest('.btn-wa-inline') || e.target.closest('.btn-link-envios')) return;
            const item = cacheData[row.id];
            if (appState.mode === 'edit') {
                isScheduled = item.en_programado;
                setupForm(isScheduled, item);
            } else if (appState.mode === 'delete') deleteItem(row.id);
        });

        tbody.appendChild(tr);
    });
}

// Listeners
document.getElementById('filtro-tipo').addEventListener('change', e => { appState.filter = e.target.value; loadData(1); });
let st;
document.getElementById('search-input').addEventListener('input', e => { clearTimeout(st); st = setTimeout(() => { appState.search = e.target.value.trim(); loadData(1); }, 400); });
document.getElementById('btn-refresh').addEventListener('click', () => loadData(appState.page));

// Reenviar fallidos
async function reenviarFallidos(id) {
    try {
        const res = await authFetch(`${API_BASE}${id}/reenviar-fallidos/`, { method: 'POST', headers: { 'X-CSRFToken': csrftoken } });
        const data = await res.json();
        showAlert(`Reenviando a ${data.reenviados} destinatario(s)...`);
        setTimeout(() => loadData(appState.page), 2000);
    } catch (e) {
        showAlert('No se pudo reenviar', 'error');
    }
}

// Detalle de envíos (quién falló y por qué)
function closeEnviosModal() { document.getElementById('envios-modal').style.display = 'none'; }

async function verDetalleEnvios(id) {
    const body = document.getElementById('envios-detalle-body');
    body.innerHTML = '<tr><td colspan="4" style="text-align:center; color:var(--text-muted);">Cargando...</td></tr>';
    document.getElementById('envios-modal').style.display = 'flex';

    try {
        const res = await authFetch(`${API_BASE}${id}/envios/`);
        const envios = await res.json();
        if (!envios.length) {
            body.innerHTML = '<tr><td colspan="4" style="text-align:center; color:var(--text-muted);">Sin envíos registrados.</td></tr>';
            return;
        }
        const badgeEstado = {
            enviado: '<span class="badge" style="background:var(--color-success-light); color:var(--color-success-dark);">Enviado</span>',
            fallido: '<span class="badge" style="background:var(--color-danger-light); color:var(--color-danger);">Fallido</span>',
            pendiente: '<span class="badge" style="background:var(--color-warning-light); color:var(--color-warning);">Pendiente</span>',
        };
        body.innerHTML = envios.map(e => `
      <tr>
        <td>${escapeHtml(e.alumno_nombre || '—')}</td>
        <td>${escapeHtml(e.email)}</td>
        <td>${badgeEstado[e.estado] || e.estado}</td>
        <td style="max-width:220px; white-space:normal; font-size:0.8rem; color:var(--text-muted);">${e.error ? escapeHtml(e.error) : ''}</td>
      </tr>
    `).join('');
    } catch (e) {
        body.innerHTML = '<tr><td colspan="4" style="text-align:center; color:var(--color-danger);">No se pudo cargar el detalle.</td></tr>';
    }
}

// Delete logic
async function deleteItem(id) {
    const ok = await showConfirm('¿Seguro que deseas eliminar este mensaje?', 'Eliminar Mensaje');
    if (!ok) return;
    await authFetch(`${API_BASE}${id}/`, { method: 'DELETE', headers: { 'X-CSRFToken': csrftoken } });
    showAlert('Eliminado correctamente');
    loadData(appState.page);
    setMode('normal');
}

loadData(1);