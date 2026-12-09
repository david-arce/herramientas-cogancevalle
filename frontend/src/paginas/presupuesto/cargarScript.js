/**
 * Carga un <script> clásico una sola vez y devuelve el objeto global que define.
 * Para lo que no va en el bundle: SheetJS (CDN) y los JS clásicos de presupuestoApp/static/js
 * (envio_seguro.js, grilla_presupuesto.js, presupuesto_tabla.js…), que algunas pantallas
 * siguen usando hasta pasarlos a módulos de frontend/src.
 */
const cargando = new Map();

export function cargarScript(src, nombreGlobal, mensajeError = 'No se pudo cargar un archivo de la página. Recárgala.') {
    if (window[nombreGlobal]) return Promise.resolve(window[nombreGlobal]);
    if (!cargando.has(src)) {
        cargando.set(src, new Promise((resolver, rechazar) => {
            const script = document.createElement('script');
            script.src = src;
            script.async = true;
            script.onload = () => resolver(window[nombreGlobal]);
            script.onerror = () => {
                cargando.delete(src);
                script.remove();
                rechazar(new Error(mensajeError));
            };
            document.head.appendChild(script);
        }));
    }
    return cargando.get(src);
}
