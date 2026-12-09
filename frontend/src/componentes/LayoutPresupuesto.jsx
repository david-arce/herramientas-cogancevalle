import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api } from '../api.js';
import { ESTILOS_BASE, Icono } from '../paginas/presupuesto/comun.jsx';
import { RUTAS_REACT_PRESUPUESTO } from '../paginas/presupuesto/rutas.js';
import { useSesion } from '../sesion.jsx';
import Pagina from './Pagina.jsx';

/**
 * Barra lateral y encabezado de presupuesto (antes presupuesto_consolidado/base_dashboard.html).
 *
 * Los enlaces a pantallas de React navegan sin recargar; los demás (las descargas de Excel)
 * van a Django.
 */
export const RUTAS_REACT = new Set(RUTAS_REACT_PRESUPUESTO);

const MENU = [
    { url: '/presupuesto/dashboard/', icono: 'note_alt', texto: 'Presupuestos' },
    { url: '/presupuesto/exportar-excel-presupuestos/', icono: 'file_download', texto: 'Exportar Presupuestos Aprobados', descarga: true },
    { url: '/presupuesto/nomina/exportar-vertical/', icono: 'file_download', texto: 'Exportar Presupuesto Nómina', descarga: true },
    { url: '/presupuesto/consolidado-base/carga/', icono: 'folder', texto: 'Carga Consolidado Base', hijo: true },
    { url: '/presupuesto/tabla-dinamica/', icono: 'folder', texto: 'Tabla dinamica', hijo: true },
    {
        grupo: 'ejecutado', icono: 'assessment', texto: 'Ejecutado', items: [
            { url: '/presupuesto/cuenta5/', icono: 'folder', texto: 'Cuenta 5' },
            { url: '/presupuesto/cuenta4/', icono: 'folder', texto: 'Cuenta 4' },
            { url: '/presupuesto/consolidado/general/', icono: 'folder', texto: 'Consolidado General' },
        ],
    },
    {
        grupo: 'presupuestado', icono: 'bar_chart', texto: 'Presupuestado', items: [
            { url: '/presupuesto/cuenta5-presupuestado/', icono: 'folder', texto: 'Cuenta 5 Presupuestado' },
            { url: '/presupuesto/cuenta4-presupuestado/', icono: 'folder', texto: 'Cuenta 4 Presupuestado' },
            { url: '/presupuesto/presupuestado/general/', icono: 'folder', texto: 'Presupuestado general' },
        ],
    },
    {
        grupo: 'comparativos', icono: 'compare_arrows', texto: 'Comparativos', items: [
            { url: '/presupuesto/comparativo/general/', icono: 'folder', texto: 'Comparativo general' },
        ],
    },
    {
        grupo: 'ajustes', icono: 'settings', texto: 'Ajustes', items: [
            { url: '/presupuesto/ajustes/orden-cuentas/', icono: 'sort', texto: 'Orden de cuentas' },
            { url: '/presupuesto/ajustes/cuentas-contables/', icono: 'account_tree', texto: 'Cuentas contables' },
            { url: '/presupuesto/ajustes/agrupacion-cuentas/', icono: 'merge_type', texto: 'Agrupación de cuentas' },
            { url: '/presupuesto/ajustes/filas-calculadas/', icono: 'functions', texto: 'Filas calculadas' },
            { url: '/presupuesto/ajustes/plazos-edicion/', icono: 'event', texto: 'Plazos de edición' },
            { url: '/presupuesto/ajustes/asignaciones/', icono: 'manage_accounts', texto: 'Asignación de presupuestos' },
            { url: '/presupuesto/ajustes/destinos-nomina/', icono: 'call_split', texto: 'Destinos de nómina' },
        ],
    },
];

const ANCHO_MOVIL = 768;
const esMovil = () => window.innerWidth < ANCHO_MOVIL;

function Enlace({ item, activo, hijo }) {
    const clase = `nav-link${hijo || item.hijo ? ' nav-child' : ''}${activo ? ' active' : ''}`;
    const contenido = (
        <>
            <Icono nombre={item.icono} className="nav-icon" />
            <span className="nav-text">{item.texto}</span>
        </>
    );
    if (RUTAS_REACT.has(item.url)) return <Link to={item.url} className={clase}>{contenido}</Link>;
    return <a href={item.url} className={clase}>{contenido}</a>;
}

