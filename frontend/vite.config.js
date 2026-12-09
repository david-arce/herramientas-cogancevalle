import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { esPantallaReactPresupuesto } from './src/paginas/presupuesto/rutas.js';

const RAIZ = fileURLToPath(new URL('.', import.meta.url));

// Django (runserver) en desarrollo: `pnpm dev` le pasa el API, los estáticos y las descargas.
const DJANGO = 'http://127.0.0.1:8000';
const RUTAS_DJANGO = [
    '/api', '/static', '/admin', '/presupuesto', '/logout',
    '/lista', '/chart', '/send_data', '/traslados_resumen_json', '/config_proveedor_sku',
    '/export-elanco', '/clientes-elanco/plantilla', '/config-proveedores/plantilla',
    '/conteo/toggle-verificado',
];

/**
 * /presupuesto va a Django, salvo las pantallas que ya son de React: al abrirlas en el
 * navegador (Accept: text/html) Vite sirve su index.html. Sus endpoints sí van a Django.
 */
function pantallaDeReact(req) {
    const ruta = req.url.split('?')[0];
    if (esPantallaReactPresupuesto(ruta) && (req.headers.accept || '').includes('text/html')) return '/index.html';
    return undefined;
}

/**
 * Huella del código fuente del front, escrita en dist/build-hash.txt.
 * Un test de Django (herramientas_cg/tests.py) la recalcula: si alguien cambia
 * frontend/src sin volver a ejecutar `pnpm build`, el test falla.
 * Debe calcularse igual que en `huella_front()` de Python.
 */
export function huellaFuente() {
    const archivos = ['index.html', 'package.json', 'vite.config.js'];
    const recorrer = (dir) => {
        for (const entrada of readdirSync(dir, { withFileTypes: true })) {
            const ruta = join(dir, entrada.name);
            if (entrada.isDirectory()) recorrer(ruta);
            else archivos.push(relative(RAIZ, ruta).split(sep).join('/'));
        }
    };
    recorrer(join(RAIZ, 'src'));
    archivos.sort();
    const hash = createHash('sha256');
    for (const archivo of archivos) {
        const contenido = readFileSync(join(RAIZ, archivo)).toString('utf8').replace(/\r\n/g, '\n');
        hash.update(`${archivo}\n${contenido}\n`, 'utf8');
    }
    return hash.digest('hex');
}

function escribirHuella() {
    return {
        name: 'huella-fuente',
        apply: 'build',
        closeBundle() {
            writeFileSync(join(RAIZ, 'dist', 'build-hash.txt'), `${huellaFuente()}\n`);
        },
    };
}

export default defineConfig(({ command }) => ({
    plugins: [react(), escribirHuella()],
    // Django sirve la build en /static/front/ (STATICFILES_DIRS + WhiteNoise)
    base: command === 'build' ? '/static/front/' : '/',
    build: {
        outDir: 'dist',
        emptyOutDir: true,
        assetsDir: 'assets',
    },
    server: {
        port: 5173,
        proxy: Object.fromEntries(RUTAS_DJANGO.map((ruta) => [ruta, {
            target: DJANGO,
            changeOrigin: false,
            bypass: ruta === '/presupuesto' ? pantallaDeReact : undefined,
        }])),
    },
}));
