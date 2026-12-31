"""
URL única de presupuesto + asignación de presupuestos por usuario.

  /mi-presupuesto/
      La ÚNICA URL que se le comparte a todos. Según quién inicie sesión:
        · aprobador                   -> dashboard de presupuestos
        · un presupuesto asignado     -> directo a su plantilla
        · varios / plazo cerrado      -> pantalla para elegir (o consultar)
        · ninguno                     -> aviso: pídele al administrador que te asigne

  Ajustes → Asignación de presupuestos  (solo el aprobador)
      Lista los usuarios y los presupuestos y permite asignar / quitar.

Las asignaciones viven en la tabla presupuesto_asignacion (AsignacionPresupuesto)
y son también las que dan permiso de entrar a cada presupuesto.
"""
import json
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from herramientas_cg.frontend import api_login_required, pantalla_react

from .models_presupuesto import AsignacionPresupuesto, tiene_asignacion
from .decoradores import requiere_sesion
from .views_presupuesto_areas import (
    APROBADORES, SEDE_CONFIG, _es_aprobador, fecha_limite_edicion, solo_aprobador,
)

# ---------------------------------------------------------------------------
# Catálogo de presupuestos que se pueden asignar
# ---------------------------------------------------------------------------
# clave -> label, grupo, a dónde lleva y quién entra siempre (sin asignación).
# Las áreas salen de SEDE_CONFIG: un área nueva aparece aquí sola.
GRUPO_AREAS = "Presupuesto por área"
GRUPO_OTROS = "Otros presupuestos"


def _catalogo():
    catalogo = {}
    for clave, config in sorted(SEDE_CONFIG.items(), key=lambda kv: kv[1]["label"]):
        catalogo[clave] = {
            "label": config["label"],
            "grupo": GRUPO_AREAS,
            "url": ("tabla_auxiliar_sede", [clave]),
            "siempre": set(APROBADORES),
            "es_area": True,
        }
    catalogo["nomina"] = {
        "label": "Nómina", "grupo": GRUPO_OTROS,
        "url": ("presupuestoNomina", []), "siempre": {"admin"}, "es_area": False,
    }
    catalogo["comercial"] = {
        "label": "Comercial (ventas)", "grupo": GRUPO_OTROS,
        "url": ("baseComercial", []), "siempre": {"admin"}, "es_area": False,
    }
    return catalogo


PRESUPUESTOS_ASIGNABLES = _catalogo()


def puede_entrar(usuario, presupuesto):
    """Permiso de entrar a un presupuesto: los fijos del catálogo + los asignados."""
    info = PRESUPUESTOS_ASIGNABLES[presupuesto]
    return bool(usuario.is_authenticated and (
        usuario.username in info["siempre"] or tiene_asignacion(usuario, presupuesto)
    ))


def solo_presupuesto(request, presupuesto):
    """Para las páginas de React (con @pantalla_react): sin permiso → 403 (PermissionDenied)."""
    if not puede_entrar(request.user, presupuesto):
        raise PermissionDenied("No tienes permisos para acceder a esta página.")


def _espera_json(request):
    """Petición hecha desde la pantalla (fetch / AJAX / envío de datos), no una página."""
    return (request.headers.get("x-requested-with") == "XMLHttpRequest"
            or "application/json" in request.headers.get("accept", "")
            or request.content_type == "application/json"
            or request.method != "GET")


def requiere_presupuesto(presupuesto):
    """Decorador: solo entran quienes pueden entrar a `presupuesto` (puede_entrar:
    los fijos del catálogo + los asignados en Ajustes → Asignación de presupuestos).
    Sin sesión: al login (o 401 si es una petición de datos). Sin permiso: 403."""
    def decorador(vista):
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            if not request.user.is_authenticated:
                if _espera_json(request):
                    return JsonResponse({"success": False, "status": "error",
                                         "msg": "Tu sesión terminó: vuelve a iniciar sesión."}, status=401)
                return redirect_to_login(request.get_full_path())
            if not puede_entrar(request.user, presupuesto):
                if _espera_json(request):
                    return JsonResponse({"success": False, "status": "error",
                                         "msg": "⛔ No tienes permisos para el presupuesto "
                                                f"{PRESUPUESTOS_ASIGNABLES[presupuesto]['label']}."}, status=403)
                # Página de error de React (handler403), no un texto suelto
                raise PermissionDenied("No tienes permisos para acceder a esta página.")
            return vista(request, *args, **kwargs)
        return envuelta
    return decorador


def _asignados(usuario):
    """Claves asignadas al usuario, en el orden del catálogo."""
    claves = set(
        AsignacionPresupuesto.objects.filter(usuario=usuario).values_list("presupuesto", flat=True)
    )
    return [c for c in PRESUPUESTOS_ASIGNABLES if c in claves]


def _destino(clave, hoy):
    """A dónde lleva un presupuesto asignado y si hoy se puede editar."""
    info = PRESUPUESTOS_ASIGNABLES[clave]
    nombre_url, args = info["url"]
    destino = {
        "clave": clave,
        "label": info["label"],
        "grupo": info["grupo"],
        "url": reverse(nombre_url, args=args),
        "editable": True,
        "fecha_limite": None,
        "dias": None,
    }
    if info["es_area"]:
        limite, _ = fecha_limite_edicion(clave)
        destino["fecha_limite"] = limite
        destino["dias"] = (limite - hoy).days
        if hoy > limite:
            # Plazo cerrado: ya no puede editar, pero sí consultar lo aprobado.
            destino["editable"] = False
            destino["url"] = reverse("presupuesto_aprobado_sede", args=[clave])
    return destino


