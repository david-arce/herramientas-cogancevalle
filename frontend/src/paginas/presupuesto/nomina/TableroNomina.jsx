import { useCallback, useEffect, useRef, useState } from 'react';
import { ErrorApi, api } from '../../../api.js';
import Pagina from '../../../componentes/Pagina.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { ESTILOS_TABLERO, confirmarEscrito, toast, useSeccionRecordada } from './comun.js';

/**
 * Tablero del presupuesto de nómina (antes presupuesto_nomina/dashboard_nomina.html).
 *  - Parámetros: al guardarlos se recalcula TODO el presupuesto.
 *  - Datos de origen, correcciones de personas, bonificación foco.
 *  - Resumen consolidado: cada concepto con su total; cada fila lleva a su tabla.
 *
 * Los datos salen de /api/presupuesto/nomina/. Las acciones van a las URLs de siempre
 * (las del tablero, por POST a /presupuesto/nomina/ con `action`). Donde la plantilla
 * recargaba la página, aquí se vuelven a pedir los datos: el contenido se monta de nuevo
 * (key = versión), así que los formularios quedan como recién cargados.
 */
const URL_API = '/api/presupuesto/nomina/';

const CAMPOS_PARAMETROS = [
    { nombre: 'incrementoSalarial', etiqueta: 'Incremento salarial (%)' },
    { nombre: 'ipcActual', etiqueta: 'IPC año actual (%)', title: 'IPC del año en curso. Lo usa el auxilio de educación antes del incremento IPC del año proyectado' },
    { nombre: 'incrementoIPC', etiqueta: 'Incremento IPC (%)' },
    { nombre: 'incrementoComisiones', etiqueta: 'Incremento comisiones (%)' },
    { nombre: 'auxilioTransporte', etiqueta: 'Auxilio de transporte (%)' },
    { nombre: 'cesantias', etiqueta: 'Cesantías (%)' },
    { nombre: 'interesesCesantias', etiqueta: 'Intereses cesantías (%)' },
    { nombre: 'prima', etiqueta: 'Prima (%)' },
    { nombre: 'vacaciones', etiqueta: 'Vacaciones (%)' },
    { nombre: 'salarioMinimo', etiqueta: 'Salario mínimo' },
    { nombre: 'baseAuxilioTransporte', etiqueta: 'Base auxilio de transporte ($)', placeholder: '200000' },
];

const AVISO_RECARGA = 'Se volverán a cargar los conceptos base desde los datos de origen. '
    + 'Se reemplazan las filas que vienen de Conceptos; las manuales y las '
    + 'agregadas en pantalla se conservan.';
const confirmarRecarga = () => confirmarEscrito(AVISO_RECARGA, 'CARGAR');

const pesos = (v) => `$${Math.round(v || 0).toLocaleString('es-CO')}`;
const plural = (n, s = 's') => (n === 1 ? '' : s);

/** Botón con spinner mientras corre su acción (como PT.conSpinner). */
function Boton({ ocupado, children, className = 'pt-btn', ...resto }) {
    return (
        <button type="button" className={className} {...resto} disabled={ocupado || resto.disabled}>
            {children}{ocupado && <span className="pt-spinner" />}
        </button>
    );
}

function Cabecera({ nombre }) {
    const [saliendo, setSaliendo] = useState(false);
    const cerrarSesion = async (evento) => {
        evento.preventDefault();
        setSaliendo(true);
        try {
            const r = await api('/api/auth/logout/', { metodo: 'POST' });
            window.location.assign(r.redirect || '/login/');
        } catch {
            window.location.assign('/login/');
        }
    };
    return (
        <header className="app-header">
            <div className="breadcrumb" aria-label="Ruta actual de navegación">Dashboard › Presupuesto de nómina</div>
            <div className="navbar-right">
                Hola, {nombre}
                <form onSubmit={cerrarSesion} style={{ display: 'inline' }}>
                    <button type="submit" className="button-close-session" disabled={saliendo}>Cerrar Sesión</button>
                </form>
            </div>
        </header>
    );
}

function ConfirmacionListo({ confirmacion, accion, ocupado }) {
    const listo = confirmacion.listo;
    const cambiar = () => {
        const pregunta = listo
            ? '¿Quitar la confirmación? No se podrá subir a Cuenta 5 hasta confirmarlo de nuevo.'
            : '¿Confirmas que el presupuesto de nómina está listo? Después se podrá subir a Cuenta 5 presupuestado.';
        if (!window.confirm(pregunta)) return;
        accion('listo', { action: 'confirmar_listo', listo: listo ? '0' : '1' }, 'No se pudo guardar la confirmación ❌');
    };
    return (
        <section className={`conf-listo${listo ? ' conf-listo--ok' : ''}`} aria-live="polite">
            {listo ? (
                <div className="conf-listo__texto">
                    <strong>✅ Presupuesto confirmado como listo</strong>
                    <small>{confirmacion.en && `el ${confirmacion.en}`}{confirmacion.por && ` por ${confirmacion.por}`} · ya se puede subir a Cuenta 5 presupuestado desde el dashboard.</small>
                </div>
            ) : (
                <div className="conf-listo__texto">
                    <strong>El presupuesto de nómina aún no está confirmado</strong>
                    <small>Mientras no lo confirmes, en el dashboard no se puede subir a Cuenta 5 presupuestado.</small>
                </div>
            )}
            <Boton id="btnConfirmarListo" className={listo ? 'pt-btn' : 'pt-btn pt-btn--exito'} ocupado={ocupado === 'listo'} onClick={cambiar}>
                {listo ? '↩️ Quitar confirmación' : '✅ Confirmar presupuesto listo'}
            </Boton>
        </section>
    );
}

