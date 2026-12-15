import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import Pagina from '../src/componentes/Pagina.jsx';
import ErrorPermiso from '../src/paginas/ErrorPermiso.jsx';
import { cssPresupuesto } from '../src/paginas/presupuesto/comun.jsx';
import { esPantallaReactPresupuesto } from '../src/paginas/presupuesto/rutas.js';

afterEach(cleanup);

describe('ErrorPermiso', () => {
    it('403: pide iniciar sesión', () => {
        render(<ErrorPermiso estado="403" mensaje="" />);
        expect(screen.getByText('Error!')).toBeTruthy();
        expect(screen.getByRole('link', { name: 'aquí' }).getAttribute('href')).toBe('/login/');
    });

    it.each([
        ['400', 'No se pudo completar'],
        ['404', 'Página no encontrada'],
        ['500', 'Error del servidor'],
    ])('%s: título propio y enlace al inicio', (estado, titulo) => {
        render(<ErrorPermiso estado={estado} mensaje="" />);
        expect(screen.getByText(titulo)).toBeTruthy();
        expect(screen.getByRole('link', { name: 'Volver al inicio' }).getAttribute('href')).toBe('/');
    });

    it('muestra el motivo que manda el servidor', () => {
        render(<ErrorPermiso estado="400" mensaje="No hay datos para exportar." />);
        expect(screen.getByText('No hay datos para exportar.')).toBeTruthy();
    });
});

describe('Pagina', () => {
    it('pone las hojas de estilo de la pantalla y las quita al salir', () => {
        const href = cssPresupuesto('dashboard.css');
        const { unmount } = render(<Pagina titulo="Prueba" estilos={[href]}><p>hola</p></Pagina>);
        expect(document.title).toBe('Prueba');
        expect(document.head.querySelectorAll('link[data-pagina]')).toHaveLength(1);
        unmount();
        expect(document.head.querySelectorAll('link[data-pagina]')).toHaveLength(0);
    });
});

describe('cssPresupuesto', () => {
    it('da la URL de una hoja de src/estilos/presupuesto', () => {
        expect(cssPresupuesto('tabla_dinamica.css')).toMatch(/tabla_dinamica.*\.css/);
    });

    it('falla con una hoja que no existe (en vez de pedir una URL rota)', () => {
        expect(() => cssPresupuesto('no_existe.css')).toThrow(/no_existe\.css/);
    });
});

describe('rutas de React en presupuesto', () => {
    it.each([
        ['/presupuesto/dashboard/', true],
        ['/presupuesto/area/tulua/auxiliar/', true],
        ['/presupuesto/nomina/primas/', true],
        ['/presupuesto/nomina/exportar/', false],      // descarga: va a Django
        ['/presupuesto/obtener-consolidado/', false],  // endpoint
    ])('%s → %s', (ruta, esReact) => {
        expect(esPantallaReactPresupuesto(ruta)).toBe(esReact);
    });
});
