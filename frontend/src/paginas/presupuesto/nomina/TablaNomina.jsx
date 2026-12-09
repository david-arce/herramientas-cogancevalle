import { useCallback } from 'react';
import { useParams } from 'react-router-dom';
import Pagina from '../../../componentes/Pagina.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { useDatosPantalla } from '../area/AuxiliarSede.jsx';
import { cargarScript } from '../cargarScript.js';
import { ESTILOS_TABLA, useScriptsClasicos } from './comun.js';

/**
 * Tabla de un concepto de nómina, o de todos ("todos" = consolidado). Antes
 * presupuesto_nomina/tabla_concepto.html + base_tabla.html y sus parciales.
 *
 * La tabla editable sigue siendo presupuesto_tabla.js + presupuesto_nomina.js (y los paneles
 * presupuesto_distribucion.js / presupuesto_arl_cargo.js): React pinta el mismo HTML de la
 * plantilla (ids, data-rol) y deja la configuración del API en #pt-config / #pt-listas, que
 * es donde esos scripts la leen. Después carga los scripts, que conectan los botones.
 */
const numero = (valor, decimales) => (valor === null || valor === undefined ? ''
    : Number(valor).toLocaleString('es-CO', { maximumFractionDigits: decimales }));

function DatosJson({ id, valor }) {
    // "<" escapado: el JSON no puede cerrar la etiqueta <script>
    return <script type="application/json" id={id} dangerouslySetInnerHTML={{ __html: JSON.stringify(valor).replace(/</g, '\\u003c') }} />;
}

function Autoguardado() {
    return (
        <span className="pt-autoguardado pt-autoguardado--guardando" data-rol="estado" role="status" aria-live="polite"
            title="Los cambios se guardan solos">
            <span className="pt-autoguardado__punto" aria-hidden="true" />
            <span data-rol="estado-texto">Cargando…</span>
        </span>
    );
}

function Historial() {
    return (
        <>
            <button type="button" className="pt-btn" data-rol="deshacer" title="Deshacer el último cambio (Ctrl + Z)" disabled>↩️ Deshacer</button>
            <button type="button" className="pt-btn" data-rol="rehacer" title="Rehacer (Ctrl + Y)" disabled>↪️ Rehacer</button>
        </>
    );
}

function Barra({ config }) {
    const base = config.baseEditable;
    return (
        <div className="pt-barra">
            <button type="button" className="pt-btn" data-rol="inicio">← Inicio</button>
            {config.slug !== 'todos' && <button type="button" className="pt-btn" data-rol="consolidado">Ver todo consolidado</button>}
            <button type="button" className="pt-btn" data-rol="exportar">📥 Exportar</button>

            {config.parametros.map((p) => (
                <span key={p.etiqueta} className="pt-parametro">{p.etiqueta}: <strong>{numero(p.valor, 2)}</strong></span>
            ))}
            {base && (
                <span className="pt-parametro pt-parametro--editable">
                    <label htmlFor="baseEditable">{base.etiqueta}:</label>
                    <input type="text" id="baseEditable" inputMode="numeric" autoComplete="off"
                        defaultValue={base.valor === null ? '' : String(Math.round(base.valor))}
                        title="Escriba el valor y pulse Enter o Guardar" />
                    <button type="button" className="pt-btn pt-btn--primario pt-btn--chico" data-rol="guardar-base"
                        title={`Guarda la base y recalcula ${config.etiqueta.toLowerCase()} y lo que depende de él`}>💾 Guardar y recalcular</button>
                </span>
            )}

            {config.derivado && (
                <>
                    <span className="pt-espaciador" />
                    <button type="button" className="pt-btn" data-rol="cargar-base" title="Vuelve a calcularlo con los datos de hoy">🔄 Recalcular</button>
                    {config.soloAgregar && (
                        <>
                            <Historial />
                            <button type="button" className="pt-btn" data-rol="agregar">➕ Agregar fila</button>
                            <button type="button" className="pt-btn pt-btn--primario" data-rol="recalcular"
                                title="Las filas manuales seleccionadas (✔) vuelven a ser calculadas por el sistema">⚙️ Restablecer cálculo</button>
                            <Autoguardado />
                        </>
                    )}
                </>
            )}
            {!config.derivado && !config.soloLectura && (
                <>
                    <span className="pt-espaciador" />
                    <Historial />
                    <button type="button" className="pt-btn" data-rol="cargar-base" data-palabra="CARGAR"
                        data-confirmar-escrito={`Se volverán a cargar las filas de ${config.etiqueta} que vienen de Conceptos. Las filas manuales y las agregadas en pantalla se conservan.`}>
                        📂 Cargar desde Conceptos</button>
                    <button type="button" className="pt-btn" data-rol="agregar">➕ Agregar fila</button>
                    {config.conPegar && <button type="button" className="pt-btn" data-rol="pegar">📋 Pegar fila copiada</button>}
                    <button type="button" className="pt-btn pt-btn--primario" data-rol="recalcular"
                        title="Las filas seleccionadas (✔) vuelven a ser calculadas por el sistema">⚙️ Restablecer cálculo</button>
                    <Autoguardado />
                </>
            )}
        </div>
    );
}

