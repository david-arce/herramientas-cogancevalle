/* carga_consolidado_base.js — carga de la base consolidada (tabla directa, formato B y Excel) y su consulta / borrado.
 * Antes era el <script> de templates/presupuesto_consolidado/carga_consolidado_base.html; la pantalla ahora es de React
 * (frontend/src/paginas/presupuesto/consolidado/), que pinta el mismo HTML e inicia este módulo.
 */
/* global XLSX -- librerías que la pantalla carga desde un CDN */

let iniciado = false;

/** Ejecuta la pantalla una sola vez, cuando React ya pintó su HTML (lee #configPantalla). */
export function iniciar() {
if (iniciado) return;
iniciado = true;
// La pantalla es de React: este módulo se inicia cuando el DOM ya está pintado, así que lo que
// antes esperaba a DOMContentLoaded / load se ejecuta enseguida.
function alCargarPagina(fn) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
  else fn();
}
// Lo que antes ponía Django en la plantilla (lo da el API; React lo deja en #configPantalla).
const CONFIG_PANTALLA = JSON.parse(document.getElementById('configPantalla').textContent || '{}');
"use strict";

/* ── URLs ── */
const URL_CARGAR_CTB        = '/presupuesto/cargar_consolidado_total_base/';
const URL_OBTENER_CTB       = '/presupuesto/obtener_consolidado_total_base_raw/';
const URL_BORRAR_CTB        = '/presupuesto/borrar_consolidado_total_base/';
const URL_ELIMINAR_FILA_CTB = '/presupuesto/eliminar_fila_consolidado_total_base/';
const URL_ELIMINAR_FILTRADO_CTB = '/presupuesto/eliminar_filtrado_consolidado_total_base/';
const CSRF = decodeURIComponent((document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/) || [null, ''])[1]);

/* ── Columnas preview (sede/origen son a nivel de lote) ── */
const COLS_ALL = ['mcncuenta','mcnccosto','ctanombre','mcnfecha','valor','total_anual'];
const COLS_NUM = ['valor','total_anual'];

/* ── Meses en español → número de mes ── */
const MESES_MAP = {
  'enero':1,'febrero':2,'marzo':3,'abril':4,'mayo':5,'junio':6,
  'julio':7,'agosto':8,'septiembre':9,'octubre':10,'noviembre':11,'diciembre':12
};

/* ── Alias de columnas → nombres internos ── */
const ALIAS_MAP = {
  'cuenta':           'mcncuenta',
  'mcncuenta':        'mcncuenta',
  'centro_de_costo':  'mcnccosto',
  'centrodecosto':    'mcnccosto',
  'mcnccosto':        'mcnccosto',
  'nombre_cuenta':    'ctanombre',
  'nombrecuenta':     'ctanombre',
  'ctanombre':        'ctanombre',
  'concepto':         'ctanombre',
  'nombre':           'ctanombre',
};
/* ── Años (vienen del servidor, no hardcodeados) ── */
const ANIO_ACTUAL      = CONFIG_PANTALLA.anio_actual;
const ANIO_PRESUPUESTO = CONFIG_PANTALLA.anio_presupuesto;
/* ── Estado ── */
let excelRows = [];
let histData  = [];

const FMT = new Intl.NumberFormat('es-ES');
function fmtN(v) { const n = parseFloat(v); return isNaN(n) ? '' : FMT.format(n); }

/* ── Checkboxes "Sin sede / Sin origen" ── */
function bindCheckboxSinAsignar(chkId, selectId) {
  const chk = document.getElementById(chkId);
  const sel = document.getElementById(selectId);
  if (!chk || !sel) return;
  chk.addEventListener('change', () => {
    sel.disabled = chk.checked;
    if (chk.checked) sel.value = '';
  });
}

alCargarPagina(() => {
  bindCheckboxSinAsignar('chkSinSedeExcel',   'selectSedeExcel');
  bindCheckboxSinAsignar('chkSinOrigenExcel', 'selectOrigenExcel');
});

/* El presupuesto se arma para el año siguiente; el ejecutado es del año en curso.
   Si el usuario ya tocó el año a mano, no se le sobreescribe. */
function bindAnioSegunOrigen(selectOrigenId, inputAnioId) {
  const sel = document.getElementById(selectOrigenId);
  const inp = document.getElementById(inputAnioId);
  if (!sel || !inp) return;

  inp.addEventListener('input', () => { inp.dataset.manual = '1'; });
  sel.addEventListener('change', () => {
    if (inp.dataset.manual === '1') return;
    inp.value = sel.value === 'presupuestado' ? ANIO_PRESUPUESTO : ANIO_ACTUAL;
  });
}

alCargarPagina(() => {
  bindAnioSegunOrigen('selectOrigenDirectaB', 'directaBAnio');
  bindAnioSegunOrigen('selectOrigenExcel',    'inputAnioHorizontalExcel');
});
/* ════════════════════════════════════════════════
   HELPERS: sede / origen
════════════════════════════════════════════════ */
function getSedeOrigen(prefix) {
  const sede   = document.getElementById(`selectSede${prefix}`).value;
  const origen = document.getElementById(`selectOrigen${prefix}`).value;
  return { sede, origen };
}

function validarSedeOrigen(sede, origen, prefijo) {
  const chkSede   = document.getElementById('chkSinSede'   + prefijo);
  const chkOrigen = document.getElementById('chkSinOrigen' + prefijo);

  const sedeOk   = sede   || chkSede?.checked;
  const origenOk = origen || chkOrigen?.checked;

  if (!sedeOk)   { toast('Selecciona una sede o marca "Sin sede"',    'warn'); return false; }
  if (!origenOk) { toast('Selecciona un origen o marca "Sin origen"', 'warn'); return false; }
  return true;
}

/* ════════════════════════════════════════════════
   TOAST
════════════════════════════════════════════════ */
function toast(msg, type = 'info', dur = 4000) {
  const c = document.getElementById('toastCtb');
  const t = document.createElement('div');
  t.className = `ctb-toast ctb-toast-${type}`;
  t.textContent = msg;
  c.appendChild(t);
  requestAnimationFrame(() => requestAnimationFrame(() => t.classList.add('show')));
  setTimeout(() => { t.classList.remove('show'); setTimeout(() => t.remove(), 400); }, dur);
}

/* ════════════════════════════════════════════════
   TABS
════════════════════════════════════════════════ */
document.querySelectorAll('.ctb-tab[data-tab]').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.ctb-tab[data-tab]').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.ctb-panel').forEach(p => p.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById(tab.dataset.tab).classList.add('active');
    if (tab.dataset.tab === 'tab-historial') cargarHistorial();
  });
});

/* ════════════════════════════════════════════════
   UTILIDADES DE PARSEO
════════════════════════════════════════════════ */
function normHeader(h) {
  return h.trim().toLowerCase()
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, '_');
}

function cleanNum(v) {
  if (v === null || v === undefined || v === '') return null;
  const s = String(v).trim().replace(/\./g,'').replace(',','.');
  const n = parseInt(s, 10);
  return isNaN(n) ? null : n;
}

function padFecha(anio, mes) {
  return `${anio}-${String(mes).padStart(2,'0')}-01`;
}

function detectarFormato(headers) {
  const mesesPresentes = headers.filter(h => MESES_MAP[h] !== undefined);
  return mesesPresentes.length >= 6 ? 'horizontal' : 'vertical';
}

