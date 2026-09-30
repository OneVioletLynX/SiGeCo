// =====================================================
// ORDENAMIENTO GLOBAL DE GRILLAS (click en el encabezado)
// =====================================================
// ESTÁNDAR DEL PROYECTO (ver estilos.md §5 "Encabezados ordenables"):
// toda grilla es ordenable haciendo click en el título de la columna.
// Click en la misma columna alterna ascendente → descendente.
//
// Dos modos:
//
// 1) AUTOMÁTICO (tablas simples, sin paginar): no hay que hacer nada.
//    Este archivo ordena solo cualquier <table> de la página, incluidas las
//    que se agreguen después (modales, contenido cargado por JS). Ordena las
//    filas del <tbody> por el texto de la celda, detectando el tipo de
//    columna (número, moneda $1.234, porcentaje, fecha dd/mm/aaaa o texto).
//    Si la pantalla vuelve a renderizar el <tbody> (filtros, recarga), se
//    reaplica el orden elegido.
//
// 2) MANUAL (grillas paginadas: el orden tiene que aplicarse a TODOS los
//    datos, no solo a la página visible). La tabla lleva data-orden="manual"
//    en el HTML y la pantalla llama:
//      habilitarOrden(tabla, { onOrden: (campo, asc) => { ...ordenar y re-renderizar... } });
//    Solo son ordenables los <th data-sort="campo">. Para ordenar un array
//    con el mismo criterio que el modo automático: ordenarPor(arr, fnClave, asc).
//
// Marcas en el HTML:
//   <table data-no-ordenar>      → la tabla no se ordena (ej. matriz de permisos)
//   <th data-no-sort>            → esa columna no se ordena
//   th.acciones-col / th vacío   → no se ordenan nunca
//   <td data-sort-value="...">   → valor a usar en vez del texto de la celda
//   <tr data-fijo>               → fila que no se mueve (ej. totales); queda al final
// Las filas con una sola celda con colspan (Cargando…, Sin datos) se ignoran.

