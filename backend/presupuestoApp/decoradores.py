"""Decoradores de acceso comunes a las vistas de presupuesto.

Vive aparte de views_asignaciones para poder usarlo también en views_presupuesto_areas
sin importaciones circulares (views_asignaciones importa de views_presupuesto_areas).
"""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse


def espera_json(request):
    """Petición hecha desde la pantalla (fetch / AJAX / envío de datos), no una página."""
    return (request.headers.get("x-requested-with") == "XMLHttpRequest"
            or "application/json" in request.headers.get("accept", "")
            or request.content_type == "application/json"
            or request.method != "GET")


def requiere_sesion(vista):
    """Exige sesión iniciada. Sin sesión: al login, o 401 en JSON si es una petición de datos
    (igual que requiere_presupuesto, pero sin pedir un presupuesto concreto)."""
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if espera_json(request):
                return JsonResponse({"success": False, "status": "error",
                                     "msg": "Tu sesión terminó: vuelve a iniciar sesión."}, status=401)
            return redirect_to_login(request.get_full_path())
        return vista(request, *args, **kwargs)
    return envuelta


def requiere_sesion_datos(vista):
    """Para vistas que solo devuelven datos (JSON o un Excel pedido por fetch): sin sesión
    responde siempre 401 en JSON, nunca redirige al login."""
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"success": False, "status": "error",
                                 "msg": "Tu sesión terminó: vuelve a iniciar sesión."}, status=401)
        return vista(request, *args, **kwargs)
    return envuelta
