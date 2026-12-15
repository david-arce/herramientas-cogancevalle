import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { sirveIndex } from './src/rutas.js';

// Django (backend/, runserver) en desarrollo. En producción esto lo hace server.js con BACKEND_URL.
const DJANGO = process.env.BACKEND_URL || 'http://127.0.0.1:8000';

// Lo que va a Django: el API, las descargas y los datos de las pantallas, /admin/ y sus estáticos.
const RUTAS_DJANGO = [
    '/api', '/admin', '/static/admin', '/logout', '/presupuesto', '/conteo',
    '/lista', '/chart', '/send_data', '/traslados_resumen_json', '/config_proveedor_sku',
    '/export-elanco', '/clientes-elanco', '/config-proveedores',
];

/** Las pantallas del front abiertas en el navegador (Accept: text/html) las sirve Vite. */
function pantallaDelFront(req) {
    if (sirveIndex(req.method, req.url.split('?')[0], req.headers.accept)) return '/index.html';
    return undefined;
}

export default defineConfig({
    plugins: [react()],
    base: '/',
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
            bypass: pantallaDelFront,
        }])),
    },
    // `pnpm test` (Vitest): tests/ con un DOM de jsdom
    test: {
        environment: 'jsdom',
        include: ['tests/**/*.test.{js,jsx}'],
        // Sin esto Vitest deja vacío el CSS y cssPresupuesto() no encontraría la URL de las hojas
        css: { include: [/\.css/] },
    },
});
