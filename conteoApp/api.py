"""
API JSON de conteo para las pantallas de React.

Usa la misma lógica de views.py (asignar, exportar, actualizar conteo, depurar) y los
mismos permisos: USUARIOS_ADMIN para asignar y mover usuarios, conteoApp.view_tarea
para el contador y puede_depurar (solo "admin") para depurar.
"""
import datetime
import logging

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.formats import localize
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from herramientas_cg.frontend import (
    api_login_required, api_permission_required, mensajes_json,
)

from . import depuracion
from .models import Tarea, User, UserCity
from .permisos import USUARIOS_ADMIN, puede_depurar
from .views import (
    BODEGA_ALMACEN_POR_CIUDAD, BODEGA_CONTEO_EXTRA, MAX_CORTES_MANUALES, TEXTO_CONFIRMACION,
    _actualizar_conteo, _asignar, _ciudad_usuario, _exportar, _ids_validos, _inventario_disponible,
    _resolver_consulta, _seleccion_inventario, get_fecha_asignar,
)

logger = logging.getLogger(__name__)


def _solo_admin_conteo(request):
    if request.user.username not in USUARIOS_ADMIN:
        raise PermissionDenied("No tienes permiso para acceder a esta vista.")


def _solo_depuracion(request):
    if not puede_depurar(request.user):
        raise PermissionDenied("No tienes permiso para acceder a esta vista.")


def _error(request, status=400):
    return JsonResponse({'status': 'error', 'mensajes': mensajes_json(request)}, status=status)


def _fecha(valor):
    return valor.strftime('%d/%m/%Y') if valor else ''


def _fecha_hora(valor):
    if not valor:
        return ''
    if timezone.is_aware(valor):
        valor = timezone.localtime(valor)
    return valor.strftime('%d/%m/%Y %H:%M')


TAREA_ADMIN = ('id', 'marca_nom', 'sku', 'sku_nom', 'lpt', 'inventario', 'conteo', 'vlr_unit',
               'diferencia', 'consolidado', 'observacion', 'verificado')
TAREA_CONTADOR = ('id', 'marca_nom', 'sku', 'sku_nom', 'lpt', 'conteo', 'observacion')


def _tareas_json(tareas):
    """None = no se hizo ninguna consulta; [] = consulta sin resultados."""
    if tareas is None:
        return None
    if isinstance(tareas, list):
        return tareas
    filas = list(tareas.values(*TAREA_ADMIN))
    for fila in filas:
        # Como en la plantilla: decimales con el formato local (1500,50)
        fila['vlr_unit'] = localize(fila['vlr_unit'])
        fila['consolidado'] = localize(fila['consolidado'])
    return filas


def _usuario_resumen(fila):
    return {
        'id': fila.get('usuario__id'),
        'username': fila.get('usuario__username'),
        'nombre': fila.get('usuario__first_name'),
        'apellido': fila.get('usuario__last_name'),
        'total_tareas': fila['total_tareas'],
    }


