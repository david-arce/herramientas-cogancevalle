import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Icono, cssPresupuesto, normalizar, useAviso } from './comun.jsx';
import {
    CampoEtiquetas, Dialogo, ListaMensajes, conPendiente, enviarAjuste, useVistaPrevia,
} from './editorCuentas.jsx';

/** Ajustes → Filas calculadas (antes ajustes/filas_calculadas.html). Solo el aprobador. */
const URL_DATOS = '/api/presupuesto/ajustes/filas-calculadas/';
const URLS = {
    guardar: '/presupuesto/ajustes/filas-calculadas/guardar/',
    restaurar: '/presupuesto/ajustes/filas-calculadas/restaurar/',
    vistaPrevia: '/presupuesto/ajustes/filas-calculadas/vista-previa/',
};

const mismas = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

function textoDefecto(fila) {
    const d = fila.por_defecto;
    const partes = [];
    if (d.cuentas.length) partes.push(`cuentas ${d.cuentas.join(', ')}`);
    if (d.prefijos.length) partes.push(`empiezan por ${d.prefijos.join(', ')}`);
    return `Por defecto: ${partes.join(' · ') || 'ninguna'}`;
}

function Chips({ fila }) {
    if (!fila.cuentas.length && !fila.prefijos.length) return <span className="ag-solo">no suma ninguna cuenta (queda en 0)</span>;
    return (
        <div className="ag-chips">
            {fila.cuentas.map((c) => <span key={`c${c}`} className="ag-chip" title="Cuenta exacta">{c}</span>)}
            {fila.prefijos.map((p) => <span key={`p${p}`} className="ag-chip prefijo" title={`Todas las que empiezan por ${p}`}>{p}</span>)}
        </div>
    );
}

