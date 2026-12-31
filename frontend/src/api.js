/**
 * Llamadas al API de Django. Usa la sesión (cookie) y el token CSRF de la cookie `csrftoken`.
 *
 *   const datos = await api('/api/conteo/tareas/');
 *   await api('/api/conteo/asignar/accion/', { metodo: 'POST', formulario: { accion: 'asignar' } });
 *
 * - 401 (sesión terminada): lleva al login y vuelve a esta pantalla al entrar.
 * - 403 con `redirect` (p. ej. contador en Pronósticos): lleva a esa pantalla.
 * - Otros errores: lanza ErrorApi con el status y la respuesta.
 */

export class ErrorApi extends Error {
    constructor(status, datos) {
        super((datos && (datos.msg || datos.message)) || `Error ${status}`);
        this.status = status;
        this.datos = datos || {};
    }
}

export function leerCookie(nombre) {
    const prefijo = `${nombre}=`;
    for (const parte of document.cookie ? document.cookie.split(';') : []) {
        const cookie = parte.trim();
        if (cookie.startsWith(prefijo)) return decodeURIComponent(cookie.slice(prefijo.length));
    }
    return null;
}

export function irAlLogin() {
    const siguiente = window.location.pathname + window.location.search;
    window.location.assign(`/login/?next=${encodeURIComponent(siguiente)}`);
}

/** URLSearchParams o FormData desde un objeto; los arreglos se envían como campos repetidos. */
function aCampos(objeto, Clase) {
    if (objeto instanceof Clase) return objeto;
    const campos = new Clase();
    Object.entries(objeto || {}).forEach(([clave, valor]) => {
        if (valor === undefined || valor === null) return;
        if (Array.isArray(valor)) valor.forEach((v) => campos.append(clave, v));
        else campos.append(clave, valor);
    });
    return campos;
}

export function construirUrl(url, params) {
    if (!params) return url;
    const consulta = aCampos(params, URLSearchParams).toString();
    if (!consulta) return url;
    return `${url}${url.includes('?') ? '&' : '?'}${consulta}`;
}

async function pedir(url, { metodo = 'GET', params, formulario, json, cache } = {}) {
    const opciones = {
        method: metodo,
        credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' },
    };
    if (cache) opciones.cache = cache;
    if (metodo !== 'GET') opciones.headers['X-CSRFToken'] = leerCookie('csrftoken') || '';
    if (json !== undefined) {
        opciones.headers['Content-Type'] = 'application/json';
        opciones.body = JSON.stringify(json);
    } else if (formulario !== undefined) {
        // FormData si hay archivos; si no, x-www-form-urlencoded (como un <form> normal)
        const conArchivos = formulario instanceof FormData
            || Object.values(formulario).some((v) => v instanceof File);
        opciones.body = conArchivos ? aCampos(formulario, FormData) : aCampos(formulario, URLSearchParams);
    }
    return fetch(construirUrl(url, params), opciones);
}

async function leerJson(respuesta) {
    const tipo = respuesta.headers.get('content-type') || '';
    if (!tipo.includes('application/json')) return null;
    try {
        return await respuesta.json();
    } catch {
        return null;
    }
}

async function revisarErrores(respuesta) {
    if (respuesta.ok) return;
    const datos = await leerJson(respuesta);
    if (respuesta.status === 401) {
        irAlLogin();
        throw new ErrorApi(401, datos);
    }
    if (respuesta.status === 403 && datos && datos.redirect) {
        window.location.assign(datos.redirect);
    }
    throw new ErrorApi(respuesta.status, datos);
}

/** Petición que responde JSON. Devuelve el JSON. */
export async function api(url, opciones = {}) {
    const respuesta = await pedir(url, opciones);
    await revisarErrores(respuesta);
    const datos = await leerJson(respuesta);
    if (datos === null) {
        // Normalmente: la sesión expiró y el servidor devolvió la página de login
        throw new ErrorApi(respuesta.status, {
            msg: 'La sesión expiró o el servidor no respondió correctamente. Recarga la página.',
        });
    }
    return datos;
}

function nombreDeArchivo(respuesta, porDefecto) {
    const disposicion = respuesta.headers.get('content-disposition') || '';
    const coincidencia = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposicion);
    return coincidencia ? decodeURIComponent(coincidencia[1]) : porDefecto;
}

export function guardarBlob(blob, nombre) {
    const url = URL.createObjectURL(blob);
    const enlace = document.createElement('a');
    enlace.href = url;
    enlace.download = nombre;
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * Descarga un archivo que el servidor genera con un POST (Excel).
 * Si el servidor responde JSON en vez de un archivo (no había datos), devuelve ese JSON.
 */
export async function descargar(url, opciones = {}, nombrePorDefecto = 'archivo.xlsx') {
    const respuesta = await pedir(url, { metodo: 'POST', ...opciones });
    await revisarErrores(respuesta);
    const datos = await leerJson(respuesta);
    if (datos !== null) return datos;
    guardarBlob(await respuesta.blob(), nombreDeArchivo(respuesta, nombrePorDefecto));
    return null;
}
