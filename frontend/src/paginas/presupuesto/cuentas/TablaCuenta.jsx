import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ErrorApi, api } from '../../../api.js';
import LayoutPresupuesto from '../../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto } from '../comun.jsx';
import CargaLotes from './cargaLotes.js';
import { CUENTAS } from './configuracion.js';
import { parseFechaExcel } from './fechaExcel.js';
import FiltroExcel from './FiltroExcel.jsx';
import { cargarXlsx } from './sheetjs.js';

/**
 * Tabla de Cuenta 4 / Cuenta 5, ejecutado y presupuestado (antes 4 plantillas + 4 JS).
 * Trae todos los registros de una vez y busca, filtra, ordena, pagina y suma en el navegador.
 * Carga de Excel por lotes (cargaLotes.js), plantilla vacía y borrado total.
 */
const NF = new Intl.NumberFormat('es-ES');
const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];

function fmt(valor) {
    if (valor === null || valor === undefined || valor === '') return '';
    const n = Number(valor);
    return Number.isNaN(n) ? valor : NF.format(n);
}

// La fecha se filtra por MES ("Enero 2026")
const claveMes = (v) => {
    const m = String(v).match(/^(\d{4})-(\d{2})/);
    return m ? `${m[1]}-${m[2]}` : String(v);
};
const etiquetaMes = (clave) => {
    const m = String(clave).match(/^(\d{4})-(\d{2})$/);
    return m ? `${MESES[+m[2] - 1]} ${m[1]}` : clave;
};

function valorFiltro(fila, col) {
    const v = fila[col];
    if (v === null || v === undefined || v === '') return '';
    return col === 'mcnfecha' ? claveMes(v) : String(v);
}

/** ¿La fila pasa la búsqueda y los filtros? `excluir`: columna cuyo filtro no se aplica (cascada). */
function pasa(fila, columnas, q, filtros, excluir = null) {
    if (q && !columnas.some((c) => {
        const v = fila[c.key];
        return v !== null && v !== undefined && String(v).toLowerCase().includes(q);
    })) return false;
    return Object.entries(filtros).every(([col, permitidos]) => col === excluir || !permitidos
        || permitidos.has(valorFiltro(fila, col)));
}

// ─── Lectura del Excel ──────────────────────────────────────────
const texto = (v) => (v === null || v === undefined ? null : String(v));
function decimal(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = parseFloat(v);
    if (Number.isNaN(n)) throw new Error(`Número decimal esperado, recibido: ${v}`);
    return n;
}
function entero(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    if (!Number.isInteger(n)) throw new Error(`Entero esperado, recibido: ${v}`);
    return n;
}
const LECTORES = { fecha: parseFechaExcel, int: entero, float: decimal };

/** "AAAA-MM-DD" → serial de Excel (para exportar la fecha como fecha). */
function serialExcel(v) {
    const m = String(v ?? '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!m) return v ?? '';
    return Math.round(Date.UTC(+m[1], +m[2] - 1, +m[3]) / 86400000) + 25569;
}

function rangoPaginas(actual, total) {
    if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
    const paginas = [1];
    if (actual > 3) paginas.push('…a');
    for (let p = Math.max(2, actual - 1); p <= Math.min(total - 1, actual + 1); p += 1) paginas.push(p);
    if (actual < total - 2) paginas.push('…b');
    paginas.push(total);
    return paginas;
}

/** Avisos apilados abajo a la derecha (c5-toast). */
function useToasts() {
    const [toasts, setToasts] = useState([]);
    const avisar = useCallback((textoAviso, tipo = 'success', duracion = 3000) => {
        const id = `${Date.now()}-${Math.random()}`;
        setToasts((t) => [...t, { id, texto: textoAviso, tipo, visible: false }]);
        requestAnimationFrame(() => setToasts((t) => t.map((x) => (x.id === id ? { ...x, visible: true } : x))));
        setTimeout(() => setToasts((t) => t.map((x) => (x.id === id ? { ...x, visible: false } : x))), duracion);
        setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), duracion + 400);
    }, []);
    return [toasts, avisar];
}

