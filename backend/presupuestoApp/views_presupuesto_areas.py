"""
Presupuesto de gastos por área sobre la tabla única PresupuestoArea.

Flujo (dos roles, dos pantallas):

  ÁREA        una sola vista editable (etapa "auxiliar") + botón "Subir
              presupuesto", que congela lo editado como una versión nueva
              (etapa "proyectado").

  APROBADOR   entra desde el dashboard, elige una versión enviada, la edita
              con las mismas herramientas y la aprueba (copia a la etapa
              "aprobado"). Es el único que puede borrar versiones.

Las etapas "proyectado" y "aprobado" ya no se le muestran al área.

La tabla se guarda en VERTICAL (un registro por línea y mes, con su fecha),
pero la API entrega y recibe filas HORIZONTALES (una columna por mes), que es
como las muestra la grilla. La conversión está en models_presupuesto.py.
"""
import datetime
from functools import wraps
import json
import re

import pandas as pd
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from .decoradores import requiere_sesion, requiere_sesion_datos  # sin sesión: login o 401
from django.db import DatabaseError, connection, transaction
from django.db.models import Count, F, Max, Sum
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from herramientas_cg.frontend import api_login_required, cuerpo, pantalla_react

from . import destinos_nomina
from .log_cargas import log_carga
from .models import Cuenta5Presupuestado
from .models_nomina import ConfiguracionNomina, PresupuestoNominaMes
from .models_presupuesto import (
    CAMPOS_LINEA, CAMPOS_NUMERICOS, CAMPOS_PRESUPUESTO, MESES, PlazoEdicionArea, PresupuestoArea,
    anio_elaboracion, codigo_costo, fecha_mes, filas_verticales, tiene_asignacion,
)

AUXILIAR = PresupuestoArea.Etapa.AUXILIAR
PROYECTADO = PresupuestoArea.Etapa.PROYECTADO
APROBADO = PresupuestoArea.Etapa.APROBADO
PREAPROBADO = PresupuestoArea.Etapa.PREAPROBADO

# Plantilla de gastos base: tablas externas "plantillagastosAAAA", una por año
# (plantillagastos2025, plantillagastos2026, ...). El año se elige solo: la del
# año en que se elabora el presupuesto o, si aún no existe, la más reciente.
# Columna en la tabla externa -> campo de presupuesto_area.
PATRON_TABLA_PLANTILLA = re.compile(r"^plantillagastos(\d{4})$")
PLANTILLA_COLUMNAS = {
    "CENTRO_TRA": "mcnzona",
    "NOMBRE_CEN": "zonnombre",
    "CODCOSTO": "mcnccosto",
    "RESPONSABLE": "responsable",
    "CUENTA": "mcncuenta",
    "CUENTA MAYOR": "ctanombre",
    "DETALLE CUENTA": "mcndetalle",
    "SEDE  DISTRIBUCION": "sede_distribucion",
    "proveedor": "proveedor",
    **{m: m for m in MESES},
}

# Quienes revisan y aprueban los presupuestos de todas las áreas.
APROBADORES = {"admin", "NICOLAS"}

# ---------------------------------------------------------------------------
# Configuración por área (única fuente de verdad)
# ---------------------------------------------------------------------------
# Fecha límite de edición de cada ÁREA (el aprobador no tiene fecha límite):
#   1. La que se configure en Ajustes → Plazos de edición (PlazoEdicionArea).
#   2. Si no hay, el plazo automático: (mes, día) SIN año; el año es el actual,
#      así cada año se renueva sin tocar el código.
FECHA_LIMITE_DEFAULT = (10, 30)
LIMITE_AUX_15 = (10, 15)
LIMITE_AUX_08 = (10, 8)


def _plazo(mes_dia):
    """(mes, día) -> fecha de este ciclo de presupuesto."""
    mes, dia = mes_dia
    return datetime.date(anio_elaboracion(), mes, dia)


def _area(label, responsable, limite_auxiliar):
    # Quién llena cada área ya no se escribe aquí: se asigna en
    # Ajustes → Asignación de presupuestos (tabla presupuesto_asignacion).
    return {
        "label": label,
        "responsable_filtro": responsable,
        "fecha_limite_auxiliar": limite_auxiliar,
    }


SEDE_CONFIG = {
    "almacen-tulua": _area("Almacén Tuluá", "JEFE ALMACEN TULUA", LIMITE_AUX_15),
    "almacen-buga": _area("Almacén Buga", "JEFE ALMACEN BUGA", LIMITE_AUX_15),
    "almacen-cartago": _area("Almacén Cartago", "JEFE ALMACEN CARTAGO", LIMITE_AUX_15),
    "almacen-cali": _area("Almacén Cali", "JEFE ALMACEN CALI", LIMITE_AUX_15),
    "comunicaciones": _area("Comunicaciones y Mercadeo", "CARLOS USMAN", LIMITE_AUX_08),
    "comercial-gastos": _area("Comercial y Gastos", "EVALENCIA", LIMITE_AUX_08),
    "contabilidad": _area("Contabilidad", "CONTABILIDAD", LIMITE_AUX_08),
    "gerencia": _area("Gerencia", "GERENCIA", LIMITE_AUX_08),
    "gestion-humana": _area("Gestión Humana", "MARTA GH", LIMITE_AUX_15),
    "gestion-riesgos": _area("Gestión de Riesgos", "LINA RICARDO", LIMITE_AUX_15),
    "logistica": _area("Logística", "PILAR LOZANO", LIMITE_AUX_15),
    "servicios-tecnicos": _area("Servicios Técnicos", "JORGE GUERRERO", LIMITE_AUX_15),
    "salud-ocupacional": _area("Salud Ocupacional", "SALUD OCUPACIONAL", LIMITE_AUX_15),
    "tecnologia": _area("Tecnología", "DIEGO CANO", LIMITE_AUX_15),
}

