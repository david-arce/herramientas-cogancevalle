import { useEffect, useState } from 'react';
import { api } from '../../api.js';
import Pagina from '../../componentes/Pagina.jsx';
import { Icono, cssPresupuesto, fechaCorta } from './comun.jsx';

/**
 * La URL única de presupuesto (antes asignaciones/mi_presupuesto.html).
 * Django ya redirige al aprobador y a quien tiene un único presupuesto abierto; aquí llegan
 * quienes tienen varios, el plazo cerrado o ninguno. `redirigir` cubre el caso de `pnpm dev`,
 * donde la página la sirve Vite y no pasa por esa redirección.
 */
const URL_API = '/api/presupuesto/mi-presupuesto/';
const plural = (n) => (n === 1 ? '' : 's');

function Estado({ d }) {
    if (!d.fecha_limite) return null;
    if (d.editable) {
        return (
            <span className="mp-estado mp-abierto">
                <Icono nombre="lock_open" /> Puedes editar hasta el {fechaCorta(d.fecha_limite)}{d.dias === 0 ? ' (hoy)' : ''}
            </span>
        );
    }
    return (
        <span className="mp-estado mp-cerrado">
            <Icono nombre="lock" /> Plazo cerrado el {fechaCorta(d.fecha_limite)} · solo consulta
        </span>
    );
}

export default function MiPresupuesto() {
    const [datos, setDatos] = useState(null);
    const [error, setError] = useState('');
    const [saliendo, setSaliendo] = useState(false);

    useEffect(() => {
        api(URL_API).then((d) => {
            if (d.redirigir) window.location.replace(d.redirigir);
            else setDatos(d);
        }).catch((e) => setError(e.message));
    }, []);

    const cerrarSesion = async (evento) => {
        evento.preventDefault();
        setSaliendo(true);
        try {
            const r = await api('/api/auth/logout/', { metodo: 'POST' });
            window.location.assign(r.redirect || '/login/');
        } catch {
            window.location.assign('/login/');
        }
    };

    const destinos = datos?.destinos || [];

    return (
        <Pagina titulo="Mi presupuesto" estilos={[cssPresupuesto('material-icons.css'), cssPresupuesto('mi_presupuesto.css')]}
            bootstrap={false}>
            <header className="mp-top">
                <span className="mp-logo">PRESUPUESTO</span>
                <div className="mp-user">
                    {datos && <span>Hola, {datos.nombre}</span>}
                    <form onSubmit={cerrarSesion}>
                        <button type="submit" className="mp-salir" disabled={saliendo}>Cerrar sesión</button>
                    </form>
                </div>
            </header>

            <main className="mp-wrap">
                {error && <p className="mp-sub" role="alert">{error}</p>}
                {datos && (destinos.length ? (
                    <>
                        <h1>Elige tu presupuesto</h1>
                        <p className="mp-sub">
                            {`Tienes ${destinos.length} presupuesto${plural(destinos.length)} asignado${plural(destinos.length)}.`}
                        </p>
                        <ul className="mp-lista">
                            {destinos.map((d) => (
                                <li key={d.clave}>
                                    <a className="mp-item" href={d.url}>
                                        <span className={`mp-ico${d.editable ? '' : ' cerrado'}`}>
                                            <Icono nombre={d.editable ? 'edit_note' : 'visibility'} />
                                        </span>
                                        <span className="mp-texto">
                                            <span className="mp-nombre">{d.label}</span>
                                            <span className="mp-grupo">{d.grupo}</span>
                                            <Estado d={d} />
                                        </span>
                                        <Icono nombre="chevron_right" className="mp-flecha" />
                                    </a>
                                </li>
                            ))}
                        </ul>
                    </>
                ) : (
                    <section className="mp-vacio">
                        <Icono nombre="assignment_late" />
                        <h1>Todavía no tienes un presupuesto asignado</h1>
                        <p>Pídele al administrador que te asigne el tuyo. Cuando lo haga, vuelve a entrar a este mismo enlace
                            y llegarás directo a tu plantilla.</p>
                    </section>
                ))}
            </main>
        </Pagina>
    );
}
