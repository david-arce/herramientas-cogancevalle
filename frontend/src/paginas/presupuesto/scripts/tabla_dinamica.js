/* tabla_dinamica.js — tabla dinámica del consolidado (cuenta → vínculo → detalle), con edición, inflación y redistribución.
 * Antes era el <script> de templates/presupuesto_consolidado/tabla_dinamica.html; la pantalla ahora es de React
 * (frontend/src/paginas/presupuesto/consolidado/), que pinta el mismo HTML e inicia este módulo.
 */

let iniciado = false;

/** Ejecuta la pantalla una sola vez, cuando React ya pintó su HTML. */
export function iniciar() {
if (iniciado) return;
iniciado = true;
// La pantalla es de React: este módulo se inicia cuando el DOM ya está pintado, así que lo que
// antes esperaba a DOMContentLoaded / load se ejecuta enseguida.
function alCargarPagina(fn) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
  else fn();
}
        /* ══════════════════════════════════════════════════════════════════════
           ESTADO GLOBAL
        ══════════════════════════════════════════════════════════════════════ */
        let datosGlobales = [];
        let filtrosActivos = { cuenta: [], zona: [], destino: [], costo: [], ctanombre: [], responsable: [] };
        let valoresFiltros = { cuenta: [], zona: [], destino: [], costo: [], ctanombre: [], responsable: [] };
        let busquedaGeneral = '';   // texto de la búsqueda general (parámetro "q" del backend)

        let registroEnEdicion = null;
        let registroAEliminar = null;
        let contextoPaginacion = {};

        // ▼ NUEVO: cache de registros cargados y registros filtrados en el modal
        let _registrosCargados = [];      // todos los registros del servidor
        let _registrosFiltrados = [];     // registros tras aplicar filtros locales

        const MESES = ['enero','febrero','marzo','abril','mayo','junio',
                       'julio','agosto','septiembre','octubre','noviembre','diciembre'];

        /* ══════════════════════════════════════════════════════════════════════
           UTILS
        ══════════════════════════════════════════════════════════════════════ */
        function formatearNumero(n) {
            if (n === 0) return '-';
            return new Intl.NumberFormat('es-CO', { minimumFractionDigits:0, maximumFractionDigits:0 }).format(n);
        }

        function mostrarToast(mensaje, tipo='success') {
            const t = document.getElementById('toast');
            t.textContent = mensaje;
            t.className = `show ${tipo}`;
            clearTimeout(t._timer);
            t._timer = setTimeout(() => t.className = '', 3200);
        }

        function getCsrfToken() {
            const m = document.cookie.match(/csrftoken=([^;]+)/);
            return m ? m[1] : '';
        }

        /* ══════════════════════════════════════════════════════════════════════
           MODALES
        ══════════════════════════════════════════════════════════════════════ */
        function abrirModal(id)  { document.getElementById(id).classList.add('active'); }
        function cerrarModal(id) { document.getElementById(id).classList.remove('active'); }
        function cerrarModalSiOverlay(e, id) {
            if (e.target === document.getElementById(id)) cerrarModal(id);
        }

        /* ══════════════════════════════════════════════════════════════════════
           CONVERSIÓN SERIAL EXCEL → FECHA LEGIBLE
        ══════════════════════════════════════════════════════════════════════ */
        function excelSerialAFecha(serial) {
            if (!serial && serial !== 0) return '-';
            const n = parseInt(serial, 10);
            if (isNaN(n) || n < 1) return serial;
            const fecha = new Date(Date.UTC(1899, 11, 30) + n * 86400000);
            return fecha.toLocaleDateString('es-CO', {
                day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'
            });
        }

        /* ══════════════════════════════════════════════════════════════════════
           ▼ NUEVO: FILTROS DENTRO DEL MODAL DE REGISTROS
        ══════════════════════════════════════════════════════════════════════ */
        /* ══ Multi-select dropdowns del modal de registros ════════════════════════ */
        const RM_TIPOS = ['fecha','zona','ccosto','destino'];
        const _rmState = { fecha:new Set(), zona:new Set(), ccosto:new Set(), destino:new Set() };

        function _rmToggle(tipo) {
            RM_TIPOS.forEach(t => { if (t !== tipo) document.getElementById(`rm-panel-${t}`).classList.remove('open'); });
            document.getElementById(`rm-panel-${tipo}`).classList.toggle('open');
        }

        const _rmSnapshot = {};

        function _rmFiltrarOpciones(tipo) {
            const q = document.getElementById(`rm-search-${tipo}`).value.trim().toLowerCase();
            const opciones = [...document.querySelectorAll(`#rm-opts-${tipo} .rm-option`)];

            if (q && _rmSnapshot[tipo] === undefined) _rmSnapshot[tipo] = new Set(_rmState[tipo]);

            if (!q) {
                opciones.forEach(op => op.style.display = '');
                if (_rmSnapshot[tipo] !== undefined) {
                    _rmState[tipo] = new Set(_rmSnapshot[tipo]);
                    opciones.forEach(op => op.querySelector('input').checked = _rmState[tipo].has(op.dataset.val));
                    _rmSnapshot[tipo] = undefined;
                }
            } else {
                _rmState[tipo].clear();
                opciones.forEach(op => {
                    const texto = (op.textContent + ' ' + op.dataset.val).toLowerCase();
                    const match = texto.includes(q);
                    op.style.display = match ? '' : 'none';
                    op.querySelector('input').checked = match;
                    if (match) _rmState[tipo].add(op.dataset.val);
                });
            }
            _rmActualizarBoton(tipo);
        }

        function _rmSelTodos(tipo, checked) {
            document.querySelectorAll(`#rm-opts-${tipo} .rm-option`).forEach(op => {
                if (op.style.display !== 'none') {
                    op.querySelector('input').checked = checked;
                    checked
                        ? _rmState[tipo].add(op.dataset.val)
                        : _rmState[tipo].delete(op.dataset.val);
                }
            });
            _rmActualizarBoton(tipo);
        }

        function _rmOnCheck(tipo, val, checked) {
            checked ? _rmState[tipo].add(val) : _rmState[tipo].delete(val);
            _rmActualizarBoton(tipo);
            _contarFiltrosActivos();
        }

        function _rmActualizarBoton(tipo) {
            const total = document.querySelectorAll(`#rm-opts-${tipo} .rm-option`).length;
            const sel   = _rmState[tipo].size;
            const span  = document.getElementById(`rmd-${tipo}-text`);
            if (sel === 0 || sel === total) span.innerHTML = (tipo === 'fecha' || tipo === 'zona') ? 'Todas' : 'Todos';
            else span.innerHTML = `<span class="rm-selected-badge">${sel}</span> seleccionados`;
            _contarFiltrosActivos();
        }

        function _poblarSelectsFiltros(registros) {
            _rmPoblar('zona',    [...new Set(registros.map(r => r.mcnzona   ).filter(Boolean))].sort());
            _rmPoblar('ccosto',  [...new Set(registros.map(r => r.mcnccosto ).filter(Boolean))].sort());
            _rmPoblar('destino', [...new Set(registros.map(r => r.mcndestino).filter(Boolean))].sort());
        }

        function _poblarSelectFecha(registros) {
            const fechas = [...new Set(
                registros.map(r => r.mcnfecha).filter(f => f !== null && f !== undefined)
            )].sort((a, b) => a - b);
            _rmPoblar('fecha', fechas.map(f => ({ val: String(f), label: excelSerialAFecha(f) })));
        }

        function _rmPoblar(tipo, valores) {
            const container = document.getElementById(`rm-opts-${tipo}`);
            const selActual = new Set(_rmState[tipo]);
            _rmState[tipo].clear();
            container.innerHTML = '';

            const items = valores.map(v =>
                typeof v === 'object' ? v : { val: String(v), label: String(v) }
            );

            items.forEach(({ val, label }) => {
                const checked = selActual.has(val);
                if (checked) _rmState[tipo].add(val);

                const div = document.createElement('div');
                div.className = 'rm-option';
                div.dataset.val = val;
                div.innerHTML = `<input type="checkbox" ${checked ? 'checked' : ''}
                    onchange="_rmOnCheck('${tipo}','${val.replace(/'/g,"\\'")}',this.checked)">
                    <span>${label}</span>`;
                container.appendChild(div);
            });

            _rmActualizarBoton(tipo);
        }

        function _contarFiltrosActivos() {
            let activos = 0;
            RM_TIPOS.forEach(tipo => {
                const total = document.querySelectorAll(`#rm-opts-${tipo} .rm-option`).length;
                if (_rmState[tipo].size > 0 && _rmState[tipo].size < total) activos++;
            });
            const badge = document.getElementById('regFiltrosBadge');
            if (activos > 0) { badge.textContent = `${activos} activo${activos>1?'s':''}`; badge.style.display = 'inline-block'; }
            else badge.style.display = 'none';
        }

        function aplicarFiltrosRegistros() {
            const tot = t => document.querySelectorAll(`#rm-opts-${t} .rm-option`).length;
            const activo = t => _rmState[t].size > 0 && _rmState[t].size < tot(t);

            _registrosFiltrados = _registrosCargados.filter(r => {
                if (activo('fecha')   && !_rmState.fecha.has(String(r.mcnfecha)))    return false;
                if (activo('zona')    && !_rmState.zona.has(r.mcnzona    || ''))     return false;
                if (activo('ccosto')  && !_rmState.ccosto.has(r.mcnccosto || ''))    return false;
                if (activo('destino') && !_rmState.destino.has(r.mcndestino || ''))  return false;
                return true;
            });

            _contarFiltrosActivos();
            _cerrarTodosRmPanels();
            _renderizarRegistros(_registrosFiltrados, 1);
        }

        function limpiarFiltrosRegistros() {
            RM_TIPOS.forEach(tipo => {
                _rmState[tipo].clear();
                document.querySelectorAll(`#rm-opts-${tipo} .rm-option input`).forEach(cb => cb.checked = false);
                document.getElementById(`rm-search-${tipo}`).value = '';
                _rmActualizarBoton(tipo);
            });
            _registrosFiltrados = [..._registrosCargados];
            _contarFiltrosActivos();
            _renderizarRegistros(_registrosFiltrados, 1);
        }

        function _limpiarFiltrosLocalesSinRender() {
            RM_TIPOS.forEach(tipo => {
                _rmState[tipo].clear();
                document.getElementById(`rm-opts-${tipo}`).innerHTML = '';
                _rmActualizarBoton(tipo);
            });
            document.getElementById('regFiltrosBadge').style.display = 'none';
        }

        function _cerrarTodosRmPanels() {
            RM_TIPOS.forEach(t => document.getElementById(`rm-panel-${t}`).classList.remove('open'));
        }

        /* Cerrar panels al click fuera */
        document.addEventListener('click', e => {
            if (!e.target.closest('.rm-dropdown')) _cerrarTodosRmPanels();
            if (!e.target.closest('.filter-dropdown'))
                document.querySelectorAll('.filter-panel').forEach(p => p.classList.remove('show'));
        });

        /* ══════════════════════════════════════════════════════════════════════
           CARGAR REGISTROS DE UN DETALLE
        ══════════════════════════════════════════════════════════════════════ */
        const REG_POR_PAGINA = 15;

        async function verRegistrosDetalle(ctanombre, vinnombre, mcndetalle) {
            contextoPaginacion = { ctanombre, vinnombre, mcndetalle, pagina: 1 };
            document.getElementById('modalRegistrosTitulo').textContent =
                `📋 Registros — ${mcndetalle}`;
            document.getElementById('modalRegistrosBody').innerHTML =
                `<div class="modal-loading"><div class="mini-spinner"></div><span>Cargando...</span></div>`;
            // Limpiar filtros locales al abrir el modal
            _limpiarFiltrosLocalesSinRender();
            abrirModal('modalRegistros');
            await _cargarPaginaRegistros(1);
        }

        async function _cargarPaginaRegistros(pagina) {
            if (contextoPaginacion._nivel) {
                await _cargarPaginaRegistrosNivel(pagina);
                return;
            }

            const { ctanombre, vinnombre, mcndetalle } = contextoPaginacion;
            contextoPaginacion.pagina = pagina;

            const params = new URLSearchParams({ ctanombre, vinnombre, mcndetalle });
            if (filtrosActivos.cuenta.length)   params.set('mcncuenta',  filtrosActivos.cuenta.join(','));
            if (filtrosActivos.zona.length)     params.set('mcnzona',    filtrosActivos.zona.join(','));
            if (filtrosActivos.destino.length)  params.set('mcndestino', filtrosActivos.destino.join(','));
            if (filtrosActivos.costo.length)    params.set('mcnccosto',  filtrosActivos.costo.join(','));
            if (filtrosActivos.responsable.length) params.set('responsable', filtrosActivos.responsable.join(','));
            if (busquedaGeneral)                params.set('q', busquedaGeneral);

            try {
                const resp = await fetch(`/presupuesto/obtener-registros-detalle/?${params}`);
                const data = await resp.json();
                if (data.error) { mostrarToast('Error: ' + data.error, 'error'); return; }

                // ▼ Guardar en cache y poblar selects de filtros locales
                _registrosCargados   = data.registros;
                _registrosFiltrados  = [..._registrosCargados];
                _poblarSelectsFiltros(_registrosCargados);
                _poblarSelectFecha(_registrosCargados);

                _renderizarRegistros(_registrosFiltrados, pagina);
            } catch(e) {
                mostrarToast('Error al cargar registros', 'error');
            }
        }

        function _renderizarRegistros(registros, pagina) {
            const total = registros.length;
            const totalPags = Math.ceil(total / REG_POR_PAGINA) || 1;
            const inicio = (pagina - 1) * REG_POR_PAGINA;
            const fin    = Math.min(inicio + REG_POR_PAGINA, total);
            const slice  = registros.slice(inicio, fin);

            let html = `<p style="font-size:.82rem;color:#6b7280;margin-bottom:10px;">
                            ${total} registro${total!==1?'s':''} encontrado${total!==1?'s':''}
                            ${total < _registrosCargados.length
                                ? `<span style="color:#4f46e5;font-weight:600;"> (${_registrosCargados.length} total, filtrado)</span>`
                                : ''}
                        </p>`;

            if (total === 0) {
                html += `<p style="text-align:center;color:#9ca3af;padding:24px;">Sin registros para los filtros aplicados.</p>`;
            } else {
                html += `<div class="registros-list">`;
                slice.forEach(reg => {
                    const saldo = (reg.mcnvaldebi || 0) - (reg.mcnvalcred || 0);
                    const signo = saldo >= 0 ? '+' : '';
                    const fechaFmt = excelSerialAFecha(reg.mcnfecha);
                    html += `
                    <div class="registro-item" id="reg-item-${reg.id}">
                        <div class="reg-row reg-row-top">
                            <div class="reg-field">
                                <span class="reg-label">Fecha</span>
                                <span class="reg-value">${fechaFmt}</span>
                                <span style="font-size:.68rem;color:#c4b5fd;">(serial: ${reg.mcnfecha ?? '-'})</span>
                            </div>
                            <div class="reg-field">
                                <span class="reg-label">Débito / Crédito</span>
                                <span class="reg-value">
                                    ${formatearNumero(reg.mcnvaldebi)} /
                                    ${formatearNumero(reg.mcnvalcred)}
                                </span>
                            </div>
                            <div class="reg-field">
                                <span class="reg-label">Saldo</span>
                                <span class="reg-value" style="color:${saldo>=0?'#15803d':'#dc2626'}">
                                    ${signo}${formatearNumero(saldo)}
                                </span>
                            </div>
                            <div class="reg-actions">
                                <button class="btn-edit"   onclick="abrirEditar(${JSON.stringify(reg).replace(/"/g,'&quot;')})">✏️ Editar</button>
                                <button class="btn-delete" onclick="abrirEliminar(${reg.id},'${(reg.mcndetalle||'').replace(/'/g,"\\'")}')">🗑️ Eliminar</button>
                            </div>
                        </div>
                        <div class="reg-row reg-row-bottom">
                            <div class="reg-field">
                                <span class="reg-label">Zona</span>
                                <span class="reg-value">${reg.mcnzona || '-'}</span>
                            </div>
                            <div class="reg-field">
                                <span class="reg-label">Centro de Costo</span>
                                <span class="reg-value">${reg.mcnccosto || '-'}</span>
                            </div>
                            <div class="reg-field">
                                <span class="reg-label">Destino</span>
                                <span class="reg-value">${reg.mcndestino || '-'}</span>
                            </div>
                        </div>
                    </div>`;
                });
                html += `</div>`;

                if (totalPags > 1) {
                    html += `<div class="reg-pagination">
                        <span>Página ${pagina} de ${totalPags}</span>`;
                    if (pagina > 1) html += `<button onclick="_irPaginaFiltrada(${pagina-1})">◀ Ant.</button>`;
                    for (let p = Math.max(1,pagina-2); p <= Math.min(totalPags,pagina+2); p++) {
                        html += `<button class="${p===pagina?'active':''}" onclick="_irPaginaFiltrada(${p})">${p}</button>`;
                    }
                    if (pagina < totalPags) html += `<button onclick="_irPaginaFiltrada(${pagina+1})">Sig. ▶</button>`;
                    html += `</div>`;
                }
            }

            document.getElementById('modalRegistrosBody').innerHTML = html;
        }

        /** Paginación sobre el conjunto filtrado actual */
        function _irPaginaFiltrada(pagina) {
            contextoPaginacion.pagina = pagina;
            _renderizarRegistros(_registrosFiltrados, pagina);
        }

        /* ══════════════════════════════════════════════════════════════════════
           FORMATO TIPO EXCEL PARA CAMPOS NUMÉRICOS
        ══════════════════════════════════════════════════════════════════════ */
        const FMT_ES = new Intl.NumberFormat('es-CO', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });

        function aplicarFormato(input) {
            const raw = input.dataset.rawValue ?? input.value;
            const num = parseFloat(String(raw).replace(/[^\d.-]/g, ''));
            if (!isNaN(num)) {
                input.dataset.rawValue = num;
                input.value = FMT_ES.format(num);
                input.style.color = num < 0 ? '#dc2626' : '#111';
            }
        }

        function quitarFormato(input) {
            const raw = input.dataset.rawValue ?? input.value;
            const num = parseFloat(String(raw).replace(/[^\d.-]/g, ''));
            input.value = isNaN(num) ? '' : num;
            input.select();
        }

        /* ══════════════════════════════════════════════════════════════════════
           EDITAR REGISTRO
           ▼ MODIFICADO: ahora se muestran zona, ccosto editables + fecha legible
        ══════════════════════════════════════════════════════════════════════ */
        function abrirEditar(reg) {
            registroEnEdicion = reg;
            document.getElementById('edit-mcnfecha').value          = reg.mcnfecha   ?? '';
            // ▼ Mostrar fecha legible en campo de solo lectura
            document.getElementById('edit-mcnfecha-legible').value  = excelSerialAFecha(reg.mcnfecha);
            document.getElementById('edit-mcncuenta').value         = reg.mcncuenta  ?? '';
            document.getElementById('edit-mcnzona').value           = reg.mcnzona    ?? '';   // ▼ editable
            document.getElementById('edit-mcndestino').value        = reg.mcndestino ?? '';
            document.getElementById('edit-mcnccosto').value         = reg.mcnccosto  ?? '';   // ▼ editable
            document.getElementById('edit-mcndetalle').value        = reg.mcndetalle ?? '';
            document.getElementById('edit-ctanombre').value         = reg.ctanombre  ?? '';
            document.getElementById('edit-vinnombre').value         = reg.vinnombre  ?? '';

            const debi = document.getElementById('edit-mcnvaldebi');
            const cred = document.getElementById('edit-mcnvalcred');
            debi.dataset.rawValue = reg.mcnvaldebi ?? 0;
            cred.dataset.rawValue = reg.mcnvalcred ?? 0;
            aplicarFormato(debi);
            aplicarFormato(cred);

            abrirModal('modalEditar');
        }

        async function guardarEdicion() {
            if (!registroEnEdicion) return;

            const payload = {
                mcnfecha:   document.getElementById('edit-mcnfecha').value,
                mcncuenta:  document.getElementById('edit-mcncuenta').value,
                mcnzona:    document.getElementById('edit-mcnzona').value,           // ▼ incluido
                mcndestino: document.getElementById('edit-mcndestino').value,
                mcnccosto:  document.getElementById('edit-mcnccosto').value,         // ▼ incluido
                mcnvaldebi: parseFloat(document.getElementById('edit-mcnvaldebi').dataset.rawValue) || 0,
                mcnvalcred: parseFloat(document.getElementById('edit-mcnvalcred').dataset.rawValue) || 0,
                mcndetalle: document.getElementById('edit-mcndetalle').value,
                ctanombre:  document.getElementById('edit-ctanombre').value,
                vinnombre:  document.getElementById('edit-vinnombre').value,
            };

            try {
                const resp = await fetch(`/presupuesto/editar-registro/${registroEnEdicion.id}/`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCsrfToken(),
                    },
                    body: JSON.stringify(payload),
                });
                const data = await resp.json();
                if (!resp.ok || data.error) {
                    mostrarToast('Error al guardar: ' + (data.error || resp.statusText), 'error');
                    return;
                }
                mostrarToast('✅ Registro actualizado correctamente');
                cerrarModal('modalEditar');
                limpiarSeleccionInflacion();   
                await _cargarPaginaRegistros(contextoPaginacion.pagina);
                cargarDatos();
            } catch(e) {
                mostrarToast('Error de red al guardar', 'error');
            }
        }

        /* ══════════════════════════════════════════════════════════════════════
           ELIMINAR REGISTRO
        ══════════════════════════════════════════════════════════════════════ */
        function abrirEliminar(id, detalle) {
            registroAEliminar = { id, detalle };
            document.getElementById('eliminarDetalle').textContent =
                `Registro ID: ${id} — ${detalle}`;
            abrirModal('modalEliminar');
        }

        async function confirmarEliminar() {
            if (!registroAEliminar) return;

            try {
                const resp = await fetch(`/presupuesto/eliminar-registro/${registroAEliminar.id}/`, {
                    method: 'DELETE',
                    headers: { 'X-CSRFToken': getCsrfToken() },
                });
                const data = await resp.json();
                if (!resp.ok || data.error) {
                    mostrarToast('Error al eliminar: ' + (data.error || resp.statusText), 'error');
                    return;
                }
                mostrarToast('🗑️ Registro eliminado correctamente');
                cerrarModal('modalEliminar');
                limpiarSeleccionInflacion();   
                await _cargarPaginaRegistros(contextoPaginacion.pagina);
                cargarDatos();
            } catch(e) {
                mostrarToast('Error de red al eliminar', 'error');
            }
        }

        /* ══════════════════════════════════════════════════════════════════════
           VER REGISTROS DE CUENTA / VÍNCULO
        ══════════════════════════════════════════════════════════════════════ */
        async function verRegistrosNivel(nivel, ctanombre, vinnombre) {
            const titulo = nivel === 'cuenta'
                ? `📋 Registros — ${ctanombre}`
                : `📋 Registros — ${vinnombre}`;

            contextoPaginacion = { _nivel: nivel, ctanombre, vinnombre, pagina: 1 };
            document.getElementById('modalRegistrosTitulo').textContent = titulo;
            document.getElementById('modalRegistrosBody').innerHTML =
                `<div class="modal-loading"><div class="mini-spinner"></div><span>Cargando...</span></div>`;
            _limpiarFiltrosLocalesSinRender();
            abrirModal('modalRegistros');

            await _cargarPaginaRegistrosNivel(1);
        }

        async function _cargarPaginaRegistrosNivel(pagina) {
            const { _nivel, ctanombre, vinnombre } = contextoPaginacion;
            contextoPaginacion.pagina = pagina;

            const params = new URLSearchParams({ nivel: _nivel, ctanombre });
            if (_nivel === 'vinculo') params.set('vinnombre', vinnombre);

            if (filtrosActivos.cuenta.length)   params.set('mcncuenta',  filtrosActivos.cuenta.join(','));
            if (filtrosActivos.zona.length)     params.set('mcnzona',    filtrosActivos.zona.join(','));
            if (filtrosActivos.destino.length)  params.set('mcndestino', filtrosActivos.destino.join(','));
            if (filtrosActivos.costo.length)    params.set('mcnccosto',  filtrosActivos.costo.join(','));
            if (filtrosActivos.responsable.length) params.set('responsable', filtrosActivos.responsable.join(','));
            if (busquedaGeneral)                params.set('q', busquedaGeneral);

            try {
                const resp = await fetch(`/presupuesto/obtener-registros-nivel/?${params}`);
                const data = await resp.json();
                if (data.error) { mostrarToast('Error: ' + data.error, 'error'); return; }

                // ▼ Guardar en cache y poblar selects
                _registrosCargados  = data.registros;
                _registrosFiltrados = [..._registrosCargados];
                _poblarSelectsFiltros(_registrosCargados);
                _poblarSelectFecha(_registrosCargados);

                _renderizarRegistros(_registrosFiltrados, pagina);
            } catch(e) {
                mostrarToast('Error al cargar registros', 'error');
            }
        }

        /* ══════════════════════════════════════════════════════════════════════
           RENOMBRAR CUENTA / VÍNCULO
        ══════════════════════════════════════════════════════════════════════ */
        let _renombrarCtx = null;

        function abrirRenombrar(nivel, ctanombre, vinnombre) {
            _renombrarCtx = { nivel, ctanombre, vinnombre };

            const esCuenta = nivel === 'cuenta';
            document.getElementById('modalRenombrarTitulo').textContent =
                esCuenta ? '✏️ Renombrar Cuenta' : '✏️ Renombrar Vínculo';
            document.getElementById('renombrarLabelActual').textContent =
                esCuenta ? 'Nombre actual de la cuenta' : 'Nombre actual del vínculo';
            document.getElementById('renombrarLabelNuevo').textContent =
                esCuenta ? 'Nuevo nombre de la cuenta' : 'Nuevo nombre del vínculo';
            document.getElementById('renombrar-actual').value =
                esCuenta ? ctanombre : vinnombre;
            document.getElementById('renombrar-nuevo').value = '';

            abrirModal('modalRenombrar');
            setTimeout(() => document.getElementById('renombrar-nuevo').focus(), 150);
        }

        async function confirmarRenombrar() {
            if (!_renombrarCtx) return;
            const nuevo = document.getElementById('renombrar-nuevo').value.trim();
            if (!nuevo) { mostrarToast('Ingresa el nuevo nombre', 'error'); return; }

            const { nivel, ctanombre, vinnombre } = _renombrarCtx;
            const payload = {
                nivel,
                ctanombre_actual: ctanombre,
                ...(nivel === 'cuenta'
                    ? { ctanombre_nuevo: nuevo }
                    : { vinnombre_actual: vinnombre, vinnombre_nuevo: nuevo })
            };

            try {
                const resp = await fetch('/presupuesto/renombrar-nivel/', {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCsrfToken(),
                    },
                    body: JSON.stringify(payload),
                });
                const data = await resp.json();
                if (!resp.ok || data.error) {
                    mostrarToast('Error: ' + (data.error || resp.statusText), 'error');
                    return;
                }
                mostrarToast(`✅ ${data.actualizados} registros actualizados`);
                cerrarModal('modalRenombrar');
                limpiarSeleccionInflacion();   
                cargarDatos();
            } catch(e) {
                mostrarToast('Error de red al renombrar', 'error');
            }
        }

        /* ══════════════════════════════════════════════════════════════════════
           ELIMINAR NIVEL (cuenta completa o vínculo completo)
        ══════════════════════════════════════════════════════════════════════ */
        let _eliminarNivelCtx = null;

        function abrirEliminarNivel(nivel, ctanombre, vinnombre) {
            _eliminarNivelCtx = { nivel, ctanombre, vinnombre };

            const esCuenta = nivel === 'cuenta';
            const nombre   = esCuenta ? ctanombre : vinnombre;
            const tipo     = esCuenta ? 'la cuenta' : 'el vínculo';

            document.getElementById('modalEliminarNivelTitulo').textContent =
                esCuenta ? '🗑️ Eliminar Cuenta' : '🗑️ Eliminar Vínculo';
            document.getElementById('eliminarNivelMensaje').innerHTML =
                `¿Eliminar todos los registros de ${tipo} <strong>"${nombre}"</strong>?`;
            document.getElementById('eliminarNivelConteo').textContent =
                esCuenta
                    ? `Se eliminarán todos sus vínculos y detalles asociados.`
                    : `Se eliminarán todos los detalles de este vínculo dentro de "${ctanombre}".`;

            abrirModal('modalEliminarNivel');
        }

        async function confirmarEliminarNivel() {
            if (!_eliminarNivelCtx) return;

            const { nivel, ctanombre, vinnombre } = _eliminarNivelCtx;
            const params = new URLSearchParams({ nivel, ctanombre });
            if (nivel === 'vinculo') params.set('vinnombre', vinnombre);

            try {
                const resp = await fetch(`/presupuesto/eliminar-nivel/?${params}`, {
                    method: 'DELETE',
                    headers: { 'X-CSRFToken': getCsrfToken() },
                });
                const data = await resp.json();
                if (!resp.ok || data.error) {
                    mostrarToast('Error: ' + (data.error || resp.statusText), 'error');
                    return;
                }
                mostrarToast(`🗑️ ${data.eliminados} registros eliminados`);
                cerrarModal('modalEliminarNivel');
                limpiarSeleccionInflacion();   
                await _actualizarTodosFiltros();
                cargarDatos();
            } catch(e) {
                mostrarToast('Error de red al eliminar', 'error');
            }
        }

        /* ══════════════════════════════════════════════════════════════════════
        FILTROS DINÁMICOS EN CASCADA (tabla principal) — comportamiento Excel
        ══════════════════════════════════════════════════════════════════════ */
        const FILTRO_TIPOS = ['cuenta','zona','destino','costo','ctanombre','responsable'];
        const CAMPO_MAP    = { cuenta:'mcncuenta', zona:'mcnzona', destino:'mcndestino',
                            costo:'mcnccosto', ctanombre:'ctanombre', responsable:'responsable' };

        // Selección guardada antes de empezar a escribir en el buscador
        const _snapshotSeleccion = {};

        const _escAttr = s => String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;');
        const _escHtml = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

        function _paramsFiltrosActivos(excluir = null) {
            const p = new URLSearchParams();
            FILTRO_TIPOS.forEach(t => {
                if (excluir !== t && filtrosActivos[t].length) p.set(CAMPO_MAP[t], filtrosActivos[t].join(','));
            });
            if (busquedaGeneral) p.set('q', busquedaGeneral);
            return p;
        }

        async function _actualizarOpcionesFiltro(tipo) {
            const seleccionadosAntes = new Set(filtrosActivos[tipo]);
            const params = _paramsFiltrosActivos(tipo);
            params.set('campo', CAMPO_MAP[tipo]);

            try {
                const r = await fetch(`/presupuesto/obtener-valores-filtros/?${params}`);
                const d = await r.json();
                const valores = d.valores || [];
                valoresFiltros[tipo] = valores;
                renderizarOpcionesFiltro(tipo, valores, seleccionadosAntes);
                filtrosActivos[tipo] = filtrosActivos[tipo].filter(v => valores.includes(v));
                _actualizarTextoBoton(tipo);
                actualizarContador(tipo);
            } catch (e) {
                console.error(`Error actualizando filtro ${tipo}:`, e);
            }
        }

        // se mantiene el nombre por compatibilidad con llamadas existentes
        async function _actualizarOpcionesFiltroCtanombre() { await _actualizarOpcionesFiltro('ctanombre'); }

        async function _actualizarTodosFiltros() {
            await Promise.all(FILTRO_TIPOS.map(_actualizarOpcionesFiltro));
        }

        async function cargarValoresFiltros() { await _actualizarTodosFiltros(); }

        function _actualizarTextoBoton(tipo) {
            const total = valoresFiltros[tipo].length;
            const sel   = filtrosActivos[tipo].length;
            document.getElementById(`${tipo}-text`).textContent =
                (sel === 0 || sel === total) ? 'Todos' : `${sel} seleccionados`;
        }

        /** Sin filtro activo ⇒ todas las casillas marcadas (así "Aplicar" nunca vacía la tabla). */
        function renderizarOpcionesFiltro(tipo, valores, seleccionadosAntes = new Set()) {
            const container = document.getElementById(`options-${tipo}`);
            const marcarTodo = seleccionadosAntes.size === 0;
            container.innerHTML = '';
            valores.forEach(valor => {
                const label = document.createElement('label');
                label.className = 'filter-option';
                const checked = (marcarTodo || seleccionadosAntes.has(valor)) ? 'checked' : '';
                label.innerHTML =
                    `<input type="checkbox" value="${_escAttr(valor)}" ${checked}
                            onchange="actualizarContador('${tipo}')"><span>${_escHtml(valor)}</span>`;
                container.appendChild(label);
            });
            _resetBusqueda(tipo, false);
        }

        /* ── Buscador: marca los resultados, desmarca el resto ─────────────── */
        function filtrarOpciones(tipo) {
            const input = document.getElementById(`search-${tipo}`);
            const q = (input ? input.value : '').trim().toLowerCase();
            const opciones = [...document.querySelectorAll(`#options-${tipo} .filter-option`)];

            // Guardar selección original la primera vez que se escribe
            if (q && _snapshotSeleccion[tipo] === undefined) {
                _snapshotSeleccion[tipo] = opciones
                    .filter(op => op.querySelector('input').checked)
                    .map(op => op.querySelector('input').value);
            }

            if (!q) {
                opciones.forEach(op => op.style.display = '');
                if (_snapshotSeleccion[tipo] !== undefined) {
                    const prev = new Set(_snapshotSeleccion[tipo]);
                    opciones.forEach(op => {
                        const cb = op.querySelector('input');
                        cb.checked = prev.has(cb.value);
                    });
                    _snapshotSeleccion[tipo] = undefined;
                }
            } else {
                opciones.forEach(op => {
                    const cb = op.querySelector('input');
                    const match = String(cb.value).toLowerCase().includes(q);
                    op.style.display = match ? '' : 'none';
                    cb.checked = match;              // ← esto es lo que faltaba
                });
            }

            _actualizarTextoSelectAll(tipo, !!q);
            actualizarContador(tipo);
        }

        function _actualizarTextoSelectAll(tipo, buscando) {
            const span = document.getElementById(`selall-text-${tipo}`);
            if (span) span.textContent = buscando ? '(Seleccionar todos los resultados)' : '(Seleccionar todo)';
        }

        function _resetBusqueda(tipo, limpiarInput = true) {
            if (limpiarInput) {
                const input = document.getElementById(`search-${tipo}`);
                if (input) input.value = '';
                document.querySelectorAll(`#options-${tipo} .filter-option`).forEach(op => op.style.display = '');
            }
            _snapshotSeleccion[tipo] = undefined;
            _actualizarTextoSelectAll(tipo, false);
        }

        function seleccionarTodos(tipo, checked) {
            document.querySelectorAll(`#options-${tipo} .filter-option`).forEach(op => {
                if (op.style.display !== 'none') op.querySelector('input').checked = checked;
            });
            actualizarContador(tipo);
        }

        async function aplicarFiltro(tipo) {
            const cbs = [...document.querySelectorAll(`#options-${tipo} input[type="checkbox"]`)];
            const marcados = cbs.filter(cb => cb.checked).map(cb => cb.value);

            if (cbs.length && marcados.length === 0) {
                mostrarToast('Selecciona al menos un valor', 'error');
                return;                       // igual que Excel: no se acepta selección vacía
            }

            // Todo marcado = sin filtro
            filtrosActivos[tipo] = (marcados.length === cbs.length) ? [] : marcados;

            _resetBusqueda(tipo);
            _actualizarTextoBoton(tipo);
            document.getElementById(`filter-${tipo}`).classList.remove('show');
            await _actualizarTodosFiltros();
            cargarDatos(true);
        }

        async function limpiarFiltro(tipo) {
            filtrosActivos[tipo] = [];
            _resetBusqueda(tipo);
            document.querySelectorAll(`#options-${tipo} input[type="checkbox"]`).forEach(cb => cb.checked = true);
            document.getElementById(`${tipo}-text`).textContent = 'Todos';
            document.getElementById(`filter-${tipo}`).classList.remove('show');
            await _actualizarTodosFiltros();
            cargarDatos(true);
        }

        function toggleFilter(tipo) {
            FILTRO_TIPOS.forEach(t => {
                if (t !== tipo) document.getElementById(`filter-${t}`).classList.remove('show');
            });
            const panel = document.getElementById(`filter-${tipo}`);
            panel.classList.toggle('show');
            if (panel.classList.contains('show')) {
                setTimeout(() => document.getElementById(`search-${tipo}`)?.focus(), 60);
            }
        }

        function actualizarContador(tipo) {
            const checked = document.querySelectorAll(`#options-${tipo} input[type="checkbox"]:checked`).length;
            const total   = document.querySelectorAll(`#options-${tipo} input[type="checkbox"]`).length;
            const sa = document.querySelector(`#filter-${tipo} .select-all`);
            if (!sa) return;
            sa.checked = total > 0 && checked === total;
            sa.indeterminate = checked > 0 && checked < total;
        }

        /* Enter = Aplicar, Escape = cerrar; y se etiquetan los "(Seleccionar todo)" */
        function _initBuscadoresFiltros() {
            FILTRO_TIPOS.forEach(tipo => {
                const input = document.getElementById(`search-${tipo}`);
                if (input) {
                    input.addEventListener('input', () => filtrarOpciones(tipo));
                    input.addEventListener('keydown', e => {
                        if (e.key === 'Enter')  { e.preventDefault(); aplicarFiltro(tipo); }
                        if (e.key === 'Escape') { e.preventDefault(); document.getElementById(`filter-${tipo}`).classList.remove('show'); }
                    });
                }
                const sa = document.querySelector(`#filter-${tipo} .select-all`);
                const span = sa && sa.parentElement.querySelector('span');
                if (span && !span.id) span.id = `selall-text-${tipo}`;
            });
        }

        /* ══════════════════════════════════════════════════════════════════════
           CARGA DE DATOS
        ══════════════════════════════════════════════════════════════════════ */
        function construirURLConFiltros() {
            // URLSearchParams codifica los valores (nombres con "&", "#", tildes...).
            const p = new URLSearchParams({ group_by: 'ctanombre,vinnombre,mcndetalle,mcncuenta' });
            FILTRO_TIPOS.forEach(t => {
                const sel = filtrosActivos[t];
                if (sel.length && sel.length < valoresFiltros[t].length) p.set(CAMPO_MAP[t], sel.join(','));
            });
            if (busquedaGeneral) p.set('q', busquedaGeneral);
            return `/presupuesto/obtener-tabla-dinamica-flexible/?${p}`;
        }

        // Cada carga lleva un número: si llegan dos respuestas, solo se pinta la
        // más reciente (así una carga vieja no deja la tabla expandida tras filtrar).
        let _cargaActual = 0;

        /** colapsar = true: la tabla se muestra solo con las cuentas (se usa al filtrar). */
        function cargarDatos(colapsar = false) {
            const carga = ++_cargaActual;
            document.getElementById('loading').style.display = 'block';
            fetch(construirURLConFiltros())
                .then(r => r.json())
                .then(data => {
                    if (carga !== _cargaActual) return;
                    document.getElementById('loading').style.display = 'none';
                    if (data.error) { alert('Error: ' + data.error); return; }
                    datosGlobales = data.data;
                    procesarYMostrarDatos(datosGlobales, colapsar);
                    calcularEstadisticas(datosGlobales);
                })
                .catch(e => {
                    if (carga !== _cargaActual) return;
                    document.getElementById('loading').style.display = 'none';
                    alert('Error al cargar los datos: ' + e.message);
                });
        }

        /* ══════════════════════════════════════════════════════════════════════
           RENDERIZADO DE LA TABLA
        ══════════════════════════════════════════════════════════════════════ */
        function procesarYMostrarDatos(datos, colapsar = false) {
            const jerarquia = {};
            datos.forEach(row => {
                const cuenta  = row.ctanombre  || 'SIN CUENTA';
                const vinculo = row.vinnombre  || 'SIN VINCULO';
                const detalle = row.mcndetalle || 'SIN DETALLE';
                const mcncuenta = row.mcncuenta || '';

                if (!jerarquia[cuenta])
                    jerarquia[cuenta] = { totales: inicializarTotales(), vinculos: {}, mcncuenta };
                if (mcncuenta && !jerarquia[cuenta].mcncuentas)
                    jerarquia[cuenta].mcncuentas = new Set();
                if (mcncuenta) jerarquia[cuenta].mcncuentas.add(mcncuenta);

                if (!jerarquia[cuenta].vinculos[vinculo])
                    jerarquia[cuenta].vinculos[vinculo] = { totales: inicializarTotales(), detalles: {}, mcncuentas: new Set() };
                if (mcncuenta) jerarquia[cuenta].vinculos[vinculo].mcncuentas.add(mcncuenta);

                if (!jerarquia[cuenta].vinculos[vinculo].detalles[detalle])
                    jerarquia[cuenta].vinculos[vinculo].detalles[detalle] = {
                        ...inicializarTotales(),
                        mcncuenta
                    };

                MESES.forEach(mes => {
                    const v = row[mes] || 0;
                    jerarquia[cuenta].totales[mes] += v;
                    jerarquia[cuenta].vinculos[vinculo].totales[mes] += v;
                    jerarquia[cuenta].vinculos[vinculo].detalles[detalle][mes] += v;
                    jerarquia[cuenta].totales.total += v;
                    jerarquia[cuenta].vinculos[vinculo].totales.total += v;
                    jerarquia[cuenta].vinculos[vinculo].detalles[detalle].total += v;
                });
            });
            renderizarTabla(jerarquia);
            jerarquiaGlobal = jerarquia;
            if (colapsar) colapsarTodo();
        }

        function inicializarTotales() {
            const t = { total: 0 };
            MESES.forEach(m => t[m] = 0);
            return t;
        }

        function _capturarEstadoNiveles() {
            const estado = {};
            document.querySelectorAll('#tablaBody tr[class*="nivel-"]').forEach(tr => {
                const cls = [...tr.classList].find(c => c.startsWith('nivel-'));
                if (cls && !(cls in estado)) estado[cls] = tr.classList.contains('hidden');
            });
            return estado;
        }

        function _restaurarEstadoNiveles(estado) {
            Object.entries(estado).forEach(([cls, hidden]) => {
                document.querySelectorAll(`#tablaBody .${cls}`).forEach(tr => tr.classList.toggle('hidden', hidden));
            });
            document.querySelectorAll('#tablaBody .toggle-btn').forEach(btn => {
                const m = (btn.getAttribute('onclick') || '').match(/toggleNivel\('([^']+)'\)/);
                if (!m) return;
                const primera = document.querySelector(`#tablaBody .nivel-${m[1]}`);
                btn.textContent = (primera && primera.classList.contains('hidden')) ? '+' : '−';
            });
        }
    
        function renderizarTabla(jerarquia, preservarEstado = true) {
            const estadoPrevio = preservarEstado ? _capturarEstadoNiveles() : null;
            const tbody = document.getElementById('tablaBody');
            tbody.innerHTML = '';
            const totalesGenerales = inicializarTotales();
            let cuentaIndex = 0;

            Object.keys(jerarquia).sort().forEach(cuenta => {
                cuentaIndex++;
                const cuentaData = jerarquia[cuenta];
                const cuentaId = `cuenta-${cuentaIndex}`;
                MESES.forEach(m => totalesGenerales[m] += cuentaData.totales[m]);
                totalesGenerales.total += cuentaData.totales.total;

                const ctaEsc = cuenta.replace(/'/g, "\\'");

                const mcncuentaCuenta = cuentaData.mcncuentas
                    ? [...cuentaData.mcncuentas].sort().join(', ')
                    : '';
                const trCuenta = document.createElement('tr');
                trCuenta.className = 'row-cuenta';
                trCuenta.innerHTML = `
                    ${generarCeldaSeleccion({ nivel:'cuenta', cuenta, vinculo:'', detalle:'' })}
                    <td class="mcncuenta-cell">${mcncuentaCuenta}</td>
                    <td class="label-cell" title="${_escAttr(cuenta)}">
                        <span class="toggle-btn" onclick="toggleNivel('${cuentaId}')">−</span>
                        ${cuenta}
                    </td>
                    ${generarCeldasNumericas(cuentaData.totales, { nivel:'cuenta', cuenta, vinculo:'', detalle:'' })}
                    <td class="action-cell">
                        <button class="btn-nivel-view"   title="Ver registros"
                            onclick="verRegistrosNivel('cuenta','${ctaEsc}','')">⋯</button>
                        <button class="btn-nivel-edit"   title="Renombrar cuenta"
                            onclick="abrirRenombrar('cuenta','${ctaEsc}','')">✎</button>
                        <button class="btn-nivel-delete" title="Eliminar cuenta completa"
                            onclick="abrirEliminarNivel('cuenta','${ctaEsc}','')">🗑</button>
                    </td>`;
                tbody.appendChild(trCuenta);

                let vinculoIndex = 0;
                Object.keys(cuentaData.vinculos).sort().forEach(vinculo => {
                    vinculoIndex++;
                    const vinculoData = cuentaData.vinculos[vinculo];
                    const vinculoId = `${cuentaId}-vinculo-${vinculoIndex}`;
                    const vinEsc = vinculo.replace(/'/g, "\\'");

                    const mcncuentaVinculo = vinculoData.mcncuentas
                        ? [...vinculoData.mcncuentas].sort().join(', ')
                        : '';
                    const trVinculo = document.createElement('tr');
                    trVinculo.className = `row-vinculo nivel-${cuentaId}`;
                    trVinculo.innerHTML = `
                        ${generarCeldaSeleccion({ nivel:'vinculo', cuenta, vinculo, detalle:'' })}
                        <td class="mcncuenta-cell">${mcncuentaVinculo}</td>
                        <td class="label-cell" title="${_escAttr(vinculo)}">
                            <span class="toggle-btn" onclick="toggleNivel('${vinculoId}')">−</span>
                            ${vinculo}
                        </td>
                        ${generarCeldasNumericas(vinculoData.totales, { nivel:'vinculo', cuenta, vinculo, detalle:'' })}
                        <td class="action-cell">
                            <button class="btn-nivel-view"   title="Ver registros"
                                onclick="verRegistrosNivel('vinculo','${ctaEsc}','${vinEsc}')">⋯</button>
                            <button class="btn-nivel-edit"   title="Renombrar vínculo"
                                onclick="abrirRenombrar('vinculo','${ctaEsc}','${vinEsc}')">✎</button>
                            <button class="btn-nivel-delete" title="Eliminar vínculo completo"
                                onclick="abrirEliminarNivel('vinculo','${ctaEsc}','${vinEsc}')">🗑</button>
                        </td>`;
                    tbody.appendChild(trVinculo);

                    Object.keys(vinculoData.detalles).sort().forEach(detalle => {
                        const detalleData = vinculoData.detalles[detalle];
                        const detEsc      = detalle.replace(/'/g, "\\'");
                        const mcncuenta = detalleData.mcncuenta || '';

                        const trDetalle = document.createElement('tr');
                        trDetalle.className = `row-detalle nivel-${vinculoId}`;
                        trDetalle.innerHTML = `
                            ${generarCeldaSeleccion({ nivel:'detalle', cuenta, vinculo, detalle })}
                            <td class="mcncuenta-cell">${mcncuenta}</td>
                            <td class="label-cell" title="${_escAttr(detalle)}">${detalle}</td>
                            ${generarCeldasNumericas(detalleData, { nivel:'detalle', cuenta, vinculo, detalle })}
                            <td class="action-cell">
                                <button class="btn-row-view" title="Ver y gestionar registros"
                                    onclick="verRegistrosDetalle('${ctaEsc}','${vinEsc}','${detEsc}')">⋯</button>
                            </td>`;
                        tbody.appendChild(trDetalle);
                    });
                });
            });

            const trTotal = document.createElement('tr');
            trTotal.className = 'row-total-general';
            trTotal.innerHTML = `
                <td></td>
                <td class="mcncuenta-cell"></td>
                <td class="label-cell">Total general</td>
                ${generarCeldasNumericas(totalesGenerales)}
                <td></td>`;
            tbody.appendChild(trTotal);
            if (estadoPrevio && Object.keys(estadoPrevio).length) _restaurarEstadoNiveles(estadoPrevio);
            _inflRefrescarUI();   // ← reaplica el resaltado tras cada re-render
        }

        function generarCeldasNumericas(totales, nivelInfo) {
            let html = '';
            MESES.forEach((mes, idx) => {
                const v = totales[mes];
                const c = v > 0 ? 'positive' : v < 0 ? 'negative' : '';
                if (nivelInfo) {
                    const di = encodeURIComponent(JSON.stringify(nivelInfo));
                    html += `<td class="number-cell ${c} editable"
                        data-mes="${mes}"
                        data-valor="${v}"
                        data-nivel-info="${di}"
                        ondblclick="iniciarEdicionCelda(this)"
                    >${formatearNumero(v)}</td>`;
                } else {
                    html += `<td class="number-cell ${c}">${formatearNumero(v)}</td>`;
                }
            });
            const t = totales.total;
            const ct = t > 0 ? 'positive' : t < 0 ? 'negative' : '';
            html += `<td class="number-cell total-column ${ct}">${formatearNumero(t)}</td>`;
            return html;
        }

        function toggleNivel(nivelId) {
            const elementos = document.querySelectorAll(`.nivel-${nivelId}`);
            const btn = event.target;
            elementos.forEach(el => {
                if (el.classList.contains('hidden')) { el.classList.remove('hidden'); btn.textContent = '−'; }
                else { el.classList.add('hidden'); btn.textContent = '+'; }
            });
        }

        function expandirTodo() {
            document.querySelectorAll('tr[class*="nivel-"]').forEach(el => el.classList.remove('hidden'));
            document.querySelectorAll('.toggle-btn').forEach(btn => btn.textContent = '−');
        }

        function colapsarTodo() {
            document.querySelectorAll('tr[class*="nivel-"]').forEach(el => el.classList.add('hidden'));
            document.querySelectorAll('.toggle-btn').forEach(btn => btn.textContent = '+');
        }

        function calcularEstadisticas(datos) {
            const cuentasUnicas = new Set(datos.map(d => d.ctanombre)).size;
            const totalAnual = datos.reduce((s,r) => s + (r.total||0), 0);
            document.getElementById('totalCuentas').textContent = cuentasUnicas;
            document.getElementById('totalAnual').textContent = '$' + formatearNumero(totalAnual);
            document.getElementById('promedioMensual').textContent = '$' + formatearNumero(totalAnual/12);
        }

        function exportarExcel() {
            if (datosGlobales.length === 0) { alert('Primero debe cargar los datos'); return; }
            const rows = [];
            const tabla = document.getElementById('tablaDinamica');
            const headers = [];
            tabla.querySelectorAll('thead th').forEach((th, i) => {
                if (i === 0) return;              // ← saltar columna de selección
                headers.push(th.textContent);
            });
            rows.push(headers);
            tabla.querySelectorAll('tbody tr:not(.hidden)').forEach(tr => {
                const row = [];
                tr.querySelectorAll('td').forEach((td, i) => {
                    if (i === 0) return;          // ← saltar columna de selección
                    row.push(td.textContent.trim().replace(/[−+]/,''));
                });
                rows.push(row);
            });
            const csv = rows.map(r => r.join(';')).join('\n');
            const blob = new Blob(['\ufeff'+csv], { type:'text/csv;charset=utf-8;' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = `tabla_dinamica_${new Date().toISOString().split('T')[0]}.csv`;
            a.click();
        }

        /* ══════════════════════════════════════════════════════════════════════
           REFERENCIA GLOBAL A LA JERARQUÍA
        ══════════════════════════════════════════════════════════════════════ */
        let jerarquiaGlobal = {};

        /* ══════════════════════════════════════════════════════════════════════
           EDICIÓN INLINE — DOBLE CLIC EN CELDA DE MES
        ══════════════════════════════════════════════════════════════════════ */
        let _celdaActiva = null;

        function iniciarEdicionCelda(td) {
            if (_celdaActiva && _celdaActiva !== td) cancelarEdicionCelda();

            const valorActual = parseFloat(td.dataset.valor) || 0;
            _celdaActiva = td;
            td.classList.add('editing');

            const input = document.createElement('input');
            input.type  = 'text';
            input.className = 'cell-input';
            input.value = valorActual === 0 ? '' : String(valorActual);
            td.textContent = '';
            td.appendChild(input);
            input.focus();
            input.select();

            input.addEventListener('keydown', e => {
                if (e.key === 'Enter')  { e.preventDefault(); procesarEdicionCelda(td, input); }
                if (e.key === 'Escape') { e.preventDefault(); cancelarEdicionCelda(); }
            });
            input.addEventListener('blur', () => {
                setTimeout(() => { if (_celdaActiva === td) cancelarEdicionCelda(); }, 120);
            });
        }

        function cancelarEdicionCelda() {
            if (!_celdaActiva) return;
            const td = _celdaActiva;
            _celdaActiva = null;
            td.classList.remove('editing');
            const v = parseFloat(td.dataset.valor) || 0;
            td.textContent = formatearNumero(v);
            const c = v > 0 ? 'positive' : v < 0 ? 'negative' : '';
            td.className = `number-cell ${c} editable`;
        }

        function procesarEdicionCelda(td, input) {
            const rawText  = input.value.replace(/[^\d.,-]/g, '').replace(',', '.');
            const nuevoVal = parseFloat(rawText);
            if (isNaN(nuevoVal)) { cancelarEdicionCelda(); return; }

            const mes       = td.dataset.mes;
            const nivelInfo = JSON.parse(decodeURIComponent(td.dataset.nivelInfo));
            const valAnterior = parseFloat(td.dataset.valor) || 0;

            if (nuevoVal === valAnterior) { cancelarEdicionCelda(); return; }

            const distribucion = calcularDistribucion(nivelInfo, mes, nuevoVal);
            if (!distribucion) { cancelarEdicionCelda(); return; }

            cancelarEdicionCelda();
            mostrarModalDistribucion(nivelInfo, mes, valAnterior, nuevoVal, distribucion);
        }

        /* ══════════════════════════════════════════════════════════════════════
           CÁLCULO DE DISTRIBUCIÓN PROPORCIONAL
        ══════════════════════════════════════════════════════════════════════ */
        function calcularDistribucion(nivelInfo, mes, nuevoTotal) {
            const { nivel, cuenta, vinculo, detalle } = nivelInfo;
            const cuentaData = jerarquiaGlobal[cuenta];
            if (!cuentaData) return null;

            let detallesList = [];

            if (nivel === 'cuenta') {
                Object.keys(cuentaData.vinculos).forEach(vin => {
                    Object.keys(cuentaData.vinculos[vin].detalles).forEach(det => {
                        detallesList.push({
                            cuenta, vinculo: vin, detalle: det,
                            valorAnterior: cuentaData.vinculos[vin].detalles[det][mes] || 0
                        });
                    });
                });
            } else if (nivel === 'vinculo') {
                const vinData = cuentaData.vinculos[vinculo];
                if (!vinData) return null;
                Object.keys(vinData.detalles).forEach(det => {
                    detallesList.push({
                        cuenta, vinculo, detalle: det,
                        valorAnterior: vinData.detalles[det][mes] || 0
                    });
                });
            } else {
                detallesList.push({ cuenta, vinculo, detalle, valorAnterior: cuentaData.vinculos[vinculo]?.detalles[detalle]?.[mes] || 0 });
            }

            const totalAnterior = detallesList.reduce((s, d) => s + d.valorAnterior, 0);

            return detallesList.map(d => {
                let proporcion, valorNuevo;
                if (totalAnterior === 0) {
                    proporcion = detallesList.length > 0 ? 1 / detallesList.length : 0;
                    valorNuevo = Math.round(nuevoTotal * proporcion);
                } else {
                    proporcion = d.valorAnterior / totalAnterior;
                    valorNuevo = Math.round(nuevoTotal * proporcion);
                }
                return { ...d, proporcion, valorNuevo };
            });
        }

        /* ══════════════════ SELECCIÓN E INFLACIÓN MASIVA ══════════════════ */
        const _inflSeleccion = new Map();   // clave → nivelInfo (sobrevive al re-render)

        function _claveNivel(ni) {
            return `${ni.nivel}|${ni.cuenta}|${ni.vinculo || ''}|${ni.detalle || ''}`;
        }

        function generarCeldaSeleccion(nivelInfo) {
            const di    = encodeURIComponent(JSON.stringify(nivelInfo));
            const clave = _claveNivel(nivelInfo);
            const chk   = _inflSeleccion.has(clave) ? 'checked' : '';
            return `<td class="sel-cell">
                <input type="checkbox" ${chk} data-nivel-info="${di}"
                    onchange="_inflToggleFila(this)"
                    title="Seleccionar para aplicar inflación">
            </td>`;
        }

        function _inflToggleFila(cb) {
            const ni = JSON.parse(decodeURIComponent(cb.dataset.nivelInfo));
            const k  = _claveNivel(ni);
            cb.checked ? _inflSeleccion.set(k, ni) : _inflSeleccion.delete(k);
            _inflRefrescarUI();
        }

        function _inflToggleTodas(checked) {
            document.querySelectorAll('#tablaBody .sel-cell input').forEach(cb => {
                if (cb.closest('tr').classList.contains('hidden')) return;
                cb.checked = checked;
                const ni = JSON.parse(decodeURIComponent(cb.dataset.nivelInfo));
                checked ? _inflSeleccion.set(_claveNivel(ni), ni) : _inflSeleccion.delete(_claveNivel(ni));
            });
            _inflRefrescarUI();
        }

        function limpiarSeleccionInflacion() {
            _inflSeleccion.clear();
            document.querySelectorAll('#tablaBody .sel-cell input').forEach(cb => cb.checked = false);
            const t = document.getElementById('chkTodasFilas');
            t.checked = false; t.indeterminate = false;
            _inflRefrescarUI();
        }

        /**
        * Si una cuenta está seleccionada, sus vínculos y detalles quedan "cubiertos":
        * enviarlos duplicaría la intención. Devuelve solo los nodos raíz efectivos.
        */
        function _inflObjetivosEfectivos() {
            const sel = [..._inflSeleccion.values()];
            const cuentas  = new Set(sel.filter(n => n.nivel === 'cuenta').map(n => n.cuenta));
            const vinculos = new Set(sel.filter(n => n.nivel === 'vinculo').map(n => `${n.cuenta}|${n.vinculo}`));

            return sel.filter(n => {
                if (n.nivel === 'cuenta')  return true;
                if (cuentas.has(n.cuenta)) return false;
                if (n.nivel === 'vinculo') return true;
                return !vinculos.has(`${n.cuenta}|${n.vinculo}`);
            });
        }

        function _inflRefrescarUI() {
            const efectivos = _inflObjetivosEfectivos();
            const claves    = new Set(efectivos.map(_claveNivel));

            document.querySelectorAll('#tablaBody .sel-cell input').forEach(cb => {
                const tr = cb.closest('tr');
                const k  = _claveNivel(JSON.parse(decodeURIComponent(cb.dataset.nivelInfo)));
                const marcada = _inflSeleccion.has(k);
                tr.classList.toggle('fila-seleccionada', marcada && claves.has(k));
                tr.classList.toggle('fila-cubierta',     marcada && !claves.has(k));
            });

            const n     = efectivos.length;
            const total = _inflSeleccion.size;
            const txt   = document.getElementById('inflSeleccionTexto');
            if (total === 0) txt.textContent = 'Ninguna fila seleccionada';
            else if (n === total) txt.textContent = `${n} fila${n>1?'s':''} seleccionada${n>1?'s':''}`;
            else txt.textContent = `${n} fila${n>1?'s':''} efectiva${n>1?'s':''} (${total-n} ya incluida${total-n>1?'s':''})`;

            document.getElementById('btnAplicarInfl').disabled = n === 0;

            const cbs  = [...document.querySelectorAll('#tablaBody .sel-cell input')];
            const marc = cbs.filter(c => c.checked).length;
            const t = document.getElementById('chkTodasFilas');
            t.checked = cbs.length > 0 && marc === cbs.length;
            t.indeterminate = marc > 0 && marc < cbs.length;
        }

        function _inflSetPct(v) { document.getElementById('inflPorcentaje').value = v; }
        function _inflBarKeydown(e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                if (!document.getElementById('btnAplicarInfl').disabled) abrirModalInflacion();
            }
        }

        function _obtenerTotalesNivel(ni) {
            const c = jerarquiaGlobal[ni.cuenta];
            if (!c) return null;
            if (ni.nivel === 'cuenta') return c.totales;
            const v = c.vinculos[ni.vinculo];
            if (!v) return null;
            if (ni.nivel === 'vinculo') return v.totales;
            return v.detalles[ni.detalle] || null;
        }

        let _inflacionPendiente = null;

        function abrirModalInflacion() {
            const pct = parseFloat(String(document.getElementById('inflPorcentaje').value).replace('%','').replace(',','.'));
            if (isNaN(pct) || pct === 0) { mostrarToast('Ingresa un porcentaje válido (ej: 5 o -3.5)','error'); return; }
            if (pct < -100)              { mostrarToast('El porcentaje no puede ser menor a -100%','error'); return; }

            const objetivos = _inflObjetivosEfectivos();
            if (!objetivos.length) { mostrarToast('Selecciona al menos una fila','error'); return; }

            _inflacionPendiente = { pct, objetivos };

            const factor = 1 + pct / 100;
            const fmt    = n => formatearNumero(n);

            // Totales por mes sumando los nodos efectivos (sin solapamiento)
            const porMes = {};
            MESES.forEach(m => porMes[m] = 0);
            objetivos.forEach(ni => {
                const t = _obtenerTotalesNivel(ni);
                if (t) MESES.forEach(m => porMes[m] += (t[m] || 0));
            });

            let filasMes = '', tAnt = 0, tNue = 0;
            MESES.forEach(m => {
                const ant = porMes[m], nue = Math.round(ant * factor), dif = nue - ant;
                tAnt += ant; tNue += nue;
                filasMes += `<tr>
                    <td><label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
                        <input type="checkbox" class="infl-mes-cb" checked
                            data-mes="${m}" data-ant="${ant}" data-nue="${nue}"
                            onchange="_inflRecalc()" style="accent-color:#f59e0b;">
                        ${m.charAt(0).toUpperCase() + m.slice(1)}
                    </label></td>
                    <td class="num col-ant">${fmt(ant)}</td>
                    <td class="num col-nuevo">${fmt(nue)}</td>
                    <td class="num ${dif >= 0 ? 'col-dif-pos' : 'col-dif-neg'}">${dif >= 0 ? '+' : ''}${fmt(dif)}</td>
                </tr>`;
            });

            const filasSel = objetivos.map(ni => {
                const t   = _obtenerTotalesNivel(ni) || { total: 0 };
                const nom = ni.nivel === 'cuenta' ? ni.cuenta : ni.nivel === 'vinculo' ? ni.vinculo : ni.detalle;
                return `<tr>
                    <td><span class="nivel-badge ${ni.nivel}">${ni.nivel}</span>${nom}</td>
                    <td>${ni.nivel === 'cuenta' ? '—' : ni.cuenta}</td>
                    <td class="num col-ant">${fmt(t.total || 0)}</td>
                    <td class="num col-nuevo">${fmt(Math.round((t.total || 0) * factor))}</td>
                </tr>`;
            }).join('');

            const cubiertas = _inflSeleccion.size - objetivos.length;

            document.getElementById('modalInflacionBody').innerHTML = `
            <div class="dist-summary">
                <div class="ds-item"><span class="ds-label">Inflación</span>
                    <span class="ds-value new">${pct > 0 ? '+' : ''}${pct}%</span></div>
                <div class="ds-item"><span class="ds-label">Filas a afectar</span>
                    <span class="ds-value">${objetivos.length}</span></div>
                <div class="ds-item"><span class="ds-label">Total actual</span>
                    <span class="ds-value" id="inflTotAnt">${fmt(tAnt)}</span></div>
                <div class="ds-item"><span class="ds-label">Total nuevo</span>
                    <span class="ds-value new" id="inflTotNue">${fmt(tNue)}</span></div>
                <div class="ds-item"><span class="ds-label">Diferencia</span>
                    <span class="ds-value" id="inflTotDif">${fmt(tNue - tAnt)}</span></div>
            </div>

            ${cubiertas > 0 ? `<p style="font-size:.8rem;color:#b45309;background:#fffbeb;
                border:1px solid #fde68a;border-radius:7px;padding:9px 12px;margin:0 0 12px;">
                ℹ️ ${cubiertas} fila${cubiertas>1?'s':''} seleccionada${cubiertas>1?'s':''} ya
                está${cubiertas>1?'n':''} contenida${cubiertas>1?'s':''} dentro de un nivel superior;
                la inflación se aplica una sola vez sobre cada registro.</p>` : ''}

            <div style="max-height:180px;overflow-y:auto;margin-bottom:14px;">
                <table class="dist-table">
                    <thead><tr><th>Fila seleccionada</th><th>Cuenta</th>
                        <th class="num">Total actual</th><th class="num">Total nuevo</th></tr></thead>
                    <tbody>${filasSel}</tbody>
                </table>
            </div>

            <div style="max-height:260px;overflow-y:auto;">
                <table class="dist-table">
                    <thead><tr><th>Mes (desmarca para excluir)</th><th class="num">Valor actual</th>
                        <th class="num">Con inflación</th><th class="num">Diferencia</th></tr></thead>
                    <tbody>${filasMes}</tbody>
                </table>
            </div>

            <p style="font-size:.78rem;color:#9ca3af;margin-top:10px;">
                ⚠️ El porcentaje se aplica al saldo de <strong>cada registro base</strong>, por eso los totales de
                detalle, vínculo y cuenta se recalculan de forma consistente. Redondeos de ±1 son posibles.
            </p>`;

            abrirModal('modalInflacion');
        }

        function _inflRecalc() {
            let a = 0, n = 0;
            document.querySelectorAll('#modalInflacionBody .infl-mes-cb').forEach(cb => {
                if (cb.checked) { a += +cb.dataset.ant; n += +cb.dataset.nue; }
            });
            document.getElementById('inflTotAnt').textContent = formatearNumero(a);
            document.getElementById('inflTotNue').textContent = formatearNumero(n);
            document.getElementById('inflTotDif').textContent = formatearNumero(n - a);
        }

        async function confirmarInflacion() {
            if (!_inflacionPendiente) return;
            const { pct, objetivos } = _inflacionPendiente;

            const meses = [...document.querySelectorAll('#modalInflacionBody .infl-mes-cb:checked')]
                            .map(cb => MESES_NUM[cb.dataset.mes]);
            if (!meses.length) { mostrarToast('Selecciona al menos un mes','error'); return; }

            const btn = document.querySelector('#modalInflacion .btn-save');
            btn.disabled = true;
            document.getElementById('modalInflacionBody').insertAdjacentHTML('beforeend',
                `<div class="modal-loading" id="inflSaving">
                    <div class="mini-spinner"></div><span>Aplicando inflación...</span></div>`);

            try {
                const resp = await fetch('/presupuesto/aplicar-inflacion/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                    body: JSON.stringify({
                        porcentaje: pct,
                        meses,
                        objetivos: objetivos.map(ni => ({
                            nivel:      ni.nivel,
                            ctanombre:  ni.cuenta,
                            vinnombre:  ni.vinculo || '',
                            mcndetalle: ni.detalle || '',
                        })),
                        filtros: _filtrosParaBackend(),
                    }),
                });
                const data = await resp.json();
                if (!resp.ok || data.error) {
                    mostrarToast('Error: ' + (data.error || resp.statusText), 'error');
                } else {
                    mostrarToast(`📈 ${pct > 0 ? '+' : ''}${pct}% aplicado a ${data.actualizados} registros de ${data.objetivos} fila(s)`);
                    cerrarModal('modalInflacion');
                    limpiarSeleccionInflacion();
                    cargarDatos();
                }
            } catch (e) {
                mostrarToast('Error de red al aplicar inflación', 'error');
            } finally {
                document.getElementById('inflSaving')?.remove();
                btn.disabled = false;
                _inflacionPendiente = null;
            }
        }
        /* ══════════════════════════════════════════════════════════════════════
           MODAL DE DISTRIBUCIÓN
        ══════════════════════════════════════════════════════════════════════ */
        let _distribucionPendiente = null;

        function mostrarModalDistribucion(nivelInfo, mes, valAnterior, nuevoTotal, items) {
            _distribucionPendiente = { nivelInfo, mes, nuevoTotal, items };

            const mesLabel = mes.charAt(0).toUpperCase() + mes.slice(1);
            const fmt = n => formatearNumero(n);

            let body = `
            <div class="dist-summary">
                <div class="ds-item">
                    <span class="ds-label">Nivel editado</span>
                    <span class="ds-value">
                        <span class="nivel-badge ${nivelInfo.nivel}">${nivelInfo.nivel}</span>
                        ${nivelInfo.nivel === 'cuenta' ? nivelInfo.cuenta
                          : nivelInfo.nivel === 'vinculo' ? nivelInfo.vinculo
                          : nivelInfo.detalle}
                    </span>
                </div>
                <div class="ds-item">
                    <span class="ds-label">Mes</span>
                    <span class="ds-value">${mesLabel}</span>
                </div>
                <div class="ds-item">
                    <span class="ds-label">Valor anterior</span>
                    <span class="ds-value">${fmt(valAnterior)}</span>
                </div>
                <div class="ds-item">
                    <span class="ds-label">Valor nuevo</span>
                    <span class="ds-value new">${fmt(nuevoTotal)}</span>
                </div>
                <div class="ds-item">
                    <span class="ds-label">Registros a afectar</span>
                    <span class="ds-value">${items.length}</span>
                </div>
            </div>
            <div style="overflow-x:auto;max-height:340px;overflow-y:auto;">
            <table class="dist-table">
                <thead>
                    <tr>
                        <th>Cuenta</th><th>Vínculo</th><th>Detalle</th>
                        <th class="num">Valor anterior</th>
                        <th class="num">Proporción</th>
                        <th class="num">Valor nuevo</th>
                    </tr>
                </thead>
                <tbody>`;

            items.forEach(it => {
                body += `<tr>
                    <td>${it.cuenta}</td><td>${it.vinculo}</td><td>${it.detalle}</td>
                    <td class="num col-ant">${fmt(it.valorAnterior)}</td>
                    <td class="num col-prop">${(it.proporcion * 100).toFixed(1)}%</td>
                    <td class="num col-nuevo">${fmt(it.valorNuevo)}</td>
                </tr>`;
            });

            body += `</tbody></table></div>
            <p style="font-size:.78rem;color:#9ca3af;margin-top:10px;">
                ⚠️ Esta operación actualizará los valores de <strong>débito y crédito</strong> de los registros
                en la base de datos de forma proporcional. Los redondeos pueden generar diferencias de ±1 en el total.
            </p>`;

            document.getElementById('modalDistribucionBody').innerHTML = body;
            abrirModal('modalDistribucion');
        }

        /* ══════════════════════════════════════════════════════════════════════
           CONFIRMAR Y GUARDAR DISTRIBUCIÓN
        ══════════════════════════════════════════════════════════════════════ */
        const MESES_NUM = { enero:1, febrero:2, marzo:3, abril:4, mayo:5, junio:6,
                    julio:7, agosto:8, septiembre:9, octubre:10, noviembre:11, diciembre:12 };

        function _filtrosParaBackend() {
            const f = {};
            if (filtrosActivos.cuenta.length  && filtrosActivos.cuenta.length  < valoresFiltros.cuenta.length)  f.mcncuenta  = filtrosActivos.cuenta;
            if (filtrosActivos.zona.length    && filtrosActivos.zona.length    < valoresFiltros.zona.length)    f.mcnzona    = filtrosActivos.zona;
            if (filtrosActivos.destino.length && filtrosActivos.destino.length < valoresFiltros.destino.length) f.mcndestino = filtrosActivos.destino;
            if (filtrosActivos.costo.length   && filtrosActivos.costo.length   < valoresFiltros.costo.length)   f.mcnccosto  = filtrosActivos.costo;
            if (filtrosActivos.responsable.length && filtrosActivos.responsable.length < valoresFiltros.responsable.length) f.responsable = filtrosActivos.responsable;
            if (busquedaGeneral) f.q = busquedaGeneral;
            return f;
        }

        async function confirmarDistribucion() {
            if (!_distribucionPendiente) return;
            const { nivelInfo, mes, nuevoTotal } = _distribucionPendiente;

            const btnSave = document.querySelector('#modalDistribucion .btn-save');
            document.getElementById('modalDistribucionBody').insertAdjacentHTML('beforeend',
                `<div class="modal-loading" id="savingOverlay">
                    <div class="mini-spinner"></div><span>Guardando cambios en la base de datos...</span>
                </div>`);
            btnSave.disabled = true;

            try {
                const resp = await fetch('/presupuesto/redistribuir-mes/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                    body: JSON.stringify({
                        nivel:       nivelInfo.nivel,
                        ctanombre:   nivelInfo.cuenta,
                        vinnombre:   nivelInfo.vinculo || '',
                        mcndetalle:  nivelInfo.detalle || '',
                        mes:         MESES_NUM[mes],
                        nuevo_total: nuevoTotal,
                        filtros:     _filtrosParaBackend(),
                    }),
                });
                const data = await resp.json();

                if (!resp.ok || data.error) {
                    mostrarToast('Error: ' + (data.error || resp.statusText), 'error');
                } else {
                    mostrarToast(`✅ Redistribución aplicada sobre ${data.actualizados} registros`);
                    cerrarModal('modalDistribucion');
                    limpiarSeleccionInflacion();   
                    cargarDatos();   // recarga desde el back: front y back siempre coinciden
                }
            } catch (e) {
                mostrarToast('Error de red al guardar', 'error');
            } finally {
                document.getElementById('savingOverlay')?.remove();
                btnSave.disabled = false;
                _distribucionPendiente = null;
            }
        }

        /* Cerrar filtros al click fuera */
        document.addEventListener('click', e => {
            if (!e.target.closest('.filter-dropdown'))
                document.querySelectorAll('.filter-panel').forEach(p => p.classList.remove('show'));
        });

        /* ══════════════════════════════════════════════════════════════════════
           BÚSQUEDA GENERAL — se filtra en el servidor (parámetro "q"), así los
           totales, los registros y las ediciones usan los mismos datos.
        ══════════════════════════════════════════════════════════════════════ */
        let _busquedaTimer = null;

        async function aplicarBusquedaGeneral(texto) {
            const q = String(texto || '').trim();
            document.getElementById('busquedaGeneralLimpiar').hidden = !q;
            if (q === busquedaGeneral) return;
            busquedaGeneral = q;
            limpiarSeleccionInflacion();          // la selección era sobre otras filas
            await _actualizarTodosFiltros();      // las listas de filtros se ajustan a la búsqueda
            cargarDatos(true);                    // al filtrar, la tabla inicia colapsada
        }

        function _initBusquedaGeneral() {
            const input = document.getElementById('busquedaGeneral');
            const limpiar = document.getElementById('busquedaGeneralLimpiar');
            input.addEventListener('input', () => {
                clearTimeout(_busquedaTimer);
                _busquedaTimer = setTimeout(() => aplicarBusquedaGeneral(input.value), 400);
            });
            input.addEventListener('keydown', e => {
                if (e.key === 'Enter')  { clearTimeout(_busquedaTimer); aplicarBusquedaGeneral(input.value); }
                if (e.key === 'Escape') { input.value = ''; clearTimeout(_busquedaTimer); aplicarBusquedaGeneral(''); }
            });
            limpiar.addEventListener('click', () => {
                input.value = '';
                clearTimeout(_busquedaTimer);
                aplicarBusquedaGeneral('');
                input.focus();
            });
        }

        /* ══════════════════════════════════════════════════════════════════════
           COLUMNAS REDIMENSIONABLES — arrastra el borde derecho del encabezado.
           Doble clic en el borde: ajusta la columna a su contenido.
           Los anchos se recuerdan en este navegador.
        ══════════════════════════════════════════════════════════════════════ */
        const ANCHOS_KEY = 'tablaDinamica.anchosColumnas';
        const ANCHO_MIN = 40;

        function _cols() { return [...document.querySelectorAll('#tablaDinamica colgroup col')]; }

        function _guardarAnchos() {
            try { localStorage.setItem(ANCHOS_KEY, JSON.stringify(_cols().map(c => parseInt(c.style.width, 10) || 0))); }
            catch (e) { /* sin almacenamiento: los anchos solo duran esta visita */ }
        }

        function _leerAnchos() {
            try {
                const a = JSON.parse(localStorage.getItem(ANCHOS_KEY) || 'null');
                return Array.isArray(a) && a.length === _cols().length && a.every(n => n > 0) ? a : null;
            } catch (e) { return null; }
        }

        /** Pasa la tabla a anchos fijos (los que tiene ahora en pantalla, o los dados). */
        function _fijarAnchos(anchos) {
            const tabla = document.getElementById('tablaDinamica');
            const ths = [...tabla.querySelectorAll('thead th')];
            const medidas = anchos || ths.map(th => th.getBoundingClientRect().width);
            // Acciones: nunca más angosta que sus botones
            const ultima = ths.length - 1;
            medidas[ultima] = Math.max(medidas[ultima], _anchoContenido(ultima));
            // la columna de selección conserva su ancho; las demás tienen un mínimo
            _cols().forEach((col, i) => col.style.width = Math.max(i === 0 ? 1 : ANCHO_MIN, Math.round(medidas[i])) + 'px');
            tabla.classList.add('redimensionada');
            _ajustarAnchoTabla();
        }

        function _ajustarAnchoTabla() {
            const total = _cols().reduce((s, c) => s + (parseInt(c.style.width, 10) || 0), 0);
            document.getElementById('tablaDinamica').style.width = total + 'px';
        }

        function restablecerColumnas() {
            const tabla = document.getElementById('tablaDinamica');
            tabla.classList.remove('redimensionada');
            tabla.style.width = '';
            _cols().forEach(c => c.style.width = '');
            try { localStorage.removeItem(ANCHOS_KEY); } catch (e) {}
        }

        /** Ancho que necesita el contenido de la columna i (encabezado y filas visibles). */
        function _anchoContenido(i) {
            const tabla = document.getElementById('tablaDinamica');
            let max = ANCHO_MIN;
            const medir = el => {
                // se mide el contenido sin el recorte de la columna
                const r = document.createRange(); r.selectNodeContents(el);
                const estilo = getComputedStyle(el);
                const relleno = parseFloat(estilo.paddingLeft) + parseFloat(estilo.paddingRight);
                max = Math.max(max, Math.ceil(r.getBoundingClientRect().width + relleno + 4));
            };
            const th = tabla.querySelectorAll('thead th')[i];
            if (th) medir(th.querySelector('.th-texto') || th);
            tabla.querySelectorAll('#tablaBody tr:not(.hidden)').forEach(tr => {
                const td = tr.children[i];
                if (td && td.colSpan === 1) medir(td);
            });
            return max;
        }

        function _initColumnasRedimensionables() {
            const tabla = document.getElementById('tablaDinamica');
            const ths = [...tabla.querySelectorAll('thead th')];

            const colgroup = document.createElement('colgroup');
            ths.forEach(() => colgroup.appendChild(document.createElement('col')));
            tabla.insertBefore(colgroup, tabla.firstChild);

            ths.forEach((th, i) => {
                if (i === 0) return;   // la columna de selección no se redimensiona
                // el texto va en su propio span para poder recortarlo con "…"
                const texto = document.createElement('span');
                texto.className = 'th-texto';
                while (th.firstChild) texto.appendChild(th.firstChild);
                th.appendChild(texto);

                const asa = document.createElement('span');
                asa.className = 'col-resizer';
                asa.title = 'Arrastra para cambiar el ancho · doble clic para ajustar al contenido';
                th.appendChild(asa);

                asa.addEventListener('pointerdown', e => {
                    e.preventDefault();
                    if (!tabla.classList.contains('redimensionada')) _fijarAnchos();
                    const col = _cols()[i];
                    const inicioX = e.clientX;
                    const inicioAncho = parseInt(col.style.width, 10);
                    asa.setPointerCapture(e.pointerId);
                    asa.classList.add('activo');
                    document.body.classList.add('redimensionando');
                    const minimo = i === ths.length - 1 ? _anchoContenido(i) : ANCHO_MIN;
                    const mover = ev => {
                        col.style.width = Math.max(minimo, inicioAncho + ev.clientX - inicioX) + 'px';
                        _ajustarAnchoTabla();
                    };
                    const soltar = () => {
                        asa.removeEventListener('pointermove', mover);
                        asa.classList.remove('activo');
                        document.body.classList.remove('redimensionando');
                        _guardarAnchos();
                    };
                    asa.addEventListener('pointermove', mover);
                    asa.addEventListener('pointerup', soltar, { once: true });
                    asa.addEventListener('pointercancel', soltar, { once: true });
                });

                asa.addEventListener('dblclick', e => {
                    e.preventDefault();
                    if (!tabla.classList.contains('redimensionada')) _fijarAnchos();
                    _cols()[i].style.width = _anchoContenido(i) + 'px';
                    _ajustarAnchoTabla();
                    _guardarAnchos();
                });
            });

            const guardados = _leerAnchos();
            if (guardados) _fijarAnchos(guardados);
        }

        /* Init */
        alCargarPagina(() => {
            _initBusquedaGeneral();
            _initColumnasRedimensionables();
            cargarValoresFiltros();
        });
    
// Funciones que llaman los onclick/onchange del HTML (los del JSX con en() y los que arma este archivo)
Object.assign(window, {
    _inflBarKeydown, _inflSetPct, _inflToggleTodas, _rmFiltrarOpciones, _rmSelTodos, _rmToggle, abrirModalInflacion, aplicarFiltro, aplicarFiltrosRegistros, aplicarFormato, cargarDatos, cerrarModal, cerrarModalSiOverlay, colapsarTodo, confirmarDistribucion, confirmarEliminar, confirmarEliminarNivel, confirmarInflacion, confirmarRenombrar, expandirTodo, exportarExcel, filtrarOpciones, guardarEdicion, limpiarFiltro, limpiarFiltrosRegistros, limpiarSeleccionInflacion, quitarFormato, restablecerColumnas, seleccionarTodos, toggleFilter, _inflRecalc, _inflToggleFila, _irPaginaFiltrada, _rmOnCheck, abrirEditar, abrirEliminar, abrirEliminarNivel, abrirRenombrar, actualizarContador, toggleNivel, verRegistrosDetalle, verRegistrosNivel, iniciarEdicionCelda,
});
}
