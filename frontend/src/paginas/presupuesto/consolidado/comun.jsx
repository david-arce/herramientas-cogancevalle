import { useCallback } from 'react';
import { useDatosPantalla } from '../area/AuxiliarSede.jsx';
import { useScriptsClasicos } from '../nomina/comun.js';

/**
 * Lo común de las cinco pantallas del aprobador que antes eran plantillas de Django
 * (consolidado, presupuestado y comparativo generales, tabla dinámica y carga de la base
 * consolidada).
 *
 * Cada pantalla pinta el mismo HTML de su plantilla (mismos ids y clases) y, cuando ya está
 * en la página, inicia su módulo (../scripts/<pantalla>.js), que es el que pide los datos y
 * arma la tabla. Lo que antes escribía Django en la plantilla (URLs, años, permisos de los
 * botones) llega del API y queda en <script id="configPantalla">, donde ese módulo lo lee
 * (subtotales.js lee #configSubtotales). Al salir de la pantalla dentro de la app se recarga la
 * página (useScriptsClasicos), porque esos módulos dejan escuchas en document/window y la tabla
 * dinámica deja en window las funciones de sus onclick.
 */
export const useConfigPantalla = (pantalla) => useDatosPantalla(`/api/presupuesto/consolidado/${pantalla}/`);

/** `cargarModulo`: () => import('../scripts/<pantalla>.js'); constante del módulo. */
export function useScriptsPantalla(cargarModulo, listo, antes = null) {
    const cargar = useCallback(async () => {
        if (antes) await antes();
        (await cargarModulo()).iniciar();
    }, [cargarModulo, antes]);
    return useScriptsClasicos(cargar, listo);
}

export function DatosJson({ id, valor }) {
    // "<" escapado: el JSON no puede cerrar la etiqueta <script>
    return <script type="application/json" id={id} dangerouslySetInnerHTML={{ __html: JSON.stringify(valor ?? {}).replace(/</g, '\\u003c') }} />;
}

/**
 * Un manejador como los onclick="..." de la plantilla: el mismo código, con `this` = el
 * elemento y `event` = el evento del navegador. Llama a las funciones que el módulo de la
 * pantalla deja en window (scripts/tabla_dinamica.js).
 */
const cache = new Map();
export function en(codigo) {
    if (!cache.has(codigo)) {
        const funcion = new Function('event', codigo);
        cache.set(codigo, (e) => funcion.call(e.currentTarget, e.nativeEvent));
    }
    return cache.get(codigo);
}

export function AvisoError({ error }) {
    if (!error) return null;
    return <p role="alert" style={{ color: '#c00', margin: '12px 16px' }}>❌ {error.mensaje || error.message}</p>;
}
