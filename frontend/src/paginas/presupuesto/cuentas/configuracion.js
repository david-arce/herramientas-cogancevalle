/**
 * Las cuatro tablas de Cuenta 4 / Cuenta 5 (ejecutado = "base" y presupuestado).
 * Antes eran 4 plantillas casi iguales (cuenta{4,5}_base.html, cuenta{4,5}_presupuestado.html)
 * con su JS (static/js/cuenta{4,5}_{base,presupuestado}.js); aquí solo cambia la configuración.
 *
 * Columna: key (campo del JSON), label (encabezado y columna del Excel), num (se muestra con
 * separador de miles y se suma en el total), tipo (cómo se lee del Excel: fecha | int | float;
 * por defecto texto) y opcional (puede faltar en el Excel).
 */
const COLUMNAS = [
    { key: 'mcncuenta', label: 'MCNCUENTA' },
    { key: 'mcnfecha', label: 'MCNFECHA', tipo: 'fecha' },
    { key: 'mcntipodoc', label: 'MCNTIPODOC' },
    { key: 'mcnnumedoc', label: 'MCNNUMEDOC', num: true, tipo: 'int' },
    { key: 'mcnvincula', label: 'MCNVINCULA' },
    { key: 'vinnombre', label: 'VINNOMBRE' },
    { key: 'mcnsucvin', label: 'MCNSUCVIN' },
    { key: 'saldoant', label: 'SALDOANT', num: true, tipo: 'int' },
    { key: 'mcnvaldebi', label: 'MCNVALDEBI', num: true, tipo: 'float' },
    { key: 'mcnvalcred', label: 'MCNVALCRED', num: true, tipo: 'float' },
    { key: 'saldonew', label: 'SALDONEW', num: true, tipo: 'float' },
    { key: 'mcnsucurs', label: 'MCNSUCURS' },
    { key: 'mcnccosto', label: 'MCNCCOSTO' },
    { key: 'mcndestino', label: 'MCNDESTINO' },
    { key: 'mcndetalle', label: 'MCNDETALLE' },
    { key: 'mcnzona', label: 'MCNZONA' },
    { key: 'cconombre', label: 'CCONOMBRE' },
    { key: 'dnonombre', label: 'DNONOMBRE' },
    { key: 'zonnombre', label: 'ZONNOMBRE' },
    { key: 'mcnempresa', label: 'MCNEMPRESA', num: true },
    { key: 'mcnclase', label: 'MCNCLASE' },
    { key: 'mcnvinkey', label: 'MCNVINKEY' },
    { key: 'tpreg', label: 'TPREG', num: true, tipo: 'int' },
    { key: 'ctanombre', label: 'CTANOMBRE' },
    { key: 'docdetalle', label: 'DOCDETALLE' },
    { key: 'infdetalle', label: 'INFDETALLE' },
];

// Vienen de los presupuestos por área; en el Excel son opcionales (solo Cuenta 5 presupuestado).
const COLUMNAS_AREAS = [
    { key: 'comentario', label: 'COMENTARIO', opcional: true },
    { key: 'responsable', label: 'RESPONSABLE', opcional: true },
];

const FILTROS = ['mcncuenta', 'mcnfecha', 'mcnccosto', 'mcndestino', 'mcnzona', 'ctanombre'];
const FILTROS_C5_PRESUPUESTADO = ['mcncuenta', 'mcnfecha', 'mcnvincula', 'vinnombre', 'mcnccosto', 'mcndestino',
    'mcnzona', 'cconombre', 'ctanombre', 'responsable'];

/** Ejecutado: se puede ordenar por columna y marcar filas. */
const base = (n) => ({
    titulo: `Cuenta ${n}`,
    etiqueta: `Cuenta ${n}`,
    urlObtener: `/presupuesto/obtener-cuenta${n}-base/`,
    urlSubir: `/presupuesto/subir_excel_cuenta${n}/`,
    urlBorrar: `/presupuesto/borrar_cuenta${n}_base/`,
    textoBorrar: `Borrar Cuenta ${n} Base`,
    columnas: COLUMNAS,
    filtros: FILTROS,
    ordenable: true,
    casillas: true,
});

/** Presupuestado: exportar lo filtrado y confirmar el borrado escribiendo ELIMINAR. */
const presupuestado = (n, { columnas = COLUMNAS, filtros = FILTROS, textoBorrar, nombreEnTexto, hoja }) => ({
    titulo: `Cuenta ${n} Presupuestado`,
    etiqueta: `Cuenta ${n} presupuestado`,
    urlObtener: `/presupuesto/obtener-cuenta${n}-presupuestado/`,
    urlSubir: `/presupuesto/subir_excel_cuenta${n}_presupuestado/`,
    urlBorrar: `/presupuesto/borrar_cuenta${n}_presupuestado/`,
    textoBorrar,
    nombreEnTexto,
    columnas,
    filtros,
    exportar: { hoja, archivo: `cuenta${n}_presupuestado` },
    confirmarEscribiendo: true,
    cssExtra: 'cuentas_presupuestado.css',
});

export const CUENTAS = {
    cuenta5_base: base(5),
    cuenta4_base: base(4),
    cuenta5_presupuestado: presupuestado(5, {
        columnas: [...COLUMNAS, ...COLUMNAS_AREAS],
        filtros: FILTROS_C5_PRESUPUESTADO,
        textoBorrar: 'Borrar Cuenta 5 presupuestado',
        nombreEnTexto: 'Cuenta 5 presupuestado',
        hoja: 'Cuenta5',
    }),
    cuenta4_presupuestado: presupuestado(4, {
        textoBorrar: 'Borrar cuenta 4 presupuestado',
        nombreEnTexto: 'cuenta 4 presupuestado',
        hoja: 'cuenta4',
    }),
};
