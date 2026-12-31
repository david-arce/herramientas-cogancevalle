import { forwardRef, useImperativeHandle, useMemo, useState } from 'react';

/**
 * Tabla con paginación, orden por columna y selección de fila (antes tabla.js).
 * - `filas`: arreglo de arreglos (mismo orden que `encabezados`).
 * - Orden por clic: ascendente -> descendente -> neutro (orden de carga, por ID).
 * - ref.filasVisibles(): copias de las filas en el orden actual (para exportar).
 */
const OPCIONES_PAGINA = [10, 25, 50, -1];

function compararValores(a, b) {
    const na = Number(a);
    const nb = Number(b);
    const sonNumeros = a !== '' && b !== '' && !Number.isNaN(na) && !Number.isNaN(nb);
    if (sonNumeros) return na - nb;
    return String(a).localeCompare(String(b), 'es', { numeric: true, sensitivity: 'base' });
}

function paginasAMostrar(actual, total) {
    const paginas = new Set([0, total - 1, actual - 1, actual, actual + 1]);
    return Array.from(paginas).filter((p) => p >= 0 && p < total).sort((a, b) => a - b);
}

const TablaPronosticos = forwardRef(function TablaPronosticos(
    { encabezados, filas: filasEntrada, columnasOcultas = [], alSeleccionar = () => {} }, ref,
) {
    const ocultas = useMemo(() => new Set(columnasOcultas), [columnasOcultas]);
    // Orden neutro: por ID ascendente (como se mostraba al cargar)
    const filasBase = useMemo(
        () => filasEntrada
            .map((f) => f.map((v) => (v === null || v === undefined ? '' : String(v))))
            .sort((a, b) => compararValores(a[0], b[0])),
        [filasEntrada],
    );

    const [estado, setEstado] = useState({ base: filasBase, orden: { columna: null, asc: true }, pagina: 0, seleccionada: null });
    const [porPagina, setPorPagina] = useState(10);

    // Datos nuevos: primera página, sin selección (el orden elegido se conserva)
    let { orden, pagina, seleccionada } = estado;
    if (estado.base !== filasBase) {
        pagina = 0;
        seleccionada = null;
        setEstado({ base: filasBase, orden, pagina, seleccionada });
    }

    const filas = useMemo(() => {
        if (orden.columna === null) return filasBase;
        const copia = filasBase.slice();
        copia.sort((a, b) => {
            const r = compararValores(a[orden.columna], b[orden.columna]);
            return orden.asc ? r : -r;
        });
        return copia;
    }, [filasBase, orden]);

    useImperativeHandle(ref, () => ({ filasVisibles: () => filas.map((f) => f.slice()) }), [filas]);

    const total = filas.length;
    const totalPaginas = porPagina === -1 ? 1 : Math.max(1, Math.ceil(total / porPagina));
    const inicio = porPagina === -1 ? 0 : pagina * porPagina;
    const fin = porPagina === -1 ? total : Math.min(inicio + porPagina, total);

    const actualizar = (cambios) => setEstado((e) => ({ ...e, ...cambios }));

    const clicEncabezado = (i) => {
        let nuevo;
        if (orden.columna !== i) nuevo = { columna: i, asc: true };
        else if (orden.asc) nuevo = { columna: i, asc: false };
        else nuevo = { columna: null, asc: true };
        actualizar({ orden: nuevo, pagina: 0 });
    };

    const clicFila = (fila) => {
        if (seleccionada === fila) {
            actualizar({ seleccionada: null });
            alSeleccionar(null);
        } else {
            actualizar({ seleccionada: fila });
            alSeleccionar(fila.slice());
        }
    };

    const indiceSeleccionada = seleccionada ? filas.indexOf(seleccionada) : -1;
    const columnas = encabezados.length;

    return (
        <>
            <div className="tabla-barra">
                <label className="tabla-mostrar">
                    Mostrar{' '}
                    <select
                        title="Paginación"
                        value={porPagina}
                        onChange={(e) => {
                            setPorPagina(Number(e.target.value));
                            actualizar({ pagina: 0 });
                        }}
                    >
                        {OPCIONES_PAGINA.map((n) => (
                            <option key={n} value={n}>{n === -1 ? 'Todos' : `${n} filas`}</option>
                        ))}
                    </select>
                </label>
            </div>
            <div className="table-responsive">
                <table id="datatable-productos" className="tabla">
                    <caption>Tabla de pronósticos</caption>
                    <thead>
                        <tr>
                            {encabezados.map((texto, i) => {
                                const activa = orden.columna === i;
                                const clases = ['centered', 'ordenable'];
                                if (activa) clases.push(orden.asc ? 'orden-asc' : 'orden-desc');
                                return (
                                    <th
                                        key={i}
                                        className={clases.join(' ')}
                                        hidden={ocultas.has(i)}
                                        aria-sort={activa ? (orden.asc ? 'ascending' : 'descending') : 'none'}
                                        onClick={() => clicEncabezado(i)}
                                    >
                                        {texto}
                                    </th>
                                );
                            })}
                        </tr>
                    </thead>
                    <tbody id="tableBody_productos">
                        {total === 0 && (
                            <tr>
                                <td colSpan={columnas - ocultas.size} className="centered tabla-vacia">
                                    Ningún dato disponible en esta tabla
                                </td>
                            </tr>
                        )}
                        {filas.slice(inicio, fin).map((fila, j) => (
                            <tr
                                key={inicio + j}
                                className={fila === seleccionada ? 'seleccionada' : undefined}
                                onClick={() => clicFila(fila)}
                            >
                                {fila.map((valor, c) => (ocultas.has(c) ? null : (
                                    <td key={c} className="centered">{valor}</td>
                                )))}
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
            <div className="tabla-barra">
                <div className="tabla-info">
                    {total === 0
                        ? 'Mostrando registros del 0 al 0 de un total de 0 registros'
                        : `Mostrando ${inicio + 1} a ${fin} de ${total} registros`
                            + (indiceSeleccionada !== -1 ? ' · 1 fila seleccionada' : '')}
                </div>
                <nav className="tabla-paginador" aria-label="Paginación de la tabla">
                    {totalPaginas > 1 && (
                        <>
                            <button type="button" disabled={pagina === 0} onClick={() => actualizar({ pagina: pagina - 1 })}>‹</button>
                            {paginasAMostrar(pagina, totalPaginas).map((p, i, lista) => (
                                <span key={p} style={{ display: 'contents' }}>
                                    {i > 0 && p - lista[i - 1] > 1 && <span>…</span>}
                                    {i === 0 && p > 0 && <span>…</span>}
                                    <button
                                        type="button"
                                        className={p === pagina ? 'activo' : undefined}
                                        aria-current={p === pagina ? 'page' : undefined}
                                        onClick={() => actualizar({ pagina: p })}
                                    >
                                        {p + 1}
                                    </button>
                                </span>
                            ))}
                            <button
                                type="button"
                                disabled={pagina >= totalPaginas - 1}
                                onClick={() => actualizar({ pagina: pagina + 1 })}
                            >
                                ›
                            </button>
                        </>
                    )}
                </nav>
            </div>
        </>
    );
});

export default TablaPronosticos;
