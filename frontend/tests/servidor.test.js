// @vitest-environment node
/**
 * server.js: qué sirve el front y qué pasa a Django. Un Django falso responde con lo que recibió.
 */
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { gunzipSync } from 'node:zlib';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { crearServidor } from '../server.js';

let dist;
let django;
let front;
let base;

const escuchar = (servidor) => new Promise((ok) => servidor.listen(0, '127.0.0.1', () => ok(servidor.address().port)));

beforeAll(async () => {
    dist = mkdtempSync(join(tmpdir(), 'front-dist-'));
    mkdirSync(join(dist, 'assets'));
    mkdirSync(join(dist, 'static', 'img'), { recursive: true });
    writeFileSync(join(dist, 'index.html'), '<div id="root"></div>');
    writeFileSync(join(dist, 'assets', 'app-abc.js'), 'console.log(1)');
    writeFileSync(join(dist, 'static', 'img', 'logo.png'), Buffer.from([0x89, 0x50, 0x4e, 0x47]));

    django = http.createServer((req, res) => {
        const partes = [];
        req.on('data', (p) => partes.push(p));
        req.on('end', () => {
            res.writeHead(200, { 'Content-Type': 'application/json', 'Set-Cookie': ['a=1; Path=/', 'b=2; Path=/'] });
            res.end(JSON.stringify({
                metodo: req.method, url: req.url, host: req.headers.host,
                proto: req.headers['x-forwarded-proto'], cuerpo: Buffer.concat(partes).toString(),
            }));
        });
    });
    const puertoDjango = await escuchar(django);
    front = crearServidor({ dist, backend: `http://127.0.0.1:${puertoDjango}` });
    base = `http://127.0.0.1:${await escuchar(front)}`;
});

afterAll(() => {
    front.close();
    django.close();
    rmSync(dist, { recursive: true, force: true });
});

const HTML = { Accept: 'text/html,application/xhtml+xml' };

describe('server.js', () => {
    it('las pantallas abiertas en el navegador reciben index.html', async () => {
        for (const ruta of ['/', '/login/', '/presupuesto/area/gh/', '/conteo/lista-tareas/?x=1', '/error/404/']) {
            const r = await fetch(base + ruta, { headers: HTML });
            expect(r.status, ruta).toBe(200);
            expect(await r.text(), ruta).toContain('id="root"');
            expect(r.headers.get('cache-control')).toBe('no-cache');
        }
    });

    it('los archivos de la build, con caché', async () => {
        const r = await fetch(`${base}/assets/app-abc.js`);
        expect(r.headers.get('content-type')).toContain('text/javascript');
        expect(r.headers.get('cache-control')).toContain('immutable');
        expect(await r.text()).toBe('console.log(1)');
        const logo = await fetch(`${base}/static/img/logo.png`);
        expect(logo.headers.get('content-type')).toBe('image/png');
        expect(new Uint8Array(await logo.arrayBuffer())[1]).toBe(0x50);
    });

    it('comprime los archivos de texto', async () => {
        const r = await new Promise((ok) => http.get(`${base}/assets/app-abc.js`, { headers: { 'Accept-Encoding': 'gzip' } }, ok));
        const partes = [];
        for await (const p of r) partes.push(p);
        expect(r.headers['content-encoding']).toBe('gzip');
        expect(gunzipSync(Buffer.concat(partes)).toString()).toBe('console.log(1)');
    });

    it('el API, los datos de las pantallas y las descargas van a Django con el Host público', async () => {
        const casos = [
            ['GET', '/api/auth/me/', {}],
            ['GET', '/presupuesto/area/gh/', { Accept: 'application/json' }],     // fetch a la URL de una pantalla
            ['GET', '/presupuesto/nomina/exportar/', HTML],                       // descarga con forma de pantalla
            ['GET', '/admin/', HTML],
            ['GET', '/static/admin/css/base.css', {}],
            ['GET', '/no-existe/', HTML],                                         // Django lleva a /error/404/
        ];
        for (const [metodo, ruta, cabeceras] of casos) {
            const r = await fetch(base + ruta, { method: metodo, headers: { ...cabeceras, 'X-Forwarded-Proto': 'https' } });
            const datos = await r.json();
            expect(datos.url, ruta).toBe(ruta);
            expect(datos.host).toBe(new URL(base).host);
            expect(datos.proto).toBe('https');
        }
    });

    it('reenvía el cuerpo y todas las cookies', async () => {
        const r = await fetch(`${base}/presupuesto/area/gh/`, { method: 'POST', headers: HTML, body: 'x=1&y=2' });
        const datos = await r.json();
        expect(datos).toMatchObject({ metodo: 'POST', cuerpo: 'x=1&y=2' });
        expect(r.headers.getSetCookie()).toEqual(['a=1; Path=/', 'b=2; Path=/']);
    });

    it('no sirve archivos fuera de dist/', async () => {
        const r = await fetch(`${base}/..%2fpackage.json`);
        expect((await r.json()).url).toBe('/..%2fpackage.json');   // no es un archivo: pasa a Django
    });

    it('sin Django responde 502 en JSON', async () => {
        const solo = crearServidor({ dist, backend: 'http://127.0.0.1:9' });
        const url = `http://127.0.0.1:${await escuchar(solo)}`;
        const r = await fetch(`${url}/api/auth/me/`);
        expect(r.status).toBe(502);
        expect((await r.json()).status).toBe('error');
        solo.close();
    });
});
