import { useEffect, useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import Pagina from '../../../componentes/Pagina.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { fechaCorta } from '../comun.jsx';
import { ESTILOS_GRILLA, URL_CUENTAS, useDatosPantalla } from './AuxiliarSede.jsx';
import { BarraUsuario, Grilla, HerramientasGrilla, Modal, ModalesGrilla } from './EsqueletoGrilla.jsx';
import { useGrilla } from './grilla.js';

/**
 * Revisión del aprobador: versiones que envió el área, su versión de trabajo (editable),
 * aprobar, borrar, actualizar el borrador del área y subir a Cuenta 5
 * (antes presupuesto_general/revision_presupuesto_sede.html).
 */
const C5_BADGE = {
    subido: 'badge-aprobada', pendiente: 'badge-pendiente',
    desactualizado: 'badge-sinenviar', sin_aprobar: 'badge-neutro',
};

const formatoPesos = (n) => new Intl.NumberFormat('es-CO').format(Number(n));

function urls(sede) {
    const base = `/presupuesto/area/${sede}`;
    return {
        obtener: (v) => `${base}/obtener/?version=${v}`,
        guardar: (v) => `${base}/version/${v}/guardar/`,
        aprobar: (v) => `${base}/version/${v}/aprobar/`,
        enviado: (v) => `${base}/enviado/${v}/`,
        aprobado: `${base}/aprobado/`,
        borrar: `${base}/borrar/`,
        subirC5: `${base}/subir-cuenta5/`,
        quitarC5: `${base}/quitar-cuenta5/`,
        actualizarBorrador: `${base}/actualizar-borrador/`,
    };
}

function Cuenta5({ estado, ocupado, sedeLabel, onSubir, onQuitar }) {
    const ya = estado.estado === 'subido' || estado.estado === 'desactualizado';
    return (
        // Estado en Cuenta 5 presupuestado: el mismo que muestran las tarjetas del dashboard
        <div className="toolbar-group cuenta5-grupo" id="cuenta5Grupo" aria-live="polite">
            <b>Cuenta 5:</b>
            <span className={`badge ${C5_BADGE[estado.estado] || 'badge-neutro'}`} id="c5Badge">{estado.texto}</span>
            <span className="c5-detalle" id="c5Detalle">{estado.detalle}</span>
            <button type="button" id="subirC5Btn" className="btn-principal" onClick={onSubir}
                disabled={ocupado || estado.estado === 'sin_aprobar'}
                title={estado.estado === 'sin_aprobar' ? 'Aprueba una versión para poder subirla' : ''}>
                {ya ? '☁️ Volver a subir presupuesto' : '☁️ Subir presupuesto'}
            </button>
            <button type="button" id="quitarC5Btn" className="btn-peligro" onClick={onQuitar}
                disabled={ocupado || !estado.registros_subidos}
                title={`Elimina de Cuenta 5 presupuestado lo que se subió de ${sedeLabel}`}>🗑️ Eliminar de presupuesto</button>
        </div>
    );
}

function Revision({ datos, sede }) {
    const U = useMemo(() => urls(sede), [sede]);
    const [version, setVersion] = useState(String(datos.version_actual));
    const [cuenta5, setCuenta5] = useState(datos.cuenta5);
    const [ocupadoC5, setOcupadoC5] = useState(false);
    const [origen, setOrigen] = useState('trabajo');
    const [actualizando, setActualizando] = useState(false);

    const opciones = useMemo(() => ({
        sede,
        urlObtener: U.obtener(datos.version_actual),
        urlGuardar: U.guardar(datos.version_actual),
        urlCuentas: URL_CUENTAS,
        nombreExport: `presupuesto_${sede}_v${datos.version_actual}`,
        usuario: datos.usuario,
    }), [U, datos, sede]);
    const { grilla, G, error } = useGrilla(opciones);

    const actual = datos.versiones.find((v) => String(v.numero) === version);
    const aviso = (msg, tipo, ms) => G?.showToast(msg, tipo, ms);

    const cambiarVersion = async (v) => {
        setVersion(v);
        await grilla?.cambiarFuente(U.obtener(v), U.guardar(v));
    };

    const aprobar = async () => {
        G.cerrarModal('modalAprobar');
        try {
            await grilla.vaciarColaDeGuardado();   // aprobar lo que está en pantalla
            const resp = await G.apiPost(U.aprobar(version), {});
            aviso(resp.msg || resp.message, resp.success ? 'success' : 'error');
            if (resp.success) setTimeout(() => window.location.reload(), 1200);
        } catch (e) {
            // Si no se pudo guardar lo de pantalla, NO se aprueba (se aprobaría una versión vieja)
            aviso((e && e.message) || 'Error al aprobar ❌', 'error', 8000);
        }
    };

    const accionCuenta5 = async (url) => {
        setOcupadoC5(true);
        try {
            const resp = await G.apiPost(url, {});
            aviso(resp.msg || 'Listo', resp.success ? 'success' : 'error');
            if (resp.estado) setCuenta5(resp.estado);
        } catch {
            aviso('Error de conexión ❌', 'error');
        } finally {
            setOcupadoC5(false);
        }
    };

    const actualizarBorrador = async () => {
        G.cerrarModal('modalActualizarBorrador');
        setActualizando(true);
        try {
            // Primero que lleguen tus últimos cambios: se envía lo que ves en pantalla
            if (origen === 'trabajo') await grilla.vaciarColaDeGuardado();
            const resp = await G.apiPost(U.actualizarBorrador, { origen, version });
            aviso(resp.msg || 'Listo', resp.success ? 'success' : 'error', 6000);
        } catch (e) {
            aviso((e && e.message) || 'No se pudo actualizar la tabla del área ❌', 'error', 8000);
        } finally {
            setActualizando(false);
        }
    };

    const borrar = async () => {
        G.cerrarModal('modalBorrarVersion');
        try {
            const resp = await G.apiPost(U.borrar, { version });
            aviso(resp.message || 'Versión eliminada', resp.status === 'ok' ? 'success' : 'error');
            if (resp.status === 'ok') setTimeout(() => window.location.reload(), 1000);
        } catch {
            aviso('Error al borrar ❌', 'error');
        }
    };

    const listo = Boolean(grilla);
    const conCopia = actual?.con_copia;
    const yaSubido = cuenta5.estado === 'subido' || cuenta5.estado === 'desactualizado';

    return (
        <>
            {error && <p className="subtitulo" style={{ color: '#c00' }}>❌ {error.message}</p>}
            <div className="estado-version" id="estadoVersion">
                <span id="estadoTexto">
                    Viendo tu versión de trabajo <b>v{version}</b>, enviada el {fechaCorta(actual?.fecha)}.
                    {conCopia && <> Total que envió el área: <b>${formatoPesos(actual.total_enviado ?? 0)}</b>.</>}
                </span>
                {actual?.aprobada
                    ? <span className="badge badge-aprobada" id="estadoBadge">Aprobada</span>
                    : <span className="badge badge-pendiente" id="estadoBadge">Pendiente de aprobación</span>}
            </div>

            <div className="toolbar">
                <div className="toolbar-group">
                    <label htmlFor="versionSelect"><b>Versión:</b></label>
                    <select id="versionSelect" value={version} disabled={!listo} onChange={(e) => cambiarVersion(e.target.value)}>
                        {datos.versiones.map((v) => (
                            <option key={v.numero} value={String(v.numero)}>
                                v{v.numero} · {fechaCorta(v.fecha)} · {v.filas} filas{v.aprobada ? ' ✅' : ''}
                            </option>
                        ))}
                    </select>
                    <button type="button" id="aprobarBtn" className="btn-aprobar" disabled={!listo}
                        onClick={() => G.abrirModal('modalAprobar')}>✅ Aprobar versión</button>
                    <button type="button" id="borrarBtn" className="btn-peligro" disabled={!listo}
                        title="Elimina esta versión (y su aprobación)"
                        onClick={() => G.abrirModal('modalBorrarVersion')}>🗑️ Borrar versión</button>
                    <a href={U.aprobado} target="_blank" rel="noopener noreferrer">
                        <button type="button">👁️ Ver aprobado</button>
                    </a>
                    <button type="button" id="actualizarBorradorBtn" disabled={!listo || actualizando}
                        title="Reemplaza la tabla del área (su borrador) con tu versión de trabajo o con el aprobado"
                        onClick={() => G.abrirModal('modalActualizarBorrador')}>🔄 Actualizar preaprobado o aprobado</button>
                    <a id="verEnviadoLink" href={conCopia ? U.enviado(version) : '#'} target="_blank" rel="noopener noreferrer"
                        style={conCopia ? undefined : { pointerEvents: 'none' }}>
                        <button type="button" id="verEnviadoBtn" disabled={!conCopia}
                            title={conCopia ? 'Copia de auditoría: exactamente lo que envió el área (solo lectura)'
                                : 'Esta versión se subió antes de que se guardara la copia de lo que envió el área'}>
                            {conCopia ? `📄 Ver lo que envió el área (v${version})` : '📄 Sin copia de lo enviado'}
                        </button>
                    </a>
                </div>
                <Cuenta5 estado={cuenta5} ocupado={!listo || ocupadoC5} sedeLabel={datos.sede_label}
                    onSubir={() => G.abrirModal('modalSubirC5')} onQuitar={() => G.abrirModal('modalQuitarC5')} />
                <HerramientasGrilla />
                <div className="toolbar-group">
                    <input type="search" id="busquedaGrilla" className="busqueda-grilla" autoComplete="off"
                        placeholder="🔎 Buscar en la tabla (centro, cuenta, detalle, comentario…)"
                        aria-label="Búsqueda general en la tabla" />
                </div>
            </div>

            <Grilla />
            <ModalesGrilla />

            <Modal id="modalAprobar" titulo="✅ Aprobar presupuesto" pie={{
                botones: <>
                    <button type="button" className="btn-cancel" data-modal="modalAprobar">Cancelar</button>
                    <button type="button" className="btn-confirm-aprobar" id="confirmAprobarBtn" onClick={aprobar}>Aprobar</button>
                </>,
            }}>
                <p>Se aprobará la versión <b id="versionAAprobar">v{version}</b> de {datos.sede_label} con los valores que ves
                    en pantalla. Si ya había una versión aprobada, esta la reemplaza.</p>
            </Modal>

            <Modal id="modalBorrarVersion" titulo="⚠️ Confirmar eliminación" pie={{
                botones: <>
                    <button type="button" className="btn-cancel" data-modal="modalBorrarVersion">Cancelar</button>
                    <button type="button" className="btn-confirm" id="confirmBorrarBtn" onClick={borrar}>Eliminar</button>
                </>,
            }}>
                <p>¿Eliminar la versión <b id="versionABorrar">v{version}</b> del presupuesto? Se eliminan tu versión de trabajo,
                    la copia de lo que envió el área y su aprobación (si la tiene). Esta acción no se puede deshacer.</p>
            </Modal>

            <Modal id="modalActualizarBorrador" titulo="🔄 Actualizar la tabla del área"
                estiloContenido={{ width: 560, maxWidth: '92%', textAlign: 'left' }} estiloTitulo={{ textAlign: 'center' }}
                pie={{
                    botones: <>
                        <button type="button" className="btn-cancel" data-modal="modalActualizarBorrador">Cancelar</button>
                        <button type="button" className="btn-confirm-aprobar" id="confirmActualizarBorradorBtn"
                            onClick={actualizarBorrador}>Actualizar tabla del área</button>
                    </>,
                }}>
                <p style={{ fontSize: 13 }}>Elige con qué tabla se reemplaza el <b>borrador del área</b> (lo que el área ve y edita en su
                    pantalla de presupuesto). Ahora tiene <b>{datos.borrador_filas}</b> fila(s), que se reemplazarán.</p>
                <label className="opcion-borrador">
                    <input type="radio" name="origenBorrador" value="trabajo" checked={origen === 'trabajo'}
                        onChange={() => setOrigen('trabajo')} />
                    <span><b>Preaprobado:</b> tu versión de trabajo <b id="borradorVersionTrabajo">v{version}</b>, con tus ajustes (aún sin aprobar)</span>
                </label>
                <label className="opcion-borrador">
                    <input type="radio" name="origenBorrador" value="aprobado" checked={origen === 'aprobado'}
                        disabled={!datos.ultima_aprobada} onChange={() => setOrigen('aprobado')} />
                    <span><b>Aprobado:</b> {datos.ultima_aprobada
                        ? <>el presupuesto aprobado vigente <b>v{datos.ultima_aprobada}</b></>
                        : 'todavía no hay una versión aprobada'}</span>
                </label>
                <p style={{ fontSize: 12, color: '#666' }}>Si el área tiene su pantalla abierta, al guardar se le avisará que recargue para ver
                    la nueva tabla (sus cambios sin guardar quedan en su navegador y puede recuperarlos o descartarlos).</p>
            </Modal>

            <Modal id="modalSubirC5" titulo="☁️ Subir presupuesto" pie={{
                botones: <>
                    <button type="button" className="btn-cancel" data-modal="modalSubirC5">Cancelar</button>
                    <button type="button" className="btn-confirm-aprobar" id="confirmSubirC5Btn" onClick={() => {
                        G.cerrarModal('modalSubirC5');
                        accionCuenta5(U.subirC5);
                    }}>Subir</button>
                </>,
            }}>
                <p id="textoSubirC5">
                    Se subirá {cuenta5.descripcion} a Cuenta 5 presupuestado.
                    {yaSubido && ' Reemplazará los registros que ya se habían subido.'}
                    {' '}Se sube la versión APROBADA, no la que estás viendo si es otra.
                </p>
            </Modal>

            <Modal id="modalQuitarC5" titulo="⚠️ Eliminar de presupuesto" pie={{
                botones: <>
                    <button type="button" className="btn-cancel" data-modal="modalQuitarC5">Cancelar</button>
                    <button type="button" className="btn-confirm" id="confirmQuitarC5Btn" onClick={() => {
                        G.cerrarModal('modalQuitarC5');
                        accionCuenta5(U.quitarC5);
                    }}>Eliminar</button>
                </>,
            }}>
                <p>¿Eliminar de Cuenta 5 presupuestado los <b id="registrosQuitarC5">
                    {Number(cuenta5.registros_subidos || 0).toLocaleString('es-CO')}</b> registros que se subieron de
                    {' '}{datos.sede_label}? Lo cargado por Excel y lo de otras áreas no se toca, y la versión aprobada sigue
                    intacta: puedes volver a subirla cuando quieras.</p>
            </Modal>
        </>
    );
}

export default function RevisionSede() {
    const { sede } = useParams();
    const [datos, error] = useDatosPantalla(`/api/presupuesto/area/${sede}/revision/`);

    // El área (no aprobador) tiene una sola pantalla: la suya
    useEffect(() => {
        if (datos?.redirigir) window.location.replace(datos.redirigir);
    }, [datos]);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    const titulo = datos?.sede_label ? `Presupuesto ${datos.sede_label} — revisión` : 'Presupuesto — revisión';
    return (
        <Pagina titulo={datos?.sede_label ? `Revisión · Presupuesto ${datos.sede_label}` : 'Revisión'} estilos={ESTILOS_GRILLA} bootstrap={false}>
            <header className="barra-pagina">
                <h2>{titulo}</h2>
                <BarraUsuario />
            </header>
            {error && <p className="subtitulo" style={{ color: '#c00' }}>❌ {error.mensaje}</p>}
            {datos && !datos.redirigir && (
                <>
                    <p className="subtitulo">
                        Versiones que envió el área. Cada envío guarda dos copias: <b>lo que envió el área</b> (solo lectura, para
                        auditoría) y <b>tu versión de trabajo</b>, que es la que ves aquí: puedes ajustarla y aprobarla.
                    </p>
                    {datos.versiones.length ? <Revision datos={datos} sede={sede} /> : (
                        <div className="estado-version">
                            <span className="badge badge-sinenviar">Sin versiones</span>
                            <span>El área todavía no ha subido ningún presupuesto para {datos.sede_label}.</span>
                        </div>
                    )}
                </>
            )}
        </Pagina>
    );
}
