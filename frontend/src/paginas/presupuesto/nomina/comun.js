import { useEffect, useRef, useState } from 'react';
import { cssPresupuesto } from '../comun.jsx';

/**
 * Lo común a las pantallas de nómina (tablero y tabla de cada concepto).
 * Las hojas de estilo son las de siempre (src/estilos/presupuesto).
 */
export const ESTILOS_TABLA = [cssPresupuesto('presupuesto_tabla.css')];
export const ESTILOS_TABLERO = [cssPresupuesto('presupuesto_tabla.css'), cssPresupuesto('dashboard_nomina.css')];
export const URL_TABLERO = '/presupuesto/nomina/';

/**
 * Aviso temporal con las mismas clases que PT.toast (presupuesto_tabla.js), para que el
 * tablero y las tablas se vean igual. Va fuera del árbol de React, en <body>.
 */
export function toast(mensaje, tipo = 'success', duracion = 3500) {
    let contenedor = document.querySelector('.pt-toasts');
    if (!contenedor) {
        contenedor = document.createElement('div');
        contenedor.className = 'pt-toasts';
        document.body.appendChild(contenedor);
    }
    const el = document.createElement('div');
    el.className = `pt-toast pt-toast--${tipo}`;
    el.textContent = mensaje;
    contenedor.appendChild(el);
    requestAnimationFrame(() => el.classList.add('pt-toast--visible'));
    setTimeout(() => {
        el.classList.remove('pt-toast--visible');
        setTimeout(() => el.remove(), 300);
    }, duracion);
}

/** Pide escribir una palabra para confirmar una acción delicada (como PT.confirmarEscrito). */
export function confirmarEscrito(mensaje, palabra = 'CONFIRMAR') {
    const escrito = window.prompt(`${mensaje}\n\nEscriba ${palabra} para confirmar:`);
    if (escrito === null) return false;
    if (escrito.trim().toUpperCase() !== palabra.toUpperCase()) {
        toast('No se realizó la acción: el texto de confirmación no coincide ⚠️', 'warning', 5000);
        return false;
    }
    return true;
}

/**
 * <details data-recordar> que recuerda si quedó abierto (misma clave que recordarSecciones
 * de presupuesto_tabla.js: "pt-seccion:<clave>").
 */
export function useSeccionRecordada(clave, abiertaPorDefecto) {
    const llave = `pt-seccion:${clave}`;
    const [abierta, setAbierta] = useState(() => {
        try {
            const guardado = localStorage.getItem(llave);
            return guardado === null ? abiertaPorDefecto : guardado === '1';
        } catch {
            return abiertaPorDefecto;
        }
    });
    const alCambiar = (evento) => {
        const ahora = evento.currentTarget.open;
        setAbierta(ahora);
        try { localStorage.setItem(llave, ahora ? '1' : '0'); } catch { /* sin almacenamiento */ }
    };
    return { open: abierta, onToggle: alCambiar };
}

/**
 * Carga, una sola vez y en orden, los módulos de la pantalla (scripts/) cuando `listo` es true
 * (el DOM que esperan ya está pintado). Esos scripts dejan escuchas en document/window que
 * no se pueden quitar: si se sale de la pantalla dentro de la app, se recarga la de destino.
 * Mientras esa recarga llega, la pantalla de destino no carga sus scripts (chocarían con las
 * variables globales de los de la pantalla anterior).
 * Devuelve el error de carga, si lo hubo.
 */
let recargando = false;

export function useScriptsClasicos(cargar, listo) {
    const [error, setError] = useState(null);
    const iniciados = useRef(false);
    const montada = useRef(false);

    useEffect(() => {
        if (!listo || iniciados.current || recargando) return;
        iniciados.current = true;
        cargar().catch(setError);
    }, [listo, cargar]);

    useEffect(() => {
        montada.current = true;
        return () => {
            montada.current = false;
            // StrictMode desmonta y vuelve a montar enseguida: solo cuenta una salida de verdad
            setTimeout(() => {
                if (!montada.current && iniciados.current) {
                    recargando = true;
                    window.location.reload();
                }
            }, 0);
        };
    }, []);

    return error;
}
