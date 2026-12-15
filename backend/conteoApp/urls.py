from django.urls import path
from . import views

urlpatterns = [
    path('', views.conteo, name='conteo'),
    # Pantallas (React). Cada vista valida permisos y sirve la SPA.
    path('asignar-tareas/', views.asignar_tareas, name='asignar_tareas'),
    path('lista-tareas/', views.lista_tareas, name='lista_tareas'),
    path('asignar-bodega-usuarios/', views.asignar_bodega_usuarios, name='asignar_bodega_usuarios'),
    path('depurar-conteos/', views.depurar_conteos, name='depurar_conteos'),
    path('depurar-inventario/', views.depurar_inventario, name='depurar_inventario'),
    path('toggle-verificado/', views.toggle_verificado, name='toggle_verificado'),

]