function ModalBorrar({ config, total, alCancelar, alConfirmar }) {
    const [escrito, setEscrito] = useState('');
    const campo = useRef(null);
    useEffect(() => { setTimeout(() => campo.current?.focus(), 100); }, []);
    const listo = !config.confirmarEscribiendo || escrito.trim().toUpperCase() === 'ELIMINAR';
    return (
        <div className="c5-modal-overlay" style={{ display: 'flex' }} role="dialog" aria-modal="true" aria-labelledby="tituloBorrar">
            <div className="c5-modal-box">
                <div className="c5-modal-header" id="tituloBorrar">⚠️ Confirmar eliminación Cuenta</div>
                {config.confirmarEscribiendo ? (
                    <div className="c5-modal-body">
                        <p>Esta acción elimina <strong>todos</strong> los registros de {config.nombreEnTexto}{' '}
                            ({total === null ? 'cargando el número de' : NF.format(total)} filas cargadas) y <strong>no se puede deshacer</strong>.</p>
                        <p style={{ marginTop: 10, fontSize: 13, color: '#6b7280' }}>
                            Para continuar escribe <strong>ELIMINAR</strong> en el campo:
                        </p>
                        <input type="text" ref={campo} autoComplete="off" placeholder="ELIMINAR" value={escrito}
                            onChange={(e) => setEscrito(e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter' && listo) alConfirmar(); }}
                            style={{ width: '100%', height: 32, padding: '0 8px', border: '1px solid #d1d5db', borderRadius: 4, marginTop: 6 }} />
                    </div>
                ) : (
                    <p className="c5-modal-body">¿Estás seguro de eliminar todos los datos de la tabla?</p>
                )}
                <div className="c5-modal-footer">
                    <button type="button" className="c5-btn" onClick={alCancelar}>Cancelar</button>
                    <button type="button" className="c5-btn c5-btn-danger" disabled={!listo} onClick={alConfirmar}>Eliminar</button>
                </div>
            </div>
        </div>
    );
}

export default function TablaCuenta({ config }) {
    const { columnas } = config;
    const [filas, setFilas] = useState(null);           // null = cargando
    const [errorCarga, setErrorCarga] = useState(false);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [escrito, setEscrito] = useState('');
    const [busqueda, setBusqueda] = useState('');
    const [filtros, setFiltros] = useState({});         // col -> Set (sin la clave = sin filtro)
    const [desplegable, setDesplegable] = useState(null); // {col, posicion}
    const [orden, setOrden] = useState(null);           // {indice, dir}
    const [pagina, setPagina] = useState(1);
    const [porPagina, setPorPagina] = useState(50);
    const [activa, setActiva] = useState(null);
    const [marcadas, setMarcadas] = useState(() => new Set());
    const [modal, setModal] = useState(null);           // 'manual' | 'borrar'
    const [cargandoExcel, setCargandoExcel] = useState(false);
    const [toasts, avisar] = useToasts();
    const archivo = useRef(null);
    const casillaTodas = useRef(null);

    const cargar = useCallback(async () => {
        setErrorCarga(false);
        try {
            const json = await api(config.urlObtener, {
                metodo: 'POST', formulario: { draw: 1, start: 0, length: 999999, 'search[value]': '' },
            });
            setFilas(json.data || []);
        } catch (e) {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else {
                setErrorCarga(true);
                setFilas([]);
            }
        }
    }, [config.urlObtener]);

    useEffect(() => { cargar(); }, [cargar]);

    // Búsqueda con espera de 250 ms, como antes
    useEffect(() => {
        const t = setTimeout(() => setBusqueda(escrito), 250);
        return () => clearTimeout(t);
    }, [escrito]);

    const q = busqueda.trim().toLowerCase();
    const filtradas = useMemo(() => {
        const lista = (filas || []).filter((f) => pasa(f, columnas, q, filtros));
        if (orden) {
            const col = columnas[orden.indice];
            const signo = orden.dir === 'asc' ? 1 : -1;
            lista.sort((a, b) => {
                let va = a[col.key];
                let vb = b[col.key];
                if (col.num) {
                    va = parseFloat(va) || 0;
                    vb = parseFloat(vb) || 0;
                } else {
                    va = String(va ?? '').toLowerCase();
                    vb = String(vb ?? '').toLowerCase();
                }
                if (va < vb) return -signo;
                if (va > vb) return signo;
                return 0;
            });
        }
        return lista;
    }, [filas, columnas, q, filtros, orden]);

    // Cualquier cambio en lo filtrado vuelve a la página 1 y suelta las filas marcadas
    useEffect(() => {
        setPagina(1);
        setMarcadas(new Set());
    }, [filtradas, porPagina]);

    const totalPaginas = Math.ceil(filtradas.length / porPagina) || 1;
    const inicio = (pagina - 1) * porPagina;
    const visibles = filtradas.slice(inicio, inicio + porPagina);

    const sumas = useMemo(() => {
        const s = {};
        columnas.filter((c) => c.num).forEach((c) => {
            s[c.key] = filtradas.reduce((acc, f) => {
                const v = parseFloat(f[c.key]);
                return Number.isNaN(v) ? acc : acc + v;
            }, 0);
        });
        return s;
    }, [filtradas, columnas]);

    const marcadasVisibles = visibles.filter((f) => marcadas.has(f)).length;
    useEffect(() => {
        if (casillaTodas.current) {
            casillaTodas.current.indeterminate = marcadasVisibles > 0 && marcadasVisibles < visibles.length;
        }
    });

    if (sinPermiso) return <ErrorPermiso />;

    const nFiltros = Object.keys(filtros).length;
    const nColumnas = columnas.length + (config.casillas ? 1 : 0);

    const abrirFiltro = (evento, col) => {
        evento.stopPropagation();
        if (desplegable?.col === col) {
            setDesplegable(null);
            return;
        }
        // Opciones en cascada: lo que existe con los demás filtros y la búsqueda
        const valores = new Set();
        (filas || []).forEach((f) => { if (pasa(f, columnas, q, filtros, col)) valores.add(valorFiltro(f, col)); });
        const lista = [...valores].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
        const etiquetas = col === 'mcnfecha' ? Object.fromEntries(lista.map((v) => [v, etiquetaMes(v)])) : null;
        setDesplegable({ col, valores: lista, etiquetas, posicion: evento.currentTarget.getBoundingClientRect() });
    };

    const aplicarFiltro = (col, seleccion) => {
        setFiltros((f) => {
            const nuevos = { ...f };
            if (seleccion) nuevos[col] = seleccion;
            else delete nuevos[col];
            return nuevos;
        });
        setDesplegable(null);
    };

    const ordenarPor = (indice) => {
        if (!config.ordenable) return;
        // 1er clic: ascendente · 2º: descendente · 3º: orden original
        setOrden((o) => {
            if (!o || o.indice !== indice) return { indice, dir: 'asc' };
            if (o.dir === 'asc') return { indice, dir: 'desc' };
            return null;
        });
    };

    const borrar = async () => {
        setModal(null);
        try {
            const r = await api(config.urlBorrar, { metodo: 'POST' });
            if (r.status !== 'ok') throw new Error(r.message);
            setFilas([]);
            setFiltros({});
            avisar('Presupuesto eliminado correctamente', 'success');
        } catch {
            avisar('Error al borrar', 'error');
        }
    };

    const exportarPlantilla = async () => {
        try {
            const XLSX = await cargarXlsx();
            const libro = XLSX.utils.book_new();
            XLSX.utils.book_append_sheet(libro, XLSX.utils.aoa_to_sheet([columnas.map((c) => c.label)]), 'Plantilla');
            XLSX.writeFile(libro, 'plantilla_base_presupuesto.xlsx');
        } catch (e) {
            avisar(e.message, 'error');
        }
    };

    const exportarDatos = async () => {
        if (!filtradas.length) {
            avisar('No hay datos para exportar', 'error');
            return;
        }
        try {
            const XLSX = await cargarXlsx();
            const aoa = [columnas.map((c) => c.label), ...filtradas.map((f) => columnas.map((c) => (
                c.key === 'mcnfecha' ? serialExcel(f[c.key]) : (f[c.key] ?? '')
            )))];
            const libro = XLSX.utils.book_new();
            XLSX.utils.book_append_sheet(libro, XLSX.utils.aoa_to_sheet(aoa), config.exportar.hoja);
            XLSX.writeFile(libro, `${config.exportar.archivo}_${new Date().toISOString().slice(0, 10)}.xlsx`);
            avisar(`${filtradas.length} filas exportadas`, 'success');
        } catch (e) {
            avisar(e.message, 'error');
        }
    };

    const cargarExcel = async (evento) => {
        const elegido = evento.target.files[0];
        evento.target.value = '';
        if (!elegido) return;
        setCargandoExcel(true);
        const loader = CargaLotes.loader(`Cargando ${elegido.name}`);
        const fallar = (textoError, detalles, nota) => loader.error(textoError, detalles, nota);
        try {
            loader.fase('Leyendo el archivo…');
            const [XLSX, datos] = await Promise.all([cargarXlsx(), elegido.arrayBuffer()]);
            loader.fase('Leyendo las filas del Excel…');
            await CargaLotes.pintar();                 // que se vea el loader antes del trabajo pesado
            const libro = XLSX.read(new Uint8Array(datos), { type: 'array' });
            const json = XLSX.utils.sheet_to_json(libro.Sheets[libro.SheetNames[0]], { defval: null });
            if (!json.length) {
                fallar('El archivo está vacío o no tiene datos.');
                return;
            }
            const faltan = columnas.filter((c) => !c.opcional && !(c.label in json[0])).map((c) => c.label);
            if (faltan.length) {
                fallar('Faltan columnas obligatorias en el archivo:', faltan);
                return;
            }

            loader.fase(`Revisando ${CargaLotes.formato(json.length)} filas…`);
            await CargaLotes.pintar();
            const errores = [];
            const validas = [];
            json.forEach((fila, i) => {
                try {
                    validas.push(Object.fromEntries(columnas.map((c) => [c.key, (LECTORES[c.tipo] || texto)(fila[c.label] ?? null)])));
                } catch (e) {
                    errores.push(`Fila ${i + 2}: ${e.message}`);
                }
            });
            if (errores.length) {
                fallar(`Hay ${errores.length} fila(s) con errores; no se subió nada.`,
                    errores.slice(0, 10).concat(errores.length > 10 ? [`…y ${errores.length - 10} más`] : []));
                return;
            }

            try {
                const total = await CargaLotes.enviar(validas, config.urlSubir, { loader, etiqueta: config.etiqueta });
                loader.fase('Actualizando la tabla…');
                await cargar();
                loader.exito(`${CargaLotes.formato(total)} registros cargados`);
                avisar(`${total} registros cargados`, 'success');
            } catch (e) {
                if (e.guardados) cargar();             // que la tabla muestre lo que sí alcanzó a guardarse
                fallar(`La carga se detuvo. ${e.message}`, null, e.guardados
                    ? `Alcanzaron a guardarse ${CargaLotes.formato(e.guardados)} registros de los lotes anteriores. `
                      + 'Para no duplicarlos, borra la cuenta y vuelve a cargar el archivo completo.'
                    : 'No se guardó ningún registro.');
            }
        } catch (e) {
            fallar(`Error leyendo el archivo: ${e.message}`);
        } finally {
            setCargandoExcel(false);
        }
    };

    let cuerpo;
    if (filas === null) cuerpo = <tr className="c5-loading-row"><td colSpan={nColumnas}>Cargando datos…</td></tr>;
    else if (errorCarga) cuerpo = <tr><td colSpan={nColumnas} className="c5-error">Error al cargar datos.</td></tr>;
    else if (!visibles.length) cuerpo = <tr><td colSpan={nColumnas} className="c5-empty">Sin resultados.</td></tr>;
    else {
        cuerpo = visibles.map((f, i) => (
            <tr key={inicio + i} className={activa === f ? 'c5-active' : undefined}
                onClick={(e) => { if (!['INPUT', 'BUTTON'].includes(e.target.tagName)) setActiva(f); }}>
                {config.casillas && (
                    <td className="c5-col-check">
                        <input type="checkbox" className="row-check" checked={marcadas.has(f)} onChange={(e) => setMarcadas((m) => {
                            const nuevas = new Set(m);
                            if (e.target.checked) nuevas.add(f);
                            else nuevas.delete(f);
                            return nuevas;
                        })} />
                    </td>
                )}
                {columnas.map((c) => (
                    <td key={c.key} className={c.num ? 'c5-num' : ''}>{c.num ? fmt(f[c.key]) : (f[c.key] ?? '')}</td>
                ))}
            </tr>
        ));
    }

    const boton = (paginaDestino, etiqueta, deshabilitado = false, activo = false) => (
        <button key={etiqueta} type="button" className={`c5-page-btn${activo ? ' c5-page-active' : ''}`} disabled={deshabilitado}
            onClick={() => setPagina(paginaDestino)}>{etiqueta}</button>
    );

    const estilos = [cssPresupuesto('cuentas.css'), ...(config.cssExtra ? [cssPresupuesto(config.cssExtra)] : [])];

    return (
        <LayoutPresupuesto titulo={config.titulo} estilos={estilos}>
            <section className="c5-wrap">
                <div className="c5-toolbar">
                    <div className="c5-toolbar-left">
                        <div className="c5-search-box">
                            <i className="c5-icon">🔍</i>
                            <input type="text" id="searchInput" placeholder="Buscar…" autoComplete="off"
                                value={escrito} onChange={(e) => setEscrito(e.target.value)} />
                        </div>
                        <div className={`c5-filter-counter${nFiltros ? '' : ' hidden'}`}>
                            <span>▼</span>
                            <span>{nFiltros === 1 ? '1 filtro activo' : `${nFiltros} filtros activos`}</span>
                            <button type="button" className="c5-filter-clear-all" onClick={() => setFiltros({})}
                                style={{ border: 'none', background: 'none', padding: 0, font: 'inherit' }}>Limpiar todo</button>
                        </div>
                    </div>
                    <div className="c5-toolbar-right">
                        <button type="button" className="c5-btn" onClick={() => setModal('manual')}>📘 Manual de Cuentas</button>
                        <button type="button" className="c5-btn" onClick={exportarPlantilla}>📄 Exportar plantilla</button>
                        {config.exportar && (
                            <button type="button" className="c5-btn" onClick={exportarDatos}>📥 Exportar a Excel</button>
                        )}
                        <button type="button" className="c5-btn" disabled={cargandoExcel} onClick={() => archivo.current?.click()}>
                            ⬆️ Cargar Excel
                            {cargandoExcel && <span className="c5-spinner" />}
                        </button>
                        <input type="file" ref={archivo} accept=".xlsx,.xls" style={{ display: 'none' }} onChange={cargarExcel} />
                        <button type="button" className="c5-btn c5-btn-danger" onClick={() => setModal('borrar')}>
                            🗑 {config.textoBorrar}
                        </button>
                    </div>
                </div>

                <div className="c5-table-wrap">
                    <table className="c5-table" id="c5Table">
                        <thead>
                            <tr>
                                {config.casillas && (
                                    <th className="c5-col-check">
                                        <input type="checkbox" ref={casillaTodas} title="Seleccionar todo"
                                            checked={visibles.length > 0 && marcadasVisibles === visibles.length}
                                            onChange={(e) => setMarcadas((m) => {
                                                const nuevas = new Set(m);
                                                visibles.forEach((f) => (e.target.checked ? nuevas.add(f) : nuevas.delete(f)));
                                                return nuevas;
                                            })} />
                                    </th>
                                )}
                                {columnas.map((c, i) => {
                                    const filtrable = config.filtros.includes(c.key);
                                    const clases = [filtrable ? 'c5-filterable' : '', config.ordenable ? 'c5-sortable' : ''].filter(Boolean);
                                    return (
                                        <th key={c.key} data-col={c.key} className={clases.join(' ') || undefined}
                                            data-sort={orden?.indice === i ? orden.dir : undefined}
                                            onClick={() => ordenarPor(i)}>
                                            {c.label}
                                            {filtrable && (
                                                <span className={`c5-filter-icon${filtros[c.key] ? ' active' : ''}`} role="button" tabIndex={0}
                                                    title={`Filtrar ${c.label}`} onClick={(e) => abrirFiltro(e, c.key)}
                                                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') abrirFiltro(e, c.key); }}>
                                                    ▼
                                                </span>
                                            )}
                                        </th>
                                    );
                                })}
                            </tr>
                        </thead>
                        <tfoot>
                            {filas !== null && (
                                <tr>
                                    {config.casillas && <td />}
                                    {columnas.map((c, i) => {
                                        if (i === 0) return <td key={c.key} className="c5-total-label">TOTAL</td>;
                                        if (c.num) return <td key={c.key} className="c5-num">{fmt(sumas[c.key].toFixed(2))}</td>;
                                        return <td key={c.key} />;
                                    })}
                                </tr>
                            )}
                        </tfoot>
                        <tbody>{cuerpo}</tbody>
                    </table>
                </div>

                <div className="c5-footer">
                    <div className="c5-info">
                        {filas === null ? 'Cargando…' : filtradas.length === 0 ? 'Sin registros'
                            : `${NF.format(inicio + 1)}–${NF.format(Math.min(pagina * porPagina, filtradas.length))} de ${NF.format(filtradas.length)} registros`}
                    </div>
                    <div className="c5-pagination">
                        {boton(1, '«', pagina === 1)}
                        {boton(pagina - 1, '‹', pagina === 1)}
                        {rangoPaginas(pagina, totalPaginas).map((p) => (typeof p === 'string'
                            ? <span key={p} className="c5-page-ellipsis">…</span>
                            : boton(p, String(p), false, p === pagina)))}
                        {boton(pagina + 1, '›', pagina === totalPaginas)}
                        {boton(totalPaginas, '»', pagina === totalPaginas)}
                    </div>
                    <div className="c5-perpage">
                        <label>Filas:{' '}
                            <select value={porPagina} onChange={(e) => setPorPagina(parseInt(e.target.value, 10))}>
                                {[25, 50, 100, 200].map((n) => <option key={n} value={n}>{n}</option>)}
                            </select>
                        </label>
                    </div>
                </div>

                <div className="c5-toasts">
                    {toasts.map((t) => (
                        <div key={t.id} className={`c5-toast c5-toast-${t.tipo}${t.visible ? ' c5-toast-show' : ''}`}>{t.texto}</div>
                    ))}
                </div>
            </section>

            {desplegable && (
                <FiltroExcel valores={desplegable.valores} etiquetas={desplegable.etiquetas} actual={filtros[desplegable.col] || null}
                    posicion={desplegable.posicion} alCerrar={() => setDesplegable(null)}
                    alAplicar={(seleccion) => aplicarFiltro(desplegable.col, seleccion)} />
            )}

            {modal === 'manual' && (
                <div className="c5-modal-overlay" style={{ display: 'flex' }} role="dialog" aria-modal="true" aria-label="Manual de cuentas">
                    <div className="c5-modal-box c5-modal-large">
                        <button type="button" className="c5-modal-close" aria-label="Cerrar" onClick={() => setModal(null)}>✕</button>
                        <iframe src="/static/manuales/PUC.pdf" width="100%" height="100%" title="Manual de cuentas (PUC)" />
                    </div>
                </div>
            )}
            {modal === 'borrar' && (
                <ModalBorrar config={config} total={filas === null ? null : filas.length} alCancelar={() => setModal(null)} alConfirmar={borrar} />
            )}
        </LayoutPresupuesto>
    );
}

/** Componente de cada ruta (para React.lazy): pantallaCuenta('cuenta5_base'), etc. */
export function pantallaCuenta(clave) {
    const config = CUENTAS[clave];
    return function PantallaCuenta() {
        return <TablaCuenta key={clave} config={config} />;
    };
}