const Calculado = () => <span className="pt-origen pt-origen--sistema">⚙️ Calculado</span>;
const Manual = () => <span className="pt-origen pt-origen--manual">✋ Manual</span>;
const RECALCULA_TODO = <span>Cada cambio que se guarda <strong>recalcula todo el presupuesto de nómina</strong> (las filas manuales se respetan).</span>;

function Aviso({ config }) {
    const depende = config.depende.join(', ');
    let contenido;
    if (config.slug === 'todos') {
        contenido = <span>Todos los conceptos juntos. Aquí se define la <strong>distribución por persona</strong>; para editar valores, entre al concepto desde el inicio.</span>;
    } else if (config.soloAgregar) {
        contenido = (
            <>
                <span><Calculado /> se rehace solo · <Manual /> se agrega aquí y se respeta tal cual.</span>
                <span>Use <strong>➕ Agregar fila</strong> para las personas que el cálculo no cubre, por ejemplo quien ingresa en el mes del presupuesto.
                    Una fila calculada que se edite pasa a <strong>manual</strong> y ya no se recalcula; una que se elimine no vuelve al recalcular.
                    Para que una fila manual vuelva a calcularse, márquela y use <strong>⚙️ Restablecer cálculo</strong>. Todo se guarda solo.</span>
                {config.baseEditable && <span>Al cambiar la <strong>{config.baseEditable.etiqueta.toLowerCase()}</strong> se recalculan solo las filas calculadas; las manuales se respetan.</span>}
                {RECALCULA_TODO}
                <span className="pt-ayuda-excel">Se edita como en Excel: flechas para moverse, <kbd>Shift</kbd>+flechas para seleccionar, <kbd>Ctrl</kbd>+<kbd>C</kbd>/<kbd>V</kbd> y <kbd>Supr</kbd> para borrar.</span>
            </>
        );
    } else if (config.derivado) {
        contenido = (
            <>
                <span><Calculado /> Se calcula solo, no se edita.</span>
                {depende && <span>Sale de: <strong>{depende}</strong>. Para cambiarlo, edite ese concepto o los parámetros del presupuesto.</span>}
                <span>Cada cambio, en cualquier concepto, <strong>recalcula todo el presupuesto de nómina</strong>.</span>
            </>
        );
    } else {
        contenido = (
            <>
                <span><Calculado /> se actualiza solo · <Manual /> se respeta tal cual.</span>
                {depende && <span>Se calcula a partir de: <strong>{depende}</strong>.</span>}
                {RECALCULA_TODO}
                <span>Los cambios <strong>se guardan solos</strong> unos segundos después de editar.</span>
                <span className="pt-ayuda-excel">Se edita como en Excel: flechas para moverse, <kbd>Shift</kbd>+flechas para seleccionar, <kbd>Ctrl</kbd>+<kbd>C</kbd>/<kbd>V</kbd>, <kbd>Supr</kbd> para borrar, arrastre del cuadrito azul para copiar y <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Y</kbd> para deshacer y rehacer.</span>
            </>
        );
    }
    return <div className="pt-aviso">{contenido}</div>;
}

