import { useEffect, useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { ErrorApi, api } from '../../../api.js';
import Pagina from '../../../componentes/Pagina.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto, fechaCorta } from '../comun.jsx';
import { BarraUsuario, Grilla, HerramientasGrilla, Modal, ModalesGrilla } from './EsqueletoGrilla.jsx';
import { useGrilla } from './grilla.js';

/**
 * El presupuesto del área: una sola pantalla para editar (se guarda solo) y subir una
 * versión a aprobación (antes presupuesto_general/aux_presupuesto_almacen_sede.html).
 */
export const ESTILOS_GRILLA = [cssPresupuesto('grilla_presupuesto.css'), cssPresupuesto('barra_usuario.css')];
export const URL_CUENTAS = '/presupuesto/seleccion-cuentas-contables/';

/** Datos de la pantalla desde el API; `error` trae el motivo de un 403 (p. ej. plazo cerrado). */
export function useDatosPantalla(url) {
    const [datos, setDatos] = useState(null);
    const [error, setError] = useState(null);
    useEffect(() => {
        let vigente = true;
        api(url).then((d) => { if (vigente) setDatos(d); }).catch((e) => {
            if (vigente) setError(e instanceof ErrorApi && e.status === 403 ? { permiso: true, mensaje: e.message } : { mensaje: e.message });
        });
        return () => { vigente = false; };
    }, [url]);
    return [datos, error];
}

function EstadoVersion({ datos }) {
    const v = datos.ultima_version;
    return (
        <div className="estado-version">
            {v ? (
                <>
                    <span>Última versión enviada: <b>v{v.numero}</b> · {fechaCorta(v.fecha)}</span>
                    {v.aprobada
                        ? <span className="badge badge-aprobada">Aprobada</span>
                        : <span className="badge badge-pendiente">En revisión</span>}
                    <span style={{ color: '#777' }}>Puedes seguir editando y subir una versión nueva.</span>
                </>
            ) : (
                <>
                    <span className="badge badge-sinenviar">Sin enviar</span>
                    <span>Todavía no has subido ninguna versión de este presupuesto.</span>
                </>
            )}
            {datos.sin_limite && <span className="plazo-edicion">Aprobador: sin fecha límite de edición</span>}
            {!datos.sin_limite && datos.fecha_limite && (
                <span className="plazo-edicion">Puedes editar hasta el <b>{fechaCorta(datos.fecha_limite)}</b></span>
            )}
        </div>
    );
}

export default function AuxiliarSede() {
    const { sede } = useParams();
    const [datos, error] = useDatosPantalla(`/api/presupuesto/area/${sede}/auxiliar/`);
    const [subiendo, setSubiendo] = useState(false);

    const opciones = useMemo(() => datos && {
        sede,
        // token: detecta si el revisor actualizó el borrador mientras esta pantalla está abierta
        urlObtener: `/presupuesto/area/${sede}/auxiliar/obtener/?con_token=1`,
        urlGuardar: `/presupuesto/area/${sede}/auxiliar/guardar/`,
        urlCuentas: URL_CUENTAS,
        nombreExport: `presupuesto_${sede}`,
        usuario: datos.usuario,
    }, [datos, sede]);
    const { grilla, G, error: errorGrilla } = useGrilla(opciones);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    const subir = async () => {
        G.cerrarModal('modalSubir');
        setSubiendo(true);
        try {
            // Primero que todo lo pendiente llegue al servidor
            await grilla.vaciarColaDeGuardado();
            const resp = await G.apiPost(`/presupuesto/area/${sede}/subir/`, {});
            G.showToast(resp.msg, resp.success ? 'success' : 'error');
            if (resp.success) setTimeout(() => window.location.reload(), 1200);
        } catch (e) {
            // Si no se pudo guardar antes de subir, NO se sube (se subiría una versión vieja)
            G.showToast((e && e.message) || 'Error en la subida ❌', 'error', 8000);
        } finally {
            setSubiendo(false);
        }
    };

    const titulo = datos ? `Presupuesto ${datos.sede_label}` : 'Presupuesto';
    return (
        <Pagina titulo={titulo} estilos={ESTILOS_GRILLA} bootstrap={false}>
            <header className="barra-pagina">
                <h2>{titulo}</h2>
                <BarraUsuario />
            </header>
            {(error || errorGrilla) && <p className="subtitulo" style={{ color: '#c00' }}>❌ {error ? error.mensaje : errorGrilla.message}</p>}
            {datos && (
                <>
                    <p className="subtitulo">
                        Edita aquí tu presupuesto. Los cambios se guardan solos; cuando esté listo,
                        pulsa <strong>Subir presupuesto</strong> para enviarlo a aprobación.
                    </p>
                    <EstadoVersion datos={datos} />
                    <div className="toolbar">
                        <div className="toolbar-group">
                            <button type="button" id="subirBtn" className="btn-principal" disabled={!grilla || subiendo}
                                onClick={() => G.abrirModal('modalSubir')}>
                                ⬆️ Subir presupuesto{subiendo && <span className="spinner" id="spinnerSubir" />}
                            </button>
                        </div>
                        <HerramientasGrilla />
                    </div>
                    <Grilla />
                    <ModalesGrilla />
                    <Modal id="modalSubir" titulo="⬆️ Subir presupuesto" pie={{
                        botones: <>
                            <button type="button" className="btn-cancel" data-modal="modalSubir">Cancelar</button>
                            <button type="button" className="btn-confirm-upload" id="confirmSubirBtn" onClick={subir}>Subir</button>
                        </>,
                    }}>
                        <p>Se enviará una nueva versión con lo que hay hoy en la tabla, para que el aprobador la revise.
                            Podrás seguir editando y subir otra versión más adelante.</p>
                    </Modal>
                </>
            )}
        </Pagina>
    );
}
