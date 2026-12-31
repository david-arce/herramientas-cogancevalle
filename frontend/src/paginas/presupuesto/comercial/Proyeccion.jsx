import { useEffect } from 'react';
import LayoutComercial from './LayoutComercial.jsx';
import { PROYECCIONES } from './proyecciones.js';
import { PresupuestoUtils } from './presupuestoTable.js';
import { traerFilas, useTablaPresupuesto } from './tablaPresupuesto.js';

/** Una tabla de proyección (ventas o costos) de solo lectura, con exportar a Excel. */
function TablaProyeccion({ vista }) {
    const [contenedor, tabla] = useTablaPresupuesto(vista.config);

    useEffect(() => {
        let vigente = true;
        PresupuestoUtils.conLoader(contenedor.current, vista.mensajeCarga, async () => {
            const filas = await traerFilas(vista.urlDatos);
            if (vigente && tabla.current) tabla.current.setData(filas);
        }).catch(() => { /* el error ya quedó a la vista en la tabla */ });
        return () => { vigente = false; };
    }, [contenedor, tabla, vista]);

    return (
        <div className="bloque-vista">
            <h2>{vista.titulo}</h2>
            <div className="btn-group">
                <button type="button" className="pt-btn secondary" onClick={() => tabla.current?.exportToExcel()}>
                    📥 Exportar a Excel
                </button>
            </div>
            <div ref={contenedor} />
        </div>
    );
}

/** Componente de cada ruta (para React.lazy): pantallaProyeccion('/presupuesto/...'). */
export function pantallaProyeccion(ruta) {
    const vista = PROYECCIONES[ruta];
    return function PantallaProyeccion() {
        return (
            <LayoutComercial>
                <TablaProyeccion key={ruta} vista={vista} />
            </LayoutComercial>
        );
    };
}
