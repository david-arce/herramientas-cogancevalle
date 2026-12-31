import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorApi, api } from '../../api.js';
import Mensajes from '../../componentes/Mensajes.jsx';
import Pagina from '../../componentes/Pagina.jsx';
import ErrorPermiso from '../ErrorPermiso.jsx';

const EJEMPLO = 'proveedor\tsku\thabilitado\tcol_base\tmultiplo\tdias_inventario\n'
    + 'ALL VET\t11485\tTRUE\tstock_seguridad\t12\t56\n'
    + 'FERCON\t8855\tTRUE\tstock_seguridad\t6\t30';

/** Configuración de proveedores / SKUs (antes config_proveedores.html). Solo superusuarios y EVO. */
export default function ConfigProveedores() {
    const [datos, setDatos] = useState(null);
    const [mensajes, setMensajes] = useState([]);
    const [sinPermiso, setSinPermiso] = useState(false);
    const [modo, setModo] = useState('pegar');
    const [texto, setTexto] = useState('');
    const [reemplazar, setReemplazar] = useState(true);
    const [enviando, setEnviando] = useState(false);
    const archivo = useRef(null);

    const manejarError = (e) => {
        if (e instanceof ErrorApi && e.status === 403) setSinPermiso(true);
        else setMensajes([{ nivel: 'error', texto: e.message }]);
    };

    useEffect(() => {
        api('/api/pronosticos/config-proveedores/').then(setDatos).catch(manejarError);
    }, []);

    if (sinPermiso) return <ErrorPermiso />;

    const guardar = async (evento) => {
        evento.preventDefault();
        if (modo === 'pegar' && !texto.trim()) {
            alert('Debes pegar los datos antes de guardar.');
            return;
        }
        if (modo === 'archivo' && !archivo.current?.files.length) {
            alert('Debes seleccionar un archivo Excel antes de guardar.');
            return;
        }
        if (reemplazar && !confirm('Se borrará toda la configuración actual y se reemplazará por estos datos. ¿Continuar?')) {
            return;
        }
        const formulario = new FormData();
        formulario.append('modo', modo);
        if (reemplazar) formulario.append('reemplazar_todo', 'on');
        if (modo === 'pegar') formulario.append('texto_pegado', texto);
        else formulario.append('archivo_excel', archivo.current.files[0]);

        setEnviando(true);
        try {
            const respuesta = await api('/api/pronosticos/config-proveedores/', { metodo: 'POST', formulario });
            setDatos(respuesta);
            setMensajes(respuesta.mensajes);
            if (respuesta.mensajes.some((m) => m.nivel === 'success')) {
                setTexto('');
                if (archivo.current) archivo.current.value = '';
            }
        } catch (e) {
            manejarError(e);
        } finally {
            setEnviando(false);
        }
    };

    const total = datos ? datos.total_actual : 0;

    return (
        <Pagina titulo="Configuración de proveedores">
            <div className="py-4">
                <div className="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
                    <h1 className="h3 mb-0">Configuración de proveedores / SKUs</h1>
                    <Link to="/" className="btn btn-outline-secondary btn-sm">
                        <i className="bi bi-arrow-left" /> Volver a pronósticos
                    </Link>
                </div>

                <p className="text-muted">
                    Define, por proveedor y SKU, si se calculan traslados, la columna base, el múltiplo y los días de inventario.
                    Un SKU <code>*</code> aplica a todos los productos del proveedor. Los cambios se usan en la próxima carga diaria.
                </p>

                <Mensajes mensajes={mensajes} contenedor={null} />

                <div className="card mb-4">
                    <div className="card-body">
                        <div className="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
                            <h2 className="h5 card-title mb-0">Cargar configuración</h2>
                            <a href="/config-proveedores/plantilla/" className="btn btn-outline-primary btn-sm">
                                <i className="bi bi-download" /> Descargar plantilla
                            </a>
                        </div>

                        <form id="form-carga" onSubmit={guardar}>
                            <div className="d-flex flex-wrap gap-4 mb-3">
                                <div className="form-check">
                                    <input className="form-check-input" type="radio" name="modo" id="modo-pegar" value="pegar"
                                        checked={modo === 'pegar'} onChange={() => setModo('pegar')} />
                                    <label className="form-check-label" htmlFor="modo-pegar">Pegar datos (copiados de Excel)</label>
                                </div>
                                <div className="form-check">
                                    <input className="form-check-input" type="radio" name="modo" id="modo-archivo" value="archivo"
                                        checked={modo === 'archivo'} onChange={() => setModo('archivo')} />
                                    <label className="form-check-label" htmlFor="modo-archivo">Subir archivo Excel (.xlsx)</label>
                                </div>
                            </div>

                            <div id="campo-pegar" className="mb-3" hidden={modo !== 'pegar'}>
                                <label className="form-label fw-semibold" htmlFor="texto_pegado">Pegar datos</label>
                                <textarea name="texto_pegado" id="texto_pegado" className="form-control font-monospace" rows={9}
                                    placeholder={EJEMPLO} value={texto} onChange={(e) => setTexto(e.target.value)} />
                                <div className="form-text">
                                    Columnas: proveedor, sku, habilitado (TRUE/FALSE, 1/0, Sí/No), col_base (stock_seguridad, cantidad o cantidadx3),
                                    multiplo y dias_inventario. Si dejas <em>dias_inventario</em> vacío se usan 56 días.
                                </div>
                            </div>

                            <div id="campo-archivo" className="mb-3" hidden={modo !== 'archivo'}>
                                <label className="form-label fw-semibold" htmlFor="archivo_excel">Archivo Excel</label>
                                <input type="file" name="archivo_excel" id="archivo_excel" accept=".xlsx,.xlsm" className="form-control"
                                    style={{ maxWidth: 420 }} ref={archivo} />
                                <div className="form-text">
                                    Encabezados en la primera fila: proveedor, sku, habilitado, col_base, multiplo, dias_inventario.
                                    <em> multiplo</em> y <em>dias_inventario</em> son opcionales. Máximo 5 MB.
                                </div>
                            </div>

                            <div className="form-check mb-3">
                                <input className="form-check-input" type="checkbox" name="reemplazar_todo" id="reemplazar_todo"
                                    checked={reemplazar} onChange={(e) => setReemplazar(e.target.checked)} />
                                <label className="form-check-label" htmlFor="reemplazar_todo">
                                    Reemplazar toda la tabla <span className="text-danger">(borra lo existente antes de cargar)</span>
                                </label>
                            </div>

                            <button type="submit" className="btn btn-success" id="btn-enviar" disabled={enviando}>
                                {enviando ? 'Guardando...' : <><i className="bi bi-upload" /> Guardar</>}
                            </button>
                        </form>
                    </div>
                </div>

                <div className="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2">
                    <h2 className="h5 mb-0">Registros actuales: {total}</h2>
                    <div className="d-flex flex-wrap align-items-center gap-3">
                        {total > 200 && <span className="text-muted small">Se muestran los primeros 200</span>}
                        {total > 0 && (
                            <a href="/config-proveedores/exportar/" className="btn btn-outline-success btn-sm">
                                <i className="bi bi-file-earmark-excel" /> Descargar todos los registros
                            </a>
                        )}
                    </div>
                </div>

                {datos && (datos.registros.length > 0 ? (
                    <div className="table-responsive" style={{ maxHeight: 520 }}>
                        <table className="table table-sm table-striped table-hover align-middle">
                            <thead className="table-light" style={{ position: 'sticky', top: 0 }}>
                                <tr>
                                    <th>Proveedor</th>
                                    <th>SKU</th>
                                    <th>Habilitado</th>
                                    <th>Col. base</th>
                                    <th>Múltiplo</th>
                                    <th>Días inventario</th>
                                </tr>
                            </thead>
                            <tbody>
                                {datos.registros.map((r) => (
                                    <tr key={`${r.proveedor}|${r.sku}`}>
                                        <td>{r.proveedor}</td>
                                        <td>{r.sku}</td>
                                        <td>{r.habilitado_traslado ? 'Sí' : 'No'}</td>
                                        <td>{r.col_base_nombre}</td>
                                        <td>{r.multiplo || '-'}</td>
                                        <td>{r.dias_inventario
                                            ? r.dias_inventario
                                            : <span className="text-muted fst-italic">56 (por defecto)</span>}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                ) : (
                    <div className="alert alert-secondary">No hay registros cargados aún.</div>
                ))}
            </div>
        </Pagina>
    );
}
