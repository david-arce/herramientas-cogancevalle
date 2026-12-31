import { useRef, useState } from 'react';

/**
 * Filtro con buscador, "(Seleccionar todo)" y casillas (ITEM, PROVEEDOR, PRODUCTO, SEDE).
 * - `seleccion`: Set con los valores marcados; `alCambiar(nuevoSet)`.
 * - La "x" desmarca todo, borra el texto de búsqueda y vuelve a mostrar todas las opciones.
 */
export default function FiltroLista({ id, etiqueta, clase, opciones, seleccion, alCambiar }) {
    const [busqueda, setBusqueda] = useState('');
    const entrada = useRef(null);
    const filtro = busqueda.toLowerCase();
    const todas = opciones.length > 0 && opciones.every((o) => seleccion.has(o));

    const alternar = (valor, marcado) => {
        const nuevo = new Set(seleccion);
        if (marcado) nuevo.add(valor);
        else nuevo.delete(valor);
        alCambiar(nuevo);
    };

    return (
        <div className="filter">
            <label htmlFor={`${id}-search`}>{etiqueta}</label>
            <div className="input-container">
                <input
                    type="text"
                    id={`${id}-search`}
                    placeholder="Buscar..."
                    ref={entrada}
                    value={busqueda}
                    onChange={(e) => setBusqueda(e.target.value)}
                />
                <button
                    type="button"
                    id={`clean-filter-${id}`}
                    onClick={() => {
                        alCambiar(new Set());
                        setBusqueda('');
                        entrada.current?.focus();
                    }}
                >
                    x
                </button>
            </div>
            <div className={clase}>
                <label>
                    <input
                        type="checkbox"
                        checked={todas}
                        onChange={(e) => alCambiar(e.target.checked ? new Set(opciones) : new Set())}
                    />
                    {' '}(Seleccionar todo)
                </label>
                {opciones.map((valor) => (
                    <label key={valor} style={String(valor).toLowerCase().includes(filtro) ? undefined : { display: 'none' }}>
                        <input
                            type="checkbox"
                            value={valor}
                            checked={seleccion.has(valor)}
                            onChange={(e) => alternar(valor, e.target.checked)}
                        />
                        {valor}
                    </label>
                ))}
            </div>
        </div>
    );
}
