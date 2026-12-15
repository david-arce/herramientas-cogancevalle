import { memo } from 'react';
import LayoutPresupuesto from '../../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto } from '../comun.jsx';
import { AvisoError, DatosJson, useConfigPantalla, useScriptsPantalla } from './comun.jsx';
import { cargarXlsx } from '../cuentas/sheetjs.js';

/**
 * Carga de la base consolidada (tabla directa, formato B y Excel) y consulta / borrado de lo
 * cargado. Antes templates/presupuesto_consolidado/carga_consolidado_base.html (+ el parcial
 * _sede_origen.html); todo lo hace scripts/carga_consolidado_base.js. Sedes, orígenes y
 * años vienen del API. SheetJS (para leer el Excel) se carga del CDN, como antes.
 */
const ESTILOS = [cssPresupuesto('carga_consolidado_base.css')];
const MODULO = () => import('../scripts/carga_consolidado_base.js');

const ESTILO_CHECK = {
    display: 'flex', alignItems: 'center', gap: '5px', marginTop: '4px', fontSize: '11.5px',
    color: 'var(--muted)', fontWeight: 400, textTransform: 'none', letterSpacing: 0, cursor: 'pointer',
};

const opciones = (lista) => lista.map(([clave, etiqueta]) => <option key={clave} value={clave}>{etiqueta}</option>);

/** Antes el parcial _sede_origen.html. `sufijo` distingue los ids: Directa, DirectaB, Excel. */
function SedeOrigen({ sufijo, nota = '', datos }) {
    return (
        <div className="sede-origen-row">
            <label>
                Sede <span style={{ color: 'var(--danger)' }}>*</span>
                <select id={`selectSede${sufijo}`} defaultValue="">
                    <option value="">— Selecciona —</option>
                    {opciones(datos.sedes)}
                </select>
                <label style={ESTILO_CHECK}>
                    <input type="checkbox" id={`chkSinSede${sufijo}`} style={{ cursor: 'pointer', accentColor: 'var(--accent)' }} />
                    Sin sede (guardar vacío)
                </label>
            </label>
            <label>
                Origen <span style={{ color: 'var(--danger)' }}>*</span>
                <select id={`selectOrigen${sufijo}`} defaultValue={datos.origenes[0]?.[0] ?? ''}>
                    <option value="">— Selecciona —</option>
                    {opciones(datos.origenes)}
                </select>
                <label style={ESTILO_CHECK}>
                    <input type="checkbox" id={`chkSinOrigen${sufijo}`} style={{ cursor: 'pointer', accentColor: 'var(--accent)' }} />
                    Sin origen (guardar vacío)
                </label>
            </label>
            <span className="sede-origen-note">⚠ Todos los registros{nota} se guardarán con esta sede y origen.</span>
        </div>
    );
}

