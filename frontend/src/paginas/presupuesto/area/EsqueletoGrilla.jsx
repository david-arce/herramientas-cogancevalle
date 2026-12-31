import { useState } from 'react';
import { api } from '../../../api.js';
import { useSesion } from '../../../sesion.jsx';

/**
 * El HTML que espera grilla_presupuesto.js (antes presupuesto_general/_grilla.html,
 * _grilla_toolbar.html y _grilla_modales.html). Los ids y clases no se pueden cambiar:
 * la grilla los busca por id. Los modales se abren y cierran con GrillaPresupuesto.abrirModal
 * (style.display), así que aquí no llevan `style`.
 */

/** Saludo y "Cerrar sesión" (antes _barra_usuario.html). */
export function BarraUsuario() {
    const { usuario = {} } = useSesion();
    const [saliendo, setSaliendo] = useState(false);
    const cerrarSesion = async (evento) => {
        evento.preventDefault();
        setSaliendo(true);
        try {
            const datos = await api('/api/auth/logout/', { metodo: 'POST' });
            window.location.assign(datos.redirect || '/login/');
        } catch {
            window.location.assign('/login/');
        }
    };
    return (
        <div className="barra-usuario">
            <span>Hola, {usuario.nombre || usuario.username}</span>
            <form onSubmit={cerrarSesion}>
                <button type="submit" className="cerrar-sesion" disabled={saliendo}>Cerrar sesión</button>
            </form>
        </div>
    );
}

/** Herramientas comunes a la vista del área y a la del aprobador. */
export function HerramientasGrilla() {
    return (
        <>
            <div id="autoSaveStatus" className="saved">
                <span className="dot" />
                <span id="autoSaveStatusText">Todo guardado</span>
            </div>
            <div className="toolbar-group">
                <input type="number" id="ipcInput" placeholder="IPC %" step="0.01" defaultValue="7" title="IPC % (7 por defecto)" />
                <button type="button" id="calcularIPCBtn" title="Aplica el IPC a las filas seleccionadas">📈 Calcular IPC</button>
            </div>
            <div className="toolbar-group">
                <button type="button" id="deshacerBtn" title="Deshacer (Ctrl+Z)">↩️ Deshacer</button>
                <button type="button" id="rehacerBtn" title="Rehacer (Ctrl+Y)">↪️ Rehacer</button>
                <button type="button" id="agregarFilaBtn">➕ Agregar fila</button>
                <button type="button" id="exportarExcelBtn">📥 Exportar a Excel esta tabla</button>
                <button type="button" id="verManualBtn">📘 Ver manual de cuentas</button>
            </div>
            <div className="toolbar-group">
                <button type="button" id="descargarPlantillaBtn">📥 Descargar plantilla vacía</button>
                <button type="button" id="importarPlantillaBtn">📤 Importar archivo Excel</button>
                <input type="file" id="importarPlantillaInput" accept=".xlsx" style={{ display: 'none' }} />
                <button type="button" id="verAtajosBtn" title="Atajos de teclado y mouse">⌨️ Atajos</button>
            </div>
        </>
    );
}

/** Contenedor de la grilla, overlays de selección y barra de estado. */
export function Grilla() {
    return (
        <>
            <div id="gridContainer">
                <table className="grid" id="gridTable">
                    <thead><tr id="gridHeaderRow" /></thead>
                    <tbody id="gridBody" />
                    <tfoot><tr id="gridFooterRow" /></tfoot>
                </table>
                {/* Los overlays van dentro del contenedor que hace scroll */}
                <div className="overlay-copia" id="overlayCopia" />
                <div className="overlay-relleno" id="overlayRelleno" />
                <div className="overlay-sel" id="overlaySel">
                    <div className="fill-handle" id="fillHandle"
                        title="Arrastra para rellenar. Doble clic: rellena hasta el final de los datos." />
                </div>
            </div>
            <div className="resize-handle" id="resizeHandle">⬍</div>

            <div id="barraEstado">
                <span id="estadoCelda">—</span>
                <span id="estadoRecuento" />
                <span id="estadoSuma" />
                <span id="estadoPromedio" />
                <span id="estadoFiltro" />
                <span className="hint">Arrastra el cuadrito azul de la esquina para rellenar · Ctrl+C / Ctrl+V · Ctrl+Z</span>
            </div>

            <button type="button" className="fab" id="expandBtn">Expandir</button>
            <div className="toast-container" id="toastContainer" />
        </>
    );
}