function TablaAnios({ anios, borrarAnio, ocupado }) {
    return (
        <div className="or-tabla-envoltura">
            <table className="or-tabla">
                <thead>
                    <tr>
                        <th>Año</th><th className="num">Filas</th><th className="num">Personas</th><th>Datos hasta</th>
                        <th>Cuentas</th><th>Fecha de ingreso</th><th>Fecha de corte</th><th>Se usa para</th>
                        <th>Última carga</th><th className="or-col-acciones">Acciones</th>
                    </tr>
                </thead>
                <tbody>
                    {anios.map((a) => (
                        <tr key={a.anio} className={a.usos.length ? 'or-en-uso' : undefined}>
                            <td><strong>{a.anio}</strong></td>
                            <td className="num">{a.filas}</td>
                            <td className="num">{a.personas}</td>
                            <td style={{ whiteSpace: 'nowrap' }}>
                                {a.meses ? <>{a.hasta} <span className="dep">· {a.meses} mes{plural(a.meses, 'es')}</span></>
                                    : <span className="vacio">Sin valores mensuales</span>}
                            </td>
                            <td style={{ whiteSpace: 'nowrap' }}>
                                {a.sin_cuenta
                                    ? <span className="or-alerta" title="Filas con NOMCOSTO pero sin cuenta">⚠️ {a.sin_cuenta} sin cuenta</span>
                                    : <span className="or-ok">✔ {a.nomcostos} NOMCOSTO</span>}
                            </td>
                            <td style={{ whiteSpace: 'nowrap' }}>
                                {a.con_ingreso ? <span className="or-ok">✔ {a.con_ingreso} de {a.filas}</span> : <span className="vacio">Sin fecha</span>}
                            </td>
                            <td>{a.corte || '—'}</td>
                            <td>{a.usos.length ? a.usos.map((u) => <span key={u} className="etiqueta-uso">{u}</span>) : <span className="vacio">Sin uso</span>}</td>
                            <td className="dep" style={{ whiteSpace: 'nowrap' }}>{a.cargado}</td>
                            <td className="or-col-acciones">
                                <a className="pt-btn pt-btn--icono" href={a.url_exportar} title={`Descargar los datos de ${a.anio}`}>📥</a>
                                <Boton className="pt-btn pt-btn--icono pt-btn--suave-peligro" data-borrar-anio={a.anio}
                                    title={`Borrar los datos de ${a.anio}`} ocupado={ocupado === `borrar-${a.anio}`} onClick={() => borrarAnio(a.anio)}>🗑️</Boton>
                            </td>
                        </tr>
                    ))}
                    {!anios.length && (
                        <tr><td colSpan="10" className="vacio or-vacio">Todavía no hay datos cargados. Suba el Excel de conceptos.</td></tr>
                    )}
                </tbody>
            </table>
        </div>
    );
}

function SubirOrigen({ origen, urls, enviarForm, ocupado }) {
    const form = useRef(null);
    const subir = () => {
        const f = form.current;
        if (!f.archivo.files.length) { toast('Seleccione el archivo ⚠️', 'warning'); return; }
        if (!f.anio.value && !f.fecha_corte.value) { toast('Indique el año de los datos ⚠️', 'warning'); return; }
        if (f.fecha_corte.value && f.anio.value && f.fecha_corte.value.slice(0, 4) !== f.anio.value) {
            toast('La fecha de corte no es del año indicado ⚠️', 'warning');
            return;
        }
        if (!window.confirm(`Se reemplazarán los datos de origen del ${f.anio.value || f.fecha_corte.value.slice(0, 4)}. ¿Continuar?`)) return;
        if (f.recargar.checked && !confirmarRecarga()) return;
        enviarForm('subir', urls.origen_subir, f);
    };
    return (
        <section className="or-tarjeta">
            <header>
                <h4 className="or-titulo">Subir Excel de conceptos</h4>
                <p className="or-ayuda">Los datos que ya existan para ese año se reemplazan por los del archivo.</p>
            </header>
            <form id="formOrigen" className="or-form" ref={form} onSubmit={(e) => e.preventDefault()}>
                <div className="or-campo or-campo--ancho">
                    <label htmlFor="orArchivo">Archivo</label>
                    <input type="file" id="orArchivo" name="archivo" accept=".xlsx,.xlsm,.xls,.csv" required />
                    <span className="or-ayuda">.xlsx, .xls o .csv</span>
                </div>
                <div className="or-campo">
                    <label htmlFor="orAnio">Año de los datos</label>
                    <input type="number" id="orAnio" name="anio" min="2000" max="2100" defaultValue={origen.anio_sugerido} required />
                    <span className="or-ayuda">Si el archivo trae columna AÑO o FECHA, se usa esa.</span>
                </div>
                <div className="or-campo">
                    <label htmlFor="orCorte">Fecha de corte <span className="or-opcional">opcional</span></label>
                    <input type="date" id="orCorte" name="fecha_corte" />
                    <span className="or-ayuda">Vacía = último mes con valores.</span>
                </div>
                <div className="or-campo">
                    <label htmlFor="orHoja">Hoja <span className="or-opcional">opcional</span></label>
                    <input type="text" id="orHoja" name="hoja" placeholder="Primera hoja" />
                    <span className="or-ayuda">Nombre de la hoja del libro.</span>
                </div>
                <label className="or-check or-check--alineado">
                    <input type="checkbox" name="recargar" value="1" />
                    <span>Recargar el presupuesto con estos datos al terminar</span>
                </label>
            </form>
            <footer className="or-acciones">
                <a className="pt-btn" href={urls.origen_plantilla}>📄 Descargar plantilla</a>
                <Boton className="pt-btn pt-btn--exito" id="btnSubirOrigen" ocupado={ocupado === 'subir'} onClick={subir}>⬆️ Subir archivo</Boton>
            </footer>
        </section>
    );
}