# Las URLs del consolidado usan otras claves para dos áreas.
# "comercial-costos" es la clave anterior de "comercial-gastos" (se renombró):
# se acepta para que no se rompan enlaces o pantallas que aún la usen.
ALIAS_AREA_CONSOLIDADO = {
    "gh": "gestion-humana", "ocupacional": "salud-ocupacional", "comercial-costos": "comercial-gastos",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _config_sede(sede):
    return SEDE_CONFIG.get(sede)


def _redirigir_clave_vieja(nombre_url, sede):
    """Enlaces guardados con una clave anterior (p. ej. comercial-costos) -> la clave nueva."""
    nueva = ALIAS_AREA_CONSOLIDADO.get(sede)
    if sede not in SEDE_CONFIG and nueva in SEDE_CONFIG:
        return redirect(nombre_url, sede=nueva)
    return None


def _usuario_autorizado(request, sede):
    """El aprobador entra a todo; el resto, solo a las áreas que tiene asignadas."""
    return _es_aprobador(request) or tiene_asignacion(request.user, sede)


def _es_aprobador(request):
    return request.user.is_authenticated and request.user.username in APROBADORES


def fecha_limite_automatica(area):
    """Plazo automático del área (se usa cuando no hay uno configurado)."""
    return _plazo(SEDE_CONFIG[area].get("fecha_limite_auxiliar", FECHA_LIMITE_DEFAULT))


def fecha_limite_edicion(area):
    """(fecha límite, configurada?) para que el ÁREA edite su presupuesto."""
    configurada = (
        PlazoEdicionArea.objects.filter(area=area).values_list("fecha_limite", flat=True).first()
    )
    if configurada:
        return configurada, True
    return fecha_limite_automatica(area), False


def _plazo_vencido(request, area):
    """None si puede editar; si no, la fecha en que se cerró. El aprobador nunca queda bloqueado."""
    if _es_aprobador(request):
        return None
    limite, _ = fecha_limite_edicion(area)
    return limite if timezone.localdate() > limite else None


def _respuesta_plazo_cerrado(limite, clave="message", **extra):
    return JsonResponse({
        "status": "error", "success": False, **extra,
        clave: f"El plazo de edición cerró el {limite:%d/%m/%Y} ⛔",
    }, status=403)


def _tabla_plantilla():
    """(tabla, año) de la plantilla de gastos a usar, o (None, None) si no hay ninguna.

    Prefiere la del año en que se elabora el presupuesto; si todavía no se ha
    creado, usa la más reciente anterior (y si solo hay posteriores, la última).
    """
    anios = sorted(
        int(m.group(1))
        for t in connection.introspection.table_names()
        if (m := PATRON_TABLA_PLANTILLA.match(t))
    )
    if not anios:
        return None, None
    objetivo = anio_elaboracion()
    anteriores = [a for a in anios if a <= objetivo]
    anio = anteriores[-1] if anteriores else anios[-1]
    return f"plantillagastos{anio}", anio


def _leer_plantilla(tabla, responsable):
    qn = connection.ops.quote_name
    columnas = ", ".join(qn(c) for c in PLANTILLA_COLUMNAS)
    with connection.cursor() as cur:
        cur.execute(
            f"SELECT {columnas} FROM {qn(tabla)} WHERE UPPER({qn('RESPONSABLE')}) = UPPER(%s)",
            [responsable],
        )
        return [dict(zip(PLANTILLA_COLUMNAS.values(), fila)) for fila in cur.fetchall()]


def _area_consolidado(area):
    clave = ALIAS_AREA_CONSOLIDADO.get(area, area)
    return clave if clave in SEDE_CONFIG else None


def _filas(area, etapa):
    return PresupuestoArea.objects.de(area, etapa)


def _ultima_version(area, *etapas):
    return (
        PresupuestoArea.objects.filter(area=area, etapa__in=etapas)
        .aggregate(maxima=Max("version"))["maxima"]
    )


def _resumen_versiones(area):
    """Versiones enviadas por el área, con fecha, cantidad de filas y si están aprobadas."""
    aprobadas = set(
        _filas(area, APROBADO).exclude(version__isnull=True).values_list("version", flat=True)
    )
    resumen = (
        _filas(area, PROYECTADO)
        .exclude(version__isnull=True)
        .values("version")
        # filas = líneas de la grilla (cada una tiene 12 registros, uno por mes)
        .annotate(fecha=Max("fecha_version"), filas=Count("linea", distinct=True))
        .order_by("version")
    )
    # Copia de auditoría (lo que envió el área) y su total, por versión.
    enviadas = dict(
        _filas(area, PREAPROBADO).exclude(version__isnull=True)
        .values("version").annotate(total=Coalesce(Sum("valor"), 0))
        .values_list("version", "total")
    )
    return [
        {
            "numero": r["version"],
            "fecha": r["fecha"],
            "filas": r["filas"],
            "aprobada": r["version"] in aprobadas,
            "con_copia": r["version"] in enviadas,
            "total_enviado": enviadas.get(r["version"]),
        }
        for r in resumen
    ]


def _entero(valor):
    """Valor mensual como entero ('1500', 1500.0 y 1500 dan 1500)."""
    return int(float(valor))


def _respuesta_bd_no_disponible():
    """503 = "inténtalo de nuevo": el navegador conserva los cambios y reintenta solo.

    Pasa, por ejemplo, mientras se publica una versión nueva (la base de datos
    se reinicia o se están aplicando migraciones). Antes esto respondía 400
    ("datos inválidos") y el navegador no sabía que podía reintentar.
    """
    return JsonResponse({"status": "error", "reintentar": True,
                         "message": "La base de datos no está disponible en este momento"}, status=503)


def _limpiar_fila(row):
    """Deja solo los campos de negocio, pone 0 en numéricos vacíos y recalcula el total.

    Conserva "anio" si la fila lo trae (filas que ya existían), para que al
    volver a guardar sus meses sigan en el mismo año.
    """
    fila = {campo: row.get(campo) for campo in CAMPOS_PRESUPUESTO}
    for campo in CAMPOS_NUMERICOS:
        if fila[campo] in (None, ""):
            fila[campo] = 0
    for mes in MESES:
        fila[mes] = _entero(fila[mes])
    fila["total"] = sum(fila[m] for m in MESES)
    if row.get("anio"):
        fila["anio"] = int(row["anio"])
    return fila


def _nuevas(area, etapa, filas, version=None, fecha_version=None):
    """Filas horizontales -> registros verticales (12 por fila), sin guardar."""
    return filas_verticales(
        filas, area=area, etapa=etapa, version=version, fecha_version=fecha_version
    )


def _copiar(qs, etapa, version, fecha_version):
    """Copia registros verticales a otra etapa/versión conservando línea y fecha de cada mes."""
    campos = ["area", "linea", "fecha", "valor", *CAMPOS_LINEA]
    return [
        PresupuestoArea(etapa=etapa, version=version, fecha_version=fecha_version, **r)
        for r in qs.order_by("linea", "fecha").values(*campos)
    ]


def _cuerpo_json(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return {}


# ---------------------------------------------------------------------------
# Vista del área: una sola pantalla para editar y subir
# ---------------------------------------------------------------------------
def _version_json(v):
    """Una versión de _resumen_versiones lista para JSON (fecha ISO)."""
    return {**v, "fecha": v["fecha"].isoformat() if v["fecha"] else None,
            "total_enviado": float(v["total_enviado"]) if v["total_enviado"] is not None else None}


def _config_o_403(request, sede):
    """Configuración de la sede si el usuario puede verla; si no, PermissionDenied (403)."""
    config = _config_sede(sede)
    if not config:
        raise PermissionDenied("⛔ Sede no configurada.")
    if not _usuario_autorizado(request, sede):
        raise PermissionDenied("⛔ No tienes permisos para acceder a esta página.")
    return config


def _datos_auxiliar(request, sede):
    """Pantalla del área (React: AuxiliarSede.jsx). PermissionDenied si no puede editar."""
    config = _config_o_403(request, sede)
    cerrado = _plazo_vencido(request, sede)
    if cerrado:
        raise PermissionDenied(f"⛔ El plazo para editar este presupuesto cerró el {cerrado:%d/%m/%Y}")
    versiones = _resumen_versiones(sede)
    fecha_limite, _ = fecha_limite_edicion(sede)
    return {
        "sede": sede,
        "sede_label": config["label"],
        "ultima_version": _version_json(versiones[-1]) if versiones else None,
        "fecha_limite": fecha_limite.isoformat() if fecha_limite else None,
        "sin_limite": _es_aprobador(request),
        "usuario": request.user.username,
    }


def _api_403(vista):
    """El API de estas pantallas responde 403 con el motivo (plazo cerrado, sin permiso…)."""
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        try:
            return vista(request, *args, **kwargs)
        except PermissionDenied as e:
            return JsonResponse({"status": "error", "success": False,
                                 "msg": str(e) or "No tienes permiso para realizar esta acción."}, status=403)
    return envuelta


@pantalla_react
@login_required
def tabla_auxiliar_sede(request, sede):
    if (vieja := _redirigir_clave_vieja("tabla_auxiliar_sede", sede)):
        return vieja
    _datos_auxiliar(request, sede)


@require_GET
@api_login_required
@_api_403
def api_auxiliar_sede(request, sede):
    return JsonResponse(_datos_auxiliar(request, sede))


# ── Control de cambios del borrador del área ──
# El borrador se reemplaza completo en cada guardado. Si el revisor lo
# actualiza ("Actualizar preaprobado o aprobado") mientras el área tiene la
# pantalla abierta, el siguiente autoguardado del área lo pisaría sin avisar.
# Para evitarlo, la pantalla del área recibe un "token" al cargar y lo envía
# al guardar; si el borrador cambió entretanto, el guardado se rechaza (409).
# El token es el id más alto de las filas del borrador: cambia en cada guardado
# porque las filas se borran y se vuelven a crear. No requiere tablas nuevas.
CABECERA_TOKEN = "HTTP_X_BORRADOR_TOKEN"
CAMPOS_FIRMA = ("zonnombre", "mcncuenta", "ctanombre", "mcndetalle", "comentario")


def _token_borrador(area):
    return _filas(area, AUXILIAR).aggregate(t=Max("id"))["t"] or 0


def _firma_filas(filas):
    """Contenido comparable de un borrador (para reconocer un reenvío ya aplicado)."""
    def texto(v):
        if v in (None, ""):
            return ""
        try:
            return str(int(float(v)))
        except (TypeError, ValueError):
            return str(v).strip()
    return [tuple(texto(f.get(c)) for c in CAMPOS_FIRMA) + tuple(_entero(f.get(m) or 0) for m in MESES)
            for f in filas]


@requiere_sesion_datos
def obtener_temp_sede(request, sede):
    if not _config_sede(sede):
        return JsonResponse({"error": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        # Antes cualquier usuario con sesión podía leer el presupuesto de cualquier área
        return JsonResponse({"status": "error", "message": "Sin permisos"}, status=403)
    filas = _filas(sede, AUXILIAR).horizontal()
    if request.GET.get("con_token"):
        return JsonResponse({"data": filas, "token": _token_borrador(sede)})
    return JsonResponse(filas, safe=False)


@login_required
def guardar_temp_sede(request, sede):
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"status": "error", "message": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        return JsonResponse({"status": "error", "message": "Sin permisos"}, status=403)
    if request.method != "POST":
        return JsonResponse({"status": "error", "message": "Método no permitido"}, status=405)
    cerrado = _plazo_vencido(request, sede)
    if cerrado:
        return _respuesta_plazo_cerrado(cerrado)

    try:
        data = json.loads(request.body.decode("utf-8"))
        filas = [_limpiar_fila(row) for row in data]
        registros = _nuevas(sede, AUXILIAR, filas)
        token_cliente = request.META.get(CABECERA_TOKEN)
        with transaction.atomic():
            actual = _filas(sede, AUXILIAR).select_for_update()
            if token_cliente not in (None, "") and str(_token_borrador(sede)) != str(token_cliente):
                # El borrador cambió desde que esta pantalla lo cargó. Si ya tiene
                # exactamente lo que se envía (p. ej. un reintento de un guardado que
                # sí llegó), no es un conflicto.
                if _firma_filas(actual.horizontal()) == _firma_filas(filas):
                    return JsonResponse({"status": "ok", "msg": "Sin cambios", "token": _token_borrador(sede)})
                return JsonResponse({
                    "status": "error", "conflicto": True,
                    "message": ("El revisor actualizó tu borrador (o se editó en otra pestaña) después de que "
                                "abriste esta pantalla. Recarga para ver la versión actual; tus cambios quedaron "
                                "guardados en este navegador y podrás recuperarlos."),
                }, status=409)
            actual.delete()                      # solo el borrador de ESTA área
            PresupuestoArea.objects.bulk_create(registros, batch_size=500)
        return JsonResponse({"status": "ok", "msg": f"{len(filas)} filas guardadas ✅",
                             "token": _token_borrador(sede)})
    except DatabaseError:
        return _respuesta_bd_no_disponible()
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=400)


@login_required
def cargar_base_sede(request, sede):
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"status": "error", "message": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        return JsonResponse({"status": "error", "message": "Sin permisos"}, status=403)
    cerrado = _plazo_vencido(request, sede)
    if cerrado:
        return _respuesta_plazo_cerrado(cerrado)

    tabla, anio_base = _tabla_plantilla()
    if not tabla:
        return JsonResponse(
            {"status": "error", "message": "No hay ninguna plantilla de gastos (plantillagastosAAAA) cargada"},
            status=404,
        )
    filas = [
        _limpiar_fila({**row, "comentario": ""})
        for row in _leer_plantilla(tabla, config["responsable_filtro"])
    ]

    with transaction.atomic():
        _filas(sede, AUXILIAR).delete()
        PresupuestoArea.objects.bulk_create(_nuevas(sede, AUXILIAR, filas), batch_size=500)

    return JsonResponse({
        "status": "ok",
        "msg": f"{len(filas)} filas cargadas desde plantilla {anio_base} 📂",
        "anio_plantilla": anio_base,
    })


@login_required
def subir_presupuesto_sede(request, sede):
    """El área envía lo que tiene editado como una versión nueva, para revisión."""
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"success": False, "msg": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        return JsonResponse({"success": False, "msg": "Sin permisos"}, status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)
    cerrado = _plazo_vencido(request, sede)
    if cerrado:
        return _respuesta_plazo_cerrado(cerrado, clave="msg")

    hoy = timezone.localdate()
    with transaction.atomic():
        # select_for_update bloquea el borrador del área: dos envíos simultáneos
        # no pueden obtener el mismo número de versión.
        borrador = _filas(sede, AUXILIAR)
        if not list(borrador.select_for_update().values_list("id", flat=True)):
            return JsonResponse({"success": False, "msg": "No hay datos para subir ❌"}, status=400)

        nueva_version = (_ultima_version(sede, PROYECTADO, APROBADO, PREAPROBADO) or 0) + 1
        # Dos copias con el mismo número de versión:
        #   · preaprobado: lo que envió el área, tal cual (auditoría; nadie la edita)
        #   · proyectado:  la versión de trabajo que el revisor ajusta y aprueba
        PresupuestoArea.objects.bulk_create(
            _copiar(borrador, PREAPROBADO, nueva_version, hoy)
            + _copiar(borrador, PROYECTADO, nueva_version, hoy),
            batch_size=500,
        )

    return JsonResponse({
        "success": True,
        "msg": f"Versión {nueva_version} enviada para aprobación ✅",
        "version": nueva_version,
    })


# ---------------------------------------------------------------------------
# Vista del aprobador: revisar, editar y aprobar versiones
# ---------------------------------------------------------------------------
def _datos_revision(request, sede):
    """Pantalla del aprobador (React: RevisionSede.jsx).
    Al área (no aprobador) se le indica su única pantalla en `redirigir`."""
    config = _config_o_403(request, sede)
    if not _es_aprobador(request):
        return {"redirigir": reverse("tabla_auxiliar_sede", args=[sede])}
    versiones = _resumen_versiones(sede)
    return {
        "redirigir": None,
        "sede": sede,
        "sede_label": config["label"],
        "versiones": [_version_json(v) for v in versiones],
        "version_actual": versiones[-1]["numero"] if versiones else None,
        "cuenta5": estado_cuenta5(sede),   # mismo estado que muestran las tarjetas
        "ultima_aprobada": _ultima_version(sede, APROBADO),
        "borrador_filas": _filas(sede, AUXILIAR).values("linea").distinct().count(),
        "usuario": request.user.username,
    }


@pantalla_react
@login_required
def presupuesto_sede(request, sede):
    if (vieja := _redirigir_clave_vieja("presupuesto_sede", sede)):
        return vieja
    datos = _datos_revision(request, sede)
    if datos["redirigir"]:
        # El área tiene una sola pantalla: se la enviamos directamente.
        return redirect(datos["redirigir"])


@require_GET
@api_login_required
@_api_403
def api_revision_sede(request, sede):
    return JsonResponse(_datos_revision(request, sede))


@login_required
def obtener_presupuesto_sede(request, sede):
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"error": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        return JsonResponse({"error": "Sin permisos"}, status=403)

    qs = _filas(sede, PROYECTADO)
    version = request.GET.get("version")
    if version:
        try:
            qs = qs.filter(version=int(version))
        except ValueError:
            return JsonResponse({"error": "Versión inválida"}, status=400)
    else:
        qs = qs.ultima_version()
    return JsonResponse({"data": qs.horizontal()})


@login_required
def guardar_version_sede(request, sede, version):
    """Autoguardado de los ajustes que hace el aprobador sobre una versión."""
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"status": "error", "message": "Sede no configurada"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"status": "error", "message": "Solo el aprobador puede editar versiones"}, status=403)
    if request.method != "POST":
        return JsonResponse({"status": "error", "message": "Método no permitido"}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8"))
        filas = [_limpiar_fila(row) for row in data]
        with transaction.atomic():
            qs = _filas(sede, PROYECTADO).filter(version=version)
            if not qs.exists():
                return JsonResponse({"status": "error", "message": "Esa versión no existe"}, status=404)
            fecha_version = qs.aggregate(f=Max("fecha_version"))["f"]
            qs.delete()
            PresupuestoArea.objects.bulk_create(
                _nuevas(sede, PROYECTADO, filas, version, fecha_version), batch_size=500
            )
        return JsonResponse({"status": "ok", "msg": f"{len(filas)} filas guardadas ✅"})
    except DatabaseError:
        return _respuesta_bd_no_disponible()
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=400)


@login_required
def aprobar_version_sede(request, sede, version):
    """Copia una versión revisada a la etapa aprobada."""
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"success": False, "msg": "Sede no configurada"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"success": False, "msg": "Solo el aprobador puede aprobar"}, status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)

    hoy = timezone.localdate()        # el aprobador no tiene fecha límite

    with transaction.atomic():
        proyectada = _filas(sede, PROYECTADO).filter(version=version)
        registros = _copiar(proyectada, APROBADO, version, hoy)
        if not registros:
            return JsonResponse({"success": False, "msg": "Esa versión no existe ❌"}, status=404)
        _filas(sede, APROBADO).filter(version=version).delete()
        PresupuestoArea.objects.bulk_create(registros, batch_size=500)

    return JsonResponse({
        "success": True,
        "msg": f"Versión {version} de {config['label']} aprobada ✅",
    })


