/*
 * Gráficos de Estadísticas y Reportes con un solo estilo (REP-46).
 * El backend manda solo los datos; acá se arma la opción de ECharts.
 *
 *   graficoBarras(el, categorias, valores, {pesos, horizontal, nombre})
 *   graficoSeries(el, categorias, [{nombre, valores}], {tipo: "line"|"bar"})
 *   graficoVacio(el, titulo, detalle)
 *
 * Colores en orden fijo, validados para daltonismo: azul, naranja, aguamarina.
 * Un gráfico con una sola serie usa el azul.
 */
(function () {
    const COLORES = ["#257de0", "#f47230", "#00b894"];
    const TEXTO = "#6b7280";
    const GRILLA = "#eef0f3";
    const MAX_ETIQUETA = 22;

    function enPesos(v, decimales) {
        return "$ " + Number(v || 0).toLocaleString("es-AR", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
    }

    function numero(v) {
        return Number(v || 0).toLocaleString("es-AR");
    }

    // Etiquetas largas (carreras, localidades) se cortan con "…"; el detalle muestra el nombre completo
    function corta(texto) {
        const t = String(texto ?? "");
        return t.length > MAX_ETIQUETA ? t.slice(0, MAX_ETIQUETA - 1) + "…" : t;
    }

    function iniciar(el) {
        if (!el) return null;
        el.querySelector(".state-box")?.remove();
        el.classList.remove("grafico-vacio");
        return echarts.getInstanceByDom(el) || echarts.init(el, null, { renderer: "svg" });
    }

    function ejeCategorias(categorias, horizontal) {
        return {
            type: "category",
            data: categorias,
            inverse: horizontal,
            axisTick: { show: false },
            axisLine: { lineStyle: { color: GRILLA } },
            axisLabel: { color: TEXTO, fontSize: 11, formatter: corta, hideOverlap: true },
        };
    }

    function ejeValores(pesos) {
        return {
            type: "value",
            minInterval: pesos ? 0 : 1,
            splitLine: { lineStyle: { color: GRILLA } },
            axisLabel: { color: TEXTO, fontSize: 11, formatter: (v) => (pesos ? enPesos(v, 0) : numero(v)) },
        };
    }

    function base(pesos) {
        return {
            color: COLORES,
            textStyle: { fontFamily: "inherit" },
            grid: { left: 8, right: 36, top: 16, bottom: 8, containLabel: true },
            tooltip: {
                trigger: "axis",
                axisPointer: { type: "shadow", shadowStyle: { color: "rgba(37,125,224,0.06)" } },
                valueFormatter: (v) => (pesos ? enPesos(v, 2) : numero(v)),
            },
        };
    }

    window.graficoBarras = function (el, categorias, valores, opciones = {}) {
        const chart = iniciar(el);
        if (!chart) return;
        const { pesos = false, horizontal = false, nombre = "" } = opciones;
        const cat = ejeCategorias(categorias, horizontal);
        const val = ejeValores(pesos);
        chart.setOption({
            ...base(pesos),
            xAxis: horizontal ? val : cat,
            yAxis: horizontal ? cat : val,
            series: [{
                name: nombre,
                type: "bar",
                data: valores,
                barMaxWidth: 28,
                itemStyle: { borderRadius: horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0] },
            }],
        }, true);
        chart.resize();
    };

    window.graficoSeries = function (el, categorias, series, opciones = {}) {
        const chart = iniciar(el);
        if (!chart) return;
        const { tipo = "bar", pesos = false } = opciones;
        const op = base(pesos);
        if (tipo === "line") op.tooltip.axisPointer = { type: "line", lineStyle: { color: TEXTO } };
        op.grid.top = 40;
        chart.setOption({
            ...op,
            legend: { top: 0, left: 0, icon: "roundRect", itemWidth: 12, itemHeight: 12, textStyle: { color: TEXTO } },
            xAxis: ejeCategorias(categorias, false),
            yAxis: ejeValores(pesos),
            series: series.map((s) => (tipo === "line"
                ? { name: s.nombre, type: "line", data: s.valores, symbolSize: 8, lineStyle: { width: 2 } }
                : { name: s.nombre, type: "bar", data: s.valores, barMaxWidth: 22, barGap: "10%",
                    itemStyle: { borderRadius: [4, 4, 0, 0] } })),
        }, true);
        chart.resize();
    };

    window.graficoVacio = function (el, titulo, detalle) {
        if (!el) return;
        echarts.getInstanceByDom(el)?.dispose();
        el.classList.add("grafico-vacio");
        el.innerHTML = stateBox("vacio", titulo, detalle || "");
    };

    // Los gráficos acompañan el ancho de la pantalla
    window.addEventListener("resize", () => {
        document.querySelectorAll(".grafico").forEach((el) => echarts.getInstanceByDom(el)?.resize());
    });
})();
