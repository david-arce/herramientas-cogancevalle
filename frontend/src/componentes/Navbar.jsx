import { useState } from 'react';
import { NavLink } from 'react-router-dom';
import { api } from '../api.js';
import { useSesion } from '../sesion.jsx';

const claseActiva = ({ isActive }) => (isActive ? 'active' : undefined);

/** Menú superior (antes templates/navbar.html). */
export default function Navbar() {
    const sesion = useSesion();
    const [saliendo, setSaliendo] = useState(false);
    const { permisos = {}, usuario } = sesion;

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
        <nav className="navbar">
            <div className="navbar-left">
                <img src="/static/img/logo_cogancevalle.png" alt="Logo" className="logo" />
                {sesion.autenticado && (permisos.es_contador ? (
                    // Los contadores solo ven su lista de productos asignados
                    <NavLink to="/conteo/lista-tareas/" end className={claseActiva}>Productos asignados</NavLink>
                ) : (
                    <>
                        <NavLink to="/" end className={claseActiva}>Pronósticos</NavLink>
                        <NavLink to="/conteo/lista-tareas/" end className={claseActiva}>Productos asignados</NavLink>
                        <NavLink to="/conteo/asignar-tareas/" end className={claseActiva}>Asignar productos</NavLink>
                        {permisos.puede_depurar && (
                            <>
                                <NavLink to="/conteo/depurar-conteos/" end className={claseActiva}>Depurar conteos</NavLink>
                                <NavLink to="/conteo/depurar-inventario/" end className={claseActiva}>Depurar inventario</NavLink>
                            </>
                        )}
                    </>
                ))}
            </div>

            <div className="navbar-right">
                {sesion.autenticado && (
                    <>
                        Hola, {usuario.nombre} {usuario.apellido}
                        <form id="logout-form" onSubmit={cerrarSesion} style={{ display: 'inline' }}>
                            <button type="submit" className="button-close-session" disabled={saliendo}>
                                Cerrar Sesión
                            </button>
                        </form>
                    </>
                )}
            </div>
        </nav>
    );
}