/* ── Formato A — vertical ── */
function parsearVertical(headers, lineas, sep) {
  const REQUIRED = ['mcncuenta','ctanombre','mcnfecha','valor'];
  const faltantes = REQUIRED.filter(c => !headers.includes(c));
  if (faltantes.length) {
    return { rows:[], errors:[`Faltan columnas: ${faltantes.join(', ')}`] };
  }

  const rows=[], errors=[];
  for (let i=1; i<lineas.length; i++) {
    if (!lineas[i].trim()) continue;
    const vals = lineas[i].split(sep);
    const obj  = {};
    headers.forEach((h,idx) => { obj[h] = (vals[idx]||'').trim(); });

    if (!obj.mcncuenta) { errors.push(`Fila ${i+1}: mcncuenta vacío`); continue; }
    if (!obj.ctanombre) { errors.push(`Fila ${i+1}: ctanombre vacío`); continue; }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(obj.mcnfecha)) {
      errors.push(`Fila ${i+1}: mcnfecha inválida "${obj.mcnfecha}" (esperado YYYY-MM-DD)`); continue;
    }
    const valor = cleanNum(obj.valor);
    if (valor === null && obj.valor !== '') {
      errors.push(`Fila ${i+1}: valor no numérico "${obj.valor}"`); continue;
    }

    rows.push({
      mcncuenta:   obj.mcncuenta,
      mcnccosto:   obj.mcnccosto || '0',
      ctanombre:   obj.ctanombre,
      mcnfecha:    obj.mcnfecha,
      valor:       valor,
      total_anual: cleanNum(obj.total_anual),
    });
  }
  return { rows, errors };
}

/* ── Formato B — meses horizontales ── */
function parsearHorizontal(headers, lineas, sep, anio) {
  const mesesCols = headers
    .map((h,i) => ({ mes: MESES_MAP[h], idx: i, nombre: h }))
    .filter(x => x.mes !== undefined);

  if (!mesesCols.length) {
    return { rows:[], errors:['No se encontraron columnas de meses (enero…diciembre)'] };
  }

  function findCol(target) {
    const idx = headers.findIndex(h => ALIAS_MAP[h] === target || h === target);
    return idx >= 0 ? idx : -1;
  }
  const idxCuenta = findCol('mcncuenta');
  const idxCcosto = findCol('mcnccosto');
  const idxNombre = findCol('ctanombre');
  const idxTotal  = headers.findIndex(h => h === 'total' || h === 'total_anual');

  if (idxCuenta < 0) return { rows:[], errors:['No se encontró columna de cuenta (cuenta / mcncuenta)'] };
  if (idxNombre < 0) return { rows:[], errors:['No se encontró columna de nombre (nombre cuenta / ctanombre / concepto)'] };

  const rows=[], errors=[];

  for (let i=1; i<lineas.length; i++) {
    if (!lineas[i].trim()) continue;
    const vals        = lineas[i].split(sep);
    const mcncuenta   = (vals[idxCuenta] || '').trim();
    const mcnccosto   = idxCcosto >= 0 ? (vals[idxCcosto] || '0').trim() : '0';
    const ctanombre   = (vals[idxNombre] || '').trim();
    const total_anual = idxTotal >= 0 ? cleanNum(vals[idxTotal]) : null;

    if (!mcncuenta) { errors.push(`Fila ${i+1}: cuenta vacía`); continue; }
    if (!ctanombre) { errors.push(`Fila ${i+1}: nombre de cuenta vacío`); continue; }

    mesesCols.forEach(({ mes, idx }) => {
      const raw   = (vals[idx] || '').trim();
      const valor = cleanNum(raw);
      rows.push({
        mcncuenta,
        mcnccosto,
        ctanombre,
        mcnfecha:    padFecha(anio, mes),
        valor:       valor !== null ? valor : 0,
        total_anual,
      });
    });
  }
  return { rows, errors };
}

/* ════════════════════════════════════════════════
   RENDERIZAR PREVIEW (Excel)
════════════════════════════════════════════════ */
function renderPreview(rows, errors, formato, headEl, bodyEl, statusEl, countEl, btnCargar) {
  statusEl.innerHTML = '';

  if (formato) {
    const bf = document.createElement('span');
    bf.className = formato === 'horizontal' ? 'badge badge-warn' : 'badge badge-info';
    bf.textContent = formato === 'horizontal'
      ? '📊 Formato B — meses horizontales'
      : '📅 Formato A — fecha vertical';
    statusEl.appendChild(bf);
  }

  errors.slice(0,5).forEach(e => {
    const b = document.createElement('span');
    b.className = 'badge badge-err';
    b.textContent = '⚠ ' + e;
    statusEl.appendChild(b);
  });
  if (errors.length > 5) {
    const b = document.createElement('span');
    b.className = 'badge badge-err';
    b.textContent = `+${errors.length-5} errores más`;
    statusEl.appendChild(b);
  }
  if (rows.length) {
    const b = document.createElement('span');
    b.className = 'badge badge-ok';
    b.textContent = `✓ ${rows.length} filas válidas`;
    statusEl.appendChild(b);
  }

  if (!rows.length) { btnCargar.disabled = true; return; }

  headEl.innerHTML = '';
  COLS_ALL.forEach(col => {
    const th = document.createElement('th');
    th.textContent = col;
    headEl.appendChild(th);
  });

  bodyEl.innerHTML = '';
  rows.slice(0, 200).forEach(row => {
    const tr = document.createElement('tr');
    COLS_ALL.forEach(col => {
      const td = document.createElement('td');
      td.className = COLS_NUM.includes(col) ? 'num' : '';
      td.textContent = COLS_NUM.includes(col) ? fmtN(row[col]) : (row[col] ?? '');
      tr.appendChild(td);
    });
    bodyEl.appendChild(tr);
  });

  if (rows.length > 200) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = COLS_ALL.length;
    td.style.cssText = 'text-align:center;color:var(--muted);padding:8px;';
    td.textContent = `… y ${rows.length - 200} filas más`;
    tr.appendChild(td);
    bodyEl.appendChild(tr);
  }

  if (countEl) countEl.textContent = `(${rows.length} registros)`;
  btnCargar.disabled = errors.length > 0;
}

/* ════════════════════════════════════════════════
   ENVIAR A BD
════════════════════════════════════════════════ */
async function enviarRegistros(rows, sede, origen, progressFill, progressLabel, progressWrap, btnEl) {
  progressWrap.classList.add('active');
  btnEl.disabled = true;

  const countSpan = btnEl.querySelector('span');

  while (btnEl.firstChild) btnEl.removeChild(btnEl.firstChild);
  const spinEl = document.createElement('span');
  spinEl.className = 'spin';
  btnEl.appendChild(spinEl);
  btnEl.appendChild(document.createTextNode(' Cargando…'));

  const BATCH = 500;
  let insertados = 0, actualizados = 0;

  for (let i = 0; i < rows.length; i += BATCH) {
    const lote = rows.slice(i, i + BATCH);
    const pct  = Math.round(((i + lote.length) / rows.length) * 100);
    progressFill.style.width = pct + '%';
    progressLabel.textContent = `Enviando ${i+1}–${Math.min(i+BATCH, rows.length)} de ${rows.length}…`;

    try {
      const resp = await fetch(URL_CARGAR_CTB, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF },
        body: JSON.stringify({ registros: lote, sede, origen }),
      });
      const json = await resp.json();
      if (!resp.ok || !json.success) throw new Error(json.error || resp.statusText);
      insertados   += json.insertados   || 0;
      actualizados += json.actualizados || 0;
    } catch (e) {
      toast('Error al enviar lote: ' + e.message, 'error');
      progressWrap.classList.remove('active');
      while (btnEl.firstChild) btnEl.removeChild(btnEl.firstChild);
      const retrySpan = document.createElement('span');
      retrySpan.id = countSpan?.id || '';
      btnEl.appendChild(document.createTextNode('✅ Reintentar '));
      btnEl.appendChild(retrySpan);
      btnEl.disabled = false;
      return;
    }
  }

  progressFill.style.width = '100%';
  progressLabel.textContent = `✓ ${insertados} insertados, ${actualizados} actualizados`;
  toast(`✅ ${insertados} insertados · ${actualizados} actualizados`, 'success');

  while (btnEl.firstChild) btnEl.removeChild(btnEl.firstChild);
  const doneSpan = document.createElement('span');
  doneSpan.id = countSpan?.id || '';
  btnEl.appendChild(document.createTextNode('✅ Cargado '));
  btnEl.appendChild(doneSpan);
  btnEl.disabled = true;

  setTimeout(() => progressWrap.classList.remove('active'), 3000);
}

