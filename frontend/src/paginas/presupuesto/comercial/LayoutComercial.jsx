import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api } from '../../../api.js';
import Pagina from '../../../componentes/Pagina.jsx';
import { useSesion } from '../../../sesion.jsx';
import { Icono, cssPresupuesto } from '../comun.jsx';

/**
 * Barra lateral y saludo del presupuesto comercial (antes base_presupuesto_comercial.html
 * + presupuesto_general/_barra_usuario.html). Las vistas de costos siguen fuera del menú,
 * como estaban (comentadas en la plantilla), pero se puede entrar por su URL.
 */
export const MENU_COMERCIAL = [
    { url: '/presupuesto/presupuesto-general-ventas/', icono: 'folder', texto: 'Presupuesto general ventas' },
    { url: '/presupuesto/presupuesto-centro-ventas/', icono: 'folder', texto: 'Presupuesto centro operacion ventas' },
    { url: '/presupuesto/presupuesto-centro-segmento-ventas/', icono: 'folder', texto: 'Presupuesto centro operacion-segmento ventas' },
    { url: '/presupuesto/vista-centro-segmento-linea-ventas/', icono: 'folder', texto: 'Presupuesto centro operacion-segmento linea ventas' },
    { url: '/presupuesto/presupuesto-comercial/', icono: 'folder', texto: 'Presupuesto comercial' },
    { url: '/presupuesto/vista-comparativo-anual/', icono: 'trending_up', texto: 'Comparativo año anterior vs actual' },
    { url: '/presupuesto/vista-importar-ventas/', icono: 'upload_file', texto: 'Importar ventas (Excel)' },
];

const ESTILOS = ['material-icons.css', 'dashboard_comercial.css', 'presupuesto-table.css', 'barra_usuario.css'].map(cssPresupuesto);

export default function LayoutComercial({ titulo = 'Presupuesto Comercial', estilos = [], children }) {
    const { pathname } = useLocation();
    const { usuario = {} } = useSesion();
    const [colapsado, setColapsado] = useState(false);
    const [saliendo, setSaliendo] = useState(false);

    const cerrarSesion = async (evento) => {
        evento.preventDefault();
        setSaliendo(true);
        try {
            const datos = await api('/api/auth/logout/', { metodo: 'POST' });
            window.location.assign(datos.redirect || '/login/');
        } catch {
            window.location.assign('/login/');
        }
    };

    return (
        <Pagina titulo={titulo} estilos={[...ESTILOS, ...estilos]} bootstrap={false}>
            {/* En la plantilla .app-container era hijo directo de <body> (100vh); aquí está dentro de #root */}
            <div className="app-container" style={{ height: '100vh' }}>
                <aside className={`sidebar${colapsado ? ' collapsed' : ''}`} id="sidebar" aria-label="Navegación principal">
                    <div className="title">PRESUPUESTO COMERCIAL</div>
                    <nav className="sidebar-nav" aria-label="Menú principal">
                        {MENU_COMERCIAL.map((m) => (
                            <Link key={m.url} to={m.url} className={m.url === pathname ? 'active' : undefined}
                                aria-current={m.url === pathname ? 'page' : undefined}>
                                <Icono nombre={m.icono} /><span className="text">{m.texto}</span>
                            </Link>
                        ))}
                    </nav>
                    <button type="button" aria-label="Colapsar barra lateral" className="sidebar-toggle desktop" id="sidebarToggle"
                        onClick={() => setColapsado((v) => !v)}>
                        <Icono nombre="chevron_left" />
                    </button>
                </aside>
                <main className="main-content" id="main" tabIndex={-1}>
                    <header className="comercial-topbar">
                        <div className="barra-usuario">
                            <span>Hola, {usuario.nombre || usuario.username}</span>
                            <form onSubmit={cerrarSesion}>
                                <button type="submit" className="cerrar-sesion" disabled={saliendo}>Cerrar sesión</button>
                            </form>
                        </div>
                    </header>
                    {children}
                </main>
            </div>
        </Pagina>
    );
}
