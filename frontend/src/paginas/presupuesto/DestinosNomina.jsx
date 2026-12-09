import { useEffect, useRef, useState } from 'react';
import { ErrorApi, api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Icono, cssPresupuesto, normalizar } from './comun.jsx';

/**
 * Ajustes → Destinos de nómina (antes ajustes/destinos_nomina.html). Solo el aprobador.
 * Dos secciones que se guardan por separado, como los dos formularios de la plantilla:
 * cada una envía solo sus campos (destino::<persona>||<área> o comercial::<persona>).
 */
const URL_API = '/api/presupuesto/ajustes/destinos-nomina/';
const plural = (n) => (n === 1 ? '' : 's');

/** Filas y campos de cada sección a partir de la respuesta del API. */
function armar(datos) {
    const codcosto = datos.personas.map((p) => ({
        id: p.persona,
        persona: p,
        buscar: normalizar([p.nombre, p.cedula, p.cargo, ...p.partes.map((x) => x.area)].join(' ')),
        partes: p.partes.map((parte) => ({ ...parte, campo: `destino::${p.persona}${datos.separador}${parte.area_clave}` })),
    }));
    const comerciales = datos.comerciales.map((p) => ({
        id: p.persona,
        persona: p,
        buscar: normalizar([p.nombre, p.cedula, p.cargo, ...p.areas, ...p.centros].join(' ')),
        partes: [{ campo: `${datos.prefijo_comercial}${p.persona}`, destino: p.destino }],
    }));
    const valores = {};
    [...codcosto, ...comerciales].forEach((f) => f.partes.forEach((x) => { valores[x.campo] = x.destino || ''; }));
    return { codcosto, comerciales, valores };
}

function SelectDestino({ campo, valor, opciones, etiqueta, onChange }) {
    const conocido = !valor || opciones.some((o) => o.codigo === valor);
    return (
        <select name={campo} className={`pl-input dn-destino${valor ? '' : ' dn-vacio-sel'}`} aria-label={etiqueta}
            value={valor} onChange={(e) => onChange(campo, e.target.value)}>
            <option value="">— Sin destino —</option>
            {!conocido && <option value={valor}>{`${valor} (ya no está en la lista)`}</option>}
            {opciones.map((o) => <option key={o.codigo} value={o.codigo}>{o.codigo}{o.nombre ? ` · ${o.nombre}` : ''}</option>)}
        </select>
    );
}

function Persona({ p }) {
    return (
        <td>
            <div className="dn-nombre">{p.nombre || '(sin nombre)'}</div>
            <div className="pl-auto">{p.cedula ? `CC ${p.cedula}` : 'Sin cédula'}</div>
        </td>
    );
}

/**
 * Una sección: buscar, solo pendientes, destino masivo para las seleccionadas, tabla y guardar.
 * `celdas(fila, select)` pinta las columnas propias de la sección.
 */