# ---------------------------------------------------------------------------
# La URL única
# ---------------------------------------------------------------------------
def _a_donde_va(request):
    """(url a la que se redirige o None, presupuestos para elegir)."""
    if _es_aprobador(request):
        return reverse("dashboardPresupuesto"), []

    hoy = timezone.localdate()
    destinos = [_destino(c, hoy) for c in _asignados(request.user)]

    # Un solo presupuesto y abierto: directo a la plantilla, sin pantallas intermedias.
    if len(destinos) == 1 and destinos[0]["editable"]:
        return destinos[0]["url"], destinos
    return None, destinos


@pantalla_react
@login_required
def mi_presupuesto(request):
    """Redirige si hay un único destino; si no, la pantalla de React para elegir
    (o el aviso de que no tiene ninguno). Datos: api_mi_presupuesto."""
    url, _ = _a_donde_va(request)
    if url:
        return redirect(url)
    return None


@require_GET
@api_login_required
def api_mi_presupuesto(request):
    url, destinos = _a_donde_va(request)
    for d in destinos:
        d["fecha_limite"] = d["fecha_limite"].isoformat() if d["fecha_limite"] else None
    return JsonResponse({
        "redirigir": url,
        "destinos": destinos,
        "nombre": request.user.first_name or request.user.username,
    })


# ---------------------------------------------------------------------------
# Ajustes → Asignación de presupuestos (solo el aprobador)
# ---------------------------------------------------------------------------
def _usuarios():
    User = get_user_model()
    return (
        User.objects.filter(is_active=True)
        .order_by("username")
        .only("id", "username", "first_name", "last_name", "email", "last_login", "is_superuser")
    )


def _lista_asignaciones():
    return [
        {"usuario": u, "presupuesto": p}
        for u, p in AsignacionPresupuesto.objects.filter(
            usuario__is_active=True, presupuesto__in=PRESUPUESTOS_ASIGNABLES,
        ).order_by("usuario_id", "presupuesto").values_list("usuario_id", "presupuesto")
    ]


def _url_absoluta(request, ruta):
    """URL completa para compartir, con https cuando el usuario entra por https.

    En Railway (y cualquier hosting con proxy) el HTTPS termina en el proxy y a
    Django le llega http, por eso build_absolute_uri daba "http://". El proxy
    avisa el protocolo real en la cabecera X-Forwarded-Proto. Lo ideal es
    configurar SECURE_PROXY_SSL_HEADER en settings.py; esto lo cubre aunque no esté.
    """
    url = request.build_absolute_uri(ruta)
    proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    if proto == "https" and url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url


@pantalla_react
@login_required
def ajustes_asignaciones(request):
    """Pantalla (React). Datos: api_asignaciones; guardar: guardar_asignacion."""
    solo_aprobador(request)


@require_GET
@api_login_required
def api_asignaciones(request):
    solo_aprobador(request)
    usuarios = [
        {
            "id": u.id,
            "username": u.username,
            "nombre": f"{u.first_name} {u.last_name}".strip(),
            "email": u.email,
            "ultimo_ingreso": (
                timezone.localtime(u.last_login).strftime("%d/%m/%Y") if u.last_login else None
            ),
            "aprobador": u.username in APROBADORES,
        }
        for u in _usuarios()
    ]
    presupuestos = [
        {"clave": c, "label": info["label"], "grupo": info["grupo"], "siempre": sorted(info["siempre"])}
        for c, info in PRESUPUESTOS_ASIGNABLES.items()
    ]
    return JsonResponse({
        "url_unica": _url_absoluta(request, reverse("mi_presupuesto")),
        "usuarios": usuarios,
        "presupuestos": presupuestos,
        "asignaciones": _lista_asignaciones(),
    })


@requiere_sesion
def guardar_asignacion(request):
    """POST {usuario, presupuesto, accion: "asignar" | "quitar"} -> todas las asignaciones."""
    if not _es_aprobador(request):
        return JsonResponse({"ok": False, "msg": "Sin permisos"}, status=403)
    if request.method != "POST":
        return JsonResponse({"ok": False, "msg": "Método no permitido"}, status=405)

    try:
        datos = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"ok": False, "msg": "Datos inválidos"}, status=400)

    clave = datos.get("presupuesto")
    accion = datos.get("accion")
    if clave not in PRESUPUESTOS_ASIGNABLES:
        return JsonResponse({"ok": False, "msg": "Presupuesto no válido"}, status=400)
    if accion not in ("asignar", "quitar"):
        return JsonResponse({"ok": False, "msg": "Acción no válida"}, status=400)
    try:
        usuario = get_user_model().objects.get(pk=int(datos.get("usuario")), is_active=True)
    except (TypeError, ValueError, get_user_model().DoesNotExist):
        return JsonResponse({"ok": False, "msg": "Usuario no encontrado"}, status=404)

    label = PRESUPUESTOS_ASIGNABLES[clave]["label"]
    with transaction.atomic():
        if accion == "asignar":
            _, creada = AsignacionPresupuesto.objects.get_or_create(
                usuario=usuario, presupuesto=clave,
                defaults={"asignado_por": request.user.username},
            )
            msg = (f"{label} asignado a {usuario.username} ✅" if creada
                   else f"{usuario.username} ya tenía {label}")
        else:
            AsignacionPresupuesto.objects.filter(usuario=usuario, presupuesto=clave).delete()
            msg = f"{label} quitado a {usuario.username}"

    return JsonResponse({"ok": True, "msg": msg, "asignaciones": _lista_asignaciones()})
