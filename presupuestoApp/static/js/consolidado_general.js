/* consolidado_general.js — tabla del Ejecutado por sede (Tuluá, Buga, Cartago, Cali y total base).
 * Antes era el <script> de templates/presupuesto_consolidado/consolidado_general.html; la pantalla ahora es de React
 * (frontend/src/paginas/presupuesto/consolidado/), que pinta el mismo HTML y carga este archivo.
 */
// La pantalla es de React: este script se carga cuando el DOM ya está pintado, así que lo que
// antes esperaba a DOMContentLoaded / load se ejecuta enseguida.
function alCargarPagina(fn) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
  else fn();
}
// Lo que antes ponía Django en la plantilla (lo da el API; React lo deja en #configPantalla).
const CONFIG_PANTALLA = JSON.parse(document.getElementById('configPantalla').textContent || '{}');
/* ══════════════════════════════════════════════════════════════════
   URLS / CONFIG
══════════════════════════════════════════════════════════════════ */
const URL_OBTENER_SEDE = '/presupuesto/obtener-consolidado/';

const MESES = ['Enero','Febrero','Marzo','Abril','Mayo','Junio',
               'Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'];

const FMT = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
function fmt(n) { if (n === 0 || n === null || n === undefined) return '-'; return FMT.format(n); }

const SEDES = [
    { key: 'tulua',      label: 'Tuluá' },
    { key: 'buga',       label: 'Buga' },
    { key: 'cartago',    label: 'Cartago' },
    { key: 'cali',       label: 'Cali' },
    { key: 'total_base', label: 'Total Base' },
];

let sedeActual      = 'tulua';
let datosOriginales = [];
let sortCol         = null;
let sortDir         = 'asc';
let ordenCuentas    = [];   // orden de cuentas que envía el backend (incluye las CALC-...)
let nombresCalculadas = {}; // { 'CALC-...': nombre } según Orden de cuentas
/* ══════════════════════════════════════════════════════════════════
   TOAST
══════════════════════════════════════════════════════════════════ */
function showToast(msg, tipo = 'info') {
    const div = document.createElement('div');
    div.className = `toast toast-${tipo}`;
    div.textContent = msg;
    document.getElementById('toastContainer').appendChild(div);
    requestAnimationFrame(() => requestAnimationFrame(() => div.classList.add('show')));
    setTimeout(() => {
        div.classList.remove('show');
        setTimeout(() => div.remove(), 350);
    }, 4000);
}

