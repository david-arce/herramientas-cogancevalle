"""
URLs del proyecto.

Todas las pantallas son de React (frontend/): Django sirve la SPA en las mismas URLs de
siempre (cada vista valida sus permisos), los datos por JSON y las descargas de Excel.
Las únicas páginas HTML de Django que quedan son las del admin (/admin/).
"""
from django.contrib import admin
from django.urls import path, include

from . import api_auth, frontend

urlpatterns = [
    path('admin/', admin.site.urls),
    # API de autenticación (sesión de Django + CSRF)
    path('api/auth/me/', api_auth.me, name='api_me'),
    path('api/auth/login/', api_auth.iniciar_sesion, name='api_login'),
    path('api/auth/logout/', api_auth.cerrar_sesion, name='api_logout'),
    path('', include('pronosticosWebApp.urls')),
    # El login de /accounts/ también es la pantalla de React (antes: registration/login.html).
    # El resto de django.contrib.auth.urls (cambio y recuperación de contraseña) se quitó:
    # el front no lo usa y mostraba las plantillas del admin.
    path('accounts/login/', frontend.spa),
    path('conteo/', include('conteoApp.urls')),
    path('api/conteo/', include('conteoApp.urls_api')),
    path('presupuesto/', include('presupuestoApp.urls')),
    path('api/presupuesto/', include('presupuestoApp.urls_api')),
]
# Errores 403: JSON en el API, página de error de React en las pantallas
handler403 = 'herramientas_cg.frontend.error_403'
handler404 = 'herramientas_cg.frontend.error_404'
handler500 = 'herramientas_cg.frontend.error_500'