/** Un modal con su encabezado y pie (Cancelar cierra por data-modal, lo maneja la grilla). */
export function Modal({ id, titulo, children, pie, estiloContenido, estiloTitulo }) {
    return (
        <div id={id} className="modal">
            <div className="modal-content" style={estiloContenido}>
                <div className="modal-header" style={estiloTitulo}>{titulo}</div>
                {children}
                <div className="modal-footer" style={pie?.estilo}>{pie?.botones}</div>
            </div>
        </div>
    );
}

const cancelar = (modal, texto = 'Cancelar') => (
    <button type="button" className="btn-cancel" data-modal={modal}>{texto}</button>
);

const ATAJOS = [
    ['Clic y arrastrar', 'Selecciona un rango de celdas'],
    ['Arrastrar el cuadrito azul', 'Rellena hacia abajo, arriba, izquierda o derecha (copia o continúa la serie)'],
    ['Doble clic en el cuadrito', 'Rellena hacia abajo hasta donde llegan los datos'],
    ['Ctrl + arrastrar cuadrito', 'Invierte el comportamiento: copia en vez de serie (y viceversa)'],
    ['Shift + clic / Shift + flechas', 'Extiende la selección'],
    ['Ctrl + flechas', 'Salta al borde de los datos'],
    ['Ctrl + C / Ctrl + X / Ctrl + V', 'Copiar, cortar y pegar rangos (también desde y hacia Excel)'],
    ['Ctrl + Z / Ctrl + Y', 'Deshacer y rehacer'],
    ['Ctrl + D / Ctrl + R', 'Rellenar hacia abajo / hacia la derecha dentro de la selección'],
    ['Ctrl + A', 'Seleccionar toda la tabla'],
    ['Escribir, F2 o doble clic', 'Edita la celda'],
    ['Alt + ↓', 'Abre la lista desplegable de la celda'],
    ['Enter / Tab', 'Confirma y se mueve abajo / a la derecha'],
    ['Supr', 'Borra el contenido de todo el rango seleccionado'],
];

const ANCHO_600 = { width: 600, maxWidth: '90%', textAlign: 'left' };
const CENTRADO = { textAlign: 'center' };
const PIE_CENTRADO = { justifyContent: 'center' };

