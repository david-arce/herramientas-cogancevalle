import { PresupuestoUtils } from './presupuestoTable.js';

/**
 * Las 8 tablas de proyección (ventas y costos por general / centro / segmento / línea).
 * Antes eran 8 plantillas casi iguales en templates/presupuesto_comercial/; solo cambian
 * las columnas de agrupación, las de totales y el endpoint de datos.
 */
const MESES = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];

const EXTRA_VENTAS = ['total_year', 'total_year_costos', 'variacion_valor', 'variacion_pct',
    'utilidad_pct', 'utilidad_valor', 'total_proyectado'];
const EXTRA_COSTOS = ['total_year', 'variacion_valor', 'variacion_pct'];

const texto = (key, label) => ({ key, label, type: 'text', filterable: true });
const numero = (key, label) => ({ key, label, type: 'number' });
const porcentaje = (key, label) => ({ key, label, type: 'percent' });

const AGRUPACION = {
    year: texto('year', 'Año'),
    linea: texto('linea', 'Línea'),
    segmento: texto('segmento', 'Segmento'),
    nombre_centro_operacion: texto('nombre_centro_operacion', 'Centro de operación'),
};

const COLUMNAS_VENTAS = [
    numero('total_year', 'Total Año Ventas'),
    numero('total_year_costos', 'Total Año Costos'),
    numero('variacion_valor', 'Variación Valor Ventas'),
    porcentaje('variacion_pct', 'Variación Ventas %'),
    porcentaje('utilidad_pct', 'Margen %'),
    numero('utilidad_valor', 'Margen Valor'),
    numero('total_proyectado', 'Total proyectado'),
];
// En "centro de operación" la plantilla tenía otro orden: costos después de la variación
const COLUMNAS_VENTAS_CENTRO = [
    numero('total_year', 'Total Año Ventas'),
    numero('variacion_valor', 'Variación Valor Ventas'),
    porcentaje('variacion_pct', 'Variación Ventas %'),
    numero('total_year_costos', 'Total Año Costos'),
    porcentaje('utilidad_pct', 'Margen %'),
    numero('utilidad_valor', 'Margen Valor'),
    numero('total_proyectado', 'Total proyectado'),
];
const COLUMNAS_COSTOS = [
    numero('total_year', 'Total Año'),
    numero('variacion_valor', 'Variación Valor'),
    porcentaje('variacion_pct', 'Variación %'),
];

/**
 * General ventas: tras el año siguiente van dos filas informativas de margen
 * ("Margen % <año actual>" y "Utilidad Valor <año siguiente>").
 */
function pivotGeneralVentas(data) {
    const ANIO_ACTUAL = new Date().getFullYear();
    const ANIO_SIGUIENTE = ANIO_ACTUAL + 1;
    const filas = PresupuestoUtils.pivotConMargenAnual(data, ['year'], EXTRA_VENTAS).sort((a, b) => a.year - b.year);

    const filaActual = filas.find((f) => f.year === ANIO_ACTUAL);
    const idxSiguiente = filas.findIndex((f) => f.year === ANIO_SIGUIENTE);
    if (idxSiguiente === -1 || !filaActual) return filas;

    const filaSiguiente = filas[idxSiguiente];
    const ventas = filaActual.total_year || 0;
    const costos = filaActual.total_year_costos || 0;
    const margenAnual = ventas > 0 ? 1 - (costos / ventas) : 0;

    const filaPct = { year: `Margen % ${ANIO_ACTUAL}`, total_year: margenAnual * 100 };
    const filaValor = { year: `Utilidad Valor ${ANIO_SIGUIENTE}`, total_year: Math.round((filaSiguiente.total_year || 0) * margenAnual) };
    MESES.forEach((mes, i) => {
        const registro = data.find((r) => r.year === ANIO_SIGUIENTE && parseInt(r.mes, 10) === i + 1);
        filaPct[mes] = registro ? registro.utilidad_pct : null;
        filaValor[mes] = registro ? registro.utilidad_valor : null;
    });

    filas.splice(idxSiguiente + 1, 0, filaPct, filaValor);
    return filas;
}

function tabla({ titulo, datos, archivo, cargando, grupos, extras, columnas, ventas, totales = true, pivot }) {
    return {
        titulo,
        urlDatos: `/presupuesto/${datos}/`,
        mensajeCarga: cargando,
        config: () => ({
            filaTotales: totales,
            exportFileName: archivo,
            emptyMessage: 'No hay datos cargados todavía',
            pivot: pivot || (ventas
                ? (data) => PresupuestoUtils.pivotConMargenAnual(data, grupos, extras)
                : (data) => PresupuestoUtils.pivotByMonth(data, grupos, extras)),
            columns: [...grupos.map((g) => AGRUPACION[g]), ...PresupuestoUtils.columnasMeses(), ...columnas],
        }),
    };
}

