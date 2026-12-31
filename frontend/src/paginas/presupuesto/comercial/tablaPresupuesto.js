import { useEffect, useRef } from 'react';
import { api } from '../../../api.js';
import { PresupuestoTable } from './presupuestoTable.js';

/**
 * PresupuestoTable (tabla con filtros, orden, edición tipo Excel y exportar) dentro de React.
 * El componente pinta un <div ref={contenedor} /> vacío y la tabla se adueña de su contenido.
 *
 *   const [contenedor, tabla] = useTablaPresupuesto(() => ({ columns, pivot, ... }));
 *   tabla.current.setData(filas);
 *
 * `crearConfig` se llama una sola vez, al montar; si la tabla necesita algo que cambia
 * después, que lo lea de un ref.
 */
export function useTablaPresupuesto(crearConfig) {
    const contenedor = useRef(null);
    const tabla = useRef(null);
    const crear = useRef(crearConfig);

    useEffect(() => {
        tabla.current = new PresupuestoTable({ ...crear.current(), container: contenedor.current });
        return () => {
            tabla.current = null;
            cerrarMenus();
        };
    }, []);

    return [contenedor, tabla];
}

/** Los menús de filtro y de columnas se cuelgan de <body>: se quitan al salir de la pantalla. */
export function cerrarMenus() {
    document.querySelectorAll('.pt-filter-menu, .pt-colvis-menu').forEach((m) => m.remove());
}

/** Las filas de un endpoint de datos comercial: lista, o {data: lista}. */
export async function traerFilas(url) {
    const datos = await api(url);
    return Array.isArray(datos) ? datos : (datos.data || datos);
}

/** El texto de error que mandan estos endpoints (mensaje / error / msg). */
export function mensajeDe(error) {
    const d = error?.datos || {};
    return d.mensaje || d.error || error?.message || String(error);
}