/** Distribución por persona (solo en la vista consolidada); la maneja presupuesto_distribucion.js. */
function PanelDistribucion({ destinos }) {
    return (
        <details className="pt-seccion" id="panelDistribucion" data-recordar="nomina-distribucion" open>
            <summary className="pt-seccion__titulo">
                <span>
                    <strong>Distribución por persona</strong>
                    <small>Se aplica a todos los conceptos de la persona (sueldo, comisiones, prestaciones, seguridad social…)</small>
                </span>
                <span className="pt-seccion__toggle" aria-hidden="true" />
            </summary>

            <div className="pt-seccion__cuerpo nd-grid">
                <section className="nd-bloque">
                    <h4 className="nd-titulo"><span className="nd-paso">1</span> Personas</h4>
                    <p className="nd-ayuda">Marque en la tabla cualquier fila de cada persona, o búsquela aquí.</p>
                    <div className="nd-buscar">
                        <input type="search" id="ndBuscar" list="ndPersonas" placeholder="Nombre o cédula…" autoComplete="off" />
                        <datalist id="ndPersonas" />
                        <button type="button" className="pt-btn" id="ndAgregarPersona">Agregar</button>
                    </div>
                    <div className="nd-chips" id="ndSeleccion"><span className="nd-vacio">Ninguna persona seleccionada</span></div>
                    <button type="button" className="pt-btn pt-btn--enlace" id="ndLimpiar">Limpiar selección</button>
                </section>

                <section className="nd-bloque">
                    <h4 className="nd-titulo"><span className="nd-paso">2</span> Porcentajes por destino</h4>
                    <table className="nd-destinos">
                        <thead><tr><th>Destino</th><th>Centro</th><th>Área (NOMCOSTO)</th><th className="nd-pct">%</th><th /></tr></thead>
                        <tbody id="ndDestinos">
                            {destinos.map((d) => (
                                <tr key={d.etiqueta} data-fijo="">
                                    <td className="nd-etiqueta">{d.etiqueta}</td>
                                    <td className="nd-suave" data-centro={d.centro}>{d.centro}</td>
                                    <td className="nd-suave" data-area={d.area}>{d.area}</td>
                                    <td className="nd-pct"><input type="number" min="0" max="100" step="0.01" inputMode="decimal" placeholder="0" /></td>
                                    <td />
                                </tr>
                            ))}
                        </tbody>
                        <tfoot>
                            <tr>
                                <td colSpan="3"><button type="button" className="pt-btn pt-btn--enlace" id="ndOtroDestino">➕ Otro destino</button></td>
                                <td className="nd-pct"><span className="nd-suma" id="ndSuma">0%</span></td>
                                <td />
                            </tr>
                        </tfoot>
                    </table>
                </section>

                <section className="nd-bloque nd-bloque--acciones">
                    <h4 className="nd-titulo"><span className="nd-paso">3</span> Aplicar</h4>
                    <button type="button" className="pt-btn pt-btn--primario" id="ndAplicar" disabled>Aplicar distribución</button>
                    <button type="button" className="pt-btn" id="ndQuitar" disabled>Quitar distribución</button>
                    <p className="nd-ayuda">Al aplicar se reparten los valores que ya tienen todas las filas de la persona (sueldo, prestaciones, auxilios…) <strong>sin recalcular nada</strong>: lo ajustado a mano se conserva y lo eliminado sigue eliminado. Seguridad social se actualiza con <em>Recalcular todo</em>.</p>
                </section>
            </div>

            <div className="pt-seccion__cuerpo">
                <div className="nd-encabezado">
                    <h4 className="nd-titulo">Distribuciones vigentes <span className="nd-contador" id="ndContador">0</span>
                        <span className="nd-contador nd-contador--inactivas" id="ndContadorInactivas" hidden /></h4>
                    <div className="nd-masivo">
                        <button type="button" className="pt-btn pt-btn--chico" id="ndActivarTodas" disabled>Activar todas</button>
                        <button type="button" className="pt-btn pt-btn--chico" id="ndDesactivarTodas" disabled>Desactivar todas</button>
                    </div>
                </div>
                <p className="nd-ayuda">Desactivar no borra el reparto: la persona vuelve a su centro y área de origen y, al activarla, se reparte otra vez con los mismos porcentajes.</p>
                <div className="nd-vigentes-envoltura">
                    <table className="nd-vigentes">
                        <thead><tr><th>Estado</th><th>Persona</th><th>Cédula</th><th>Reparto</th><th /></tr></thead>
                        <tbody id="ndVigentes"><tr><td colSpan="5" className="nd-vacio">Cargando…</td></tr></tbody>
                    </table>
                </div>
            </div>
        </details>
    );
}

/** ARL por cargo (solo en Seguridad social); la maneja presupuesto_arl_cargo.js. */
function PanelArlCargo() {
    return (
        <details className="pt-seccion" id="panelArlCargo" data-recordar="nomina-arl-cargo" open>
            <summary className="pt-seccion__titulo">
                <span>
                    <strong>ARL por cargo · Asistencia técnica</strong>
                    <small>Propia y convenio: elija con qué ARL se calcula cada cargo</small>
                </span>
                <span className="pt-seccion__toggle" aria-hidden="true" />
            </summary>
            <div className="pt-seccion__cuerpo">
                <p className="nd-ayuda">
                    Si la persona trae su propia ARL en el Excel, <strong>esa manda</strong>. La ARL elegida aquí se usa para
                    quienes no la traen; en <em>Automática</em> se toma la que más se repite en el cargo.
                    Al cambiarla se recalcula la seguridad social.
                </p>
                <div className="ac-envoltura">
                    <table className="ac-tabla">
                        <thead>
                            <tr><th>Cargo</th><th className="ac-num">Personas</th>
                                <th className="ac-num" title="Personas sin ARL propia en el Excel: a ellas aplica la ARL elegida">Sin ARL propia</th>
                                <th>ARL con que se calcula</th></tr>
                        </thead>
                        <tbody id="acCargos"><tr><td colSpan="4" className="nd-vacio">Cargando…</td></tr></tbody>
                    </table>
                </div>
            </div>
        </details>
    );
}

