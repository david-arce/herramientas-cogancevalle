import { lazy, Suspense, useEffect, useRef } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { irAlLogin } from './api.js';
import Navbar from './componentes/Navbar.jsx';
import ErrorPermiso from './paginas/ErrorPermiso.jsx';
import Login from './paginas/Login.jsx';
import { esPantallaReactPresupuesto } from './paginas/presupuesto/rutas.js';
import { useSesion } from './sesion.jsx';

const Pronosticos = lazy(() => import('./paginas/pronosticos/Pronosticos.jsx'));
const ClientesElanco = lazy(() => import('./paginas/pronosticos/ClientesElanco.jsx'));
const ConfigProveedores = lazy(() => import('./paginas/pronosticos/ConfigProveedores.jsx'));
const AsignarTareas = lazy(() => import('./paginas/conteo/AsignarTareas.jsx'));
const TareasContador = lazy(() => import('./paginas/conteo/TareasContador.jsx'));
const AsignarBodega = lazy(() => import('./paginas/conteo/AsignarBodega.jsx'));
const DepurarConteos = lazy(() => import('./paginas/conteo/DepurarConteos.jsx'));
const DepurarInventario = lazy(() => import('./paginas/conteo/DepurarInventario.jsx'));

// Presupuesto: traen su propio layout (barra lateral de presupuesto, o ninguna en Mi presupuesto).
// [pantalla, permiso]; Django valida lo mismo al cargar la URL y en el API.
const esAprobador = (p) => p.es_aprobador_presupuesto;
const pantalla = (cargar, permiso = esAprobador) => [lazy(cargar), permiso];
const esComercial = (p) => p.puede_presupuesto_comercial;
const comercial = (cargar) => pantalla(cargar, esComercial);
const proyeccion = (ruta) => comercial(() => import('./paginas/presupuesto/comercial/Proyeccion.jsx')
    .then((m) => ({ default: m.pantallaProyeccion(ruta) })));
const cuenta = (clave) => pantalla(() => import('./paginas/presupuesto/cuentas/TablaCuenta.jsx')
    .then((m) => ({ default: m.pantallaCuenta(clave) })));
