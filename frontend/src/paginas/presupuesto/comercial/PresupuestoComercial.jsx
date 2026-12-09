import { useEffect, useRef, useState } from 'react';
import { api } from '../../../api.js';
import { useSesion } from '../../../sesion.jsx';
import { cargarScript } from '../cargarScript.js';
import LayoutComercial from './LayoutComercial.jsx';
import { PresupuestoTable, PresupuestoUtils } from './presupuestoTable.js';
import { cerrarMenus, mensajeDe, traerFilas } from './tablaPresupuesto.js';

/**
 * Proyección del presupuesto comercial (antes presupuesto_comercial_final.html).
 *
 * Se edita el "crecimiento ventas proyectado" del año actual y se guarda solo:
 *   · solo viajan las filas que cambiaron, un envío a la vez y siempre la versión más reciente;
 *   · copia en este navegador + reintentos si el servidor no responde (envio_seguro.js);
 *   · el estado termina en "Guardado HH:MM", "reintentando…" o un error claro, y si algo
 *     quedó sin guardar, al volver se ofrece recuperarlo.
 * Cuando cambian los crecimientos se recalcula el presupuesto de ventas (cuentas 1, 2, 41750201).
 *
 * envio_seguro.js se carga desde /static/ porque las grillas de Django también lo usan.
 */
const URL_DATOS = '/presupuesto/obtener-presupuesto-comercial/';
const URL_GUARDAR = '/presupuesto/guardar-presupuesto-comercial/';
const URL_GENERAR_VENTAS = '/presupuesto/ventas/generar/';
const URL_IMPORTAR = '/presupuesto/importar_crecimiento_ventas/';
const URL_EXPORTAR_BASE = '/presupuesto/exportar-crecimiento-ventas/';
const DEBOUNCE_MS = 900;
const VENTAS_ESPERA_MS = 4000;      // tras la última edición guardada se recalcula el presupuesto de ventas

const hora = () => new Date().toLocaleTimeString('es-CO', { hour: '2-digit', minute: '2-digit' });
const claveFila = (r) => [r.linea, r.nombre_centro_de_operacion || '', r.nombre_clase_cliente || ''].join('|');
const filaMinima = (r) => ({
    linea: r.linea,
    year: r.year,
    nombre_centro_de_operacion: r.nombre_centro_de_operacion || '',
    nombre_clase_cliente: r.nombre_clase_cliente || '',
    crecimiento_ventas: Number(r.crecimiento_ventas) || 0,
});

/** Recalcula proyección y márgenes de la fila cuando se edita el crecimiento de ventas. */
function alEditar(row, key, valor) {
    if (key !== 'crecimiento_ventas') return;
    const base = parseFloat(row.ventas) || 0;
    row.proyeccion_ventas = Math.round(base + base * (valor / 100));
    // El costo proyectado no es editable: el costo real del año actual es la referencia del margen
    const costos = parseFloat(row.costos) || 0;
    const utilidadValor = row.proyeccion_ventas - costos;
    const utilidadPct = row.proyeccion_ventas ? (utilidadValor / row.proyeccion_ventas) * 100 : 0;
    row.utilidad_valor = Math.round(utilidadValor);
    row.utilidad_porcentual = Number(utilidadPct.toFixed(2));
    row.variacion_proyectada_valor = Math.round(utilidadValor - (row.utilidad_valor_actual || 0));
    row.variacion_proyectada_porcentual = Number((utilidadPct - (row.utilidad_porcentual_actual || 0)).toFixed(2));
}

function columnas(soloAnioActual) {
    const dinero = (key, label, visible) => ({ key, label, type: 'money', ...(visible === false ? { visible } : {}) });
    return [
        { key: 'linea', label: 'Línea N1', type: 'text', filterable: true },
        { key: 'year', label: 'Año', type: 'text', filterable: true },
        { key: 'nombre_centro_de_operacion', label: 'Centro de operación', type: 'text', filterable: true },
        { key: 'nombre_clase_cliente', label: 'Clase cliente', type: 'text', filterable: true },
        dinero('ventas', 'Ventas'),
        dinero('costos', 'Costos'),
        { key: 'variacion_porcentual_ventas', label: 'Variación % ventas', type: 'percent' },
        dinero('variacion_valor_ventas', 'Variación ventas $', false),
        dinero('variacion_valor_costos', 'Variación costos $', false),
        dinero('variacion_mes_ventas', 'Variación mes ventas $', false),
        dinero('variacion_mes_costos', 'Variación mes costos $', false),
        dinero('variacion_precios_ventas', 'Variación precios ventas $', false),
        dinero('variacion_precios_costos', 'Variación precios costos $', false),
        { key: 'crecimiento_ventas', label: 'Crecimiento ventas proyectado', type: 'percent', editable: soloAnioActual },
        dinero('proyeccion_ventas', 'Proyección ventas'),
        { key: 'utilidad_porcentual', label: 'Margen proyectado %', type: 'percent' },
        dinero('utilidad_valor', 'Margen valor proyectado $'),
        { key: 'utilidad_porcentual_actual', label: 'Margen actual %', type: 'percent' },
        dinero('utilidad_valor_actual', 'Margen valor actual $'),
        { key: 'variacion_proyectada_porcentual', label: 'Variación %', type: 'percent' },
        dinero('variacion_proyectada_valor', 'Variación $'),
    ];
}

