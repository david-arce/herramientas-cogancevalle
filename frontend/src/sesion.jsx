import { createContext, useContext, useEffect, useState } from 'react';
import { api } from './api.js';

/**
 * Usuario en sesión (GET /api/auth/me/): nombre y permisos para el menú y las rutas.
 * Los permisos solo deciden qué se muestra: cada endpoint los vuelve a validar.
 */
const ContextoSesion = createContext(null);

export function SesionProvider({ children }) {
    const [sesion, setSesion] = useState({ cargando: true, autenticado: false, permisos: {} });

    useEffect(() => {
        api('/api/auth/me/', { cache: 'no-store' })
            .then((datos) => setSesion({ cargando: false, permisos: {}, ...datos }))
            .catch(() => setSesion({ cargando: false, autenticado: false, permisos: {}, error: true }));
    }, []);

    return <ContextoSesion.Provider value={sesion}>{children}</ContextoSesion.Provider>;
}

export function useSesion() {
    return useContext(ContextoSesion);
}
