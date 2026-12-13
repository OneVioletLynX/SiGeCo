/*
 * Lo común de las pantallas de Reportes.
 *
 *   descargarReporte(ruta, params, nombre, boton)   PDF o Excel del backend
 *   descargarExcel(reporte, params, nombre, boton)  /api/reportes/exportar/<reporte>/
 *   cargarCarreras(select)                          opciones de carrera
 *   rangoValido(desde, hasta)                       avisa si "Desde" > "Hasta"
 *
 * Los archivos se piden con authFetch (la sesión va en cookies) y se descargan
 * como blob: el servidor deja el registro en los logs de Reportes.
 */
const API_REPORTES = window.API_BASE;

async function descargarReporte(ruta, params, nombre, boton) {
    const url = new URL(API_REPORTES + ruta);
    Object.entries(params || {}).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
    });
    const liberar = boton ? botonOcupado(boton, "Generando…") : () => {};
    try {
        const resp = await authFetch(url.toString());
        if (!resp || !resp.ok) {
            showAlert("No se pudo generar el archivo. Volvé a intentar en un momento.", "error");
            return;
        }
        const blobUrl = URL.createObjectURL(await resp.blob());
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = nombre;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
    } catch (ex) {
        console.error(ex);
        showAlert("No se pudo generar el archivo. Revisá la conexión.", "error");
    } finally {
        liberar();
    }
}

function descargarExcel(reporte, params, nombre, boton) {
    return descargarReporte(`/api/reportes/exportar/${reporte}/`, params, nombre, boton);
}

async function cargarCarreras(select) {
    const resp = await authFetch(`${API_REPORTES}/api/carreras/`);
    if (!resp || !resp.ok) return [];
    const carreras = await resp.json();
    carreras.forEach((c) => select.add(new Option(c.descripcion, c.id_carrera)));
    return carreras;
}

function rangoValido(desde, hasta) {
    if (desde.value && hasta.value && desde.value > hasta.value) {
        showAlert("Revisá las fechas. \"Desde\" no puede ser posterior a \"Hasta\".", "error");
        return false;
    }
    return true;
}

// ¿El rol puede ver Cobros? (pagos anulados). Es solo para la pantalla: el servidor también lo controla.
function puedeVerCobros() {
    const permisos = JSON.parse(localStorage.getItem("sigeco_permisos") || "[]");
    return permisos.includes("cobros");
}
