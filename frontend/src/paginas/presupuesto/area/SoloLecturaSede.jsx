import { useEffect, useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../../../api.js';
import Pagina from '../../../componentes/Pagina.jsx';
import ErrorPermiso from '../../ErrorPermiso.jsx';
import { cssPresupuesto } from '../comun.jsx';
import { cargarXlsx } from '../cuentas/sheetjs.js';
import { useDatosPantalla } from './AuxiliarSede.jsx';
import { BarraUsuario } from './EsqueletoGrilla.jsx';

/**
 * Presupuesto de un área en solo lectura (antes presupuesto_general/presupuesto_sede_readonly.html):
 *   /presupuesto/area/<sede>/aprobado/            el aprobado vigente
 *   /presupuesto/area/<sede>/enviado/<version>/   lo que envió el área (copia de auditoría)
 */
const ESTILOS = ['grilla_presupuesto.css', 'presupuesto_sede_readonly.css', 'barra_usuario.css'].map(cssPresupuesto);

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

const COLUMNAS = [
    { key: 'mcnzona', label: 'Centro trabajo' },
    { key: 'zonnombre', label: 'Nombre centro' },
    { key: 'mcnccosto', label: 'Código costo' },
    { key: 'responsable', label: 'Responsable' },
    { key: 'mcncuenta', label: 'Cuenta' },
    { key: 'ctanombre', label: 'Cuenta Mayor' },
    { key: 'mcndetalle', label: 'Detalle Cuenta' },
    { key: 'sede_distribucion', label: 'Sede distribución' },
    { key: 'proveedor', label: 'Proveedor' },
    ...MESES.map((m) => ({ key: m, label: m[0].toUpperCase() + m.slice(1), numero: true })),
    { key: 'total', label: 'Total', numero: true },
    { key: 'comentario', label: 'Comentario' },
];
const TEXTO_LARGO = new Set(['comentario', 'mcndetalle']);

function fmt(n) {
    if (n === null || n === undefined || n === '' || Number.isNaN(Number(n))) return n ?? '';
    return new Intl.NumberFormat('es-ES').format(n);
}

function Totales({ filas }) {
    const sumas = useMemo(() => {
        const s = {};
        COLUMNAS.forEach((c) => { if (c.numero) s[c.key] = 0; });
        filas.forEach((f) => { Object.keys(s).forEach((k) => { s[k] += parseFloat(f[k]) || 0; }); });
        return s;
    }, [filas]);
    if (!filas.length) return <tr id="gridFooterRow" />;
    return (
        <tr id="gridFooterRow">
            {COLUMNAS.map((c, i) => {
                if (i === 0) return <td key={c.key}>TOTAL · {filas.length} fila{filas.length === 1 ? '' : 's'}</td>;
                if (c.numero) return <td key={c.key} className={c.key === 'total' ? 'numeric total-general' : 'numeric'}>{fmt(sumas[c.key])}</td>;
                return <td key={c.key} />;
            })}
        </tr>
    );
}

function Cuerpo({ filas, error, textoVacio }) {
    const aviso = (texto, color) => (
        <tr><td colSpan={COLUMNAS.length} style={{ textAlign: 'center', padding: 20, color }}>{texto}</td></tr>
    );
    if (error) return <tbody id="gridBody">{aviso('Error al cargar los datos', '#c00')}</tbody>;
    if (filas === null) return <tbody id="gridBody">{aviso('Cargando…', '#888')}</tbody>;
    if (!filas.length) return <tbody id="gridBody">{aviso(textoVacio, '#888')}</tbody>;
    return (
        <tbody id="gridBody">
            {filas.map((fila, i) => (
                <tr key={i}>
                    {COLUMNAS.map((c) => {
                        const texto = c.numero ? fmt(fila[c.key]) : (fila[c.key] ?? '');
                        // Comentario / detalle: ancho fijo en una línea; el texto completo al pasar el mouse
                        if (TEXTO_LARGO.has(c.key)) {
                            return <td key={c.key} className="texto-largo"><div title={String(texto)}>{texto}</div></td>;
                        }
                        return <td key={c.key} className={c.numero ? 'numeric' : undefined}>{texto}</td>;
                    })}
                </tr>
            ))}
        </tbody>
    );
}

export default function SoloLecturaSede() {
    const { sede, version } = useParams();
    const urlDatos = version ? `/api/presupuesto/area/${sede}/enviado/${version}/` : `/api/presupuesto/area/${sede}/aprobado/`;
    const [datos, error] = useDatosPantalla(urlDatos);
    const [filas, setFilas] = useState(null);
    const [errorFilas, setErrorFilas] = useState(false);

    useEffect(() => {
        if (!datos) return undefined;
        let vigente = true;
        api(datos.url_obtener)
            .then((r) => { if (vigente) setFilas(r.data || []); })
            .catch(() => { if (vigente) setErrorFilas(true); });
        return () => { vigente = false; };
    }, [datos]);

    if (error?.permiso) return <ErrorPermiso mensaje={error.mensaje} />;

    const exportar = async () => {
        const XLSX = await cargarXlsx();
        const ws = XLSX.utils.aoa_to_sheet([COLUMNAS.map((c) => c.label), ...(filas || []).map((f) => COLUMNAS.map((c) => f[c.key] ?? ''))]);
        const wb = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(wb, ws, 'Presupuesto');
        XLSX.writeFile(wb, `${datos.nombre_export}.xlsx`);
    };

    return (
        <Pagina titulo={datos?.titulo || 'Presupuesto'} estilos={ESTILOS} bootstrap={false}>
            <header className="barra-pagina">
                <h2>{datos?.titulo || 'Presupuesto'}</h2>
                <BarraUsuario />
            </header>
            {error && <p className="subtitulo" style={{ color: '#c00' }}>❌ {error.mensaje}</p>}
            {datos && (
                <>
                    {/* Esta misma pantalla sirve para el aprobado y para la copia de auditoría (lo que envió el área) */}
                    <p className="subtitulo">{datos.subtitulo}</p>
                    <div className="aviso">
                        {datos.aviso.map(([texto, negrita], i) => (negrita ? <b key={i}>{texto}</b> : <span key={i}>{texto}</span>))}
                    </div>
                    <div className="toolbar">
                        <div className="toolbar-group">
                            <a href={`/presupuesto/area/${sede}/`}><button type="button">↩️ Volver a revisión</button></a>
                            <button type="button" id="exportarExcelBtn" onClick={exportar} disabled={!filas}>📥 Exportar a Excel esta tabla</button>
                        </div>
                    </div>
                    <div id="gridContainer">
                        <table className="grid" id="gridTable">
                            <thead><tr id="gridHeaderRow">{COLUMNAS.map((c) => <th key={c.key}>{c.label}</th>)}</tr></thead>
                            <Cuerpo filas={filas} error={errorFilas} textoVacio={datos.texto_vacio} />
                            <tfoot><Totales filas={filas || []} /></tfoot>
                        </table>
                    </div>
                </>
            )}
        </Pagina>
    );
}
