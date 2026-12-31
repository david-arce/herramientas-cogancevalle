from django.urls import path
from bot_bd import views

urlpatterns = [
    path('config-proveedores/', views.cargar_config_proveedores, name='cargar_config_proveedores'),
    path('config-proveedores/plantilla/', views.descargar_plantilla_config_proveedores, name='descargar_plantilla_config_proveedores'),
]