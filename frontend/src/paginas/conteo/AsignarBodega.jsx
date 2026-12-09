import { useEffect, useRef, useState } from 'react';
import { ErrorApi, api } from '../../api.js';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';

/** Asignar usuarios a Almacén / Bodega 0105 arrastrándolos (antes asignar_bodega_usuarios.html). */
const ESTILOS = `
.dnd-item { background: #f0f0f0; border: 1px solid #ccc; border-radius: 4px; padding: 8px; margin: 4px 0; cursor: grab; }
.dnd-item.dragging { opacity: 0.4; }
.dnd-column.drag-over { background: #e8f4ff; }
`;

const COLUMNAS = [
    { bodega: '0101', titulo: 'Almacén', clave: 'almacen', id: 'lista-almacen' },
    { bodega: '0105', titulo: 'Bodega 0105', clave: 'bodega', id: 'lista-bodega' },
];

export default function AsignarBodega() {
    const [datos, setDatos] = useState(null);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [error, setError] = useState('');
    const [sobre, setSobre] = useState(null);       // columna bajo el cursor
    const arrastrado = useRef(null);                // { usuario, origen }
    const [arrastrandoId, setArrastrandoId] = useState(null);

    useEffect(() => {
        api('/api/conteo/bodega-usuarios/')
            .then(setDatos)
            .catch((e) => {
                if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
                else setError(e.message);
            });
    }, []);

    if (sinPermiso) return <ErrorPermiso />;

    const mover = (usuario, desde, hacia) => setDatos((d) => ({
        ...d,
        [desde]: d[desde].filter((u) => u.id !== usuario.id),
        [hacia]: [...d[hacia], usuario],
    }));

    const soltar = async (columna) => {
        setSobre(null);
        const item = arrastrado.current;
        if (!item || item.origen === columna.clave) return;   // misma columna: nada que guardar
        mover(item.usuario, item.origen, columna.clave);
        try {
            const respuesta = await api('/api/conteo/bodega-usuarios/', {
                metodo: 'POST',
                formulario: { mover_usuarios: '1', destino: columna.bodega, usuarios: item.usuario.id },
            });
            if (respuesta.status !== 'ok') throw new Error(respuesta.msg || 'Error');
            setError('');
        } catch {
            // Si no se guardó, el usuario vuelve a su columna para no mostrar algo falso
            mover(item.usuario, columna.clave, item.origen);
            setError('No se pudo guardar el cambio. Recarga la página e inténtalo de nuevo.');
        }
    };

    return (
        <Pagina titulo="Asignar Bodega a Usuarios">
            <style>{ESTILOS}</style>
            <div className="container">
                <h3>Asignación de usuarios a Almacén / Bodega ({datos ? datos.ciudad : ''})</h3>
                <p>Arrastra los usuarios entre columnas para asignarlos.</p>
                <div id="dnd-error" className="alert alert-danger" role="alert" style={{ display: error ? 'block' : 'none' }}>
                    {error}
                </div>

                <div className="dnd-container" style={{ display: 'flex', gap: 20 }}>
                    {COLUMNAS.map((columna) => (
                        <div
                            key={columna.bodega}
                            className={`dnd-column${sobre === columna.clave ? ' drag-over' : ''}`}
                            data-bodega={columna.bodega}
                            style={{ flex: 1, border: '2px dashed #aaa', minHeight: 300, padding: 10 }}
                            onDragOver={(e) => {
                                e.preventDefault();
                                setSobre(columna.clave);
                            }}
                            onDragLeave={() => setSobre(null)}
                            onDrop={(e) => {
                                e.preventDefault();
                                soltar(columna);
                            }}
                        >
                            <h4>{columna.titulo}</h4>
                            <div id={columna.id}>
                                {datos && datos[columna.clave].map((u) => (
                                    <div
                                        key={u.id}
                                        className={`dnd-item${arrastrandoId === u.id ? ' dragging' : ''}`}
                                        draggable="true"
                                        data-userid={u.id}
                                        onDragStart={() => {
                                            arrastrado.current = { usuario: u, origen: columna.clave };
                                            setArrastrandoId(u.id);
                                        }}
                                        onDragEnd={() => {
                                            setArrastrandoId(null);
                                            setTimeout(() => { arrastrado.current = null; }, 0);
                                        }}
                                    >
                                        {u.nombre} {u.apellido}
                                    </div>
                                ))}
                            </div>
                        </div>
                    ))}
                </div>
            </div>
        </Pagina>
    );
}