export default function LayoutPresupuesto({ titulo, estilos = [], children }) {
    const { pathname } = useLocation();
    const { usuario = {} } = useSesion();
    const grupoActivo = MENU.find((m) => m.items && m.items.some((i) => i.url === pathname))?.grupo || null;
    const [abierto, setAbierto] = useState(grupoActivo);
    const [colapsado, setColapsado] = useState(false);
    const [movilAbierto, setMovilAbierto] = useState(false);
    const [saliendo, setSaliendo] = useState(false);

    useEffect(() => setAbierto(grupoActivo), [grupoActivo]);

    // Al pasar entre móvil y escritorio se limpian los estados cruzados
    useEffect(() => {
        let ultimo = esMovil();
        const alCambiar = () => {
            const ahora = esMovil();
            if (ahora === ultimo) return;
            ultimo = ahora;
            setMovilAbierto(false);
            if (ahora) setColapsado(false);
        };
        window.addEventListener('resize', alCambiar);
        return () => window.removeEventListener('resize', alCambiar);
    }, []);

    useEffect(() => {
        document.body.style.overflow = movilAbierto ? 'hidden' : '';
        return () => { document.body.style.overflow = ''; };
    }, [movilAbierto]);

    const alternarBarra = () => {
        if (esMovil()) {
            setMovilAbierto((v) => !v);
        } else {
            setColapsado((v) => {
                if (!v) setAbierto(null);   // al colapsar se cierran los submenús
                return !v;
            });
        }
    };

    const alternarGrupo = (grupo) => {
        if (!esMovil() && colapsado) setColapsado(false);
        setAbierto((actual) => (actual === grupo ? null : grupo));
    };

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
        <Pagina titulo={titulo} estilos={[...ESTILOS_BASE, ...estilos]} bootstrap={false}>
            <div className={`app-container${colapsado ? ' collapsed' : ''}`} id="appContainer">
                <aside className={`sidebar${movilAbierto ? ' open' : ''}`} id="sidebar" aria-label="Navegación principal">
                    <div className="sidebar-header">
                        <button type="button" className="hamburger" id="sidebarToggle" aria-label="Colapsar barra lateral"
                            onClick={alternarBarra}>
                            <Icono nombre="menu" />
                        </button>
                        <span className="logo">PRESUPUESTO</span>
                    </div>

                    <nav className="sidebar-nav" aria-label="Menú principal">
                        {MENU.map((m) => (m.items ? (
                            <div key={m.grupo} className={`nav-group${abierto === m.grupo ? ' open' : ''}`}>
                                <button type="button" className="nav-group-toggle" aria-expanded={abierto === m.grupo}
                                    onClick={() => alternarGrupo(m.grupo)}>
                                    <Icono nombre={m.icono} className="nav-icon" />
                                    <span className="nav-text">{m.texto}</span>
                                    <Icono nombre="expand_more" className="nav-chevron" />
                                </button>
                                <div className="nav-group-menu" role="menu">
                                    {m.items.map((i) => <Enlace key={i.url} item={i} hijo activo={i.url === pathname} />)}
                                </div>
                            </div>
                        ) : (
                            <Enlace key={m.url} item={m} activo={m.url === pathname} />
                        )))}
                    </nav>
                </aside>

                <main className="main-content" id="main" tabIndex={-1}>
                    <header className="app-header">
                        <div className="breadcrumb" aria-label="Ruta actual de navegación">Dashboard</div>
                        <div className="navbar-right">
                            Hola, {usuario.nombre} {usuario.apellido}
                            <form id="logout-form" onSubmit={cerrarSesion} style={{ display: 'inline' }}>
                                <button type="submit" className="button-close-session" disabled={saliendo}
                                    style={{ backgroundColor: '#dc3545', color: '#fff', border: 'none', padding: '8px 16px', borderRadius: 6, cursor: 'pointer' }}>
                                    Cerrar Sesión
                                </button>
                            </form>
                        </div>
                    </header>

                    {children}
                </main>
            </div>

            <div className={`sidebar-overlay${movilAbierto ? ' open' : ''}`} id="sidebarOverlay"
                onClick={() => setMovilAbierto(false)} />
        </Pagina>
    );
}
