import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ErrorApi, api, descargar } from '../../api.js';
import Mensajes from '../../componentes/Mensajes.jsx';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { ListaUsuarios, Modal, estiloConteo, texto, useOrdenTabla } from './comun.jsx';

/**
 * Panel de asignación (antes asignar_tareas.html + conteoApp.js).
 * Las consultas (historial, diferencias, no verificados) van en la URL, con los mismos
 * parámetros que antes (?filter_users=&usuarios=..&fecha_asignacion=..&tipo_bodega=..),
 * así recargar no repite ninguna acción.
 */
const URL_PANEL = '/conteo/asignar-tareas/';
const CIUDADES_CON_FECHAS = ['Buga', 'Tulua', 'Cartago', 'Cali'];

const COLUMNAS = [
    ['PROVEEDOR', (t) => texto(t.marca_nom)],
    ['ITEM', (t) => texto(t.sku)],
    ['PRODUCTO', (t) => texto(t.sku_nom)],
    ['FECHA VENCE', (t) => texto(t.lpt)],
    ['EXISTENCIA', (t) => texto(t.inventario)],
    ['CONTEO', (t) => texto(t.conteo)],
    ['VALOR_UNIT', (t) => texto(t.vlr_unit)],
    ['DIFERENCIAS', (t) => texto(t.diferencia)],
    ['CONSOLIDADO', (t) => texto(t.consolidado)],
    ['OBSERVACION', (t) => texto(t.observacion)],
    ['VERIFICADO', (t) => (t.verificado ? '1' : '0')],
];

function consulta(params) {
    const p = new URLSearchParams();
    Object.entries(params).forEach(([clave, valor]) => {
        if (Array.isArray(valor)) valor.forEach((v) => p.append(clave, v));
        else if (valor !== undefined && valor !== null) p.append(clave, valor);
    });
    return `${URL_PANEL}?${p.toString()}`;
}