@login_required
def borrar_presupuesto_sede(request, sede):
    """Borra una versión (proyectada y su aprobación). Solo el aprobador."""
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"status": "error", "message": "Sede no configurada"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"status": "error", "message": "Solo el aprobador puede borrar versiones"}, status=403)
    if request.method != "POST":
        return JsonResponse({"status": "error", "message": "Método no permitido"}, status=405)

    version = _cuerpo_json(request).get("version") or request.POST.get("version")
    try:
        version = int(version)
    except (TypeError, ValueError):
        return JsonResponse({"status": "error", "message": "No se especificó la versión"}, status=400)

    borradas, _ = PresupuestoArea.objects.filter(
        area=sede, etapa__in=[PROYECTADO, APROBADO, PREAPROBADO], version=version
    ).delete()
    if not borradas:
        return JsonResponse({"status": "error", "message": "Esa versión no existe"}, status=404)

    return JsonResponse({
        "status": "ok",
        "message": f"Versión {version} de {config['label']} eliminada",
    })


# ---------------------------------------------------------------------------
# Aprobado (solo lectura)
# ---------------------------------------------------------------------------
def _datos_aprobado(request, sede):
    """Aprobado vigente, solo lectura (React: SoloLecturaSede.jsx)."""
    config = _config_o_403(request, sede)
    ultima = _ultima_version(sede, APROBADO) or "—"
    return {
        "sede": sede,
        "sede_label": config["label"],
        "titulo": f"Presupuesto {config['label']} — aprobado",
        "subtitulo": ("Solo lectura. Para cambiar algo, edita y vuelve a aprobar la versión "
                      "desde la pantalla de revisión."),
        # Partes del aviso: [texto, en negrita]
        "aviso": [["Versión aprobada vigente: ", False], [f"v{ultima}", True]],
        "url_obtener": reverse("obtener_presupuesto_aprobado_sede", args=[sede]),
        "nombre_export": f"presupuesto_{sede}_aprobado",
        "texto_vacio": "Todavía no hay un presupuesto aprobado.",
    }


