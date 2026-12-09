import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Icono, cssPresupuesto, normalizar, useAviso } from './comun.jsx';
import {
    CampoEtiquetas, Dialogo, ListaMensajes, conPendiente, enviarAjuste, useVistaPrevia,
} from './editorCuentas.jsx';

/** Ajustes → Agrupación de cuentas (antes ajustes/agrupacion_cuentas.html). Solo el aprobador. */
const URL_DATOS = '/api/presupuesto/ajustes/agrupacion-cuentas/';
const URLS = {
    guardar: '/presupuesto/ajustes/agrupacion-cuentas/guardar/',
    eliminar: '/presupuesto/ajustes/agrupacion-cuentas/eliminar/',
    vistaPrevia: '/presupuesto/ajustes/agrupacion-cuentas/vista-previa/',
};
const ORDEN = '/presupuesto/ajustes/orden-cuentas/';

function Chips({ fila }) {
    if (!fila.cuentas.length && !fila.prefijos.length) return <span className="ag-solo">solo nombre</span>;
    return (
        <div className="ag-chips">
            {fila.cuentas.map((c) => <span key={`c${c}`} className="ag-chip" title="Cuenta exacta">{c}</span>)}
            {fila.prefijos.map((p) => <span key={`p${p}`} className="ag-chip prefijo" title={`Todas las que empiezan por ${p}`}>{p}</span>)}
        </div>
    );
}