const PANTALLAS_PRESUPUESTO = {
    '/presupuesto/dashboard/': pantalla(() => import('./paginas/presupuesto/DashboardPresupuestos.jsx')),
    '/presupuesto/mi-presupuesto/': pantalla(() => import('./paginas/presupuesto/MiPresupuesto.jsx'), null),
    // Cuenta 4 / 5: una sola tabla (TablaCuenta.jsx) con la configuración de cada una
    '/presupuesto/cuenta5/': cuenta('cuenta5_base'),
    '/presupuesto/cuenta4/': cuenta('cuenta4_base'),
    '/presupuesto/cuenta5-presupuestado/': cuenta('cuenta5_presupuestado'),
    '/presupuesto/cuenta4-presupuestado/': cuenta('cuenta4_presupuestado'),
    // Presupuesto comercial: los fijos del catálogo + los asignados (puede_entrar en Django)
    '/presupuesto/presupuesto-ventas/': comercial(() => import('./paginas/presupuesto/comercial/InicioComercial.jsx')),
    '/presupuesto/presupuesto-general-ventas/': proyeccion('/presupuesto/presupuesto-general-ventas/'),
    '/presupuesto/presupuesto-centro-ventas/': proyeccion('/presupuesto/presupuesto-centro-ventas/'),
    '/presupuesto/presupuesto-centro-segmento-ventas/': proyeccion('/presupuesto/presupuesto-centro-segmento-ventas/'),
    '/presupuesto/vista-centro-segmento-linea-ventas/': proyeccion('/presupuesto/vista-centro-segmento-linea-ventas/'),
    '/presupuesto/presupuesto-general-costos/': proyeccion('/presupuesto/presupuesto-general-costos/'),
    '/presupuesto/presupuesto-centro-costos/': proyeccion('/presupuesto/presupuesto-centro-costos/'),
    '/presupuesto/presupuesto-centro-segmento-costos/': proyeccion('/presupuesto/presupuesto-centro-segmento-costos/'),
    '/presupuesto/vista-centro-segmento-linea-costos/': proyeccion('/presupuesto/vista-centro-segmento-linea-costos/'),
    '/presupuesto/presupuesto-comercial/': comercial(() => import('./paginas/presupuesto/comercial/PresupuestoComercial.jsx')),
    '/presupuesto/vista-comparativo-anual/': comercial(() => import('./paginas/presupuesto/comercial/ComparativoAnual.jsx')),
    '/presupuesto/vista-importar-ventas/': comercial(() => import('./paginas/presupuesto/comercial/ImportarVentas.jsx')),
    '/presupuesto/ajustes/orden-cuentas/': pantalla(() => import('./paginas/presupuesto/OrdenCuentas.jsx')),
    '/presupuesto/ajustes/cuentas-contables/': pantalla(() => import('./paginas/presupuesto/CuentasContables.jsx')),
    '/presupuesto/ajustes/agrupacion-cuentas/': pantalla(() => import('./paginas/presupuesto/AgrupacionCuentas.jsx')),
    '/presupuesto/ajustes/filas-calculadas/': pantalla(() => import('./paginas/presupuesto/FilasCalculadas.jsx')),
    '/presupuesto/ajustes/plazos-edicion/': pantalla(() => import('./paginas/presupuesto/PlazosEdicion.jsx')),
    '/presupuesto/ajustes/asignaciones/': pantalla(() => import('./paginas/presupuesto/Asignaciones.jsx')),
    '/presupuesto/ajustes/destinos-nomina/': pantalla(() => import('./paginas/presupuesto/DestinosNomina.jsx')),
    // Consolidado, presupuestado y comparativo generales, tabla dinámica y carga de la base consolidada
    '/presupuesto/consolidado/general/': pantalla(() => import('./paginas/presupuesto/consolidado/ConsolidadoGeneral.jsx')),
    '/presupuesto/presupuestado/general/': pantalla(() => import('./paginas/presupuesto/consolidado/PresupuestadoGeneral.jsx')),
    '/presupuesto/comparativo/general/': pantalla(() => import('./paginas/presupuesto/consolidado/ComparativoGeneral.jsx')),
    '/presupuesto/tabla-dinamica/': pantalla(() => import('./paginas/presupuesto/consolidado/TablaDinamica.jsx')),
    '/presupuesto/consolidado-base/carga/': pantalla(() => import('./paginas/presupuesto/consolidado/CargaConsolidadoBase.jsx')),
};

// Presupuesto por área / sede (la grilla) y nómina. Quién entra depende de sus asignaciones:
// lo valida Django al servir la página y en el API, así que aquí basta la sesión.
const PANTALLAS_AREA = {
    '/presupuesto/area/:sede/': lazy(() => import('./paginas/presupuesto/area/RevisionSede.jsx')),
    '/presupuesto/area/:sede/auxiliar/': lazy(() => import('./paginas/presupuesto/area/AuxiliarSede.jsx')),
    '/presupuesto/area/:sede/aprobado/': lazy(() => import('./paginas/presupuesto/area/SoloLecturaSede.jsx')),
    '/presupuesto/area/:sede/enviado/:version/': lazy(() => import('./paginas/presupuesto/area/SoloLecturaSede.jsx')),
    // Nómina: "admin" + quienes la tienen asignada (lo valida Django, igual que las áreas)
    '/presupuesto/nomina/': lazy(() => import('./paginas/presupuesto/nomina/TableroNomina.jsx')),
    '/presupuesto/nomina/:tipo/': lazy(() => import('./paginas/presupuesto/nomina/TablaNomina.jsx')),
};

// Código que puso Django al servir la página (400 = no se pudo, 403 = sin permiso, 404 = no existe, 500 = error).
const ESTADO_SERVIDOR = document.querySelector('meta[name="estado-servidor"]')?.content || '';

