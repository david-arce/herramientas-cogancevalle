import { useEffect, useState } from 'react';
import { ErrorApi, api } from '../../api.js';
import LayoutPresupuesto from '../../componentes/LayoutPresupuesto.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Icono, cssPresupuesto, fechaCorta } from './comun.jsx';

/** Ajustes → Plazos de edición (antes ajustes/plazos_edicion.html). Solo el aprobador. */
const URL_API = '/api/presupuesto/ajustes/plazos-edicion/';

function Estado({ fila }) {
    if (fila.abierto) {
        const detalle = fila.dias === 0 ? ' · último día' : ` · ${fila.dias} día${fila.dias === 1 ? '' : 's'}`;
        return <span className="pl-estado pl-abierto"><Icono nombre="lock_open" /> Abierto{detalle}</span>;
    }
    return <span className="pl-estado pl-cerrado"><Icono nombre="lock" /> Cerrado desde {fechaCorta(fila.efectiva)}</span>;
}

export default function PlazosEdicion() {
    const [datos, setDatos] = useState(null);
    const [fechas, setFechas] = useState({});
    const [fechaTodas, setFechaTodas] = useState('');
    const [guardado, setGuardado] = useState(false);
    const [errores, setErrores] = useState([]);
    const [error, setError] = useState('');
    const [sinPermiso, setSinPermiso] = useState(false);
    const [guardando, setGuardando] = useState(false);

    const mostrar = (respuesta) => {
        setDatos(respuesta);
        setFechas(Object.fromEntries(respuesta.filas.map((f) => [f.area, f.configurada || ''])));
    };

    useEffect(() => {
        api(URL_API).then(mostrar).catch((e) => {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else setError(e.message);
        });
    }, []);

    if (sinPermiso) return <ErrorPermiso />;

    const guardar = async (evento) => {
        evento.preventDefault();
        setGuardando(true);
        setGuardado(false);
        setErrores([]);
        try {
            const formulario = Object.fromEntries(datos.filas.map((f) => [`fecha_${f.area}`, fechas[f.area] || '']));
            mostrar(await api(URL_API, { metodo: 'POST', formulario }));
            setGuardado(true);
        } catch (e) {
            setErrores(e.datos?.errores || [e.message]);
        } finally {
            setGuardando(false);
        }
    };

    const ponerTodas = (valor) => setFechas(Object.fromEntries(datos.filas.map((f) => [f.area, valor])));

    return (
        <LayoutPresupuesto titulo="Plazos de edición" estilos={[cssPresupuesto('plazos_edicion.css')]}>
            <div className="pl-wrap">
                <h1 className="pl-title"><Icono nombre="event" /> Plazos de edición</h1>
                <p className="pl-sub">
                    Último día en que cada área puede editar y subir su presupuesto. Después de esa fecha el área ya no
                    puede entrar a su pantalla de edición. <b>El aprobador no tiene fecha límite.</b><br />
                    Si dejas un área sin fecha se usa la automática del año en curso.
                </p>

                {guardado && <div className="pl-aviso pl-ok" role="status">Plazos guardados ✅</div>}
                {errores.length > 0 && (
                    <div className="pl-aviso pl-error" role="alert">No se guardó nada: {errores.join(' · ')}</div>
                )}
                {error && <div className="pl-aviso pl-error" role="alert">{error}</div>}

                {datos && (
                    <form method="post" id="formPlazos" onSubmit={guardar}>
                        <div className="pl-card pl-todas">
                            <div>
                                <label htmlFor="fechaTodas">Misma fecha para todas las áreas</label>
                                <input type="date" id="fechaTodas" className="pl-input" value={fechaTodas}
                                    onChange={(e) => setFechaTodas(e.target.value)} />
                            </div>
                            <button type="button" className="pl-btn" id="aplicarTodas" onClick={() => {
                                if (!fechaTodas) {
                                    document.getElementById('fechaTodas').focus();
                                    return;
                                }
                                ponerTodas(fechaTodas);
                            }}>
                                <Icono nombre="done_all" /> Aplicar a todas
                            </button>
                            <button type="button" className="pl-btn" id="automaticaTodas" onClick={() => ponerTodas('')}>
                                <Icono nombre="restart_alt" /> Todas en automático
                            </button>
                        </div>

                        <div className="pl-card">
                            <table className="pl-table">
                                <thead>
                                    <tr>
                                        <th>Área</th><th>Fecha límite</th><th>Estado hoy ({fechaCorta(datos.hoy)})</th><th>Origen</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {datos.filas.map((f) => (
                                        <tr key={f.area}>
                                            <td><label htmlFor={`fecha_${f.area}`}>{f.label}</label></td>
                                            <td>
                                                <input type="date" className="pl-input fecha-area" id={`fecha_${f.area}`}
                                                    name={`fecha_${f.area}`} value={fechas[f.area] || ''}
                                                    onChange={(e) => setFechas((v) => ({ ...v, [f.area]: e.target.value }))} />
                                                <button type="button" className="pl-quitar" title="Usar la fecha automática"
                                                    aria-label={`Usar la fecha automática para ${f.label}`}
                                                    onClick={() => setFechas((v) => ({ ...v, [f.area]: '' }))}>
                                                    <Icono nombre="backspace" />
                                                </button>
                                                <div className="pl-auto">Automática: {fechaCorta(f.automatica)}</div>
                                            </td>
                                            <td><Estado fila={f} /></td>
                                            <td className="pl-origen">{f.configurada ? 'Configurada' : 'Automática'}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                            <div className="pl-acciones">
                                <button type="submit" className="pl-btn pl-btn-primary" disabled={guardando}>
                                    <Icono nombre="save" /> Guardar plazos
                                </button>
                            </div>
                        </div>
                    </form>
                )}
            </div>
        </LayoutPresupuesto>
    );
}
