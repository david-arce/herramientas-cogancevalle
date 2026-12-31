import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import Excel from './excel.js';
import FiltroLista from './FiltroLista.jsx';
import Grafica from './Grafica.jsx';
import TablaPronosticos from './TablaPronosticos.jsx';
import estiloPronosticos from '../../estilos/pronosticos.css?url';

/**
 * Pantalla de pronósticos (antes pronosticos.html + index.js).
 * Datos: /api/pronosticos/contexto/ (filtros y botones), /lista/, /chart/,
 * /traslados_resumen_json/ y /config_proveedor_sku/ (para el Excel).
 */

const MESES_MAXIMO = 36;
// Columnas ocultas en pantalla (siguen disponibles para exportar y para la gráfica)
const COLUMNAS_OCULTAS = [0, 1, 3, 5, 6, 12, 13, 14];
const ENCABEZADOS = [
    'ID', 'BODEGA', 'ITEM', 'CODIGO', 'PRODUCTO', 'UNIMED', 'LOTEPRO', 'PROVEEDOR', 'SEDE',
    'CANTIDAD 1 MES', 'STOCK', 'CANTIDAD 3 MESES', 'PRECIO', 'FECHA', 'DETALLE',
];
// Índice de columna de la tabla según la col_base configurada
//  9 = CANTIDAD 1 MES  |  10 = STOCK  |  11 = CANTIDAD 3 MESES
const COL_BASE_INDEX = { cantidad: 9, stock_seguridad: 10, cantidadx3: 11 };

const FILTROS = [
    { id: 'item', etiqueta: 'ITEM', clase: 'select-options-items', opciones: 'items', parametro: 'item' },
    { id: 'proveedor', etiqueta: 'PROVEEDOR', clase: 'select-options-proveedores', opciones: 'proveedores', parametro: 'proveedor' },
    { id: 'producto', etiqueta: 'PRODUCTO', clase: 'select-options-productos', opciones: 'productos', parametro: 'producto' },
    { id: 'sede', etiqueta: 'SEDE', clase: 'select-options-sedes', opciones: 'sedes', parametro: 'sede' },
];

// Meses digitados (acepta 3.5 o 3,5 = 3 meses y 15 días). null si no es válido.
export function leerMeses(texto) {
    const limpio = texto.trim().replace(',', '.');
    if (limpio === '') return 1;
    if (!/^\d+(\.\d+)?$/.test(limpio)) return null;
    const meses = Number(limpio);
    if (!(meses > 0) || meses > MESES_MAXIMO) return null;
    return meses;
}

// "CANTIDAD 3,5 MESES" / "CANTIDAD 1 MES"
export function etiquetaMeses(meses) {
    const n = String(meses).replace('.', ',');
    return `CANTIDAD ${n} ${meses === 1 ? 'MES' : 'MESES'}`;
}

// Texto de ayuda: "X meses y Y días" (1 mes = 30 días). El cálculo real lo hace el servidor.
export function describirMeses(meses) {
    let enteros = Math.floor(meses);
    let dias = Math.round((meses - enteros) * 30);
    if (dias === 30) { enteros += 1; dias = 0; }
    const partes = [];
    if (enteros > 0) partes.push(`${enteros} ${enteros === 1 ? 'mes' : 'meses'}`);
    if (dias > 0) partes.push(`${dias} ${dias === 1 ? 'día' : 'días'}`);
    return partes.length ? partes.join(' y ') : 'menos de 1 día';
}

// Lookup proveedor|sku: exacto primero, luego comodín
function getMultiplo(config, proveedor, producto) {
    const exacto = `${proveedor}|${producto}`;
    const comodin = `${proveedor}|*`;
    if (config[exacto] !== undefined) return config[exacto];
    if (config[comodin] !== undefined) return config[comodin];
    return '';
}

const toInt = (v) => {
    const n = parseInt(v, 10);
    return Number.isFinite(n) ? n : 0;
};