/* ══════════════════════════════════════════════════════════════════
   CÁLCULOS COMPARTIDOS (idénticos en ambos motores)
══════════════════════════════════════════════════════════════════ */
/* Cuentas clave: si la fila no trae el número correcto se reconoce por el nombre */
const ALIAS_CUENTAS_CLAVE = {
    '1':        ['ventas a credito', 'ventas credito', 'venta a credito', 'venta credito'],
    '2':        ['ventas a contado', 'ventas contado', 'venta a contado', 'venta contado', 'ventas de contado'],
    '41750201': ['descuentos otorgados x pto pago', 'descuentos otorgados por pronto pago',
                 'descuentos otorgados pronto pago', 'descuento otorgado x pto pago',
                 'descuentos x pronto pago', 'descuentos por pronto pago'],
    '613522':   ['costo de ventas', 'costos de ventas', 'costo de venta', 'costo ventas'],
};
function normalizarNombre(txt) {
    return String(txt || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
        .toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
}
const CUENTA_POR_ALIAS = {};
Object.entries(ALIAS_CUENTAS_CLAVE).forEach(([cta, alias]) =>
    alias.forEach(a => { CUENTA_POR_ALIAS[normalizarNombre(a)] = cta; }));

function cuentaClave(row) {
    const c = String(row.mcncuenta || '').trim();
    if (ALIAS_CUENTAS_CLAVE[c]) return c;
    return CUENTA_POR_ALIAS[normalizarNombre(row.ctanombre)] || null;
}


/* ══════════════════════════════════════════════════════════════════
   FILAS DE LA TABLA (static/js/filas_calculadas.js)
   Las filas calculadas (CALC-...) salen donde estén en Orden de cuentas
   y solo si están visibles en la pestaña (Total / Sede).
══════════════════════════════════════════════════════════════════ */
function construirFilasSede(data) {
    return FilasCalculadas.construir(data, ordenCuentas, 'sede', { claveDe: cuentaClave, nombres: nombresCalculadas });
}
function construirFilasTotalBase(data) {
    return FilasCalculadas.construir(data, ordenCuentas, 'total', { claveDe: cuentaClave, nombres: nombresCalculadas });
}

/* ══════════════════════════════════════════════════════════════════
   DESCRIPCIÓN DE LAS FILAS CALCULADAS (tooltip)
══════════════════════════════════════════════════════════════════ */
const VN_TXT = 'Ventas Netas';

const DESCRIPCIONES_CALCULO = {
    VentasNetas: {
        titulo: 'Ventas Netas',
        desc: 'Ingresos por ventas del periodo, descontando los descuentos por pronto pago.',
        subtotal: 'VentasNetas',
    },
    '54': {
        titulo: 'Gastos de Ventas',
        desc: 'Total de los gastos asociados a la operación de ventas.',
        subtotal: '54',
    },
    '51': {
        titulo: 'Gastos de Administración',
        desc: 'Total de los gastos administrativos.',
        subtotal: '51',
    },
    PctCostoVentas: {
        titulo: '% Costo de Ventas',
        desc: 'Porción de las ventas netas que se va en el costo de la mercancía vendida.',
        formula: `Costo de Ventas (${Subtotales.resumen('CostoVentas')}) ÷ ${VN_TXT} × 100`,
    },
    MargenBruto: {
        titulo: 'Margen Bruto',
        desc: 'Lo que queda de las ventas después de cubrir el costo de la mercancía.',
        formula: `${VN_TXT} − Costo de Ventas (${Subtotales.resumen('CostoVentas')})`,
    },
    PctMargenBruto: {
        titulo: '% Margen Bruto',
        desc: 'Margen bruto expresado como porcentaje de las ventas netas.',
        formula: `Margen Bruto ÷ ${VN_TXT} × 100`,
    },
    MargenContribucion: {
        titulo: 'Margen de Contribución',
        desc: 'Margen bruto ajustado con descuentos y bonificaciones de proveedores.',
        formula: `Margen Bruto\n+ Descuentos y bonificaciones (${Subtotales.resumen('AjustesMargenContribucion')})`,
    },
    PctMargenContribucion: {
        titulo: '% Margen de Contribución',
        desc: 'Margen de contribución como porcentaje de las ventas netas.',
        formula: `Margen de Contribución ÷ ${VN_TXT} × 100`,
    },
    UtilidadOperacional: {
        titulo: 'Utilidad Operacional',
        desc: 'Resultado de la operación después de los gastos de ventas y de administración.',
        formula: `Margen de Contribución\n− Gastos de Ventas (${Subtotales.resumen('54')})\n− Gastos de Administración (${Subtotales.resumen('51')})`,
    },
    PctUtilidadOperacional: {
        titulo: '% Utilidad Operacional',
        desc: 'Utilidad operacional como porcentaje de las ventas netas.',
        formula: `Utilidad Operacional ÷ ${VN_TXT} × 100`,
    },
    GastosFinancieros: {
        titulo: 'Gastos Financieros',
        desc: 'Gastos bancarios, contribuciones e intereses.',
        subtotal: 'GastosFinancieros',
    },
    AsistenciaTecnica: {
        titulo: 'Asistencia Técnica',
        desc: 'Ingresos por los programas y convenios de asistencia técnica.',
        subtotal: 'AsistenciaTecnica',
    },
    OtrosIngresos: {
        titulo: 'Otros Ingresos',
        desc: 'Ingresos no operacionales: patrocinios, proyecto aftosa, venta de activos, etc.',
        subtotal: 'OtrosIngresos',
    },
    IngresosPorServicios: {
        titulo: 'Ingresos por Servicios',
        desc: 'Total de ingresos distintos a la venta de mercancía.',
        formula: 'Asistencia Técnica + Otros Ingresos',
    },
    GastosPorServicios: {
        titulo: 'Gastos por Servicios',
        desc: 'Gastos de los proyectos y programas de servicios.',
        subtotal: 'GastosPorServicios',
    },
};

function descripcionCalculo(tipoTotal) {
    if (tipoTotal === 'ExcedentesPerdidaNeta') {
        return sedeActual === 'total_base'
            ? {
                titulo: 'Excedentes o Pérdida Neta',
                desc: 'Resultado final del periodo para toda la empresa.',
                formula: 'Utilidad Operacional\n− Gastos Financieros\n+ Ingresos por Servicios\n− Gastos por Servicios',
              }
            : {
                titulo: 'Excedentes o Pérdida Neta',
                desc: 'Resultado final de la sede. En las sedes no se incluyen gastos financieros ni servicios, por eso es igual a la utilidad operacional.',
                formula: 'Utilidad Operacional',
              };
    }
    if (tipoTotal === 'PctExcedentes') {
        return {
            titulo: '% Excedente o Pérdida',
            desc: 'Excedente o pérdida neta como porcentaje de las ventas netas.',
            formula: `Excedentes o Pérdida Neta ÷ ${VN_TXT} × 100`,
        };
    }
    const info = DESCRIPCIONES_CALCULO[tipoTotal];
    if (info && info.subtotal) {
        // Cuentas de Ajustes → Filas calculadas, con el nombre que traen en la tabla
        const nombres = {};
        (datosOriginales || []).forEach(r => { if (r.mcncuenta) nombres[String(r.mcncuenta)] = r.ctanombre; });
        return { ...info, formula: Subtotales.formula(info.subtotal, nombres) };
    }
    return info || null;
}

/* ── Comportamiento del tooltip ─────────────────────────────── */
const tooltipEl = document.getElementById('tooltipCalculo');
let celdaTooltip = null;

function llenarTooltip(info) {
    tooltipEl.replaceChildren();
    const add = (cls, txt) => {
        const div = document.createElement('div');
        div.className = cls;
        div.textContent = txt;
        tooltipEl.appendChild(div);
    };
    add('tt-titulo', info.titulo);
    add('tt-desc', info.desc);
    add('tt-formula', info.formula);
    add('tt-nota', 'Si una cuenta no tiene valores se toma como 0. Los porcentajes quedan en 0% cuando las ventas netas son 0.');
}

function posicionarTooltip(x, y) {
    const margen = 14;
    const { width, height } = tooltipEl.getBoundingClientRect();
    let left = x + margen;
    let top  = y + margen;
    if (left + width > window.innerWidth - 8)  left = x - width - margen;
    if (top + height > window.innerHeight - 8) top  = y - height - margen;
    tooltipEl.style.left = Math.max(8, left) + 'px';
    tooltipEl.style.top  = Math.max(8, top) + 'px';
}

function mostrarTooltip(td, x, y) {
    const info = descripcionCalculo(td.dataset.tipoTotal);
    if (!info) return;
    celdaTooltip = td;
    llenarTooltip(info);
    tooltipEl.setAttribute('aria-hidden', 'false');
    tooltipEl.classList.add('visible');
    posicionarTooltip(x, y);
}

function ocultarTooltip() {
    celdaTooltip = null;
    tooltipEl.classList.remove('visible');
    tooltipEl.setAttribute('aria-hidden', 'true');
}

(() => {
    const tbody = document.getElementById('presupuestadoBody');

    // Mouse
    tbody.addEventListener('mouseover', e => {
        const td = e.target.closest('td.celda-calculada');
        if (td && td !== celdaTooltip) mostrarTooltip(td, e.clientX, e.clientY);
    });
    tbody.addEventListener('mousemove', e => {
        if (celdaTooltip) posicionarTooltip(e.clientX, e.clientY);
    });
    tbody.addEventListener('mouseout', e => {
        const td = e.target.closest('td.celda-calculada');
        if (td && !td.contains(e.relatedTarget)) ocultarTooltip();
    });

    // Teclado (Tab sobre la celda)
    tbody.addEventListener('focusin', e => {
        const td = e.target.closest('td.celda-calculada');
        if (!td) return;
        const r = td.getBoundingClientRect();
        mostrarTooltip(td, r.left, r.bottom);
    });
    tbody.addEventListener('focusout', ocultarTooltip);

    // Al hacer scroll o redibujar la tabla se oculta
    document.querySelector('.table-scroll').addEventListener('scroll', ocultarTooltip, { passive: true });
    window.addEventListener('scroll', ocultarTooltip, { passive: true });
})();
/* ══════════════════════════════════════════════════════════════════
   RENDERIZADO (solo lectura)
══════════════════════════════════════════════════════════════════ */
function claseTotalRow(tipoTotal) {
    switch (tipoTotal) {
        case '54':                     return 'total-row-54';
        case '51':                     return 'total-row-51';
        case 'PctCostoVentas':         return 'total-row-pct';
        case 'MargenBruto':            return 'total-row-margen';
        case 'PctMargenBruto':         return 'total-row-pct-margen';
        case 'MargenContribucion':     return 'total-row-margen-ctb';
        case 'PctMargenContribucion':  return 'total-row-pct-margen-ctb';
        case 'UtilidadOperacional':    return 'total-row-utilidad-op';
        case 'PctUtilidadOperacional': return 'total-row-pct-utilidad-op';
        case 'GastosFinancieros':      return 'total-row-gastos-financ';
        case 'AsistenciaTecnica':      return 'total-row-asistencia-tecnica';
        case 'OtrosIngresos':          return 'total-row-otros-ingresos';
        case 'IngresosPorServicios':   return 'total-row-ingresos-servicios';
        case 'GastosPorServicios':     return 'total-row-gastos-servicios';
        case 'ExcedentesPerdidaNeta':  return 'total-row-excedentes';
        case 'PctExcedentes':          return 'total-row-pct-excedentes';
        default:                       return 'total-row-ventas-netas';
    }
}

const TIPOS_PCT = FilasCalculadas.PORCENTAJES;

function renderTabla(data) {
    const tbody = document.getElementById('presupuestadoBody');
    ocultarTooltip();
    tbody.innerHTML = '';
    data = data || [];

    // Las filas calculadas se muestran siempre, aunque no haya cuentas (quedan en cero)
    const filas = sedeActual === 'total_base' ? construirFilasTotalBase(data) : construirFilasSede(data);
    filas.forEach(fila => {
        const tr = document.createElement('tr');

        // Un solo estilo para todos los subtotales (fila-subtotal); las cuentas sin color
        if (fila.isTotalRow) {
            tr.className = 'fila-subtotal ' + claseTotalRow(fila.tipoTotal) +
                           (TIPOS_PCT.has(fila.tipoTotal) ? ' fila-pct' : '');
        }

        [{ key:'mcncuenta' }, { key:'ctanombre' },
         ...MESES.map(m => ({ key:m, num:true })),
         { key:'total', num:true, cls:'col-total' }
        ].forEach(({ key, num, cls }) => {
            const td = document.createElement('td');
            if (num) {
                td.className = 'num' + (cls ? ' ' + cls : '');
                const v = parseFloat(fila[key]) || 0;
                if (TIPOS_PCT.has(fila.tipoTotal)) {
                    td.textContent = (Math.abs(v) < 0.005 ? 0 : v).toFixed(2) + '%';
                    td.style.fontStyle = 'italic';
                } else if (fila.isTotalRow) {
                    td.textContent = FMT.format(Math.round(v) || 0);   // calculadas: 0 en vez de "-"
                } else {
                    td.textContent = fmt(v);
                }
            } else {
                td.textContent = fila[key] || '';
                if (key === 'ctanombre' && fila.isTotalRow && descripcionCalculo(fila.tipoTotal)) {
                    td.classList.add('celda-calculada');
                    td.dataset.tipoTotal = fila.tipoTotal;
                    td.tabIndex = 0;
                    td.setAttribute('aria-label', `${fila.ctanombre}: ver cómo se calcula`);
                }
            }
            tr.appendChild(td);
        });

        tbody.appendChild(tr);
    });

    actualizarFooter(data);
    actualizarStats(data);
    aplicarBusqueda();
}

function actualizarFooter(data) {
    const t = { total: 0 };
    MESES.forEach(m => t[m] = 0);
    data.forEach(row => {
        MESES.forEach(m => t[m] += parseFloat(row[m]) || 0);
        t.total += parseFloat(row.total) || 0;
    });
    MESES.forEach(m => {
        const el = document.getElementById(`ft-${m}`);
        if (el) el.textContent = fmt(t[m]);
    });
    const ftTot = document.getElementById('ft-Total');
    if (ftTot) ftTot.textContent = fmt(t.total);
}

function actualizarStats(data) {
    document.getElementById('statFilas').textContent = data.length;
    const total = data.reduce((s, r) => s + (parseFloat(r.total) || 0), 0);
    document.getElementById('statTotal').textContent = '$' + FMT.format(total);
}

/* ══════════════════════════════════════════════════════════════════
   CARGA DE DATOS
══════════════════════════════════════════════════════════════════ */
async function cargarDatos() {
    document.getElementById('loadingOverlay').classList.add('active');
    document.getElementById('presupuestadoBody').innerHTML =
        `<tr class="empty-row"><td colspan="15">⏳ Cargando...</td></tr>`;
    try {
        const url = sedeActual === 'total_base'
            ? URL_OBTENER_SEDE
            : `${URL_OBTENER_SEDE}?sede=${sedeActual}`;
        const resp = await fetch(url);
        const json = await resp.json();
        if (json.error) { showToast('Error: ' + json.error, 'error'); return; }
        datosOriginales = json.data || [];
        ordenCuentas    = json.orden || [];
        nombresCalculadas = json.calculadas || {};
        renderTabla(datosOrdenados());   // conserva el orden elegido al cambiar de pestaña
    } catch (e) {
        showToast('Error al cargar datos: ' + e.message, 'error');
        document.getElementById('presupuestadoBody').innerHTML =
            `<tr class="empty-row"><td colspan="15">❌ Error al cargar datos.</td></tr>`;
    } finally {
        document.getElementById('loadingOverlay').classList.remove('active');
    }
}

/* ══════════════════════════════════════════════════════════════════
   BÚSQUEDA GLOBAL
══════════════════════════════════════════════════════════════════ */
function aplicarBusqueda() {
    const q = document.getElementById('globalSearch').value.toLowerCase().trim();
    document.querySelectorAll('#presupuestadoBody tr').forEach(tr => {
        if (tr.classList.contains('empty-row')) return;
        if (!q) { tr.classList.remove('hidden-search'); return; }
        const texto = Array.from(tr.querySelectorAll('td')).slice(0, 2)
            .map(td => td.textContent.toLowerCase()).join(' ');
        tr.classList.toggle('hidden-search', !texto.includes(q));
    });
}
document.getElementById('globalSearch').addEventListener('input', aplicarBusqueda);

/* ══════════════════════════════════════════════════════════════════
   ORDENAMIENTO
══════════════════════════════════════════════════════════════════ */
// 1er clic: ascendente ▲ · 2º clic: descendente ▼ · 3er clic: orden original (sin ordenar)
function datosOrdenados() {
    if (!sortCol) return datosOriginales;
    const col = sortCol;
    return [...datosOriginales].sort((a, b) => {
        const esNum = MESES.includes(col) || col === 'total';
        const av = esNum ? (parseFloat(a[col]) || 0) : String(a[col] || '').toLowerCase();
        const bv = esNum ? (parseFloat(b[col]) || 0) : String(b[col] || '').toLowerCase();
        if (av < bv) return sortDir === 'asc' ? -1 : 1;
        if (av > bv) return sortDir === 'asc' ?  1 : -1;
        return 0;
    });
}
document.querySelectorAll('thead th.sortable').forEach(th => {
    th.addEventListener('click', () => {
        const col = th.dataset.col;
        if (sortCol !== col)        { sortCol = col; sortDir = 'asc'; }
        else if (sortDir === 'asc') { sortDir = 'desc'; }
        else                        { sortCol = null; sortDir = 'asc'; }   // neutro
        document.querySelectorAll('thead th').forEach(t => t.classList.remove('sorted-asc','sorted-desc'));
        if (sortCol) th.classList.add(sortDir === 'asc' ? 'sorted-asc' : 'sorted-desc');
        renderTabla(datosOrdenados());
    });
});

/* ══════════════════════════════════════════════════════════════════
   RECARGAR / EXPORTAR
══════════════════════════════════════════════════════════════════ */
document.getElementById('recargarBtn').addEventListener('click', cargarDatos);

document.getElementById('exportarBtn').addEventListener('click', () => {
    if (!datosOriginales.length) { showToast('Sin datos para exportar', 'error'); return; }
    const headers = ['Cuenta','Nombre Cuenta',...MESES,'Total'];
    const filas = sedeActual === 'total_base' ? construirFilasTotalBase(datosOriginales) : construirFilasSede(datosOriginales);
    const rows  = filas.map(r => [r.mcncuenta || '', r.ctanombre || '', ...MESES.map(m => r[m] || 0), r.total || 0]);
    const csv   = [headers, ...rows].map(r => r.join(';')).join('\n');
    const blob  = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8;' });
    const a     = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `presupuestado_${sedeActual}_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    showToast('📥 CSV exportado', 'success');
});

/* ══════════════════════════════════════════════════════════════════
   PESTAÑAS / INIT
══════════════════════════════════════════════════════════════════ */
function actualizarTabsUI() {
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.sede === sedeActual);
    });
    document.getElementById('tituloSede').textContent =
        (SEDES.find(s => s.key === sedeActual) || {}).label || sedeActual;
}

document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        if (btn.dataset.sede === sedeActual) return;
        sedeActual = btn.dataset.sede;
        actualizarTabsUI();
        cargarDatos();
    });
});

actualizarTabsUI();
cargarDatos();
