"""API JSON de conteo (montada en /api/conteo/)."""
from django.urls import path

from . import api

urlpatterns = [
    path('asignar/', api.asignar, name='api_conteo_asignar'),
    path('asignar/accion/', api.asignar_accion, name='api_conteo_asignar_accion'),
    path('asignar/exportar/', api.exportar, name='api_conteo_exportar'),
    path('tareas/', api.tareas_contador, name='api_conteo_tareas'),
    path('bodega-usuarios/', api.bodega_usuarios, name='api_conteo_bodega_usuarios'),
    path('depurar-conteos/', api.depurar_conteos, name='api_conteo_depurar_conteos'),
    path('depurar-inventario/', api.depurar_inventario, name='api_conteo_depurar_inventario'),

]