// Las columnas de agrupación van en el orden en que se muestran
export const PROYECCIONES = {
    '/presupuesto/presupuesto-general-ventas/': tabla({
        titulo: '📊 Proyección presupuesto general - Ventas',
        datos: 'obtener-presupuesto-general-ventas', archivo: 'Presupuesto_General_Ventas',
        cargando: 'Calculando presupuesto general…', grupos: ['year'], extras: EXTRA_VENTAS,
        columnas: COLUMNAS_VENTAS, ventas: true, totales: false, pivot: pivotGeneralVentas,
    }),
    '/presupuesto/presupuesto-centro-ventas/': tabla({
        titulo: '📊 Proyección presupuesto centro operación - Ventas',
        datos: 'obtener-presupuesto-centro-ventas', archivo: 'Presupuesto_Centro_Operacion_Ventas',
        cargando: 'Calculando por centro de operación…', grupos: ['year', 'nombre_centro_operacion'],
        extras: EXTRA_VENTAS, columnas: COLUMNAS_VENTAS_CENTRO, ventas: true,
    }),
    '/presupuesto/presupuesto-centro-segmento-ventas/': tabla({
        titulo: '📊 Proyección presupuesto centro operación - segmento - Ventas',
        datos: 'obtener-presupuesto-centro-segmento-ventas', archivo: 'Presupuesto_Centro_Segmento_Ventas',
        cargando: 'Calculando por centro y segmento…', grupos: ['year', 'segmento', 'nombre_centro_operacion'],
        extras: EXTRA_VENTAS, columnas: COLUMNAS_VENTAS, ventas: true,
    }),
    '/presupuesto/vista-centro-segmento-linea-ventas/': tabla({
        titulo: '📊 Proyección presupuesto centro operación - segmento - línea - Ventas',
        datos: 'obtener-presupuesto-centro-segmento-linea-ventas', archivo: 'Presupuesto_Centro_Segmento_Linea_Ventas',
        cargando: 'Calculando por línea… (puede tardar unos segundos)',
        grupos: ['year', 'linea', 'segmento', 'nombre_centro_operacion'],
        extras: EXTRA_VENTAS, columnas: COLUMNAS_VENTAS, ventas: true,
    }),
    '/presupuesto/presupuesto-general-costos/': tabla({
        titulo: '📊 Proyección presupuesto general - Costos',
        datos: 'obtener-presupuesto-general-costos', archivo: 'Presupuesto_General_Costos',
        cargando: 'Calculando costos…', grupos: ['year'], extras: EXTRA_COSTOS, columnas: COLUMNAS_COSTOS, totales: false,
    }),
    '/presupuesto/presupuesto-centro-costos/': tabla({
        titulo: '📊 Proyección presupuesto centro operación - Costos',
        datos: 'obtener-presupuesto-centro-costos', archivo: 'Presupuesto_Centro_Operacion_Costos',
        cargando: 'Calculando costos por centro…', grupos: ['year', 'nombre_centro_operacion'],
        extras: EXTRA_COSTOS, columnas: COLUMNAS_COSTOS,
    }),
    '/presupuesto/presupuesto-centro-segmento-costos/': tabla({
        titulo: '📊 Proyección presupuesto centro operación - segmento - Costos',
        datos: 'obtener-presupuesto-centro-segmento-costos', archivo: 'Presupuesto_Centro_Segmento_Costos',
        cargando: 'Calculando costos por segmento…', grupos: ['year', 'segmento', 'nombre_centro_operacion'],
        extras: EXTRA_COSTOS, columnas: COLUMNAS_COSTOS,
    }),
    '/presupuesto/vista-centro-segmento-linea-costos/': tabla({
        titulo: '📊 Proyección presupuesto centro operación - segmento - línea - Costos',
        datos: 'obtener-presupuesto-centro-segmento-linea-costos', archivo: 'Presupuesto_Centro_Segmento_Linea_Costos',
        cargando: 'Calculando costos por línea… (puede tardar unos segundos)',
        grupos: ['year', 'linea', 'segmento', 'nombre_centro_operacion'], extras: ['total_year'],
        columnas: [numero('total_year', 'Total Año')],
    }),
};
