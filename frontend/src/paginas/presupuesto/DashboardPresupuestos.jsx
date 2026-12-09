import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Icono, cssPresupuesto, useAviso } from './comun.jsx';
import { Dialogo } from './editorCuentas.jsx';

/**
 * Presupuesto → Dashboard (antes presupuesto_consolidado/dashboard_presupuestos.html). Solo el aprobador.
 * Una tarjeta por área + nómina: abrir su presupuesto y subirlo (o quitarlo) de Cuenta 5 presupuestado.
 */
const URL_API = '/api/presupuesto/dashboard/';

const ICONOS = {
    subido: 'check_circle', pendiente: 'schedule', desactualizado: 'sync_problem', sin_aprobar: 'remove_circle_outline',
    sin_datos: 'remove_circle_outline', sin_confirmar: 'hourglass_empty', sin_destinos: 'error_outline',
};
const SIN_BOTON = ['sin_aprobar', 'sin_datos', 'sin_confirmar', 'sin_destinos'];
const yaSubido = (estado) => estado === 'subido' || estado === 'desactualizado';

function Tarjeta({ t, ocupada, alPedir }) {
    const e = t.cuenta5;
    const sinBoton = SIN_BOTON.includes(e.estado);
    const registros = e.registros_subidos || 0;
    return (
        <article className="card area-card" style={{ background: t.color }} aria-labelledby={`lbl-${t.clave}`} data-area={t.clave}>
            <a className="card-link" href={t.url_ver} target="_blank" rel="noopener noreferrer">
                <span className="material-icons card-icon" aria-hidden="true">{t.icono}</span>
                <h3 id={`lbl-${t.clave}`} className="card-title">{t.titulo}</h3>
                <p className="card-number">Haz clic para ver el presupuesto</p>
            </a>
            <div className="c5-panel">
                <div className="c5-estado" aria-live="polite">
                    <span className={`c5-badge c5-badge--${e.estado}`}>
                        <Icono nombre={ICONOS[e.estado] || 'info'} />
                        <span className="c5-texto">{e.texto}</span>
                    </span>
                    <small className="c5-detalle">{e.detalle}</small>
                    {t.url_destinos && e.estado === 'sin_destinos' && (
                        <Link className="c5-link" to={t.url_destinos}>
                            <Icono nombre="call_split" /> Asignar destinos en Ajustes
                        </Link>
                    )}
                </div>
                <button type="button" className={`c5-btn${ocupada === 'subir' ? ' cargando' : ''}`}
                    disabled={!!ocupada || sinBoton} title={sinBoton ? e.texto : ''}
                    onClick={() => alPedir(t, 'subir')}>
                    <Icono nombre="cloud_upload" />
                    <span className="c5-btn-texto">{yaSubido(e.estado) ? 'Volver a subir presupuesto' : 'Subir presupuesto'}</span>
                </button>
                {t.url_quitar && (
                    <button type="button" className={`c5-btn c5-btn--peligro${ocupada === 'quitar' ? ' cargando' : ''}`}
                        disabled={!!ocupada || !registros} title={registros ? '' : 'No hay nada subido para eliminar'}
                        onClick={() => alPedir(t, 'quitar')}>
                        <Icono nombre="delete" />
                        <span className="c5-btn-texto">Eliminar de presupuesto</span>
                    </button>
                )}
            </div>
        </article>
    );
}

export default function DashboardPresupuestos() {
    const [tarjetas, setTarjetas] = useState(null);
    const [pedido, setPedido] = useState(null);           // {t, accion} en el diálogo de confirmar
    const [ocupadas, setOcupadas] = useState({});        // clave -> 'subir' | 'quitar'
    const [sinPermiso, setSinPermiso] = useState(false);
    const [aviso, avisar] = useAviso(6000);

    useEffect(() => {
        api(URL_API).then((d) => setTarjetas(d.tarjetas)).catch((e) => {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else avisar(e.message, 'error');
        });
    }, [avisar]);

    if (sinPermiso) return <ErrorPermiso />;

    const ejecutar = async () => {
        const { t, accion } = pedido;
        setPedido(null);
        setOcupadas((o) => ({ ...o, [t.clave]: accion }));
        const quitando = accion === 'quitar';
        try {
            let datos;
            try {
                datos = await api(quitando ? t.url_quitar : t.url_subir, { metodo: 'POST', json: {} });
            } catch (e) {
                if (!e.datos) throw e;
                datos = e.datos;                       // 400 con {success: false, msg, estado}
            }
            if (datos.estado) {
                setTarjetas((ts) => ts.map((x) => (x.clave === t.clave ? { ...x, cuenta5: datos.estado } : x)));
            }
            avisar(datos.msg || (datos.success ? 'Listo' : (quitando ? 'No se pudo eliminar' : 'No se pudo subir')),
                datos.success ? 'ok' : 'error');
        } catch {
            avisar(quitando ? 'Error de conexión al eliminar del presupuesto' : 'Error de conexión al subir el presupuesto', 'error');
        } finally {
            setOcupadas((o) => {
                const resto = { ...o };
                delete resto[t.clave];
                return resto;
            });
        }
    };

    let titulo = '';
    let texto = '';
    if (pedido) {
        const { t, accion } = pedido;
        if (accion === 'quitar') {
            const n = Number(t.cuenta5.registros_subidos || 0).toLocaleString('es-CO');
            titulo = '⚠️ Eliminar de presupuesto';
            texto = `¿Eliminar los ${n} registros que se subieron de ${t.titulo} a Cuenta 5 presupuestado? `
                + 'Lo cargado por Excel y lo de otras áreas no se toca, y el presupuesto de '
                + `${t.titulo.toLowerCase()} sigue intacto: puedes volver a subirlo cuando quieras.`;
        } else {
            titulo = 'Subir presupuesto';
            texto = `Se subirá ${t.cuenta5.descripcion} a Cuenta 5 presupuestado.`
                + (yaSubido(t.cuenta5.estado) ? ' Reemplazará los registros que ya se habían subido.' : '');
        }
    }

    return (
        <LayoutPresupuesto titulo="Presupuestos" estilos={[cssPresupuesto('dashboard_presupuestos.css')]}>
            <section aria-label="Presupuestos por área" className="dashboard-summary">
                {(tarjetas || []).map((t) => (
                    <Tarjeta key={t.clave} t={t} ocupada={ocupadas[t.clave]} alPedir={(x, accion) => setPedido({ t: x, accion })} />
                ))}
            </section>

            <Dialogo abierto={!!pedido} alCerrar={() => setPedido(null)} className="c5-dialogo" etiqueta="dlgCuenta5Titulo">
                <h2 id="dlgCuenta5Titulo">{titulo}</h2>
                <p id="dlgCuenta5Texto">{texto}</p>
                <div className="c5-dialogo-botones">
                    <button type="button" onClick={() => setPedido(null)}>Cancelar</button>
                    <button type="button" onClick={ejecutar}
                        className={`c5-confirmar${pedido?.accion === 'quitar' ? ' c5-confirmar--peligro' : ''}`}>
                        {pedido?.accion === 'quitar' ? 'Eliminar' : 'Subir'}
                    </button>
                </div>
            </Dialogo>
            <div className={`c5-aviso${aviso.tipo === 'error' ? ' error' : ''}${aviso.visible ? ' visible' : ''}`} role="status">
                {aviso.texto}
            </div>
        </LayoutPresupuesto>
    );
}
