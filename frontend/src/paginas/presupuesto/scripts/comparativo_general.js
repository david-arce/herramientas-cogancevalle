/* comparativo_general.js — comparativo Ejecutado vs Presupuestado por sede, con comentarios que se guardan solos.
 * Antes era el <script> de templates/comparativo/comparativo_general.html; la pantalla ahora es de React
 * (frontend/src/paginas/presupuesto/consolidado/), que pinta el mismo HTML e inicia este módulo.
 */
import { iniciar as iniciarFilasCalculadas } from './filas_calculadas.js';

let iniciado = false;

/** Ejecuta la pantalla una sola vez, cuando React ya pintó su HTML (lee #configPantalla). */
export function iniciar() {
if (iniciado) return;
iniciado = true;
const FilasCalculadas = iniciarFilasCalculadas();
// Lo que antes ponía Django en la plantilla (lo da el API; React lo deja en #configPantalla).
const CONFIG_PANTALLA = JSON.parse(document.getElementById('configPantalla').textContent || '{}');
/* ══════════════════════════════════════════════════════════════════
   CONFIGURACIÓN
══════════════════════════════════════════════════════════════════ */
// Sufijos de año: Consolidado = año en curso, Presupuestado = año siguiente
// (los calcula el servidor; cambian solos al pasar de año).
const ANIO_C = CONFIG_PANTALLA.sufijo_consolidado;
const ANIO_P = CONFIG_PANTALLA.sufijo_presupuestado;

const URL_CONSOLIDADO_BASE   = '/presupuesto/obtener-consolidado/';
const URL_PRESUPUESTADO_BASE = '/presupuesto/obtener-presupuestado/';
const URL_GUARDAR_COMENTARIO = '/presupuesto/comparativo/comentarios/guardar/';

/* OJO: la clave de "todas las sedes" NO se llama igual en los dos
   endpoints del backend:
     SEDE_CONFIG_CONSOLIDADO   -> 'consolidado'
     SEDE_CONFIG_PRESUPUESTADO -> 'presupuestado'
   Si se manda ?sede=consolidado a obtener_presupuestado, el view
   responde 400 "Sede inválida" y el lado presupuestado queda vacío.
   Estas funciones traducen la sede de la pestaña a la clave que
   espera cada endpoint. */
function sedeParaConsolidado(sede) {
    return sede === 'consolidado' ? 'consolidado' : sede;
}
function sedeParaPresupuestado(sede) {
    return sede === 'consolidado' ? 'presupuestado' : sede;
}

// Los endpoints de comentarios llevan la sede en la URL, así que se
// resuelven una vez por sede en el servidor (no se puede parametrizar
// en JS puro porque la URL la arma Django).
const URL_COMENTARIOS = {
    tulua:       '/presupuesto/comparativo/comentarios/tulua/',
    buga:        '/presupuesto/comparativo/comentarios/buga/',
    cartago:     '/presupuesto/comparativo/comentarios/cartago/',
    cali:        '/presupuesto/comparativo/comentarios/cali/',
    consolidado: '/presupuesto/comparativo/comentarios/consolidado/',
};

const SEDES = [
    { key: 'tulua',       label: 'Tuluá' },
    { key: 'buga',        label: 'Buga' },
    { key: 'cartago',     label: 'Cartago' },
    { key: 'cali',        label: 'Cali' },
    { key: 'consolidado', label: 'Total' },
];

const MESES = [
    'Enero','Febrero','Marzo','Abril','Mayo','Junio',
    'Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'
];
const MESES_ABREV = {
    Enero:'ene', Febrero:'feb', Marzo:'mar', Abril:'abr', Mayo:'may', Junio:'jun',
    Julio:'jul', Agosto:'ago', Septiembre:'sep', Octubre:'oct', Noviembre:'nov', Diciembre:'dic'
};

const FMT = new Intl.NumberFormat('es-ES', { minimumFractionDigits:0, maximumFractionDigits:0 });
function fmt(n){ if (n === 0 || n === null || n === undefined) return '-'; return FMT.format(n); }
function fmtPct(n){ if (n === 0 || n === null || n === undefined || !isFinite(n)) return '-'; return n.toFixed(2) + '%'; }

let sedeActual          = 'tulua';
let datosConsolidado    = [];
let datosPresupuestado  = [];
let comentariosActuales = {};   // { fila_key: texto }
let ordenCuentas        = [];   // Orden de cuentas de la pestaña (incluye las CALC-...)
let nombresCalculadas   = {};   // { 'CALC-...': nombre }
const cache             = {};   // { sede: { consolidado, presupuestado, comentarios } }
const timersGuardado    = {};   // debounce por fila_key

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
   CSRF (para el POST de guardado de comentarios)
══════════════════════════════════════════════════════════════════ */
function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content) return meta.content;
    const match = document.cookie.match(/csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
}