(function () {

  // ---------- Interpretación de valores ----------

  const RE_FECHA   = /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:,?\s+(\d{1,2}):(\d{2}))?$/;
  const RE_MILES   = /^-?\d{1,3}(\.\d{3})+(,\d+)?$/;   // 1.379  /  32.377.000,50
  const RE_DECIMAL = /^-?\d+([.,]\d+)?$/;               // 12  /  12.5  /  12,5

  function aNumero(texto) {
    let t = texto.replace(/[$%\s]/g, "").replace(/^ARS/i, "");
    if (RE_MILES.test(t))   return parseFloat(t.replace(/\./g, "").replace(",", "."));
    if (RE_DECIMAL.test(t)) return parseFloat(t.replace(",", "."));
    return null;
  }

  function aFecha(texto) {
    const m = texto.match(RE_FECHA);
    if (!m) return null;
    const [, d, mes, a, h = 0, min = 0] = m;
    return new Date(+a, +mes - 1, +d, +h, +min).getTime();
  }

  const VACIOS = new Set(["", "-", "—", "–", "sin datos", "sin configurar"]);
  const esVacio = v => v === null || v === undefined || VACIOS.has(String(v).trim().toLowerCase());

  const collator = new Intl.Collator("es", { sensitivity: "base", numeric: true });

  // Compara dos valores "crudos" (texto, número o fecha). Vacíos siempre al final.
  function compararValores(a, b, asc = true) {
    const va = esVacio(a), vb = esVacio(b);
    if (va || vb) return va === vb ? 0 : (va ? 1 : -1);
    const dir = asc ? 1 : -1;
    if (typeof a === "number" && typeof b === "number") return dir * (a - b);
    if (a instanceof Date && b instanceof Date) return dir * (a - b);
    const sa = String(a).trim(), sb = String(b).trim();
    const fa = aFecha(sa), fb = aFecha(sb);
    if (fa !== null && fb !== null) return dir * (fa - fb);
    const na = aNumero(sa), nb = aNumero(sb);
    if (na !== null && nb !== null) return dir * (na - nb);
    return dir * collator.compare(sa, sb);
  }

  // Ordena un array (copia estable) por una función clave.
  function ordenarPor(arr, fnClave, asc = true) {
    return arr
      .map((item, i) => ({ item, i, k: fnClave(item) }))
      .sort((x, y) => compararValores(x.k, y.k, asc) || x.i - y.i)
      .map(x => x.item);
  }

  // ---------- Encabezados ----------

  function esOrdenable(th, manual) {
    if (manual) return th.hasAttribute("data-sort");
    if (th.hasAttribute("data-no-sort") || th.classList.contains("acciones-col")) return false;
    const texto = th.textContent.replace(/unfold_more|arrow_upward|arrow_downward/g, "").trim();
    return texto !== "" && texto.toLowerCase() !== "acciones";
  }

  function decorar(tabla, estado) {
    const ths = tabla.tHead ? tabla.tHead.querySelectorAll("th") : [];
    ths.forEach(th => {
      if (!esOrdenable(th, estado.manual)) return;
      th.classList.add("sortable");
      if (!th.querySelector(".sort-icon")) {
        const icono = document.createElement("span");
        icono.className = "material-icons sort-icon";
        icono.textContent = "unfold_more";
        th.appendChild(icono);
      }
    });
    pintarEstado(tabla, estado);
  }

  function claveDe(th) {
    return th.dataset.sort || String(th.cellIndex);
  }

  function pintarEstado(tabla, estado) {
    if (!tabla.tHead) return;
    tabla.tHead.querySelectorAll("th.sortable").forEach(th => {
      const activo = claveDe(th) === estado.campo;
      th.classList.toggle("active", activo);
      th.setAttribute("aria-sort", activo ? (estado.asc ? "ascending" : "descending") : "none");
      const icono = th.querySelector(".sort-icon");
      if (icono) icono.textContent = !activo ? "unfold_more" : (estado.asc ? "arrow_upward" : "arrow_downward");
    });
  }

  // ---------- Orden de filas (modo automático) ----------

  function valorCelda(td) {
    if (!td) return "";
    if (td.dataset.sortValue !== undefined) {
      const n = Number(td.dataset.sortValue);
      return td.dataset.sortValue !== "" && !Number.isNaN(n) ? n : td.dataset.sortValue;
    }
    return td.textContent.replace(/\s+/g, " ").trim();
  }

  function ordenarFilas(tabla, estado) {
    const tbody = tabla.tBodies[0];
    if (!tbody || estado.campo === null) return;
    const indice = parseInt(estado.campo, 10);
    const filas = Array.from(tbody.rows);

    const esIgnorable = tr => tr.cells.length === 1 && tr.cells[0].colSpan > 1;
    if (filas.some(esIgnorable)) return;               // Cargando… / Sin datos

    const moviles = filas.filter(tr => !tr.hasAttribute("data-fijo"));
    const fijas   = filas.filter(tr =>  tr.hasAttribute("data-fijo"));
    const orden   = ordenarPor(moviles, tr => valorCelda(tr.cells[indice]), estado.asc);

    estado.reordenando = true;
    orden.concat(fijas).forEach(tr => tbody.appendChild(tr));
    // El observer se dispara como microtarea: liberar el flag después.
    queueMicrotask(() => { estado.reordenando = false; });
  }

  // ---------- API ----------

  function habilitarOrden(tabla, opciones = {}) {
    if (!tabla || tabla.hasAttribute("data-no-ordenar")) return null;
    if (tabla._ordenador) {
      if (opciones.onOrden) tabla._ordenador.onOrden = opciones.onOrden;
      return tabla._ordenador.api;
    }

    const estado = {
      manual:  !!opciones.onOrden || tabla.dataset.orden === "manual",
      onOrden: opciones.onOrden || null,
      campo:   null,
      asc:     true,
      reordenando: false,
    };

    tabla.addEventListener("click", e => {
      const th = e.target.closest("th.sortable");
      if (!th || !tabla.tHead || !tabla.tHead.contains(th)) return;
      const clave = claveDe(th);
      if (estado.campo === clave) estado.asc = !estado.asc;
      else { estado.campo = clave; estado.asc = true; }
      pintarEstado(tabla, estado);
      if (estado.manual) estado.onOrden && estado.onOrden(estado.campo, estado.asc);
      else ordenarFilas(tabla, estado);
    });

    decorar(tabla, estado);

    // Re-decorar si la pantalla regenera el <thead> y re-ordenar si regenera
    // el <tbody> (filtros, recargas). Se observa la tabla y sus secciones.
    const observer = new MutationObserver(mutaciones => {
      if (estado.reordenando) return;
      let tocoHead = false, tocoBody = false;
      mutaciones.forEach(m => {
        const t = m.target;
        if (t === tabla) { tocoHead = true; tocoBody = true; }
        else if (t.tagName === "THEAD" || (t.tagName === "TR" && t.parentNode && t.parentNode.tagName === "THEAD")) tocoHead = true;
        else tocoBody = true;
      });
      if (tocoHead) decorar(tabla, estado);
      if (tocoBody && !estado.manual) ordenarFilas(tabla, estado);
    });
    observer.observe(tabla, { childList: true });
    Array.from(tabla.children).forEach(sec => observer.observe(sec, { childList: true }));
    if (tabla.tHead) Array.from(tabla.tHead.rows).forEach(tr => observer.observe(tr, { childList: true }));
    // Si se reemplazan las secciones enteras, observar las nuevas
    new MutationObserver(() => {
      Array.from(tabla.children).forEach(sec => observer.observe(sec, { childList: true }));
    }).observe(tabla, { childList: true });

    const api = {
      get campo() { return estado.campo; },
      get asc()   { return estado.asc; },
      reset() { estado.campo = null; estado.asc = true; pintarEstado(tabla, estado); },
    };
    tabla._ordenador = { api, get onOrden() { return estado.onOrden; }, set onOrden(f) { estado.onOrden = f; estado.manual = true; } };
    return api;
  }

  // ---------- Auto-inicialización ----------

  function inicializarEn(raiz) {
    const tablas = raiz.tagName === "TABLE" ? [raiz] : raiz.querySelectorAll ? raiz.querySelectorAll("table") : [];
    tablas.forEach(t => {
      if (t.dataset.orden === "manual") return;   // la inicializa la propia pantalla
      habilitarOrden(t);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    inicializarEn(document);
    // Tablas que aparecen después (modales, contenido cargado por JS)
    new MutationObserver(muts => {
      muts.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1) inicializarEn(n); }));
    }).observe(document.body, { childList: true, subtree: true });
  });

  window.habilitarOrden   = habilitarOrden;
  window.ordenarPor       = ordenarPor;
  window.compararValores  = compararValores;
})();
