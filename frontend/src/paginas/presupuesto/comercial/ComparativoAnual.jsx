import { useEffect, useRef, useState } from 'react';
import { api } from '../../../api.js';
import { cssPresupuesto } from '../comun.jsx';
import LayoutComercial from './LayoutComercial.jsx';
import { PresupuestoTable, PresupuestoUtils } from './presupuestoTable.js';
import { cerrarMenus } from './tablaPresupuesto.js';

/**
 * Comparativo año anterior vs actual (antes presupuesto_comparativo_anual.html).
 * Las columnas llevan los años que manda el servidor, así que la tabla se arma al llegar los datos.
 */
function Tarjeta({ titulo, valor, clase = '' }) {
    return (
        <div className="tarjeta-resumen">
            <div className="titulo">{titulo}</div>
            <div className={`valor ${clase}`.trim()}>{valor}</div>
        </div>
    );
}

function Resumen({ registros, anterior, actual }) {
    const suma = (campo) => registros.reduce((acc, r) => acc + (r[campo] || 0), 0);
    const ventasAnterior = suma('ventas_anterior');
    const ventasActual = suma('ventas_actual');
    const crecimiento = ventasAnterior ? ((ventasActual - ventasAnterior) / ventasAnterior) * 100 : 0;
    const dinero = (v) => PresupuestoUtils.formatearValor(v, 'money');
    return (
        <div id="resumenComparativo" className="btn-group" style={{ flexWrap: 'wrap', gap: 16 }}>
            <Tarjeta titulo={`Ventas ${anterior}`} valor={dinero(ventasAnterior)} />
            <Tarjeta titulo={`Ventas ${actual}`} valor={dinero(ventasActual)} />
            <Tarjeta titulo="Crecimiento en ventas" clase={crecimiento >= 0 ? 'positivo' : 'negativo'}
                valor={`${crecimiento >= 0 ? '▲' : '▼'} ${Math.abs(crecimiento).toFixed(1)}%`} />
            <Tarjeta titulo={`Costos ${anterior}`} valor={dinero(suma('costos_anterior'))} />
            <Tarjeta titulo={`Costos ${actual}`} valor={dinero(suma('costos_actual'))} />
        </div>
    );
}

export default function ComparativoAnual() {
    const contenedor = useRef(null);
    const tabla = useRef(null);
    const [datos, setDatos] = useState(null);

    useEffect(() => {
        let vigente = true;
        PresupuestoUtils.conLoader(contenedor.current, 'Cargando comparativo…', async () => {
            const r = await api('/presupuesto/obtener-comparativo-anual/');
            if (!vigente) return;
            const { year_anterior: anterior, year_actual: actual, data } = r;
            setDatos({ anterior, actual, data });
            tabla.current = new PresupuestoTable({
                filaTotales: true,
                container: contenedor.current,
                exportFileName: 'Comparativo_Anual',
                emptyMessage: 'No hay datos para comparar',
                columns: [
                    { key: 'linea', label: 'Línea', type: 'text', filterable: true },
                    { key: 'centro', label: 'Centro de operación', type: 'text', filterable: true },
                    { key: 'segmento', label: 'Segmento', type: 'text', filterable: true },
                    { key: 'ventas_anterior', label: `Ventas ${anterior}`, type: 'money' },
                    { key: 'ventas_actual', label: `Ventas ${actual}`, type: 'money' },
                    { key: 'variacion_valor_ventas', label: 'Variación $ ventas', type: 'money' },
                    { key: 'variacion_pct_ventas', label: 'Variación % ventas', type: 'percent' },
                    { key: 'costos_anterior', label: `Costos ${anterior}`, type: 'money' },
                    { key: 'costos_actual', label: `Costos ${actual}`, type: 'money' },
                    { key: 'variacion_valor_costos', label: 'Variación $ costos', type: 'money' },
                    { key: 'variacion_pct_costos', label: 'Variación % costos', type: 'percent' },
                    { key: 'margen_pct_anterior', label: `Margen % ${anterior}`, type: 'percent' },
                    { key: 'margen_pct_actual', label: `Margen % ${actual}`, type: 'percent' },
                ],
            });
            tabla.current.setData(data);
        }).catch(() => { /* el error ya quedó a la vista en la tabla */ });
        return () => {
            vigente = false;
            tabla.current = null;
            cerrarMenus();
        };
    }, []);

    return (
        <LayoutComercial titulo="Comparativo anual" estilos={[cssPresupuesto('presupuesto_comparativo_anual.css')]}>
            <div className="bloque-vista">
                <h2>📈 Comparativo año anterior vs año actual</h2>
                <p>Ventas y costos por línea, centro de operación y segmento — para visualizar el crecimiento.</p>
                {datos && <Resumen registros={datos.data} anterior={datos.anterior} actual={datos.actual} />}
                <div className="btn-group">
                    <button type="button" id="exportarComparativoBtn" className="pt-btn secondary"
                        onClick={() => tabla.current?.exportToExcel()}>📥 Exportar a Excel</button>
                </div>
                <div ref={contenedor} />
            </div>
        </LayoutComercial>
    );
}