/* ══════════════════════════════════════════════════════════════════
   CÁLCULOS DE NEGOCIO (idénticos a los dashboards individuales,
   se ejecutan sobre CUALQUIER dataset que se les pase — consolidado
   o presupuestado — para poder comparar fila contra fila)
══════════════════════════════════════════════════════════════════ */
function cerosTotales() {
    const t = { total: 0 };
    MESES.forEach(m => t[m] = 0);
    return t;
}

// Pestaña "Total" = mismo cálculo que Total Base; pestañas de sede = cálculo por sede
const modoActual = () => (sedeActual === 'consolidado' ? 'total' : 'sede');
const FILAS_PORCENTAJE = FilasCalculadas.PORCENTAJES;

/* Cuentas del consolidado y del presupuestado unidas, en el orden de Orden de
   cuentas. Sale toda cuenta que tenga datos en cualquiera de los dos lados
   (antes solo salían las del consolidado). */
function cuentasUnidas() {
    const mapaC = new Map(datosConsolidado.map(r => [String(r.mcncuenta), r]));
    const mapaP = new Map(datosPresupuestado.map(r => [String(r.mcncuenta), r]));
    const filas = [], vistas = new Set();
    const agregar = codigo => {
        if (vistas.has(codigo)) return;
        vistas.add(codigo);
        const rc = mapaC.get(codigo), rp = mapaP.get(codigo);
        if (rc) filas.push(rc);
        else if (rp) filas.push({ ...cerosTotales(), mcncuenta: rp.mcncuenta, ctanombre: rp.ctanombre });
    };
    ordenCuentas.forEach(c => agregar(String(c)));
    datosConsolidado.forEach(r => agregar(String(r.mcncuenta)));     // por si alguna no está en el orden
    datosPresupuestado.forEach(r => agregar(String(r.mcncuenta)));
    return filas;
}

/* Filas de la tabla: cuentas + filas calculadas (CALC-...) donde estén en Orden de cuentas */
function construirFilas() {
    return FilasCalculadas.construir(cuentasUnidas(), ordenCuentas, modoActual(), { nombres: nombresCalculadas });
}

function obtenerFilaEquivalente(filaC, mapaPresupuestado) {
    // "% Costo de Ventas" del presupuestado = el del ejecutado (columna CONSOL.), tal cual
    if (filaC.isTotalRow && filaC.tipoTotal === 'PctCostoVentas')
        return FilasCalculadas.calcular('PctCostoVentas', datosConsolidado, modoActual());
    if (filaC.isTotalRow) return FilasCalculadas.calcular(filaC.tipoTotal, datosPresupuestado, modoActual());
    return mapaPresupuestado.get(String(filaC.mcncuenta)) || cerosTotales();
}

/* ══════════════════════════════════════════════════════════════════
   IDENTIFICADOR DE FILA PARA LOS COMENTARIOS
   - Cuenta normal  -> su código (mcncuenta)
   - Fila calculada -> su tipoTotal (VentasNetas, MargenBruto, ...)
══════════════════════════════════════════════════════════════════ */
function filaKeyDe(filaC) {
    return String(filaC.mcncuenta || filaC.tipoTotal || '');
}