@pantalla_react
@login_required
def presupuesto_aprobado_sede(request, sede):
    if (vieja := _redirigir_clave_vieja("presupuesto_aprobado_sede", sede)):
        return vieja
    _datos_aprobado(request, sede)


@require_GET
@api_login_required
@_api_403
def api_aprobado_sede(request, sede):
    return JsonResponse(_datos_aprobado(request, sede))


@login_required
def actualizar_borrador_sede(request, sede):
    """El revisor reemplaza el borrador del área con su versión de trabajo o con el aprobado.

    Body JSON: {"origen": "trabajo", "version": N}  → la versión que está revisando
               {"origen": "aprobado"}               → el presupuesto aprobado vigente
    """
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"success": False, "msg": "Área no configurada"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"success": False, "msg": "Solo el revisor puede actualizar el borrador del área"}, status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)

    cuerpo = _cuerpo_json(request)
    origen = cuerpo.get("origen")
    if origen == "trabajo":
        try:
            version = int(cuerpo.get("version"))
        except (TypeError, ValueError):
            return JsonResponse({"success": False, "msg": "Falta la versión"}, status=400)
        fuente = _filas(sede, PROYECTADO).filter(version=version)
        descripcion = f"la versión de trabajo v{version}"
    elif origen == "aprobado":
        version = _ultima_version(sede, APROBADO)
        fuente = _filas(sede, APROBADO).filter(version=version)
        descripcion = f"el presupuesto aprobado v{version}"
    else:
        return JsonResponse({"success": False, "msg": "Origen inválido"}, status=400)

    with log_carga("actualizar_borrador_sede", request, sede=sede, origen=origen, version=version) as info, \
            transaction.atomic():
        registros = _copiar(fuente, AUXILIAR, None, None)
        if not registros:
            info["resultado"] = "sin_datos"
            return JsonResponse({"success": False, "msg": f"No hay datos en {descripcion} ❌"}, status=400)
        anteriores = _filas(sede, AUXILIAR).values("linea").distinct().count()
        _filas(sede, AUXILIAR).delete()
        PresupuestoArea.objects.bulk_create(registros, batch_size=500)
        filas = len({r.linea for r in registros})
        info.update(registros=len(registros), filas_antes=anteriores)

    return JsonResponse({
        "success": True,
        "msg": f"El borrador de {config['label']} quedó con {descripcion} ({filas} filas) ✅",
        "filas": filas,
    })