/* ════════════════════════════════════════════════
   EXCEL — Drop Zone
════════════════════════════════════════════════ */
const dropZone   = document.getElementById('dropZone');
const inputExcel = document.getElementById('inputExcelCtb');

dropZone.addEventListener('click', () => inputExcel.click());
dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('drag-over'); });
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
dropZone.addEventListener('drop', e => {
  e.preventDefault(); dropZone.classList.remove('drag-over');
  if (e.dataTransfer.files[0]) procesarExcel(e.dataTransfer.files[0]);
});
inputExcel.addEventListener('change', e => { if (e.target.files[0]) procesarExcel(e.target.files[0]); });

function procesarExcel(file) {
  document.getElementById('excelFileName').textContent = `Archivo: ${file.name}`;
    const anio = parseInt(document.getElementById('inputAnioHorizontalExcel').value, 10) || ANIO_ACTUAL;
  const reader = new FileReader();
  reader.onload = ev => {
    try {
      const wb   = XLSX.read(new Uint8Array(ev.target.result), { type:'array', cellDates:true });
      const ws   = wb.Sheets[wb.SheetNames[0]];
      const json = XLSX.utils.sheet_to_json(ws, { defval:null, raw:false });
      if (!json.length) { toast('El archivo está vacío', 'warn'); return; }

      const headersRaw = Object.keys(json[0]).map(normHeader);
      const headers    = headersRaw.map(h => ALIAS_MAP[h] || h);
      const formato    = detectarFormato(headers);

      let rows = [], errors = [];
      const sep = '\t';

      if (formato === 'horizontal') {
        const lineas = [
          headersRaw.join(sep),
          ...json.map(row => Object.values(row).map(v => v ?? '').join(sep))
        ];
        ({ rows, errors } = parsearHorizontal(headers, lineas, sep, anio));
      } else {
        const normalizado = json.map(row => {
          const n = {};
          Object.keys(row).forEach(k => {
            const key = ALIAS_MAP[normHeader(k)] || normHeader(k);
            let val = row[k];
            if (key === 'mcnfecha' && val instanceof Date) {
              val = `${val.getFullYear()}-${String(val.getMonth()+1).padStart(2,'0')}-${String(val.getDate()).padStart(2,'0')}`;
            }
            n[key] = val;
          });
          return n;
        });
        const lineas = [
          headers.join(sep),
          ...normalizado.map(row => headers.map(h => row[h] ?? '').join(sep))
        ];
        ({ rows, errors } = parsearVertical(headers, lineas, sep));
      }

      excelRows = rows;
      document.getElementById('excelPreviewCard').style.display = 'block';
      renderPreview(
        rows, errors, formato,
        document.getElementById('excelPreviewHead'),
        document.getElementById('excelPreviewBody'),
        document.getElementById('excelPreviewStatus'),
        document.getElementById('excelCount'),
        document.getElementById('btnCargarExcel')
      );
    } catch (e) {
      toast('Error leyendo Excel: ' + e.message, 'error');
    }
  };
  reader.readAsArrayBuffer(file);
}

document.getElementById('btnCargarExcel').addEventListener('click', () => {
  if (!excelRows.length) return;
  const { sede, origen } = getSedeOrigen('Excel');
  if (!validarSedeOrigen(sede, origen, 'Excel')) return;

  enviarRegistros(
    excelRows, sede, origen,
    document.getElementById('excelProgressFill'),
    document.getElementById('excelProgressLabel'),
    document.getElementById('excelProgressWrap'),
    document.getElementById('btnCargarExcel')
  );
});

/* ════════════════════════════════════════════════
   PLANTILLA EXCEL
════════════════════════════════════════════════ */
document.getElementById('btnDescargarPlantilla').addEventListener('click', () => {
  const wb = XLSX.utils.book_new();
  const ej = `${ANIO_ACTUAL}-01-01`;

  const wsA = XLSX.utils.aoa_to_sheet([
    ['mcncuenta','mcnccosto','ctanombre','mcnfecha','valor','total_anual'],
    ['1','0','Ventas a credito', ej, 3041204838, 43302942701],
    ['613522','0','COSTO DE VENTAS', ej, 4105841202, 55034555088],
  ]);
  XLSX.utils.book_append_sheet(wb, wsA, 'FormatoA_Vertical');

  const wsB = XLSX.utils.aoa_to_sheet([
    ['cuenta','centro de costo','nombre cuenta','enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre','total'],
    ['521005','1','Gastos Bancarios',512999,521624,531329,506422,449860,449860,449860,449860,449860,562148,580365,551735,6015923],
  ]);
  XLSX.utils.book_append_sheet(wb, wsB, 'FormatoB_Horizontal');

  XLSX.writeFile(wb, `plantilla_consolidado_base_${ANIO_ACTUAL}.xlsx`);
  toast('Plantilla descargada (2 hojas de ejemplo)', 'success');
});

/* ════════════════════════════════════════════════
   FILTRO MULTI-SELECCIÓN ESTILO EXCEL
════════════════════════════════════════════════ */
function crearFiltroExcel(hostId, label, onChange, dropLeft = false) {
  const host = document.getElementById(hostId);
  host.classList.add('xl-filter');

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'xl-filter-btn';
  const btnTxt = document.createElement('span');
  btnTxt.className = 'xl-btn-txt';
  const caret = document.createElement('span');
  caret.className = 'xl-caret';
  caret.textContent = '▾';
  btn.append(btnTxt, caret);

  const panel = document.createElement('div');
  panel.className = 'xl-filter-panel' + (dropLeft ? ' drop-left' : '');

  const search = document.createElement('input');
  search.type = 'text';
  search.className = 'xl-filter-search';
  search.placeholder = 'Buscar…';

  const allWrap = document.createElement('label');
  allWrap.className = 'xl-opt xl-opt-all';
  const allChk = document.createElement('input');
  allChk.type = 'checkbox';
  const allTxt = document.createElement('span');
  allTxt.textContent = '(Seleccionar todo)';
  allWrap.append(allChk, allTxt);

  const list = document.createElement('div');
  list.className = 'xl-filter-list';

  const foot = document.createElement('div');
  foot.className = 'xl-filter-foot';
  const footInfo = document.createElement('span');
  const footBtns = document.createElement('div');
  const btnNone = document.createElement('button');
  btnNone.type = 'button';
  btnNone.textContent = 'Ninguno';
  const btnAll = document.createElement('button');
  btnAll.type = 'button';
  btnAll.textContent = 'Todos';
  btnAll.style.marginLeft = '5px';
  footBtns.append(btnNone, btnAll);
  foot.append(footInfo, footBtns);

  panel.append(search, allWrap, list, foot);
  host.append(btn, panel);

  let values   = [];
  let selected = new Set();

  function updateBtn() {
    const total = values.length;
    const n     = selected.size;
    const todo  = n === total && total > 0;
    btn.classList.toggle('filtered', !todo);

    if (!total)       btnTxt.textContent = `${label} (sin datos)`;
    else if (todo)    btnTxt.textContent = `${label}: todos`;
    else if (n === 0) btnTxt.textContent = `${label}: ninguno`;
    else if (n === 1) btnTxt.textContent = `${label}: ${[...selected][0]}`;
    else              btnTxt.textContent = `${label}: ${n} de ${total}`;

    footInfo.textContent = `${n} de ${total}`;
  }

  function visibles() {
    const q = search.value.toLowerCase().trim();
    return q ? values.filter(v => v.toLowerCase().includes(q)) : values;
  }

  function syncAllChk(vis) {
    const marcados = vis.filter(v => selected.has(v)).length;
    allChk.checked       = vis.length > 0 && marcados === vis.length;
    allChk.indeterminate = marcados > 0 && marcados < vis.length;
  }

  function renderList() {
    const vis = visibles();
    while (list.firstChild) list.removeChild(list.firstChild);

    if (!vis.length) {
      const e = document.createElement('div');
      e.className = 'xl-empty';
      e.textContent = 'Sin coincidencias';
      list.appendChild(e);
      syncAllChk(vis);
      return;
    }

    vis.slice(0, 1000).forEach(v => {
      const row = document.createElement('label');
      row.className = 'xl-opt';
      const chk = document.createElement('input');
      chk.type = 'checkbox';
      chk.checked = selected.has(v);
      const txt = document.createElement('span');
      txt.textContent = v;
      txt.title = v;
      chk.addEventListener('change', () => {
        chk.checked ? selected.add(v) : selected.delete(v);
        updateBtn();
        syncAllChk(visibles());
        onChange();
      });
      row.append(chk, txt);
      list.appendChild(row);
    });

    if (vis.length > 1000) {
      const e = document.createElement('div');
      e.className = 'xl-empty';
      e.textContent = `… y ${vis.length - 1000} más (usa la búsqueda)`;
      list.appendChild(e);
    }
    syncAllChk(vis);
  }

  search.addEventListener('input', renderList);

  allChk.addEventListener('change', () => {
    visibles().forEach(v => allChk.checked ? selected.add(v) : selected.delete(v));
    renderList(); updateBtn(); onChange();
  });

  btnAll.addEventListener('click', () => {
    values.forEach(v => selected.add(v));
    renderList(); updateBtn(); onChange();
  });
  btnNone.addEventListener('click', () => {
    selected.clear();
    renderList(); updateBtn(); onChange();
  });

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const abierto = host.classList.contains('open');
    document.querySelectorAll('.xl-filter.open').forEach(f => f.classList.remove('open'));
    if (!abierto) {
      host.classList.add('open');
      search.value = '';
      renderList();
      search.focus();
    }
  });
  panel.addEventListener('click', e => e.stopPropagation());

  updateBtn();

  return {
    setOptions(nuevos) {
      const prevValues = values;
      const eraTodo    = prevValues.length > 0 && selected.size === prevValues.length;
      values = nuevos;
      if (!prevValues.length || eraTodo) {
        selected = new Set(values);
      } else {
        selected = new Set(values.filter(v => selected.has(v)));
        if (!selected.size) selected = new Set(values);
      }
      renderList(); updateBtn();
    },
    matches(v) {
      if (!values.length) return true;
      if (selected.size === values.length) return true;
      return selected.has(String(v ?? '').trim());
    },
    reset() { selected = new Set(values); renderList(); updateBtn(); },
    get activo() { return values.length > 0 && selected.size !== values.length; },
    get seleccionados() { return [...selected]; }
  };
}

