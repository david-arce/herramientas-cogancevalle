/**
 * Carga un <script> clásico una sola vez y devuelve el objeto global que define.
 * Solo para librerías que vienen de un CDN y no van en el bundle (SheetJS, ExcelJS).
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
