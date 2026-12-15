from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import Resolver404, resolve, reverse

from .permisos import es_contador

# Pantallas a las que un contador no debe llegar: se le envía a "Productos asignados".
VISTAS_BLOQUEADAS_PARA_CONTADOR = {"dashboard"}
# Sus datos en el API (la pantalla de React los pide aunque se llegue sin recargar).
API_BLOQUEADA_PARA_CONTADOR = {"api_pronosticos_contexto"}


class RedireccionContadoresMiddleware:
    """
    Si un contador entra a Pronósticos (por ejemplo, justo después de iniciar
    sesión), lo lleva a su lista de productos asignados. En el API responde 403
    con la pantalla a la que debe ir.
    Debe ir en MIDDLEWARE después de AuthenticationMiddleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "GET" and es_contador(request.user):
            try:
                nombre = resolve(request.path_info).url_name
            except Resolver404:
                nombre = None
            if nombre in VISTAS_BLOQUEADAS_PARA_CONTADOR:
                return redirect("lista_tareas")
            if nombre in API_BLOQUEADA_PARA_CONTADOR:
                return JsonResponse({"status": "error", "msg": "No tienes acceso a pronósticos.",
                                     "redirect": reverse("lista_tareas")}, status=403)
        return self.get_response(request)
