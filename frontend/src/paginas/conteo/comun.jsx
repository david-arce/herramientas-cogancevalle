import { useMemo, useState } from 'react';
import estiloConteo from '../../estilos/conteo.css?url';

/** Piezas compartidas por las pantallas de conteo (antes conteoApp.js). */

export { estiloConteo };

const collator = new Intl.Collator('es', { sensitivity: 'base', numeric: true });

function aNumero(texto) {
    if (texto === '') return null;
    const normal = texto.replace(/\s/g, '').replace(',', '.');
    return /^-?\d+(\.\d+)?$/.test(normal) ? parseFloat(normal) : null;
}

/**
 * Orden por clic en el encabezado, como sortTableById: el sentido alterna en cada clic
 * (el primero ordena descendente) y es compartido por todas las columnas.
 * `valor(fila, columna)` devuelve el texto de la celda.
 */
export function useOrdenTabla(filas, valor) {
    const [orden, setOrden] = useState({ columna: null, asc: false, siguienteAsc: false });

    const ordenadas = useMemo(() => {
        if (orden.columna === null) return filas;
        const datos = filas.map((fila) => {
            const texto = String(valor(fila, orden.columna) ?? '').trim();
            return { fila, texto, num: aNumero(texto) };
        });
        const todosNumeros = datos.every((d) => d.num !== null || d.texto === '');
        datos.sort((a, b) => {
            const r = todosNumeros ? (a.num ?? 0) - (b.num ?? 0) : collator.compare(a.texto, b.texto);
            return orden.asc ? r : -r;
        });
        return datos.map((d) => d.fila);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [filas, orden]);

    const ordenarPor = (columna) => setOrden((o) => ({ columna, asc: o.siguienteAsc, siguienteAsc: !o.siguienteAsc }));
    return [ordenadas, ordenarPor];
}

/** Lista de usuarios con buscador y "Seleccionar todos" (asignar e historial). */
export function ListaUsuarios({ idBusqueda, idLista, idTodos, clase, usuarios, seleccion, alCambiar }) {
    const [busqueda, setBusqueda] = useState('');
    const filtro = busqueda.trim().toLowerCase();
    const todos = usuarios.length > 0 && usuarios.every((u) => seleccion.has(String(u.id)));

    return (
        <>
            <input
                type="text"
                id={idBusqueda}
                className="search-box"
                placeholder="Buscar usuarios..."
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
            />
            <div id={idLista} className="dropdown-content">
                <label style={{ fontWeight: 'bold', borderBottom: '1px solid #ddd', paddingBottom: 5, marginBottom: 5 }}>
                    <input
                        type="checkbox"
                        id={idTodos}
                        checked={todos}
                        onChange={(e) => alCambiar(e.target.checked ? new Set(usuarios.map((u) => String(u.id))) : new Set())}
                    />
                    {' '}Seleccionar todos
                </label>
                {usuarios.map((u) => {
                    const nombre = `${u.nombre} ${u.apellido}`;
                    const visible = ` ${nombre}`.trim().toLowerCase().includes(filtro);
                    return (
                        <label key={u.id} style={visible ? undefined : { display: 'none' }}>
                            <input
                                type="checkbox"
                                name="usuarios"
                                value={u.id}
                                className={clase}
                                checked={seleccion.has(String(u.id))}
                                onChange={(e) => {
                                    const nuevo = new Set(seleccion);
                                    if (e.target.checked) nuevo.add(String(u.id));
                                    else nuevo.delete(String(u.id));
                                    alCambiar(nuevo);
                                }}
                            />
                            {' '}{nombre}
                        </label>
                    );
                })}
            </div>
        </>
    );
}

/** Ventana modal de conteoApp.css (.modal / .modal-content). */
export function Modal({ id, abierto, alCerrar, children }) {
    return (
        <div
            id={id}
            className="modal"
            style={{ display: abierto ? 'block' : 'none' }}
            onClick={(e) => { if (alCerrar && e.target === e.currentTarget) alCerrar(); }}
        >
            <div className="modal-content">{children}</div>
        </div>
    );
}

/** Texto como lo mostraba la plantilla con default_if_none:'' */
export const texto = (valor) => (valor === null || valor === undefined ? '' : String(valor));
