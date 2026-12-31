import { useEffect, useRef, useState } from 'react';
import { ErrorApi, api } from '../../../api.js';
import LayoutComercial from './LayoutComercial.jsx';
import { mensajeDe } from './tablaPresupuesto.js';

/**
 * Importar ventas a BdVentasComercial y reemplazar un año con el resumen
 * (antes importar_ventas_comercial.html). Los archivos grandes se procesan en
 * segundo plano: aquí se consulta el avance cada 2 s.
 */
const esperar = (ms) => new Promise((r) => { setTimeout(r, ms); });
const ES_EXCEL = /\.(xlsx|xls)$/i;
const CAIDO = [502, 503, 504];

function Resultado({ estado }) {
    if (!estado) return null;
    const colores = estado.exito ? { background: '#e9f7ef', borderColor: '#b7e4c7' } : { background: '#fdecea', borderColor: '#f5c2c0' };
    return (
        <div style={{ marginTop: 16 }}>
            <div style={{ ...colores, border: '1px solid', borderRadius: 8, padding: 12, whiteSpace: 'pre-line' }}>{estado.texto}</div>
        </div>
    );
}

function BotonArchivo({ texto, ocupado, alElegir }) {
    const archivo = useRef(null);
    return (
        <>
            <input type="file" ref={archivo} accept=".xlsx,.xls" style={{ display: 'none' }}
                onChange={(e) => {
                    const elegido = e.target.files[0];
                    e.target.value = '';
                    if (elegido) alElegir(elegido);
                }} />
            <button type="button" className="pt-btn" disabled={ocupado} onClick={() => archivo.current?.click()}>
                {texto}{ocupado && <span className="pt-spinner" />}
            </button>
        </>
    );
}

/** Mensaje de un error de red o del servidor (los 502/504 no traen JSON). */
function textoError(e) {
    if (e instanceof ErrorApi && CAIDO.includes(e.status) && !e.datos?.mensaje) {
        return `El servidor no respondió a tiempo (${e.status}).`;
    }
    return mensajeDe(e) || 'Error al importar el archivo';
}

function ImportarDetalle() {
    const [estado, setEstado] = useState(null);
    const [ocupado, setOcupado] = useState(false);
    const montado = useRef(true);
    useEffect(() => () => { montado.current = false; }, []);
    const mostrar = (texto, exito = true) => { if (montado.current) setEstado({ texto, exito }); };

    const subir = async (archivo) => {
        if (!ES_EXCEL.test(archivo.name)) {
            window.alert('❌ Solo se permiten archivos Excel (.xls o .xlsx)');
            return;
        }
        setOcupado(true);
        mostrar(`⏳ Subiendo el archivo (${(archivo.size / 1048576).toFixed(1)} MB)…`);
        try {
            let datos = await api('/presupuesto/importar-bd-ventas-comercial/', { metodo: 'POST', formulario: { file: archivo } });
            if (datos.status === 'error') throw new Error(datos.mensaje || 'Error al importar el archivo');
            // Archivos grandes: el servidor responde 202 y lo procesa en segundo plano
            const inicio = Date.now();
            const urlEstado = datos.url_estado;
            let fallos = 0;
            while (datos.status === 'procesando') {
                if (!montado.current) return;
                mostrar(`⏳ ${datos.mensaje || 'Procesando…'} (${Math.round((Date.now() - inicio) / 1000)} s)`);
                await esperar(2000);
                try {
                    datos = await api(urlEstado, { cache: 'no-store' });
                    fallos = 0;
                } catch (e) {
                    if (!(e instanceof ErrorApi) || !CAIDO.includes(e.status)) throw e;
                    fallos += 1;
                    if (fallos > 10) throw new Error('El servidor no responde. Revise más tarde si los datos se cargaron.', { cause: e });
                }
            }
            if (datos.status === 'error') throw new Error(datos.mensaje || 'Error al importar el archivo');
            mostrar(datos.mensaje);
        } catch (e) {
            mostrar(`❌ ${textoError(e)}`, false);
        } finally {
            if (montado.current) setOcupado(false);
        }
    };

    return (
        <div className="bloque-vista">
            <h2>📥 Importar ventas (Excel) a BdVentasComercial</h2>
            <p>
                Sube el Excel de ventas detalladas (una fila por documento/ítem, con columnas <code>YYYY</code>,{' '}
                <code>MM</code>, <code>MCNZONA</code>, <code>LINNOMBRE</code>, <code>VGRNOMBRE</code>,{' '}
                <code>SUBTOTAL</code>, <code>COSTO_VTA</code>, etc.). El sistema lo depura y lo consolida
                automáticamente por año y mes antes de guardarlo.
            </p>
            <p>
                También se acepta el mismo informe con los otros nombres de columna (<code>yyyy</code>, <code>mm</code>,{' '}
                <code>zona</code>, <code>linea_nom</code>, <code>cliente_grp_nom</code>, <code>ven_cc</code>,{' '}
                <code>sku</code>, <code>subtotal</code>, <code>costo_vta</code>, etc.).
            </p>
            <div className="btn-group">
                <BotonArchivo texto="📤 Seleccionar y subir Excel" ocupado={ocupado} alElegir={subir} />
            </div>
            <Resultado estado={estado} />
        </div>
    );
}