function ConfigOrigen({ origen, urls, enviarForm, accionUrl, ocupado }) {
    const form = useRef(null);
    const guardar = () => {
        if (form.current.recargar.checked && !confirmarRecarga()) return;
        enviarForm('config', urls.origen_config, form.current);
    };
    const calcularEducacion = () => {
        if (!window.confirm(`Se volverá a calcular el auxilio de educación con los datos de ${origen.anio_educacion} `
            + 'y, como todo cambio, se recalcula el resto de la nómina. Las filas manuales y las eliminadas se respetan. ¿Continuar?')) return;
        accionUrl('educacion', urls.calcular_educacion, 'Auxilio de educación calculado ✅', 7000);
    };
    return (
        <section className="or-tarjeta">
            <header>
                <h4 className="or-titulo">Qué datos usar</h4>
                <p className="or-ayuda">El auxilio de educación toma siempre el año anterior al año base.</p>
                <p className="or-aviso-alcance">ℹ️ Este apartado afecta todo menos el auxilio de educación.</p>
                <div className="or-educacion">
                    <div>
                        <strong>🎓 Auxilio de educación</strong>
                        <span className="or-ayuda">
                            {origen.educacion_cargado
                                ? `Usa los datos de ${origen.anio_educacion}. Se calcula solo este concepto, sin recalcular el resto de la nómina.`
                                : `⚠️ No hay datos cargados de ${origen.anio_educacion}: suba el Excel de ese año para poder calcularlo.`}
                        </span>
                    </div>
                    <Boton id="btnCalcularEducacion" ocupado={ocupado === 'educacion'} disabled={!origen.educacion_cargado}
                        onClick={calcularEducacion}>Calcular auxilio de educación</Boton>
                </div>
            </header>
            <form id="formConfigOrigen" className="or-form" ref={form} onSubmit={(e) => e.preventDefault()}>
                <div className="or-campo">
                    <label htmlFor="orAnioBase">Año base</label>
                    <select id="orAnioBase" name="anio_base" defaultValue={origen.config_anio ?? ''}>
                        <option value="">Automático (el más reciente)</option>
                        {origen.anios.map((a) => <option key={a.anio} value={a.anio}>{a.anio}</option>)}
                    </select>
                    <span className="or-ayuda">Año del que se leen los conceptos.</span>
                </div>
                <div className="or-campo">
                    <label htmlFor="orMeses">Meses con datos reales</label>
                    <select id="orMeses" name="meses_reales" defaultValue={origen.config_meses ?? ''}>
                        <option value="">Automático (último mes con datos)</option>
                        {origen.meses.map(([n, nombre]) => <option key={n} value={n}>Enero a {nombre} ({n})</option>)}
                    </select>
                    <span className="or-ayuda">Se incrementan; los siguientes se proyectan con el promedio.</span>
                </div>
                <label className="or-check or-campo--ancho">
                    <input type="checkbox" name="recargar" value="1" defaultChecked />
                    <span>Recargar el presupuesto al guardar</span>
                </label>
            </form>
            <footer className="or-acciones">
                <Boton className="pt-btn pt-btn--primario" id="btnConfigOrigen" ocupado={ocupado === 'config'} onClick={guardar}>Guardar selección</Boton>
            </footer>
        </section>
    );
}