function Editor({ fila, alGuardar, alCerrar }) {
    const [cuentas, setCuentas] = useState([...fila.cuentas]);
    const [prefijos, setPrefijos] = useState([...fila.prefijos]);
    const [pendCuentas, setPendCuentas] = useState('');
    const [pendPrefijos, setPendPrefijos] = useState('');
    const [errores, setErrores] = useState([]);
    const [guardando, setGuardando] = useState(false);

    const hayCuentas = cuentas.length > 0 || prefijos.length > 0;
    const previa = useVistaPrevia(
        () => enviarAjuste(URLS.vistaPrevia, { clave: fila.clave, cuentas, prefijos }),
        [cuentas.join(','), prefijos.join(',')],
        hayCuentas,
    );
    const r = previa.respuesta;
    // Los errores de la vista previa se muestran igual que los de guardar
    const erroresVisibles = errores.length ? errores : (r?.errores || []);

    const guardar = async (evento) => {
        evento.preventDefault();
        const todasCuentas = conPendiente(cuentas, pendCuentas, true);
        const todosPrefijos = conPendiente(prefijos, pendPrefijos, true);
        setCuentas(todasCuentas);
        setPrefijos(todosPrefijos);
        setPendCuentas('');
        setPendPrefijos('');
        if (mismas(todasCuentas, fila.cuentas) && mismas(todosPrefijos, fila.prefijos)) {
            alCerrar();                                   // sin cambios
            return;
        }
        setGuardando(true);
        try {
            alGuardar(await enviarAjuste(URLS.guardar, { clave: fila.clave, cuentas: todasCuentas, prefijos: todosPrefijos }));
        } catch (e) {
            setErrores(e.errores || [e.message]);
            setGuardando(false);
        }
    };

    let resumen = 'Filas de la tabla que se sumarían';
    let lista;
    if (!hayCuentas) {
        lista = <div className="ag-prev-vacio">Sin cuentas: esta fila quedará en 0.</div>;
    } else if (previa.error) {
        lista = <div className="ag-prev-vacio">{previa.error}</div>;
    } else if (r) {
        resumen = <span><b>{`${r.filas.length} fila${r.filas.length === 1 ? '' : 's'}`}</b> de la tabla se sumarían</span>;
        lista = r.filas.length ? (
            <table><tbody>
                {r.filas.map((f) => (
                    <tr key={f.cuenta} className={f.tambien.length ? 'otra' : ''}>
                        <td>{f.cuenta}</td>
                        <td>{f.nombre || '—'}</td>
                        <td className="motivo">
                            {[f.exacta ? 'cuenta exacta' : 'por prefijo', f.oculta,
                                f.tambien.length ? `también en ${f.tambien.join(', ')}` : ''].filter(Boolean).join(' · ')}
                        </td>
                    </tr>
                ))}
            </tbody></table>
        ) : <div className="ag-prev-vacio">Ninguna fila de la tabla coincide todavía.</div>;
    }

    return (
        <form className="ag-dlg" id="formEditor" noValidate onSubmit={guardar}>
            <div className="ag-dlg-head">
                <div>
                    <h2 id="editorTitulo">{`Editar ${fila.nombre}`}</h2>
                    <p id="editorDesc">{`${fila.descripcion} Se usa en: ${fila.donde}.`}</p>
                </div>
                <button type="button" className="ag-icono" aria-label="Cerrar" onClick={alCerrar}><Icono nombre="close" /></button>
            </div>
            <div className="ag-dlg-body">
                <ListaMensajes className="ag-errores" items={erroresVisibles} role="alert" />
                <div className="ag-campo">
                    <label htmlFor="fCuentasInput">Cuentas exactas que se suman</label>
                    <CampoEtiquetas id="fCuentasInput" valores={cuentas} setValores={(v) => { setCuentas(v); setErrores([]); }} mayusculas
                        placeholder="Escribe una cuenta y pulsa Enter (o pega varias)" pendiente={pendCuentas} setPendiente={setPendCuentas} />
                </div>
                <div className="ag-campo">
                    <label htmlFor="fPrefijosInput">Sumar todas las cuentas que empiezan por</label>
                    <CampoEtiquetas id="fPrefijosInput" valores={prefijos} setValores={(v) => { setPrefijos(v); setErrores([]); }} prefijo mayusculas
                        placeholder="Ej. 51 y Enter" pendiente={pendPrefijos} setPendiente={setPendPrefijos} />
                    <div className="ag-ayuda-campo" id="porDefecto">{textoDefecto(fila)}</div>
                </div>
                <ListaMensajes className="ag-avisos" items={hayCuentas ? r?.avisos : null} />
                <div className="ag-prev" aria-live="polite">
                    <div className="ag-prev-head">
                        <span id="prevResumen">{resumen}</span>
                        <span id="prevCargando" hidden={!previa.cargando}>Buscando…</span>
                    </div>
                    <div className="ag-prev-lista" id="prevLista">{lista}</div>
                </div>
            </div>
            <div className="ag-dlg-foot">
                <button type="button" className="ag-btn" id="usarDefectoBtn" title="Carga las cuentas por defecto en el editor (no guarda)"
                    onClick={() => {
                        setCuentas([...fila.por_defecto.cuentas]);
                        setPrefijos([...fila.por_defecto.prefijos]);
                        setErrores([]);
                    }}>
                    <Icono nombre="restart_alt" /> Usar las cuentas por defecto
                </button>
                <div>
                    <button type="button" className="ag-btn" onClick={alCerrar}>Cancelar</button>
                    <button type="submit" className="ag-btn ag-btn-primary" id="guardarBtn" disabled={guardando}>
                        <Icono nombre="save" /> Guardar
                    </button>
                </div>
            </div>
        </form>
    );
}

