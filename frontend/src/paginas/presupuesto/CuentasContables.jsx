import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import { Icono, cssPresupuesto } from './comun.jsx';

/** Ajustes → Cuentas contables (antes ajustes/cuentas_contables.html). Solo el aprobador. */
const URLS = {
    listar: '/presupuesto/ajustes/cuentas-contables/listar/',
    crear: '/presupuesto/ajustes/cuentas-contables/crear/',
    actualizar: '/presupuesto/ajustes/cuentas-contables/actualizar/',
    eliminar: '/presupuesto/ajustes/cuentas-contables/eliminar/',
};

async function enviar(url, datos) {
    const r = await api(url, { metodo: 'POST', json: datos });
    if (!r.success) throw new Error(r.error || 'Error');
    return r;
}
const mensaje = (e) => e.datos?.error || e.message;

function FilaEdicion({ cuenta, alGuardar, alCancelar }) {
    const [numero, setNumero] = useState(cuenta.cuenta);
    const [nombre, setNombre] = useState(cuenta.nom_cuenta);
    const [guardando, setGuardando] = useState(false);
    const guardar = async () => {
        setGuardando(true);
        const ok = await alGuardar(numero.trim(), nombre.trim());
        if (!ok) setGuardando(false);
    };
    const teclas = (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            guardar();
        }
        if (e.key === 'Escape') alCancelar();
    };
    return (
        <tr>
            <td className="cc-col-cuenta">
                <input className="cc-input js-cuenta" inputMode="numeric" value={numero} onKeyDown={teclas}
                    onChange={(e) => setNumero(e.target.value)} />
            </td>
            <td>
                <input className="cc-input js-nombre" maxLength={255} value={nombre} autoFocus onKeyDown={teclas}
                    onChange={(e) => setNombre(e.target.value)} />
            </td>
            <td className="cc-col-acc">
                <button type="button" className="cc-btn cc-btn-ghost js-guardar" title="Guardar" disabled={guardando} onClick={guardar}>
                    <Icono nombre="check" />
                </button>
                <button type="button" className="cc-btn cc-btn-ghost js-cancelar" title="Cancelar" onClick={alCancelar}>
                    <Icono nombre="close" />
                </button>
            </td>
        </tr>
    );
}