// Respuesta de /lista/ -> filas (mismo orden de columnas que el encabezado)
function filasProductos(datos) {
    return datos.productos.map((p) => [
        `${p.id}`, `${p.bodega}`, `${p.item}`, `${p.codigo}`, `${p.producto}`, `${p.unimed}`,
        `${p.lotepro}`, `${p.proveedor}`, `${p.sede}`, `${p.cantidad}`, `${p.stock}`,
        `${p.cantidadx3}`, `${p.precio}`, `${p.fecha}`, `${p.detalle ?? ''}`, `${p.cantidad_n ?? ''}`,
    ]);
}

function Icono({ children }) {
    return <svg className="icono" viewBox="0 0 16 16" aria-hidden="true">{children}</svg>;
}

const IconoExcel = () => (
    <Icono>
        <path d="M4 1h5.5L13 4.5V15H4z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
        <path d="M9.5 1v3.5H13M6 7.5h5M6 10h5M6 12.5h5M8.5 7.5v5" fill="none" stroke="currentColor" strokeWidth="1.1" />
    </Icono>
);

export default function Pronosticos() {
    const [contexto, setContexto] = useState(null);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [seleccion, setSeleccion] = useState({ item: new Set(), proveedor: new Set(), producto: new Set(), sede: new Set() });
    const [textoMeses, setTextoMeses] = useState('1');
    const [cargando, setCargando] = useState(false);
    const [generando, setGenerando] = useState(false);
    const [filas, setFilas] = useState([]);
    // null hasta la primera búsqueda (el encabezado dice "CANTIDAD N MESES")
    const [mesesConsultados, setMesesConsultados] = useState(null);
    const [opcionesGrafica, setOpcionesGrafica] = useState(null);
    const filaSeleccionada = useRef(null);
    const categ3PorId = useRef({});        // id de pronóstico -> categ3_nom (solo para exportar)
    const configMultiplos = useRef(null);  // proveedor|sku -> col_base (cacheado)
    const tabla = useRef(null);
    const entradaMeses = useRef(null);

    useEffect(() => {
        api('/api/pronosticos/contexto/')
            .then(setContexto)
            .catch((e) => { if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true); });
    }, []);

    if (sinPermiso) return <ErrorPermiso />;

    const meses = leerMeses(textoMeses);

    const parametrosFiltro = () => {
        const params = new URLSearchParams();
        FILTROS.forEach((f) => seleccion[f.id].forEach((v) => params.append(f.parametro, v)));
        return params;
    };

    const buscar = async () => {
        const params = parametrosFiltro();
        if (!params.toString()) {
            alert('Selecciona al menos un filtro antes de buscar.');
            return;
        }
        if (meses === null) {
            alert(`Digita una cantidad de meses válida (mayor a 0 y hasta ${MESES_MAXIMO}). Ej: 3.5 = 3 meses y 15 días.`);
            entradaMeses.current?.focus();
            return;
        }
        params.append('meses', meses);
        setCargando(true);
        try {
            const datos = await api(`/lista/?${params.toString()}`);
            categ3PorId.current = {};
            datos.productos.forEach((p) => { categ3PorId.current[String(p.id)] = p.categ3_nom ?? ''; });
            filaSeleccionada.current = null;   // la tabla nueva no tiene fila seleccionada
            setMesesConsultados(Number(datos.meses) || 1);
            setFilas(filasProductos(datos));
        } catch (error) {
            console.error('Error al obtener los datos:', error);
        } finally {
            setCargando(false);
        }
    };

    const generarGrafica = async () => {
        const fila = filaSeleccionada.current;
        if (!fila) {
            alert('Por favor selecciona una fila de la tabla para generar la gráfica');
            return;
        }
        setGenerando(true);
        try {
            // La fila seleccionada va en la URL: así siempre se grafica ese producto
            const params = new URLSearchParams({
                bod: fila[1], sku: fila[2], sku_nom: fila[4], marca_nom: fila[7], sede: fila[8],
            });
            setOpcionesGrafica(await api(`/chart/?${params.toString()}`, { cache: 'no-store' }));
        } catch (e) {
            console.error('Error al generar la gráfica: ', e);
            alert('No se pudo generar el gráfico. Intenta de nuevo.');
        } finally {
            setGenerando(false);
        }
    };

    const exportar = async () => {
        const libro = Excel.crearLibro();
        const filasTabla = tabla.current ? tabla.current.filasVisibles() : [];
        if (!configMultiplos.current) {
            configMultiplos.current = (await api('/config_proveedor_sku/')).config;
        }
        const config = configMultiplos.current;

        const datos = filasTabla.map((row) => {
            [9, 10, 11, 12, 15].forEach((i) => { row[i] = toInt(row[i]); });
            return row;
        });
        const columnasExportar = [0, 1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13];
        const encabezados = [
            'REG.N12', 'BODEGA.C5', 'PRODUCTO.C15', 'CODCMC.C50', 'NOMBRE.C100',
            'UNIMED.C4', 'LOTEPRO.C12', 'CANTIDAD.N20', 'CANTIDAD.N20',
            'CANTIDAD.N20', 'AUTOMATIZACION.C20', 'PRECIO_UNITARIO.N20', 'FECHAENTREGA.C10',
            'DETALLE.C255', 'CATEG3_NOM.C255',
            `${etiquetaMeses(mesesConsultados ?? 1).replace(/ /g, '_').replace(',', '.')}.N20`,
        ];
        const hoy = new Date();
        const dos = (n) => String(n).padStart(2, '0');
        const fechaEntrega = `${hoy.getFullYear()}/${dos(hoy.getMonth() + 1)}/${dos(hoy.getDate())}`;

        const hoja = [encabezados];
        let indice = 1;
        datos.forEach((row) => {
            const fila = [];
            columnasExportar.forEach((col, i) => {
                if (i === 0) fila.push(indice++);
                else if (i <= 9) fila.push(row[col]);   // hasta CANTIDAD.N20 (col 11 real)
            });
            const colBase = getMultiplo(config, String(row[7]).trim(), String(row[2]).trim());
            const idxCol = COL_BASE_INDEX[colBase];
            // Sin configuración o no numérico -> 0, nunca vacío
            fila.push(idxCol !== undefined ? toInt(row[idxCol]) : 0);   // AUTOMATIZACION.C20
            fila.push(row[12]);                                          // PRECIO_UNITARIO.N20
            fila.push(fechaEntrega);                                     // FECHAENTREGA.C10
            fila.push(row[14] !== undefined && row[14] !== null ? row[14] : '');   // DETALLE
            fila.push(categ3PorId.current[String(row[0]).trim()] ?? '');          // CATEG3_NOM
            fila.push(row[15]);                                          // CANTIDAD N MESES
            hoja.push(fila);
        });
        Excel.agregarHoja(libro, 'Datos_Productos', hoja);

        // Hojas de traslados entre sedes
        try {
            const traslados = await api(`/traslados_resumen_json/?${parametrosFiltro().toString()}`);
            Object.entries(traslados.hojas || {}).forEach(([sedeOrigen, h]) => {
                const filasHoja = [h.headers];
                if (h.rows.length > 0) h.rows.forEach((r) => filasHoja.push(r));
                else filasHoja.push([`No se realizaron traslados desde ${sedeOrigen}`]);
                const nombre = `Traslados_${sedeOrigen}`.replace(/[:\\/?*[\]]/g, '').substring(0, 31);
                Excel.agregarHoja(libro, nombre, filasHoja);
            });
        } catch (error) {
            console.error('Error al obtener el reporte de traslados:', error);
            alert('No se pudo incluir el reporte de traslados en el Excel. Se exportará solo con los datos de productos.');
        }
        Excel.descargar(libro, `Datos_filtrados_${dos(hoy.getDate())}/${dos(hoy.getMonth() + 1)}/${hoy.getFullYear()}.xlsx`);
    };

    const limpiarFiltros = () => setSeleccion({ item: new Set(), proveedor: new Set(), producto: new Set(), sede: new Set() });

    return (
        <Pagina titulo="Pronósticos" estilos={[estiloPronosticos]} bootstrap={false}>
            <img className="logo-pronosticos" src="/static/pronosticosWebApp/img/logo_cogancevalle2.png" alt="logo" />

            <div className="contenedor">
                <Grafica opciones={opcionesGrafica} />
            </div>

            <div className="fila-centrada">
                <div id="loader" className="spinner" role="status" style={{ display: cargando ? 'block' : 'none' }}>
                    <span className="solo-lectores">Cargando...</span>
                </div>
            </div>

            <div className="fila-centrada">
                <button id="send-data" className="boton boton-primario" type="button" onClick={generarGrafica}>
                    <Icono>
                        <path d="M1 14.5h14M2 11l4-4.5 3 3L14.5 3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                        <path d="M10.5 3h4v4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                    </Icono>
                    Generar gráfica
                </button>
            </div>

            <div className="fila-centrada fila-botones">
                <button id="export-visible" className="boton boton-exito boton-ancho" type="button" onClick={exportar}>
                    <IconoExcel />
                    Exportar a excel
                </button>
                <a href="/export-elanco/" className="boton boton-exito boton-ancho">
                    <IconoExcel />
                    Exportar a excel Elanco
                </a>
                {contexto?.puede_clientes_elanco && (
                    <Link to="/clientes-elanco/" className="boton boton-primario boton-ancho">
                        <Icono>
                            <circle cx="6" cy="5" r="2.5" fill="none" stroke="currentColor" strokeWidth="1.3" />
                            <path d="M1.5 14c0-2.8 2-4.5 4.5-4.5s4.5 1.7 4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
                            <path d="M12.5 6v5M10 8.5h5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
                        </Icono>
                        Clientes Elanco
                    </Link>
                )}
                {contexto?.puede_config_proveedores && (
                    <Link to="/config-proveedores/" className="boton boton-primario boton-ancho">
                        <Icono>
                            <circle cx="8" cy="8" r="2.2" fill="none" stroke="currentColor" strokeWidth="1.3" />
                            <path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M3.4 12.6l1.4-1.4M11.2 4.8l1.4-1.4" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
                        </Icono>
                        Configuración de proveedores
                    </Link>
                )}
            </div>

            <div className="clean-filters">
                <button id="clean-filters-button" type="button" onClick={limpiarFiltros}>Limpiar filtros</button>
            </div>

            <div className="filter-container">
                {FILTROS.map((f) => (
                    <FiltroLista
                        key={f.id}
                        id={f.id}
                        etiqueta={f.etiqueta}
                        clase={f.clase}
                        opciones={contexto ? contexto[f.opciones] : []}
                        seleccion={seleccion[f.id]}
                        alCambiar={(nuevo) => setSeleccion((s) => ({ ...s, [f.id]: nuevo }))}
                    />
                ))}
                <div className="filter filter-meses">
                    <label htmlFor="meses-input">MESES A PRONOSTICAR</label>
                    <div className="input-container">
                        <input
                            type="text"
                            id="meses-input"
                            inputMode="decimal"
                            autoComplete="off"
                            ref={entradaMeses}
                            value={textoMeses}
                            onChange={(e) => setTextoMeses(e.target.value)}
                        />
                    </div>
                    <small className="ayuda-meses">Ej: 3.5 = 3 meses y 15 días</small>
                    <div id="meses-equivalencia" className={`meses-equivalencia${meses === null ? ' invalido' : ''}`} aria-live="polite">
                        {meses === null
                            ? `Valor no válido (mayor a 0 y hasta ${MESES_MAXIMO})`
                            : `Se pronosticarán: ${describirMeses(meses)}`}
                    </div>
                </div>
            </div>

            <div className="fila-centrada">
                <button id="search" className="boton boton-primario" type="button" onClick={buscar}>
                    Buscar
                    <Icono>
                        <circle cx="6.5" cy="6.5" r="5" fill="none" stroke="currentColor" strokeWidth="1.6" />
                        <path d="M10.2 10.2L15 15" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
                    </Icono>
                </button>
            </div>

            <div className="contenedor-tabla">
                <TablaPronosticos
                    ref={tabla}
                    encabezados={[...ENCABEZADOS, mesesConsultados === null ? 'CANTIDAD N MESES' : etiquetaMeses(mesesConsultados)]}
                    filas={filas}
                    columnasOcultas={COLUMNAS_OCULTAS}
                    alSeleccionar={(fila) => { filaSeleccionada.current = fila; }}
                />
            </div>

            <div id="processingModal" className="modal" style={{ display: generando ? 'block' : 'none' }}>
                <div className="modal-content">
                    <p>Generando gráfica...</p>
                </div>
            </div>
        </Pagina>
    );
}