def _datos_enviado(request, sede, version):
    """Lo que envió el área en una versión: copia de auditoría, solo lectura (React: SoloLecturaSede.jsx)."""
    config = _config_o_403(request, sede)
    copia = _filas(sede, PREAPROBADO).filter(version=version)
    fecha = copia.aggregate(f=Max("fecha_version"))["f"]
    return {
        "sede": sede,
        "sede_label": config["label"],
        "titulo": f"Presupuesto {config['label']} — lo que envió el área (v{version})",
        "subtitulo": ("Copia de auditoría: es exactamente lo que el área envió al pulsar “Subir presupuesto”. "
                      "No se puede editar; los ajustes del revisor se hacen en la versión de trabajo."),
        "aviso": ([["Versión ", False], [f"v{version}", True], [" enviada por el área el ", False],
                   [f"{fecha:%d/%m/%Y}", True]] if fecha
                  else [[f"La versión v{version} no tiene copia de lo que envió el área "
                         "(se subió antes de que existiera la copia de auditoría).", False]]),
        "url_obtener": reverse("obtener_presupuesto_preaprobado_sede", args=[sede, version]),
        "nombre_export": f"presupuesto_{sede}_v{version}_enviado_por_area",
        "texto_vacio": "Esta versión no tiene copia de lo que envió el área.",
    }


@pantalla_react
@login_required
def presupuesto_preaprobado_sede(request, sede, version):
    _datos_enviado(request, sede, version)


@require_GET
@api_login_required
@_api_403
def api_enviado_sede(request, sede, version):
    return JsonResponse(_datos_enviado(request, sede, version))


@login_required
def obtener_presupuesto_preaprobado_sede(request, sede, version):
    if not _config_sede(sede):
        return JsonResponse({"error": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        return JsonResponse({"error": "Sin permisos"}, status=403)
    return JsonResponse({"data": _filas(sede, PREAPROBADO).filter(version=version).horizontal()})


@requiere_sesion_datos
def obtener_presupuesto_aprobado_sede(request, sede):
    if not _config_sede(sede):
        return JsonResponse({"error": "Sede no configurada"}, status=404)
    if not _usuario_autorizado(request, sede):
        # Antes cualquier usuario con sesión podía leer el presupuesto de cualquier área
        return JsonResponse({"status": "error", "message": "Sin permisos"}, status=403)
    return JsonResponse({"data": _filas(sede, APROBADO).ultima_version().horizontal()})


# ---------------------------------------------------------------------------
# Exportar todos los aprobados (última versión de cada área)
# ---------------------------------------------------------------------------
@requiere_sesion
def exportar_excel_presupuestos(request):
    """Excel con el aprobado vigente de todas las áreas (barra lateral del aprobador).
    Antes lo descargaba cualquiera con sesión; ahora solo el aprobador."""
    solo_aprobador(request)
    marcos = []
    for area, config in SEDE_CONFIG.items():
        filas = _filas(area, APROBADO).ultima_version().horizontal()
        if not filas:
            continue
        df = pd.DataFrame(filas)
        df["origen"] = config["label"]
        # Una fila por línea y mes (formato largo), igual que se guarda en la tabla.
        fijas = [c for c in df.columns if c not in MESES]
        df = df.melt(id_vars=fijas, value_vars=MESES, var_name="mes", value_name="valor")
        df["fecha"] = [fecha_mes(a, m) for a, m in zip(df["anio"], df["mes"])]
        marcos.append(df.sort_values(["linea", "fecha"], kind="stable"))

    df = pd.concat(marcos, ignore_index=True) if marcos else pd.DataFrame()

    respuesta = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    respuesta["Content-Disposition"] = 'attachment; filename="Presupuestos_Todo.xlsx"'
    with pd.ExcelWriter(respuesta, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Presupuestos", index=False)
    return respuesta


# ---------------------------------------------------------------------------
# Presupuesto consolidado (vistas por área del aprobado)
# ---------------------------------------------------------------------------
@requiere_sesion
def presupuesto_consolidado(request, area):
    """URL vieja del aprobado de un área (sus plantillas ya no existen y la página daba error 500):
    lleva a la pantalla del aprobado del área, que muestra los mismos datos y pide los permisos."""
    clave = _area_consolidado(area)
    if not clave:
        raise Http404("Área no válida.")
    return redirect("presupuesto_aprobado_sede", sede=clave)


@requiere_sesion_datos
def obtener_presupuesto_consolidado(request, area):
    clave = _area_consolidado(area)
    if not clave:
        return JsonResponse({"status": "error", "message": "Área no válida"}, status=404)
    if not _es_aprobador(request):
        # Antes cualquier usuario con sesión podía leer el aprobado de cualquier área
        return JsonResponse({"status": "error", "message": "Sin permisos"}, status=403)
    return JsonResponse({"data": _filas(clave, APROBADO).ultima_version().horizontal()})


@requiere_sesion_datos
def guardar_presupuesto_consolidado(request, area):
    if request.method != "POST":
        return JsonResponse({"status": "error", "message": "Método no permitido"}, status=405)

    clave = _area_consolidado(area)
    if not clave:
        return JsonResponse({"status": "error", "message": "Área no válida"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"status": "error", "message": "Sin permisos"}, status=403)

    try:
        data = json.loads(request.body.decode("utf-8"))
        filas = [_limpiar_fila(row) for row in data]
        with transaction.atomic():
            # Se reemplaza la versión aprobada vigente conservando su número.
            version = _ultima_version(clave, APROBADO) or 1
            _filas(clave, APROBADO).filter(version=version).delete()
            PresupuestoArea.objects.bulk_create(
                _nuevas(clave, APROBADO, filas, version, timezone.localdate()), batch_size=500
            )
        return JsonResponse({"status": "ok", "msg": f"{len(filas)} filas guardadas ✅"})
    except DatabaseError:
        return _respuesta_bd_no_disponible()
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=400)

# ---------------------------------------------------------------------------
# Enviar el presupuesto aprobado de un área a Cuenta 5 presupuestado
# ---------------------------------------------------------------------------
# Cada registro mensual (línea x mes, valor distinto de 0) de la ÚLTIMA versión
# aprobada se convierte en un movimiento de cuenta_5_presupuestado:
#
#   mcncuenta   <- mcncuenta             mcnfecha   <- fecha (serial Excel)
#   mcnvaldebi  <- valor si es >= 0      mcnvalcred <- -valor si es < 0
#   mcnzona, zonnombre, ctanombre, mcndetalle  <- iguales
#   mcnccosto   <- el de la cuenta (CODIGO_COSTO_POR_CUENTA) o el del centro (CODIGO_COSTO_POR_CENTRO)
#   vinnombre   <- vacío (no tiene relación con presupuesto_area)
#   comentario, responsable  <- de la línea (responsable vacío = el del área)
#
# Subir otra vez REEMPLAZA lo que esa área tenía (no duplica). Los registros
# cargados por Excel (sin origen_area) no se tocan.
EXCEL_EPOCA = datetime.date(1899, 12, 30)

ESTADOS_CUENTA5 = {
    "sin_aprobar": "Sin versión aprobada",
    "sin_datos": "Sin datos de nómina",
    "sin_confirmar": "Sin confirmar como listo",
    "sin_destinos": "Faltan destinos",
    "pendiente": "Pendiente de subir",
    "desactualizado": "Desactualizado",
    "subido": "Subido a Cuenta 5",
}


def _serial_excel(fecha):
    return float((fecha - EXCEL_EPOCA).days)


def _movimientos_cuenta5(area, config, ahora):
    """Registros Cuenta5Presupuestado (sin guardar) de la última versión aprobada.

    Devuelve (registros, version, lineas_sin_cuenta).
    """
    aprobada = _filas(area, APROBADO).ultima_version()
    registros, sin_cuenta, version = [], set(), None
    for r in aprobada.exclude(valor=0).order_by("linea", "fecha").values(
        "version", "linea", "fecha", "valor", *CAMPOS_LINEA
    ):
        version = r["version"]
        if not r["mcncuenta"]:
            sin_cuenta.add(r["linea"])
            continue
        valor = r["valor"]
        registros.append(Cuenta5Presupuestado(
            mcncuenta=str(r["mcncuenta"]),
            mcnfecha=_serial_excel(r["fecha"]),
            mcnvaldebi=float(valor) if valor >= 0 else 0.0,
            mcnvalcred=0.0 if valor >= 0 else float(-valor),
            # El código de costo sale de la cuenta (5105 → 0101, 5405 → 020201) o
            # del centro (no del guardado, que puede ser viejo).
            mcnccosto=codigo_costo(r["zonnombre"], r["mcncuenta"], r["mcnccosto"]),
            mcnzona=r["mcnzona"],
            zonnombre=r["zonnombre"],
            ctanombre=r["ctanombre"],
            mcndetalle=r["mcndetalle"],
            comentario=r["comentario"] or None,
            responsable=(r["responsable"] or "").strip() or config["responsable_filtro"],
            origen_area=area,
            origen_version=r["version"],
            origen_subido=ahora,
        ))
    if version is None:
        version = aprobada.values_list("version", flat=True).first()
    return registros, version, len(sin_cuenta)


def estado_cuenta5(area):
    """Si la última versión aprobada del área ya está en Cuenta 5 presupuestado.

    "subido" exige que coincidan la versión, la cantidad de movimientos y el
    total; así también se detecta una versión re-aprobada con cambios.
    """
    aprobada = _filas(area, APROBADO).ultima_version().exclude(valor=0).exclude(mcncuenta=0)
    aprobada = aprobada.exclude(mcncuenta__isnull=True)
    ap = aprobada.aggregate(
        version=Max("version"), n=Count("id"), total=Coalesce(Sum("valor"), 0),
        fecha=Max("fecha_version"),
    )
    if ap["version"] is None:
        ap["version"] = _ultima_version(area, APROBADO)
    sub = Cuenta5Presupuestado.objects.filter(origen_area=area).aggregate(
        version=Max("origen_version"), n=Count("id"), subido=Max("origen_subido"),
        total=Coalesce(Sum(F("mcnvaldebi") - F("mcnvalcred")), 0.0),
    )

    if ap["version"] is None:
        estado = "sin_aprobar"
    elif not sub["n"]:
        estado = "pendiente"
    elif (sub["version"] == ap["version"] and sub["n"] == ap["n"]
          and round(sub["total"]) == ap["total"]):
        estado = "subido"
    else:
        estado = "desactualizado"

    subido = timezone.localtime(sub["subido"]) if sub["subido"] else None
    if estado == "sin_aprobar":
        detalle = "Aprueba una versión para poder subirla"
    elif estado == "pendiente":
        detalle = f"v{ap['version']} aprobada, aún no está en Cuenta 5"
    elif estado == "subido":
        detalle = f"v{sub['version']} · {subido:%d/%m/%Y %H:%M}"
    elif sub["version"] != ap["version"]:
        detalle = f"En Cuenta 5: v{sub['version']} · aprobada: v{ap['version']}"
    else:
        detalle = f"v{ap['version']} cambió después de subirla"

    return {
        "area": area,
        "estado": estado,
        "texto": ESTADOS_CUENTA5[estado],
        "detalle": detalle,
        "version_aprobada": ap["version"],
        "version_subida": sub["version"],
        "registros_subidos": sub["n"],
        "subido": subido.strftime("%d/%m/%Y %H:%M") if subido else None,
        "descripcion": f"la versión aprobada v{ap['version']} de {SEDE_CONFIG[area]['label']}",
    }


@login_required
def subir_cuenta5_sede(request, sede):
    """Sube (o reemplaza) la última versión aprobada del área en Cuenta 5 presupuestado."""
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"success": False, "msg": "Área no configurada"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"success": False, "msg": "Solo el aprobador puede subir a Cuenta 5"}, status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)

    with log_carga("cuenta5_sede", request, sede=sede) as info, transaction.atomic():
        registros, version, sin_cuenta = _movimientos_cuenta5(sede, config, timezone.now())
        if version is None:
            info["resultado"] = "sin_version_aprobada"
            return JsonResponse({
                "success": False,
                "msg": f"{config['label']} no tiene una versión aprobada ❌",
                "estado": estado_cuenta5(sede),
            }, status=400)
        reemplazados, _ = Cuenta5Presupuestado.objects.filter(origen_area=sede).delete()
        Cuenta5Presupuestado.objects.bulk_create(registros, batch_size=1000)
        info.update(version=version, reemplazados=reemplazados, registros=len(registros))

    msg = f"{config['label']} v{version}: {len(registros)} registros subidos a Cuenta 5 ✅"
    if reemplazados:
        msg += f" (reemplazó {reemplazados} anteriores)"
    if sin_cuenta:
        msg += f" · {sin_cuenta} fila(s) sin cuenta contable no se subieron"
    return JsonResponse({
        "success": True, "msg": msg, "registros": len(registros),
        "reemplazados": reemplazados, "sin_cuenta": sin_cuenta,
        "estado": estado_cuenta5(sede),
    })