// El HTML de la plantilla: lo maneja el módulo de la pantalla (scripts/), así que React no lo vuelve a pintar.
const Marcado = memo(function Marcado({ datos }) {
    return (
        <>
            <div className="ctb-wrap">
                <div className="ctb-header">
                    <div>
                        <div className="ctb-title">
                            📥 Carga de Datos — Consolidado Base
                        </div>
                        <div className="ctb-subtitle">
                            Ingresa registros de ventas, costos y gastos por cuenta y mes
                        </div>
                    </div>
                    <div className="ctb-actions">
                        <button className="btn" id="btnDescargarPlantilla">
                            📄 Plantilla Excel
                        </button>
                        {' '}
                        <button className="btn" id="btnVerHistorial">
                            📋 Ver historial
                        </button>
                        {' '}
                        <button className="btn btn-danger" id="btnBorrarTodo">
                            🗑️ Borrar todos los datos
                        </button>
                    </div>
                </div>
                <div className="ctb-tabs">
                    <button className="ctb-tab active" data-tab="tab-directa">
                        ⌨️ Tabla Directa
                    </button>
                    {' '}
                    <button className="ctb-tab" data-tab="tab-excel">
                        📊 Importar Excel
                    </button>
                    {' '}
                    <button className="ctb-tab" data-tab="tab-historial">
                        📋 Historial
                    </button>
                </div>
                <div className="ctb-panel active" id="tab-directa">
                    <div className="ctb-tabs" style={{ marginBottom: "16px" }}>
                        <button className="ctb-tab" data-subtab="subtab-fmtA">
                            📅 Formato A — Fecha vertical
                        </button>
                        {' '}
                        <button className="ctb-tab active" data-subtab="subtab-fmtB">
                            📊 Formato B — Meses horizontales
                        </button>
                    </div>
                    <div className="ctb-subpanel" id="subtab-fmtA" style={{ display: "none" }}>
                        <SedeOrigen sufijo="Directa" datos={datos} />
                        <div className="ctb-card">
                            <div className="ctb-card-title">
                                Tabla de entrada directa — Formato A
                            </div>
                            <p className="paste-hint">
                                Pega datos desde Excel con
                                {' '}
                                <code>
                                    Ctrl+V
                                </code>
                                {' '}
                                sobre cualquier celda, o escríbelos directamente. Las columnas son fijas. Navega con
                                {' '}
                                <code>
                                    Tab
                                </code>
                                ,
                                {' '}
                                <code>
                                    Enter
                                </code>
                                {' '}
                                y las flechas. La fecha debe estar en formato
                                {' '}
                                <code>
                                    YYYY-MM-DD
                                </code>
                                .
                            </p>
                            <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", marginBottom: "10px" }}>
                                <label style={{ display: "flex", alignItems: "center", gap: "5px", fontSize: "12px", color: "var(--muted)", cursor: "pointer" }}>
                                    <input type="checkbox" id="chkMostrarCcostoDirecta" style={{ cursor: "pointer", accentColor: "var(--accent)" }} />
                                    {' '}
                                    Mostrar centro de costo
                                </label>
                                {' '}
                                <button className="btn" id="btnDirectaAddRows">
                                    ➕ Agregar
                                </button>
                                <div style={{ display: "flex", alignItems: "center", gap: "5px", fontSize: "12px", color: "var(--muted)" }}>
                                    <input type="number" id="directaNumRows" defaultValue="10" min="1" max="500" style={{ width: "52px", padding: "3px 6px", border: "1px solid var(--border2)", borderRadius: "5px", fontSize: "12px", textAlign: "center" }} />
                                    {' '}
                                    filas
                                </div>
                                <button className="btn" id="btnDirectaClear">
                                    ✕ Limpiar tabla
                                </button>
                                {' '}
                                <button className="btn btn-primary" id="btnDirectaValidar">
                                    🔍 Validar
                                </button>
                                {' '}
                                <span style={{ fontSize: "12px", color: "var(--muted)" }} id="directaRowCount">
                                </span>
                                <div id="directaStatusBadges" style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                                </div>
                            </div>
                            <div className="preview-wrap hide-ccosto" id="directaGridWrap">
                                <table className="preview-table" id="directaGrid">
                                    <thead>
                                        <tr id="directaGridHead">
                                            <th style={{ width: "36px", minWidth: "36px", position: "sticky", left: "0", zIndex: "3", background: "#f1f3f6" }}>
                                                #
                                            </th>
                                        </tr>
                                    </thead>
                                    <tbody id="directaGridBody">
                                    </tbody>
                                </table>
                            </div>
                            <div className="progress-wrap" id="directaProgressWrap">
                                <div className="progress-bar-bg">
                                    <div className="progress-bar-fill" id="directaProgressFill">
                                    </div>
                                </div>
                                <div className="progress-label" id="directaProgressLabel">
                                    Preparando...
                                </div>
                            </div>
                            <div style={{ display: "flex", gap: "8px", marginTop: "14px", flexWrap: "wrap", alignItems: "center" }}>
                                <button className="btn btn-success" id="btnDirectaCargar" disabled>
                                    ✅ Cargar a base de datos
                                    {' '}
                                    <span id="directaValidCount">
                                    </span>
                                </button>
                                {' '}
                                <span style={{ fontSize: "12px", color: "var(--muted)" }}>
                                    Los registros duplicados se actualizarán.
                                </span>
                            </div>
                        </div>
                    </div>
                    <div className="ctb-subpanel active" id="subtab-fmtB">
                        <SedeOrigen sufijo="DirectaB" datos={datos} />
                        <div className="ctb-card">
                            <div className="ctb-card-title">
                                Tabla de entrada directa — Formato B
                            </div>
                            <p className="paste-hint">
                                Cada fila representa una cuenta con su valor para cada mes. Pega desde Excel con
                                {' '}
                                <code>
                                    Ctrl+V
                                </code>
                                {' '}
                                sobre cualquier celda. Columnas
                                {' '}
                                <span style={{ color: "var(--danger)", fontWeight: "700" }}>
                                    *
                                </span>
                                {' '}
                                son obligatorias. Los valores numéricos pueden tener formato colombiano (
                                <code>
                                    1.234.567
                                </code>
                                ). La columna
                                {' '}
                                <code>
                                    total
                                </code>
                                {' '}
                                se calcula sola y no es editable.
                            </p>
                            <div style={{ display: "flex", gap: "12px", alignItems: "center", flexWrap: "wrap", marginBottom: "10px" }}>
                                <label style={{ fontSize: "12px", color: "var(--muted)", display: "flex", alignItems: "center", gap: "6px", fontWeight: "600" }}>
                                    Año:
                                    {' '}
                                    <input type="number" id="directaBAnio" defaultValue={datos.anio_actual} min={datos.anio_min} max={datos.anio_max} style={{ width: "78px", padding: "4px 8px", border: "1px solid var(--border2)", borderRadius: "5px", fontSize: "13px" }} />
                                </label>
                                {' '}
                                <span style={{ fontSize: "11px", color: "var(--muted)" }}>
                                    Cada mes se guardará como YYYY-MM-01
                                </span>
                                <div style={{ flex: "1" }}>
                                </div>
                                <label style={{ display: "flex", alignItems: "center", gap: "5px", fontSize: "12px", color: "var(--muted)", cursor: "pointer" }}>
                                    <input type="checkbox" id="chkMostrarCcostoDirectaB" style={{ cursor: "pointer", accentColor: "var(--accent)" }} />
                                    {' '}
                                    Mostrar centro de costo
                                </label>
                                {' '}
                                <button className="btn" id="btnDirectaBAddRows">
                                    ➕ Agregar
                                </button>
                                <div style={{ display: "flex", alignItems: "center", gap: "5px", fontSize: "12px", color: "var(--muted)" }}>
                                    <input type="number" id="directaBNumRows" defaultValue="10" min="1" max="500" style={{ width: "52px", padding: "3px 6px", border: "1px solid var(--border2)", borderRadius: "5px", fontSize: "12px", textAlign: "center" }} />
                                    {' '}
                                    filas
                                </div>
                                <button className="btn" id="btnDirectaBClear">
                                    ✕ Limpiar
                                </button>
                                {' '}
                                <button className="btn btn-primary" id="btnDirectaBValidar">
                                    🔍 Validar
                                </button>
                                {' '}
                                <span style={{ fontSize: "12px", color: "var(--muted)" }} id="directaBRowCount">
                                </span>
                            </div>
                            <div id="directaBStatusBadges" style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginBottom: "8px" }}>
                            </div>
                            <div className="preview-wrap hide-ccosto" id="directaBGridWrap">
                                <table className="preview-table" id="directaBGrid">
                                    <thead>
                                        <tr id="directaBGridHead">
                                            <th style={{ width: "36px", minWidth: "36px", position: "sticky", left: "0", zIndex: "3", background: "#f1f3f6" }}>
                                                #
                                            </th>
                                        </tr>
                                    </thead>
                                    <tbody id="directaBGridBody">
                                    </tbody>
                                </table>
                            </div>
                            <div className="progress-wrap" id="directaBProgressWrap">
                                <div className="progress-bar-bg">
                                    <div className="progress-bar-fill" id="directaBProgressFill">
                                    </div>
                                </div>
                                <div className="progress-label" id="directaBProgressLabel">
                                    Preparando...
                                </div>
                            </div>
                            <div style={{ display: "flex", gap: "8px", marginTop: "14px", flexWrap: "wrap", alignItems: "center" }}>
                                <button className="btn btn-success" id="btnDirectaBCargar" disabled>
                                    ✅ Cargar a base de datos
                                    {' '}
                                    <span id="directaBValidCount">
                                    </span>
                                </button>
                                {' '}
                                <span style={{ fontSize: "12px", color: "var(--muted)" }}>
                                    Los registros duplicados se actualizarán.
                                </span>
                            </div>
                        </div>
                    </div>
                </div>
                <div className="ctb-panel" id="tab-excel">
                    <SedeOrigen sufijo="Excel" nota=" del archivo" datos={datos} />
                    <div className="ctb-card">
                        <div className="ctb-card-title">
                            Formatos aceptados
                        </div>
                        <div style={{ marginBottom: "14px" }}>
                            <div style={{ fontSize: "12px", fontWeight: "600", color: "var(--accent)", marginBottom: "6px" }}>
                                📅 Formato A — Columna de fecha vertical (un registro por fila)
                            </div>
                            <div className="col-ref">
                                <div className="col-pill">
                                    <span className="req">
                                        *
                                    </span>
                                    {' '}
                                    mcncuenta
                                </div>
                                <div className="col-pill">
                                    <span className="opt">
                                        opt
                                    </span>
                                    {' '}
                                    mcnccosto
                                </div>
                                <div className="col-pill">
                                    <span className="req">
                                        *
                                    </span>
                                    {' '}
                                    ctanombre
                                </div>
                                <div className="col-pill">
                                    <span className="req">
                                        *
                                    </span>
                                    {' '}
                                    mcnfecha
                                    {' '}
                                    <small>
                                        (YYYY-MM-DD)
                                    </small>
                                </div>
                                <div className="col-pill">
                                    <span className="req">
                                        *
                                    </span>
                                    {' '}
                                    valor
                                </div>
                                <div className="col-pill">
                                    <span className="opt">
                                        opt
                                    </span>
                                    {' '}
                                    total_anual
                                </div>
                            </div>
                        </div>
                        <div>
                            <div style={{ fontSize: "12px", fontWeight: "600", color: "#7c3aed", marginBottom: "6px" }}>
                                📊 Formato B — Meses horizontales (una fila por cuenta)
                            </div>
                            <div className="col-ref">
                                <div className="col-pill" style={{ borderColor: "#c4b5fd" }}>
                                    <span className="req">
                                        *
                                    </span>
                                    {' '}
                                    cuenta
                                </div>
                                <div className="col-pill" style={{ borderColor: "#c4b5fd" }}>
                                    <span className="opt">
                                        opt
                                    </span>
                                    {' '}
                                    centro de costo
                                </div>
                                <div className="col-pill" style={{ borderColor: "#c4b5fd" }}>
                                    <span className="req">
                                        *
                                    </span>
                                    {' '}
                                    nombre cuenta
                                </div>
                                <div className="col-pill" style={{ borderColor: "#c4b5fd" }}>
                                    enero … diciembre
                                </div>
                                <div className="col-pill" style={{ borderColor: "#c4b5fd" }}>
                                    <span className="opt">
                                        opt
                                    </span>
                                    {' '}
                                    total
                                </div>
                            </div>
                        </div>
                        <p className="paste-hint" style={{ marginTop: "12px" }}>
                            El sistema detecta el formato automáticamente según los encabezados del archivo.
                        </p>
                    </div>
                    <div className="ctb-card">
                        <div className="ctb-card-title">
                            Importar desde archivo Excel
                        </div>
                        <div style={{ display: "flex", alignItems: "center", gap: "10px", marginBottom: "14px", flexWrap: "wrap" }}>
                            <label style={{ fontSize: "12px", color: "var(--muted)", display: "flex", alignItems: "center", gap: "6px" }}>
                                Año para meses horizontales:
                                {' '}
                                <input type="number" id="inputAnioHorizontalExcel" defaultValue={datos.anio_actual} min={datos.anio_min} max={datos.anio_max} style={{ width: "80px", padding: "4px 8px", border: "1px solid var(--border2)", borderRadius: "5px", fontSize: "13px" }} />
                            </label>
                            {' '}
                            <span style={{ fontSize: "11px", color: "var(--muted)" }}>
                                Se usa si el Excel tiene columnas enero…diciembre
                            </span>
                        </div>
                        <div className="drop-zone" id="dropZone">
                            <input type="file" id="inputExcelCtb" accept=".xlsx,.xls" />
                            <div className="drop-zone-icon">
                                📂
                            </div>
                            <div>
                                Arrastra un archivo
                                {' '}
                                <strong>
                                    .xlsx
                                </strong>
                                {' '}
                                aquí o haz clic para seleccionarlo
                            </div>
                            <div style={{ fontSize: "12px", marginTop: "6px" }}>
                                Acepta Formato A (fecha vertical) y Formato B (meses horizontales)
                            </div>
                        </div>
                        <div id="excelFileName" style={{ marginTop: "10px", fontSize: "13px", color: "var(--muted)" }}>
                        </div>
                    </div>
                    <div className="ctb-card" id="excelPreviewCard" style={{ display: "none" }}>
                        <div className="ctb-card-title">
                            Vista previa
                        </div>
                        <div className="preview-status" id="excelPreviewStatus">
                        </div>
                        <div className="preview-wrap">
                            <table className="preview-table" id="excelPreviewTable">
                                <thead>
                                    <tr id="excelPreviewHead">
                                    </tr>
                                </thead>
                                <tbody id="excelPreviewBody">
                                </tbody>
                            </table>
                        </div>
                        <div className="progress-wrap" id="excelProgressWrap">
                            <div className="progress-bar-bg">
                                <div className="progress-bar-fill" id="excelProgressFill">
                                </div>
                            </div>
                            <div className="progress-label" id="excelProgressLabel">
                                Preparando...
                            </div>
                        </div>
                        <div style={{ display: "flex", gap: "8px", marginTop: "14px", flexWrap: "wrap" }}>
                            <button className="btn btn-success" id="btnCargarExcel" disabled>
                                ✅ Cargar a base de datos
                                {' '}
                                <span id="excelCount">
                                </span>
                            </button>
                        </div>
                    </div>
                </div>
                <div className="ctb-panel" id="tab-historial">
                    <div className="ctb-card">
                        <div className="ctb-card-title">
                            Datos en base de datos
                        </div>
                        <div className="hist-filters">
                            <input type="text" id="histSearch" placeholder="Filtrar por cuenta o nombre..." />
                            <div id="fltSede">
                            </div>
                            <div id="fltOrigen">
                            </div>
                            <div id="fltFecha">
                            </div>
                            <div id="fltCuenta">
                            </div>
                            <div id="fltNombre">
                            </div>
                            <button className="btn" id="btnRefreshHist">
                                🔄 Actualizar
                            </button>
                            {' '}
                            <button className="btn" id="btnLimpiarFiltrosHist">
                                ✕ Limpiar filtros
                            </button>
                            {' '}
                            <button className="btn btn-danger" id="btnEliminarSeleccionados" disabled style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                                🗑️ Eliminar seleccionados
                                {' '}
                                <span id="selCount" className="btn-count">
                                </span>
                            </button>
                            {' '}
                            <button className="btn btn-danger" id="btnEliminarFiltrado" disabled title="Aplica un filtro o una búsqueda primero (para borrar todo usa “Borrar todos los datos”)">
                                🗑️ Eliminar todo lo filtrado
                                {' '}
                                <span id="filtradoCount" className="btn-count">
                                </span>
                            </button>
                            {' '}
                            <span style={{ fontSize: "12px", color: "var(--muted)" }} id="histCount">
                            </span>
                        </div>
                        <div className="preview-wrap hist-scroll">
                            <table className="hist-table" id="histTable">
                                <thead>
                                    <tr>
                                        <th style={{ width: "36px", textAlign: "center" }}>
                                            <input type="checkbox" id="histCheckAll" title="Seleccionar las filas visibles (máximo 1.000)" style={{ cursor: "pointer" }} />
                                        </th>
                                        <th>
                                            Cuenta
                                        </th>
                                        <th>
                                            Costo
                                        </th>
                                        <th>
                                            Nombre
                                        </th>
                                        <th>
                                            Fecha
                                        </th>
                                        <th className="num">
                                            Valor
                                        </th>
                                        <th className="num">
                                            Total Anual
                                        </th>
                                        <th>
                                            Sede
                                        </th>
                                        <th>
                                            Origen
                                        </th>
                                        <th>
                                            Acción
                                        </th>
                                    </tr>
                                </thead>
                                <tbody id="histBody">
                                    <tr>
                                        <td colSpan="10" style={{ textAlign: "center", color: "var(--muted)", padding: "24px" }}>
                                            Cargando...
                                        </td>
                                    </tr>
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>
            <div id="toastCtb">
            </div>
            <div id="modalBorrar" style={{ display: "none", position: "fixed", inset: "0", background: "rgba(0,0,0,.45)", zIndex: "9000", alignItems: "center", justifyContent: "center" }}>
                <div style={{ background: "#fff", borderRadius: "10px", padding: "28px", width: "420px", maxWidth: "92vw", boxShadow: "0 8px 32px rgba(0,0,0,.22)" }}>
                    <div style={{ fontSize: "15px", fontWeight: "600", marginBottom: "10px" }}>
                        ⚠️ Confirmar borrado
                    </div>
                    <p style={{ fontSize: "13px", color: "var(--muted)", margin: "0 0 14px" }}>
                        Puedes borrar todos los datos o filtrar por sede y/u origen. Sin filtros se elimina
                        {' '}
                        <strong>
                            todo
                        </strong>
                        .
                    </p>
                    <div style={{ display: "flex", flexDirection: "column", gap: "10px", marginBottom: "18px" }}>
                        <label style={{ fontSize: "12px", fontWeight: "600", color: "var(--muted)", display: "flex", flexDirection: "column", gap: "4px" }}>
                            Sede (opcional)
                            {' '}
                            <select id="borrarFilterSede" style={{ padding: "6px 10px", border: "1px solid var(--border2)", borderRadius: "6px", fontSize: "13px" }}>
                                <option value="">
                                    Todas las sedes
                                </option>
                                {opciones(datos.sedes)}
                            </select>
                        </label>
                        {' '}
                        <label style={{ fontSize: "12px", fontWeight: "600", color: "var(--muted)", display: "flex", flexDirection: "column", gap: "4px" }}>
                            Origen (opcional)
                            {' '}
                            <select id="borrarFilterOrigen" style={{ padding: "6px 10px", border: "1px solid var(--border2)", borderRadius: "6px", fontSize: "13px" }}>
                                <option value="">
                                    Todos los orígenes
                                </option>
                                {opciones(datos.origenes)}
                            </select>
                        </label>
                    </div>
                    <p style={{ fontSize: "12px", color: "var(--danger)", margin: "0 0 16px" }}>
                        Esta acción no se puede deshacer.
                    </p>
                    <div style={{ display: "flex", gap: "8px", justifyContent: "flex-end" }}>
                        <button className="btn" id="cancelBorrar">
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn btn-danger" id="confirmBorrar">
                            🗑️ Borrar
                        </button>
                    </div>
                </div>
            </div>
        </>
    );
}, () => true);

export default function CargaConsolidadoBase() {
    const [datos, error] = useConfigPantalla('carga-consolidado-base');
    const errorScripts = useScriptsPantalla(MODULO, !!datos, cargarXlsx);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    return (
        <LayoutPresupuesto titulo="Carga Consolidado Base" estilos={ESTILOS}>
            <AvisoError error={error || errorScripts} />
            {datos && (
                <>
                    <DatosJson id="configPantalla" valor={datos} />
                    <Marcado datos={datos} />
                </>
            )}
        </LayoutPresupuesto>
    );
}
