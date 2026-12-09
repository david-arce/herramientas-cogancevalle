import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import { cssPresupuesto } from './comun.jsx';

/** Ajustes → Orden de cuentas (antes ajustes/orden_cuentas.html). Solo el aprobador. */
const URLS = {
    listar: '/presupuesto/ajustes/orden-cuentas/listar/',
    sincronizar: '/presupuesto/ajustes/orden-cuentas/sincronizar/',
    guardar: '/presupuesto/ajustes/orden-cuentas/guardar/',
    eliminar: '/presupuesto/ajustes/orden-cuentas/eliminar/',
};

let siguienteClave = 0;
const conClave = (c) => ({ ...c, clave: `c${siguienteClave++}`, ctanombre: c.ctanombre || '' });

/** Avisos apilados en la esquina (como el toast de la plantilla). */
function useAvisos() {
    const [avisos, setAvisos] = useState([]);
    const avisar = useCallback((texto, tipo = 'info') => {
        const id = `${Date.now()}-${Math.random()}`;
        setAvisos((a) => [...a, { id, texto, tipo, visible: false }]);
        setTimeout(() => setAvisos((a) => a.map((x) => (x.id === id ? { ...x, visible: true } : x))), 30);
        setTimeout(() => setAvisos((a) => a.map((x) => (x.id === id ? { ...x, visible: false } : x))), 3500);
        setTimeout(() => setAvisos((a) => a.filter((x) => x.id !== id)), 3850);
    }, []);
    return [avisos, avisar];
}