/* ══════════════════════════════════════════════════════════════════
   ENCABEZADOS (2 filas: nombre de mes + subcolumnas)
══════════════════════════════════════════════════════════════════ */
function construirEncabezados() {
    const grpRow = document.getElementById('grpRow');
    const subRow = document.getElementById('subRow');

    document.querySelectorAll('#grpRow th.mes-th').forEach(th => th.remove());
    document.querySelectorAll('#subRow th.mes-sub').forEach(th => th.remove());

    const acumTh = grpRow.querySelector('.col-acum');
    const primerSub = subRow.querySelector('.col-acum');

    MESES.forEach((mes, i) => {
        const thGrp = document.createElement('th');
        thGrp.colSpan = 4;
        thGrp.className = 'mes-th' + (i === 0 ? ' col-sep' : '');
        thGrp.textContent = MESES_ABREV[mes];
        grpRow.insertBefore(thGrp, acumTh);

        [{ t:'Consol.'+ANIO_C, sep:true }, { t:'Presup.'+ANIO_P }, { t:'DIF' }, { t:'%' }].forEach(cfg => {
            const th = document.createElement('th');
            th.className = 'mes-sub' + (cfg.sep ? ' col-sep mes-sep' : '');
            th.textContent = cfg.t;
            subRow.insertBefore(th, primerSub);
        });
    });

    document.getElementById('lbl-acum-c').textContent = 'Consol.' + ANIO_C;
    document.getElementById('lbl-acum-p').textContent = 'Presup.' + ANIO_P;
    requestAnimationFrame(() => {
        const alturaGrp = document.querySelector('thead tr.grp-row')?.offsetHeight || 35;
        document.querySelectorAll('thead tr.sub-row th').forEach(th => {
            th.style.top = alturaGrp + 'px';
        });
    });
}

/* ══════════════════════════════════════════════════════════════════
   COMENTARIOS: celda editable + guardado automático
══════════════════════════════════════════════════════════════════ */
function crearCeldaComentario(filaKey, cuenta, nombre) {
    const td = document.createElement('td');
    td.className = 'td-comentario';

    const wrap = document.createElement('div');
    wrap.className = 'comentario-cell';

    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'comentario-input';
    input.placeholder = 'Agregar comentario...';
    input.value = comentariosActuales[filaKey] || '';
    input.title = input.value;

    const estado = document.createElement('span');
    estado.className = 'comentario-estado';

    input.addEventListener('input', () => {
        input.title = input.value;
        clearTimeout(timersGuardado[filaKey]);
        estado.textContent = '';
        estado.className = 'comentario-estado';
        timersGuardado[filaKey] = setTimeout(
            () => guardarComentario(filaKey, input.value, cuenta, nombre, estado),
            800
        );
    });
    input.addEventListener('blur', () => {
        clearTimeout(timersGuardado[filaKey]);
        guardarComentario(filaKey, input.value, cuenta, nombre, estado);
    });

    wrap.appendChild(input);
    wrap.appendChild(estado);
    td.appendChild(wrap);
    return td;
}

async function guardarComentario(filaKey, valor, cuenta, nombre, estadoEl) {
    if (!filaKey) return;
    if (comentariosActuales[filaKey] === valor) return; // sin cambios

    estadoEl.textContent = '⏳';
    estadoEl.className = 'comentario-estado guardando';
    try {
        const resp = await fetch(URL_GUARDAR_COMENTARIO, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrfToken(),
            },
            body: JSON.stringify({
                sede: sedeActual,
                fila_key: filaKey,
                comentario: valor,
                mcncuenta: cuenta || '',
                ctanombre: nombre || '',
            }),
        });
        const json = await resp.json();
        if (!resp.ok || !json.success) throw new Error(json.error || 'Error desconocido');

        comentariosActuales[filaKey] = valor;
        if (cache[sedeActual]) cache[sedeActual].comentarios[filaKey] = valor;

        estadoEl.textContent = '✓';
        estadoEl.className = 'comentario-estado guardado';
        setTimeout(() => {
            estadoEl.textContent = '';
            estadoEl.className = 'comentario-estado';
        }, 1500);
    } catch (e) {
        estadoEl.textContent = '✗';
        estadoEl.className = 'comentario-estado error';
        showToast('No se pudo guardar el comentario: ' + e.message, 'error');
    }
}

