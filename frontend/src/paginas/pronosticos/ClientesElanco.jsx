import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import Mensajes from '../../componentes/Mensajes.jsx';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';

/** Clientes Elanco sin codificar (antes clientes_elanco.html). Solo superusuarios y EVO. */
export default function ClientesElanco() {
    const [datos, setDatos] = useState(null);
    const [mensajes, setMensajes] = useState([]);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [busqueda, setBusqueda] = useState('');
    const [enviando, setEnviando] = useState(false);
    const archivo = useRef(null);

    const manejarError = (e) => {
        if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
        else setMensajes([{ nivel: 'error', texto: e.message }]);
    };

    useEffect(() => {
        api('/api/pronosticos/clientes-elanco/').then(setDatos).catch(manejarError);
    }, []);

    if (sinPermiso) return <ErrorPermiso />;

    const cargar = async (evento) => {
        evento.preventDefault();
        if (!confirm('Se reemplazará toda la lista de clientes Elanco por la del archivo. ¿Continuar?')) return;
        setEnviando(true);
        try {
            const respuesta = await api('/api/pronosticos/clientes-elanco/', {
                metodo: 'POST',
                formulario: { archivo: archivo.current.files[0] },
            });
            setDatos(respuesta);
            setMensajes(respuesta.mensajes);
            archivo.current.value = '';
        } catch (e) {
            manejarError(e);
        } finally {
            setEnviando(false);
        }
    };

    const texto = busqueda.trim().toLowerCase();
    const total = datos ? datos.total : 0;

    return (
        <Pagina titulo="Clientes Elanco">
            <div className="py-4">
                <div className="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
                    <h1 className="h3 mb-0">Clientes Elanco</h1>
                    <Link to="/" className="btn btn-outline-secondary btn-sm">
                        <i className="bi bi-arrow-left" /> Volver a pronósticos
                    </Link>
                </div>

                <p className="text-muted">
                    Los clientes de esta lista aparecen <strong>sin codificar</strong> (CCNIT y razón social reales)
                    en el informe <em>Exportar a excel Elanco</em>. Los demás clientes personas naturales se siguen codificando.
                </p>

                <Mensajes mensajes={mensajes} contenedor={null} />

                <div className="card mb-4">
                    <div className="card-body">
                        <h2 className="h5 card-title">Cargar archivo de Excel</h2>
                        <p className="mb-2">
                            El archivo debe tener las columnas <strong>CCNIT</strong> y <strong>RAZON SOCIAL</strong> (en cualquier hoja del libro).
                            El CCNIT va sin dígito de verificación; si lo trae (ej. <code>900062314-1</code>) o tiene puntos, se limpia automáticamente.
                        </p>
                        <p className="text-danger small mb-3">
                            <i className="bi bi-exclamation-triangle" />{' '}
                            Al cargar un archivo se <strong>reemplaza toda la lista actual</strong> por la del archivo.
                        </p>
                        <form className="d-flex flex-wrap gap-2 align-items-center" onSubmit={cargar}>
                            <input type="file" name="archivo" accept=".xlsx,.xlsm" className="form-control" style={{ maxWidth: 420 }} required ref={archivo} />
                            <button type="submit" className="btn btn-success" disabled={enviando}>
                                <i className="bi bi-upload" /> Cargar
                            </button>
                            <a href="/clientes-elanco/plantilla/" className="btn btn-outline-primary">
                                <i className="bi bi-download" /> Descargar plantilla
                            </a>
                        </form>
                    </div>
                </div>

                <div className="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2">
                    <h2 className="h5 mb-0">Clientes cargados: {total}</h2>
                    {total > 0 && (
                        <input
                            type="search"
                            id="buscar-cliente"
                            className="form-control form-control-sm"
                            style={{ maxWidth: 280 }}
                            placeholder="Buscar CCNIT o razón social..."
                            value={busqueda}
                            onChange={(e) => setBusqueda(e.target.value)}
                        />
                    )}
                </div>

                {datos && (total > 0 ? (
                    <div className="table-responsive" style={{ maxHeight: 520 }}>
                        <table className="table table-sm table-striped table-hover align-middle">
                            <thead className="table-light" style={{ position: 'sticky', top: 0 }}>
                                <tr>
                                    <th>CCNIT</th>
                                    <th>RAZÓN SOCIAL</th>
                                </tr>
                            </thead>
                            <tbody id="tabla-clientes">
                                {datos.clientes.map((c) => (
                                    <tr key={c.ccnit} hidden={texto !== '' && !`${c.ccnit}${c.razon_social}`.toLowerCase().includes(texto)}>
                                        <td>{c.ccnit}</td>
                                        <td>{c.razon_social}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                ) : (
                    <div className="alert alert-secondary">Aún no hay clientes cargados.</div>
                ))}
            </div>
        </Pagina>
    );
}