function TablaTareas({ tareas, alCambiarVerificado }) {
    const [ordenadas, ordenarPor] = useOrdenTabla(tareas, (t, c) => COLUMNAS[c][1](t));
    const [enviando, setEnviando] = useState(new Set());

    const alternar = async (tarea) => {
        setEnviando((s) => new Set(s).add(tarea.id));
        try {
            const datos = await api('/conteo/toggle-verificado/', { metodo: 'POST', formulario: { tarea_id: tarea.id } });
            if (datos.status !== 'ok') alert('Error al actualizar el estado');
            else alCambiarVerificado(tarea.id, datos.verificado);   // estado real según el servidor
        } catch (e) {
            alert(e instanceof ErrorApi && e.status !== 404 ? 'Error en la petición' : 'Error al actualizar el estado');
        } finally {
            setEnviando((s) => {
                const nuevo = new Set(s);
                nuevo.delete(tarea.id);
                return nuevo;
            });
        }
    };

    return (
        <div className="table-container">
            <table id="table-tareas">
                <thead>
                    <tr>
                        {COLUMNAS.map(([nombre], i) => <th key={nombre} onClick={() => ordenarPor(i)}>{nombre}</th>)}
                    </tr>
                </thead>
                <tbody>
                    {ordenadas.map((t) => (
                        <tr key={t.id}>
                            {COLUMNAS.slice(0, 10).map(([nombre, valor]) => <td key={nombre}>{valor(t)}</td>)}
                            <td className="checkbox-cell">
                                <input
                                    type="checkbox"
                                    className="verificado-check"
                                    data-id={t.id}
                                    checked={t.verificado}
                                    disabled={enviando.has(t.id)}
                                    onChange={() => alternar(t)}
                                />
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function ResumenBodega({ titulo, tipo, nombre, resumen, fechaAsignar, irA }) {
    return (
        <div style={{ flex: 1, minWidth: 300 }}>
            <h3>{titulo}</h3>
            <p>Total productos disponibles: {resumen.total_disponibles} ----- Fecha de venta: {fechaAsignar}</p>
            <ul>
                {resumen.usuarios.length === 0 && <li>Sin usuarios con tareas asignadas en {titulo}.</li>}
                {resumen.usuarios.map((u) => (
                    <li key={u.id}>
                        {u.nombre} {u.apellido}: {u.total_tareas}{' '}
                        <button type="button" className="button-view-task"
                            onClick={() => irA({ usuario_id: u.id, tipo_bodega: tipo, view_user_tasks: '' })}>
                            Diferencias
                        </button>
                    </li>
                ))}
            </ul>
            <p>Total tareas asignadas hoy: {resumen.total_tareas}</p>
            <div>
                <button type="button" className="button-view-task" title={`ver todas las tareas de ${nombre}`}
                    onClick={() => irA({ tipo_bodega: tipo, view_all_tasks: '' })}>
                    ver todo {nombre === 'almacén' ? 'almacen' : nombre}
                </button>{' '}
                <button type="button" className="button-view-task" title={`ver diferencias de ${nombre}`}
                    onClick={() => irA({ tipo_bodega: tipo, view_all_user_tasks: '' })}>
                    ver todas las diferencias {nombre === 'almacén' ? 'almacen' : nombre}
                </button>
            </div>
        </div>
    );
}

export default function AsignarTareas() {
    const [params] = useSearchParams();
    const navegar = useNavigate();
    const [datos, setDatos] = useState(null);
    const [mensajes, setMensajes] = useState([]);
    const [sinPermiso, setSinPermiso] = useState(false);
    const pendientes = useRef([]);   // mensajes de una acción, para mostrarlos tras recargar

    // Formulario de asignación
    const [asignarA, setAsignarA] = useState(new Set());
    const [fechasVenta, setFechasVenta] = useState(['']);
    const [procesando, setProcesando] = useState(false);
    const [confirmarEliminar, setConfirmarEliminar] = useState(false);
    // Formulario de historial
    const [historialDe, setHistorialDe] = useState(new Set());
    const [fechaHistorial, setFechaHistorial] = useState(params.get('fecha_asignacion') || '');
    const [tipoHistorial, setTipoHistorial] = useState(params.get('tipo_bodega') === '0105' ? '0105' : '0101');
    const [alerta, setAlerta] = useState('');

    const cadena = params.toString();
    const cargar = useCallback(async () => {
        try {
            const respuesta = await api(`/api/conteo/asignar/${cadena ? `?${cadena}` : ''}`);
            setMensajes([...pendientes.current, ...respuesta.mensajes]);
            pendientes.current = [];
            setDatos(respuesta);
        } catch (e) {
            if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
            else if (e instanceof ErrorApi && e.status === 400) {
                // Faltan datos de la consulta: vuelve al panel con el mensaje (como antes)
                pendientes.current = e.datos.mensajes || [];
                navegar(URL_PANEL, { replace: true });
            } else setMensajes([{ nivel: 'error', texto: e.message }]);
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [cadena]);

    async function cargarSinConsulta() {
        const respuesta = await api('/api/conteo/asignar/');
        setMensajes([...pendientes.current, ...respuesta.mensajes]);
        pendientes.current = [];
        setDatos(respuesta);
    }

    useEffect(() => { cargar(); }, [cargar]);

    if (sinPermiso) return <ErrorPermiso />;
    if (!datos) return <Pagina titulo="Tareas" estilos={[estiloConteo]}><Mensajes mensajes={mensajes} /></Pagina>;

    const irA = (consultaNueva) => navegar(consulta(consultaNueva));

    const accion = async (nombre, extra = {}) => {
        setProcesando(true);
        try {
            const respuesta = await api('/api/conteo/asignar/accion/', { metodo: 'POST', formulario: { accion: nombre, ...extra } });
            pendientes.current = respuesta.mensajes;
        } catch (e) {
            pendientes.current = [{ nivel: 'error', texto: e.message }];
        }
        setProcesando(false);
        setConfirmarEliminar(false);
        setAsignarA(new Set());
        setFechasVenta(['']);
        // Como antes (redirect al panel): se vuelve al panel sin consulta
        if (cadena) navegar(URL_PANEL);
        else await cargarSinConsulta();
    };

    const asignar = (evento) => {
        evento.preventDefault();
        accion('asignar', { usuarios: [...asignarA], fechas_venta: fechasVenta });
    };

    const filtrarHistorial = (todos) => {
        if (!todos && historialDe.size === 0) {
            setAlerta('Por favor, selecciona al menos un usuario.');
            return;
        }
        if (!fechaHistorial) {
            setAlerta('Por favor, selecciona una fecha.');
            return;
        }
        const tipo = datos.ciudad === 'Tulua' ? { tipo_bodega: tipoHistorial } : {};
        irA({
            ...(todos ? {} : { usuarios: [...historialDe] }),
            fecha_asignacion: fechaHistorial,
            ...tipo,
            [todos ? 'filter_all_users' : 'filter_users']: '',
        });
    };

    const exportar = async (soloDiferencias) => {
        try {
            const respuesta = await descargar('/api/conteo/asignar/exportar/', {
                formulario: { tipo_bodega: datos.tipo_bodega_actual, solo_diferencias: soloDiferencias ? '1' : '0' },
            }, soloDiferencias ? 'diferencias.xlsx' : 'tareas.xlsx');
            if (respuesta) setMensajes(respuesta.mensajes || []);
        } catch (e) {
            setMensajes([{ nivel: 'error', texto: e.message }]);
        }
    };

    const cambiarVerificado = (id, verificado) => setDatos((d) => ({
        ...d, tareas: d.tareas.map((t) => (t.id === id ? { ...t, verificado } : t)),
    }));

    const { ciudad } = datos;

    return (
        <Pagina titulo="Tareas" estilos={[estiloConteo]}>
            <Mensajes mensajes={mensajes} />

            <div className="container">
                <form method="post" id="assign_delete_activate_form" onSubmit={asignar}>
                    <div className="dropdown">
                        <h4 style={{ maxWidth: 350 }}>Asignar o eliminar productos</h4>
                        {ciudad === 'Tulua' && (
                            <Link to="/conteo/asignar-bodega-usuarios/" className="button-generic"
                                style={{ display: 'inline-block', textDecoration: 'none', marginBottom: 8 }}>
                                Asignar usuarios a Almacén/Bodega
                            </Link>
                        )}
                        <ListaUsuarios idBusqueda="searchInput" idLista="checkboxList" idTodos="selectAll" clase="user-checkbox"
                            usuarios={datos.usuarios} seleccion={asignarA} alCambiar={setAsignarA} />
                        {CIUDADES_CON_FECHAS.includes(ciudad) && (
                            <>
                                <br />
                                <br />
                                <p> Utiliza el siguiente campo de fecha para seleccionar el día de la venta a cargar, si requiere más de una fecha selecciona el botón &apos;Agregar fecha&apos;. </p>
                                <div id="fechas-container" style={{ marginTop: 10 }}>
                                    {fechasVenta.map((fecha, i) => (
                                        <div className="fecha-item" style={{ marginBottom: 8 }} key={i}>
                                            <label style={{ fontWeight: 'bold' }}>Fecha de venta {i + 1}:</label>
                                            <input type="date" name="fechas_venta" className="form-control" value={fecha}
                                                onChange={(e) => setFechasVenta((f) => f.map((v, j) => (j === i ? e.target.value : v)))} />
                                        </div>
                                    ))}
                                </div>
                                <button type="button" id="agregar-fecha" className="button-generic" style={{ marginTop: 5 }}
                                    onClick={() => setFechasVenta((f) => [...f, ''])}>+ Agregar fecha</button>
                                <button type="button" id="quitar-fecha" className="button-generic" style={{ marginTop: 5 }}
                                    onClick={() => setFechasVenta((f) => (f.length > 1 ? f.slice(0, -1) : f))}>− Quitar fecha</button>
                            </>
                        )}
                        <br />
                        <button type="submit" name="assign_task" id="assignButton" className="button-asignar"
                            style={procesando ? { display: 'none' } : undefined}>Asignar Tareas</button>
                        <button type="button" name="delete_task" id="openConfirmModal" className="button-delete"
                            onClick={() => setConfirmarEliminar(true)}>Eliminar productos asignados</button>
                    </div>
                </form>

                <form method="get" id="filter_users_form" onSubmit={(e) => e.preventDefault()}>
                    <div className="dropdown">
                        <h3 style={{ maxWidth: 350 }}>Historial</h3>
                        <p style={{ maxWidth: 350, fontSize: 15 }}>Seleccione usuarios para buscar el historico de tareas asignadas</p>
                        <ListaUsuarios idBusqueda="searchInput_homework" idLista="checkboxList_homework" idTodos="selectAllHomework"
                            clase="user-checkbox-homework" usuarios={datos.usuarios} seleccion={historialDe} alCambiar={setHistorialDe} />
                        <label htmlFor="fecha_asignacion">Selecciona una fecha:</label>
                        <input type="date" id="fecha_asignacion" name="fecha_asignacion" value={fechaHistorial}
                            onChange={(e) => setFechaHistorial(e.target.value)} />
                        {ciudad === 'Tulua' && (
                            <>
                                <label htmlFor="tipo_bodega_historial">Tipo de conteo:</label>
                                <select id="tipo_bodega_historial" name="tipo_bodega" value={tipoHistorial}
                                    onChange={(e) => setTipoHistorial(e.target.value)}>
                                    <option value="0101">Almacén</option>
                                    <option value="0105">Bodega 0105</option>
                                </select>
                            </>
                        )}
                        <button type="button" name="filter_users" className="button-generic" onClick={() => filtrarHistorial(false)}>
                            Filtrar productos por usuario
                        </button>
                        <button type="button" name="filter_all_users" className="button-generic" onClick={() => filtrarHistorial(true)}>
                            Filtrar productos de todos los usuarios
                        </button>
                    </div>
                </form>

                <Modal id="customAlert" abierto={Boolean(alerta)} alCerrar={() => setAlerta('')}>
                    <p id="alertMessage">{alerta}</p>
                    <button type="button" className="buttonModal" id="closeAlert" onClick={() => setAlerta('')}>Aceptar</button>
                </Modal>

                <Modal id="confirmModal" abierto={confirmarEliminar} alCerrar={() => setConfirmarEliminar(false)}>
                    <p>¿Estás seguro de que deseas eliminar los productos asignados? Esta acción no se puede deshacer</p>
                    <button type="button" className="buttonModal" id="confirmDelete" disabled={procesando}
                        onClick={() => accion('eliminar')}>Sí</button>
                    <button type="button" className="buttonModalClose" id="cancelDelete" onClick={() => setConfirmarEliminar(false)}>No</button>
                </Modal>

                <Modal id="processingModal" abierto={procesando && !confirmarEliminar}>
                    <p>Procesando...</p>
                </Modal>
            </div>

            <div style={{ display: 'flex', gap: 30, flexWrap: 'wrap' }}>
                <ResumenBodega titulo="Almacén" tipo="0101" nombre="almacén" resumen={datos.almacen}
                    fechaAsignar={datos.fecha_asignar} irA={irA} />
                {ciudad === 'Tulua' && (
                    <ResumenBodega titulo="Bodega 0105" tipo="0105" nombre="bodega" resumen={datos.bodega}
                        fechaAsignar={datos.fecha_asignar} irA={irA} />
                )}
            </div>

            {datos.tareas && datos.tareas.length > 0 ? (
                <>
                    {datos.cant_tareas_por_usuario.length > 0 && (
                        <>
                            <h4>Tareas asignadas al usuario filtrado</h4>
                            <ul>
                                {datos.cant_tareas_por_usuario.map((u) => (
                                    <li key={u.username}>{u.nombre} {u.apellido}: {u.total_tareas} tareas</li>
                                ))}
                            </ul>
                        </>
                    )}
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                        <div>
                            {datos.mostrar_exportar_todo && (
                                <button type="button" name="export_excel" className="button-generic" onClick={() => exportar(false)}>
                                    Exportar todo
                                </button>
                            )}{' '}
                            <button type="button" name="export_excel_diferencias" className="button-generic" onClick={() => exportar(true)}>
                                Exportar diferencias
                            </button>
                        </div>
                        <div>
                            <button type="button" name="ver_no_verificados" className="button-generic"
                                onClick={() => irA({ tipo_bodega: datos.tipo_bodega_actual, ver_no_verificados: '' })}>
                                Ver productos no verificados
                            </button>
                        </div>
                    </div>
                    <TablaTareas key={cadena} tareas={datos.tareas} alCambiarVerificado={cambiarVerificado} />
                </>
            ) : (
                <h4>No hay diferencias</h4>
            )}
        </Pagina>
    );
}
