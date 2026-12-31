"""
Django es solo el backend: el front (React, carpeta frontend/ del repositorio) es otro servicio.

El servicio del front sirve las pantallas y le pasa a Django todo lo demás (el API, las
descargas de Excel, /admin/ y /logout/), así que el navegador ve un solo dominio.

- `pantalla_react`: decorador de las vistas de pantalla. Cada pantalla de React conserva en
  Django su URL y su chequeo de permisos, pero Django ya no devuelve HTML: responde JSON
  (`{"ok": true}`, `{"ok": true, "redirect": url}` o un 401/403/404 con el motivo). El front
  lo pregunta al abrir la pantalla con `GET /api/pantalla/?ruta=<ruta>` (`api_pantalla`).
- Errores: JSON en el API; en lo que el navegador abre directamente en Django (descargas),
  redirección a la página de error del front (/error/<estado>/?mensaje=...).
- Utilidades del API JSON: `api_login_required`, `mensajes_json`, `cuerpo`.
"""
import json
import logging
from functools import wraps
from urllib.parse import urlencode, urlsplit

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.middleware.common import CommonMiddleware
from django.urls import Resolver404, resolve
from django.views.decorators.csrf import ensure_csrf_cookie

logger = logging.getLogger(__name__)

MENSAJE_SIN_PERMISO = 'No tienes autorización para ver esta página'
MENSAJE_SIN_SESION = 'Tu sesión terminó: vuelve a iniciar sesión.'


def es_api(request):
    return request.path_info.startswith('/api/')


def _pide_json(request):
    return es_api(request) or request.headers.get('x-requested-with') == 'XMLHttpRequest'


def _es_navegacion(request):
    """¿El navegador abrió la URL como página (una descarga desde un enlace)? Entonces un error
    se muestra en la página de error del front; en cualquier otro caso, JSON con el código."""
    return not _pide_json(request) and 'text/html' in request.headers.get('accept', '')


def _json(datos, status=200):
    return JsonResponse(datos, status=status, json_dumps_params={'ensure_ascii': False})


# ─────────────────────────────────────────────────────────────────────────────
# Pantallas de React: chequeo de permisos en JSON
# ─────────────────────────────────────────────────────────────────────────────
def _resultado_pantalla(vista, request, *args, **kwargs):
    if not request.user.is_authenticated:
        return _json({'status': 'error', 'msg': MENSAJE_SIN_SESION}, status=401)
    try:
        respuesta = vista(request, *args, **kwargs)
    except PermissionDenied as error:
        return _json({'status': 'error', 'msg': str(error) or MENSAJE_SIN_PERMISO}, status=403)
    except Http404:
        return _json({'status': 'error', 'msg': 'La página que buscas no existe.'}, status=404)
    if respuesta is None:
        return _json({'ok': True})
    if 300 <= respuesta.status_code < 400:
        # p. ej. /conteo/ lleva a la pantalla que le toca al usuario
        return _json({'ok': True, 'redirect': respuesta['Location']})
    if respuesta.get('Content-Type', '').startswith('application/json'):
        return respuesta
    return _json({'ok': respuesta.status_code < 400}, status=respuesta.status_code)


def pantalla_react(vista):
    """Decorador para las vistas de pantalla: la vista solo valida permisos (lanza
    PermissionDenied / Http404, redirige, o devuelve None si se puede ver) y el resultado
    va en JSON. Sin sesión: 401."""
    @wraps(vista)
    @ensure_csrf_cookie   # la pantalla hará POST con el token
    def envuelta(request, *args, **kwargs):
        if request.method not in ('GET', 'HEAD'):
            return _json({'status': 'error', 'msg': 'Método no permitido'}, status=405)
        return _resultado_pantalla(vista, request, *args, **kwargs)
    envuelta.es_pantalla = True
    return envuelta


@ensure_csrf_cookie
def api_pantalla(request):
    """GET /api/pantalla/?ruta=/presupuesto/area/gh/ → el chequeo de esa pantalla (ver pantalla_react)."""
    ruta = urlsplit(request.GET.get('ruta', '')).path
    if not ruta.startswith('/'):
        return _json({'status': 'error', 'msg': 'Falta la ruta de la pantalla.'}, status=400)
    try:
        coincidencia = resolve(ruta)
    except Resolver404:
        coincidencia = None
    if coincidencia is None or not getattr(coincidencia.func, 'es_pantalla', False):
        return _json({'status': 'error', 'msg': 'La página que buscas no existe.'}, status=404)
    return coincidencia.func(request, *coincidencia.args, **coincidencia.kwargs)


