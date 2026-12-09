import { useEffect, useMemo, useState } from 'react';
import { ErrorApi, api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Icono, cssPresupuesto, normalizar, useAviso } from './comun.jsx';

/** Ajustes → Asignación de presupuestos (antes ajustes/asignaciones.html). Solo el aprobador. */
const URL_DATOS = '/api/presupuesto/ajustes/asignaciones/';
const URL_GUARDAR = '/presupuesto/ajustes/asignaciones/guardar/';

const nombreUsuario = (u) => u.nombre || u.username;

function agrupar(asignaciones, clave, valor) {
    const mapa = {};
    asignaciones.forEach((a) => { (mapa[a[clave]] ||= []).push(a[valor]); });
    return mapa;
}

/** Select + botón "Asignar" (el botón se habilita al elegir una opción). */
function ControlAsignar({ etiqueta, vacio, opciones, alAsignar }) {
    const [valor, setValor] = useState('');
    const [enviando, setEnviando] = useState(false);
    return (
        <div className="as-asignar">
            <select className="as-select" aria-label={etiqueta} value={valor} onChange={(e) => setValor(e.target.value)}>
                <option value="">{vacio}</option>
                {opciones}
            </select>
            <button type="button" className="as-btn as-btn-primary" disabled={!valor || enviando}
                onClick={async () => {
                    setEnviando(true);
                    await alAsignar(valor);
                    setEnviando(false);
                    setValor('');
                }}>
                <Icono nombre="add" />Asignar
            </button>
        </div>
    );
}

function Chip({ texto, titulo, alQuitar }) {
    return (
        <span className="as-chip">
            {texto}
            <button type="button" title={titulo} aria-label={titulo} onClick={alQuitar}><Icono nombre="close" /></button>
        </span>
    );
}

function Kpi({ numero, texto, alerta }) {
    return (
        <div className={`as-kpi${alerta ? ' alerta' : ''}`}>
            <div className="as-kpi-num">{numero}</div>
            <div className="as-kpi-txt">{texto}</div>
        </div>
    );
}

