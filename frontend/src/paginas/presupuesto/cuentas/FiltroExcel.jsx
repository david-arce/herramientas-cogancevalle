import { useEffect, useRef, useState } from 'react';

/**
 * Desplegable de filtro estilo Excel de las tablas de Cuenta 4 / 5 (antes el módulo
 * window.C5Filters de las plantillas). Clases de cuentas.css (c5-fdd-*).
 *
 * `valores` son las opciones que existen con los DEMÁS filtros y la búsqueda (en cascada,
 * como Excel); `actual` es el Set elegido o null (= todo). Al aplicar devuelve el Set nuevo,
 * o null si quedó todo marcado.
 */
export default function FiltroExcel({ valores, etiquetas, actual, posicion, alAplicar, alCerrar }) {
    // Selección mientras el desplegable está abierto: null = todo marcado
    const [seleccion, setSeleccion] = useState(() => {
        if (!actual) return null;
        const existen = new Set(valores);
        return new Set([...actual].filter((v) => existen.has(v)));
    });
    const [buscar, setBuscar] = useState('');
    const campoBuscar = useRef(null);
    const todos = useRef(null);

    useEffect(() => { campoBuscar.current?.focus(); }, []);
    useEffect(() => {
        const alTeclear = (e) => { if (e.key === 'Escape') alCerrar(); };
        document.addEventListener('keydown', alTeclear);
        return () => document.removeEventListener('keydown', alTeclear);
    }, [alCerrar]);

    const texto = (v) => (etiquetas?.[v] !== undefined ? etiquetas[v] : v);
    const q = buscar.toLowerCase().trim();
    const visibles = q ? valores.filter((v) => `${v} ${texto(v)}`.toLowerCase().includes(q)) : valores;
    const marcado = (v) => seleccion === null || seleccion.has(v);
    const marcadosVisibles = visibles.filter(marcado).length;

    useEffect(() => {
        if (todos.current) todos.current.indeterminate = marcadosVisibles > 0 && marcadosVisibles < visibles.length;
    });

    const cambiar = (lista, si) => setSeleccion((s) => {
        const nueva = new Set(s === null ? valores : s);
        lista.forEach((v) => (si ? nueva.add(v) : nueva.delete(v)));
        return nueva;
    });

    const aplicar = () => {
        alAplicar(seleccion === null || seleccion.size === valores.length ? null : new Set(seleccion));
    };

    // El cuadro queda bajo el ícono, sin salirse de la ventana (240 px de ancho)
    const izquierda = Math.min(posicion.left, window.innerWidth - 240 - 8);

    return (
        <div className="c5-fdd-overlay open" id="fddOverlay" role="presentation"
            onClick={(e) => { if (e.target === e.currentTarget) alCerrar(); }}>
            <div className="c5-fdd" id="fddBox" style={{ top: posicion.bottom + 4, left: izquierda }}>
                <div className="c5-fdd-head">
                    <input type="text" className="c5-fdd-search" placeholder="Buscar valor…" ref={campoBuscar}
                        value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                </div>
                <div className="c5-fdd-selall">
                    <input type="checkbox" id="fddCheckAll" ref={todos}
                        checked={visibles.length > 0 && marcadosVisibles === visibles.length}
                        onChange={(e) => cambiar(visibles, e.target.checked)} />
                    {' '}<label htmlFor="fddCheckAll">Seleccionar todo</label>
                </div>
                <div className="c5-fdd-list">
                    {visibles.length ? visibles.map((v) => {
                        const etiqueta = v === '' ? '(Vacío)' : texto(v);
                        return (
                            <label key={v} className="c5-fdd-item">
                                <input type="checkbox" value={v} checked={marcado(v)} onChange={(e) => cambiar([v], e.target.checked)} />
                                <span title={etiqueta}>{etiqueta}</span>
                            </label>
                        );
                    }) : <div className="c5-fdd-empty">Sin resultados</div>}
                </div>
                <div className="c5-fdd-foot">
                    <button type="button" className="c5-fdd-btn" onClick={alCerrar}>Cancelar</button>
                    <button type="button" className="c5-fdd-btn primary" onClick={aplicar}>Aplicar</button>
                </div>
            </div>
        </div>
    );
}