export default function FilasCalculadas() {
    const [filas, setFilas] = useState(null);
    const [buscar, setBuscar] = useState('');
    const [editando, setEditando] = useState(null);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [aviso, avisar] = useAviso(4000);

    useEffect(() => {
        api(URL_DATOS).then((d) => setFilas(d.filas)).catch((e) => {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else avisar(e.message, 'error');
        });
    }, [avisar]);

    if (sinPermiso) return <ErrorPermiso />;

    const restaurar = async (f) => {
        if (!window.confirm(`¿Volver a las cuentas por defecto de «${f.nombre}»?`)) return;
        try {
            const r = await enviarAjuste(URLS.restaurar, { clave: f.clave });
            setFilas(r.filas);
            avisar(r.msg);
        } catch (e) {
            avisar(e.message, 'error');
        }
    };

    const q = normalizar(buscar);
    const visibles = (filas || []).filter((f) => !q
        || normalizar([f.nombre, f.fila, f.descripcion, ...f.cuentas, ...f.prefijos].join(' ')).includes(q));

    return (
        <LayoutPresupuesto titulo="Filas calculadas"
            estilos={[cssPresupuesto('ajustes_editor.css'), cssPresupuesto('filas_calculadas.css')]}>
            <div className="ag-wrap">
                <h1 className="ag-title"><Icono nombre="functions" /> Filas calculadas</h1>
                <p className="ag-sub">
                    Qué cuentas suma cada fila que no tiene cuenta propia en el Ejecutado, Presupuestado y Comparativo
                    (Otros Ingresos, Gastos por Servicios, Gastos de Administración…). Los márgenes, la utilidad y los excedentes
                    se recalculan con estas sumas. Los cambios se ven la próxima vez que se abran esas tablas.
                </p>

                <details className="ag-card ag-ayuda">
                    <summary><Icono nombre="help_outline" /> Cómo funciona</summary>
                    <ul>
                        <li><b>Cuentas exactas:</b> se suma la fila de la tabla con ese código. Ej.: <code>422004</code>, <code>AT-00003</code>.</li>
                        <li><b>Empiezan por:</b> se suman todas las filas cuyo código empieza así. Ej.: <code>51</code> suma 5105, 511001, 51109502…</li>
                        <li>Se suman las filas tal como salen en la tabla (ya agrupadas en{' '}
                            <Link to="/presupuesto/ajustes/agrupacion-cuentas/">Agrupación de cuentas</Link> y en el orden de{' '}
                            <Link to="/presupuesto/ajustes/orden-cuentas/">Orden de cuentas</Link>).
                            Una cuenta que no esté en Orden de cuentas no aparece en la tabla y por eso no se suma; la vista previa lo advierte.</li>
                        <li>Cambiar estas cuentas no mueve las filas de lugar: la posición la sigue dando Orden de cuentas.</li>
                        <li><b>Restaurar</b> vuelve a las cuentas que traía el sistema.</li>
                    </ul>
                </details>

                <div className="ag-barra">
                    <input type="search" className="ag-input" id="buscar" placeholder="Buscar fila o cuenta…" aria-label="Buscar"
                        value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                </div>

                <div className="ag-card">
                    <table className="ag-table">
                        <thead><tr><th style={{ width: '38%' }}>Fila calculada</th><th>Qué suma</th><th /></tr></thead>
                        <tbody id="cuerpo">
                            {filas && (visibles.length ? visibles.map((f) => (
                                <tr key={f.clave}>
                                    <td>
                                        <div className="ag-nombre">
                                            {f.nombre}
                                            {f.fila && <span className="ag-badge fila" title="Fila en la tabla">{f.fila}</span>}
                                            {f.personalizado && (
                                                <span className="ag-badge" title={`Modificada por ${f.actualizado_por || '—'} el ${f.actualizado}`}>modificada</span>
                                            )}
                                        </div>
                                        <div className="ag-desc">{f.descripcion}</div>
                                        <div className="ag-donde"><Icono nombre="table_view" />{f.donde}</div>
                                    </td>
                                    <td><Chips fila={f} /></td>
                                    <td className="ag-acciones">
                                        <button type="button" className="ag-icono" title="Editar" aria-label={`Editar ${f.nombre}`}
                                            onClick={() => setEditando(f)}><Icono nombre="edit" /></button>
                                        {f.personalizado && (
                                            <button type="button" className="ag-icono" title="Restaurar las cuentas por defecto"
                                                aria-label={`Restaurar ${f.nombre}`} onClick={() => restaurar(f)}><Icono nombre="restart_alt" /></button>
                                        )}
                                    </td>
                                </tr>
                            )) : (
                                <tr><td colSpan={3} className="ag-vacio">Ninguna fila coincide con la búsqueda.</td></tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>

            <Dialogo abierto={!!editando} alCerrar={() => setEditando(null)} etiqueta="editorTitulo">
                {editando && (
                    <Editor fila={editando} alCerrar={() => setEditando(null)} alGuardar={(r) => {
                        setFilas(r.filas);
                        setEditando(null);
                        if (r.avisos && r.avisos.length) avisar(`${r.msg} · Ojo: ${r.avisos[0]}`, 'aviso', 8000);
                        else avisar(r.msg);
                    }} />
                )}
            </Dialogo>

            <div className={`ag-toast ${aviso.tipo}${aviso.visible ? ' visible' : ''}`} id="toast" role="status" aria-live="polite">
                {aviso.texto}
            </div>
        </LayoutPresupuesto>
    );
}
