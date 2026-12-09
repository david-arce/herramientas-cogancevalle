import { useCallback, useRef, useState } from 'react';

/**
 * Utilidades de las pantallas de presupuesto en React.
 *
 * Las hojas de estilo son las que usaban las plantillas de Django (presupuestoApp/static/css) y
 * se cargan desde /static/css/; los JS clásicos que todavía se usan dependen de sus clases.
 */
export const cssPresupuesto = (nombre) => `/static/css/${nombre}`;

/** Lo que cargaba base_dashboard.html en todas las pantallas. */
export const ESTILOS_BASE = [cssPresupuesto('material-icons.css'), cssPresupuesto('dashboard.css')];

export const normalizar = (texto) => String(texto || '')
    .normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

export function Icono({ nombre, className = '', ...resto }) {
    return <span className={`material-icons ${className}`.trim()} aria-hidden="true" {...resto}>{nombre}</span>;
}

/**
 * Aviso temporal (toast). Devuelve [aviso, avisar]; `aviso` es {texto, tipo, visible}.
 * La pantalla lo pinta con sus propias clases (as-toast, ag-toast…).
 */
export function useAviso(duracionPorDefecto = 3200) {
    const [aviso, setAviso] = useState({ texto: '', tipo: 'ok', visible: false });
    const temporizador = useRef(null);
    const avisar = useCallback((texto, tipo = 'ok', duracion = duracionPorDefecto) => {
        setAviso({ texto, tipo, visible: true });
        clearTimeout(temporizador.current);
        temporizador.current = setTimeout(() => setAviso((a) => ({ ...a, visible: false })), duracion);
    }, [duracionPorDefecto]);
    return [aviso, avisar];
}

/** dd/mm/aaaa desde "AAAA-MM-DD" (sin pasar por Date, para no mover el día por la zona horaria). */
export function fechaCorta(iso) {
    if (!iso) return '';
    const [a, m, d] = iso.split('-');
    return `${d}/${m}/${a}`;
}