# ─────────────────────────────────────────────────────────────────────────────
# Panel de asignación
# ─────────────────────────────────────────────────────────────────────────────
@require_GET
@api_login_required
def asignar(request):
    """Datos del panel. Acepta los mismos parámetros de consulta que la pantalla
    anterior (filter_users, filter_all_users, view_user_tasks, view_all_user_tasks,
    view_all_tasks, ver_no_verificados, usuarios, fecha_asignacion, tipo_bodega...)."""
    _solo_admin_conteo(request)
    ciudad = _ciudad_usuario(request.user)

    consulta = _resolver_consulta(request, ciudad)
    if isinstance(consulta, HttpResponse):  # faltan datos: mensaje de error
        return _error(request)
    tareas, cant_tareas_por_usuario, mostrar_exportar_todo, tipo_bodega_actual = consulta

    hoy = datetime.date.today()
    fecha_asignar = get_fecha_asignar()
    bodega = BODEGA_ALMACEN_POR_CIUDAD.get(ciudad, '')

    resumen = (
        Tarea.objects
        .filter(fecha_asignacion=hoy, usuario__usercity__ciudad=ciudad, tipo_bodega__in=['0101', BODEGA_CONTEO_EXTRA])
        .values('tipo_bodega', 'usuario__id', 'usuario__username', 'usuario__first_name', 'usuario__last_name')
        .annotate(total_tareas=Count('id'))
        .order_by('usuario__first_name', 'usuario__last_name', 'usuario__id')
    )
    almacen = [_usuario_resumen(r) for r in resumen if r['tipo_bodega'] == '0101']
    bodega_extra = [_usuario_resumen(r) for r in resumen if r['tipo_bodega'] == BODEGA_CONTEO_EXTRA]

    usuarios = (
        User.objects.exclude(username="admin")
        .filter(usercity__ciudad=ciudad, is_active=True)
        .order_by('first_name', 'last_name')
        .values('id', 'first_name', 'last_name')
    )

    total_hoy_almacen = _inventario_disponible(bodega, [fecha_asignar]).count() if bodega else 0
    total_hoy_bodega = (
        _inventario_disponible(BODEGA_CONTEO_EXTRA, [fecha_asignar]).count() if ciudad == 'Tulua' else 0
    )

    return JsonResponse({
        'ciudad': ciudad,
        'fecha_asignar': datetime.datetime.strptime(fecha_asignar, "%Y%m%d").strftime("%Y-%m-%d"),
        'usuarios': [{'id': u['id'], 'nombre': u['first_name'], 'apellido': u['last_name']} for u in usuarios],
        'almacen': {
            'usuarios': almacen,
            'total_tareas': sum(u['total_tareas'] for u in almacen),
            'total_disponibles': total_hoy_almacen,
        },
        'bodega': {
            'usuarios': bodega_extra,
            'total_tareas': sum(u['total_tareas'] for u in bodega_extra),
            'total_disponibles': total_hoy_bodega,
        },
        'tareas': _tareas_json(tareas),
        'cant_tareas_por_usuario': [_usuario_resumen(r) for r in cant_tareas_por_usuario],
        'mostrar_exportar_todo': mostrar_exportar_todo,
        'tipo_bodega_actual': tipo_bodega_actual,
        'mensajes': mensajes_json(request),
    })


@require_POST
@api_login_required
def asignar_accion(request):
    """accion=asignar (usuarios, fechas_venta) o accion=eliminar (las tareas de hoy de la sede)."""
    _solo_admin_conteo(request)
    ciudad = _ciudad_usuario(request.user)
    accion = request.POST.get('accion')
    if accion == 'asignar':
        _asignar(request, ciudad)
    elif accion == 'eliminar':
        usuarios_sede = User.objects.filter(usercity__ciudad=ciudad)
        Tarea.objects.filter(usuario__in=usuarios_sede, fecha_asignacion=datetime.date.today()).delete()
    else:
        return JsonResponse({'status': 'error', 'mensajes': [{'nivel': 'error', 'texto': 'Acción no válida.'}]},
                            status=400)
    return JsonResponse({'status': 'ok', 'mensajes': mensajes_json(request)})


@require_POST
@api_login_required
def exportar(request):
    """Excel de la última consulta mostrada (todo o solo diferencias)."""
    _solo_admin_conteo(request)
    respuesta = _exportar(request, solo_diferencias=request.POST.get('solo_diferencias') == '1')
    if respuesta.status_code != 200:  # no había nada que exportar
        return JsonResponse({'status': 'vacio', 'mensajes': [
            {'nivel': 'info', 'texto': 'No hay tareas para exportar en la consulta actual.'}]})
    return respuesta


