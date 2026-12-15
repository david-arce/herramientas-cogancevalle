/**
 * Pantallas de presupuesto (salen de src/rutas.json). Lo usa la barra lateral (navega sin
 * recargar a las que son de React). Debe ir en .js, sin JSX.
 */
import { PANTALLAS, PATRONES, esPantallaDelFront } from '../../rutas.js';

export const RUTAS_REACT_PRESUPUESTO = PANTALLAS.filter((r) => r.startsWith('/presupuesto/'));

/** Pantallas con parámetros (presupuesto por área / sede, tabla de un concepto de nómina). */
export const PATRONES_REACT_PRESUPUESTO = PATRONES.filter((r) => r.startsWith('/presupuesto/'));

/** ¿La ruta es una pantalla de presupuesto en React (fija o con parámetros)? */
export function esPantallaReactPresupuesto(ruta) {
    return ruta.startsWith('/presupuesto/') && esPantallaDelFront(ruta);
}