@login_required
def quitar_cuenta5_sede(request, sede):
    """Elimina de Cuenta 5 presupuestado lo que esta área había subido.

    Solo borra los registros con origen_area = sede; lo cargado por Excel y lo
    de otras áreas no se toca. La versión aprobada sigue intacta, así que se
    puede volver a subir cuando se quiera.
    """
    config = _config_sede(sede)
    if not config:
        return JsonResponse({"success": False, "msg": "Área no configurada"}, status=404)
    if not _es_aprobador(request):
        return JsonResponse({"success": False, "msg": "Solo el aprobador puede quitar de Cuenta 5"}, status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)

    with log_carga("quitar_cuenta5_sede", request, sede=sede) as info, transaction.atomic():
        eliminados, _ = Cuenta5Presupuestado.objects.filter(origen_area=sede).delete()
        info.update(eliminados=eliminados)

    msg = (f"{config['label']}: se quitaron {eliminados} registros de Cuenta 5 ✅" if eliminados
           else f"{config['label']} no tenía nada subido en Cuenta 5")
    return JsonResponse({"success": True, "msg": msg, "eliminados": eliminados,
                         "estado": estado_cuenta5(sede)})


# ---------------------------------------------------------------------------
# Ajustes → Plazos de edición (solo el aprobador)
# ---------------------------------------------------------------------------
def solo_aprobador(request):
    """Para las pantallas y el API de Ajustes: sin permiso, 403 (página de error o JSON)."""
    if not _es_aprobador(request):
        raise PermissionDenied("No tienes permisos para acceder a esta página.")


@pantalla_react
@login_required
def ajustes_plazos_edicion(request):
    """Pantalla (React). Datos y guardado: api_plazos_edicion."""
    solo_aprobador(request)