/**
 * Ruta que exige sesión y, opcionalmente, un permiso (función sobre `sesion.permisos`).
 * Es solo para la navegación dentro de React: Django valida lo mismo al cargar la URL
 * y en cada endpoint del API.
 */
function Protegida({ permiso, children }) {
    const sesion = useSesion();
    useEffect(() => {
        if (!sesion.autenticado) irAlLogin();
    }, [sesion.autenticado]);
    if (!sesion.autenticado) return null;
    if (permiso && !permiso(sesion.permisos, sesion)) return <ErrorPermiso />;
    return children;
}

function Inicio() {
    const { permisos } = useSesion();
    // Igual que RedireccionContadoresMiddleware: el contador va a sus productos asignados
    if (permisos.es_contador) return <Navigate to="/conteo/lista-tareas/" replace />;
    return (
        <Protegida permiso={(p) => p.ver_pronosticos}>
            <Pronosticos />
        </Protegida>
    );
}

export default function App() {
    const sesion = useSesion();
    const ubicacion = useLocation();
    const primeraUbicacion = useRef(ubicacion.key);
    const errorDelServidor = ['400', '403', '404', '500'].includes(ESTADO_SERVIDOR) && ubicacion.key === primeraUbicacion.current;

    if (sesion.cargando) return null;

    let contenido;
    if (errorDelServidor) {
        contenido = <ErrorPermiso estado={ESTADO_SERVIDOR} />;
    } else {
        contenido = (
            <Suspense fallback={null}>
                <Routes>
                    <Route path="/login/" element={<Login />} />
                    <Route path="/accounts/login/" element={<Login />} />
                    <Route path="/" element={<Inicio />} />
                    <Route path="/clientes-elanco/" element={
                        <Protegida permiso={(p) => p.puede_clientes_elanco}><ClientesElanco /></Protegida>} />
                    <Route path="/config-proveedores/" element={
                        <Protegida permiso={(p) => p.puede_config_proveedores}><ConfigProveedores /></Protegida>} />
                    <Route path="/conteo/asignar-tareas/" element={
                        <Protegida permiso={(p) => p.es_admin_conteo}><AsignarTareas /></Protegida>} />
                    <Route path="/conteo/lista-tareas/" element={
                        <Protegida permiso={(p) => p.ver_tareas}><TareasContador /></Protegida>} />
                    <Route path="/conteo/asignar-bodega-usuarios/" element={
                        <Protegida permiso={(p) => p.es_admin_conteo}><AsignarBodega /></Protegida>} />
                    <Route path="/conteo/depurar-conteos/" element={
                        <Protegida permiso={(p) => p.puede_depurar}><DepurarConteos /></Protegida>} />
                    <Route path="/conteo/depurar-inventario/" element={
                        <Protegida permiso={(p) => p.puede_depurar}><DepurarInventario /></Protegida>} />
                    {Object.entries(PANTALLAS_PRESUPUESTO).map(([ruta, [Pantalla, permiso]]) => (
                        <Route key={ruta} path={ruta} element={<Protegida permiso={permiso}><Pantalla /></Protegida>} />
                    ))}
                    {Object.entries(PANTALLAS_AREA).map(([ruta, Pantalla]) => (
                        <Route key={ruta} path={ruta} element={<Protegida><Pantalla /></Protegida>} />
                    ))}
                    <Route path="*" element={<ErrorPermiso estado="404" mensaje="" />} />
                </Routes>
            </Suspense>
        );
    }

    // Las pantallas de presupuesto en React traen su propia barra lateral, sin la barra superior
    if (!errorDelServidor && (PANTALLAS_PRESUPUESTO[ubicacion.pathname] || esPantallaReactPresupuesto(ubicacion.pathname))) {
        return contenido;
    }

    return (
        <>
            <Navbar />
            <div className="container-xxl">{contenido}</div>
        </>
    );
}