function Editor({ fila, alGuardar, alCerrar }) {
    const [codigo, setCodigo] = useState(fila ? fila.codigo : '');
    const [nombre, setNombre] = useState(fila ? fila.nombre : '');
    const [cuentas, setCuentas] = useState(fila ? [...fila.cuentas] : []);
    const [prefijos, setPrefijos] = useState(fila ? [...fila.prefijos] : []);
    const [pendCuentas, setPendCuentas] = useState('');
    const [pendPrefijos, setPendPrefijos] = useState('');
    const [errores, setErrores] = useState([]);
    const [guardando, setGuardando] = useState(false);

    const hayCuentas = cuentas.length > 0 || prefijos.length > 0;
    const previa = useVistaPrevia(
        () => enviarAjuste(URLS.vistaPrevia, { id: fila?.id, codigo: codigo.trim(), cuentas, prefijos }),
        [cuentas.join(','), prefijos.join(',')],
        hayCuentas,
    );

    let ayudaCodigo;
    if (!fila) ayudaCodigo = 'Identifica la fila en las tablas. Empieza por los dígitos del subtotal donde debe sumar (54 = gastos de ventas, 51 = administración…).';
    else if (fila.codigo_fijo) ayudaCodigo = `No se puede cambiar: ${fila.codigo_fijo}.`;
    else ayudaCodigo = `Si lo cambias, se actualiza también en Orden de cuentas y en los comentarios del Comparativo. Debe seguir empezando por «${fila.codigo.slice(0, 2)}».`;

    const guardar = async (evento) => {
        evento.preventDefault();
        // Lo que quedó escrito sin pulsar Enter también cuenta
        const todasCuentas = conPendiente(cuentas, pendCuentas);
        const todosPrefijos = conPendiente(prefijos, pendPrefijos);
        setCuentas(todasCuentas);
        setPrefijos(todosPrefijos);
        setPendCuentas('');
        setPendPrefijos('');
        setGuardando(true);
        try {
            const r = await enviarAjuste(URLS.guardar, {
                id: fila?.id, codigo: codigo.trim(), nombre: nombre.trim(), cuentas: todasCuentas, prefijos: todosPrefijos,
            });
            alGuardar(r);
        } catch (e) {
            setErrores(e.errores || [e.message]);
            setGuardando(false);
        }
    };

    let resumen = 'Cuentas que caerían en esta fila';
    let lista;
    const r = previa.respuesta;
    if (!hayCuentas) {
        lista = <div className="ag-prev-vacio">{fila ? 'Esta fila solo pone nombre: no suma otras cuentas.' : 'Agrega cuentas o prefijos para ver qué cuentas se sumarían.'}</div>;
    } else if (previa.error) {
        lista = <div className="ag-prev-vacio">{previa.error}</div>;
    } else if (r) {
        const otras = r.total - r.aqui;
        resumen = (
            <span>
                <b>{`${r.aqui} cuenta${r.aqui === 1 ? '' : 's'}`}</b> se sumarían en esta fila
                {otras ? ` · ${otras} van a otra fila (en amarillo)` : ''}
            </span>
        );
        lista = (
            <>
                {r.filas.length ? (
                    <table><tbody>
                        {r.filas.map((f) => (
                            <tr key={f.cuenta} className={f.aqui ? '' : 'otra'}>
                                <td>{f.cuenta}</td>
                                <td>{f.nombre || '—'}</td>
                                <td className="motivo">
                                    {f.aqui ? f.motivo : `→ ${f.destino}${f.destino_nombre ? ` · ${f.destino_nombre}` : ''} (${f.motivo})`}
                                </td>
                            </tr>
                        ))}
                    </tbody></table>
                ) : <div className="ag-prev-vacio">Ninguna cuenta conocida coincide todavía.</div>}
                {r.recortado && <div className="ag-prev-vacio">{`Se muestran las primeras ${r.filas.length} de ${r.total}.`}</div>}
            </>
        );
    }

    return (
        <form className="ag-dlg" id="formEditor" noValidate onSubmit={guardar}>
            <div className="ag-dlg-head">
                <h2 id="editorTitulo">{fila ? `Editar fila ${fila.codigo}` : 'Nueva fila'}</h2>
                <button type="button" className="ag-icono" aria-label="Cerrar" onClick={alCerrar}><Icono nombre="close" /></button>
            </div>
            <div className="ag-dlg-body">
                <ListaMensajes className="ag-errores" items={errores} role="alert" />
                <div className="ag-campos">
                    <div className="ag-campo">
                        <label htmlFor="fCodigo">Código de la fila</label>
                        <input className="ag-input ag-cod" id="fCodigo" maxLength={60} autoComplete="off" placeholder="Ej. 541040_541045"
                            value={codigo} readOnly={!!(fila && fila.codigo_fijo)} autoFocus={!fila}
                            onChange={(e) => setCodigo(e.target.value)} />
                        <div className="ag-ayuda-campo" id="ayudaCodigo">{ayudaCodigo}</div>
                    </div>
                    <div className="ag-campo">
                        <label htmlFor="fNombre">Nombre que se muestra</label>
                        <input className="ag-input" id="fNombre" maxLength={255} autoComplete="off" placeholder="Ej. Servicios públicos"
                            value={nombre} autoFocus={!!fila} onChange={(e) => setNombre(e.target.value)} />
                    </div>
                </div>
                <div className="ag-campo">
                    <label htmlFor="fCuentasInput">Cuentas exactas que se suman</label>
                    <CampoEtiquetas id="fCuentasInput" valores={cuentas} setValores={setCuentas} inputMode="numeric"
                        placeholder="Escribe una cuenta y pulsa Enter (o pega varias)" pendiente={pendCuentas} setPendiente={setPendCuentas} />
                </div>
                <div className="ag-campo">
                    <label htmlFor="fPrefijosInput">Sumar todas las cuentas que empiezan por</label>
                    <CampoEtiquetas id="fPrefijosInput" valores={prefijos} setValores={setPrefijos} prefijo inputMode="numeric"
                        placeholder="Ej. 5230 y Enter" pendiente={pendPrefijos} setPendiente={setPendPrefijos} />
                </div>
                <div className="ag-prev" aria-live="polite">
                    <div className="ag-prev-head">
                        <span id="prevResumen">{resumen}</span>
                        <span id="prevCargando" hidden={!previa.cargando}>Buscando…</span>
                    </div>
                    <div className="ag-prev-lista" id="prevLista">{lista}</div>
                </div>
            </div>
            <div className="ag-dlg-foot">
                <button type="button" className="ag-btn" onClick={alCerrar}>Cancelar</button>
                <button type="submit" className="ag-btn ag-btn-primary" id="guardarBtn" disabled={guardando}>
                    <Icono nombre="save" /> Guardar
                </button>
            </div>
        </form>
    );
}

