import { useEffect, useRef } from 'react';
import GraficaLineas from './grafica.js';

/** Gráfica de líneas SVG (grafica.js). Se muestra cuando hay `opciones` (respuesta de /chart/). */
export default function Grafica({ opciones }) {
    const contenedor = useRef(null);
    const grafica = useRef(null);

    useEffect(() => () => {
        grafica.current?.destruir();
        grafica.current = null;
    }, []);

    useEffect(() => {
        if (!opciones || !contenedor.current) return;
        if (!grafica.current) grafica.current = new GraficaLineas(contenedor.current);
        grafica.current.dibujar(opciones);
    }, [opciones]);

    return <div id="chart" className="chart" ref={contenedor} style={opciones ? { display: 'block' } : undefined} />;
}
