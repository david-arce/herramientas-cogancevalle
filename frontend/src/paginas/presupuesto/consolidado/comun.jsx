import { useCallback } from 'react';
import { useDatosPantalla } from '../area/AuxiliarSede.jsx';
import { cargarScript } from '../cargarScript.js';
import { useScriptsClasicos } from '../nomina/comun.js';

/**
 * Lo común de las cinco pantallas del aprobador que antes eran plantillas de Django
 * (consolidado, presupuestado y comparativo generales, tabla dinámica y carga de la base
 * consolidada).
 *
 * Cada pantalla pinta el mismo HTML de su plantilla (mismos ids y clases) y, cuando ya está
 * en la página, carga su JS clásico (presupuestoApp/static/js/<pantalla>.js), que es el que
 * pide los datos y arma la tabla. Lo que antes escribía Django en la plantilla (URLs, años,
 * permisos de los botones) llega del API y queda en <script id="configPantalla">, donde ese
 * JS lo lee. Al salir de la pantalla dentro de la app se recarga la página (useScriptsClasicos),
 * porque esos scripts dejan funciones y variables globales.
 */
export const useConfigPantalla = (pantalla) => useDatosPantalla(`/api/presupuesto/consolidado/${pantalla}/`);

/** subtotales.js lee la configuración de #configSubtotales al cargarse; filas_calculadas.js la usa. */
export const SCRIPTS_SUBTOTALES = [
    ['/static/js/subtotales.js', 'Subtotales'],
    ['/static/js/filas_calculadas.js', 'FilasCalculadas'],
];

/** `scripts`: [[src, nombre global que define], ...], en orden; constante del módulo. */
export function useScriptsPantalla(scripts, listo, antes = null) {
    const cargar = useCallback(async () => {
        if (antes) await antes();
        for (const [src, nombreGlobal] of scripts) await cargarScript(src, nombreGlobal);
    }, [scripts, antes]);
    return useScriptsClasicos(cargar, listo);
}

export function DatosJson({ id, valor }) {
    // "<" escapado: el JSON no puede cerrar la etiqueta <script>
    return <script type="application/json" id={id} dangerouslySetInnerHTML={{ __html: JSON.stringify(valor ?? {}).replace(/</g, '\\u003c') }} />;
}

/**
 * Un manejador como los onclick="..." de la plantilla: el mismo código, con `this` = el
 * elemento y `event` = el evento del navegador. Llama a las funciones globales del JS clásico.
 */
const cache = new Map();
export function en(codigo) {
    if (!cache.has(codigo)) {
        // eslint-disable-next-line no-new-func
        const funcion = new Function('event', codigo);
        cache.set(codigo, (e) => funcion.call(e.currentTarget, e.nativeEvent));
    }
    return cache.get(codigo);
}

export function AvisoError({ error }) {
    if (!error) return null;
    return <p role="alert" style={{ color: '#c00', margin: '12px 16px' }}>❌ {error.mensaje || error.message}</p>;
}