export default function AgrupacionCuentas() {
    const [filas, setFilas] = useState(null);
    const [ordenVacia, setOrdenVacia] = useState(false);
    const [buscar, setBuscar] = useState('');
    const [filtro, setFiltro] = useState('todas');
    const [editor, setEditor] = useState(null);           // {fila} o {fila: null} para una nueva
    const [aEliminar, setAEliminar] = useState(null);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [aviso, avisar] = useAviso(4000);

    useEffect(() => {
        api(URL_DATOS).then((d) => {
            setFilas(d.filas);
            setOrdenVacia(d.orden_vacia);
        }).catch((e) => {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else avisar(e.message, 'error');
        });
    }, [avisar]);

    if (sinPermiso) return <ErrorPermiso />;

    const q = normalizar(buscar);
    const visibles = (filas || []).filter((f) => {
        const agrupa = f.cuentas.length || f.prefijos.length;
        if (filtro === 'agrupan' && !agrupa) return false;
        if (filtro === 'nombre' && agrupa) return false;
        if (!q) return true;
        return normalizar([f.codigo, f.nombre, f.nombre_orden, ...f.cuentas, ...f.prefijos].join(' ')).includes(q);
    });

    const eliminar = async () => {
        try {
            const r = await enviarAjuste(URLS.eliminar, { id: aEliminar.id });
            setFilas(r.filas);
            avisar(r.msg);
        } catch (e) {
            avisar(e.message, 'error');
        }
        setAEliminar(null);
    };

    const sumaEliminar = aEliminar && (aEliminar.cuentas.length || aEliminar.prefijos.length);

    return (
        <LayoutPresupuesto titulo="Agrupación de cuentas"
            estilos={[cssPresupuesto('ajustes_editor.css'), cssPresupuesto('agrupacion_cuentas.css')]}>
            <div className="ag-wrap">
                <h1 className="ag-title"><Icono nombre="merge_type" /> Agrupación de cuentas</h1>
                <p className="ag-sub">
                    Cada fila del Consolidado, Presupuestado y Comparativo: su nombre y qué cuentas contables se suman en ella.
                    Los cambios se aplican la próxima vez que se abran esas tablas.
                </p>

                <details className="ag-card ag-ayuda">
                    <summary><Icono nombre="help_outline" /> Cómo funciona</summary>
                    <ul>
                        <li><b>Cuentas exactas:</b> se suman solo esas cuentas. Ej.: la fila <code>54100207_54100211</code> suma 54100207, 54100208…</li>
                        <li><b>Empiezan por:</b> se suman todas las cuentas que empiezan con ese número. Ej.: <code>5230</code> suma 5230, 523005, 52300501…</li>
                        <li>Si una cuenta está como exacta en una fila y también empieza por el prefijo de otra, gana la exacta. Entre prefijos gana el más largo.</li>
                        <li>Una fila sin cuentas ni prefijos solo le pone nombre a esa fila (ej. <code>AT-00003</code> → Convenio Elanco).</li>
                        <li>No se agrupan las cuentas que empiezan por 4 ni las cuentas clave (ventas y costo de ventas).
                            Las filas <code>5</code>, <code>5105</code>, <code>5405</code>, <code>6</code>, <code>7</code> y <code>8</code> salen de reglas por centro de costo
                            y destino que siguen fijas; aquí solo se cambia su nombre.</li>
                        <li>El <b>código de la fila</b> se puede cambiar en las filas que suman cuentas, manteniendo sus dos primeros dígitos
                            (las tablas arman los subtotales con ellos). No se puede en las filas que solo ponen nombre ni en las que usan
                            las reglas fijas o los subtotales (<code>5</code>, <code>5105</code>, <code>5405</code>, <code>5230</code>, <code>5415</code>, <code>615035</code>…).</li>
                        <li>El nombre es el mismo que en <Link to={ORDEN}>Orden de cuentas</Link>: si lo cambias en una de las dos pantallas, se cambia en la otra.</li>
                    </ul>
                </details>

                <div className="ag-aviso" id="avisoOrden" hidden={!ordenVacia}>
                    <Icono nombre="info" />
                    <span>Orden de cuentas está vacío y las tablas usan el orden por defecto: una fila nueva no aparecerá hasta que pulses
                        <b> Sincronizar</b> en <Link to={ORDEN}>Orden de cuentas</Link>.</span>
                </div>

                <div className="ag-barra">
                    <div className="ag-filtros">
                        <input type="search" className="ag-input" id="buscar" placeholder="Buscar código, nombre o cuenta…" aria-label="Buscar"
                            value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                        <select className="ag-select" id="filtro" aria-label="Filtrar" value={filtro} onChange={(e) => setFiltro(e.target.value)}>
                            <option value="todas">Todas las filas</option>
                            <option value="agrupan">Que suman cuentas</option>
                            <option value="nombre">Solo nombre</option>
                        </select>
                    </div>
                    <button type="button" className="ag-btn ag-btn-primary" id="nuevaBtn" onClick={() => setEditor({ fila: null })} disabled={!filas}>
                        <Icono nombre="add" /> Nueva fila
                    </button>
                </div>

                <div className="ag-card">
                    <table className="ag-table">
                        <thead><tr><th style={{ width: 190 }}>Código de la fila</th><th>Nombre</th><th>Qué suma</th><th /></tr></thead>
                        <tbody id="cuerpo">
                            {filas && (visibles.length ? visibles.map((f) => (
                                <tr key={f.id}>
                                    <td><span className="ag-cod">{f.codigo}</span></td>
                                    <td>
                                        <div className="ag-nombre">{f.nombre}</div>
                                        {f.nombre_orden && (
                                            <div className="ag-nota" title="Ese nombre tiene prioridad en las tablas">
                                                <Icono nombre="info" />{`En Orden de cuentas se muestra como «${f.nombre_orden}»`}
                                            </div>
                                        )}
                                    </td>
                                    <td><Chips fila={f} /></td>
                                    <td className="ag-acciones">
                                        <button type="button" className="ag-icono" title="Editar" aria-label={`Editar ${f.codigo}`}
                                            onClick={() => setEditor({ fila: f })}><Icono nombre="edit" /></button>
                                        <button type="button" className="ag-icono" title="Eliminar" aria-label={`Eliminar ${f.codigo}`}
                                            onClick={() => setAEliminar(f)}><Icono nombre="delete" /></button>
                                    </td>
                                </tr>
                            )) : (
                                <tr><td colSpan={4} className="ag-vacio">Ninguna fila coincide con la búsqueda.</td></tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>

            <Dialogo abierto={!!editor} alCerrar={() => setEditor(null)} etiqueta="editorTitulo">
                {editor && (
                    <Editor fila={editor.fila} alCerrar={() => setEditor(null)} alGuardar={(r) => {
                        setFilas(r.filas);
                        setOrdenVacia(r.orden_vacia);
                        setEditor(null);
                        avisar(r.msg);
                    }} />
                )}
            </Dialogo>

            <Dialogo abierto={!!aEliminar} alCerrar={() => setAEliminar(null)} etiqueta="confTitulo"
                style={{ width: 'min(440px, calc(100vw - 32px))' }}>
                {aEliminar && (
                    <div className="ag-dlg">
                        <div className="ag-dlg-head"><h2 id="confTitulo">Eliminar fila</h2></div>
                        <div className="ag-dlg-body">
                            <p id="confTexto" style={{ margin: 0, lineHeight: 1.5 }}>
                                ¿Eliminar la fila <b>{`${aEliminar.codigo} · ${aEliminar.nombre}`}</b>?{' '}
                                {sumaEliminar
                                    ? 'Las cuentas que sumaba volverán a salir cada una por separado (si no aparecen, usa Sincronizar en Orden de cuentas).'
                                    : 'La fila volverá a mostrar el nombre contable.'}
                            </p>
                        </div>
                        <div className="ag-dlg-foot">
                            <button type="button" className="ag-btn" onClick={() => setAEliminar(null)}>Cancelar</button>
                            <button type="button" className="ag-btn ag-btn-peligro" id="confBtn" onClick={eliminar}>
                                <Icono nombre="delete" /> Eliminar
                            </button>
                        </div>
                    </div>
                )}
            </Dialogo>

            <div className={`ag-toast ${aviso.tipo}${aviso.visible ? ' visible' : ''}`} id="toast" role="status" aria-live="polite">
                {aviso.texto}
            </div>
        </LayoutPresupuesto>
    );
}