/** Modales comunes de la grilla (eliminar fila, importación, recuperar cambios, manual, atajos). */
export function ModalesGrilla() {
    return (
        <>
            <Modal id="modalEliminar" titulo="⚠️ Confirmar eliminación" pie={{
                botones: <>{cancelar('modalEliminar')}<button type="button" className="btn-confirm" id="confirmEliminarBtn">Eliminar</button></>,
            }}>
                <p>¿Estás seguro de eliminar esta fila?</p>
            </Modal>

            <Modal id="modalImportErrores" titulo="⚠️ La plantilla tiene errores — no se importó ningún dato"
                estiloContenido={ANCHO_600} estiloTitulo={CENTRADO}
                pie={{ estilo: PIE_CENTRADO, botones: cancelar('modalImportErrores', 'Cerrar') }}>
                <div style={{ maxHeight: 320, overflow: 'auto', marginTop: 10 }}>
                    <table className="grid" style={{ width: '100%', fontSize: 12 }}>
                        <thead>
                            <tr>
                                <th style={{ width: 60 }}>Fila</th>
                                <th>Nombre asignación</th>
                                <th>Cuenta Mayor</th>
                                <th>Motivo</th>
                            </tr>
                        </thead>
                        <tbody id="importErroresBody" />
                    </table>
                </div>
            </Modal>

            <Modal id="modalImportEncabezados" titulo="⚠️ El encabezado del archivo no coincide con la plantilla"
                estiloContenido={ANCHO_600} estiloTitulo={CENTRADO}
                pie={{ estilo: PIE_CENTRADO, botones: cancelar('modalImportEncabezados', 'Cerrar') }}>
                <p style={{ fontSize: 13 }}>No se importó ningún dato. Corrige estos nombres en la <b>fila 1</b> del Excel
                    (no importan mayúsculas ni tildes) o descarga de nuevo la plantilla vacía.</p>
                <div style={{ maxHeight: 320, overflow: 'auto', marginTop: 10 }}>
                    <table className="grid" style={{ width: '100%', fontSize: 12 }}>
                        <thead>
                            <tr>
                                <th style={{ width: 70 }}>Columna</th>
                                <th>Se esperaba</th>
                                <th>Se encontró</th>
                            </tr>
                        </thead>
                        <tbody id="importEncabezadosBody" />
                    </table>
                </div>
            </Modal>

            <Modal id="modalRecuperarCambios" titulo="💾 Hay cambios que no alcanzaron a guardarse"
                estiloContenido={{ width: 520, maxWidth: '90%', textAlign: 'left' }} estiloTitulo={CENTRADO}
                pie={{
                    botones: <>
                        <button type="button" className="btn-cancel" id="recuperarDescartarBtn">Descartar</button>
                        <button type="button" className="btn-confirm-aprobar" id="recuperarAplicarBtn">Recuperar y guardar</button>
                    </>,
                }}>
                <p style={{ fontSize: 13, lineHeight: 1.5 }}>
                    El <b id="recuperarCuando" /> hiciste cambios en esta tabla que no llegaron a guardarse en el
                    servidor (por ejemplo, porque la aplicación se estaba actualizando o se cayó la conexión).
                    Quedaron guardados en este navegador.
                </p>
                <ul style={{ fontSize: 13, margin: '0 0 10px 18px', padding: 0 }}>
                    <li>Cambios sin guardar: <b id="recuperarFilas" /> fila(s)</li>
                    <li>Lo que hay en el servidor: <b id="recuperarServidorFilas" /> fila(s)</li>
                </ul>
                <p style={{ fontSize: 12, color: '#666' }}>Si los recuperas, reemplazan lo que muestra la tabla y se guardan
                    (puedes deshacer con Ctrl+Z).</p>
            </Modal>

            <Modal id="modalConfirmarImport" titulo="⚠️ Confirmar importación" pie={{
                botones: <>{cancelar('modalConfirmarImport')}<button type="button" className="btn-confirm-upload" id="confirmImportBtn">Importar y reemplazar</button></>,
            }}>
                <p>Esto <strong>borrará todos los datos actuales</strong> de la tabla y los reemplazará por los de la plantilla. ¿Deseas continuar?</p>
            </Modal>

            <div id="manualModal" className="modal manual-modal">
                <div className="modal-content" style={{ width: '80%', height: '80%', margin: '5% auto', position: 'relative' }}>
                    <span style={{ position: 'absolute', top: 8, right: 12, cursor: 'pointer' }} id="cerrarManualBtn"
                        role="button" tabIndex={0} aria-label="Cerrar">❌</span>
                    <iframe src="/static/manuales/PUC.pdf" title="Manual de cuentas (PUC)" />
                </div>
            </div>

            <Modal id="modalAtajos" titulo="⌨️ La tabla funciona como Excel"
                estiloContenido={{ width: 620, maxWidth: '92%', textAlign: 'left' }} estiloTitulo={CENTRADO}
                pie={{ estilo: PIE_CENTRADO, botones: cancelar('modalAtajos', 'Cerrar') }}>
                <table className="atajos">
                    <tbody>
                        {ATAJOS.map(([tecla, accion]) => <tr key={tecla}><td>{tecla}</td><td>{accion}</td></tr>)}
                    </tbody>
                </table>
            </Modal>
        </>
    );
}
