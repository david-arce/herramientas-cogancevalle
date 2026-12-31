import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import Mensajes from '../../componentes/Mensajes.jsx';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Modal, estiloConteo } from './comun.jsx';

/**
 * Depurar conteos antiguos por mes (antes depurar_conteos.html). Solo el usuario "admin".
 * La revisión va en la URL (?revisar=1&meses=AAAA-MM), como antes.
 */
const URL_PANTALLA = '/conteo/depurar-conteos/';

export default function DepurarConteos() {
    const [params] = useSearchParams();
    const navegar = useNavigate();
    const [datos, setDatos] = useState(null);
    const [mensajes, setMensajes] = useState([]);
    const [pendientes, setPendientes] = useState([]);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [marcados, setMarcados] = useState(new Set(params.getAll('meses')));
    const [confirmacion, setConfirmacion] = useState('');
    const [eliminando, setEliminando] = useState(false);

    const cadena = params.toString();
    const cargar = useCallback(async (previos = []) => {
        try {
            const respuesta = await api(`/api/conteo/depurar-conteos/${cadena ? `?${cadena}` : ''}`);
            setMensajes([...previos, ...respuesta.mensajes]);
            setDatos(respuesta);
        } catch (e) {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else if (e instanceof ErrorApi && e.status === 400) {
                setPendientes(e.datos.mensajes || []);
                navegar(URL_PANTALLA, { replace: true });
            } else setMensajes([{ nivel: 'error', texto: e.message }]);
        }
    }, [cadena, navegar]);

    useEffect(() => {
        setMarcados(new Set(params.getAll('meses')));
        setConfirmacion('');
        cargar(pendientes);
        setPendientes([]);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [cargar]);

    if (sinPermiso) return <ErrorPermiso />;
    if (!datos) return <Pagina titulo="Depurar conteos" estilos={[estiloConteo]}><Mensajes mensajes={mensajes} soloBasicos /></Pagina>;

    const { rango, meses, plan, texto_confirmacion: esperado } = datos;
    const elegibles = meses.filter((m) => !m.bloqueado).map((m) => m.clave);
    const todos = elegibles.length > 0 && elegibles.every((c) => marcados.has(c));

    const revisar = (evento) => {
        evento.preventDefault();
        if (marcados.size === 0) {
            alert('Selecciona al menos un mes.');
            return;
        }
        const p = new URLSearchParams({ revisar: '1' });
        meses.forEach((m) => { if (marcados.has(m.clave)) p.append('meses', m.clave); });
        navegar(`${URL_PANTALLA}?${p.toString()}`);
    };

    const eliminar = async (evento) => {
        evento.preventDefault();
        if (confirmacion.trim().toUpperCase() !== esperado) return;
        setEliminando(true);
        let resultado;
        try {
            resultado = (await api('/api/conteo/depurar-conteos/', {
                metodo: 'POST', formulario: { meses: plan.claves, confirmacion },
            })).mensajes;
        } catch (e) {
            resultado = e.datos?.mensajes || [{ nivel: 'error', texto: e.message }];
        }
        setEliminando(false);
        if (resultado.some((m) => m.nivel === 'success')) {
            setPendientes(resultado);
            navegar(URL_PANTALLA);
        } else {
            setMensajes(resultado);
        }
    };

    return (
        <Pagina titulo="Depurar conteos" estilos={[estiloConteo]}>
            <Mensajes mensajes={mensajes} soloBasicos />

            <div className="depurar">
                <h3>Depurar conteos antiguos</h3>

                {rango.total ? (
                    <p className="depurar-rango">
                        Hay conteos desde el <strong>{rango.desde}</strong> hasta el <strong>{rango.hasta}</strong> ({rango.total} tareas en total).
                    </p>
                ) : (
                    <p className="depurar-rango">No hay conteos registrados.</p>
                )}

                {meses.length > 0 && (
                    <form method="get" id="form-meses" onSubmit={revisar}>
                        <div className="table-container">
                            <table className="depurar-tabla">
                                <thead>
                                    <tr>
                                        <th className="checkbox-cell">
                                            <input type="checkbox" id="select-all-meses" title="Seleccionar todos" checked={todos}
                                                onChange={(e) => setMarcados(e.target.checked ? new Set(elegibles) : new Set())} />
                                        </th>
                                        <th>MES</th>
                                        <th>PRIMER CONTEO</th>
                                        <th>ÚLTIMO CONTEO</th>
                                        <th>TAREAS</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {meses.map((mes) => (
                                        <tr key={mes.clave} className={mes.bloqueado ? 'depurar-bloqueado' : undefined}>
                                            <td className="checkbox-cell">
                                                {mes.bloqueado ? (
                                                    <input type="checkbox" disabled title="El mes en curso no se puede eliminar" />
                                                ) : (
                                                    <input type="checkbox" name="meses" value={mes.clave} className="mes-check"
                                                        checked={marcados.has(mes.clave)}
                                                        onChange={(e) => {
                                                            const nuevo = new Set(marcados);
                                                            if (e.target.checked) nuevo.add(mes.clave);
                                                            else nuevo.delete(mes.clave);
                                                            setMarcados(nuevo);
                                                        }} />
                                                )}
                                            </td>
                                            <td>{mes.nombre}{mes.bloqueado && <> <small>(mes en curso)</small></>}</td>
                                            <td>{mes.desde}</td>
                                            <td>{mes.hasta}</td>
                                            <td>{mes.tareas}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        <button type="submit" className="button-generic" id="btn-revisar">Revisar qué se eliminará</button>
                    </form>
                )}

                {plan && (
                    <div className="depurar-plan">
                        <h4>Revisión antes de eliminar</h4>
                        <p>El inventario no se modifica.</p>
                        <p>Meses seleccionados: <strong>{plan.nombres.join(', ')}</strong></p>
                        <ul>
                            <li>Tareas (conteos) que se eliminarán: <strong>{plan.tareas}</strong></li>
                        </ul>
                        {plan.tareas ? (
                            <form method="post" id="form-eliminar" onSubmit={eliminar}>
                                <p className="depurar-aviso">Esta acción no se puede deshacer. Para continuar escribe <strong>{esperado}</strong>:</p>
                                <input type="text" name="confirmacion" id="confirmacion" autoComplete="off"
                                    className="search-box depurar-confirmacion" placeholder={esperado}
                                    value={confirmacion} onChange={(e) => setConfirmacion(e.target.value)} />
                                <button type="submit" className="button-delete" id="btn-eliminar"
                                    disabled={eliminando || confirmacion.trim().toUpperCase() !== esperado}>
                                    Eliminar definitivamente
                                </button>
                            </form>
                        ) : (
                            <p>No hay tareas en los meses seleccionados.</p>
                        )}
                    </div>
                )}
            </div>

            <Modal id="processingModal" abierto={eliminando}>
                <p>Eliminando... no cierres esta página.</p>
            </Modal>
        </Pagina>
    );
}
