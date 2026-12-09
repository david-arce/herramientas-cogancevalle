import { useEffect, useRef, useState } from 'react';
import { cargarScript } from '../cargarScript.js';
import { cargarXlsx } from '../cuentas/sheetjs.js';

/**
 * La grilla tipo Excel del presupuesto por área (presupuestoApp/static/js/grilla_presupuesto.js).
 *
 * Sigue siendo un script clásico porque también lo usan pantallas de Django (nómina), igual que
 * envio_seguro.js. La grilla busca sus elementos por id (EsqueletoGrilla.jsx los pinta) y deja
 * escuchas en document/window que no se pueden quitar, así que:
 *   · se inicia UNA sola vez por carga de página;
 *   · al salir de la pantalla dentro de la app se recarga la página de destino, para que esas
 *     escuchas no queden vivas sobre otra pantalla.
 */
const URL_EXCELJS = 'https://cdnjs.cloudflare.com/ajax/libs/exceljs/4.4.0/exceljs.min.js';

export async function cargarGrilla({ conExcelJS = true } = {}) {
    await Promise.all([
        cargarXlsx(),
        conExcelJS ? cargarScript(URL_EXCELJS, 'ExcelJS', 'No se pudo cargar la librería de Excel (¿sin conexión a internet?)') : null,
        cargarScript('/static/js/envio_seguro.js', 'EnvioSeguro'),
    ]);
    // grilla_presupuesto.js necesita EnvioSeguro ya cargado
    return cargarScript('/static/js/grilla_presupuesto.js', 'GrillaPresupuesto');
}

/**
 * Inicia la grilla cuando `opciones` deja de ser null (los datos de la pantalla ya llegaron).
 * Devuelve { grilla, G, error }: la instancia, el módulo GrillaPresupuesto y el error de carga.
 */
export function useGrilla(opciones) {
    const [estado, setEstado] = useState({ grilla: null, G: null, error: null });
    const iniciada = useRef(false);
    const montada = useRef(false);

    useEffect(() => {
        if (!opciones || iniciada.current) return;
        iniciada.current = true;
        cargarGrilla().then((G) => {
            const grilla = G.init(opciones);
            setEstado({ grilla, G, error: null });
        }).catch((error) => setEstado({ grilla: null, G: null, error }));
    }, [opciones]);

    useEffect(() => {
        montada.current = true;
        return () => {
            montada.current = false;
            // StrictMode desmonta y vuelve a montar enseguida: solo cuenta una salida de verdad
            setTimeout(() => {
                if (!montada.current && iniciada.current) window.location.reload();
            }, 0);
        };
    }, []);

    return estado;
}
