"""
Front en React servido por Django.

- `spa`: devuelve el index.html de la build de React (frontend/dist). Las vistas de
  página de cada app hacen su chequeo de permisos y luego llaman a `responder_spa`,
  así una URL conserva sus permisos aunque la pantalla ya sea de React.
- Utilidades del API JSON: `api_login_required`, `mensajes_json`, `cuerpo`.
"""
import json
import logging
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.utils.html import escape
from django.views.decorators.csrf import ensure_csrf_cookie

logger = logging.getLogger(__name__)

RUTA_INDEX = Path(settings.BASE_DIR) / 'frontend' / 'dist' / 'index.html'
MARCA_ESTADO = '<meta name="estado-servidor" content="">'

# Si la build no existe (p. ej. en los tests sin `pnpm build`) se sirve una página mínima.
INDEX_SIN_BUILD = (
    '<!doctype html><html lang="es"><head><meta charset="utf-8">'
    f'{MARCA_ESTADO}<title>Herramientas Cogancevalle</title></head>'
    '<body><div id="root"></div>'
    '<noscript>Falta la build del front: ejecuta "pnpm build" en frontend/.</noscript>'
    '</body></html>'
)

_cache_index = None


def _leer_index():
    global _cache_index
    if _cache_index is not None and not settings.DEBUG:
        return _cache_index
    try:
        contenido = RUTA_INDEX.read_text(encoding='utf-8')
    except FileNotFoundError:
        logger.warning("No existe %s: se sirve la página mínima.", RUTA_INDEX)
        contenido = INDEX_SIN_BUILD
    _cache_index = contenido
    return contenido


def responder_spa(request, status=200, mensaje=''):
    """index.html de React. Con status != 200 React muestra la página de error;
    `mensaje` (p. ej. "El plazo para editar … cerró el …") se muestra en ella."""
    html = _leer_index()
    if status != 200:
        metas = f'<meta name="estado-servidor" content="{status}">'
        if mensaje:
            metas += f'<meta name="mensaje-servidor" content="{escape(mensaje)}">'
        html = html.replace(MARCA_ESTADO, metas)
    respuesta = HttpResponse(html, status=status)
    respuesta['Cache-Control'] = 'no-cache'
    return respuesta


@ensure_csrf_cookie
def spa(request, *args, **kwargs):
    """Pantalla de React sin chequeo previo (login, por ejemplo)."""
    return responder_spa(request)


def pantalla_spa(vista):
    """Decorador para vistas de página: hace el chequeo de la vista y sirve React.
    La vista decorada solo debe validar permisos (lanzar PermissionDenied o
    devolver una respuesta propia); si devuelve None se sirve la SPA."""
    @wraps(vista)
    @ensure_csrf_cookie
    def envuelta(request, *args, **kwargs):
        if request.method not in ('GET', 'HEAD'):
            return HttpResponse(status=405)
        respuesta = vista(request, *args, **kwargs)
        return respuesta if respuesta is not None else responder_spa(request)
    return envuelta


def es_api(request):
    return request.path_info.startswith('/api/')


def _pide_json(request):
    return es_api(request) or request.headers.get('x-requested-with') == 'XMLHttpRequest'


def error_403(request, exception=None):
    """handler403: JSON en el API, página de error de React en lo demás."""
    if _pide_json(request):
        return JsonResponse({'status': 'error', 'msg': 'No tienes permiso para realizar esta acción.'},
                            status=403)
    mensaje = str(exception) if exception is not None else ''
    return responder_spa(request, status=403, mensaje=mensaje)


def error_csrf(request, reason=''):
    """CSRF_FAILURE_VIEW: falta o venció el token CSRF. Solo pasa en peticiones que cambian datos
    (POST, PUT, DELETE…), que hace siempre la pantalla con fetch: JSON en vez de la página HTML de
    Django, para que la pantalla muestre el aviso."""
    logger.warning("CSRF rechazado en %s %s: %s", request.method, request.path, reason)
    mensaje = 'La página quedó desactualizada: recárgala e inténtalo de nuevo.'
    # "msg" lo leen las pantallas de React; "error", los JS clásicos (tabla_dinamica.js…)
    return JsonResponse({'status': 'error', 'success': False, 'msg': mensaje, 'error': mensaje}, status=403)


def error_404(request, exception=None):
    """handler404 (solo con DEBUG=False): JSON en el API, página de error de React en lo demás.
    No se muestra el texto de la excepción: puede traer detalles internos."""
    if _pide_json(request):
        return JsonResponse({'status': 'error', 'msg': 'No se encontró lo que buscas.'}, status=404)
    return responder_spa(request, status=404)


def error_500(request):
    """handler500 (solo con DEBUG=False): igual que el 404. Si ni siquiera se puede servir la
    página de React, un texto simple (este handler no debe fallar)."""
    if _pide_json(request):
        return JsonResponse({'status': 'error', 'msg': 'Ocurrió un error en el servidor.'}, status=500)
    try:
        return responder_spa(request, status=500)
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo servir la página de error 500 de React")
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
