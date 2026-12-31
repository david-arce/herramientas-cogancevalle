import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ErrorApi, api } from '../api.js';
import Pagina from '../componentes/Pagina.jsx';
import { useSesion } from '../sesion.jsx';
import estiloLogin from '../estilos/login.css?url';

/** Inicio de sesión (antes registration/login.html + static/js/login.js). */
export default function Login() {
    const sesion = useSesion();
    const [params] = useSearchParams();
    const siguiente = params.get('next') || '';
    const [usuario, setUsuario] = useState('');
    const [clave, setClave] = useState('');
    const [verClave, setVerClave] = useState(false);
    const [error, setError] = useState('');
    const [enviando, setEnviando] = useState(false);

    const enviar = async (evento) => {
        evento.preventDefault();
        setEnviando(true);
        setError('');
        try {
            const datos = await api('/api/auth/login/', {
                metodo: 'POST',
                json: { username: usuario, password: clave, next: siguiente },
            });
            // Recarga completa: el servidor aplica sus reglas (p. ej. el contador va a sus tareas)
            // y la página toma el token CSRF nuevo de la sesión.
            window.location.assign(datos.redirect || '/');
        } catch (e) {
            setError(e instanceof ErrorApi && e.status === 400 ? e.message : 'No se pudo iniciar sesión. Inténtalo de nuevo.');
            setEnviando(false);
        }
    };

    return (
        <Pagina titulo=" Log-in " estilos={[estiloLogin]}>
            <div className="login-content">
                <form className="my-form" method="post" onSubmit={enviar}>
                    <div className="login-welcome">
                        <a href="#" title="Logo" onClick={(e) => e.preventDefault()}>
                            <img src="/static/img/logo_cogancevalle.png" alt="Logo" className="login-logo" />
                        </a>
                        <h1>BIENVENIDO</h1>
                        {error && <p>{error}</p>}
                        {siguiente && (sesion.autenticado ? (
                            <p>
                                Su cuenta no tiene acceso a esta página. Para continuar, inicie sesión
                                con una cuenta que tenga acceso.
                            </p>
                        ) : (
                            <p>Por favor digita tus credenciales!</p>
                        ))}
                    </div>
                    <div className="input__wrapper">
                        <input
                            type="text"
                            id="id_username"
                            name="username"
                            className="input__field__username"
                            placeholder="Your User"
                            autoComplete="username"
                            required
                            value={usuario}
                            onChange={(e) => setUsuario(e.target.value)}
                        />
                        <label htmlFor="id_username" className="input__label__username">Usuario</label>
                        <svg
                            xmlns="http://www.w3.org/2000/svg"
                            className="input__icon"
                            width="24"
                            height="24"
                            viewBox="0 0 24 24"
                            strokeWidth="2"
                            stroke="currentColor"
                            fill="none"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                        >
                            <path stroke="none" d="M0 0h24v24H0z" fill="none" />
                            <circle cx="12" cy="7" r="4" />
                            <path d="M5.5 21h13a2 2 0 0 0 2 -2a8.1 8.1 0 0 0 -7 -4h-3.5a8.1 8.1 0 0 0 -7 4a2 2 0 0 0 2 2" />
                        </svg>
                    </div>
                    <div className="input__wrapper">
                        <input
                            id="id_password"
                            name="password"
                            type={verClave ? 'text' : 'password'}
                            className="input__field__password"
                            placeholder="Your Password"
                            autoComplete="current-password"
                            required
                            value={clave}
                            onChange={(e) => setClave(e.target.value)}
                        />
                        <label htmlFor="id_password" className="input__label__password"> Contraseña </label>
                        <img
                            alt="Eye Icon"
                            title="Eye Icon"
                            src={verClave ? '/static/img/icons/eye.svg' : '/static/img/icons/eye-off.svg'}
                            className="input__icon__password"
                            onClick={(e) => {
                                e.preventDefault();
                                setVerClave((v) => !v);
                            }}
                        />
                    </div>
                    <div className="buttons-login">
                        <button type="submit" className="my-form__button" disabled={enviando}>Iniciar sesión</button>
                    </div>
                </form>
            </div>
        </Pagina>
    );
}