/* ══════════════════════════════════════════════════════════════════
   RENDERIZADO
══════════════════════════════════════════════════════════════════ */
function claseTotal(tipoTotal) {
    switch (tipoTotal) {
        case '54':                     return 'total-row-54';
        case 'PctCostoVentas':         return 'total-row-pct';
        case 'MargenBruto':            return 'total-row-margen';
        case 'PctMargenBruto':         return 'total-row-pct-margen';
        case 'MargenContribucion':     return 'total-row-margen-ctb';
        case 'PctMargenContribucion':  return 'total-row-pct-margen-ctb';
        case 'UtilidadOperacional':    return 'total-row-utilidad-op';
        case 'PctUtilidadOperacional': return 'total-row-pct-utilidad-op';
        case 'ExcedentesPerdidaNeta':  return 'total-row-excedentes';
        case 'PctExcedentes':          return 'total-row-pct-excedentes';
        default:                       return 'total-row-ventas-netas';
    }
}

function celdaValor(v, esPct) {
    const td = document.createElement('td');
    td.className = 'num';
    td.textContent = esPct ? fmtPct(v) : fmt(v);
    if (esPct) td.style.fontStyle = 'italic';
    return td;
}
function celdaDif(v, esPct) {
    const td = document.createElement('td');
    td.className = 'num dif' + (v > 0 ? ' pos' : (v < 0 ? ' neg' : ''));
    td.textContent = esPct ? (v !== 0 ? (v > 0 ? '+' : '') + v.toFixed(2) + 'pp' : '-') : fmt(v);
    return td;
}
function celdaPct(v) {
    const td = document.createElement('td');
    td.className = 'num' + (v > 0 ? ' pos' : (v < 0 ? ' neg' : ''));
    td.textContent = v !== 0 && isFinite(v) ? (v > 0 ? '+' : '') + v.toFixed(2) + '%' : '-';
    return td;
}

function renderTabla() {
    const tbody = document.getElementById('comparativoBody');
    tbody.innerHTML = '';

    if (!datosConsolidado.length && !datosPresupuestado.length) {
        tbody.innerHTML = `<tr class="empty-row"><td colspan="55">Sin datos disponibles.</td></tr>`;
        actualizarStats();
        return;
    }

    const mapaPresupuestado = new Map(datosPresupuestado.map(r => [String(r.mcncuenta), r]));
    const filasC = construirFilas();

    filasC.forEach(filaC => {
        const filaP = obtenerFilaEquivalente(filaC, mapaPresupuestado);
        const esPct = FILAS_PORCENTAJE.has(filaC.tipoTotal);
        const filaKey = filaKeyDe(filaC);

        const tr = document.createElement('tr');
        // Un solo estilo para todos los subtotales
        if (filaC.isTotalRow) tr.className = 'fila-subtotal ' + claseTotal(filaC.tipoTotal) + (esPct ? ' fila-pct' : '');

        const tdCuenta = document.createElement('td');
        tdCuenta.className = 'th-fixed td-cuenta';
        tdCuenta.textContent = filaC.mcncuenta || '';

        const tdNombre = document.createElement('td');
        tdNombre.className = 'th-fixed td-nombre';
        tdNombre.textContent = filaC.ctanombre || '';
        tdNombre.title = filaC.ctanombre || '';

        tr.appendChild(tdCuenta);
        tr.appendChild(tdNombre);

        MESES.forEach((mes) => {
            const valC = parseFloat(filaC[mes]) || 0;
            const valP = parseFloat(filaP[mes]) || 0;
            const dif  = valP - valC;
            const pct  = valC !== 0 ? (dif / valC) * 100 : 0;

            const tdC = celdaValor(valC, esPct);
            tdC.classList.add('mes-sep');
            tr.appendChild(tdC);
            tr.appendChild(celdaValor(valP, esPct));
            tr.appendChild(celdaDif(dif, esPct));
            tr.appendChild(celdaPct(pct));
        });

        const totC = parseFloat(filaC.total) || 0;
        const totP = parseFloat(filaP.total) || 0;
        const totDif = totP - totC;
        const totPct = totC !== 0 ? (totDif / totC) * 100 : 0;

        const tdAcumC = celdaValor(totC, esPct);
        tdAcumC.classList.add('mes-sep');
        tr.appendChild(tdAcumC);
        tr.appendChild(celdaValor(totP, esPct));
        tr.appendChild(celdaDif(totDif, esPct));
        tr.appendChild(celdaPct(totPct));
        tr.appendChild(crearCeldaComentario(filaKey, filaC.mcncuenta, filaC.ctanombre));

        tbody.appendChild(tr);
    });

    actualizarStats();
    aplicarBusqueda();
}