document.addEventListener('click', () => {
  document.querySelectorAll('.xl-filter.open').forEach(f => f.classList.remove('open'));
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    document.querySelectorAll('.xl-filter.open').forEach(f => f.classList.remove('open'));
  }
});

/* ════════════════════════════════════════════════
   HISTORIAL
════════════════════════════════════════════════ */
let FLT = null;

function initFiltrosHist() {
  if (FLT) return;
  FLT = {
    sede:   crearFiltroExcel('fltSede',   'Sede',   aplicarFiltrosHist),
    origen: crearFiltroExcel('fltOrigen', 'Origen', aplicarFiltrosHist),
    fecha:  crearFiltroExcel('fltFecha',  'Fecha',  aplicarFiltrosHist),
    cuenta: crearFiltroExcel('fltCuenta', 'Cuenta', aplicarFiltrosHist),
    nombre: crearFiltroExcel('fltNombre', 'Nombre', aplicarFiltrosHist, true),
  };
}

function actualizarBtnEliminar() {
  const checked = document.querySelectorAll('.hist-row-check:checked');
  const btn  = document.getElementById('btnEliminarSeleccionados');
  const span = document.getElementById('selCount');
  btn.disabled = checked.length === 0;
  if (span) span.textContent = checked.length > 0 ? checked.length : '';
}

function opcionesUnicas(data, campo) {
  return [...new Set(
    data.map(r => (r[campo] ?? '').toString().trim()).filter(v => v !== '')
  )];
}

function poblarFiltrosHist(data) {
  initFiltrosHist();
  FLT.sede.setOptions(opcionesUnicas(data, 'sede').sort((a,b) => a.localeCompare(b,'es')));
  FLT.origen.setOptions(opcionesUnicas(data, 'origen').sort((a,b) => a.localeCompare(b,'es')));
  FLT.fecha.setOptions(opcionesUnicas(data, 'mcnfecha').sort());
  FLT.cuenta.setOptions(opcionesUnicas(data, 'mcncuenta')
    .sort((a,b) => a.localeCompare(b,'es',{ numeric:true })));
  FLT.nombre.setOptions(opcionesUnicas(data, 'ctanombre')
    .sort((a,b) => a.localeCompare(b,'es')));
}

function filtrarHist() {
  const q = (document.getElementById('histSearch').value || '').toLowerCase().trim();
  return histData.filter(r => {
    if (!FLT.sede.matches(r.sede))        return false;
    if (!FLT.origen.matches(r.origen))    return false;
    if (!FLT.fecha.matches(r.mcnfecha))   return false;
    if (!FLT.cuenta.matches(r.mcncuenta)) return false;
    if (!FLT.nombre.matches(r.ctanombre)) return false;
    if (q && !`${r.mcncuenta || ''} ${r.ctanombre || ''}`.toLowerCase().includes(q)) return false;
    return true;
  });
}

function aplicarFiltrosHist() {
  const filtrados = filtrarHist();
  renderHistorial(filtrados);
  document.getElementById('histCount').textContent =
    filtrados.length === histData.length
      ? `${histData.length} registros`
      : `${filtrados.length} de ${histData.length} registros`;

  // "Eliminar todo lo filtrado": solo con algún filtro o búsqueda activa
  const hayFiltro = Object.keys(filtrosActivosHist()).length > 0;
  const btn = document.getElementById('btnEliminarFiltrado');
  btn.disabled = !hayFiltro || filtrados.length === 0;
  document.getElementById('filtradoCount').textContent = hayFiltro ? fmtN(filtrados.length) : '';
}

/* Filtros activos del historial, con los nombres de campo del servidor.
   Solo van los activos; una lista vacía = "ninguno" (igual que en pantalla). */
const CAMPO_FILTRO_HIST = { sede: 'sede', origen: 'origen', fecha: 'mcnfecha', cuenta: 'mcncuenta', nombre: 'ctanombre' };
function filtrosActivosHist() {
  const f = {};
  if (FLT) {
    Object.entries(CAMPO_FILTRO_HIST).forEach(([k, campo]) => {
      if (FLT[k].activo) f[campo] = FLT[k].seleccionados;
    });
  }
  const q = (document.getElementById('histSearch').value || '').trim();
  if (q) f.q = q;
  return f;
}

function describirFiltrosHist(f) {
  const nombres = { sede: 'Sede', origen: 'Origen', mcnfecha: 'Fecha', mcncuenta: 'Cuenta', ctanombre: 'Nombre' };
  const partes = Object.entries(f).map(([campo, v]) => {
    if (campo === 'q') return `Búsqueda: "${v}"`;
    const muestra = v.slice(0, 5).join(', ') + (v.length > 5 ? ` y ${v.length - 5} más` : '');
    return `${nombres[campo]}: ${muestra || '(ninguno)'}`;
  });
  return partes.join('\n');
}

async function postEliminar(body) {
  const resp = await fetch(URL_ELIMINAR_FILTRADO_CTB, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF },
    body: JSON.stringify(body),
  });
  const json = await resp.json().catch(() => ({ success: false, error: `HTTP ${resp.status}` }));
  if (!resp.ok || !json.success) throw new Error(json.error || `HTTP ${resp.status}`);
  return json;
}

function botonOcupado(btn, ocupado, textoNormal) {
  btn.disabled = ocupado;
  if (ocupado) {
    btn.dataset.html = btn.innerHTML;
    btn.innerHTML = '<span class="spin"></span> Eliminando…';
  } else if (btn.dataset.html) {
    btn.innerHTML = btn.dataset.html;
  }
}

async function cargarHistorial() {
  initFiltrosHist();
  const body = document.getElementById('histBody');
  body.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--muted);padding:24px;">Cargando...</td></tr>`;

  try {
    const resp = await fetch(URL_OBTENER_CTB);
    const json = await resp.json();
    histData   = json.data || [];
    poblarFiltrosHist(histData);
    aplicarFiltrosHist();
  } catch (e) {
    body.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--danger);padding:24px;">Error al cargar</td></tr>`;
  }
}

