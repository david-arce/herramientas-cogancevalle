/**
 * Servicio del front en producción (Railway): `pnpm build` y luego `node server.js`.
 *
 * - Pantallas del front abiertas en el navegador (src/rutas.json, GET con Accept: text/html):
 *   index.html.
 * - Archivos de la build (dist/: assets/, static/img, static/manuales…): tal cual.
 * - Todo lo demás (el API, las descargas de Excel, /admin/, /logout/): a Django (BACKEND_URL),
 *   por la red privada. El navegador ve un solo dominio: la sesión, el CSRF y las cookies
 *   funcionan igual que cuando Django servía todo, sin CORS.
 *
 * Variables: PORT (la pone Railway) y BACKEND_URL, p. ej. http://backend.railway.internal:8000
 * Sin dependencias: solo Node (>= 20).
 */
import { createReadStream, existsSync, readFileSync, statSync } from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import { extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { sirveIndex } from './src/rutas.js';

const TIPOS = {
    '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
    '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon',
    '.woff': 'font/woff', '.woff2': 'font/woff2', '.pdf': 'application/pdf', '.txt': 'text/plain; charset=utf-8',
    '.map': 'application/json; charset=utf-8',
};
const COMPRIMIBLES = new Set(['.html', '.js', '.css', '.json', '.svg', '.txt', '.map']);

// Cabeceras de un solo salto: no se reenvían (RFC 9110 §7.6.1)
const SALTO = new Set(['connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te',
    'trailer', 'transfer-encoding', 'upgrade', 'proxy-connection']);

function sinSalto(cabeceras) {
    const quitar = new Set(SALTO);
    for (const c of String(cabeceras.connection || '').split(',')) if (c.trim()) quitar.add(c.trim().toLowerCase());
    return Object.fromEntries(Object.entries(cabeceras).filter(([k]) => !quitar.has(k.toLowerCase())));
}

export function crearServidor({ dist, backend }) {
    const raiz = resolve(dist);
    const destino = new URL(backend);
    const cliente = destino.protocol === 'https:' ? https : http;
    const comprimidos = new Map();   // ruta → gzip (los archivos de la build no cambian mientras corre)

    /** Archivo de dist/ para esta ruta, o null. Nunca fuera de dist/. */
    function archivo(ruta) {
        let relativa;
        try {
            relativa = decodeURIComponent(ruta);
        } catch {
            return null;
        }
        const completa = normalize(join(raiz, relativa));
        if (completa !== raiz && !completa.startsWith(raiz + sep)) return null;
        try {
            return statSync(completa).isFile() ? completa : null;
        } catch {
            return null;
        }
    }

    function servirArchivo(req, res, completa, cache) {
        const ext = extname(completa).toLowerCase();
        const cabeceras = {
            'Content-Type': TIPOS[ext] || 'application/octet-stream',
            'Cache-Control': cache,
            'X-Content-Type-Options': 'nosniff',
        };
        if (COMPRIMIBLES.has(ext) && /\bgzip\b/.test(req.headers['accept-encoding'] || '')) {
            if (!comprimidos.has(completa)) comprimidos.set(completa, gzipSync(readFileSync(completa)));
            const cuerpo = comprimidos.get(completa);
            res.writeHead(200, { ...cabeceras, 'Content-Encoding': 'gzip', Vary: 'Accept-Encoding', 'Content-Length': cuerpo.length });
            res.end(req.method === 'HEAD' ? undefined : cuerpo);
            return;
        }
        res.writeHead(200, { ...cabeceras, 'Content-Length': statSync(completa).size });
        if (req.method === 'HEAD') res.end();
        else createReadStream(completa).pipe(res);
    }

    function aDjango(req, res) {
        const origen = req.socket.remoteAddress || '';
        const cabeceras = {
            ...sinSalto(req.headers),
            // El Host público se conserva: Django arma con él las URL y valida ALLOWED_HOSTS / CSRF
            'x-forwarded-for': req.headers['x-forwarded-for'] ? `${req.headers['x-forwarded-for']}, ${origen}` : origen,
            'x-forwarded-proto': req.headers['x-forwarded-proto'] || 'http',
            'x-forwarded-host': req.headers['x-forwarded-host'] || req.headers.host || '',
        };
        const peticion = cliente.request({
            protocol: destino.protocol, hostname: destino.hostname, port: destino.port,
            method: req.method, path: req.url, headers: cabeceras,
        }, (respuesta) => {
            res.writeHead(respuesta.statusCode, respuesta.statusMessage, sinSalto(respuesta.headers));
            respuesta.pipe(res);
        });
        peticion.on('error', (error) => {
            console.error(`[front] Django no respondió (${req.method} ${req.url}): ${error.message}`);
            if (res.headersSent) {
                res.destroy();
                return;
            }
            res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' });
            res.end(JSON.stringify({ status: 'error', msg: 'El servidor no está disponible. Intenta de nuevo en un momento.' }));
        });
        req.pipe(peticion);   // el cuerpo (subidas de Excel) pasa sin cargarse en memoria
    }

    const servidor = http.createServer((req, res) => {
        const ruta = (req.url || '/').split('?')[0];
        if (sirveIndex(req.method, ruta, req.headers.accept)) {
            servirArchivo(req, res, join(raiz, 'index.html'), 'no-cache');
            return;
        }
        const completa = (req.method === 'GET' || req.method === 'HEAD') ? archivo(ruta) : null;
        if (completa && !completa.endsWith(`${sep}index.html`)) {
            // assets/ lleva la huella en el nombre: se puede guardar para siempre
            const inmutable = ruta.startsWith('/assets/');
            servirArchivo(req, res, completa, inmutable ? 'public, max-age=31536000, immutable' : 'public, max-age=3600');
            return;
        }
        aDjango(req, res);
    });
    // Descargas y cálculos largos: Django (gunicorn) corta a los 400 s; aquí no hay otro límite
    servidor.requestTimeout = 0;
    servidor.timeout = 0;
    return servidor;
}

// node server.js
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
    const dist = fileURLToPath(new URL('./dist', import.meta.url));
    if (!existsSync(join(dist, 'index.html'))) {
        console.error('[front] Falta dist/: ejecuta "pnpm build".');
        process.exit(1);
    }
    const backend = process.env.BACKEND_URL;
    if (!backend) {
        console.error('[front] Falta la variable BACKEND_URL (p. ej. http://backend.railway.internal:8000).');
        process.exit(1);
    }
    const puerto = Number(process.env.PORT) || 3000;
    crearServidor({ dist, backend }).listen(puerto, () => {
        console.log(`[front] Escuchando en el puerto ${puerto}; Django en ${backend}`);
    });
}