def guardar_plazos(datos, usuario):
    """datos: {"fecha_<área>": "AAAA-MM-DD" | ""}. Vacío = fecha automática.
    Devuelve la lista de errores; si hay alguno no se guarda nada."""
    errores = []
    nuevos = {}
    for area, config in SEDE_CONFIG.items():
        valor = (datos.get(f"fecha_{area}") or "").strip()
        if not valor:
            nuevos[area] = None
            continue
        try:
            nuevos[area] = datetime.date.fromisoformat(valor)
        except ValueError:
            errores.append(f"{config['label']}: fecha inválida ({valor})")
    if errores:
        return errores
    with transaction.atomic():
        for area, fecha in nuevos.items():
            if fecha is None:
                PlazoEdicionArea.objects.filter(area=area).delete()
            else:
                PlazoEdicionArea.objects.update_or_create(
                    area=area,
                    defaults={"fecha_limite": fecha, "actualizado_por": usuario.username},
                )
    return []


def filas_plazos(hoy):
    """Plazo de cada área: configurado, automático, el que rige y si hoy está abierto."""
    configuradas = dict(PlazoEdicionArea.objects.values_list("area", "fecha_limite"))
    filas = []
    for area, config in sorted(SEDE_CONFIG.items(), key=lambda kv: kv[1]["label"]):
        automatica = fecha_limite_automatica(area)
        configurada = configuradas.get(area)
        efectiva = configurada or automatica
        filas.append({
            "area": area,
            "label": config["label"],
            "configurada": configurada,
            "automatica": automatica,
            "efectiva": efectiva,
            "abierto": hoy <= efectiva,
            "dias": (efectiva - hoy).days,
        })
    return filas


@api_login_required
def api_plazos_edicion(request):
    """GET: plazos por área. POST (fecha_<área>=AAAA-MM-DD, vacío = automática): guarda."""
    solo_aprobador(request)
    if request.method == "POST":
        errores = guardar_plazos(cuerpo(request), request.user)
        if errores:
            return JsonResponse({"ok": False, "msg": "No se guardó nada", "errores": errores}, status=400)
    elif request.method != "GET":
        return JsonResponse({"ok": False, "msg": "Método no permitido"}, status=405)

    hoy = timezone.localdate()
    filas = [
        {**f, **{k: (f[k].isoformat() if f[k] else None) for k in ("configurada", "automatica", "efectiva")}}
        for f in filas_plazos(hoy)
    ]
    return JsonResponse({
        "ok": True,
        "msg": "Plazos guardados ✅" if request.method == "POST" else "",
        "hoy": hoy.isoformat(),
        "filas": filas,
    })


# ---------------------------------------------------------------------------
# Ajustes → Destinos de nómina (solo el aprobador)
# ---------------------------------------------------------------------------
@pantalla_react
@login_required
def ajustes_destinos_nomina(request):
    """Pantalla (React). Datos y guardado: api_destinos_nomina."""
    solo_aprobador(request)


@api_login_required
def api_destinos_nomina(request):
    """GET: personas y opciones. POST (destino::<persona>||<área>, comercial::<persona>): guarda."""
    solo_aprobador(request)
    if request.method == "POST":
        errores = destinos_nomina.guardar_formulario(cuerpo(request), request.user)
        if errores:
            return JsonResponse({"ok": False, "msg": "No se guardó nada", "errores": errores}, status=400)
    elif request.method != "GET":
        return JsonResponse({"ok": False, "msg": "Método no permitido"}, status=405)
    return JsonResponse({
        "ok": True,
        "msg": "Destinos guardados ✅" if request.method == "POST" else "",
        **destinos_nomina.datos_pantalla(),
    })


# ---------------------------------------------------------------------------
# Enviar el presupuesto de NÓMINA a Cuenta 5 presupuestado
# ---------------------------------------------------------------------------
# Cada registro mensual de presupuesto_nomina (tabla vertical) con valor
# distinto de 0 y con cuenta se convierte en un movimiento:
#
#   mcncuenta  <- cuenta          zonnombre  <- centro
#   mcnvincula <- cedula          vinnombre  <- nombre
#   mcnccosto  <- codcosto
#   mcndestino <- si su codcosto es 020301, el destino elegido para esa área
#                 de la persona (Ajustes → Destinos de nómina; sin destino no
#                 se sube). El reparto entre áreas viene de la distribución
#                 de nómina: cada parte ya es su propia fila. Las demás filas
#                 con cargo comercial (asesor/auxiliar comercial, asistente
#                 técnico comercial) llevan el destino VT de la persona.
#   responsable <- "nomina" (fijo)
#   mcnfecha   <- fecha (serial Excel)
#   mcnvaldebi <- valor si es >= 0,  mcnvalcred <- -valor si es < 0
#
# El resto de columnas queda vacío. Subir otra vez REEMPLAZA lo que la nómina
# había subido (origen_area = "nomina").
ORIGEN_NOMINA = "nomina"
RESPONSABLE_NOMINA = "nomina"
# Zona (mcnzona) de cada almacén cuando el informe de nómina no la trae.
# Las pestañas por sede de Presupuestado general filtran por mcnzona; sin
# ella la nómina solo aparecía en "Total Base".
ZONA_POR_ALMACEN = {"TULUA": "001", "BUGA": "002", "CARTAGO": "003", "CALI": "004"}


def _sin_tildes_mayus(texto):
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(texto.upper().split())


def zonas_de_centros_nomina():
    """{centro (normalizado): mcnzona} para los centros de la nómina.

    Primero la del informe de nómina (CENTRO_TRA más frecuente de cada
    NOMBRE_CEN); si no está, por el nombre del almacén (TULUA -> 001...).
    """
    from collections import Counter, defaultdict
    from .models_nomina import ConceptosNomina
    conteo = defaultdict(Counter)
    for nombre, codigo in (ConceptosNomina.objects.exclude(centro_tra="")
                           .values_list("nombre_cen", "centro_tra")):
        conteo[_sin_tildes_mayus(nombre)][str(codigo).strip()] += 1
    return {nombre: c.most_common(1)[0][0] for nombre, c in conteo.items() if nombre}


def zona_de_centro_nomina(centro, del_informe):
    nombre = _sin_tildes_mayus(centro)
    if not nombre:
        return None
    if del_informe.get(nombre):
        return del_informe[nombre]
    for almacen, zona in ZONA_POR_ALMACEN.items():
        if almacen in nombre.split():
            return zona
    return None


def _motor_nomina():
    from . import nomina_motor
    return nomina_motor


def estado_cuenta5_nomina():
    base = PresupuestoNominaMes.objects.all()
    subible = base.exclude(valor=0).exclude(cuenta="")
    nom = subible.aggregate(n=Count("id"), total=Coalesce(Sum("valor"), 0), ultimo=Max("actualizado"))
    sub = Cuenta5Presupuestado.objects.filter(origen_area=ORIGEN_NOMINA).aggregate(
        n=Count("id"), subido=Max("origen_subido"),
        total=Coalesce(Sum(F("mcnvaldebi") - F("mcnvalcred")), 0.0),
    )
    config = ConfiguracionNomina.actual()
    # Personas con alguna área en 020301 sin destino (Ajustes → Destinos de
    # nómina): bloquean la subida.
    faltan_destinos = len(destinos_nomina.faltantes()) if base.exists() else 0
    esperados = nom["n"]
    cambio_destinos = destinos_nomina.ultimo_cambio()
    # Revertir un recálculo devuelve filas con su fecha vieja: también deja lo subido desactualizado
    revertido = _motor_nomina().ultima_reversion()
    if revertido and (cambio_destinos is None or revertido > cambio_destinos):
        cambio_destinos = revertido
    if not base.exists():
        estado = "sin_datos"
    elif not config.listo:
        estado = "sin_confirmar"
    elif faltan_destinos:
        estado = "sin_destinos"
    elif not sub["n"]:
        estado = "pendiente"
    elif (sub["n"] == esperados and round(sub["total"]) == nom["total"]
          and (nom["ultimo"] is None or nom["ultimo"] <= sub["subido"])
          and (cambio_destinos is None or cambio_destinos <= sub["subido"])):
        estado = "subido"
    else:
        estado = "desactualizado"

    subido = timezone.localtime(sub["subido"]) if sub["subido"] else None
    detalle = {
        "sin_datos": "Aún no hay presupuesto de nómina",
        "sin_confirmar": "Confírmalo como listo en el presupuesto de nómina",
        "sin_destinos": (f"{faltan_destinos} persona(s) con centro de costo "
                         f"{destinos_nomina.CODCOSTO_CON_DESTINO} sin destino"),
        "pendiente": f"{esperados} registros listos para subir",
        "subido": f"{subido:%d/%m/%Y %H:%M} · {sub['n']} registros" if subido else "",
        "desactualizado": "La nómina o sus destinos cambiaron después de subirla",
    }[estado]
    return {
        "area": ORIGEN_NOMINA,
        "estado": estado,
        "texto": ESTADOS_CUENTA5[estado],
        "detalle": detalle,
        "version_aprobada": None,
        "version_subida": None,
        "registros_subidos": sub["n"],
        "subido": subido.strftime("%d/%m/%Y %H:%M") if subido else None,
        "descripcion": "el presupuesto de nómina",
        "faltan_destinos": faltan_destinos,
    }


