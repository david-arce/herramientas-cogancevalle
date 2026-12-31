from django.contrib.auth import views as auth_views
from django.urls import path
from pronosticosWebApp import views, views_proveedores
from herramientas_cg import frontend

urlpatterns = [
    # Pantallas (React). Cada vista valida permisos y sirve la SPA.
    path('', views.dashboard, name='dashboard'),
    # Pantalla del front; Django solo necesita el nombre (LOGIN_URL de redirect_to_login)
    path('login/', frontend.pantalla_del_front, name='login'),
    path('clientes-elanco/', views.clientes_elanco, name='clientes_elanco'),  # solo admin y EVO
    path('config-proveedores/', views_proveedores.config_proveedores, name='config_proveedores'),  # solo admin y EVO

    # Cerrar sesión desde las pantallas de presupuesto que siguen en Django (formulario POST)
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),

    # API JSON de pronósticos
    path('api/pronosticos/contexto/', views.api_contexto, name='api_pronosticos_contexto'),
    path('api/pronosticos/clientes-elanco/', views.api_clientes_elanco, name='api_clientes_elanco'),
    path('api/pronosticos/config-proveedores/', views_proveedores.api_config_proveedores,
         name='api_config_proveedores'),
    path('lista/', views.demanda, name='lista'),
    path('chart/', views.get_chart, name='chart'),
    path('send_data/', views.send_data, name='send_data'),
    path('traslados_resumen_json/', views.traslados_resumen_json, name='traslados_resumen_json'),
    path('config_proveedor_sku/', views.config_proveedor_sku_json, name='config_proveedor_sku'),

    # Descargas de Excel
    path('export-elanco/', views.export_elanco, name='export_elanco'),
    path('clientes-elanco/plantilla/', views.plantilla_clientes_elanco, name='plantilla_clientes_elanco'),
    path('config-proveedores/plantilla/', views_proveedores.plantilla_config_proveedores,
         name='plantilla_config_proveedores'),
    path('config-proveedores/exportar/', views_proveedores.exportar_config_proveedores,
         name='exportar_config_proveedores'),
]
