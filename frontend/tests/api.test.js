import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, construirUrl, ErrorApi, leerCookie } from '../src/api.js';

const respuestaJson = (datos, status = 200) => new Response(JSON.stringify(datos), {
    status, headers: { 'content-type': 'application/json' },
});

afterEach(() => {
    vi.unstubAllGlobals();
    document.cookie = 'csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
});

describe('api()', () => {
    it('manda el token CSRF de la cookie solo cuando no es GET', async () => {
        document.cookie = 'csrftoken=abc%20123; path=/';
        const fetch = vi.fn(async () => respuestaJson({ ok: true }));
        vi.stubGlobal('fetch', fetch);

        await api('/api/x/');
        await api('/api/x/', { metodo: 'POST', json: { a: 1 } });

        expect(fetch.mock.calls[0][1].headers['X-CSRFToken']).toBeUndefined();
        const post = fetch.mock.calls[1][1];
        expect(post.headers['X-CSRFToken']).toBe('abc 123');
        expect(post.headers['Content-Type']).toBe('application/json');
        expect(post.body).toBe('{"a":1}');
    });

    it('un error del servidor lanza ErrorApi con el status y el mensaje', async () => {
        vi.stubGlobal('fetch', vi.fn(async () => respuestaJson({ msg: 'No tienes permisos' }, 403)));
        const error = await api('/api/x/').catch((e) => e);
        expect(error).toBeInstanceOf(ErrorApi);
        expect(error.status).toBe(403);
        expect(error.message).toBe('No tienes permisos');
    });

    it('una respuesta que no es JSON (p. ej. la página de login) es un error', async () => {
        vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>', { headers: { 'content-type': 'text/html' } })));
        await expect(api('/api/x/')).rejects.toThrow(/sesión expiró/);
    });

    it('el formulario sin archivos va como x-www-form-urlencoded, con los arreglos repetidos', async () => {
        const fetch = vi.fn(async () => respuestaJson({}));
        vi.stubGlobal('fetch', fetch);
        await api('/api/x/', { metodo: 'POST', formulario: { a: 1, b: ['x', 'y'], c: null } });
        expect(fetch.mock.calls[0][1].body.toString()).toBe('a=1&b=x&b=y');
    });
});

describe('utilidades', () => {
    it('construirUrl agrega los parámetros', () => {
        expect(construirUrl('/a/', { q: 'é', n: [1, 2] })).toBe('/a/?q=%C3%A9&n=1&n=2');
        expect(construirUrl('/a/?x=1', { y: 2 })).toBe('/a/?x=1&y=2');
        expect(construirUrl('/a/', {})).toBe('/a/');
    });

    it('leerCookie decodifica el valor', () => {
        document.cookie = 'csrftoken=a%2Fb; path=/';
        expect(leerCookie('csrftoken')).toBe('a/b');
        expect(leerCookie('no_existe')).toBeNull();
    });
});
