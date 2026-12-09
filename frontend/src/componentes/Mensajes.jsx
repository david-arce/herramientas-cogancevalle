/**
 * Mensajes del servidor (framework `messages` de Django), como en las plantillas:
 * error -> alert-danger, el resto -> alert-<nivel>.
 * `soloBasicos`: success / danger / info (así lo mostraban las pantallas de depuración).
 */
export function claseAlerta(nivel, soloBasicos = false) {
    if (nivel === 'error') return 'alert-danger';
    if (soloBasicos) return nivel === 'success' ? 'alert-success' : 'alert-info';
    return `alert-${nivel || 'info'}`;
}

export default function Mensajes({ mensajes, contenedor = 'mensajes-app', soloBasicos = false }) {
    if (!mensajes || mensajes.length === 0) return null;
    const alertas = mensajes.map((m, i) => (
        <div key={i} className={`alert ${claseAlerta(m.nivel, soloBasicos)}`} role="alert">{m.texto}</div>
    ));
    return contenedor ? <div className={contenedor}>{alertas}</div> : <>{alertas}</>;
}