export default function OrdenCuentas() {
    const [filas, setFilas] = useState([]);
    const [buscar, setBuscar] = useState('');
    const [arrastrando, setArrastrando] = useState(null);
    const [avisos, avisar] = useAvisos();
    const filasRef = useRef([]);
    filasRef.current = filas;

    const cargar = useCallback(async () => {
        try {
            const j = await api(URLS.listar);
            const lista = (j.data || []).map(conClave);
            setFilas(lista);
            if (!lista.length) avisar('Lista vacía: pulsa "Sincronizar cuentas" para poblarla', 'info');
        } catch (e) {
            avisar(`Error: ${e.message}`, 'error');
        }
    }, [avisar]);

    useEffect(() => { cargar(); }, [cargar]);

    const cambiar = (clave, campo, valor) => setFilas((f) => f.map((x) => (x.clave === clave ? { ...x, [campo]: valor } : x)));

    const sincronizar = async () => {
        avisar('Sincronizando… puede tardar unos segundos');
        try {
            const j = await api(URLS.sincronizar, { metodo: 'POST' });
            if (!j.success) throw new Error(j.error || 'Error');
            let msg = `✅ ${j.creadas} cuentas nuevas · ${j.nombres || 0} nombres completados (total ${j.total})`;
            if (j.sin_nombre) msg += ` · ${j.sin_nombre} sin nombre conocido`;
            avisar(msg, 'success');
            cargar();
        } catch (e) {
            avisar(`Error: ${e.datos?.error || e.message}`, 'error');
        }
    };

    const guardar = async () => {
        const cuentas = filas.map((r) => ({
            mcncuenta: r.mcncuenta,
            ctanombre: r.ctanombre,
            visible_total: r.visible_total,
            visible_sede: r.visible_sede,
        }));
        try {
            const j = await api(URLS.guardar, { metodo: 'POST', json: { cuentas } });
            if (!j.success) throw new Error(j.error || 'Error');
            avisar(`💾 ${j.guardadas} cuentas guardadas`, 'success');
        } catch (e) {
            avisar(`No se pudo guardar: ${e.datos?.error || e.message}`, 'error');
        }
    };

    const eliminar = async (c) => {
        const aviso = c.calculada
            ? `¿Quitar la fila calculada ${c.mcncuenta}? Dejará de verse en las tablas (para ocultarla basta con desmarcar Total/Sede). "Sincronizar cuentas" la vuelve a agregar.`
            : `¿Eliminar ${c.mcncuenta} de la lista de orden?`;
        if (!window.confirm(aviso)) return;
        if (c.id) {
            try {
                await api(URLS.eliminar, { metodo: 'POST', json: { id: Number(c.id) } });
            } catch (e) {
                avisar(`No se pudo eliminar: ${e.message}`, 'error');
                return;
            }
        }
        setFilas((f) => f.filter((x) => x.clave !== c.clave));
    };

    // Arrastrar: la fila se mueve mientras se arrastra, como en la plantilla
    const sobre = (evento, destino) => {
        evento.preventDefault();
        if (!arrastrando || arrastrando === destino.clave) return;
        const caja = evento.currentTarget.getBoundingClientRect();
        const antes = evento.clientY < caja.top + caja.height / 2;
        const lista = filasRef.current.filter((x) => x.clave !== arrastrando);
        const movida = filasRef.current.find((x) => x.clave === arrastrando);
        let indice = lista.findIndex((x) => x.clave === destino.clave);
        if (!antes) indice += 1;
        lista.splice(indice, 0, movida);
        if (lista.some((x, i) => x !== filasRef.current[i])) setFilas(lista);
    };

    const q = buscar.toLowerCase().trim();

    return (
        <LayoutPresupuesto titulo="Orden de cuentas"
            estilos={[cssPresupuesto('consolidado_sedes.css'), cssPresupuesto('orden_cuentas.css')]}>
            <div className="consolidado-wrap orden-wrap">
                <div className="orden-head">
                    <div className="orden-title">⚙️ Orden y nombres de cuentas</div>
                    <div className="controls-bar">
                        <div className="search-box">
                            <input type="text" id="buscar" placeholder="Buscar cuenta o nombre..." value={buscar}
                                onChange={(e) => setBuscar(e.target.value)} />
                        </div>
                        <button type="button" className="btn btn-outline" id="btnSync" onClick={sincronizar}>🔄 Sincronizar cuentas</button>
                        <button type="button" className="btn btn-export" id="btnGuardar" onClick={guardar}>💾 Guardar orden</button>
                    </div>
                </div>

                <div className="orden-hint">
                    Arrastra las filas para reordenar. <b>Total</b> = aparece en Consolidado/Presupuestado general y Total Base ·
                    <b> Sede</b> = aparece en las pestañas por sede. Los nombres se cargan al sincronizar y se comparten con Agrupación de cuentas; si dejas uno vacío se usa el que aparece en gris.
                    Las filas marcadas como <span className="badge-calc" style={{ margin: 0 }}>calculada</span> (códigos <code>CALC-…</code>) son los subtotales
                    (Ventas Netas, Margen Bruto, Utilidad Operacional…): se mueven, renombran y ocultan igual que una cuenta; qué cuentas suman
                    se define en Ajustes → Filas calculadas.
                </div>

                <div className="orden-list" id="lista">
                    <div className="orden-row header">
                        <div /><div>#</div><div>Cuenta</div><div>Nombre a mostrar</div>
                        <div className="chk-cell">Total</div><div className="chk-cell">Sede</div><div />
                    </div>
                    <div id="filas">
                        {filas.map((c, i) => {
                            const oculta = q && !`${c.mcncuenta} ${c.ctanombre}`.toLowerCase().includes(q);
                            const clases = ['orden-row'];
                            if (c.calculada) clases.push('es-calculada');
                            if (arrastrando === c.clave) clases.push('dragging');
                            if (oculta) clases.push('hidden-search');
                            const sugerido = c.sugerido || '(sin nombre)';
                            return (
                                <div key={c.clave} className={clases.join(' ')} draggable data-cuenta={c.mcncuenta}
                                    onDragStart={() => setArrastrando(c.clave)}
                                    onDragEnd={() => setArrastrando(null)}
                                    onDragOver={(e) => sobre(e, c)}>
                                    <div className="drag-handle">⠿</div>
                                    <div className="pos-num">{i + 1}</div>
                                    <div className="cta-code">
                                        {c.mcncuenta}
                                        {c.calculada && <span className="badge-calc" title="Subtotal calculado">calculada</span>}
                                    </div>
                                    <div>
                                        <input className="cta-nombre" type="text" value={c.ctanombre} placeholder={sugerido}
                                            title={`Si lo dejas vacío se usa: ${c.sugerido || 'el nombre contable'}`}
                                            onChange={(e) => cambiar(c.clave, 'ctanombre', e.target.value)} />
                                    </div>
                                    <div className="chk-cell">
                                        <input type="checkbox" className="chk-total" checked={!!c.visible_total}
                                            onChange={(e) => cambiar(c.clave, 'visible_total', e.target.checked)} />
                                    </div>
                                    <div className="chk-cell">
                                        <input type="checkbox" className="chk-sede" checked={!!c.visible_sede}
                                            onChange={(e) => cambiar(c.clave, 'visible_sede', e.target.checked)} />
                                    </div>
                                    <div><button type="button" className="btn-del" title="Eliminar" onClick={() => eliminar(c)}>✕</button></div>
                                </div>
                            );
                        })}
                    </div>
                </div>
            </div>

            <div id="toastContainer">
                {avisos.map((a) => (
                    <div key={a.id} className={`toast toast-${a.tipo}${a.visible ? ' show' : ''}`}>{a.texto}</div>
                ))}
            </div>
        </LayoutPresupuesto>
    );
}
