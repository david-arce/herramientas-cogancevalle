"""
URLs del backend.

Django es solo el backend: las pantallas las sirve el servicio del front (frontend/), que le
pasa a Django el API, las descargas de Excel, /admin/ y /logout/. Las URLs de las pantallas
siguen aquí con su chequeo de permisos (`pantalla_react`), que responde JSON y el front
consulta con /api/pantalla/?ruta=...
La única página HTML de Django que queda es el admin (/admin/).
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
    # ¿Puede el usuario ver esta pantalla? (el chequeo de la vista de esa URL)
    path('api/pantalla/', frontend.api_pantalla, name='api_pantalla'),
    path('', include('pronosticosWebApp.urls')),
    # Pantalla del front (antes el login de django.contrib.auth.urls)
    path('accounts/login/', frontend.pantalla_del_front),
    path('conteo/', include('conteoApp.urls')),
    path('api/conteo/', include('conteoApp.urls_api')),
    path('presupuesto/', include('presupuestoApp.urls')),
    path('api/presupuesto/', include('presupuestoApp.urls_api')),
]
# Errores: JSON en el API; en una descarga abierta por el navegador, la página de error del front
handler403 = 'herramientas_cg.frontend.error_403'
handler404 = 'herramientas_cg.frontend.error_404'
handler500 = 'herramientas_cg.frontend.error_500'