function actualizarStats() {
    document.getElementById('statFilas').textContent = datosConsolidado.length;
    const totC = datosConsolidado.reduce((s, r) => s + MESES.reduce((ms, m) => ms + (parseFloat(r[m]) || 0), 0), 0);
    const totP = datosPresupuestado.reduce((s, r) => s + MESES.reduce((ms, m) => ms + (parseFloat(r[m]) || 0), 0), 0);
    document.getElementById('statTotalC').textContent = '$' + FMT.format(totC);
    document.getElementById('statTotalP').textContent = '$' + FMT.format(totP);
}

/* ══════════════════════════════════════════════════════════════════
   PESTAÑAS Y CARGA DE DATOS
══════════════════════════════════════════════════════════════════ */
function actualizarTabsUI() {
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.sede === sedeActual);
    });
    document.getElementById('tituloSede').textContent =
        (SEDES.find(s => s.key === sedeActual) || {}).label || sedeActual;
}

async function cargarDatos(sede, forzar = false) {
    sedeActual = sede;
    actualizarTabsUI();

    if (!forzar && cache[sede]) {
        datosConsolidado    = cache[sede].consolidado;
        datosPresupuestado  = cache[sede].presupuestado;
        comentariosActuales = cache[sede].comentarios;
        ordenCuentas        = cache[sede].orden;
        nombresCalculadas   = cache[sede].calculadas;
        construirEncabezados();
        renderTabla();
        return;
    }

    document.getElementById('loadingOverlay').classList.add('active');
    document.getElementById('comparativoBody').innerHTML =
        `<tr class="empty-row"><td colspan="55">⏳ Cargando...</td></tr>`;

    try {
        const [respC, respP, respCom] = await Promise.all([
            fetch(`${URL_CONSOLIDADO_BASE}?sede=${sedeParaConsolidado(sede)}`),
            fetch(`${URL_PRESUPUESTADO_BASE}?sede=${sedeParaPresupuestado(sede)}`),
            fetch(URL_COMENTARIOS[sede]),
        ]);
        const [jsonC, jsonP, jsonCom] = await Promise.all([respC.json(), respP.json(), respCom.json()]);

        if (!respC.ok || jsonC.error)
            showToast('Error consolidado: ' + (jsonC.error || respC.status), 'error');
        if (!respP.ok || jsonP.error)
            showToast('Error presupuestado: ' + (jsonP.error || respP.status), 'error');
        if (!respCom.ok || jsonCom.error)
            showToast('Error comentarios: ' + (jsonCom.error || respCom.status), 'error');

        datosConsolidado    = jsonC.data || [];
        datosPresupuestado  = jsonP.data || [];
        comentariosActuales = jsonCom.data || {};
        ordenCuentas        = jsonC.orden || jsonP.orden || [];
        nombresCalculadas   = jsonC.calculadas || jsonP.calculadas || {};

        cache[sede] = {
            consolidado: datosConsolidado,
            presupuestado: datosPresupuestado,
            comentarios: comentariosActuales,
            orden: ordenCuentas,
            calculadas: nombresCalculadas,
        };

        construirEncabezados();
        renderTabla();
    } catch (e) {
        showToast('Error al cargar datos: ' + e.message, 'error');
        document.getElementById('comparativoBody').innerHTML =
            `<tr class="empty-row"><td colspan="55">❌ Error al cargar datos.</td></tr>`;
    } finally {
        document.getElementById('loadingOverlay').classList.remove('active');
    }
}

