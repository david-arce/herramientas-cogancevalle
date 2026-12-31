/**
 * App: el chequeo de cada pantalla lo da Django (/api/pantalla/) y la página /error/<estado>/.
 */
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App.jsx';
import { SesionProvider } from '../src/sesion.jsx';
import { sirveIndex, tieneChequeo } from '../src/rutas.js';

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
});

const json = (status, datos) => new Response(JSON.stringify(datos), {
    status, headers: { 'Content-Type': 'application/json' },
});

/** fetch falso: la sesión (con permisos de aprobador) y la respuesta de /api/pantalla/. */
function simularDjango(pantalla) {
    const pedidas = [];
    vi.stubGlobal('fetch', vi.fn(async (url) => {
        pedidas.push(String(url));
        if (String(url).startsWith('/api/auth/me/')) {
            return json(200, { autenticado: true, usuario: { username: 'qa' }, permisos: { es_aprobador_presupuesto: true } });
        }
        if (String(url).startsWith('/api/pantalla/')) return pantalla();
        return json(404, { status: 'error' });
    }));
    return pedidas;
}

const abrir = (ruta) => render(
    <MemoryRouter initialEntries={[ruta]}><SesionProvider><App /></SesionProvider></MemoryRouter>,
);

describe('App', () => {
    it('sin permiso en Django muestra el error con el motivo', async () => {
        const pedidas = simularDjango(() => json(403, { status: 'error', msg: 'El plazo de edición cerró.' }));
        abrir('/presupuesto/dashboard/');
        expect(await screen.findByText('El plazo de edición cerró.')).toBeTruthy();
        expect(pedidas).toContain('/api/pantalla/?ruta=%2Fpresupuesto%2Fdashboard%2F');
    });

    it('una pantalla que Django no conoce: página no encontrada', async () => {
        simularDjango(() => json(404, { status: 'error', msg: '' }));
        abrir('/presupuesto/area/gh/');
        expect(await screen.findByText('Página no encontrada')).toBeTruthy();
    });

    it('/error/<estado>/ muestra el motivo de la descarga que no se pudo', async () => {
        const pedidas = simularDjango(() => json(200, { ok: true }));
        abrir('/error/400/?mensaje=No%20hay%20datos%20para%20exportar.');
        expect(await screen.findByText('No hay datos para exportar.')).toBeTruthy();
        expect(pedidas.some((u) => u.startsWith('/api/pantalla/'))).toBe(false);
    });
});

describe('rutas.js', () => {
    it.each([
        ['GET', '/', 'text/html', true],
        ['GET', '/presupuesto/area/gh/enviado/2/', 'text/html', true],
        ['GET', '/presupuesto/area/gh/', 'application/json', false],   // fetch: a Django
        ['POST', '/presupuesto/area/gh/', 'text/html', false],
        ['GET', '/presupuesto/nomina/exportar/', 'text/html', false],  // descarga
        ['GET', '/lista/', 'text/html', false],
    ])('sirveIndex(%s, %s, %s) = %s', (metodo, ruta, accept, esperado) => {
        expect(sirveIndex(metodo, ruta, accept)).toBe(esperado);
    });

    it('login y error no tienen chequeo en Django', () => {
        expect(tieneChequeo('/login/')).toBe(false);
        expect(tieneChequeo('/error/403/')).toBe(false);
        expect(tieneChequeo('/conteo/')).toBe(true);
    });
});