function CorregirPersona({ correcciones, accion, ocupado }) {
    const form = useRef(null);
    const [nombre, setNombre] = useState('');
    const aplicar = () => {
        const f = form.current;
        const actual = f.cedula_actual.value.trim();
        const nueva = f.cedula_nueva.value.trim();
        const nombreNuevo = nombre.trim();
        if (!actual) { toast('Escriba la cédula actual ⚠️', 'warning'); return; }
        if (!nueva && !nombreNuevo) { toast('Escriba la cédula correcta o el nombre correcto ⚠️', 'warning'); return; }
        const cambio = [nueva && nueva !== actual ? `cédula ${actual} → ${nueva}` : '', nombreNuevo ? `nombre → ${nombreNuevo}` : '']
            .filter(Boolean).join(' y ');
        if (!window.confirm(`Se cambiará ${cambio} en todos los conceptos de nómina y se recalcularán prestaciones y seguridad social. ¿Continuar?`)) return;
        accion('corregir', { action: 'corregir_persona', cedula_actual: actual, cedula_nueva: nueva, nombre_nuevo: nombreNuevo },
            'No se pudo aplicar la corrección ❌', 7000);
    };
    const quitar = (cedula) => {
        if (!window.confirm('¿Dejar de aplicar esta corrección? Las filas actuales no cambian, pero en la próxima carga desde Conceptos la persona volverá a salir con la cédula y el nombre del Excel.')) return;
        accion(`correccion-${cedula}`, { action: 'quitar_correccion', cedula_origen: cedula }, 'No se pudo quitar ❌');
    };
    return (
        <section className="or-tarjeta cp-tarjeta">
            <header>
                <h4 className="or-titulo">Corregir cédula o nombre de una persona</h4>
                <p className="or-ayuda">Se cambia en <strong>todos los conceptos</strong> (sueldos, comisiones, medios de transporte…),
                    en la distribución por persona y en bonificación foco, y se recuerda para las próximas cargas desde Conceptos.
                    Al editar la cédula o el nombre de una persona en un concepto (por ejemplo en Sueldos) esto se hace solo.</p>
            </header>
            <form id="formCorregirPersona" className="or-form" ref={form} onSubmit={(e) => e.preventDefault()}>
                <div className="or-campo">
                    <label htmlFor="cpActual">Cédula actual</label>
                    <input type="text" id="cpActual" name="cedula_actual" inputMode="numeric" required />
                    <span className="or-ayuda">La que tienen hoy las filas que no se actualizaron.</span>
                </div>
                <div className="or-campo">
                    <label htmlFor="cpNueva">Cédula correcta <span className="or-opcional">opcional</span></label>
                    <input type="text" id="cpNueva" name="cedula_nueva" inputMode="numeric" />
                    <span className="or-ayuda">Vacía = no cambia la cédula.</span>
                </div>
                <div className="or-campo or-campo--ancho">
                    <label htmlFor="cpNombre">Nombre correcto <span className="or-opcional">opcional</span></label>
                    <input type="text" id="cpNombre" name="nombre_nuevo" value={nombre} onChange={(e) => setNombre(e.target.value.toUpperCase())} />
                    <span className="or-ayuda">Vacío = no cambia el nombre.</span>
                </div>
            </form>
            <footer className="or-acciones">
                <Boton className="pt-btn pt-btn--primario" id="btnCorregirPersona" ocupado={ocupado === 'corregir'} onClick={aplicar}>Aplicar en todos los conceptos</Boton>
            </footer>
            {correcciones.length > 0 && (
                <>
                    <h4 className="or-titulo cp-subtitulo">Correcciones que se aplican al cargar desde Conceptos</h4>
                    <div className="or-tabla-envoltura">
                        <table className="or-tabla">
                            <thead><tr><th>Cédula en el Excel</th><th>Cédula correcta</th><th>Nombre correcto</th><th>Actualizado</th><th className="or-col-acciones" /></tr></thead>
                            <tbody>
                                {correcciones.map((c) => (
                                    <tr key={c.cedula_origen}>
                                        <td>{c.cedula_origen}</td>
                                        <td><strong>{c.cedula}</strong></td>
                                        <td>{c.nombre || '—'}</td>
                                        <td className="dep" style={{ whiteSpace: 'nowrap' }}>{c.actualizado}{c.actualizado_por && ` · ${c.actualizado_por}`}</td>
                                        <td className="or-col-acciones">
                                            <Boton className="pt-btn pt-btn--icono pt-btn--suave-peligro" data-quitar-correccion={c.cedula_origen}
                                                title="Dejar de aplicarla en las próximas cargas" ocupado={ocupado === `correccion-${c.cedula_origen}`}
                                                onClick={() => quitar(c.cedula_origen)}>🗑️</Boton>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </>
            )}
        </section>
    );
}

function Eliminadas({ eliminadas, accion, ocupado }) {
    return (
        <div className="pt-seccion__cuerpo">
            <section className="or-tarjeta">
                <header>
                    <h4 className="or-titulo">Filas eliminadas que no se vuelven a cargar</h4>
                    <p className="or-ayuda">Se eliminaron en la pantalla del concepto, así que al cargar desde Conceptos no vuelven a aparecer.
                        Quien se eliminó de <strong>Sueldos</strong> tampoco se carga en los demás conceptos (comisiones, auxilio de educación…).
                        Con <strong>Volver a cargar</strong> reaparecen en la próxima carga.</p>
                </header>
                <div className="or-tabla-envoltura">
                    <table className="or-tabla">
                        <thead><tr><th>Concepto</th><th>Persona / fila</th><th>Cédula o llave</th><th>Eliminada</th><th className="or-col-acciones" /></tr></thead>
                        <tbody>
                            {eliminadas.map((e) => (
                                <tr key={e.id}>
                                    <td>{e.etiqueta}</td>
                                    <td>{e.nombre || '—'}</td>
                                    <td className="dep">{e.llave}</td>
                                    <td className="dep" style={{ whiteSpace: 'nowrap' }}>{e.eliminado}{e.eliminado_por && ` · ${e.eliminado_por}`}</td>
                                    <td className="or-col-acciones">
                                        <Boton data-volver-a-cargar={e.id} title="Que vuelva en la próxima carga desde Conceptos"
                                            ocupado={ocupado === `volver-${e.id}`}
                                            onClick={() => accion(`volver-${e.id}`, { action: 'volver_a_cargar', id: e.id }, 'No se pudo ❌')}>↩️ Volver a cargar</Boton>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </section>
        </div>
    );
}

function DatosOrigen({ datos, accion, accionUrl, enviarForm, ocupado }) {
    const { origen, urls } = datos;
    const seccion = useSeccionRecordada('nomina-origen', true);
    const borrarAnio = (anio) => {
        if (!window.confirm(`¿Borrar todos los datos de origen del ${anio}? El presupuesto ya calculado no cambia hasta que se recargue.`)) return;
        accionUrl(`borrar-${anio}`, urls.origen_borrar, 'Listo ✅', 3500, { anio });
    };
    return (
        <details className="pt-seccion or-seccion" data-recordar="nomina-origen" {...seccion}>
            <summary className="pt-seccion__titulo">
                <span>
                    <strong>Datos de origen</strong>
                    <small>Conceptos fijos y variables que alimentan el presupuesto</small>
                </span>
                <span className="or-resumen">
                    <span className="or-dato"><small>Año base</small><b>{origen.anio_base}</b>{!origen.config_anio && <em>auto</em>}</span>
                    <span className="or-dato"><small>Auxilio educación</small><b>{origen.anio_educacion}</b></span>
                    <span className="or-dato"><small>Meses reales</small>
                        <b>{origen.meses_reales ? `Ene – ${origen.mes_reales_nombre.slice(0, 3)}` : '—'}</b>{!origen.config_meses && <em>auto</em>}</span>
                </span>
                <span className="pt-seccion__toggle" aria-hidden="true" />
            </summary>

            <div className="pt-seccion__cuerpo">
                <h4 className="or-titulo">Años cargados</h4>
                <TablaAnios anios={origen.anios} borrarAnio={borrarAnio} ocupado={ocupado} />
            </div>

            <div className="pt-seccion__cuerpo or-columnas">
                <SubirOrigen origen={origen} urls={urls} enviarForm={enviarForm} ocupado={ocupado} />
                <ConfigOrigen origen={origen} urls={urls} enviarForm={enviarForm} accionUrl={accionUrl} ocupado={ocupado} />
            </div>

            <div className="pt-seccion__cuerpo">
                <CorregirPersona correcciones={datos.correcciones} accion={accion} ocupado={ocupado} />
            </div>

            {datos.eliminadas.length > 0 && <Eliminadas eliminadas={datos.eliminadas} accion={accion} ocupado={ocupado} />}

            <div className="pt-seccion__cuerpo or-nota">
                ⚠️ Recargar reemplaza las filas calculadas que vienen de Conceptos (sueldos, comisiones, horas extra…).
                Se conservan las filas manuales y las agregadas en pantalla, aunque se les haya restablecido el cálculo.
                Si una fila de Conceptos se editó, la editada reemplaza a la nueva.
            </div>
        </details>
    );
}

/** Lista de casillas con buscador, "desmarcar" y guardar (personas o cargos de bonificación foco). */
function ListaFoco({ items, placeholder, textoDesmarcar, idBuscar, idBoton, idLista, alGuardar, ocupado, vacio }) {
    const [buscar, setBuscar] = useState('');
    const [marcados, setMarcados] = useState(() => new Set(items.filter((i) => i.marcado).map((i) => i.valor)));
    const q = buscar.trim().toLowerCase();
    const cambiar = (valor, si) => setMarcados((m) => {
        const nuevo = new Set(m);
        if (si) nuevo.add(valor); else nuevo.delete(valor);
        return nuevo;
    });
    if (!items.length) return vacio;
    return (
        <>
            <div className="foco-acciones">
                <input type="search" id={idBuscar} placeholder={placeholder} value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                <button type="button" className="pt-btn pt-btn--enlace" onClick={() => setMarcados(new Set())}>{textoDesmarcar}</button>
                <Boton className="pt-btn pt-btn--primario" id={idBoton} ocupado={ocupado} onClick={() => alGuardar([...marcados])}>Guardar y recalcular</Boton>
            </div>
            <div className="foco-lista" id={idLista}>
                {items.map((i) => (
                    <label key={i.valor} className="foco-item" hidden={!!q && !i.texto.includes(q)}>
                        <input type="checkbox" value={i.valor} checked={marcados.has(i.valor)} onChange={(e) => cambiar(i.valor, e.target.checked)} />
                        <span>{i.nombre}<small>{i.detalle}</small></span>
                    </label>
                ))}
            </div>
        </>
    );
}

function BonificacionFoco({ datos, accion, ocupado }) {
    const seccion = useSeccionRecordada('nomina-foco', false);
    const personas = datos.foco_personas.map((p) => ({
        valor: p.cedula, marcado: p.marcado, nombre: p.nombre || 'Sin nombre', detalle: p.cedula,
        texto: `${(p.nombre || '').toLowerCase()} ${p.cedula}`,
    }));
    const cargos = datos.foco_cargos.map((c) => ({
        valor: c.cargo, marcado: c.marcado, nombre: c.cargo, detalle: `${c.personas} persona${plural(c.personas)}`,
        texto: c.cargo.toLowerCase(),
    }));
    return (
        <details className="pt-seccion" data-recordar="nomina-foco" {...seccion}>
            <summary className="pt-seccion__titulo">
                <span>
                    <strong>Bonificación foco</strong>
                    <small>Quién se calcula con el promedio de comisiones y quién con la base por días trabajados</small>
                </span>
                <span className="or-resumen">
                    <span className="or-dato"><small>Comisionan</small><b>{datos.foco_personas.length}</b></span>
                    <span className="or-dato"><small>Como sin comisión</small><b>{datos.foco_marcados}</b></span>
                    <span className="or-dato"><small>Cargos con valor del informe</small><b>{datos.foco_cargos_marcados}</b></span>
                </span>
                <span className="pt-seccion__toggle" aria-hidden="true" />
            </summary>
            <div className="pt-seccion__cuerpo">
                <p className="or-ayuda" style={{ marginBottom: 10 }}>
                    La bonificación foco se paga en enero y en julio. En enero <strong>todos reciben el 75 %</strong> (descuento
                    del 25 %), comisionen o no, incluidos los cargos con valor del informe. Marque a las personas que comisionan pero cuya
                    bonificación se calcula como la de quienes no comisionan: reciben solo la de enero (75 % de la base
                    mensual proporcional a los días trabajados desde su fecha de ingreso) y no reciben la de julio.
                    Las demás reciben en enero el 75 % del promedio de sus comisiones reales (si el promedio queda por
                    debajo de la base general se toma la base, salvo los cargos nuevos que no están en el informe),
                    y en julio la mitad del promedio de sus comisiones presupuestadas de enero a junio (sin descuento).
                </p>
                <ListaFoco items={personas} placeholder="Buscar persona…" textoDesmarcar="Desmarcar todas"
                    idBuscar="focoBuscar" idBoton="btnFoco" idLista="focoLista" ocupado={ocupado === 'foco'}
                    alGuardar={(cedulas) => accion('foco', { action: 'foco_sin_comision', cedulas }, null, 6000)}
                    vacio={<p className="vacio">No hay personas con comisiones en el presupuesto.</p>} />

                <section className="foco-cargos">
                    <h4 className="or-titulo">Cargos que toman el valor del informe + IPC</h4>
                    <p className="or-ayuda" style={{ marginBottom: 10 }}>
                        Para las personas con estos cargos la bonificación foco NO se calcula con la base general ni con las comisiones:
                        cada mes se toma su valor del informe (concepto {datos.codigo_foco} del Excel del año base) × (1 + incremento IPC)
                        y, como a todos, en enero se paga el <strong>75 %</strong> (los demás meses van completos).
                        Quien no tenga valor en el informe no recibe.
                    </p>
                    <ListaFoco items={cargos} placeholder="Buscar cargo…" textoDesmarcar="Desmarcar todos"
                        idBuscar="focoCargoBuscar" idBoton="btnFocoCargos" idLista="focoCargoLista" ocupado={ocupado === 'foco-cargos'}
                        alGuardar={(lista) => accion('foco-cargos', { action: 'foco_cargos_informe', cargos: lista }, null, 6000)}
                        vacio={<p className="vacio">No hay cargos en Sueldos ni en Comisiones.</p>} />
                </section>
            </div>
        </details>
    );
}

/** Ventana: filas manuales que el nuevo porcentaje va a ajustar. abrir(grupos) → ids que NO se ajustan, o null. */
function useDialogoAjuste() {
    const dialogo = useRef(null);
    const resolver = useRef(null);
    const [grupos, setGrupos] = useState([]);
    const [fuera, setFuera] = useState(() => new Set());
    const [buscar, setBuscar] = useState('');

    const abrir = useCallback((nuevos) => {
        setGrupos(nuevos);
        setFuera(new Set(nuevos.flatMap((g) => g.filas.filter((f) => !f.ajustar).map((f) => String(f.id)))));
        setBuscar('');
        dialogo.current.returnValue = '';
        dialogo.current.showModal();
        return new Promise((r) => { resolver.current = r; });
    }, []);

    const alCerrar = () => {
        const r = resolver.current;
        resolver.current = null;
        if (r) r(dialogo.current.returnValue === 'aceptar' ? [...fuera] : null);
    };

    const q = buscar.trim().toLowerCase();
    const textoFila = (f) => [f.nombre, f.cedula, f.cargo, f.area, f.centro, f.concepto].join(' ').toLowerCase();
    const visible = (f) => !q || textoFila(f).includes(q);
    const filas = grupos.flatMap((g) => g.filas);
    const antes = filas.reduce((s, f) => s + Number(f.total || 0), 0);
    const nuevo = filas.reduce((s, f) => s + Number(fuera.has(String(f.id)) ? f.total : f.total_nuevo || 0), 0);
    const marcadas = filas.filter((f) => !fuera.has(String(f.id))).length;
    // solo las visibles (respeta la búsqueda)
    const marcarVisibles = (ajustar) => setFuera((actual) => {
        const n = new Set(actual);
        filas.filter(visible).forEach((f) => (ajustar ? n.delete(String(f.id)) : n.add(String(f.id))));
        return n;
    });
    const cambiar = (id, ajustar) => setFuera((actual) => {
        const n = new Set(actual);
        if (ajustar) n.delete(id); else n.add(id);
        return n;
    });

    const elemento = (
        <dialog className="pt-dialogo pt-dialogo--ancho" id="dlgAjuste" aria-labelledby="dlgAjusteTitulo" ref={dialogo} onClose={alCerrar}>
            <form method="dialog" className="pt-dialogo__caja">
                <header className="pt-dialogo__cabecera">
                    <h3 id="dlgAjusteTitulo">Filas manuales que se van a ajustar</h3>
                    <p className="pt-dialogo__sub" id="dlgAjusteSub">
                        {grupos.map((g) => `${g.parametro.replace(/\s*\(%\)\s*$/, '')} de ${g.pct_antes_fmt} % a ${g.pct_despues_fmt} %`).join(' · ')}
                        . Sus valores manuales se ajustan en la misma proporción que las filas calculadas.
                    </p>
                </header>
                <div className="pt-dialogo__cuerpo">
                    <div className="aj-barra">
                        <input type="search" className="aj-buscar" id="dlgAjusteBuscar" placeholder="Buscar nombre, cédula, área…"
                            aria-label="Buscar filas" autoComplete="off" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                        <div className="da-atajos">
                            <button type="button" className="pt-btn pt-btn--enlace" onClick={() => marcarVisibles(true)}>Ajustar todas</button>
                            <button type="button" className="pt-btn pt-btn--enlace" onClick={() => marcarVisibles(false)}>Ninguna</button>
                        </div>
                    </div>
                    <div id="dlgAjusteGrupos">
                        {grupos.map((g) => (
                            <table key={g.etiqueta} className="aj-tabla">
                                <thead><tr><th className="aj-check">Ajustar</th><th>{g.etiqueta} · persona</th><th>Área · centro</th>
                                    <th className="num">Total actual</th><th className="num">Quedaría</th></tr></thead>
                                <tbody>
                                    {g.filas.map((f) => {
                                        const id = String(f.id);
                                        const ajusta = !fuera.has(id);
                                        return (
                                            <tr key={id} className={`aj-fila${ajusta ? '' : ' aj-fila--fuera'}`} hidden={!visible(f)}>
                                                <td className="aj-check"><input type="checkbox" value={id} checked={ajusta}
                                                    aria-label={`Ajustar ${f.nombre}`} onChange={(e) => cambiar(id, e.target.checked)} /></td>
                                                <td><div className="aj-nombre">{f.nombre || '(sin nombre)'}</div>
                                                    <div className="aj-sub">{f.cedula ? `CC ${f.cedula}` : 'Sin cédula'}{f.cargo && ` · ${f.cargo}`}</div></td>
                                                <td><div>{f.area || '—'}</div><div className="aj-sub">{f.centro}</div></td>
                                                <td className="num">{pesos(f.total)}</td>
                                                <td className="num aj-nuevo">{pesos(f.total_nuevo)}</td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        ))}
                    </div>
                    <p className="da-nota">Desmarque las filas que <strong>no</strong> deben cambiar con el nuevo porcentaje: conservan su valor.
                        La elección se recuerda para la próxima vez.</p>
                </div>
                <footer className="pt-dialogo__pie aj-pie">
                    <span className="aj-resumen" id="dlgAjusteResumen" role="status">{`${marcadas} de ${filas.length} se ajustan · ${pesos(antes)} → ${pesos(nuevo)}`}</span>
                    <button type="submit" className="pt-btn" value="cancelar">Cancelar</button>
                    <button type="submit" className="pt-btn pt-btn--exito" value="aceptar">Guardar y recalcular</button>
                </footer>
            </form>
        </dialog>
    );
    return [elemento, abrir];
}

function Parametros({ datos, urlAcciones, alGuardar, ocupado, setOcupado }) {
    const [valores, setValores] = useState(datos.parametros);
    const [dialogo, elegirAjuste] = useDialogoAjuste();

    const guardar = async () => {
        setOcupado('parametros');
        try {
            // 1) ¿el cambio ajusta filas manuales? → ventana para elegir cuáles
            const previa = await api(urlAcciones, { metodo: 'POST', formulario: { ...valores, action: 'previa_ajuste' } });
            const campos = { ...valores };
            if (previa.grupos && previa.grupos.length) {
                const fuera = await elegirAjuste(previa.grupos);
                if (fuera === null) { toast('No se guardó nada', 'info'); return; }
                campos.ajuste_elegido = '1';
                campos.no_ajustar = fuera;
            }
            // 2) guardar y recalcular
            const r = await api(urlAcciones, { metodo: 'POST', formulario: campos });
            toast(r.msg || 'Parámetros actualizados ✅', r.manuales ? 'warning' : 'success', r.manuales ? 15000 : 3500);
            await alGuardar();
        } catch (e) {
            toast(e instanceof ErrorApi ? e.message : 'Error al guardar ❌', 'error', 9000);
        } finally {
            setOcupado(null);
        }
    };

    return (
        <div className="pt-panel dash-seccion">
            <h3>Parámetros del presupuesto</h3>
            <p>Se escriben en porcentaje: <strong>12</strong> son 12 % y los decimales van con coma o con punto
                (<strong>7,44</strong> o <strong>7.44</strong>). Al guardarlos se recalculan todos los conceptos calculados.</p>
            {datos.avisos_parametros.length > 0 && (
                <p className="dash-aviso">⚠️ Revise estos valores, están fuera de lo habitual: <strong>{datos.avisos_parametros.join(' · ')}</strong></p>
            )}
            <div className="dash-grid">
                {CAMPOS_PARAMETROS.map((c) => (
                    <div key={c.nombre} className="dash-campo">
                        <label htmlFor={c.nombre} title={c.title}>{c.etiqueta}</label>
                        <input type="text" id={c.nombre} name={c.nombre} inputMode="decimal" autoComplete="off" placeholder={c.placeholder}
                            value={valores[c.nombre] ?? ''} onChange={(e) => setValores((v) => ({ ...v, [c.nombre]: e.target.value }))} />
                    </div>
                ))}
            </div>
            <div className="dash-acciones">
                <Boton className="pt-btn pt-btn--exito" id="btnActualizar" ocupado={ocupado === 'parametros'} onClick={guardar}>Guardar parámetros y recalcular</Boton>
            </div>
            {dialogo}
        </div>
    );
}

function Resumen({ grupos, total }) {
    return (
        <div className="pt-panel dash-seccion">
            <h3>Resumen consolidado</h3>
            <div className="pt-tabla-envoltura" style={{ maxHeight: 'none' }}>
                <table className="resumen">
                    <thead>
                        <tr>
                            <th>Concepto</th><th className="num">Filas</th><th className="num">Manuales</th>
                            <th className="num">Total anual</th><th>Se calcula a partir de</th><th>Si cambia, actualiza</th>
                        </tr>
                    </thead>
                    <tbody>
                        {grupos.map((g) => [
                            <tr key={g.nombre} className="grupo"><th colSpan="6">{g.nombre}</th></tr>,
                            ...g.conceptos.map((c) => (
                                <tr key={c.slug}>
                                    <td>
                                        {/* la tabla carga scripts clásicos: se abre con una carga completa */}
                                        <a href={c.url}>{c.etiqueta}</a>
                                        {c.derivado && <span className="pt-origen pt-origen--sistema" title="Se calcula a partir de otros conceptos">⚙️</span>}
                                    </td>
                                    <td className="num">{c.filas}</td>
                                    <td className="num">
                                        {c.manuales ? (
                                            <>
                                                <span className="pt-origen pt-origen--manual" title={c.slug === 'comisiones'
                                                    ? 'Filas manuales: no usan la fórmula, pero se ajustan cuando cambia el incremento de comisiones'
                                                    : 'Filas manuales: conservan su valor y no se recalculan al cambiar los parámetros'}>✋ {c.manuales}</span>
                                                <div className="resumen-manual">${c.total_manual_fmt}</div>
                                            </>
                                        ) : <span className="vacio">0</span>}
                                    </td>
                                    <td className="num">{c.total ? c.total_fmt : <span className="vacio">0</span>}</td>
                                    <td className="dep">{c.depende.join(', ') || 'Datos de origen'}</td>
                                    <td className="dep">{c.afecta.join(', ') || '—'}</td>
                                </tr>
                            )),
                        ])}
                    </tbody>
                    <tfoot>
                        <tr><th>Total nómina</th><th /><th /><th className="num">{total}</th><th /><th /></tr>
                    </tfoot>
                </table>
            </div>
        </div>
    );
}

/** Agregar un cargo o un NOMCOSTO (con su cuenta) para que aparezca en los desplegables. */
function Altas({ datos, urlAcciones, ocupado, setOcupado }) {
    const [cargo, setCargo] = useState('');
    const [nomcosto, setNomcosto] = useState('');
    const [cuenta, setCuenta] = useState('');
    const [cargos, setCargos] = useState(() => datos.nombres_cargos.map((n) => [n, n]));
    const [costos, setCostos] = useState(() => datos.nombres_costos.map(([n, c]) => [n, `${n} · ${c || 'sin cuenta'}`]));

    const agregar = async (clave, campos, alTerminar) => {
        setOcupado(clave);
        try {
            const r = await api(urlAcciones, { metodo: 'POST', formulario: campos });
            toast(r.msg, r.status === 'ok' ? 'success' : 'error');
            if (r.status === 'ok') alTerminar(r);
        } catch (e) {
            toast(e instanceof ErrorApi ? e.message : 'Error al guardar ❌', 'error');
        } finally {
            setOcupado(null);
        }
    };
    const agregarCargo = () => {
        const valor = cargo.trim();
        if (!valor) { toast('Escribe un nombre antes de agregar ⚠️', 'warning'); return; }
        agregar('alta-cargo', { action: 'insertar_concepto', nombrecar: valor }, (r) => {
            setCargos((l) => [...l, [valor, r.texto || valor]]);
            setCargo('');
        });
    };
    const agregarNomcosto = () => {
        const valor = nomcosto.trim();
        if (!valor) { toast('Escribe un nombre antes de agregar ⚠️', 'warning'); return; }
        if (!cuenta.trim()) { toast('Escribe la cuenta del NOMCOSTO ⚠️', 'warning'); return; }
        agregar('alta-nomcosto', { action: 'insertar_nomcosto', nomcosto: valor, cuenta: cuenta.trim() }, (r) => {
            setCostos((l) => [...l, [valor, r.texto || valor]]);
            setNomcosto('');
            setCuenta('');
        });
    };
    const opciones = (lista, vacio) => (lista.length
        ? lista.map(([valor, texto], i) => <option key={`${valor}-${i}`} value={valor}>{texto}</option>)
        : <option disabled>{vacio}</option>);
    return (
        <div className="pt-panel dash-seccion">
            <h3>Agregar cargo o NOMCOSTO</h3>
            <div className="dash-alta" style={{ marginBottom: 10 }}>
                <input type="text" id="nuevoCargo" placeholder="Nombre del cargo" value={cargo} onChange={(e) => setCargo(e.target.value.toUpperCase())} />
                <Boton className="pt-btn pt-btn--primario" ocupado={ocupado === 'alta-cargo'} onClick={agregarCargo}>Agregar cargo</Boton>
                <select id="listaCargos">{opciones(cargos, 'No hay cargos registrados')}</select>
            </div>
            <div className="dash-alta">
                <input type="text" id="nuevoNomcosto" placeholder="Nombre del costo (NOMCOSTO)" value={nomcosto} onChange={(e) => setNomcosto(e.target.value.toUpperCase())} />
                <input type="text" id="nuevaCuenta" placeholder="Cuenta" inputMode="numeric" style={{ minWidth: 130, width: 130 }}
                    value={cuenta} onChange={(e) => setCuenta(e.target.value.toUpperCase())} />
                <Boton className="pt-btn pt-btn--primario" ocupado={ocupado === 'alta-nomcosto'} onClick={agregarNomcosto}>Agregar NOMCOSTO</Boton>
                <select id="listaNomcosto">{opciones(costos, 'No hay NOMCOSTOS registrados')}</select>
            </div>
        </div>
    );
}

export default function TableroNomina() {
    const [datos, setDatos] = useState(null);
    const [version, setVersion] = useState(0);
    const [error, setError] = useState(null);
    const [ocupado, setOcupado] = useState(null);

    const cargar = useCallback(async () => {
        try {
            setDatos(await api(URL_API));
            setVersion((v) => v + 1);
        } catch (e) {
            setError(e instanceof ErrorApi && e.status === 403 ? { permiso: true, mensaje: e.message } : { mensaje: e.message });
        }
    }, []);
    useEffect(() => { cargar(); }, [cargar]);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    /** Ejecuta una petición con el spinner del botón `clave`; si sale bien, avisa y vuelve a pedir los datos. */
    const ejecutar = async (clave, pedir, { mensajeError, duracion = 3500, exito = 'Listo ✅' } = {}) => {
        setOcupado(clave);
        try {
            const r = await pedir();
            if (r && r.status === 'error') {
                toast(r.msg, 'error', 7000);
                return;
            }
            toast((r && r.msg) || exito, 'success', duracion);
            await cargar();
        } catch (e) {
            toast(mensajeError && !(e instanceof ErrorApi) ? mensajeError : `❌ ${e.message}`, 'error', 9000);
        } finally {
            setOcupado(null);
        }
    };
    const urls = datos?.urls;
    // POST al tablero con `action` (y los campos de cada acción)
    const accion = (clave, campos, mensajeError, duracion) => ejecutar(clave,
        () => api(urls.acciones, { metodo: 'POST', formulario: campos }), { mensajeError, duracion });
    // POST a una URL de nómina (recalcular, revertir, borrar un año…)
    const accionUrl = (clave, url, exito, duracion = 6000, campos = undefined) => ejecutar(clave,
        () => api(url, { metodo: 'POST', formulario: campos }), { exito, duracion });
    const enviarForm = (clave, url, form) => ejecutar(clave,
        () => api(url, { metodo: 'POST', formulario: new FormData(form) }), { duracion: 9000 });

    const recargarBases = () => { if (confirmarRecarga()) accionUrl('recargar', urls.recargar_bases); };
    const revertir = () => {
        const { motivo, fecha } = datos.respaldo;
        if (!window.confirm(`¿Revertir «${motivo}» del ${fecha}?\n\nLa nómina y los parámetros quedan como estaban antes de ese `
            + 'recálculo. Lo que se haya cambiado después (ediciones, filas agregadas) también se pierde.')) return;
        accionUrl('revertir', urls.revertir, 'Recálculo revertido ✅', 3500);
    };

    const respaldo = datos?.respaldo;
    return (
        <Pagina titulo="Presupuesto Nómina" estilos={ESTILOS_TABLERO} bootstrap={false}>
            {error && <p className="dash-aviso">❌ {error.mensaje}</p>}
            {datos && (
                <div key={version}>
                    <Cabecera nombre={datos.usuario.nombre} />
                    <ConfirmacionListo confirmacion={datos.confirmacion} accion={accion} ocupado={ocupado} />

                    <div className="pt-barra">
                        <a className="pt-btn" href={urls.consolidado}>🗂️ Ver todo consolidado</a>
                        <a className="pt-btn pt-btn--exito" href={urls.exportar}>📊 Exportar a Excel</a>
                        <a className="pt-btn pt-btn--primario" href={urls.exportar_vertical}>📊 Exportar a Excel vertical</a>
                        <span className="pt-espaciador" />
                        <Boton id="btnRecargarBases" title="Vuelve a leer todos los conceptos base desde los datos de origen"
                            ocupado={ocupado === 'recargar'} onClick={recargarBases}>📥 Recargar desde Conceptos</Boton>
                        <Boton id="btnRecalcular" ocupado={ocupado === 'recalcular'}
                            onClick={() => accionUrl('recalcular', urls.recalcular, 'Recalculado ✅', 3500)}>🔄 Recalcular todo</Boton>
                        <Boton id="btnRevertir" ocupado={ocupado === 'revertir'} disabled={!respaldo} onClick={revertir}
                            title={respaldo
                                ? `Deja la nómina y los parámetros como estaban antes de «${respaldo.motivo}» (${respaldo.fecha}${respaldo.usuario ? `, ${respaldo.usuario}` : ''})`
                                : 'No hay ningún recálculo para revertir'}>↩️ Revertir último recálculo</Boton>
                    </div>
                    {respaldo && (
                        <p className="dash-revertir-info">Último recálculo que se puede revertir: <strong>{respaldo.motivo}</strong>
                            {' '}· {respaldo.fecha}{respaldo.usuario && ` · ${respaldo.usuario}`}</p>
                    )}

                    <DatosOrigen datos={datos} accion={accion} accionUrl={accionUrl} enviarForm={enviarForm} ocupado={ocupado} />
                    <BonificacionFoco datos={datos} accion={accion} ocupado={ocupado} />
                    <Parametros datos={datos} urlAcciones={urls.acciones} alGuardar={cargar} ocupado={ocupado} setOcupado={setOcupado} />
                    <Resumen grupos={datos.grupos} total={datos.total_general} />
                    <Altas datos={datos} urlAcciones={urls.acciones} ocupado={ocupado} setOcupado={setOcupado} />
                </div>
            )}
        </Pagina>
    );
}
