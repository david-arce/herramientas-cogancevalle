"""API JSON de presupuesto para las pantallas de React (montada en /api/presupuesto/).

Las acciones que ya respondían JSON (guardar_asignacion, guardar_agrupacion_cuenta,
listar_orden_cuentas…) siguen en presupuestoApp/urls.py con su URL de siempre.
"""
from django.urls import path

from . import views as v
from . import views_agrupaciones as vag
from . import views_asignaciones as va
from . import views_nomina as vn
from . import views_presupuesto_areas as vpa
from . import views_subtotales as vsub

urlpatterns = [
    path('dashboard/', v.api_dashboard_presupuesto, name='api_dashboard_presupuesto'),
    path('mi-presupuesto/', va.api_mi_presupuesto, name='api_mi_presupuesto'),
    path('comercial/', v.api_comercial, name='api_comercial'),
    # Presupuesto por área / sede (la grilla)
    path('area/<str:sede>/auxiliar/', vpa.api_auxiliar_sede, name='api_auxiliar_sede'),
    path('area/<str:sede>/revision/', vpa.api_revision_sede, name='api_revision_sede'),
    path('area/<str:sede>/aprobado/', vpa.api_aprobado_sede, name='api_aprobado_sede'),
    path('area/<str:sede>/enviado/<int:version>/', vpa.api_enviado_sede, name='api_enviado_sede'),
    # Nómina: tablero y tabla de cada concepto ("todos" = consolidado)
    path('nomina/', vn.api_tablero_nomina, name='api_tablero_nomina'),
    path('nomina/<slug:tipo>/', vn.api_tabla_nomina, name='api_tabla_nomina'),
    # Pantallas del aprobador: consolidado-general, presupuestado-general, comparativo-general,
    # carga-consolidado-base y tabla-dinamica (lo que antes ponía la plantilla)
    path('consolidado/<slug:pantalla>/', v.api_pantalla_consolidado, name='api_pantalla_consolidado'),
    path('ajustes/plazos-edicion/', vpa.api_plazos_edicion, name='api_plazos_edicion'),
    path('ajustes/destinos-nomina/', vpa.api_destinos_nomina, name='api_destinos_nomina'),
    path('ajustes/asignaciones/', va.api_asignaciones, name='api_asignaciones'),
    path('ajustes/agrupacion-cuentas/', vag.api_agrupacion_cuentas, name='api_agrupacion_cuentas'),
    path('ajustes/filas-calculadas/', vsub.api_filas_calculadas, name='api_filas_calculadas'),
]
