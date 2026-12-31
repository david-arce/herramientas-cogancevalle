import { memo } from 'react';
import Pagina from '../../../componentes/Pagina.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto } from '../comun.jsx';
import { AvisoError, DatosJson, en, useConfigPantalla, useScriptsPantalla } from './comun.jsx';

/**
 * Tabla dinámica del consolidado (cuenta → vínculo → detalle): filtros, edición, renombrar,
 * eliminar, redistribuir un mes e inflación. Antes templates/presupuesto_consolidado/
 * tabla_dinamica.html, una página propia (sin la barra lateral). Todo lo hace
 * scripts/tabla_dinamica.js; los botones llaman a sus funciones globales con `en(...)`,
 * el mismo código que tenían los onclick de la plantilla.
 */
const ESTILOS = [cssPresupuesto('tabla_dinamica.css')];
const MODULO = () => import('../scripts/tabla_dinamica.js');

// El HTML de la plantilla: lo maneja el módulo de la pantalla (scripts/), así que React no lo vuelve a pintar.
const Marcado = memo(function Marcado() {
    return (
        <>
            <div className="container">
                <div className="header">
                    <h1>
                        📊 Tabla Dinámica - Consolidado Financiero
                    </h1>
                    <p>
                        Jerarquía: Cuenta → Vínculo → Detalle
                    </p>
                </div>
                <div className="filters-section">
                    <div className="filters-head">
                        <h3>
                            🔍 Filtros
                        </h3>
                        <div className="busqueda-general">
                            <svg width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24" aria-hidden="true">
                                <circle cx="11" cy="11" r="8" />
                                <path d="m21 21-4.35-4.35" />
                            </svg>
                            {' '}
                            <input type="search" id="busquedaGeneral" autoComplete="off" placeholder="Búsqueda general: cuenta, vínculo, detalle o responsable..." aria-label="Búsqueda general en la tabla dinámica" />
                            {' '}
                            <button type="button" id="busquedaGeneralLimpiar" title="Limpiar búsqueda" hidden>
                                ✕
                            </button>
                        </div>
                    </div>
                    <div className="filters-grid">
                        <div className="filter-group">
                            <label>
                                Cuenta
                            </label>
                            <div className="filter-dropdown">
                                <button className="filter-btn" onClick={en("toggleFilter('cuenta')")}>
                                    <span id="cuenta-text">
                                        Todos
                                    </span>
                                    <span className="arrow">
                                        ▼
                                    </span>
                                </button>
                                <div id="filter-cuenta" className="filter-panel">
                                    <div className="filter-search">
                                        <input type="text" id="search-cuenta" placeholder="Buscar..." onKeyUp={en("filtrarOpciones('cuenta')")} />
                                    </div>
                                    <div className="filter-options">
                                        <label className="filter-option">
                                            <input type="checkbox" className="select-all" onChange={en("seleccionarTodos('cuenta', this.checked)")} />
                                            <span>
                                                (Seleccionar todo)
                                            </span>
                                        </label>
                                        <div id="options-cuenta">
                                        </div>
                                    </div>
                                    <div className="filter-actions">
                                        <button onClick={en("aplicarFiltro('cuenta')")}>
                                            Aplicar
                                        </button>
                                        {' '}
                                        <button onClick={en("limpiarFiltro('cuenta')")}>
                                            Limpiar
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div className="filter-group">
                            <label>
                                Zona
                            </label>
                            <div className="filter-dropdown">
                                <button className="filter-btn" onClick={en("toggleFilter('zona')")}>
                                    <span id="zona-text">
                                        Todos
                                    </span>
                                    <span className="arrow">
                                        ▼
                                    </span>
                                </button>
                                <div id="filter-zona" className="filter-panel">
                                    <div className="filter-search">
                                        <input type="text" id="search-zona" placeholder="Buscar..." onKeyUp={en("filtrarOpciones('zona')")} />
                                    </div>
                                    <div className="filter-options">
                                        <label className="filter-option">
                                            <input type="checkbox" className="select-all" onChange={en("seleccionarTodos('zona', this.checked)")} />
                                            <span>
                                                (Seleccionar todo)
                                            </span>
                                        </label>
                                        <div id="options-zona">
                                        </div>
                                    </div>
                                    <div className="filter-actions">
                                        <button onClick={en("aplicarFiltro('zona')")}>
                                            Aplicar
                                        </button>
                                        {' '}
                                        <button onClick={en("limpiarFiltro('zona')")}>
                                            Limpiar
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div className="filter-group">
                            <label>
                                Destino
                            </label>
                            <div className="filter-dropdown">
                                <button className="filter-btn" onClick={en("toggleFilter('destino')")}>
                                    <span id="destino-text">
                                        Todos
                                    </span>
                                    <span className="arrow">
                                        ▼
                                    </span>
                                </button>
                                <div id="filter-destino" className="filter-panel">
                                    <div className="filter-search">
                                        <input type="text" id="search-destino" placeholder="Buscar..." onKeyUp={en("filtrarOpciones('destino')")} />
                                    </div>
                                    <div className="filter-options">
                                        <label className="filter-option">
                                            <input type="checkbox" className="select-all" onChange={en("seleccionarTodos('destino', this.checked)")} />
                                            <span>
                                                (Seleccionar todo)
                                            </span>
                                        </label>
                                        <div id="options-destino">
                                        </div>
                                    </div>
                                    <div className="filter-actions">
                                        <button onClick={en("aplicarFiltro('destino')")}>
                                            Aplicar
                                        </button>
                                        {' '}
                                        <button onClick={en("limpiarFiltro('destino')")}>
                                            Limpiar
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div className="filter-group">
                            <label>
                                Costo
                            </label>
                            <div className="filter-dropdown">
                                <button className="filter-btn" onClick={en("toggleFilter('costo')")}>
                                    <span id="costo-text">
                                        Todos
                                    </span>
                                    <span className="arrow">
                                        ▼
                                    </span>
                                </button>
                                <div id="filter-costo" className="filter-panel">
                                    <div className="filter-search">
                                        <input type="text" id="search-costo" placeholder="Buscar..." onKeyUp={en("filtrarOpciones('costo')")} />
                                    </div>
                                    <div className="filter-options">
                                        <label className="filter-option">
                                            <input type="checkbox" className="select-all" onChange={en("seleccionarTodos('costo', this.checked)")} />
                                            <span>
                                                (Seleccionar todo)
                                            </span>
                                        </label>
                                        <div id="options-costo">
                                        </div>
                                    </div>
                                    <div className="filter-actions">
                                        <button onClick={en("aplicarFiltro('costo')")}>
                                            Aplicar
                                        </button>
                                        {' '}
                                        <button onClick={en("limpiarFiltro('costo')")}>
                                            Limpiar
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div className="filter-group">
                            <label>
                                Nombre Cuenta
                            </label>
                            <div className="filter-dropdown">
                                <button className="filter-btn" onClick={en("toggleFilter('ctanombre')")}>
                                    <span id="ctanombre-text">
                                        Todos
                                    </span>
                                    <span className="arrow">
                                        ▼
                                    </span>
                                </button>
                                <div id="filter-ctanombre" className="filter-panel">
                                    <div className="filter-search">
                                        <input type="text" id="search-ctanombre" placeholder="Buscar..." onKeyUp={en("filtrarOpciones('ctanombre')")} />
                                    </div>
                                    <div className="filter-options">
                                        <label className="filter-option">
                                            <input type="checkbox" className="select-all" onChange={en("seleccionarTodos('ctanombre', this.checked)")} />
                                            <span>
                                                (Seleccionar todo)
                                            </span>
                                        </label>
                                        <div id="options-ctanombre">
                                        </div>
                                    </div>
                                    <div className="filter-actions">
                                        <button onClick={en("aplicarFiltro('ctanombre')")}>
                                            Aplicar
                                        </button>
                                        {' '}
                                        <button onClick={en("limpiarFiltro('ctanombre')")}>
                                            Limpiar
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div className="filter-group">
                            <label>
                                Responsable
                            </label>
                            <div className="filter-dropdown">
                                <button className="filter-btn" onClick={en("toggleFilter('responsable')")}>
                                    <span id="responsable-text">
                                        Todos
                                    </span>
                                    <span className="arrow">
                                        ▼
                                    </span>
                                </button>
                                <div id="filter-responsable" className="filter-panel">
                                    <div className="filter-search">
                                        <input type="text" id="search-responsable" placeholder="Buscar..." onKeyUp={en("filtrarOpciones('responsable')")} />
                                    </div>
                                    <div className="filter-options">
                                        <label className="filter-option">
                                            <input type="checkbox" className="select-all" onChange={en("seleccionarTodos('responsable', this.checked)")} />
                                            <span>
                                                (Seleccionar todo)
                                            </span>
                                        </label>
                                        <div id="options-responsable">
                                        </div>
                                    </div>
                                    <div className="filter-actions">
                                        <button onClick={en("aplicarFiltro('responsable')")}>
                                            Aplicar
                                        </button>
                                        {' '}
                                        <button onClick={en("limpiarFiltro('responsable')")}>
                                            Limpiar
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
                <div className="controls">
                    <button className="btn btn-primary" onClick={en("cargarDatos()")}>
                        🔄 Cargar Datos
                    </button>
                    {' '}
                    <button className="btn btn-primary" onClick={en("expandirTodo()")}>
                        ➕ Expandir Todo
                    </button>
                    {' '}
                    <button className="btn btn-primary" onClick={en("colapsarTodo()")}>
                        ➖ Colapsar Todo
                    </button>
                    {' '}
                    <button className="btn btn-export" onClick={en("exportarExcel()")}>
                        📥 Exportar a Excel
                    </button>
                    {' '}
                    <button className="btn btn-secundario" onClick={en("restablecerColumnas()")} title="Vuelve al ancho original de todas las columnas">
                        ↔ Restablecer columnas
                    </button>
                </div>
                <div className="inflacion-bar" id="inflacionBar">
                    <div className="ib-left">
                        <span className="ib-title">
                            📈 Inflación
                        </span>
                        <div className="ib-field">
                            <input type="text" id="inflPorcentaje" className="ib-input" placeholder="0.0" onKeyDown={en("_inflBarKeydown(event)")} />
                            {' '}
                            <span className="ib-suffix">
                                %
                            </span>
                        </div>
                        <div className="ib-quick">
                            <button onClick={en("_inflSetPct(3)")}>
                                +3%
                            </button>
                            {' '}
                            <button onClick={en("_inflSetPct(5)")}>
                                +5%
                            </button>
                            {' '}
                            <button onClick={en("_inflSetPct(10)")}>
                                +10%
                            </button>
                        </div>
                    </div>
                    <div className="ib-right">
                        <span className="ib-count" id="inflSeleccionTexto">
                            Ninguna fila seleccionada
                        </span>
                        {' '}
                        <button className="btn-limpiar-sel" onClick={en("limpiarSeleccionInflacion()")}>
                            Limpiar selección
                        </button>
                        {' '}
                        <button className="btn-aplicar-infl" id="btnAplicarInfl" onClick={en("abrirModalInflacion()")} disabled>
                            ⚡ Calcular inflación
                        </button>
                    </div>
                </div>
                <div className="table-container">
                    <div id="loading" className="loading" style={{ display: "none" }}>
                        <div className="spinner">
                        </div>
                        <p>
                            Cargando datos...
                        </p>
                    </div>
                    <table id="tablaDinamica" className="pivot-table">
                        <thead>
                            <tr>
                                <th style={{ width: "38px", textAlign: "center" }}>
                                    <input type="checkbox" id="chkTodasFilas" title="Seleccionar / deseleccionar todo" onChange={en("_inflToggleTodas(this.checked)")} style={{ accentColor: "#f59e0b", cursor: "pointer" }} />
                                </th>
                                <th style={{ minWidth: "130px" }}>
                                    Cta. Contable
                                </th>
                                <th style={{ minWidth: "300px" }}>
                                    Etiquetas de fila
                                </th>
                                <th title="Doble clic en cualquier celda para editar">
                                    Enero
                                </th>
                                <th>
                                    Febrero
                                </th>
                                <th>
                                    Marzo
                                </th>
                                <th>
                                    Abril
                                </th>
                                <th>
                                    Mayo
                                </th>
                                <th>
                                    Junio
                                </th>
                                <th>
                                    Julio
                                </th>
                                <th>
                                    Agosto
                                </th>
                                <th>
                                    Septiembre
                                </th>
                                <th>
                                    Octubre
                                </th>
                                <th>
                                    Noviembre
                                </th>
                                <th>
                                    Diciembre
                                </th>
                                <th className="total-column">
                                    Total
                                </th>
                                <th style={{ width: "100px" }}>
                                    Acciones
                                </th>
                            </tr>
                        </thead>
                        <tbody id="tablaBody">
                            <tr id="emptyState">
                                <td colSpan="17" style={{ textAlign: "center", padding: "48px 24px", color: "#9ca3af" }}>
                                    <div style={{ fontSize: "2.5rem", marginBottom: "10px" }}>
                                        🔍
                                    </div>
                                    <div style={{ fontSize: "1rem", fontWeight: "600", color: "#6b7280", marginBottom: "6px" }}>
                                        Sin datos cargados
                                    </div>
                                    <div style={{ fontSize: ".85rem" }}>
                                        Selecciona un filtro y presiona
                                        {' '}
                                        <strong>
                                            Aplicar
                                        </strong>
                                        , o haz clic en
                                        {' '}
                                        <strong>
                                            🔄 Cargar Datos
                                        </strong>
                                        {' '}
                                        para ver toda la información.
                                    </div>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
                <div className="stats">
                    <div className="stat-card">
                        <h3>
                            Total Cuentas
                        </h3>
                        <div className="value" id="totalCuentas">
                            0
                        </div>
                    </div>
                    <div className="stat-card">
                        <h3>
                            Total Anual
                        </h3>
                        <div className="value" id="totalAnual">
                            $0
                        </div>
                    </div>
                    <div className="stat-card">
                        <h3>
                            Promedio Mensual
                        </h3>
                        <div className="value" id="promedioMensual">
                            $0
                        </div>
                    </div>
                </div>
            </div>
            <div id="modalRegistros" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalRegistros')")}>
                <div className="modal" style={{ width: "min(96vw,780px)" }}>
                    <div className="modal-header">
                        <h2 id="modalRegistrosTitulo">
                            📋 Registros del detalle
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalRegistros')")}>
                            ✕
                        </button>
                    </div>
                    <div style={{ padding: "14px 24px 0", borderBottom: "1px solid #f3f4f6" }}>
                        <div className="reg-filtros">
                            <div className="reg-filtros-title">
                                🔎 Filtrar registros
                                {' '}
                                <span id="regFiltrosBadge" className="reg-filtros-badge" style={{ display: "none" }}>
                                    0 activos
                                </span>
                            </div>
                            <div className="reg-filtros-grid">
                                <div className="reg-filtro-group">
                                    <label>
                                        Fecha del Registro
                                    </label>
                                    <div className="rm-dropdown" id="rmd-fecha">
                                        <button className="rm-btn" onClick={en("_rmToggle('fecha')")}>
                                            <span id="rmd-fecha-text">
                                                Todas
                                            </span>
                                            <span className="rm-arrow">
                                                ▼
                                            </span>
                                        </button>
                                        <div className="rm-panel" id="rm-panel-fecha">
                                            <div className="rm-search">
                                                <input type="text" placeholder="Buscar..." id="rm-search-fecha" onInput={en("_rmFiltrarOpciones('fecha')")} />
                                            </div>
                                            <div className="rm-options" id="rm-opts-fecha">
                                            </div>
                                            <div className="rm-actions">
                                                <button onClick={en("_rmSelTodos('fecha',true)")}>
                                                    Todo
                                                </button>
                                                {' '}
                                                <button onClick={en("_rmSelTodos('fecha',false)")}>
                                                    Ninguno
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                                <div className="reg-filtro-group">
                                    <label>
                                        Zona
                                    </label>
                                    <div className="rm-dropdown" id="rmd-zona">
                                        <button className="rm-btn" onClick={en("_rmToggle('zona')")}>
                                            <span id="rmd-zona-text">
                                                Todas
                                            </span>
                                            <span className="rm-arrow">
                                                ▼
                                            </span>
                                        </button>
                                        <div className="rm-panel" id="rm-panel-zona">
                                            <div className="rm-search">
                                                <input type="text" placeholder="Buscar..." id="rm-search-zona" onInput={en("_rmFiltrarOpciones('zona')")} />
                                            </div>
                                            <div className="rm-options" id="rm-opts-zona">
                                            </div>
                                            <div className="rm-actions">
                                                <button onClick={en("_rmSelTodos('zona',true)")}>
                                                    Todo
                                                </button>
                                                {' '}
                                                <button onClick={en("_rmSelTodos('zona',false)")}>
                                                    Ninguno
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                                <div className="reg-filtro-group">
                                    <label>
                                        Centro de costo
                                    </label>
                                    <div className="rm-dropdown" id="rmd-ccosto">
                                        <button className="rm-btn" onClick={en("_rmToggle('ccosto')")}>
                                            <span id="rmd-ccosto-text">
                                                Todos
                                            </span>
                                            <span className="rm-arrow">
                                                ▼
                                            </span>
                                        </button>
                                        <div className="rm-panel" id="rm-panel-ccosto">
                                            <div className="rm-search">
                                                <input type="text" placeholder="Buscar..." id="rm-search-ccosto" onInput={en("_rmFiltrarOpciones('ccosto')")} />
                                            </div>
                                            <div className="rm-options" id="rm-opts-ccosto">
                                            </div>
                                            <div className="rm-actions">
                                                <button onClick={en("_rmSelTodos('ccosto',true)")}>
                                                    Todo
                                                </button>
                                                {' '}
                                                <button onClick={en("_rmSelTodos('ccosto',false)")}>
                                                    Ninguno
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                                <div className="reg-filtro-group">
                                    <label>
                                        Destino
                                    </label>
                                    <div className="rm-dropdown" id="rmd-destino">
                                        <button className="rm-btn" onClick={en("_rmToggle('destino')")}>
                                            <span id="rmd-destino-text">
                                                Todos
                                            </span>
                                            <span className="rm-arrow">
                                                ▼
                                            </span>
                                        </button>
                                        <div className="rm-panel" id="rm-panel-destino">
                                            <div className="rm-search">
                                                <input type="text" placeholder="Buscar..." id="rm-search-destino" onInput={en("_rmFiltrarOpciones('destino')")} />
                                            </div>
                                            <div className="rm-options" id="rm-opts-destino">
                                            </div>
                                            <div className="rm-actions">
                                                <button onClick={en("_rmSelTodos('destino',true)")}>
                                                    Todo
                                                </button>
                                                {' '}
                                                <button onClick={en("_rmSelTodos('destino',false)")}>
                                                    Ninguno
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                                <div className="reg-filtros-actions">
                                    <button className="btn-filtrar" onClick={en("aplicarFiltrosRegistros()")}>
                                        Filtrar
                                    </button>
                                    {' '}
                                    <button className="btn-limpiar-filtros" onClick={en("limpiarFiltrosRegistros()")}>
                                        ✕
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>
                    <div className="modal-body" id="modalRegistrosBody">
                        <div className="modal-loading">
                            <div className="mini-spinner">
                            </div>
                            <span>
                                Cargando registros...
                            </span>
                        </div>
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalRegistros')")}>
                            Cerrar
                        </button>
                    </div>
                </div>
            </div>
            <div id="modalEditar" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalEditar')")}>
                <div className="modal">
                    <div className="modal-header">
                        <h2>
                            ✏️ Editar Registro
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalEditar')")}>
                            ✕
                        </button>
                    </div>
                    <div className="modal-body">
                        <div className="edit-form" id="editForm">
                            <div className="form-group">
                                <label>
                                    Fecha (serial Excel)
                                </label>
                                {' '}
                                <input type="text" id="edit-mcnfecha" disabled style={{ background: "#f3f4f6", color: "#9ca3af", cursor: "not-allowed" }} />
                            </div>
                            <div className="form-group">
                                <label>
                                    Fecha legible
                                </label>
                                {' '}
                                <input type="text" id="edit-mcnfecha-legible" disabled style={{ background: "#f3f4f6", color: "#374151", cursor: "not-allowed", fontWeight: "600" }} />
                            </div>
                            <div className="form-group">
                                <label>
                                    Cuenta
                                </label>
                                {' '}
                                <input type="text" id="edit-mcncuenta" disabled style={{ background: "#f3f4f6", color: "#9ca3af", cursor: "not-allowed" }} />
                            </div>
                            <div className="form-group">
                                <label>
                                    Zona
                                </label>
                                {' '}
                                <input type="text" id="edit-mcnzona" placeholder="Ingresa zona..." />
                            </div>
                            <div className="form-group">
                                <label>
                                    Destino
                                </label>
                                {' '}
                                <input type="text" id="edit-mcndestino" />
                            </div>
                            <div className="form-group">
                                <label>
                                    Centro de Costo
                                </label>
                                {' '}
                                <input type="text" id="edit-mcnccosto" placeholder="Ingresa centro de costo..." />
                            </div>
                            <div className="form-group">
                                <label>
                                    Valor Débito
                                </label>
                                {' '}
                                <input type="text" id="edit-mcnvaldebi" onFocus={en("quitarFormato(this)")} onBlur={en("aplicarFormato(this)")} />
                            </div>
                            <div className="form-group">
                                <label>
                                    Valor Crédito
                                </label>
                                {' '}
                                <input type="text" id="edit-mcnvalcred" onFocus={en("quitarFormato(this)")} onBlur={en("aplicarFormato(this)")} />
                            </div>
                            <div className="form-group full">
                                <label>
                                    Detalle
                                </label>
                                {' '}
                                <input type="text" id="edit-mcndetalle" />
                            </div>
                            <div className="form-group full">
                                <label>
                                    Nombre Cuenta (ctanombre)
                                </label>
                                {' '}
                                <input type="text" id="edit-ctanombre" />
                            </div>
                            <div className="form-group full">
                                <label>
                                    Nombre Vínculo (vinnombre)
                                </label>
                                {' '}
                                <input type="text" id="edit-vinnombre" />
                            </div>
                        </div>
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalEditar')")}>
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn-save" onClick={en("guardarEdicion()")}>
                            💾 Guardar cambios
                        </button>
                    </div>
                </div>
            </div>
            <div id="modalEliminar" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalEliminar')")}>
                <div className="modal" style={{ maxWidth: "420px" }}>
                    <div className="modal-header">
                        <h2>
                            🗑️ Confirmar eliminación
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalEliminar')")}>
                            ✕
                        </button>
                    </div>
                    <div className="modal-body">
                        <div className="confirm-body">
                            <div className="icon">
                                ⚠️
                            </div>
                            <p>
                                ¿Estás seguro de que deseas eliminar este registro?
                            </p>
                            <p>
                                <strong>
                                    Esta acción no se puede deshacer.
                                </strong>
                            </p>
                            <p id="eliminarDetalle" style={{ marginTop: "10px", fontSize: ".82rem", color: "#6b7280" }}>
                            </p>
                        </div>
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalEliminar')")}>
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn-danger" onClick={en("confirmarEliminar()")}>
                            🗑️ Eliminar
                        </button>
                    </div>
                </div>
            </div>
            <div id="modalRenombrar" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalRenombrar')")}>
                <div className="modal" style={{ maxWidth: "480px" }}>
                    <div className="modal-header">
                        <h2 id="modalRenombrarTitulo">
                            ✏️ Renombrar
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalRenombrar')")}>
                            ✕
                        </button>
                    </div>
                    <div className="modal-body">
                        <div style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
                            <div className="form-group full">
                                <label id="renombrarLabelActual">
                                    Nombre actual
                                </label>
                                {' '}
                                <input type="text" id="renombrar-actual" disabled style={{ background: "#f3f4f6", color: "#9ca3af", cursor: "not-allowed" }} />
                            </div>
                            <div className="form-group full">
                                <label id="renombrarLabelNuevo">
                                    Nuevo nombre
                                </label>
                                {' '}
                                <input type="text" id="renombrar-nuevo" placeholder="Ingresa el nuevo nombre..." />
                            </div>
                            <p style={{ fontSize: ".8rem", color: "#f59e0b", background: "#fffbeb", border: "1px solid #fde68a", borderRadius: "7px", padding: "10px 12px", margin: "0" }}>
                                ⚠️ Este cambio actualizará
                                {' '}
                                <strong>
                                    todos los registros
                                </strong>
                                {' '}
                                que tengan este nombre.
                            </p>
                        </div>
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalRenombrar')")}>
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn-save" onClick={en("confirmarRenombrar()")}>
                            💾 Guardar nombre
                        </button>
                    </div>
                </div>
            </div>
            <div id="modalEliminarNivel" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalEliminarNivel')")}>
                <div className="modal" style={{ maxWidth: "440px" }}>
                    <div className="modal-header">
                        <h2 id="modalEliminarNivelTitulo">
                            🗑️ Eliminar
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalEliminarNivel')")}>
                            ✕
                        </button>
                    </div>
                    <div className="modal-body">
                        <div className="confirm-body">
                            <div className="icon">
                                🚨
                            </div>
                            <p id="eliminarNivelMensaje">
                                ¿Estás seguro?
                            </p>
                            <p>
                                <strong>
                                    Esta acción eliminará TODOS los registros y no se puede deshacer.
                                </strong>
                            </p>
                            <p id="eliminarNivelConteo" style={{ marginTop: "8px", fontSize: ".82rem", color: "#6b7280" }}>
                            </p>
                        </div>
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalEliminarNivel')")}>
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn-danger" onClick={en("confirmarEliminarNivel()")}>
                            🗑️ Sí, eliminar todo
                        </button>
                    </div>
                </div>
            </div>
            <div id="modalDistribucion" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalDistribucion')")}>
                <div className="modal" style={{ width: "min(96vw,780px)" }}>
                    <div className="modal-header">
                        <h2>
                            ⚖️ Confirmar redistribución proporcional
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalDistribucion')")}>
                            ✕
                        </button>
                    </div>
                    <div className="modal-body" style={{ position: "relative" }} id="modalDistribucionBody">
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalDistribucion')")}>
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn-save" onClick={en("confirmarDistribucion()")}>
                            💾 Aplicar y guardar
                        </button>
                    </div>
                </div>
            </div>
            <div id="modalInflacion" className="modal-overlay" onClick={en("cerrarModalSiOverlay(event,'modalInflacion')")}>
                <div className="modal" style={{ width: "min(96vw,760px)" }}>
                    <div className="modal-header">
                        <h2>
                            📈 Aplicar porcentaje de inflación
                        </h2>
                        <button className="modal-close" onClick={en("cerrarModal('modalInflacion')")}>
                            ✕
                        </button>
                    </div>
                    <div className="modal-body" id="modalInflacionBody">
                    </div>
                    <div className="modal-footer">
                        <button className="btn-cancel" onClick={en("cerrarModal('modalInflacion')")}>
                            Cancelar
                        </button>
                        {' '}
                        <button className="btn-save" onClick={en("confirmarInflacion()")}>
                            💾 Aplicar inflación
                        </button>
                    </div>
                </div>
            </div>
            <div id="toast">
            </div>
        </>
    );
}, () => true);

export default function TablaDinamica() {
    // Solo confirma el permiso (no hay configuración que pasar)
    const [datos, error] = useConfigPantalla('tabla-dinamica');
    const errorScripts = useScriptsPantalla(MODULO, !!datos);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    return (
        <Pagina titulo="Tabla Dinámica - Consolidado" estilos={ESTILOS} bootstrap={false}>
            <AvisoError error={error || errorScripts} />
            {datos && (
                <>
                    <DatosJson id="configPantalla" valor={datos} />
                    <Marcado />
                </>
            )}
        </Pagina>
    );
}
