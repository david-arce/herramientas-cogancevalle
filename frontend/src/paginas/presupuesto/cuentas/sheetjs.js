import { cargarScript } from '../cargarScript.js';

/**
 * SheetJS (lectura y escritura de Excel) se carga del CDN solo cuando se usa, igual que
 * hacían las plantillas de Cuenta 4 / 5 (misma versión). No va en package.json: la versión
 * publicada en npm es la 0.18.5 y SheetJS ya no publica ahí las siguientes.
 */
const URL_SHEETJS = 'https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js';

export const cargarXlsx = () => cargarScript(URL_SHEETJS, 'XLSX',
    'No se pudo cargar la librería de Excel (¿sin conexión a internet?)');