export default function Asignaciones() {
    const [datos, setDatos] = useState(null);
    const [asignaciones, setAsignaciones] = useState([]);
    const [pestana, setPestana] = useState('usuarios');
    const [buscar, setBuscar] = useState('');
    const [filtro, setFiltro] = useState('todos');
    const [sinPermiso, setSinPermiso] = useState(false);
    const [aviso, avisar] = useAviso();

    useEffect(() => {
        api(URL_DATOS).then((d) => {
            setDatos(d);
            setAsignaciones(d.asignaciones);
        }).catch((e) => {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else avisar(e.message, 'error');
        });
    }, [avisar]);

    const { presPorClave, usrPorId } = useMemo(() => ({
        presPorClave: Object.fromEntries((datos?.presupuestos || []).map((p) => [p.clave, p])),
        usrPorId: Object.fromEntries((datos?.usuarios || []).map((u) => [u.id, u])),
    }), [datos]);

    if (sinPermiso) return <ErrorPermiso />;

    const guardar = async (usuario, presupuesto, accion) => {
        try {
            const r = await api(URL_GUARDAR, { metodo: 'POST', json: { usuario, presupuesto, accion } });
            if (!r.ok) throw new Error(r.msg || 'No se pudo guardar');
            setAsignaciones(r.asignaciones);
            avisar(r.msg);
        } catch (e) {
            avisar(e.message || 'Error de conexión', 'error');
        }
    };

    const copiar = async () => {
        try {
            await navigator.clipboard.writeText(datos.url_unica);
        } catch {
            const campo = document.getElementById('urlUnica');
            campo.select();
            document.execCommand('copy');
        }
        avisar('Enlace copiado 📋');
    };

    const usuarios = datos?.usuarios || [];
    const presupuestos = datos?.presupuestos || [];
    const pu = agrupar(asignaciones, 'usuario', 'presupuesto');
    const pp = agrupar(asignaciones, 'presupuesto', 'usuario');
    const normales = usuarios.filter((u) => !u.aprobador);
    const sinPres = normales.filter((u) => !pu[u.id]).length;
    const presSin = presupuestos.filter((p) => !pp[p.clave]).length;
    const q = normalizar(buscar);
    const esU = pestana === 'usuarios';

    const opcionesPresupuestos = (yaTiene) => {
        const grupos = {};
        presupuestos.forEach((p) => {
            if (!yaTiene.includes(p.clave)) (grupos[p.grupo] ||= []).push(p);
        });
        return Object.entries(grupos).map(([grupo, lista]) => (
            <optgroup key={grupo} label={grupo}>
                {lista.map((p) => <option key={p.clave} value={p.clave}>{p.label}</option>)}
            </optgroup>
        ));
    };
    const opcionesUsuarios = (yaEstan) => usuarios.filter((u) => !yaEstan.includes(u.id)).map((u) => (
        <option key={u.id} value={u.id}>{u.nombre ? `${u.nombre} (${u.username})` : u.username}</option>
    ));

    const filasUsuarios = usuarios.filter((u) => {
        const suyos = pu[u.id] || [];
        if (filtro === 'sin' && (suyos.length || u.aprobador)) return false;
        if (filtro === 'con' && !suyos.length) return false;
        if (!q) return true;
        return normalizar([u.username, u.nombre, u.email, ...suyos.map((c) => presPorClave[c]?.label)].join(' ')).includes(q);
    });
    const filasPresupuestos = presupuestos.filter((p) => {
        const ids = pp[p.clave] || [];
        if (filtro === 'sin' && ids.length) return false;
        if (filtro === 'con' && !ids.length) return false;
        if (!q) return true;
        return normalizar([p.label, p.grupo, ...ids.map((id) => usrPorId[id]?.username),
            ...ids.map((id) => usrPorId[id]?.nombre)].join(' ')).includes(q);
    });

    return (
        <LayoutPresupuesto titulo="Asignación de presupuestos" estilos={[cssPresupuesto('asignaciones.css')]}>
            <div className="as-wrap">
                <h1 className="as-title"><Icono nombre="manage_accounts" /> Asignación de presupuestos</h1>
                <p className="as-sub">
                    Define qué presupuesto llena cada usuario. Con esto todos usan <b>el mismo enlace</b>: al iniciar sesión,
                    cada uno llega a su plantilla. Un usuario sin asignación no puede entrar a ningún presupuesto.
                </p>

                <div className="as-card">
                    <div className="as-url">
                        <label className="as-url-label" htmlFor="urlUnica"><Icono nombre="link" /> Enlace único para todos</label>
                        <input id="urlUnica" type="text" readOnly value={datos?.url_unica || ''} />
                        <button type="button" className="as-btn as-btn-primary" id="copiarUrl" onClick={copiar} disabled={!datos}>
                            <Icono nombre="content_copy" /> Copiar
                        </button>
                    </div>
                    <div className="as-url-nota">
                        Si el usuario tiene un solo presupuesto entra directo; si tiene varios, elige; si su plazo ya cerró, ve el aprobado en solo lectura.
                        Los aprobadores van al dashboard.
                    </div>
                </div>

                <div className="as-resumen" id="resumen" aria-live="polite">
                    {datos && (
                        <>
                            <Kpi numero={normales.length} texto="usuarios activos (sin contar aprobadores)" />
                            <Kpi numero={sinPres} texto="usuarios sin presupuesto asignado" alerta={sinPres > 0} />
                            <Kpi numero={presupuestos.length - presSin} texto={`de ${presupuestos.length} presupuestos tienen responsable`} />
                            <Kpi numero={presSin} texto="presupuestos sin ningún usuario" alerta={presSin > 0} />
                        </>
                    )}
                </div>

                <div className="as-barra">
                    <div className="as-tabs" role="tablist" aria-label="Ver asignaciones">
                        <button type="button" className="as-tab" role="tab" id="tabUsuarios" aria-controls="panelUsuarios"
                            aria-selected={esU} onClick={() => setPestana('usuarios')}>
                            <Icono nombre="group" /> Por usuario
                        </button>
                        <button type="button" className="as-tab" role="tab" id="tabPresupuestos" aria-controls="panelPresupuestos"
                            aria-selected={!esU} onClick={() => setPestana('presupuestos')}>
                            <Icono nombre="folder_shared" /> Por presupuesto
                        </button>
                    </div>
                    <div className="as-filtros">
                        <input type="search" className="as-input" id="buscar" placeholder="Buscar usuario o presupuesto…"
                            aria-label="Buscar" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                        <select className="as-select" id="filtro" aria-label="Filtrar" value={filtro} onChange={(e) => setFiltro(e.target.value)}>
                            <option value="todos">Todos</option>
                            <option value="sin">{esU ? 'Sin presupuesto' : 'Sin usuario'}</option>
                            <option value="con">{esU ? 'Con presupuesto' : 'Con usuario'}</option>
                        </select>
                    </div>
                </div>

                <div className="as-card" style={{ padding: '6px 10px' }}>
                    <div id="panelUsuarios" role="tabpanel" aria-labelledby="tabUsuarios" hidden={!esU}>
                        <table className="as-table">
                            <thead><tr>
                                <th className="as-col-quien">Usuario</th><th>Presupuestos asignados</th><th className="as-col-accion">Asignar presupuesto</th>
                            </tr></thead>
                            <tbody id="cuerpoUsuarios">
                                {datos && (filasUsuarios.length ? filasUsuarios.map((u) => {
                                    const suyos = pu[u.id] || [];
                                    let chips;
                                    if (suyos.length) {
                                        chips = (
                                            <div className="as-chips">
                                                {suyos.map((c) => (
                                                    <Chip key={c} texto={presPorClave[c].label} titulo={`Quitar ${presPorClave[c].label} a ${u.username}`}
                                                        alQuitar={() => guardar(u.id, c, 'quitar')} />
                                                ))}
                                            </div>
                                        );
                                    } else if (u.aprobador) {
                                        chips = <span className="as-implicito">Va al dashboard (ve todas las áreas)</span>;
                                    } else {
                                        chips = <span className="as-ninguno"><Icono nombre="error_outline" />Sin presupuesto</span>;
                                    }
                                    const meta = [u.nombre ? u.username : null,
                                        u.ultimo_ingreso ? `último ingreso ${u.ultimo_ingreso}` : 'nunca ha ingresado'].filter(Boolean).join(' · ');
                                    return (
                                        <tr key={u.id}>
                                            <td>
                                                <div className="as-nombre">
                                                    {nombreUsuario(u)}
                                                    {u.aprobador && (
                                                        <span className="as-badge" title="Entra al dashboard y a todos los presupuestos por área">Aprobador</span>
                                                    )}
                                                </div>
                                                <div className="as-meta">{meta}</div>
                                            </td>
                                            <td>{chips}</td>
                                            <td>
                                                <ControlAsignar key={suyos.join(',')} etiqueta={`Presupuesto para ${u.username}`}
                                                    vacio="Elige un presupuesto…" opciones={opcionesPresupuestos(suyos)}
                                                    alAsignar={(clave) => guardar(u.id, clave, 'asignar')} />
                                            </td>
                                        </tr>
                                    );
                                }) : (
                                    <tr><td colSpan={3} className="as-vacio">Ningún usuario coincide con la búsqueda.</td></tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    <div id="panelPresupuestos" role="tabpanel" aria-labelledby="tabPresupuestos" hidden={esU}>
                        <table className="as-table">
                            <thead><tr>
                                <th className="as-col-quien">Presupuesto</th><th>Usuarios que lo llenan</th><th className="as-col-accion">Agregar usuario</th>
                            </tr></thead>
                            <tbody id="cuerpoPresupuestos">
                                {datos && (filasPresupuestos.length ? filasPresupuestos.map((p) => {
                                    const ids = pp[p.clave] || [];
                                    return (
                                        <tr key={p.clave}>
                                            <td><div className="as-nombre">{p.label}</div><div className="as-meta">{p.grupo}</div></td>
                                            <td>
                                                {ids.length ? (
                                                    <div className="as-chips">
                                                        {ids.map((id) => (
                                                            <Chip key={id} texto={usrPorId[id].username} titulo={`Quitar ${p.label} a ${usrPorId[id].username}`}
                                                                alQuitar={() => guardar(id, p.clave, 'quitar')} />
                                                        ))}
                                                    </div>
                                                ) : (
                                                    <span className="as-ninguno"><Icono nombre="error_outline" />Nadie lo tiene asignado</span>
                                                )}
                                            </td>
                                            <td>
                                                <ControlAsignar key={ids.join(',')} etiqueta={`Usuario para ${p.label}`}
                                                    vacio="Elige un usuario…" opciones={opcionesUsuarios(ids)}
                                                    alAsignar={(id) => guardar(Number(id), p.clave, 'asignar')} />
                                            </td>
                                        </tr>
                                    );
                                }) : (
                                    <tr><td colSpan={3} className="as-vacio">Ningún presupuesto coincide con la búsqueda.</td></tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>

            <div className={`as-toast ${aviso.tipo}${aviso.visible ? ' visible' : ''}`} id="toast" role="status" aria-live="polite">
                {aviso.texto}
            </div>
        </LayoutPresupuesto>
    );
}
