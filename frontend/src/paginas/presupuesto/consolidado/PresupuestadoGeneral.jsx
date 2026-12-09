import { memo } from 'react';
import LayoutPresupuesto from '../../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto } from '../comun.jsx';
import { AvisoError, DatosJson, SCRIPTS_SUBTOTALES, useConfigPantalla, useScriptsPantalla } from './comun.jsx';

/**
 * Presupuestado general por sede, con "Recalcular presupuesto de ventas" y el modo edición
 * (valores manuales). Antes templates/presupuestado/presupuestado_general.html; la tabla la
 * arma static/js/presupuestado_general.js. Los dos botones salen según el API
 * (puede_generar_ventas, puede_editar), igual que los {% if %} de la plantilla.
 */
const ESTILOS = [cssPresupuesto('consolidado_total_base.css'), cssPresupuesto('sedes_tabs.css'), cssPresupuesto('presupuestado_general.css')];
const SCRIPTS = [...SCRIPTS_SUBTOTALES, ['/static/js/presupuestado_general.js', 'editarCelda']];

// El HTML de la plantilla: lo maneja el JS clásico, así que React no lo vuelve a pintar.
const Marcado = memo(function Marcado({ datos }) {
    return (
        <>
            <div className="consolidado-wrap">
                <div className="consolidado-header">
                    <div className="consolidado-title">
                        📊 Presupuestado
                        {' '}
                        <span id="tituloSede">
                            Tuluá
                        </span>
                    </div>
                    <div className="controls-bar">
                        <div className="search-box">
                            <svg width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                                <circle cx="11" cy="11" r="8" />
                                <path d="m21 21-4.35-4.35" />
                            </svg>
                            {' '}
                            <input type="text" id="globalSearch" placeholder="Buscar cuenta o concepto..." />
                        </div>
                        <button className="btn btn-outline" id="recargarBtn">
                            🔄 Recargar
                        </button>
                        {datos.puede_generar_ventas && (<>
                            <button className="btn btn-outline" id="recalcularVentasBtn" title="Vuelve a generar las ventas (crédito, contado, descuentos) y el costo de ventas de cada sede a partir del presupuesto comercial">
                                📈 Recalcular presupuesto de ventas
                            </button>
                        </>)}
                        {datos.puede_editar && (<>
                            <button className="btn btn-outline btn-edicion" id="modoEdicionBtn" aria-pressed="false" title="Cambiar a mano valores del presupuestado. Los valores manuales no se recalculan nunca">
                                ✏️ Modo edición
                            </button>
                        </>)}
                        <button className="btn btn-export" id="exportarBtn">
                            📥 Exportar CSV
                        </button>
                    </div>
                </div>
                <div className="sub-toolbar">
                    <div className="tabs-bar" id="tabsBar">
                        <button className="tab-btn active" data-sede="tulua">
                            Tuluá
                        </button>
                        {' '}
                        <button className="tab-btn" data-sede="buga">
                            Buga
                        </button>
                        {' '}
                        <button className="tab-btn" data-sede="cartago">
                            Cartago
                        </button>
                        {' '}
                        <button className="tab-btn" data-sede="cali">
                            Cali
                        </button>
                        {' '}
                        <button className="tab-btn" data-sede="total_base">
                            Total Base
                        </button>
                    </div>
                    <div className="stats-bar" id="statsBar">
                        <div className="stat-pill">
                            Filas cargadas:
                            {' '}
                            <span className="stat-val" id="statFilas">
                                —
                            </span>
                        </div>
                        <div className="stat-pill stat-indigo">
                            Total anual:
                            {' '}
                            <span className="stat-val" id="statTotal">
                                —
                            </span>
                        </div>
                        <button type="button" className="stat-pill stat-manuales" id="statManuales" hidden title="Clic: ver solo las filas con cambios manuales">
                            ✏️ Cambios manuales:
                            {' '}
                            <span className="stat-val" id="statManualesN">
                                0
                            </span>
                        </button>
                    </div>
                </div>
                <div className="aviso-edicion" id="avisoEdicion" role="status">
                    <strong>
                        ✏️ Modo edición
                    </strong>
                    {' '}
                    <span>
                        Haz clic en un valor de una cuenta para cambiarlo ·
                        {' '}
                        <kbd>
                            Enter
                        </kbd>
                        {' '}
                        guarda ·
                        {' '}
                        <kbd>
                            Esc
                        </kbd>
                        {' '}
                        cancela · déjalo vacío o usa ↺ para volver al valor calculado.
                    </span>
                    {' '}
                    <span>
                        Las celdas
                        {' '}
                        <span style={{ background: "var(--c-amber-lt)", padding: "0 .3rem", borderLeft: "3px solid var(--c-amber)" }}>
                            resaltadas
                        </span>
                        {' '}
                        son manuales: recalcular el presupuesto no las cambia.
                    </span>
                </div>
                <div className="table-wrap">
                    <div className="loading-overlay active" id="loadingOverlay">
                        <div className="spinner">
                        </div>
                        <span id="loadingText" style={{ fontSize: ".85rem", color: "var(--c-muted)" }}>
                            Cargando datos...
                        </span>
                    </div>
                    <div className="table-scroll">
                        <table className="consolidado" id="presupuestadoTable">
                            <thead>
                                <tr>
                                    <th className="sortable" data-col="mcncuenta">
                                        Cuenta
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="sortable" data-col="ctanombre">
                                        Nombre Cuenta
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Enero">
                                        Enero
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Febrero">
                                        Febrero
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Marzo">
                                        Marzo
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Abril">
                                        Abril
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Mayo">
                                        Mayo
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Junio">
                                        Junio
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Julio">
                                        Julio
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Agosto">
                                        Agosto
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Septiembre">
                                        Septiembre
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Octubre">
                                        Octubre
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Noviembre">
                                        Noviembre
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num sortable" data-col="Diciembre">
                                        Diciembre
                                        {' '}
                                        <span className="sort-icon">
                                        </span>
                                    </th>
                                    <th className="num col-total">
                                        Total
                                    </th>
                                </tr>
                            </thead>
                            <tbody id="presupuestadoBody">
                                <tr className="empty-row">
                                    <td colSpan="15">
                                        ⏳ Cargando datos...
                                    </td>
                                </tr>
                            </tbody>
                            <tfoot id="presupuestadoFoot">
                                <tr>
                                    <td colSpan="2">
                                        Total general
                                    </td>
                                    <td className="num" id="ft-Enero">
                                        —
                                    </td>
                                    <td className="num" id="ft-Febrero">
                                        —
                                    </td>
                                    <td className="num" id="ft-Marzo">
                                        —
                                    </td>
                                    <td className="num" id="ft-Abril">
                                        —
                                    </td>
                                    <td className="num" id="ft-Mayo">
                                        —
                                    </td>
                                    <td className="num" id="ft-Junio">
                                        —
                                    </td>
                                    <td className="num" id="ft-Julio">
                                        —
                                    </td>
                                    <td className="num" id="ft-Agosto">
                                        —
                                    </td>
                                    <td className="num" id="ft-Septiembre">
                                        —
                                    </td>
                                    <td className="num" id="ft-Octubre">
                                        —
                                    </td>
                                    <td className="num" id="ft-Noviembre">
                                        —
                                    </td>
                                    <td className="num" id="ft-Diciembre">
                                        —
                                    </td>
                                    <td className="num col-total" id="ft-Total">
                                        —
                                    </td>
                                </tr>
                            </tfoot>
                        </table>
                    </div>
                </div>
            </div>
            <div id="toastContainer">
            </div>
            <div id="tooltipCalculo" className="tooltip-calculo" role="tooltip" aria-hidden="true">
            </div>
        </>
    );
}, () => true);

export default function PresupuestadoGeneral() {
    const [datos, error] = useConfigPantalla('presupuestado-general');
    const errorScripts = useScriptsPantalla(SCRIPTS, !!datos, null);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    return (
        <LayoutPresupuesto titulo="Presupuestado General" estilos={ESTILOS}>
            <AvisoError error={error || errorScripts} />
            {datos && (
                <>
                    <DatosJson id="configPantalla" valor={datos} />
                    <DatosJson id="configSubtotales" valor={datos.subtotales} />
                    <Marcado datos={datos} />
                </>
            )}
        </LayoutPresupuesto>
    );
}