# ─────────────────────────────────────────────────────────────────────────────
# Contador
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(['GET', 'POST'])
@api_permission_required('conteoApp.view_tarea')
def tareas_contador(request):
    """GET: tareas de hoy por contar. POST: guarda conteo_<id> / observacion_<id>."""
    ciudad = _ciudad_usuario(request.user, default=None)
    bodega = BODEGA_ALMACEN_POR_CIUDAD.get(ciudad, '')
    hoy = datetime.date.today()

    def tareas_activas():
        return (
            Tarea.objects.filter(usuario=request.user, fecha_asignacion=hoy, activo=True)
            .order_by('tipo_bodega', 'marca_nom', 'sku', 'id')
        )

    if request.method == 'POST':
        tareas = list(tareas_activas()) if bodega else []
        resultado = _actualizar_conteo(request, tareas, hoy)
        if resultado is not None:  # error
            return JsonResponse(resultado)

    # Al recargar no reaparecen las filas ya cuadradas (diferencia 0).
    tareas = list(tareas_activas().exclude(diferencia=0).values(*TAREA_CONTADOR)) if bodega else []
    return JsonResponse({'status': 'ok', 'tareas': tareas})


# ─────────────────────────────────────────────────────────────────────────────
# Asignar usuarios a Almacén / Bodega
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(['GET', 'POST'])
@api_login_required
def bodega_usuarios(request):
    _solo_admin_conteo(request)
    ciudad = _ciudad_usuario(request.user)

    if request.method == 'POST':
        destino = request.POST.get('destino')  # '0101' o '0105'
        if destino not in ('0101', BODEGA_CONTEO_EXTRA):
            return JsonResponse({'status': 'error', 'msg': 'Destino inválido.'}, status=400)
        user_ids = _ids_validos(request.POST.getlist('usuarios'))
        actualizados = UserCity.objects.filter(user__id__in=user_ids, ciudad=ciudad).update(bodega_asignada=destino)
        return JsonResponse({'status': 'ok', 'actualizados': actualizados})

    def lista(bodega_asignada):
        return [
            {'id': uc.user.id, 'nombre': uc.user.first_name, 'apellido': uc.user.last_name}
            for uc in UserCity.objects.filter(ciudad=ciudad, bodega_asignada=bodega_asignada, user__is_active=True)
            .exclude(user__username="admin").select_related('user').order_by('user__first_name', 'user__last_name')
        ]

    return JsonResponse({'ciudad': ciudad, 'almacen': lista('0101'), 'bodega': lista(BODEGA_CONTEO_EXTRA)})


# ─────────────────────────────────────────────────────────────────────────────
# Depuración (solo "admin")
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(['GET', 'POST'])
@api_login_required
def depurar_conteos(request):
    """GET: rango y meses (y la revisión si viene ?revisar=1&meses=AAAA-MM).
    POST: meses + confirmacion=ELIMINAR."""
    _solo_depuracion(request)

    if request.method == 'POST':
        meses = depuracion.parse_meses(request.POST.getlist('meses'))
        if not meses:
            messages.error(request, "Selecciona al menos un mes válido.")
            return _error(request)
        if request.POST.get('confirmacion', '').strip().upper() != TEXTO_CONFIRMACION:
            messages.error(request, f'Para eliminar escribe "{TEXTO_CONFIRMACION}" en el campo de confirmación.')
            return _error(request)
        try:
            resultado = depuracion.ejecutar(meses)
        except Exception:
            logger.exception("Error al depurar conteos")
            messages.error(request, "No se pudo eliminar. No se borró nada.")
            return _error(request, status=500)
        nombres = ', '.join(depuracion.nombre_mes(m) for m in meses)
        logger.warning("Depuración de conteos por %s: meses=%s tareas=%s",
                       request.user.username, nombres, resultado['tareas'])
        miles = f"{resultado['tareas']:,}".replace(',', '.')
        messages.success(request, f"Se eliminaron {miles} tareas ({nombres}).")
        return JsonResponse({'status': 'ok', 'mensajes': mensajes_json(request)})

    rango, meses = depuracion.resumen_general()
    plan = None
    if 'revisar' in request.GET:
        seleccion = depuracion.parse_meses(request.GET.getlist('meses'))
        if not seleccion:
            messages.error(request, "Selecciona al menos un mes para revisar.")
            return _error(request)
        plan = depuracion.planificar(seleccion)
        plan = {
            'tareas': plan['tareas'],
            'nombres': [depuracion.nombre_mes(m) for m in seleccion],
            'claves': [m.strftime('%Y-%m') for m in seleccion],
        }

    return JsonResponse({
        'rango': {'total': rango['total'], 'desde': _fecha(rango['desde']), 'hasta': _fecha(rango['hasta'])},
        'meses': [{**m, 'desde': _fecha(m['desde']), 'hasta': _fecha(m['hasta'])} for m in meses],
        'plan': plan,
        'texto_confirmacion': TEXTO_CONFIRMACION,
        'mensajes': mensajes_json(request),
    })