const CAMPOS = [
    { valor: 'valor_neto', texto: 'Valor neto (ventas)' },
    { valor: 'valor_costo', texto: 'Valor costo' },
];

function ReemplazarAnio({ anios, anioActual }) {
    const [anio, setAnio] = useState(anioActual);
    const [campo, setCampo] = useState('valor_neto');
    const [estado, setEstado] = useState(null);
    const [ocupado, setOcupado] = useState(false);

    useEffect(() => setAnio(anioActual), [anioActual]);

    const subir = async (archivo) => {
        const campoTexto = CAMPOS.find((c) => c.valor === campo).texto;
        if (!window.confirm(`Se borrarán TODOS los registros de ${anio} y el ${campoTexto.toLowerCase()} `
            + `quedará igual al archivo "${archivo.name}". ¿Continuar?`)) return;
        setOcupado(true);
        setEstado({ texto: '⏳ Procesando…', exito: true });
        try {
            const datos = await api('/presupuesto/importar-ventas-resumen-anual/', {
                metodo: 'POST', formulario: { file: archivo, anio, campo },
            });
            if (datos.status === 'error') throw new Error(datos.mensaje || 'Error al importar el archivo');
            setEstado({ texto: datos.mensaje, exito: true });
        } catch (e) {
            setEstado({ texto: `❌ ${textoError(e)}`, exito: false });
        } finally {
            setOcupado(false);
        }
    };

    return (
        <div className="bloque-vista" style={{ marginTop: 24 }}>
            <h2>🗓️ Reemplazar un año completo (resumen por zona, segmento y línea)</h2>
            <p>
                Excel con columnas <code>ZONA</code>, <code>SEGMENTO</code>, <code>LINEA</code>, <code>ENERO</code> …{' '}
                <code>DICIEMBRE</code> (y <code>TOTAL</code>, que solo se usa para avisar si no cuadra). Se borra{' '}
                <strong>todo</strong> el año elegido y se reemplaza con el archivo: el valor elegido sale del archivo y
                el otro valor (neto o costo) se conserva con lo que tenía.
            </p>
            <div className="btn-group" style={{ gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <label>Año a reemplazar{' '}
                    <select id="resumenAnio" value={anio ?? ''} onChange={(e) => setAnio(Number(e.target.value))}>
                        {anios.map((a) => <option key={a} value={a}>{a}</option>)}
                    </select>
                </label>
                <label>Los valores del archivo son{' '}
                    <select id="resumenCampo" value={campo} onChange={(e) => setCampo(e.target.value)}>
                        {CAMPOS.map((c) => <option key={c.valor} value={c.valor}>{c.texto}</option>)}
                    </select>
                </label>
                <BotonArchivo texto="📤 Seleccionar y reemplazar" ocupado={ocupado || anio === null} alElegir={subir} />
            </div>
            <Resultado estado={estado} />
        </div>
    );
}

export default function ImportarVentas() {
    const [info, setInfo] = useState({ anios_reemplazo: [], anio_actual: null });
    useEffect(() => { api('/api/presupuesto/comercial/').then(setInfo).catch(() => {}); }, []);
    return (
        <LayoutComercial titulo="Importar ventas">
            <ImportarDetalle />
            <ReemplazarAnio anios={info.anios_reemplazo} anioActual={info.anio_actual} />
        </LayoutComercial>
    );
}