export default function CuentasContables() {
    const [cuentas, setCuentas] = useState(null);
    const [errorCarga, setErrorCarga] = useState('');
    const [buscar, setBuscar] = useState('');
    const [editando, setEditando] = useState(null);
    const [nueva, setNueva] = useState({ cuenta: '', nom_cuenta: '' });
    const [creando, setCreando] = useState(false);
    const [borrando, setBorrando] = useState(null);
    const [aviso, setAviso] = useState({ texto: '', ok: true, visible: false });
    const temporizador = useRef(null);
    const campoCuenta = useRef(null);

    const avisar = (texto, ok = true) => {
        setAviso({ texto, ok, visible: true });
        clearTimeout(temporizador.current);
        temporizador.current = setTimeout(() => setAviso((a) => ({ ...a, visible: false })), 2800);
    };

    const cargar = useCallback(async () => {
        try {
            const r = await api(URLS.listar);
            if (!r.success) throw new Error(r.error || 'Error');
            setCuentas(r.data);
            setErrorCarga('');
        } catch (e) {
            setErrorCarga(mensaje(e));
        }
    }, []);

    useEffect(() => { cargar(); }, [cargar]);

    const crear = async (evento) => {
        evento.preventDefault();
        setCreando(true);
        try {
            await enviar(URLS.crear, { cuenta: nueva.cuenta.trim(), nom_cuenta: nueva.nom_cuenta.trim() });
            avisar('Cuenta creada');
            setNueva({ cuenta: '', nom_cuenta: '' });
            campoCuenta.current?.focus();
            await cargar();
        } catch (e) {
            avisar(mensaje(e), false);
        } finally {
            setCreando(false);
        }
    };

    const actualizar = async (original, cuenta, nombre) => {
        try {
            await enviar(URLS.actualizar, { cuenta_original: original, cuenta, nom_cuenta: nombre });
            setEditando(null);
            avisar('Cuenta actualizada');
            await cargar();
            return true;
        } catch (e) {
            avisar(mensaje(e), false);
            return false;
        }
    };

    const eliminar = async (c) => {
        if (!window.confirm(`¿Eliminar la cuenta ${c.cuenta} — ${c.nom_cuenta}?`)) return;
        setBorrando(c.cuenta);
        try {
            await enviar(URLS.eliminar, { cuenta: c.cuenta });
            avisar('Cuenta eliminada');
            await cargar();
        } catch (e) {
            avisar(mensaje(e), false);
        } finally {
            setBorrando(null);
        }
    };

    const q = buscar.trim().toLowerCase();
    const filas = (cuentas || []).filter((c) => !q || c.cuenta.includes(q) || c.nom_cuenta.toLowerCase().includes(q));

    let cuerpo;
    if (errorCarga) cuerpo = <tr><td colSpan={3} className="cc-empty">No se pudo cargar: {errorCarga}</td></tr>;
    else if (cuentas === null) cuerpo = <tr><td colSpan={3} className="cc-empty">Cargando…</td></tr>;
    else if (!filas.length) cuerpo = <tr><td colSpan={3} className="cc-empty">Sin resultados</td></tr>;
    else {
        cuerpo = filas.map((c) => (c.cuenta === editando ? (
            <FilaEdicion key={c.cuenta} cuenta={c} alCancelar={() => setEditando(null)}
                alGuardar={(cuenta, nombre) => actualizar(c.cuenta, cuenta, nombre)} />
        ) : (
            <tr key={c.cuenta}>
                <td className="cc-col-cuenta">{c.cuenta}</td>
                <td>{c.nom_cuenta}</td>
                <td className="cc-col-acc">
                    <button type="button" className="cc-btn cc-btn-ghost js-editar" title="Editar" onClick={() => setEditando(c.cuenta)}>
                        <Icono nombre="edit" />
                    </button>
                    <button type="button" className="cc-btn cc-btn-ghost cc-btn-danger js-eliminar" title="Eliminar"
                        disabled={borrando === c.cuenta} onClick={() => eliminar(c)}>
                        <Icono nombre="delete" />
                    </button>
                </td>
            </tr>
        )));
    }

    return (
        <LayoutPresupuesto titulo="Cuentas contables" estilos={[cssPresupuesto('cuentas_contables.css')]}>
            <div className="cc-wrap">
                <h2 className="cc-title"><Icono nombre="account_tree" /> Cuentas contables</h2>
                <p className="cc-sub">Catálogo de cuentas (tabla <code>cuentas_contables</code>).</p>

                <div className="cc-card">
                    <form id="formNueva" className="cc-form" autoComplete="off" onSubmit={crear}>
                        <div>
                            <label htmlFor="nuevaCuenta">Cuenta</label>
                            <input id="nuevaCuenta" ref={campoCuenta} className="cc-input" inputMode="numeric" placeholder="Ej. 541001"
                                required value={nueva.cuenta} onChange={(e) => setNueva((n) => ({ ...n, cuenta: e.target.value }))} />
                        </div>
                        <div>
                            <label htmlFor="nuevoNombre">Nombre</label>
                            <input id="nuevoNombre" className="cc-input" maxLength={255} placeholder="Ej. Honorarios" required
                                value={nueva.nom_cuenta} onChange={(e) => setNueva((n) => ({ ...n, nom_cuenta: e.target.value }))} />
                        </div>
                        <button type="submit" className="cc-btn cc-btn-primary" disabled={creando}>
                            <Icono nombre="add" /> Agregar
                        </button>
                    </form>
                </div>

                <div className="cc-card">
                    <div className="cc-toolbar">
                        <input id="buscar" className="cc-input" placeholder="Buscar por cuenta o nombre…" value={buscar}
                            onChange={(e) => setBuscar(e.target.value)} />
                        <span id="contador" className="cc-count">{cuentas ? `${filas.length} de ${cuentas.length} cuentas` : ''}</span>
                    </div>
                    <div className="cc-scroll">
                        <table className="cc-table">
                            <thead>
                                <tr>
                                    <th className="cc-col-cuenta">Cuenta</th>
                                    <th>Nombre</th>
                                    <th className="cc-col-acc">Acciones</th>
                                </tr>
                            </thead>
                            <tbody id="tbody">{cuerpo}</tbody>
                        </table>
                    </div>
                </div>
            </div>

            <div id="toast" className={`cc-toast${aviso.visible ? ' show' : ''} ${aviso.ok ? 'ok' : 'err'}`}>{aviso.texto}</div>
        </LayoutPresupuesto>
    );
}
