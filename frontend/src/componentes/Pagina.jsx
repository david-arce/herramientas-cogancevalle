import { useEffect, useState } from 'react';

/**
 * Lo que hacían los bloques de base.html para cada pantalla:
 *  - titulo:    {% block title %}
 *  - estilos:   {% block css %} (URLs de hojas de estilo; se quitan al salir de la pantalla,
 *               porque cada CSS tiene selectores globales que chocarían entre pantallas)
 *  - bootstrap: {% block libs_css %} (Pronósticos no usa Bootstrap)
 * El contenido se muestra cuando las hojas de estilo ya cargaron (sin parpadeo).
 */
export default function Pagina({ titulo, estilos = [], bootstrap = true, children }) {
    const clave = estilos.join('|');
    const [listo, setListo] = useState(estilos.length === 0);

    useEffect(() => {
        if (titulo) document.title = titulo;
    }, [titulo]);

    useEffect(() => {
        ['css-bootstrap', 'css-bootstrap-icons'].forEach((id) => {
            const enlace = document.getElementById(id);
            if (enlace) enlace.disabled = !bootstrap;
        });
        return () => {
            ['css-bootstrap', 'css-bootstrap-icons'].forEach((id) => {
                const enlace = document.getElementById(id);
                if (enlace) enlace.disabled = false;
            });
        };
    }, [bootstrap]);

    useEffect(() => {
        if (!clave) {
            setListo(true);
            return undefined;
        }
        setListo(false);
        let pendientes = estilos.length;
        const marcar = () => {
            pendientes -= 1;
            if (pendientes <= 0) setListo(true);
        };
        const enlaces = estilos.map((href) => {
            const enlace = document.createElement('link');
            enlace.rel = 'stylesheet';
            enlace.href = href;
            enlace.dataset.pagina = 'true';
            enlace.addEventListener('load', marcar, { once: true });
            enlace.addEventListener('error', marcar, { once: true });
            document.head.appendChild(enlace);
            return enlace;
        });
        return () => enlaces.forEach((enlace) => enlace.remove());
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [clave]);

    return <div style={listo ? undefined : { visibility: 'hidden' }}>{children}</div>;
}