@login_required
def subir_cuenta5_nomina(request):
    """Sube (o reemplaza) el presupuesto de nómina en Cuenta 5 presupuestado."""
    if not _es_aprobador(request):
        return JsonResponse({"success": False, "msg": "Solo el aprobador puede subir a Cuenta 5"}, status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)

    if not ConfiguracionNomina.actual().listo:
        return JsonResponse({
            "success": False,
            "msg": "El presupuesto de nómina no está confirmado como listo ❌",
            "estado": estado_cuenta5_nomina(),
        }, status=400)

    # Antes de subir: las personas de 020301 deben tener destino (Ajustes → Destinos de nómina).
    faltan = destinos_nomina.faltantes()
    if faltan:
        nombres = ", ".join(p["nombre"] or p["persona"] for p in faltan[:5])
        return JsonResponse({
            "success": False,
            "msg": (f"No se subió: {len(faltan)} persona(s) con centro de costo "
                    f"{destinos_nomina.CODCOSTO_CON_DESTINO} sin destino ({nombres}"
                    f"{'…' if len(faltan) > 5 else ''}). Asígnalos en Ajustes → Destinos de nómina ❌"),
            "faltan_destinos": len(faltan),
            "estado": estado_cuenta5_nomina(),
        }, status=400)

    # Las cuentas se vuelven a asignar antes de subir (aftosa y asistencia técnica
    # llevan las 54… de ventas según el concepto: nomina_motor.cuenta_de_ventas)
    from . import nomina_motor
    nomina_motor.asignar_cuentas()

    ahora = timezone.now()
    del_informe = zonas_de_centros_nomina()
    destinos = destinos_nomina.destinos_asignados()
    destinos_com = destinos_nomina.destinos_comerciales()
    with log_carga("cuenta5_nomina", request) as info, transaction.atomic():
        registros, sin_cuenta, sin_zona, con_destino = [], set(), set(), 0
        for r in PresupuestoNominaMes.objects.exclude(valor=0).order_by("linea", "fecha").values(
            "linea", "cuenta", "codcosto", "centro", "area", "cedula", "nombre", "cargo", "fecha", "valor"
        ):
            if not (r["cuenta"] or "").strip():
                sin_cuenta.add(r["linea"])
                continue
            valor = r["valor"]
            zona = zona_de_centro_nomina(r["centro"], del_informe)
            if zona is None:
                sin_zona.add(r["linea"])
            # 020301: el destino de esa área de la persona. El reparto entre áreas
            # ya lo hizo la distribución de nómina (cada parte es su propia fila).
            destino = None
            if destinos_nomina.requiere_destino(r["codcosto"]):
                destino = destinos.get((destinos_nomina.clave_persona(r["cedula"], r["nombre"]),
                                        destinos_nomina.clave_area(r["area"])))
                con_destino += 1
            else:
                # cargos comerciales: el destino VT de la persona (Ajustes → Destinos de nómina)
                destino = destinos_nomina.destino_comercial(destinos_com, r["cedula"], r["nombre"], r["cargo"])
                if destino:
                    con_destino += 1
            registros.append(Cuenta5Presupuestado(
                mcncuenta=r["cuenta"].strip(),
                mcnccosto=(r["codcosto"] or "").strip() or None,
                mcnzona=zona,
                zonnombre=r["centro"] or None,
                mcnvincula=r["cedula"] or None,
                vinnombre=r["nombre"] or None,
                mcndestino=destino,
                responsable=RESPONSABLE_NOMINA,
                mcnfecha=_serial_excel(r["fecha"]),
                mcnvaldebi=float(valor) if valor >= 0 else 0.0,
                mcnvalcred=0.0 if valor >= 0 else float(-valor),
                origen_area=ORIGEN_NOMINA,
                origen_subido=ahora,
            ))
        if not registros and not PresupuestoNominaMes.objects.exists():
            info["resultado"] = "sin_datos"
            return JsonResponse({
                "success": False, "msg": "No hay presupuesto de nómina para subir ❌",
                "estado": estado_cuenta5_nomina(),
            }, status=400)
        reemplazados, _ = Cuenta5Presupuestado.objects.filter(origen_area=ORIGEN_NOMINA).delete()
        Cuenta5Presupuestado.objects.bulk_create(registros, batch_size=1000)
        info.update(reemplazados=reemplazados, registros=len(registros), sin_zona=len(sin_zona),
                    con_destino=con_destino)

    msg = f"Nómina: {len(registros)} registros subidos a Cuenta 5 ✅"
    if reemplazados:
        msg += f" (reemplazó {reemplazados} anteriores)"
    if sin_cuenta:
        msg += f" · {len(sin_cuenta)} fila(s) sin cuenta contable no se subieron"
    if sin_zona:
        msg += (f" · {len(sin_zona)} fila(s) sin centro (almacén) conocido: se suben pero solo "
                f"se ven en Total Base")
    return JsonResponse({
        "success": True, "msg": msg, "registros": len(registros),
        "reemplazados": reemplazados, "sin_cuenta": len(sin_cuenta), "sin_zona": len(sin_zona),
        "estado": estado_cuenta5_nomina(),
    })


@login_required
def quitar_cuenta5_nomina(request):
    """Elimina de Cuenta 5 presupuestado lo que se subió de nómina.

    Solo borra los registros con origen_area = "nomina"; lo cargado por Excel y
    lo de las áreas no se toca. El presupuesto de nómina sigue intacto, así que
    se puede volver a subir cuando se quiera.
    """
    if not _es_aprobador(request):
        return JsonResponse({"success": False, "msg": "Solo el aprobador puede eliminar del presupuesto"},
                            status=403)
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Método no permitido"}, status=405)

    with log_carga("quitar_cuenta5_nomina", request) as info, transaction.atomic():
        eliminados, _ = Cuenta5Presupuestado.objects.filter(origen_area=ORIGEN_NOMINA).delete()
        info.update(eliminados=eliminados)

    msg = (f"Nómina: se eliminaron {eliminados} registros del presupuesto ✅" if eliminados
           else "Nómina no tenía nada subido al presupuesto")
    return JsonResponse({"success": True, "msg": msg, "eliminados": eliminados,
                         "estado": estado_cuenta5_nomina()})
