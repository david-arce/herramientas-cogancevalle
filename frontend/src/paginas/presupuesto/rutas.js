/**
 * Pantallas de presupuesto que ya son de React.
 * Lo usan la barra lateral (navega sin recargar) y vite.config.js (en `pnpm dev`
 * estas URLs se sirven desde Vite y no se pasan a Django). Debe ir en .js, sin JSX.
 */
export const RUTAS_REACT_PRESUPUESTO = [
    '/presupuesto/dashboard/',
    '/presupuesto/mi-presupuesto/',
    '/presupuesto/cuenta5/',
    '/presupuesto/cuenta4/',
    '/presupuesto/cuenta5-presupuestado/',
    '/presupuesto/cuenta4-presupuestado/',
    // Presupuesto comercial
    '/presupuesto/presupuesto-ventas/',
    '/presupuesto/presupuesto-general-ventas/',
    '/presupuesto/presupuesto-centro-ventas/',
    '/presupuesto/presupuesto-centro-segmento-ventas/',
    '/presupuesto/vista-centro-segmento-linea-ventas/',
    '/presupuesto/presupuesto-general-costos/',
    '/presupuesto/presupuesto-centro-costos/',
    '/presupuesto/presupuesto-centro-segmento-costos/',
    '/presupuesto/vista-centro-segmento-linea-costos/',
    '/presupuesto/presupuesto-comercial/',
    '/presupuesto/vista-comparativo-anual/',
    '/presupuesto/vista-importar-ventas/',
    '/presupuesto/ajustes/orden-cuentas/',
    '/presupuesto/ajustes/cuentas-contables/',
    '/presupuesto/ajustes/agrupacion-cuentas/',
    '/presupuesto/ajustes/filas-calculadas/',
    '/presupuesto/ajustes/plazos-edicion/',
    '/presupuesto/ajustes/asignaciones/',
    '/presupuesto/ajustes/destinos-nomina/',
    // Nómina: el tablero (la tabla de cada concepto va en PATRONES_REACT_PRESUPUESTO)
    '/presupuesto/nomina/',
    // Pantallas del aprobador: consolidado, presupuestado, comparativo, tabla dinámica y carga base
    '/presupuesto/consolidado/general/',
    '/presupuesto/presupuestado/general/',
    '/presupuesto/comparativo/general/',
    '/presupuesto/tabla-dinamica/',
    '/presupuesto/consolidado-base/carga/',
];

/**
 * Pantallas con parámetros (presupuesto por área / sede). Sintaxis de react-router (:sede).
 * No van en RUTAS_REACT_PRESUPUESTO porque no son una URL fija.
 */
export const PATRONES_REACT_PRESUPUESTO = [
    '/presupuesto/area/:sede/',
    '/presupuesto/area/:sede/auxiliar/',
    '/presupuesto/area/:sede/aprobado/',
    '/presupuesto/area/:sede/enviado/:version/',
    // Tabla de un concepto de nómina ("todos" = consolidado)
    '/presupuesto/nomina/:tipo/',
];

/**
 * URLs de nómina con la misma forma que /presupuesto/nomina/:tipo/ que NO son pantallas:
 * descargas de Excel (se abren en el navegador) y datos. Van siempre a Django.
 */
const NO_SON_PANTALLA = [
    '/presupuesto/nomina/exportar/', '/presupuesto/nomina/exportar-vertical/', '/presupuesto/nomina/resumen/',
    '/presupuesto/nomina/distribucion/', '/presupuesto/nomina/arl-cargos/', '/presupuesto/nomina/recalcular/',
    '/presupuesto/nomina/revertir-recalculo/', '/presupuesto/nomina/recargar-bases/',
];

const EXPRESIONES = PATRONES_REACT_PRESUPUESTO.map((p) => new RegExp(`^${p.replace(/:[a-z]+/g, '[^/]+')}$`));

/** ¿La ruta es una pantalla de presupuesto en React (fija o con parámetros)? */
export function esPantallaReactPresupuesto(ruta) {
    if (NO_SON_PANTALLA.includes(ruta)) return false;
    return RUTAS_REACT_PRESUPUESTO.includes(ruta) || EXPRESIONES.some((e) => e.test(ruta));
}