def pantalla_del_front(request, *args, **kwargs):
    """URL que solo existe para que Django la conozca (p. ej. 'login', el LOGIN_URL de los
    redirect_to_login): la pantalla la sirve el front, nunca llega aquí por el proxy."""
    return JsonResponse({'status': 'error', 'msg': 'Esta pantalla la sirve el front.'}, status=404)


# ─────────────────────────────────────────────────────────────────────────────
# Errores
# ─────────────────────────────────────────────────────────────────────────────
def url_error(estado, mensaje=''):
    """Página de error del front (ErrorPermiso)."""
    return f'/error/{estado}/' + (f'?{urlencode({"mensaje": mensaje})}' if mensaje else '')


def responder_error(request, estado, mensaje=''):
    """Error de algo que no es el API (p. ej. una descarga): si el navegador la abrió como página,
    lo lleva a la página de error del front con el motivo; si no, JSON con el código."""
    if _es_navegacion(request):
        return HttpResponseRedirect(url_error(estado, mensaje))
    return _json({'status': 'error', 'success': False, 'msg': mensaje}, status=estado)


def error_403(request, exception=None):
    """handler403: JSON en el API; si el navegador abrió la URL (una descarga), la página de error."""
    if _pide_json(request):
        return _json({'status': 'error', 'msg': 'No tienes permiso para realizar esta acción.'}, status=403)
    return responder_error(request, 403, str(exception) if exception is not None else MENSAJE_SIN_PERMISO)


def error_csrf(request, reason=''):
    """CSRF_FAILURE_VIEW: falta o venció el token CSRF. Solo pasa en peticiones que cambian datos
    (POST, PUT, DELETE…), que hace siempre la pantalla con fetch: JSON para que la muestre."""
    logger.warning("CSRF rechazado en %s %s: %s", request.method, request.path, reason)
    mensaje = 'La página quedó desactualizada: recárgala e inténtalo de nuevo.'
    # "msg" lo leen las pantallas de React; "error", los módulos de frontend/src/paginas/presupuesto/scripts
    return JsonResponse({'status': 'error', 'success': False, 'msg': mensaje, 'error': mensaje}, status=403)


def error_404(request, exception=None):
    """handler404 (solo con DEBUG=False). No se muestra el texto de la excepción: puede traer
    detalles internos."""
    if CommonMiddleware(lambda _: None).should_redirect_with_slash(request):
        # Solo falta la "/" final (/presupuesto/dashboard, /admin): un 404 de verdad, porque
        # CommonMiddleware (APPEND_SLASH) solo agrega la "/" si la respuesta tiene ese código
        return _json({'status': 'error', 'msg': 'No se encontró lo que buscas.'}, status=404)
    return responder_error(request, 404, '' if _es_navegacion(request) else 'No se encontró lo que buscas.')


def error_500(request):
    """handler500 (solo con DEBUG=False). No debe fallar."""
    try:
        return responder_error(request, 500, '' if _es_navegacion(request) else 'Ocurrió un error en el servidor.')
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo redirigir a la página de error 500")
        return HttpResponse('Ocurrió un error en el servidor.', status=500, content_type='text/plain; charset=utf-8')


# ─────────────────────────────────────────────────────────────────────────────
# API JSON
# ─────────────────────────────────────────────────────────────────────────────
def api_login_required(vista):
    """Como login_required, pero responde 401 en JSON en vez de redirigir al login."""
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'status': 'error', 'msg': 'Tu sesión terminó: vuelve a iniciar sesión.'},
                                status=401)
        return vista(request, *args, **kwargs)
    return envuelta


def api_permission_required(permiso):
    """Como permission_required(..., raise_exception=True) para el API."""
    def decorador(vista):
        @wraps(vista)
        @api_login_required
        def envuelta(request, *args, **kwargs):
            if not request.user.has_perm(permiso):
                raise PermissionDenied
            return vista(request, *args, **kwargs)
        return envuelta
    return decorador


def mensajes_json(request):
    """Mensajes del framework `messages` como lista para el front (y los consume)."""
    return [{'nivel': m.level_tag or 'info', 'texto': str(m)} for m in messages.get_messages(request)]


def cuerpo(request):
    """Datos de la petición: JSON o formulario."""
    if request.content_type == 'application/json':
        try:
            return json.loads(request.body or b'{}')
        except ValueError:
            return {}
    return request.POST
