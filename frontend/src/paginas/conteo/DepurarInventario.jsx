import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import Mensajes from '../../componentes/Mensajes.jsx';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Modal, estiloConteo, texto } from './comun.jsx';

/**
 * Depurar inventario por corte y bodega (antes depurar_inventario.html). Solo "admin".
 * Filtros, revisión y detalle van en la URL (?bod=&hasta=&revisar=1&todos=1|grupos=..&ver=..&page=).
 */
const URL_PANTALLA = '/conteo/depurar-inventario/';

function url(params) {
    const p = new URLSearchParams();
    Object.entries(params).forEach(([clave, valor]) => {
        if (Array.isArray(valor)) valor.forEach((v) => p.append(clave, v));
        else if (valor) p.append(clave, valor);
    });
    const consulta = p.toString();
    return consulta ? `${URL_PANTALLA}?${consulta}` : URL_PANTALLA;
}

export default function DepurarInventario() {
    const [params] = useSearchParams();
    const navegar = useNavigate();
    const [datos, setDatos] = useState(null);
    const [mensajes, setMensajes] = useState([]);
    const pendientes = useRef([]);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [marcados, setMarcados] = useState(new Set(params.getAll('grupos')));
    const [todos, setTodos] = useState(params.get('todos') === '1');
    const [confirmacion, setConfirmacion] = useState('');
    const [eliminando, setEliminando] = useState(false);
    const detalle = useRef(null);

    const cadena = params.toString();
    const filtros = { bod: params.get('bod') || '', hasta: params.get('hasta') || '' };

    const cargar = useCallback(async () => {
        try {
            const respuesta = await api(`/api/conteo/depurar-inventario/${cadena ? `?${cadena}` : ''}`);
            setMensajes([...pendientes.current, ...respuesta.mensajes]);
            pendientes.current = [];
            setDatos(respuesta);
        } catch (e) {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else if (e instanceof ErrorApi && e.status === 400) {
                pendientes.current = e.datos.mensajes || [];
                const p = new URLSearchParams(cadena);
                navegar(url({ bod: p.get('bod'), hasta: p.get('hasta') }), { replace: true });
            } else setMensajes([{ nivel: 'error', texto: e.message }]);
        }
    }, [cadena, navegar]);

    useEffect(() => {
        setMarcados(new Set(params.getAll('grupos')));
        setTodos(params.get('todos') === '1');
        setConfirmacion('');
        cargar();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [cargar]);

    // Ir al detalle (#detalle) cuando se abre "Ver filas" o se cambia de página
    useEffect(() => {
        if (datos?.detalle && window.location.hash === '#detalle') detalle.current?.scrollIntoView();
    }, [datos]);

    if (sinPermiso) return <ErrorPermiso />;
    if (!datos) return <Pagina titulo="Depurar inventario" estilos={[estiloConteo]}><Mensajes mensajes={mensajes} soloBasicos /></Pagina>;

    const { total, grupos, bodegas, plan, texto_confirmacion: esperado, max_manual: maxManual } = datos;
    const elegibles = grupos.filter((g) => !g.reciente).map((g) => g.clave);
    const todosMarcados = elegibles.length > 0 && elegibles.every((c) => marcados.has(c));

    const filtrar = (cambios) => navegar(url({ ...filtros, ...cambios }));

    const revisar = (evento) => {
        evento.preventDefault();
        if (marcados.size === 0) {
            alert('Selecciona al menos un corte.');
            return;
        }
        if (todos && todosMarcados) {
            // Todos los de la tabla: se envía un solo campo en vez de uno por corte
            navegar(url({ revisar: '1', todos: '1', ...filtros }));
        } else if (marcados.size > maxManual) {
            alert(`Seleccionaste ${marcados.size} cortes. Para más de ${maxManual} usa la casilla "Seleccionar todos" junto con los filtros de bodega y fecha.`);
        } else {
            navegar(url({ revisar: '1', ...filtros, grupos: grupos.map((g) => g.clave).filter((c) => marcados.has(c)) }));
        }
    };

    const eliminar = async (evento) => {
        evento.preventDefault();
        if (confirmacion.trim().toUpperCase() !== esperado) return;
        setEliminando(true);
        let resultado;
        try {
            resultado = (await api('/api/conteo/depurar-inventario/', {
                metodo: 'POST',
                formulario: {
                    ...filtros, confirmacion, ...(plan.todos ? { todos: '1' } : {}), grupos: plan.claves,
                },
            })).mensajes;
        } catch (e) {
            resultado = e.datos?.mensajes || [{ nivel: 'error', texto: e.message }];
        }
        setEliminando(false);
        // Como antes: se vuelve a la tabla con los mismos filtros
        pendientes.current = resultado;
        const destino = url(filtros);
        if (destino === window.location.pathname + window.location.search) cargar();
        else navegar(destino);
    };

    const enlaceDetalle = (clave, pagina) => `${url({ ...filtros, ver: clave, page: pagina })}#detalle`;
    const det = datos.detalle;

    return (
        <Pagina titulo="Depurar inventario" estilos={[estiloConteo]}>
            <Mensajes mensajes={mensajes} soloBasicos />

            <div className="depurar">
                <h3>Depurar inventario</h3>
                <p className="depurar-rango">Filas de inventario: <strong>{total.filas}</strong></p>
                <p>Los conteos <strong>no se borran</strong>: cada tarea guarda los datos de su producto. El corte más reciente de cada bodega no se puede eliminar porque es el que se usa para asignar productos.</p>

                <form method="get" className="depurar-filtro" onSubmit={(e) => e.preventDefault()}>
                    <label htmlFor="bod">Bodega:</label>
                    <select name="bod" id="bod" value={filtros.bod} onChange={(e) => filtrar({ bod: e.target.value })}>
                        <option value="">Todas</option>
                        {bodegas.map((b) => (
                            <option key={b.bod} value={b.bod}>{b.bod}{b.nombre ? ` - ${b.nombre}` : ''}</option>
                        ))}
                    </select>
                    <label htmlFor="hasta">Cortes hasta:</label>
                    <input type="date" name="hasta" id="hasta" value={filtros.hasta} onChange={(e) => filtrar({ hasta: e.target.value })} />
                    {(filtros.bod || filtros.hasta) && <Link to={URL_PANTALLA}>Quitar filtros</Link>}
                </form>

                {grupos.length > 0 ? (
                    <form method="get" id="form-grupos" onSubmit={revisar}>
                        <div className="table-container depurar-scroll">
                            <table className="depurar-tabla">
                                <thead>
                                    <tr>
                                        <th className="checkbox-cell">
                                            <input type="checkbox" id="select-all-grupos"
                                                title={`Seleccionar todos los cortes de la tabla (${total.grupos_elegibles})`}
                                                checked={todosMarcados}
                                                onChange={(e) => {
                                                    setTodos(e.target.checked);
                                                    setMarcados(e.target.checked ? new Set(elegibles) : new Set());
                                                }} />
                                        </th>
                                        <th>FECHA DE CORTE</th>
                                        <th>BODEGA</th>
                                        <th>FILAS</th>
                                        <th />
                                    </tr>
                                </thead>
                                <tbody>
                                    {grupos.map((g) => (
                                        <tr key={g.clave} className={g.reciente ? 'depurar-bloqueado' : undefined}>
                                            <td className="checkbox-cell">
                                                {g.reciente ? (
                                                    <input type="checkbox" disabled title="Corte más reciente: no se puede eliminar" />
                                                ) : (
                                                    <input type="checkbox" name="grupos" value={g.clave} className="grupo-check"
                                                        checked={marcados.has(g.clave)}
                                                        onChange={(e) => {
                                                            const nuevo = new Set(marcados);
                                                            if (e.target.checked) nuevo.add(g.clave);
                                                            else nuevo.delete(g.clave);
                                                            setMarcados(nuevo);
                                                            setTodos(elegibles.every((c) => nuevo.has(c)));
                                                        }} />
                                                )}
                                            </td>
                                            <td>{g.fecha_corte || 'Sin fecha'}{g.reciente && <> <small>(más reciente)</small></>}</td>
                                            <td>{g.bod}{g.bod_nom ? ` - ${g.bod_nom}` : ''}</td>
                                            <td>{g.filas}</td>
                                            <td><Link to={enlaceDetalle(g.clave)}>Ver filas</Link></td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        <p className="depurar-ayuda">Marca la casilla del encabezado para seleccionar <strong>todos</strong> los cortes de la tabla ({total.grupos_elegibles}). Usa los filtros de bodega y fecha para acotar.</p>
                        <button type="submit" className="button-generic" id="btn-revisar">Revisar qué se eliminará</button>
                    </form>
                ) : (
                    <p>No hay filas de inventario.</p>
                )}

                {plan && (
                    <div className="depurar-plan">
                        <h4>Revisión antes de eliminar</h4>
                        <p>
                            Cortes seleccionados: <strong>{plan.n_grupos}</strong>
                            {plan.todos && ` (todos los de la tabla${filtros.bod ? `, bodega ${filtros.bod}` : ''}${filtros.hasta ? `, hasta ${filtros.hasta}` : ''})`}
                        </p>
                        <ul>
                            <li>Filas que se eliminarán: <strong>{plan.filas}</strong></li>
                        </ul>
                        {plan.filas ? (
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
                            <p>No hay filas en los cortes seleccionados.</p>
                        )}
                    </div>
                )}

                {det && (
                    <div className="depurar-plan" id="detalle" ref={detalle}>
                        <h4>Filas del corte {det.corte || 'sin fecha'} · bodega {det.bod}</h4>
                        <p>{det.total} filas</p>
                        <div className="table-container">
                            <table className="depurar-tabla">
                                <thead>
                                    <tr>
                                        <th>PROVEEDOR</th><th>ITEM</th><th>PRODUCTO</th><th>FECHA VENCE</th>
                                        <th>SALDO</th><th>VALOR UNIT</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {det.filas.length === 0 && <tr><td colSpan={6}>Sin filas.</td></tr>}
                                    {det.filas.map((f, i) => (
                                        <tr key={i}>
                                            <td>{texto(f.marca_nom)}</td><td>{texto(f.sku)}</td><td>{texto(f.sku_nom)}</td><td>{texto(f.lpt)}</td>
                                            <td>{texto(f.inv_saldo)}</td><td>{texto(f.vlr_unit)}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        {det.paginas > 1 && (
                            <div className="depurar-paginas">
                                {det.pagina > 1 && <Link to={enlaceDetalle(det.clave, det.pagina - 1)}>« Anterior</Link>}
                                {' '}Página {det.pagina} de {det.paginas}{' '}
                                {det.pagina < det.paginas && <Link to={enlaceDetalle(det.clave, det.pagina + 1)}>Siguiente »</Link>}
                            </div>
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