function Estado({ estado }) {
    return (
        <span className={`pt-autosave-status${estado.clase ? ` ${estado.clase}` : ''}`} aria-live="polite" title={estado.detalle || ''}>
            {estado.texto}
        </span>
    );
}

export default function PresupuestoComercial() {
    const { usuario = {} } = useSesion();
    const contenedor = useRef(null);
    const acciones = useRef({});
    const [puedeGenerar, setPuedeGenerar] = useState(false);
    const [guardado, setGuardado] = useState({ texto: '' });
    const [ventas, setVentas] = useState({ texto: '' });
    const [subiendo, setSubiendo] = useState(false);
    const archivo = useRef(null);
    const botonColumnas = useRef(null);

    useEffect(() => {
        api('/api/presupuesto/comercial/').then((d) => setPuedeGenerar(Boolean(d.puede_generar_ventas))).catch(() => {});
    }, []);

    useEffect(() => {
        let vigente = true;
        const ANIO_ACTUAL = new Date().getFullYear();
        const CLAVE_RESPALDO = `comercial|${usuario.username}|${ANIO_ACTUAL}`;
        const soloAnioActual = (row) => Number(row.year) === ANIO_ACTUAL;
        const mostrarEstado = (texto, clase) => { if (vigente) setGuardado({ texto, clase }); };
        const estadoVentas = (texto, clase, detalle) => { if (vigente) setVentas({ texto, clase, detalle }); };

        const pendientes = new Map();   // claveFila -> fila mínima aún no confirmada
        let ultimoEnvio = new Map();    // lo que se puso en la cola la última vez
        let debounceTimer = null;
        let huboCambiosReales = false;  // algún envío confirmado cambió un crecimiento
        let ventasTimer = null;
        let ventasPendiente = false;
        let ventasCorriendo = false;
        let ventasVersion = 0;
        let cola = null;
        let EnvioSeguro = null;

        function encolar() {
            debounceTimer = null;
            if (!pendientes.size || !cola) return;
            ultimoEnvio = new Map(Array.from(pendientes, ([k, f]) => [k, { ...f }]));
            cola.poner(Array.from(pendientes.values()));
        }

        function alCambiar(row) {
            if (!soloAnioActual(row)) return;
            pendientes.set(claveFila(row), filaMinima(row));
            mostrarEstado('✏️ Cambios sin guardar…', 'editando');
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(encolar, DEBOUNCE_MS);
        }

        async function generarVentas() {
            ventasTimer = null;
            if (!vigente) return;
            // Primero que termine de guardarse todo lo de la tabla
            if (debounceTimer || cola?.hayPendientes() || ventasCorriendo || !EnvioSeguro) {
                ventasTimer = setTimeout(generarVentas, 2000);
                return;
            }
            const version = ventasVersion;
            ventasCorriendo = true;
            estadoVentas('📈 Actualizando presupuesto de ventas…', 'guardando');
            try {
                const r = await EnvioSeguro.enviar(URL_GENERAR_VENTAS, {}, {
                    maxEsperaMs: 180000,
                    // El motivo real: sin conexión, sesión cerrada, tiempo agotado, base de datos caída...
                    onReintento: ({ error, espera }) => estadoVentas(
                        `⏳ Presupuesto de ventas: ${error.message} · reintento en ${Math.round(espera / 1000)} s`,
                        'editando', error.message),
                });
                // Sedes sin costo de ventas (su ejecutado no tiene ventas netas y costo para sacar el %)
                const sinCosto = Object.entries(r.sedes_sin_costo_ventas || {}).map(([s, m]) => [`${s} (sin costo de ventas)`, m]);
                const omitidas = [...Object.entries(r.sedes_omitidas || {}), ...sinCosto];
                if (omitidas.length) {
                    estadoVentas(`⚠️ Presupuesto de ventas actualizado ${hora()} · sin actualizar: ${omitidas.map(([s]) => s).join(', ')}`,
                        'error', omitidas.map(([s, m]) => `${s}: ${m}`).join('\n'));
                } else {
                    estadoVentas(`✅ Presupuesto de ventas actualizado ${hora()}`, 'guardado');
                }
            } catch (e) {
                estadoVentas(`❌ No se actualizó el presupuesto de ventas: ${e.message}`, 'error');
            } finally {
                ventasCorriendo = false;
                if (version === ventasVersion) ventasPendiente = false;   // si hubo cambios nuevos ya hay otro programado
            }
        }

        function programarVentas(esperaMs = VENTAS_ESPERA_MS) {
            ventasPendiente = true;
            ventasVersion += 1;
            clearTimeout(ventasTimer);
            estadoVentas('📈 El presupuesto de ventas se actualizará en unos segundos…', 'editando');
            ventasTimer = setTimeout(generarVentas, esperaMs);
        }

        const tabla = new PresupuestoTable({
            filaTotales: true,
            container: contenedor.current,
            exportFileName: 'Presupuesto_Comercial',
            emptyMessage: 'No hay datos cargados todavía',
            onEdit: alEditar,
            onChange: (row) => alCambiar(row),
            columns: columnas(soloAnioActual),
        });

        // Cambios que no alcanzaron a guardarse (página cerrada durante una actualización o un corte de red)
        function revisarRespaldo() {
            const respaldo = EnvioSeguro.respaldo(CLAVE_RESPALDO);
            if (!respaldo || !Array.isArray(respaldo.datos) || !respaldo.datos.length) return;
            const filas = new Map(tabla.getRows().filter(soloAnioActual).map((r) => [claveFila(r), r]));
            const faltan = respaldo.datos.filter((d) => {
                const r = filas.get(claveFila(d));
                return !r || (Number(r.crecimiento_ventas) || 0) !== (Number(d.crecimiento_ventas) || 0);
            });
            if (!faltan.length) {
                EnvioSeguro.descartar(CLAVE_RESPALDO);   // sí había llegado
                return;
            }
            const cuando = new Date(respaldo.ts).toLocaleString('es-CO', { dateStyle: 'medium', timeStyle: 'short' });
            const ok = window.confirm(`El ${cuando} cambiaste ${faltan.length} crecimiento(s) que no alcanzaron a guardarse `
                + '(por ejemplo, porque la aplicación se estaba actualizando). Quedaron en este navegador.\n\n'
                + '¿Recuperarlos y guardarlos ahora?');
            if (!ok) {
                EnvioSeguro.descartar(CLAVE_RESPALDO);
                return;
            }
            faltan.forEach((d) => {
                const r = filas.get(claveFila(d));
                if (!r) return;
                r.crecimiento_ventas = d.crecimiento_ventas;
                alEditar(r, 'crecimiento_ventas', Number(d.crecimiento_ventas) || 0);
                pendientes.set(claveFila(r), filaMinima(r));
            });
            tabla._renderBody();
            encolar();
        }

        async function cargarDatos(conIndicador = true) {
            const traer = async () => {
                const filas = await traerFilas(URL_DATOS);
                if (vigente) tabla.setData(filas);
            };
            if (!conIndicador) return traer();
            return PresupuestoUtils.conLoader(contenedor.current, 'Cargando presupuesto comercial…', traer);
        }

        const alSalir = (e) => {
            if (!(debounceTimer || cola?.hayPendientes() || ventasPendiente || ventasCorriendo)) return;
            e.preventDefault();
            e.returnValue = '';
        };
        window.addEventListener('beforeunload', alSalir);

        acciones.current = {
            exportar: () => tabla.exportToExcel(),
            columnas: (boton) => tabla.toggleColumnVisibilityMenu(boton),
            recalcular: () => programarVentas(0),
            cargarDatos,
            programarVentas,
        };

        Promise.all([
            cargarScript('/static/js/envio_seguro.js', 'EnvioSeguro'),
            cargarDatos(),
        ]).then(([modulo]) => {
            if (!vigente) return;
            EnvioSeguro = modulo;
            cola = EnvioSeguro.cola({
                clave: CLAVE_RESPALDO,
                url: URL_GUARDAR,
                esExito: (j) => j.status === 'ok',
                onEstado(estado, info) {
                    if (estado === 'enviando') {
                        mostrarEstado('💾 Guardando…', 'guardando');
                    } else if (estado === 'enviado') {
                        if ((info.respuesta && info.respuesta.cambios) > 0) huboCambiosReales = true;
                    } else if (estado === 'guardado') {
                        // Salen de "pendientes" solo los valores que viajaron en ese envío
                        ultimoEnvio.forEach((fila, k) => {
                            const actual = pendientes.get(k);
                            if (actual && actual.crecimiento_ventas === fila.crecimiento_ventas) pendientes.delete(k);
                        });
                        if (!debounceTimer && pendientes.size === 0) mostrarEstado(`✅ Guardado ${hora()}`, 'guardado');
                        if (huboCambiosReales) {
                            huboCambiosReales = false;
                            programarVentas();
                        }
                    } else if (estado === 'reintentando') {
                        const seg = Math.round(info.espera / 1000);
                        mostrarEstado(info.conRespaldo
                            ? `⏳ Servidor no disponible · reintento en ${seg} s · cambios a salvo en este navegador`
                            : `⏳ Servidor no disponible · reintento en ${seg} s · no cierres esta página`, 'editando');
                    } else if (estado === 'error') {
                        mostrarEstado(`❌ No se guardó: ${info.error.message}`, 'error');
                    }
                },
            });
            encolar();          // lo que se editó mientras cargaba envio_seguro.js
            revisarRespaldo();
        }).catch((e) => {
            mostrarEstado(`❌ No se pudieron cargar los datos; recarga la página en unos segundos (${e.message})`, 'error');
        });

        return () => {
            vigente = false;
            clearTimeout(debounceTimer);
            clearTimeout(ventasTimer);
            window.removeEventListener('beforeunload', alSalir);
            acciones.current = {};
            cerrarMenus();
        };
    }, [usuario.username]);

    const subirExcel = async (evento) => {
        const elegido = evento.target.files[0];
        evento.target.value = '';
        if (!elegido) return;
        if (!/\.(xlsx|xls)$/i.test(elegido.name)) {
            window.alert('❌ Solo se permiten archivos Excel (.xls o .xlsx)');
            return;
        }
        setSubiendo(true);
        try {
            const datos = await api(URL_IMPORTAR, { metodo: 'POST', formulario: { file: elegido } });
            window.alert(`✅ ${datos.mensaje}`);
            await acciones.current.cargarDatos?.();
            acciones.current.programarVentas?.(500);   // los crecimientos cambiaron: recalcular ventas
        } catch (e) {
            window.alert(`❌ Error al procesar el archivo:\n${mensajeDe(e)}`);
        } finally {
            setSubiendo(false);
        }
    };

    return (
        <LayoutComercial titulo="Presupuesto comercial">
            <div className="bloque-vista">
                <h2>📊 Proyección presupuesto general</h2>
                <div className="btn-group">
                    <input type="file" ref={archivo} accept=".xlsx,.xls" style={{ display: 'none' }} onChange={subirExcel} />
                    <button type="button" id="uploadExcelBtn" className="pt-btn" disabled={subiendo} onClick={() => archivo.current?.click()}>
                        📤 Subir Excel{subiendo && <span className="pt-spinner" />}
                    </button>
                    <a href={URL_EXPORTAR_BASE} className="pt-btn secondary" style={{ textDecoration: 'none' }}>📤 Exportar base Año Actual</a>
                    <button type="button" className="pt-btn secondary" onClick={() => acciones.current.exportar?.()}>
                        📥 Exportar a Excel Esta Tabla
                    </button>
                    <button type="button" ref={botonColumnas} className="pt-btn secondary"
                        onClick={() => acciones.current.columnas?.(botonColumnas.current)}>
                        👁️ Mostrar / ocultar columnas
                    </button>
                    {puedeGenerar && (
                        <button type="button" id="recalcularVentasBtn" className="pt-btn secondary"
                            title="Vuelve a generar en el presupuestado las ventas (crédito, contado, descuentos) y el costo de ventas de cada sede"
                            onClick={() => acciones.current.recalcular?.()}>
                            📈 Recalcular presupuesto de ventas
                        </button>
                    )}
                    <Estado estado={guardado} />
                    <Estado estado={ventas} />
                </div>
                <div ref={contenedor} />
            </div>
        </LayoutComercial>
    );
}