function Seccion({
    filas, valores, setValor, opciones, cambios, guardando, alGuardar,
    textoFalta, textoOk, placeholderBuscar, etiquetaMasivo, idBuscar, idMasivo, cabecera, celdas, claseTabla, textoGuardar,
}) {
    const [buscar, setBuscar] = useState('');
    const [soloFaltan, setSoloFaltan] = useState(false);
    const [masivo, setMasivo] = useState('');
    const [seleccion, setSeleccion] = useState(() => new Set());
    const todasRef = useRef(null);

    const completa = (f) => f.partes.every((x) => valores[x.campo]);
    const q = normalizar(buscar.trim());
    const visibles = filas.filter((f) => !(q && !f.buscar.includes(q)) && !(soloFaltan && completa(f)));
    const elegidas = visibles.filter((f) => seleccion.has(f.id));
    const faltan = filas.filter((f) => !completa(f)).length;
    const total = filas.length;

    useEffect(() => {
        if (todasRef.current) todasRef.current.indeterminate = elegidas.length > 0 && elegidas.length < visibles.length;
    });

    const marcar = (id, si) => setSeleccion((s) => {
        const nueva = new Set(s);
        if (si) nueva.add(id);
        else nueva.delete(id);
        return nueva;
    });

    const aplicar = () => {
        elegidas.forEach((f) => f.partes.forEach((x) => setValor(x.campo, masivo)));
        setSeleccion((s) => {
            const nueva = new Set(s);
            elegidas.forEach((f) => nueva.delete(f.id));
            return nueva;
        });
    };

    const select = (parte, etiqueta) => (
        <SelectDestino campo={parte.campo} valor={valores[parte.campo] || ''} opciones={opciones} etiqueta={etiqueta} onChange={setValor} />
    );

    return (
        <>
            <div className={`dn-resumen ${faltan ? 'dn-resumen--falta' : 'dn-resumen--ok'}`} role="status">
                <Icono nombre={faltan ? 'error_outline' : 'check_circle'} />
                <span>{faltan ? textoFalta(faltan, total) : textoOk(total)}</span>
            </div>

            <form method="post" onSubmit={(e) => {
                e.preventDefault();
                alGuardar(Object.fromEntries(filas.flatMap((f) => f.partes.map((x) => [x.campo, valores[x.campo] || '']))));
            }}>
                <div className="pl-card pl-todas">
                    <div>
                        <label htmlFor={idBuscar}>Buscar</label>
                        <input type="search" id={idBuscar} className="pl-input" placeholder={placeholderBuscar} autoComplete="off"
                            value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                    </div>
                    <label className="dn-check">
                        <input type="checkbox" checked={soloFaltan} onChange={(e) => setSoloFaltan(e.target.checked)} /> Solo pendientes
                    </label>
                    <div className="dn-masivo">
                        <label htmlFor={idMasivo}>{etiquetaMasivo}</label>
                        <div className="dn-masivo-fila">
                            <select id={idMasivo} className="pl-input" value={masivo} onChange={(e) => setMasivo(e.target.value)}>
                                <option value="">— Elegir —</option>
                                {opciones.map((o) => <option key={o.codigo} value={o.codigo}>{o.codigo}{o.nombre ? ` · ${o.nombre}` : ''}</option>)}
                            </select>
                            <button type="button" className="pl-btn" disabled={!elegidas.length || !masivo} onClick={aplicar}>
                                <Icono nombre="done_all" /> Aplicar ({elegidas.length})
                            </button>
                        </div>
                    </div>
                </div>

                <div className="pl-card">
                    <table className={`pl-table dn-table ${claseTabla}`.trim()}>
                        <thead>
                            <tr>
                                <th className="dn-col-check">
                                    <input type="checkbox" ref={todasRef} aria-label="Seleccionar todas las visibles"
                                        checked={visibles.length > 0 && elegidas.length === visibles.length}
                                        onChange={(e) => setSeleccion((s) => {
                                            const nueva = new Set(s);
                                            visibles.forEach((f) => (e.target.checked ? nueva.add(f.id) : nueva.delete(f.id)));
                                            return nueva;
                                        })} />
                                </th>
                                {cabecera}
                            </tr>
                        </thead>
                        <tbody>
                            {visibles.map((f) => (
                                <tr key={f.id} className={`dn-fila${completa(f) ? '' : ' dn-falta'}`}>
                                    <td className="dn-col-check">
                                        <input type="checkbox" className="dn-sel" aria-label={`Seleccionar ${f.persona.nombre}`}
                                            checked={seleccion.has(f.id)} onChange={(e) => marcar(f.id, e.target.checked)} />
                                    </td>
                                    {celdas(f, select)}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    {!visibles.length && <p className="dn-sin-resultados">Ninguna persona coincide con la búsqueda.</p>}
                    <div className="pl-acciones">
                        {cambios && <span className="dn-cambios">Hay cambios sin guardar</span>}
                        <button type="submit" className="pl-btn pl-btn-primary" disabled={guardando}>
                            <Icono nombre="save" /> {textoGuardar}
                        </button>
                    </div>
                </div>
            </form>
        </>
    );
}

export default function DestinosNomina() {
    const [datos, setDatos] = useState(null);
    const [filas, setFilas] = useState({ codcosto: [], comerciales: [] });
    const [valores, setValores] = useState({});
    const [cambios, setCambios] = useState({ codcosto: false, comerciales: false });
    const [guardando, setGuardando] = useState(false);
    const [guardado, setGuardado] = useState(false);
    const [errores, setErrores] = useState([]);
    const [error, setError] = useState('');
    const [sinPermiso, setSinPermiso] = useState(false);

    /** Pinta la respuesta; `conservar` son valores sin guardar de la otra sección que no se pierden. */
    const mostrar = (respuesta, conservar = {}) => {
        const armado = armar(respuesta);
        setDatos(respuesta);
        setFilas({ codcosto: armado.codcosto, comerciales: armado.comerciales });
        setValores({ ...armado.valores, ...conservar });
    };

    useEffect(() => {
        api(URL_API).then((r) => mostrar(r)).catch((e) => {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else setError(e.message);
        });
    }, []);

    const hayCambios = cambios.codcosto || cambios.comerciales;
    useEffect(() => {
        if (!hayCambios) return undefined;
        const avisar = (e) => {
            e.preventDefault();
            e.returnValue = '';
        };
        window.addEventListener('beforeunload', avisar);
        return () => window.removeEventListener('beforeunload', avisar);
    }, [hayCambios]);

    if (sinPermiso) return <ErrorPermiso />;

    const setValorDe = (seccion) => (campo, valor) => {
        setValores((v) => ({ ...v, [campo]: valor }));
        setCambios((c) => ({ ...c, [seccion]: true }));
        setGuardado(false);
    };

    const guardar = (seccion) => async (campos) => {
        setGuardando(true);
        setGuardado(false);
        setErrores([]);
        try {
            const respuesta = await api(URL_API, { metodo: 'POST', json: campos });
            const otra = seccion === 'codcosto' ? 'comerciales' : 'codcosto';
            const conservar = cambios[otra]
                ? Object.fromEntries(filas[otra].flatMap((f) => f.partes.map((x) => [x.campo, valores[x.campo]])))
                : {};
            mostrar(respuesta, conservar);
            setCambios((c) => ({ ...c, [seccion]: false }));
            setGuardado(true);
        } catch (e) {
            setErrores(e.datos?.errores || [e.message]);
        } finally {
            setGuardando(false);
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
    };

    const codcosto = datos?.codcosto || '';

    return (
        <LayoutPresupuesto titulo="Destinos de nómina"
            estilos={[cssPresupuesto('plazos_edicion.css'), cssPresupuesto('destinos_nomina.css')]}>
            <div className="pl-wrap dn-wrap">
                <h1 className="pl-title"><Icono nombre="call_split" /> Destinos de nómina</h1>

                {datos && (
                    <nav className="dn-nav" aria-label="Secciones">
                        <a href="#codcosto" className="dn-nav-item">
                            <Icono nombre="account_tree" /> Centro de costo {codcosto}
                            {datos.sin_destino > 0 && <span className="dn-nav-badge">{datos.sin_destino}</span>}
                        </a>
                        <a href="#comerciales" className="dn-nav-item">
                            <Icono nombre="storefront" /> Cargos comerciales
                            {datos.comerciales_sin_destino > 0 && <span className="dn-nav-badge">{datos.comerciales_sin_destino}</span>}
                        </a>
                    </nav>
                )}

                {guardado && <div className="pl-aviso pl-ok" role="status">Destinos guardados ✅</div>}
                {errores.length > 0 && (
                    <div className="pl-aviso pl-error" role="alert">No se guardó nada: {errores.join(' · ')}</div>
                )}
                {error && <div className="pl-aviso pl-error" role="alert">{error}</div>}

                {datos && (
                    <>
                        <section className="dn-seccion" id="codcosto">
                            <h2 className="dn-h2"><Icono nombre="account_tree" /> Centro de costo {codcosto}</h2>
                            <p className="pl-sub">
                                La nómina con centro de costo <b>{codcosto}</b> necesita <b>destino</b> antes de subirla a Cuenta 5.
                                El reparto <b>sale de la distribución de nómina</b>: si una persona está repartida entre varias áreas
                                (p. ej. 5 % Asistencia técnica propia y 5 % Asistencia técnica convenio), aquí aparece cada una de sus
                                áreas con {codcosto} y se elige el destino de cada una. Mientras a alguna le falte,{' '}
                                <b>la subida de nómina queda bloqueada</b>.
                            </p>
                            {!filas.codcosto.length ? (
                                <div className="pl-card dn-vacio">
                                    <Icono nombre="check_circle" />
                                    No hay nómina con centro de costo {codcosto}. No hace falta asignar destinos.
                                </div>
                            ) : (
                                <Seccion
                                    filas={filas.codcosto} valores={valores} setValor={setValorDe('codcosto')} opciones={datos.opciones}
                                    cambios={cambios.codcosto} guardando={guardando} alGuardar={guardar('codcosto')}
                                    textoFalta={(n, t) => `${n} de ${t} persona${plural(t)} con áreas sin destino`}
                                    textoOk={(t) => `Las ${t} persona${plural(t)} tienen destino en todas sus áreas`}
                                    placeholderBuscar="Nombre, cédula, cargo, área…" idBuscar="dnBuscar" idMasivo="dnDestinoMasivo"
                                    etiquetaMasivo="Destino para todas las áreas de las seleccionadas" claseTabla=""
                                    textoGuardar="Guardar destinos"
                                    cabecera={(
                                        <>
                                            <th>Persona</th><th>Cargo</th>
                                            <th colSpan={2}>Áreas con {codcosto} (porcentaje de la distribución de nómina) y su destino</th>
                                        </>
                                    )}
                                    celdas={(f, select) => (
                                        <>
                                            <Persona p={f.persona} />
                                            <td>{f.persona.cargo || '—'}</td>
                                            <td colSpan={2} className="dn-partes-celda">
                                                {f.partes.map((parte) => (
                                                    <div className="dn-parte" key={parte.campo}>
                                                        <div className="dn-parte-area">
                                                            <span className="dn-pct-chip" title={parte.porcentaje === null
                                                                ? 'La persona no tiene distribución: todo su costo está en esta área'
                                                                : 'Porcentaje de la distribución de nómina'}>
                                                                {parte.porcentaje === null ? '100 %'
                                                                    : `${parte.porcentaje.toLocaleString('es-CO', { maximumFractionDigits: 2 })} %`}
                                                            </span>
                                                            <span className="dn-area-nombre">{parte.area}</span>
                                                            {parte.centros?.length > 0 && <div className="pl-auto">{parte.centros.join(', ')}</div>}
                                                        </div>
                                                        {select(parte, `Destino de ${f.persona.nombre} en ${parte.area}`)}
                                                    </div>
                                                ))}
                                                {f.persona.distribuida && (
                                                    <div className="dn-nota">El resto de su distribución va a otros centros de costo y no necesita destino.</div>
                                                )}
                                            </td>
                                        </>
                                    )}
                                />
                            )}
                        </section>

                        <section className="dn-seccion" id="comerciales">
                            <h2 className="dn-h2"><Icono nombre="storefront" /> Cargos comerciales</h2>
                            <p className="pl-sub">
                                Personas con cargo <b>asesor comercial</b>, <b>auxiliar comercial</b> o <b>asistente técnico comercial</b>.
                                Elige su destino (<b>VT-00001</b> a <b>VT-00027</b>): al subir la nómina a Cuenta 5 va en el destino de
                                sus registros. Los de centro de costo {codcosto} siguen llevando el destino de su área (sección de arriba).
                            </p>
                            {!filas.comerciales.length ? (
                                <div className="pl-card dn-vacio dn-vacio--info">
                                    <Icono nombre="info" />
                                    No hay personas con cargo comercial en el presupuesto de nómina.
                                </div>
                            ) : (
                                <Seccion
                                    filas={filas.comerciales} valores={valores} setValor={setValorDe('comerciales')}
                                    opciones={datos.opciones_comercial}
                                    cambios={cambios.comerciales} guardando={guardando} alGuardar={guardar('comerciales')}
                                    textoFalta={(n, t) => `${n} de ${t} persona${plural(t)} sin destino`}
                                    textoOk={(t) => `Las ${t} persona${plural(t)} tienen destino`}
                                    placeholderBuscar="Nombre, cédula, cargo, área, centro…" idBuscar="dnBuscarCom" idMasivo="dnMasivoCom"
                                    etiquetaMasivo="Destino para las seleccionadas" claseTabla="dn-table--com"
                                    textoGuardar="Guardar destinos comerciales"
                                    cabecera={<><th>Persona</th><th>Cargo</th><th>Área · centro</th><th className="dn-col-destino">Destino</th></>}
                                    celdas={(f, select) => (
                                        <>
                                            <Persona p={f.persona} />
                                            <td><span className="dn-cargo-chip">{f.persona.cargo}</span></td>
                                            <td>
                                                <div className="dn-area-nombre">{f.persona.areas.join(', ') || '—'}</div>
                                                {f.persona.centros.length > 0 && <div className="pl-auto">{f.persona.centros.join(', ')}</div>}
                                            </td>
                                            <td className="dn-col-destino">{select(f.partes[0], `Destino de ${f.persona.nombre}`)}</td>
                                        </>
                                    )}
                                />
                            )}
                        </section>
                    </>
                )}
            </div>
        </LayoutPresupuesto>
    );
}