document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        if (btn.dataset.sede === sedeActual && cache[sedeActual]) return;
        cargarDatos(btn.dataset.sede);
    });
});

/* ══════════════════════════════════════════════════════════════════
   BÚSQUEDA GLOBAL
══════════════════════════════════════════════════════════════════ */
function aplicarBusqueda() {
    const q = document.getElementById('globalSearch').value.toLowerCase().trim();
    document.querySelectorAll('#comparativoBody tr').forEach(tr => {
        if (tr.classList.contains('empty-row')) return;
        if (!q) { tr.classList.remove('hidden-search'); return; }
        const texto = Array.from(tr.querySelectorAll('td')).slice(0, 2)
            .map(td => td.textContent.toLowerCase()).join(' ');
        tr.classList.toggle('hidden-search', !texto.includes(q));
    });
}
document.getElementById('globalSearch').addEventListener('input', aplicarBusqueda);

/* ══════════════════════════════════════════════════════════════════
   RECARGAR / EXPORTAR
══════════════════════════════════════════════════════════════════ */
document.getElementById('recargarBtn').addEventListener('click', () => cargarDatos(sedeActual, true));

function csvEscape(v) {
    const s = String(v ?? '');
    return /[;"\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

document.getElementById('exportarBtn').addEventListener('click', () => {
    if (!datosConsolidado.length && !datosPresupuestado.length) {
        showToast('Sin datos para exportar', 'error'); return;
    }
    const mapaPresupuestado = new Map(datosPresupuestado.map(r => [String(r.mcncuenta), r]));
    const filasC = construirFilas();

    const headers = ['Cuenta', 'Nombre Cuenta'];
    MESES.forEach(m => headers.push(
        `${MESES_ABREV[m]}${ANIO_C}`, `${MESES_ABREV[m]}${ANIO_P}`, 'DIF', '%'
    ));
    headers.push(`Acum${ANIO_C}`, `Acum${ANIO_P}`, 'DIF Acum', '% Acum', 'Comentario');

    const rows = filasC.map(filaC => {
        const filaP = obtenerFilaEquivalente(filaC, mapaPresupuestado);
        const filaKey = filaKeyDe(filaC);
        const row = [filaC.mcncuenta || '', filaC.ctanombre];
        MESES.forEach(mes => {
            const valC = parseFloat(filaC[mes]) || 0;
            const valP = parseFloat(filaP[mes]) || 0;
            const dif  = valP - valC;
            const pct  = valC !== 0 ? (dif / valC) * 100 : 0;
            row.push(valC, valP, dif, pct.toFixed(2));
        });
        const totC = parseFloat(filaC.total) || 0;
        const totP = parseFloat(filaP.total) || 0;
        const totDif = totP - totC;
        const totPct = totC !== 0 ? (totDif / totC) * 100 : 0;
        row.push(totC, totP, totDif, totPct.toFixed(2));
        row.push(comentariosActuales[filaKey] || '');
        return row;
    });

    const csv  = [headers, ...rows].map(r => r.map(csvEscape).join(';')).join('\n');
    const blob = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8;' });
    const a    = document.createElement('a');
    a.href     = URL.createObjectURL(blob);
    a.download = `comparativo_${sedeActual}_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    showToast('📥 CSV exportado', 'success');
});

/* ══════════════════════════════════════════════════════════════════
   INIT
══════════════════════════════════════════════════════════════════ */
cargarDatos(sedeActual);
}
