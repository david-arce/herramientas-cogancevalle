/**
 * Pantallas del front (rutas.json). Lo usan React, vite.config.js (`pnpm dev`) y server.js
 * (producción): al abrir una de estas URLs en el navegador se sirve index.html; todo lo
 * demás (API, descargas de Excel, /admin/, /logout/) va a Django. Debe ir en .js, sin JSX.
 */
import RUTAS from './rutas.json' with { type: 'json' };

export const PANTALLAS = RUTAS.pantallas;
export const PATRONES = RUTAS.patrones;

const NO_SON_PANTALLA = new Set(RUTAS.noSonPantalla);
const FIJAS = new Set(PANTALLAS);
const EXPRESIONES = PATRONES.map((p) => new RegExp(`^${p.replace(/:[a-z]+/g, '[^/]+')}$`));

/** ¿La ruta (sin ?consulta) es una pantalla del front, fija o con parámetros? */
export function esPantallaDelFront(ruta) {
    if (NO_SON_PANTALLA.has(ruta)) return false;
    return FIJAS.has(ruta) || EXPRESIONES.some((e) => e.test(ruta));
}

/** ¿La pantalla tiene chequeo de permisos en Django (/api/pantalla/)? Login y error no. */
const SIN_CHEQUEO = RUTAS.sinChequeo.map((p) => new RegExp(`^${p.replace(/:[a-z]+/g, '[^/]+')}$`));
export function tieneChequeo(ruta) {
    return !SIN_CHEQUEO.some((e) => e.test(ruta));
}

/**
 * ¿Una petición del navegador a esta URL debe recibir index.html? Solo si es una pantalla
 * y se abre como página (GET con Accept: text/html); los fetch a la misma URL van a Django.
 */
export function sirveIndex(metodo, ruta, accept) {
    return (metodo === 'GET' || metodo === 'HEAD') && (accept || '').includes('text/html') && esPantallaDelFront(ruta);
}
