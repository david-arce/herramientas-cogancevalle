import { useEffect, useRef, useState } from 'react';
import { api } from '../../api.js';
import { Icono } from './comun.jsx';

/**
 * Piezas compartidas de Agrupación de cuentas y Filas calculadas (estilos de ajustes_editor.css):
 * campo de etiquetas (cuentas / prefijos), diálogo modal y envío JSON con errores por campo.
 */

/** POST JSON a los endpoints de ajustes ({ok, msg, errores?}). Lanza Error con `errores`. */
export async function enviarAjuste(url, cuerpo) {
    try {
        const r = await api(url, { metodo: 'POST', json: cuerpo });
        if (!r.ok) {
            const error = new Error(r.msg || 'Error');
            error.errores = r.errores;
            throw error;
        }
        return r;
    } catch (e) {
        if (e.datos) {
            const error = new Error(e.datos.msg || e.message);
            error.errores = e.datos.errores;
            throw error;
        }
        throw e;
    }
}

/** Separa lo escrito o pegado en códigos (espacios, comas o punto y coma). */
export const partirCodigos = (texto, mayusculas = false) => String(texto)
    .split(/[\s,;]+/).map((s) => (mayusculas ? s.trim().toUpperCase() : s.trim())).filter(Boolean);

/**
 * Caja de etiquetas: Enter, coma, espacio o Tab agregan; Backspace en vacío quita la última;
 * pegar varias las agrega todas; al salir del campo se agrega lo escrito.
 * `pendiente`/`setPendiente` exponen lo escrito sin confirmar (el formulario lo agrega al guardar).
 */
export function CampoEtiquetas({ id, valores, setValores, prefijo, placeholder, inputMode, mayusculas, pendiente, setPendiente }) {
    const entrada = useRef(null);
    const agregar = (texto) => {
        const nuevos = partirCodigos(texto, mayusculas).filter((v) => !valores.includes(v));
        if (nuevos.length) setValores([...valores, ...new Set(nuevos)]);
    };
    return (
        <div className="ag-tags" data-tags={prefijo ? 'prefijos' : 'cuentas'} onClick={() => entrada.current?.focus()}>
            {valores.map((v) => (
                <span key={v} className={`ag-chip${prefijo ? ' prefijo' : ''}`}>
                    {prefijo ? `${v}…` : v}
                    <button type="button" aria-label={`Quitar ${v}`} onClick={(e) => {
                        e.stopPropagation();
                        setValores(valores.filter((x) => x !== v));
                        entrada.current?.focus();
                    }}>
                        <Icono nombre="close" />
                    </button>
                </span>
            ))}
            <input
                id={id}
                ref={entrada}
                inputMode={inputMode}
                autoComplete="off"
                placeholder={placeholder}
                value={pendiente}
                onChange={(e) => setPendiente(e.target.value)}
                onKeyDown={(e) => {
                    if (['Enter', ',', ' ', 'Tab'].includes(e.key) && pendiente.trim()) {
                        if (e.key !== 'Tab') e.preventDefault();
                        agregar(pendiente);
                        setPendiente('');
                    } else if (e.key === 'Enter') {
                        e.preventDefault();          // Enter vacío no envía el formulario
                    } else if (e.key === 'Backspace' && !pendiente && valores.length) {
                        setValores(valores.slice(0, -1));
                    }
                }}
                onPaste={(e) => {
                    const texto = e.clipboardData.getData('text');
                    if (/[\s,;]/.test(texto.trim())) {
                        e.preventDefault();
                        agregar(texto);
                    }
                }}
                onBlur={() => {
                    if (pendiente.trim()) {
                        agregar(pendiente);
                        setPendiente('');
                    }
                }}
            />
        </div>
    );
}

/** Agrega a la lista lo que quedó escrito sin pulsar Enter. */
export function conPendiente(valores, pendiente, mayusculas = false) {
    const nuevos = partirCodigos(pendiente, mayusculas).filter((v) => !valores.includes(v));
    return nuevos.length ? [...valores, ...new Set(nuevos)] : valores;
}

/** <dialog> modal controlado por `abierto`. Escape o "Cancelar" llaman a `alCerrar`. */
export function Dialogo({ abierto, alCerrar, className = 'ag-dialogo', style, etiqueta, children }) {
    const ref = useRef(null);
    useEffect(() => {
        const dialogo = ref.current;
        if (!dialogo) return;
        if (abierto && !dialogo.open) dialogo.showModal();
        if (!abierto && dialogo.open) dialogo.close();
    }, [abierto]);
    return (
        <dialog ref={ref} className={className} style={style} aria-labelledby={etiqueta}
            onCancel={(e) => {
                e.preventDefault();
                alCerrar();
            }}>
            {abierto && children}
        </dialog>
    );
}

/** Lista de errores o avisos: uno solo como texto, varios como lista. */
export function ListaMensajes({ className, items, role }) {
    if (!items || !items.length) return null;
    return (
        <div className={className} role={role}>
            {items.length === 1 ? items[0] : <ul>{items.map((t) => <li key={t}>{t}</li>)}</ul>}
        </div>
    );
}

/**
 * Vista previa con espera (350 ms) y descarte de respuestas viejas.
 * `pedir` es una función async que devuelve la respuesta del servidor; `activo` evita pedir.
 */
export function useVistaPrevia(pedir, dependencias, activo) {
    const [estado, setEstado] = useState({ cargando: false, respuesta: null, error: '' });
    const pedido = useRef(0);
    useEffect(() => {
        if (!activo) {
            setEstado({ cargando: false, respuesta: null, error: '' });
            return undefined;
        }
        const n = ++pedido.current;
        const temporizador = setTimeout(async () => {
            setEstado((e) => ({ ...e, cargando: true }));
            try {
                const respuesta = await pedir();
                if (n === pedido.current) setEstado({ cargando: false, respuesta, error: '' });
            } catch (e) {
                if (n === pedido.current) setEstado({ cargando: false, respuesta: null, error: e.message });
            }
        }, 350);
        return () => clearTimeout(temporizador);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [activo, ...dependencias]);
    return estado;
}