@require_http_methods(['GET', 'POST'])
@api_login_required
def depurar_inventario(request):
    """GET: filas por corte y bodega (?bod=&hasta=), revisión (?revisar=1&todos=1 o
    &grupos=...) y detalle de un corte (?ver=bod|corte&page=). POST: elimina."""
    _solo_depuracion(request)

    if request.method == 'POST':
        sel = _seleccion_inventario(request.POST)
        if request.POST.get('confirmacion', '').strip().upper() != TEXTO_CONFIRMACION:
            messages.error(request, f'Para eliminar escribe "{TEXTO_CONFIRMACION}" en el campo de confirmación.')
            return _error(request)
        try:
            resultado = depuracion.ejecutar_inventario(sel)
        except Exception:
            logger.exception("Error al depurar inventario")
            messages.error(request, "No se pudo eliminar. No se borró nada.")
            return _error(request, status=500)
        if not resultado['n_grupos']:
            messages.error(request, "Selecciona al menos un corte válido (el corte más reciente no se puede eliminar).")
            return _error(request)
        logger.warning(
            "Depuración de inventario por %s: todos=%s bod=%s hasta=%s cortes=%s filas=%s",
            request.user.username, sel['todos'], sel['bod'], sel['hasta'], resultado['n_grupos'],
            resultado['inventario'])
        messages.success(request, f"Se eliminaron {resultado['inventario']:,} filas de inventario.".replace(',', '.'))
        return JsonResponse({'status': 'ok', 'mensajes': mensajes_json(request)})

    sel = _seleccion_inventario(request.GET)
    total, grupos = depuracion.resumen_inventario(sel['bod'], sel['hasta'])
    datos = {
        'total': total,
        'grupos': [
            {'clave': g['clave'], 'bod': g['bod'], 'bod_nom': g['bod_nom'], 'filas': g['filas'],
             'reciente': g['reciente'], 'fecha_corte': _fecha_hora(g['fecha_corte'])}
            for g in grupos
        ],
        'bodegas': depuracion.bodegas_inventario(),
        'bod_filtro': sel['bod'] or '',
        'hasta_filtro': sel['hasta'].isoformat() if sel['hasta'] else '',
        'texto_confirmacion': TEXTO_CONFIRMACION,
        'max_manual': MAX_CORTES_MANUALES,
        'plan': None,
        'detalle': None,
    }

    if 'revisar' in request.GET:
        plan = depuracion.planificar_inventario(sel)
        if not plan['n_grupos']:
            messages.error(request, "Selecciona al menos un corte válido (el corte más reciente no se puede eliminar).")
            return _error(request)
        datos['plan'] = {**plan, 'todos': sel['todos'], 'claves': [] if sel['todos'] else sel['claves']}

    ver = request.GET.get('ver')
    grupo = depuracion.parse_grupo(ver) if ver else None
    if grupo:
        pagina = Paginator(depuracion.filas_grupo(*grupo), 100).get_page(request.GET.get('page'))
        datos['detalle'] = {
            'bod': grupo[0],
            'corte': _fecha_hora(grupo[1]),
            'clave': ver,
            'total': pagina.paginator.count,
            'pagina': pagina.number,
            'paginas': pagina.paginator.num_pages,
            'filas': [
                {'marca_nom': f.marca_nom, 'sku': f.sku, 'sku_nom': f.sku_nom, 'lpt': f.lpt,
                 'inv_saldo': f.inv_saldo, 'vlr_unit': localize(f.vlr_unit)}
                for f in pagina
            ],
        }

    datos['mensajes'] = mensajes_json(request)
    return JsonResponse(datos)
