import LayoutComercial from './LayoutComercial.jsx';

/**
 * Entrada del presupuesto comercial (/presupuesto/presupuesto-ventas/, antes la plantilla base
 * sola): aquí llega quien tiene asignado el comercial desde "Mi presupuesto".
 */
export default function InicioComercial() {
    return (
        <LayoutComercial>
            <div className="bloque-vista">
                <h2>Presupuesto comercial</h2>
                <p>Elige una vista en el menú de la izquierda.</p>
            </div>
        </LayoutComercial>
    );
}
