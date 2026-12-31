/**
 * Los módulos de src/paginas/presupuesto/scripts/ (antes los JS clásicos de presupuestoApp/static/js).
 * Cada uno guarda su estado al iniciarse, así que cada test importa una copia nueva (vi.resetModules).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const MODULOS = import.meta.glob('../src/paginas/presupuesto/scripts/*.js');

beforeEach(() => {
    vi.resetModules();
    document.body.innerHTML = '';
    localStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

function ponerConfigSubtotales(config) {
    document.body.innerHTML = `<script type="application/json" id="configSubtotales">${JSON.stringify(config)}</script>`;
}

it('son los 13 módulos y todos exportan iniciar()', async () => {
    const nombres = Object.keys(MODULOS).map((r) => r.split('/').pop()).sort();
    expect(nombres).toEqual([
        'carga_consolidado_base.js', 'comparativo_general.js', 'consolidado_general.js', 'envio_seguro.js',
        'filas_calculadas.js', 'grilla_presupuesto.js', 'presupuestado_general.js', 'presupuesto_arl_cargo.js',
        'presupuesto_distribucion.js', 'presupuesto_nomina.js', 'presupuesto_tabla.js', 'subtotales.js',
        'tabla_dinamica.js',
    ]);
    for (const cargar of Object.values(MODULOS)) {
        expect(typeof (await cargar()).iniciar).toBe('function');
    }
});

describe('subtotales', () => {
    it('lee #configSubtotales al iniciarse y suma por cuentas y prefijos', async () => {
        ponerConfigSubtotales({ OtrosIngresos: { nombre: 'Otros Ingresos', cuentas: ['4210'], prefijos: ['425'] } });
        const { iniciar } = await import('../src/paginas/presupuesto/scripts/subtotales.js');
        const S = iniciar();
        expect(iniciar()).toBe(S);   // una sola vez
        const filas = [
            { mcncuenta: '4210', Enero: '10', total: '10' },
            { mcncuenta: '425001', Enero: '5', total: '5' },
            { mcncuenta: '5105', Enero: '99', total: '99' },
        ];
        expect(S.sumar(filas, 'OtrosIngresos', ['Enero'])).toEqual({ Enero: 15, total: 15 });
        expect(S.resumen('OtrosIngresos')).toBe('4210 · inicia con 425');
        expect(S.resumen('NoConfigurada')).toBe('sin cuentas');
    });

    it('una configuración inválida no rompe la pantalla', async () => {
        document.body.innerHTML = '<script type="application/json" id="configSubtotales">{malo</script>';
        const error = vi.spyOn(console, 'error').mockImplementation(() => {});
        const { iniciar } = await import('../src/paginas/presupuesto/scripts/subtotales.js');
        expect(iniciar().config).toEqual({});
        expect(error).toHaveBeenCalled();
        error.mockRestore();
    });
});

describe('filas_calculadas', () => {
    it('intercala las filas calculadas donde las pone Orden de cuentas', async () => {
        ponerConfigSubtotales({ '54': { cuentas: [], prefijos: ['54'] } });
        const { iniciar } = await import('../src/paginas/presupuesto/scripts/filas_calculadas.js');
        const F = iniciar();
        const data = [{ mcncuenta: '4135', Enero: 100, total: 100 }, { mcncuenta: '5405', Enero: 30, total: 30 }];
        const filas = F.construir(data, ['4135', 'CALC-GASTOS-VENTAS', '5405'], 'sede');
        expect(filas.map((f) => f.mcncuenta || f.tipoTotal)).toEqual(['4135', '54', '5405']);
        expect(filas[1]).toMatchObject({ isTotalRow: true, ctanombre: 'GASTOS DE VENTAS', Enero: 30 });
        expect(F.esCalculada('CALC-EXCEDENTES')).toBe(true);
        expect(F.esPorcentaje('PctMargenBruto')).toBe(true);
    });
});

describe('envio_seguro', () => {
    const cargar = async () => (await import('../src/paginas/presupuesto/scripts/envio_seguro.js')).iniciar();
    const respuesta = (cuerpo, status, tipo = 'application/json') => new Response(cuerpo, { status, headers: { 'content-type': tipo } });

    it('guarda y descarta el respaldo en localStorage', async () => {
        const E = await cargar();
        localStorage.setItem('envioSeguro:tabla', JSON.stringify({ datos: [1, 2] }));
        expect(E.respaldo('tabla')).toEqual({ datos: [1, 2] });
        E.descartar('tabla');
        expect(E.respaldo('tabla')).toBeNull();
    });

    it('distingue un error que se reintenta (servidor caído) de uno definitivo', async () => {
        document.cookie = 'csrftoken=tok; path=/';
        const E = await cargar();
        const fetch = vi.fn()
            .mockResolvedValueOnce(respuesta('<html>502</html>', 502, 'text/html'))
            .mockResolvedValueOnce(respuesta(JSON.stringify({ msg: 'Dato inválido' }), 400));
        vi.stubGlobal('fetch', fetch);

        const caido = await E.intentar('/guardar/', '{}').catch((e) => e);
        expect(caido.transitorio).toBe(true);
        const invalido = await E.intentar('/guardar/', '{}').catch((e) => e);
        expect(invalido.permanente).toBe(true);
        expect(invalido.message).toBe('Dato inválido');
        expect(fetch.mock.calls[0][1].headers['X-CSRFToken']).toBe('tok');
    });

    it('enviar() reintenta solo tras un fallo transitorio', async () => {
        vi.useFakeTimers();
        const E = await cargar();
        vi.stubGlobal('fetch', vi.fn()
            .mockRejectedValueOnce(new TypeError('Failed to fetch'))
            .mockResolvedValueOnce(respuesta(JSON.stringify({ status: 'ok' }), 200)));
        const reintentos = [];
        const promesa = E.enviar('/guardar/', { a: 1 }, { onReintento: (info) => reintentos.push(info.intento) });
        await vi.runAllTimersAsync();
        await expect(promesa).resolves.toEqual({ status: 'ok' });
        expect(reintentos).toEqual([1]);
        vi.useRealTimers();
    });
});
