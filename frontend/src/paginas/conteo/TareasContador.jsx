import { useEffect, useRef, useState } from 'react';
import { ErrorApi, api } from '../../api.js';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';
import { Modal, estiloConteo, texto, useOrdenTabla } from './comun.jsx';

/**
 * Tareas del contador (antes tareas_contador.html + _tareas_rows.html + conteoApp.js).
 * Lo escrito y no guardado se conserva en sessionStorage (si se recarga la página) y
 * se avisa antes de salir con cambios pendientes.
 */
const leerBorrador = (nombre) => {
    try { return sessionStorage.getItem(nombre); } catch { return null; }
};
const guardarBorrador = (nombre, valor) => {
    try { sessionStorage.setItem(nombre, valor); } catch { /* almacenamiento no disponible */ }
};
const borrarBorrador = (nombre) => {
    try { sessionStorage.removeItem(nombre); } catch { /* ignorar */ }
};

function valoresDelServidor(tareas) {
    const valores = {};
    tareas.forEach((t) => {
        valores[`conteo_${t.id}`] = texto(t.conteo);
        valores[`observacion_${t.id}`] = texto(t.observacion);
    });
    return valores;
}

export default function TareasContador() {
    const [tareas, setTareas] = useState(null);
    const [habiaTareas, setHabiaTareas] = useState(false);
    const [valores, setValores] = useState({});
    const [sucio, setSucio] = useState(false);
    const [enviando, setEnviando] = useState(false);
    const [sinPermiso, setSinPermiso] = useState(false);
    const formulario = useRef(null);

    useEffect(() => {
        api('/api/conteo/tareas/')
            .then((datos) => {
                // Restaurar borradores distintos a lo que dice el servidor
                const iniciales = valoresDelServidor(datos.tareas);
                let hayBorradores = false;
                Object.keys(iniciales).forEach((nombre) => {
                    const guardado = leerBorrador(nombre);
                    if (guardado !== null && guardado !== iniciales[nombre]) {
                        iniciales[nombre] = guardado;
                        hayBorradores = true;
                    }
                });
                setValores(iniciales);
                setSucio(hayBorradores);
                setTareas(datos.tareas);
                setHabiaTareas(datos.tareas.length > 0);
            })
            .catch((e) => {
                if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
                else alert(e.message);
            });
    }, []);

    // Advertir antes de salir si hay cambios no guardados
    useEffect(() => {
        if (!sucio) return undefined;
        const avisar = (e) => {
            e.preventDefault();
            e.returnValue = '';
        };
        window.addEventListener('beforeunload', avisar);
        return () => window.removeEventListener('beforeunload', avisar);
    }, [sucio]);

    const valorCelda = (t, columna) => [
        texto(t.marca_nom), texto(t.sku), texto(t.sku_nom), texto(t.lpt),
        valores[`conteo_${t.id}`] ?? '', valores[`observacion_${t.id}`] ?? '',
    ][columna];
    const [ordenadas, ordenarPor] = useOrdenTabla(tareas || [], valorCelda);

    if (sinPermiso) return <ErrorPermiso />;

    const cambiar = (nombre, valor) => {
        setValores((v) => ({ ...v, [nombre]: valor }));
        guardarBorrador(nombre, valor);
        setSucio(true);
    };

    const actualizar = async () => {
        if (enviando) return;   // evita doble envío
        const datos = { update_tarea: '1', ...valores };
        setEnviando(true);
        try {
            const respuesta = await api('/api/conteo/tareas/', { metodo: 'POST', formulario: datos });
            if (respuesta.status !== 'ok') throw new Error(respuesta.msg || 'Error al actualizar');
            Object.keys(valores).forEach(borrarBorrador);   // lo guardado ya está en el servidor
            setValores(valoresDelServidor(respuesta.tareas));
            setTareas(respuesta.tareas);
            setSucio(false);
        } catch (err) {
            console.error(err);
            alert(err.message || 'Hubo un problema, revisa la consola.');
        } finally {
            setEnviando(false);
        }
    };

    if (tareas === null) return <Pagina titulo="Tareas" estilos={[estiloConteo]}><h2>Mis Tareas</h2></Pagina>;

    const columnas = ['PROVEEDOR', 'ITEM', 'PRODUCTO', 'FECHA VENCE', 'CONTEO', 'OBSERVACION'];

    return (
        <Pagina titulo="Tareas" estilos={[estiloConteo]}>
            <h2>Mis Tareas</h2>
            {habiaTareas ? (
                <>
                    <button type="button" name="update_tarea" id="update-tarea" className="button-generic"
                        disabled={enviando} onClick={actualizar}>
                        Actualizar conteo
                    </button>
                    <form
                        method="post"
                        id="form-tareas"
                        autoComplete="off"
                        ref={formulario}
                        onSubmit={(e) => {
                            // Enter en un campo de conteo: igual que el botón
                            e.preventDefault();
                            actualizar();
                        }}
                    >
                        <div className="table-container">
                            <table id="table-contador">
                                <thead>
                                    <tr>
                                        {columnas.map((nombre, i) => <th key={nombre} onClick={() => ordenarPor(i)}>{nombre}</th>)}
                                    </tr>
                                </thead>
                                <tbody id="tareas-body">
                                    {ordenadas.map((t) => (
                                        <tr key={t.id}>
                                            <td>{texto(t.marca_nom)}</td>
                                            <td>{texto(t.sku)}</td>
                                            <td>{texto(t.sku_nom)}</td>
                                            <td>{texto(t.lpt)}</td>
                                            <td>
                                                <input
                                                    className="input-conteo"
                                                    type="text"
                                                    inputMode="numeric"
                                                    pattern="[0-9]*"
                                                    name={`conteo_${t.id}`}
                                                    min="0"
                                                    value={valores[`conteo_${t.id}`] ?? ''}
                                                    onChange={(e) => cambiar(`conteo_${t.id}`, e.target.value.replace(/[^0-9]/g, ''))}
                                                />
                                            </td>
                                            <td>
                                                <textarea
                                                    className="input-observacion"
                                                    name={`observacion_${t.id}`}
                                                    value={valores[`observacion_${t.id}`] ?? ''}
                                                    onChange={(e) => cambiar(`observacion_${t.id}`, e.target.value)}
                                                />
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>

                            <Modal id="processingModal" abierto={enviando}>
                                <p>Procesando...</p>
                            </Modal>
                        </div>
                    </form>
                </>
            ) : (
                <p>No hay tareas asignadas para hoy</p>
            )}
        </Pagina>
    );
}
