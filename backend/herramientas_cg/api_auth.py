"""API de autenticación del front en React: sesión de Django + CSRF."""
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.http import JsonResponse
from django.shortcuts import resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from conteoApp.permisos import es_admin_conteo, es_contador, puede_depurar
from presupuestoApp.views_asignaciones import puede_entrar
from presupuestoApp.views_presupuesto_areas import APROBADORES
from pronosticosWebApp.views import puede_cargar_clientes_elanco
from pronosticosWebApp.views_proveedores import puede_configurar_proveedores

from .frontend import cuerpo

MENSAJE_CREDENCIALES = "Su nombre de usuario y contraseña no coinciden. Inténtalo de nuevo."


def permisos_usuario(user):
    """Lo que el front necesita para armar el menú y proteger sus rutas.
    El servidor vuelve a validar cada permiso en su endpoint."""
    return {
        'es_contador': es_contador(user),
        'es_admin_conteo': es_admin_conteo(user),
        'puede_depurar': puede_depurar(user),
        'ver_pronosticos': user.has_perm('pronosticosWebApp.view_demanda'),
        'ver_tareas': user.has_perm('conteoApp.view_tarea'),
        'puede_clientes_elanco': puede_cargar_clientes_elanco(user),
        'puede_config_proveedores': puede_configurar_proveedores(user),
        # Aprobador del presupuesto (admin y NICOLAS): Ajustes y dashboard de presupuesto
        'es_aprobador_presupuesto': user.is_authenticated and user.username in APROBADORES,
        # Presupuesto comercial: los fijos del catálogo + los asignados en Ajustes
        'puede_presupuesto_comercial': puede_entrar(user, 'comercial'),
    }


def datos_usuario(user):
    if not user.is_authenticated:
        return {'autenticado': False}
    return {
        'autenticado': True,
        'usuario': {
            'username': user.username,
            'nombre': user.first_name,
            'apellido': user.last_name,
            'es_superusuario': user.is_superuser,
        },
        'permisos': permisos_usuario(user),
    }


@require_GET
@ensure_csrf_cookie
def me(request):
    return JsonResponse(datos_usuario(request.user))


def destino_seguro(request, siguiente):
    """Igual que LoginView: `next` solo si es del mismo sitio; si no, LOGIN_REDIRECT_URL."""
    if siguiente and url_has_allowed_host_and_scheme(
            siguiente, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return siguiente
    return resolve_url(settings.LOGIN_REDIRECT_URL)


@require_POST
def iniciar_sesion(request):
    datos = cuerpo(request)
    form = AuthenticationForm(request, data={
        'username': datos.get('username', ''),
        'password': datos.get('password', ''),
    })
    if not form.is_valid():
        return JsonResponse({'status': 'error', 'msg': MENSAJE_CREDENCIALES}, status=400)
    login(request, form.get_user())
    return JsonResponse({
        'status': 'ok',
        'redirect': destino_seguro(request, datos.get('next', '')),
        **datos_usuario(request.user),
    })


@require_POST
def cerrar_sesion(request):
    logout(request)
    return JsonResponse({'status': 'ok', 'redirect': resolve_url(settings.LOGOUT_REDIRECT_URL)})