function renderHistorial(data) {
  const body = document.getElementById('histBody');
  document.getElementById('histCheckAll').checked = false;
  actualizarBtnEliminar();
  body.innerHTML = '';

  if (!data.length) {
    body.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--muted);padding:24px;">Sin datos</td></tr>`;
    return;
  }

  data.slice(0, 1000).forEach(row => {
    const tr = document.createElement('tr');
    tr.dataset.id = row.id;
    tr.innerHTML = `
      <td style="text-align:center;">
        <input type="checkbox" class="hist-row-check" data-id="${row.id}" style="cursor:pointer;">
      </td>
      <td>${row.mcncuenta||''}</td>
      <td>${row.mcnccosto||''}</td>
      <td>${row.ctanombre||''}</td>
      <td>${row.mcnfecha||''}</td>
      <td class="num">${fmtN(row.valor)}</td>
      <td class="num">${fmtN(row.total_anual)}</td>
      <td>${row.sede||''}</td>
      <td>${row.origen||''}</td>
      <td style="text-align:center;">
        <button class="btn btn-danger" style="padding:3px 8px;font-size:11px;" data-id="${row.id}">🗑</button>
      </td>`;
    tr.querySelector('button').addEventListener('click', () => eliminarFila(row.id, tr));
    tr.querySelector('.hist-row-check').addEventListener('change', actualizarBtnEliminar);
    body.appendChild(tr);
  });

  if (data.length > 1000) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td colspan="10" style="text-align:center;color:var(--muted);padding:8px;">… y ${data.length-1000} más (afina los filtros)</td>`;
    body.appendChild(tr);
  }
}

async function eliminarFila(id, tr) {
  if (!confirm('¿Eliminar este registro?')) return;
  try {
    const resp = await fetch(URL_ELIMINAR_FILA_CTB, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF },
      body: JSON.stringify({ id }),
    });
    const json = await resp.json();
    if (!resp.ok || !json.success) throw new Error(json.error);
    toast('Registro eliminado', 'success');
    await cargarHistorial();
  } catch (e) { toast('Error: ' + e.message, 'error'); }
}

document.getElementById('histCheckAll').addEventListener('change', e => {
  document.querySelectorAll('.hist-row-check').forEach(cb => { cb.checked = e.target.checked; });
  actualizarBtnEliminar();
  const total = filtrarHist().length;
  if (e.target.checked && total > 1000) {
    toast(`Se marcaron las 1.000 filas visibles de ${fmtN(total)}. Para borrar todas usa “Eliminar todo lo filtrado”.`, 'warn');
  }
});

document.getElementById('btnEliminarSeleccionados').addEventListener('click', async () => {
  const ids = [...document.querySelectorAll('.hist-row-check:checked')].map(cb => parseInt(cb.dataset.id, 10));
  if (!ids.length) return;
  if (!confirm(`¿Eliminar ${ids.length} registro(s) seleccionado(s) de la base de datos?`)) return;

  const btn = document.getElementById('btnEliminarSeleccionados');
  botonOcupado(btn, true);
  try {
    // Una sola petición para todos (antes era una por fila).
    const json = await postEliminar({ accion: 'eliminar', filtros: { ids }, esperado: ids.length });
    toast(`${fmtN(json.eliminados)} registro(s) eliminado(s) de la base de datos`, 'success');
  } catch (e) {
    toast('No se eliminó: ' + e.message, 'error');
  } finally {
    botonOcupado(btn, false);
    await cargarHistorial();          // lo que se ve = lo que hay en la base de datos
  }
});

/* Elimina TODO lo que cumple los filtros (no solo las 1.000 filas visibles).
   1) El servidor cuenta cuántos registros cumplen los filtros.
   2) Se confirma ese número exacto.
   3) Se eliminan; si entre medias los datos cambiaron, el servidor no borra nada. */
document.getElementById('btnEliminarFiltrado').addEventListener('click', async () => {
  const filtros = filtrosActivosHist();
  if (!Object.keys(filtros).length) return;
  const btn = document.getElementById('btnEliminarFiltrado');
  try {
    const { total } = await postEliminar({ accion: 'contar', filtros });
    if (!total) { toast('No hay registros con esos filtros en la base de datos', 'warn'); await cargarHistorial(); return; }
    const ok = confirm(
      `Se eliminarán ${fmtN(total)} registros de la base de datos que cumplen:\n\n` +
      describirFiltrosHist(filtros) +
      `\n\nEsta acción no se puede deshacer. ¿Continuar?`);
    if (!ok) return;
    botonOcupado(btn, true);
    try {
      const json = await postEliminar({ accion: 'eliminar', filtros, esperado: total });
      toast(`${fmtN(json.eliminados)} registros eliminados de la base de datos`, 'success');
    } finally {
      botonOcupado(btn, false);
      await cargarHistorial();     // lo que se ve = lo que hay en la base de datos
    }
  } catch (e) {
    toast('No se eliminó: ' + e.message, 'error');
  }
});

document.getElementById('histSearch').addEventListener('input', aplicarFiltrosHist);
document.getElementById('btnRefreshHist').addEventListener('click', cargarHistorial);
document.getElementById('btnLimpiarFiltrosHist').addEventListener('click', () => {
  document.getElementById('histSearch').value = '';
  if (FLT) Object.values(FLT).forEach(f => f.reset());
  aplicarFiltrosHist();
});

document.getElementById('btnVerHistorial').addEventListener('click', () => {
  document.querySelector('[data-tab="tab-historial"]').click();
});

/* ════════════════════════════════════════════════
   BORRAR TODO (con filtros opcionales sede/origen)
════════════════════════════════════════════════ */
const modalBorrar = document.getElementById('modalBorrar');
document.getElementById('btnBorrarTodo').addEventListener('click', () => { modalBorrar.style.display = 'flex'; });
document.getElementById('cancelBorrar').addEventListener('click',  () => { modalBorrar.style.display = 'none'; });
document.getElementById('confirmBorrar').addEventListener('click', async () => {
  modalBorrar.style.display = 'none';
  const sede   = document.getElementById('borrarFilterSede').value   || null;
  const origen = document.getElementById('borrarFilterOrigen').value || null;
  try {
    const resp = await fetch(URL_BORRAR_CTB, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF },
      body:    JSON.stringify({ sede, origen }),
    });
    const json = await resp.json();
    if (!json.success) throw new Error(json.error);
    const label = [sede, origen].filter(Boolean).join(' / ') || 'todos';
    toast(`Eliminados ${fmtN(json.eliminados)} registros de la base de datos (${label})`,
          json.eliminados ? 'success' : 'warn');
  } catch (e) { toast('Error: ' + e.message, 'error'); }
  await cargarHistorial();   // se muestra lo que realmente quedó
});

/* ════════════════════════════════════════════════
   TABLA DIRECTA — editor tipo hoja de cálculo
════════════════════════════════════════════════ */
(function () {

  /* ── Sub-tabs dentro de tab-directa ── */
  document.querySelectorAll('[data-subtab]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('[data-subtab]').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.ctb-subpanel').forEach(p => {
        p.style.display = 'none';
        p.classList.remove('active');
      });
      btn.classList.add('active');
      const panel = document.getElementById(btn.dataset.subtab);
      if (panel) { panel.style.display = 'block'; panel.classList.add('active'); }
    });
  });

  /* ══════════════════════════════════════════════
     FORMATO A — fecha vertical
  ══════════════════════════════════════════════ */
  const DCOLS = [
    { key: 'mcncuenta',   label: 'mcncuenta',   req: true,  type: 'text', w: '120px' },
    { key: 'mcnccosto',   label: 'mcnccosto',   req: false, type: 'text', w: '100px' },
    { key: 'ctanombre',   label: 'ctanombre',   req: true,  type: 'text', w: '220px' },
    { key: 'mcnfecha',    label: 'mcnfecha',    req: true,  type: 'text', w: '120px', ph: `${ANIO_ACTUAL}-01-01` },
    { key: 'valor',       label: 'valor',       req: true,  type: 'num',  w: '120px' },
    { key: 'total_anual', label: 'total_anual', req: false, type: 'num',  w: '120px' },
  ];

  const INIT_ROWS = 30;
  let dRows = [];
  let dValidRows = [];

  function buildHeaders() {
    const headTr = document.getElementById('directaGridHead');
    DCOLS.forEach(col => {
      const th = document.createElement('th');
      th.style.minWidth = col.w;
      th.style.width    = col.w;
      if (col.type === 'num') th.style.textAlign = 'right';
      if (col.key === 'mcnccosto') th.classList.add('col-ccosto'); // ← nuevo
      th.innerHTML = col.label + (col.req ? ' <span style="color:var(--danger);font-weight:700;">*</span>' : '');
      headTr.appendChild(th);
    });
  }

  function buildRows(n) {
    const body  = document.getElementById('directaGridBody');
    const start = dRows.length;

    for (let i = start; i < start + n; i++) {
      const row = Object.fromEntries(DCOLS.map(c => [c.key, '']));
      dRows.push(row);

      const tr = document.createElement('tr');
      tr.dataset.idx = i;

      const numTd = document.createElement('td');
      numTd.style.cssText = 'text-align:center;font-size:11px;color:var(--muted);'
        + 'background:#f1f3f6;border-right:2px solid var(--border2);'
        + 'position:sticky;left:0;z-index:1;padding:3px 6px;user-select:none;';
      numTd.textContent = i + 1;
      tr.appendChild(numTd);

      DCOLS.forEach((col, ci) => {
        const td = document.createElement('td');
        td.style.padding = '0';
        td.style.borderRight = '1px solid var(--border)';
        if (col.key === 'mcnccosto') td.classList.add('col-ccosto');
        
        const inp = document.createElement('input');
        inp.type        = 'text';
        inp.placeholder = col.ph || '';
        inp.dataset.row = i;
        inp.dataset.col = col.key;
        inp.style.cssText =
          'border:none;outline:none;background:transparent;width:100%;'
          + 'padding:5px 8px;font-size:12.5px;font-family:inherit;color:var(--text);'
          + (col.type === 'num' ? 'text-align:right;font-variant-numeric:tabular-nums;' : '');

        inp.addEventListener('focus', () => {
          inp.style.background = 'rgba(37,99,235,.06)';
          inp.style.boxShadow  = 'inset 0 0 0 2px var(--accent)';
          inp.style.borderRadius = '3px';
        });
        inp.addEventListener('blur', () => {
          inp.style.background  = '';
          inp.style.boxShadow   = '';
          inp.style.borderRadius = '';
        });
        inp.addEventListener('input', () => {
          dRows[i][col.key] = inp.value;
          updateRowCount();
        });
        inp.addEventListener('keydown', e => handleDNav(e, i, ci));
        inp.addEventListener('paste',   e => handleDPaste(e, i, ci));

        td.appendChild(inp);
        tr.appendChild(td);
      });

      body.appendChild(tr);
    }
    updateRowCount();
  }

  function getDInput(ri, ci) {
    return document.querySelector(
      `#directaGrid [data-row="${ri}"][data-col="${DCOLS[ci].key}"]`
    );
  }

  function handleDNav(e, ri, ci) {
    const inp = e.target;
    switch (e.key) {
      case 'Tab':
        e.preventDefault();
        if (!e.shiftKey) {
          if (ci + 1 < DCOLS.length)      getDInput(ri, ci + 1)?.focus();
          else if (ri + 1 < dRows.length) getDInput(ri + 1, 0)?.focus();
        } else {
          if (ci > 0)      getDInput(ri, ci - 1)?.focus();
          else if (ri > 0) getDInput(ri - 1, DCOLS.length - 1)?.focus();
        }
        break;
      case 'Enter':
        e.preventDefault();
        if (ri + 1 < dRows.length) getDInput(ri + 1, ci)?.focus();
        break;
      case 'ArrowDown':
        if (ri + 1 < dRows.length) { e.preventDefault(); getDInput(ri + 1, ci)?.focus(); }
        break;
      case 'ArrowUp':
        if (ri > 0) { e.preventDefault(); getDInput(ri - 1, ci)?.focus(); }
        break;
      case 'ArrowRight':
        if (inp.selectionStart === inp.value.length && ci + 1 < DCOLS.length) {
          e.preventDefault(); getDInput(ri, ci + 1)?.focus();
        }
        break;
      case 'ArrowLeft':
        if (inp.selectionStart === 0 && ci > 0) {
          e.preventDefault(); getDInput(ri, ci - 1)?.focus();
        }
        break;
    }
  }

  function handleDPaste(e, startRow, startCol) {
    const text = (e.clipboardData || window.clipboardData).getData('text');
    if (!text.includes('\t') && !text.includes('\n')) return;
    e.preventDefault();

    const sep   = text.includes('\t') ? '\t' : (text.includes(';') ? ';' : ',');
    const lines = text.split('\n').map(l => l.replace(/\r/g, '')).filter(l => l.trim() !== '');

    const needed = startRow + lines.length;
    if (needed > dRows.length) buildRows(needed - dRows.length);

    lines.forEach((line, li) => {
      const ri   = startRow + li;
      const vals = line.split(sep);
      vals.forEach((val, vi) => {
        const ci = startCol + vi;
        if (ci >= DCOLS.length) return;
        const cleaned = val.trim();
        dRows[ri][DCOLS[ci].key] = cleaned;
        const inp = getDInput(ri, ci);
        if (inp) { inp.value = cleaned; inp.style.background = ''; }
      });
      document.querySelector(`#directaGridBody tr[data-idx="${ri}"]`)
        ?.style.setProperty('background', '');
    });

    updateRowCount();
  }

  function updateRowCount() {
    const withData = dRows.filter(r => DCOLS.some(c => r[c.key].trim() !== '')).length;
    document.getElementById('directaRowCount').textContent =
      `${dRows.length} filas · ${withData} con datos`;
  }

  function validateDirecta() {
    const statusEl = document.getElementById('directaStatusBadges');
    statusEl.innerHTML = '';

    document.querySelectorAll('#directaGridBody tr').forEach(tr => { tr.style.background = ''; });
    document.querySelectorAll('#directaGrid input').forEach(inp => { inp.style.background = ''; });

    let valid = 0, errCount = 0;
    const result = [];

    dRows.forEach((row, ri) => {
      const hasData = DCOLS.some(c => row[c.key].trim() !== '');
      if (!hasData) return;

      const errs = [];
      if (!row.mcncuenta.trim()) errs.push('mcncuenta vacío');
      if (!row.ctanombre.trim()) errs.push('ctanombre vacío');

      const fechaOk = /^\d{4}-\d{2}-\d{2}$/.test(row.mcnfecha.trim());
      if (!fechaOk) errs.push('mcnfecha inválida');

      const valorNum = cleanNum(row.valor);
      if (valorNum === null && row.valor.trim() !== '') errs.push('valor no numérico');

      const tr = document.querySelector(`#directaGridBody tr[data-idx="${ri}"]`);

      if (errs.length) {
        errCount++;
        if (tr) tr.style.background = 'rgba(220,38,38,.05)';
        if (!row.mcncuenta.trim()) {
          const inp = getDInput(ri, 0); if (inp) inp.style.background = 'rgba(220,38,38,.15)';
        }
        if (!row.ctanombre.trim()) {
          const inp = getDInput(ri, 2); if (inp) inp.style.background = 'rgba(220,38,38,.15)';
        }
        if (!fechaOk) {
          const inp = getDInput(ri, 3); if (inp) inp.style.background = 'rgba(220,38,38,.15)';
        }
        if (valorNum === null && row.valor.trim() !== '') {
          const inp = getDInput(ri, 4); if (inp) inp.style.background = 'rgba(220,38,38,.15)';
        }
      } else {
        valid++;
        result.push({
          mcncuenta:   row.mcncuenta.trim(),
          mcnccosto:   row.mcnccosto.trim() || '0',
          ctanombre:   row.ctanombre.trim(),
          mcnfecha:    row.mcnfecha.trim(),
          valor:       valorNum,
          total_anual: cleanNum(row.total_anual),
        });
      }
    });

    function mkBadge(cls, txt) {
      const b = document.createElement('span');
      b.className = 'badge ' + cls;
      b.textContent = txt;
      statusEl.appendChild(b);
    }
    if (valid)    mkBadge('badge-ok',  `✓ ${valid} filas válidas`);
    if (errCount) mkBadge('badge-err', `⚠ ${errCount} con errores`);
    if (!valid && !errCount) mkBadge('badge-info', 'Sin datos para validar');

    dValidRows = result;
    document.getElementById('btnDirectaCargar').disabled = valid === 0;
    document.getElementById('directaValidCount').textContent = valid ? `(${valid})` : '';

    return result;
  }

  function clearTable() {
    if (!confirm('¿Limpiar toda la tabla?')) return;
    dRows = []; dValidRows = [];
    document.getElementById('directaGridBody').innerHTML = '';
    document.getElementById('directaStatusBadges').innerHTML = '';
    document.getElementById('btnDirectaCargar').disabled = true;
    document.getElementById('directaValidCount').textContent = '';
    buildRows(INIT_ROWS);
  }

  alCargarPagina(() => {
    buildHeaders();
    buildRows(INIT_ROWS);

    document.getElementById('btnDirectaAddRows').addEventListener('click', () => {
      const n = parseInt(document.getElementById('directaNumRows').value, 10) || 10;
      buildRows(n);
    });
    document.getElementById('btnDirectaClear').addEventListener('click', clearTable);
    document.getElementById('btnDirectaValidar').addEventListener('click', validateDirecta);

    document.getElementById('btnDirectaCargar').addEventListener('click', () => {
      if (!dValidRows.length) return;
      const { sede, origen } = getSedeOrigen('Directa');
      if (!validarSedeOrigen(sede, origen, 'Directa')) return;

      enviarRegistros(
        dValidRows, sede, origen,
        document.getElementById('directaProgressFill'),
        document.getElementById('directaProgressLabel'),
        document.getElementById('directaProgressWrap'),
        document.getElementById('btnDirectaCargar')
      );
    });
    document.getElementById('chkMostrarCcostoDirecta').addEventListener('change', e => {
      document.getElementById('directaGridWrap').classList.toggle('hide-ccosto', !e.target.checked);
    });
    bindCheckboxSinAsignar('chkSinSedeDirecta',   'selectSedeDirecta');
    bindCheckboxSinAsignar('chkSinOrigenDirecta', 'selectOrigenDirecta');
  });

  /* ══════════════════════════════════════════════
     FORMATO B — meses horizontales
  ══════════════════════════════════════════════ */
  (function () {

    const MESES_LABELS = [
      'enero','febrero','marzo','abril','mayo','junio',
      'julio','agosto','septiembre','octubre','noviembre','diciembre'
    ];

    const DCOLSB = [
      { key: 'mcncuenta',   label: 'cuenta',        req: true,  type: 'text', w: '110px' },
      { key: 'mcnccosto',   label: 'centro costo',  req: false, type: 'text', w: '100px' },
      { key: 'ctanombre',   label: 'nombre cuenta', req: true,  type: 'text', w: '200px' },
      ...MESES_LABELS.map(m => ({ key: m, label: m, req: false, type: 'num', w: '90px' })),
      { key: 'total_anual', label: 'total (auto)',  req: false, type: 'num',  w: '120px' },
    ];

    /* Último índice editable (excluye la columna calculada) */
    const LAST_EDITABLE = DCOLSB.length - 2;

    const INIT_ROWS_B = 20;
    let dRowsB      = [];
    let dValidRowsB = [];

    function buildHeadersB() {
      const headTr = document.getElementById('directaBGridHead');
      DCOLSB.forEach(col => {
        const th = document.createElement('th');
        th.style.minWidth = col.w;
        th.style.width    = col.w;
        if (col.type === 'num') th.style.textAlign = 'right';
        if (col.key === 'mcnccosto') th.classList.add('col-ccosto');
        if (MESES_LABELS.includes(col.key)) {
          th.style.background = '#f0edff';
          th.style.color = '#5b21b6';
        }
        if (col.key === 'total_anual') {
          th.style.background = '#e8eaee';
          th.title = 'Suma automática de enero…diciembre';
        }
        th.innerHTML = col.label + (col.req ? ' <span style="color:var(--danger);font-weight:700;">*</span>' : '');
        headTr.appendChild(th);
      });
    }

    /* ── Recalcular el total de una fila ── */
    function recalcTotalB(ri) {
      if (!dRowsB[ri]) return;
      const conDato = MESES_LABELS.some(m => String(dRowsB[ri][m] ?? '').trim() !== '');
      const suma    = MESES_LABELS.reduce((acc, m) => acc + (cleanNum(dRowsB[ri][m]) || 0), 0);

      dRowsB[ri].total_anual = conDato ? String(suma) : '';

      const inp = document.querySelector(
        `#directaBGrid [data-row="${ri}"][data-col="total_anual"]`
      );
      if (inp) inp.value = conDato ? fmtN(suma) : '';
    }

    function buildRowsB(n) {
      const body  = document.getElementById('directaBGridBody');
      const start = dRowsB.length;

      for (let i = start; i < start + n; i++) {
        const row = Object.fromEntries(DCOLSB.map(c => [c.key, '']));
        dRowsB.push(row);

        const tr = document.createElement('tr');
        tr.dataset.idx = i;

        const numTd = document.createElement('td');
        numTd.style.cssText = 'text-align:center;font-size:11px;color:var(--muted);'
          + 'background:#f1f3f6;border-right:2px solid var(--border2);'
          + 'position:sticky;left:0;z-index:1;padding:3px 6px;user-select:none;';
        numTd.textContent = i + 1;
        tr.appendChild(numTd);

        DCOLSB.forEach((col, ci) => {
          const esTotal = col.key === 'total_anual';

          const td = document.createElement('td');
          td.style.padding = '0';
          td.style.borderRight = '1px solid var(--border)';
          if (col.key === 'mcnccosto') td.classList.add('col-ccosto');
          if (MESES_LABELS.includes(col.key)) td.style.background = '#faf8ff';
          if (esTotal)                        td.style.background = '#f1f3f6';

          const inp = document.createElement('input');
          inp.type        = 'text';
          inp.dataset.row = i;
          inp.dataset.col = col.key;
          inp.style.cssText =
            'border:none;outline:none;background:transparent;width:100%;'
            + 'padding:5px 8px;font-size:12.5px;font-family:inherit;color:var(--text);'
            + (col.type === 'num' ? 'text-align:right;font-variant-numeric:tabular-nums;' : '');

          if (esTotal) {
            /* Columna calculada: bloqueada */
            inp.readOnly = true;
            inp.tabIndex = -1;
            inp.title    = 'Suma automática de enero…diciembre';
            inp.style.color      = 'var(--muted)';
            inp.style.fontWeight = '600';
            inp.style.cursor     = 'not-allowed';
            inp.addEventListener('mousedown', e => e.preventDefault());
          } else {
            inp.addEventListener('focus', () => {
              inp.style.background = 'rgba(124,58,237,.06)';
              inp.style.boxShadow  = 'inset 0 0 0 2px #7c3aed';
              inp.style.borderRadius = '3px';
            });
            inp.addEventListener('blur', () => {
              inp.style.background  = '';
              inp.style.boxShadow   = '';
              inp.style.borderRadius = '';
            });
            inp.addEventListener('input', () => {
              dRowsB[i][col.key] = inp.value;
              if (MESES_LABELS.includes(col.key)) recalcTotalB(i);
              updateRowCountB();
            });
            inp.addEventListener('keydown', e => handleDNavB(e, i, ci));
            inp.addEventListener('paste',   e => handleDPasteB(e, i, ci));
          }

          td.appendChild(inp);
          tr.appendChild(td);
        });

        body.appendChild(tr);
      }
      updateRowCountB();
    }

    function getDInputB(ri, ci) {
      return document.querySelector(
        `#directaBGrid [data-row="${ri}"][data-col="${DCOLSB[ci].key}"]`
      );
    }

    function handleDNavB(e, ri, ci) {
      const inp = e.target;
      switch (e.key) {
        case 'Tab':
          e.preventDefault();
          if (!e.shiftKey) {
            if (ci < LAST_EDITABLE)          getDInputB(ri, ci + 1)?.focus();
            else if (ri + 1 < dRowsB.length) getDInputB(ri + 1, 0)?.focus();
          } else {
            if (ci > 0)      getDInputB(ri, ci - 1)?.focus();
            else if (ri > 0) getDInputB(ri - 1, LAST_EDITABLE)?.focus();
          }
          break;
        case 'Enter':
          e.preventDefault();
          if (ri + 1 < dRowsB.length) getDInputB(ri + 1, ci)?.focus();
          break;
        case 'ArrowDown':
          if (ri + 1 < dRowsB.length) { e.preventDefault(); getDInputB(ri + 1, ci)?.focus(); }
          break;
        case 'ArrowUp':
          if (ri > 0) { e.preventDefault(); getDInputB(ri - 1, ci)?.focus(); }
          break;
        case 'ArrowRight':
          if (inp.selectionStart === inp.value.length && ci < LAST_EDITABLE) {
            e.preventDefault(); getDInputB(ri, ci + 1)?.focus();
          }
          break;
        case 'ArrowLeft':
          if (inp.selectionStart === 0 && ci > 0) {
            e.preventDefault(); getDInputB(ri, ci - 1)?.focus();
          }
          break;
      }
    }

    function handleDPasteB(e, startRow, startCol) {
      const text = (e.clipboardData || window.clipboardData).getData('text');
      if (!text.includes('\t') && !text.includes('\n')) return;
      e.preventDefault();

      const sep   = text.includes('\t') ? '\t' : (text.includes(';') ? ';' : ',');
      const lines = text.split('\n').map(l => l.replace(/\r/g, '')).filter(l => l.trim() !== '');

      const needed = startRow + lines.length;
      if (needed > dRowsB.length) buildRowsB(needed - dRowsB.length);

      lines.forEach((line, li) => {
        const ri   = startRow + li;
        const vals = line.split(sep);
        vals.forEach((val, vi) => {
          const ci = startCol + vi;
          if (ci >= DCOLSB.length) return;
          if (DCOLSB[ci].key === 'total_anual') return;   // calculada: se ignora
          const cleaned = val.trim();
          dRowsB[ri][DCOLSB[ci].key] = cleaned;
          const inp = getDInputB(ri, ci);
          if (inp) { inp.value = cleaned; inp.style.background = ''; }
        });
        recalcTotalB(ri);
      });
      updateRowCountB();
    }

    function updateRowCountB() {
      const withData = dRowsB.filter(r => DCOLSB.some(c => r[c.key].trim() !== '')).length;
      document.getElementById('directaBRowCount').textContent =
        `${dRowsB.length} filas · ${withData} con datos`;
    }

    /* ── Validar y expandir a filas Formato A ── */
    function validateDirectaB() {
      const statusEl = document.getElementById('directaBStatusBadges');
      statusEl.innerHTML = '';
      const anio = parseInt(document.getElementById('directaBAnio').value, 10) || ANIO_ACTUAL;

      document.querySelectorAll('#directaBGridBody tr').forEach(tr => { tr.style.background = ''; });
      document.querySelectorAll('#directaBGrid input').forEach(inp => {
        if (inp.dataset.col !== 'total_anual') inp.style.background = '';
      });

      let valid = 0, errCount = 0;
      const result = [];

      dRowsB.forEach((row, ri) => {
        const hasData = DCOLSB.some(c => row[c.key].trim() !== '');
        if (!hasData) return;

        const errs = [];
        if (!row.mcncuenta.trim()) errs.push('cuenta vacía');
        if (!row.ctanombre.trim()) errs.push('nombre vacío');

        const trEl = document.querySelector(`#directaBGridBody tr[data-idx="${ri}"]`);

        if (errs.length) {
          errCount++;
          if (trEl) trEl.style.background = 'rgba(220,38,38,.05)';
          if (!row.mcncuenta.trim()) {
            const inp = getDInputB(ri, 0); if (inp) inp.style.background = 'rgba(220,38,38,.15)';
          }
          if (!row.ctanombre.trim()) {
            const inp = getDInputB(ri, 2); if (inp) inp.style.background = 'rgba(220,38,38,.15)';
          }
          return;
        }

        /* El total enviado es siempre el calculado */
        recalcTotalB(ri);
        const totalCalculado = cleanNum(row.total_anual);

        let hasMes = false;
        MESES_LABELS.forEach((mes, idx) => {
          const raw   = row[mes].trim();
          const valor = cleanNum(raw);
          if (raw !== '') {
            hasMes = true;
            result.push({
              mcncuenta:   row.mcncuenta.trim(),
              mcnccosto:   row.mcnccosto.trim() || '0',
              ctanombre:   row.ctanombre.trim(),
              mcnfecha:    padFecha(anio, idx + 1),
              valor:       valor !== null ? valor : 0,
              total_anual: totalCalculado,
            });
          }
        });

        if (hasMes) valid++;
      });

      function mkBadge(cls, txt) {
        const b = document.createElement('span');
        b.className = 'badge ' + cls;
        b.textContent = txt;
        statusEl.appendChild(b);
      }
      if (valid)    mkBadge('badge-ok',  `✓ ${valid} cuentas · ${result.length} registros mensuales`);
      if (errCount) mkBadge('badge-err', `⚠ ${errCount} filas con errores`);
      if (!valid && !errCount) mkBadge('badge-info', 'Sin datos para validar');

      dValidRowsB = result;
      document.getElementById('btnDirectaBCargar').disabled = result.length === 0;
      document.getElementById('directaBValidCount').textContent =
        result.length ? `(${result.length} registros)` : '';

      return result;
    }

    function clearTableB() {
      if (!confirm('¿Limpiar la tabla Formato B?')) return;
      dRowsB = []; dValidRowsB = [];
      document.getElementById('directaBGridBody').innerHTML = '';
      document.getElementById('directaBStatusBadges').innerHTML = '';
      document.getElementById('btnDirectaBCargar').disabled = true;
      document.getElementById('directaBValidCount').textContent = '';
      buildRowsB(INIT_ROWS_B);
    }

    alCargarPagina(() => {
      buildHeadersB();
      buildRowsB(INIT_ROWS_B);

      document.getElementById('btnDirectaBAddRows').addEventListener('click', () => {
        const n = parseInt(document.getElementById('directaBNumRows').value, 10) || 10;
        buildRowsB(n);
      });
      document.getElementById('btnDirectaBClear').addEventListener('click', clearTableB);
      document.getElementById('btnDirectaBValidar').addEventListener('click', validateDirectaB);

      document.getElementById('btnDirectaBCargar').addEventListener('click', () => {
        if (!dValidRowsB.length) return;
        const { sede, origen } = getSedeOrigen('DirectaB');
        if (!validarSedeOrigen(sede, origen, 'DirectaB')) return;

        enviarRegistros(
          dValidRowsB, sede, origen,
          document.getElementById('directaBProgressFill'),
          document.getElementById('directaBProgressLabel'),
          document.getElementById('directaBProgressWrap'),
          document.getElementById('btnDirectaBCargar')
        );
      });
      document.getElementById('chkMostrarCcostoDirectaB').addEventListener('change', e => {
        document.getElementById('directaBGridWrap').classList.toggle('hide-ccosto', !e.target.checked);
      });
      bindCheckboxSinAsignar('chkSinSedeDirectaB',   'selectSedeDirectaB');
      bindCheckboxSinAsignar('chkSinOrigenDirectaB', 'selectOrigenDirectaB');
    });

  })(); /* /Formato B */

})(); /* /Tabla Directa */
}
