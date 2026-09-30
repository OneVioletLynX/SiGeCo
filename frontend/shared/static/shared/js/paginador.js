// =====================================================
// PAGINADOR GLOBAL (barra compacta, pie de tabla)
// =====================================================
// Uso:
//   const pager = crearPaginador(document.getElementById("paginador"), {
//     porPagina: 20,
//     etiqueta:  "alumnos",               // "1–20 de 1.379 alumnos"
//     claveStorage: "alumnos",            // recuerda "filas por página" por pantalla
//     onChange: () => mostrarPagina(),    // se llama al cambiar de página o de tamaño
//   });
//   pager.setTotal(datos.length);        // cada vez que cambian los datos filtrados
//   const filas = pager.recortar(datos); // porción de la página actual
//   pager.irA(1);                        // volver a la primera (sin disparar onChange)
//
// Dos modos de uso:
//  - Client-side (Alumnos, listado de Cobros): los datos ya están en memoria;
//    onChange re-renderiza y se usa pager.recortar(datos).
//  - Server-side (Mensajería, Auditoría, Logs): onChange vuelve a pedir al
//    backend con pager.pagina / pager.porPagina (o pager.offset) y, con la
//    respuesta, se llama pager.setTotal(totalDelBackend).
//
// Opción `embebido: true` → la barra va dentro de una card (no pegada debajo
// de un <table>): sin sombra ni esquinas propias, solo el borde superior.
//
// ESTÁNDAR DEL PROYECTO: toda grilla/listado paginado nuevo usa este
// componente (ver estilos.md §5 "Paginador"). No crear paginadores propios.

(function () {
  const OPCIONES_POR_PAGINA = [10, 20, 50, 100];

  function leerPreferencia(clave, porDefecto) {
    if (!clave) return porDefecto;
    try {
      const v = parseInt(localStorage.getItem(`sigeco_pager_${clave}`), 10);
      return OPCIONES_POR_PAGINA.includes(v) ? v : porDefecto;
    } catch { return porDefecto; }
  }

  function guardarPreferencia(clave, valor) {
    if (!clave) return;
    try { localStorage.setItem(`sigeco_pager_${clave}`, String(valor)); } catch { /* sin storage */ }
  }

  function numero(n) {
    return Number(n).toLocaleString("es-AR");
  }

  window.crearPaginador = function (contenedor, opciones = {}) {
    const etiqueta = opciones.etiqueta || "resultados";
    const onChange = opciones.onChange || (() => {});
    const clave    = opciones.claveStorage || null;

    let porPagina = leerPreferencia(clave, opciones.porPagina || 20);
    let pagina    = 1;
    let total     = 0;

    const totalPaginas = () => Math.max(1, Math.ceil(total / porPagina));

    contenedor.classList.add("pager-bar");
    if (opciones.embebido) contenedor.classList.add("pager-embebido");
    contenedor.setAttribute("role", "navigation");
    contenedor.setAttribute("aria-label", "Paginación");
    contenedor.innerHTML = `
      <label class="pager-size">
        Filas
        <select class="pager-size-select">
          ${OPCIONES_POR_PAGINA.map(n => `<option value="${n}">${n}</option>`).join("")}
        </select>
      </label>
      <span class="pager-info"></span>
      <div class="pager-nav">
        <button type="button" class="pager-btn" data-ir="primera" title="Primera página" aria-label="Primera página">
          <span class="material-icons">first_page</span>
        </button>
        <button type="button" class="pager-btn" data-ir="anterior" title="Página anterior" aria-label="Página anterior">
          <span class="material-icons">chevron_left</span>
        </button>
        <span class="pager-pagina">
          Página
          <input type="number" class="pager-input" min="1" aria-label="Número de página">
          de <span class="pager-total"></span>
        </span>
        <button type="button" class="pager-btn" data-ir="siguiente" title="Página siguiente" aria-label="Página siguiente">
          <span class="material-icons">chevron_right</span>
        </button>
        <button type="button" class="pager-btn" data-ir="ultima" title="Última página" aria-label="Última página">
          <span class="material-icons">last_page</span>
        </button>
      </div>`;

    const selTamanio = contenedor.querySelector(".pager-size-select");
    const info       = contenedor.querySelector(".pager-info");
    const input      = contenedor.querySelector(".pager-input");
    const spanTotal  = contenedor.querySelector(".pager-total");
    const botones    = {};
    contenedor.querySelectorAll(".pager-btn").forEach(b => { botones[b.dataset.ir] = b; });

    selTamanio.value = String(porPagina);

    function render() {
      const tp = totalPaginas();
      if (pagina > tp) pagina = tp;

      // Sin resultados no hay nada que paginar
      contenedor.hidden = total === 0;

      const desde = total === 0 ? 0 : (pagina - 1) * porPagina + 1;
      const hasta = Math.min(pagina * porPagina, total);
      info.textContent = `${numero(desde)}–${numero(hasta)} de ${numero(total)} ${etiqueta}`;

      input.value = pagina;
      input.max   = tp;
      spanTotal.textContent = numero(tp);

      botones.primera.disabled   = pagina <= 1;
      botones.anterior.disabled  = pagina <= 1;
      botones.siguiente.disabled = pagina >= tp;
      botones.ultima.disabled    = pagina >= tp;
      contenedor.querySelector(".pager-nav").classList.toggle("pager-nav-unica", tp <= 1);
    }

    function cambiarA(nueva) {
      const destino = Math.min(Math.max(1, nueva), totalPaginas());
      if (destino === pagina) { render(); return; }
      pagina = destino;
      render();
      onChange();
    }

    botones.primera.addEventListener("click",   () => cambiarA(1));
    botones.anterior.addEventListener("click",  () => cambiarA(pagina - 1));
    botones.siguiente.addEventListener("click", () => cambiarA(pagina + 1));
    botones.ultima.addEventListener("click",    () => cambiarA(totalPaginas()));

    // Ir a una página escribiendo el número (Enter o al salir del campo)
    function confirmarInput() {
      const n = parseInt(input.value, 10);
      if (Number.isNaN(n)) { render(); return; }
      cambiarA(n);
    }
    input.addEventListener("keydown", e => {
      if (e.key === "Enter") { e.preventDefault(); confirmarInput(); input.blur(); }
      if (e.key === "Escape") { render(); input.blur(); }
    });
    input.addEventListener("change", confirmarInput);
    input.addEventListener("focus", () => input.select());

    selTamanio.addEventListener("change", () => {
      // Mantener visible el primer registro que se estaba viendo
      const primerIndice = (pagina - 1) * porPagina;
      porPagina = parseInt(selTamanio.value, 10);
      guardarPreferencia(clave, porPagina);
      pagina = Math.floor(primerIndice / porPagina) + 1;
      render();
      onChange();
    });

    render();

    return {
      get pagina()    { return pagina; },
      get porPagina() { return porPagina; },
      get offset()    { return (pagina - 1) * porPagina; },
      setTotal(n)     { total = n; render(); },
      irA(n)          { pagina = Math.max(1, n); render(); },
      recortar(arr)   {
        const inicio = (pagina - 1) * porPagina;
        return arr.slice(inicio, inicio + porPagina);
      },
    };
  };
})();