/** "¿Qué se actualiza con esta fila?"; lo arma presupuesto_nomina.js con config.afectaDetalle. */
function DialogoActualiza({ etiqueta }) {
    return (
        <dialog className="pt-dialogo" id="dlgActualiza" aria-labelledby="dlgActualizaTitulo">
            <form method="dialog" className="pt-dialogo__caja">
                <header className="pt-dialogo__cabecera">
                    <h3 id="dlgActualizaTitulo">Agregar persona</h3>
                    <p className="pt-dialogo__sub" id="dlgActualizaSub">Elija qué conceptos se deben actualizar automáticamente con esta fila.</p>
                </header>
                <div className="pt-dialogo__cuerpo">
                    <div className="da-atajos">
                        <button type="button" className="pt-btn pt-btn--enlace" data-marcar="todos">Marcar todos</button>
                        <button type="button" className="pt-btn pt-btn--enlace" data-marcar="ninguno">Ninguno</button>
                    </div>
                    <ul className="da-lista" id="dlgActualizaLista" />
                    <p className="da-nota">Los conceptos desmarcados no tendrán en cuenta esta fila. Se puede cambiar después con el botón 🔗 de la fila.</p>

                    <section className="da-crear" id="dlgCrearEn" hidden>
                        <div className="da-crear__cabecera">
                            <div>
                                <h4 className="da-subtitulo">Crear también a la persona en</h4>
                                <p className="da-nota da-nota--arriba">Estos conceptos no dependen de {etiqueta}: la persona se crea con todos los meses en 0
                                    para llenarla después. Se crea en cuanto la fila tenga cédula.</p>
                            </div>
                            <div className="da-atajos">
                                <button type="button" className="pt-btn pt-btn--enlace" data-marcar-crear="todos">Marcar todos</button>
                                <button type="button" className="pt-btn pt-btn--enlace" data-marcar-crear="ninguno">Ninguno</button>
                            </div>
                        </div>
                        <ul className="da-lista" id="dlgCrearEnLista" />
                    </section>
                </div>
                <footer className="pt-dialogo__pie">
                    <button type="submit" className="pt-btn" value="cancelar">Cancelar</button>
                    <button type="submit" className="pt-btn pt-btn--primario" value="aceptar" id="dlgActualizaAceptar">Agregar fila</button>
                </footer>
            </form>
        </dialog>
    );
}

export default function TablaNomina() {
    const { tipo } = useParams();
    const [datos, error] = useDatosPantalla(`/api/presupuesto/nomina/${tipo}/`);
    const config = datos?.config;

    const cargar = useCallback(async () => {
        await cargarScript('/static/js/envio_seguro.js', 'EnvioSeguro');
        await cargarScript('/static/js/presupuesto_tabla.js', 'PT');
        // presupuesto_nomina.js arma la tabla (window.tablaNomina) que usan los paneles
        await cargarScript('/static/js/presupuesto_nomina.js', 'tablaNomina');
        if (config.conDistribucion) await cargarScript('/static/js/presupuesto_distribucion.js', '__distribucionNomina');
        if (config.conArlCargo) await cargarScript('/static/js/presupuesto_arl_cargo.js', '__arlCargoNomina');
    }, [config]);
    const errorScripts = useScriptsClasicos(cargar, !!config);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    const fallo = error || errorScripts;
    return (
        <Pagina titulo={datos?.titulo || 'Presupuesto nómina'} estilos={ESTILOS_TABLA} bootstrap={false}>
            <h2>{datos?.titulo || 'Presupuesto nómina'}</h2>
            {fallo && <p className="pt-aviso" style={{ color: '#c00' }}>❌ {fallo.mensaje || fallo.message}</p>}
            {config && (
                <>
                    <Barra config={config} />
                    <Aviso config={config} />
                    {config.conDistribucion && <PanelDistribucion destinos={config.destinos} />}
                    {config.conArlCargo && <PanelArlCargo />}
                    {!config.soloLectura && config.afectaDetalle?.length > 0 && <DialogoActualiza etiqueta={config.etiqueta} />}
                    <div id="tabla" />
                    <DatosJson id="pt-config" valor={config} />
                    <DatosJson id="pt-listas" valor={datos.listas} />
                </>
            )}
        </Pagina>
    );
}
