import Pagina from '../componentes/Pagina.jsx';

const TEXTOS = {
    400: { titulo: 'No se pudo completar', mensaje: 'La solicitud no es válida.' },
    403: { titulo: 'Error!', mensaje: 'No tienes autorización para ver esta página' },
    404: { titulo: 'Página no encontrada', mensaje: 'La página que buscas no existe.' },
    500: { titulo: 'Error del servidor', mensaje: 'Ocurrió un error en el servidor. Intenta de nuevo en un momento.' },
};

/**
 * Página de error: 403 por defecto, o 400 / 404 / 500 (una descarga sin datos o un error de Django,
 * que llegan a /error/<estado>/, o una ruta que React no conoce). `mensaje`: el motivo, si se conoce.
 */
export default function ErrorPermiso({ estado = '403', mensaje = '' }) {
    const textos = TEXTOS[estado] || TEXTOS[403];
    return (
        <Pagina titulo="Error">
            <div className="container">
                <div className="row my-4">
                    <div className="col-sm-12 col-md-12 col-lg-12 col-xl-12 mx-auto">
                        <div className="alert alert-danger" role="alert">
                            <h4 className="alert-heading">{textos.titulo}</h4>
                            <p>{mensaje || textos.mensaje}</p>
                            <hr />
                            {String(estado) === '403'
                                ? <p className="mb-0">Haz clic <a href="/login/">aquí</a> para iniciar sesión.</p>
                                : <p className="mb-0"><a href="/">Volver al inicio</a></p>}
                        </div>
                    </div>
                </div>
            </div>
        </Pagina>
    );
}
