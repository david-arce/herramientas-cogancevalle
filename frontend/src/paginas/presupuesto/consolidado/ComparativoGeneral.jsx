import { memo } from 'react';
import LayoutPresupuesto from '../../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto } from '../comun.jsx';
import { AvisoError, DatosJson, SCRIPTS_SUBTOTALES, useConfigPantalla, useScriptsPantalla } from './comun.jsx';

/**
 * Comparativo general Ejecutado vs Presupuestado (4 sedes + total) con comentarios.
 * Antes templates/comparativo/comparativo_general.html; la tabla la arma
 * static/js/comparativo_general.js (sufijos de año: del API).
 */
const ESTILOS = [cssPresupuesto('consolidado_sedes.css'), cssPresupuesto('sedes_tabs.css'), cssPresupuesto('comparativo_general.css')];
const SCRIPTS = [...SCRIPTS_SUBTOTALES, ['/static/js/comparativo_general.js', 'crearCeldaComentario']];

// El HTML de la plantilla: lo maneja el JS clásico, así que React no lo vuelve a pintar.
const Marcado = memo(function Marcado({ datos }) {
    return (
        <>
            <div className="consolidado-wrap comparativo">
                <div className="consolidado-header">
                    <div className="consolidado-title">
                        📊 Comparativo Consolidado vs Presupuestado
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
                        {' '}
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
                        <button className="tab-btn" data-sede="consolidado">
                            Total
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
                            Acumulado Consolidado:
                            {' '}
                            <span className="stat-val" id="statTotalC">
                                —
                            </span>
                        </div>
                        <div className="stat-pill stat-indigo">
                            Acumulado Presupuestado:
                            {' '}
                            <span className="stat-val" id="statTotalP">
                                —
                            </span>
                        </div>
                    </div>
                </div>
                <div className="table-wrap">
                    <div className="loading-overlay active" id="loadingOverlay">
                        <div className="spinner">
                        </div>
                        <span style={{ fontSize: ".85rem", color: "var(--c-muted)" }}>
                            Cargando datos...
                        </span>
                    </div>
                    <div className="table-scroll">
                        <table className="consolidado" id="comparativoTable">
                            <thead>
                                <tr className="grp-row" id="grpRow">
                                    <th className="th-fixed th-cuenta">
                                        CUENTA
                                    </th>
                                    <th className="th-fixed th-nombre">
                                        NOMBRE CUENTA
                                    </th>
                                    <th colSpan="4" className="col-sep col-acum">
                                        Acumulado Año
                                    </th>
                                    <th className="th-comentario">
                                        COMENTARIOS
                                    </th>
                                </tr>
                                <tr className="sub-row" id="subRow">
                                    <th className="th-fixed th-cuenta">
                                    </th>
                                    <th className="th-fixed th-nombre">
                                    </th>
                                    <th className="col-sep col-acum" id="lbl-acum-c">
                                        Consolidado
                                    </th>
                                    <th className="col-acum" id="lbl-acum-p">
                                        Presupuestado
                                    </th>
                                    <th className="col-acum">
                                        DIF
                                    </th>
                                    <th className="col-acum">
                                        %
                                    </th>
                                    <th className="th-comentario">
                                    </th>
                                </tr>
                            </thead>
                            <tbody id="comparativoBody">
                                <tr className="empty-row">
                                    <td colSpan="55">
                                        ⏳ Cargando datos...
                                    </td>
                                </tr>
                            </tbody>
                            <tfoot id="comparativoFoot">
                            </tfoot>
                        </table>
                    </div>
                </div>
            </div>
            <div id="toastContainer">
            </div>
        </>
    );
}, () => true);

export default function ComparativoGeneral() {
    const [datos, error] = useConfigPantalla('comparativo-general');
    const errorScripts = useScriptsPantalla(SCRIPTS, !!datos, null);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    return (
        <LayoutPresupuesto titulo="Comparativo General" estilos={ESTILOS}>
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
