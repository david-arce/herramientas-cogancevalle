import os, io, csv
import time
import calendar
import logging
import traceback
from functools import wraps
from datetime import datetime

import pandas as pd
import requests
from requests.exceptions import HTTPError, RequestException
from decouple import config
from openpyxl import load_workbook

from django.db import transaction
from django.db.models import Q
from django.shortcuts import render, redirect
from django.http import HttpResponse, FileResponse, Http404
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from .models import Inventario, Venta
from bot_bd.models import ConfigProveedorSku

logger = logging.getLogger(__name__)

# ═════════════════════════════════════════════════════════════════════════════
#  CONFIGURACIÓN DE LA API
# ═════════════════════════════════════════════════════════════════════════════
# TODO: mover estas credenciales al .env (ya usas python-decouple).
API_PARAMS_BASE = {
    "token": config("API_TOKEN_ID"),
    "company": config("API_COMPANY"),
    "appuser": config("API_APPUSER"),
    "pwd": config("API_PWD"),
    "mnguser": config("API_MNGUSER"),
    "entity": config("API_ENTITY"),
}
SERVICE_VENTAS = "MSVT01T6DHD"
SERVICE_INVENTARIO = "MSIN11694VCC7"

# Códigos HTTP que indican un fallo temporal del servidor → se reintenta.
# 401 se reintenta porque en cada intento se pide un token nuevo.
CODIGOS_REINTENTABLES = {401, 408, 425, 429, 500, 502, 503, 504}

# Espera (segundos) antes de cada reintento. 4 esperas = 5 intentos en total.
ESPERAS_REINTENTO = [10, 30, 60, 120]

TIMEOUT_TOKEN = 60
TIMEOUT_API = 300

CAMPOS_VENTA = [
    'yyyy', 'mm', 'dd', 'fecha', 'hora', 'clase', 'tipo', 'numero',
    'ven_cob', 'ven_cc', 'ven_nom', 'ccnit', 'cliente_nom', 'telef',
    'ciudad', 'direccion', 'cliente_grp', 'cliente_grp_nom', 'ciudad_nom',
    'cliente_creado', 'zona', 'zona_nom', 'bod', 'bod_nom', 'indinv',
    'sku', 'umd', 'sku_nom', 'marca', 'marca_nom', 'linea', 'linea_nom',
    'categ1', 'categ1_nom', 'categ2', 'categ2_nom', 'categ3_nom','proveedor',
    'proveedor_nom', 'detalle', 'listap', 'metodo_pago', 'iva_porc',
    'cantidad', 'precio_b', 'precio_d', 'dcto1', 'descuento', 'subtotal',
    'iva', 'venta', 'costo_ult', 'costo_pro', 'costo_vta', 'tpper'
]


class ApiNoDisponibleError(Exception):
    """La API no respondió correctamente tras agotar los reintentos
    (o devolvió un error que no tiene sentido reintentar)."""


# ═════════════════════════════════════════════════════════════════════════════
#  ALERTAS
# ═════════════════════════════════════════════════════════════════════════════
def enviar_alerta_correo(fecha, razon="sin datos", proceso="Venta", detalle=""):
    """
    Envía un correo de alerta a los usuarios con un mensaje sencillo.
    El `detalle` técnico (traceback, códigos HTTP...) NO se envía por correo:
    solo se escribe en el log para soporte.
    Nunca lanza excepción: si el correo falla, lo registra en el log.
    """
    if detalle:
        logger.error(f"[Alerta {proceso} - {fecha}] Detalle técnico: {detalle}")
 
    asunto = f"⚠️ Alerta: {proceso} - {fecha}"
    mensaje = f"""
    Hola,
 
    El proceso de actualización de {proceso} del {fecha} no se pudo completar.
 
    {razon}
 
    Fecha de ejecución: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
 
    Por favor ponte en contacto con el área encargada.
    """
    try:
        send_mail(
            subject=asunto,
            message=mensaje,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=settings.ALERT_EMAILS,
            fail_silently=False,  # queremos saber si el correo falla (se captura abajo)
        )
        logger.info(f"Correo de alerta enviado ({proceso}, {fecha})")
    except Exception as e:
        logger.error(f"No se pudo enviar el correo de alerta ({proceso}, {fecha}): {e}")
 
 
def alerta_si_falla(proceso):
    """Última línea de defensa: cualquier excepción no prevista dentro de la
    función se registra y dispara un correo, en vez de perderse en silencio."""
    def decorador(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logger.exception(f"[{proceso}] Error inesperado en {func.__name__}: {e}")
                enviar_alerta_correo(
                    datetime.now().strftime("%Y%m%d"),
                    razon="Ocurrió un error inesperado durante el proceso.",
                    proceso=proceso,
                    detalle=traceback.format_exc(),
                )
                return HttpResponse("Error interno", status=500)
        return wrapper
    return decorador
 
 
# ═════════════════════════════════════════════════════════════════════════════
#  CLIENTE API BLINDADO
# ═════════════════════════════════════════════════════════════════════════════
def _body_api(service, data):
    return {**API_PARAMS_BASE, "service": service, "data": data}
 
 
def get_token():
    """Obtiene el token. Lanza RequestException si falla (los reintentos los maneja consultar_api)."""
    url_auth = config("API_URL_TOKEN")
    credentials = {
        "username": config("API_TOKEN_USERNAME"),
        "password": config("API_KEY"),
    }
    response = requests.post(url_auth, json=credentials, timeout=TIMEOUT_TOKEN)
    response.raise_for_status()
    token = response.text.strip()
    if not token:
        raise RequestException("El servicio de autenticación devolvió un token vacío")
    logger.info("Token obtenido")
    return token
 
 
def consultar_api(body, contexto, timeout=TIMEOUT_API, esperas=ESPERAS_REINTENTO):
    """
    Llama a la API con reintentos y backoff. Pide un token nuevo en cada intento.
 
    Reintenta: 5xx, 429, 408, 401, timeouts, errores de conexión, JSON inválido.
    No reintenta: otros 4xx (400, 403, 404...) porque repetir no los arregla.
 
    Returns:
        list: el contenido de "data" de la respuesta (puede ser lista vacía).
    Raises:
        ApiNoDisponibleError: si no se logró una respuesta válida.
    """
    api_url = config("API_URL")
    total_intentos = len(esperas) + 1
    ultimo_error = "desconocido"
 
    for intento in range(1, total_intentos + 1):
        try:
            token = get_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
            response = requests.post(api_url, json=body, headers=headers, timeout=timeout)
            response.raise_for_status()
 
            contenido = response.json()
            if not isinstance(contenido, dict):
                raise ValueError(f"Respuesta inesperada de la API (tipo {type(contenido).__name__})")
            data = contenido.get("data", [])
            if data is None:
                data = []
            if not isinstance(data, list):
                raise ValueError(f"El campo 'data' no es una lista (tipo {type(data).__name__})")
 
            if intento > 1:
                logger.info(f"[{contexto}] Respuesta correcta en el intento {intento}/{total_intentos}")
            return data
 
        except HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            ultimo_error = f"HTTP {status}: {e}"
            if status not in CODIGOS_REINTENTABLES:
                logger.error(f"[{contexto}] Error HTTP no reintentable: {ultimo_error}")
                raise ApiNoDisponibleError(ultimo_error) from e
 
        except (RequestException, ValueError) as e:
            # Timeouts, conexión caída, SSL, JSON inválido, etc.
            ultimo_error = f"{type(e).__name__}: {e}"
 
        logger.warning(f"[{contexto}] Intento {intento}/{total_intentos} falló: {ultimo_error}")
        if intento < total_intentos:
            espera = esperas[intento - 1]
            logger.info(f"[{contexto}] Reintentando en {espera} s...")
            time.sleep(espera)
 
    raise ApiNoDisponibleError(
        f"Sin respuesta válida tras {total_intentos} intentos. Último error: {ultimo_error}"
    )
 
 
# ═════════════════════════════════════════════════════════════════════════════
#  VENTAS
# ═════════════════════════════════════════════════════════════════════════════
def _crear_venta(item):
    return Venta(**{campo: item[campo] for campo in CAMPOS_VENTA})
 
 
def _insertar_ventas_nuevas(data):
    """Inserta solo las ventas cuya llave (sku, sku_nom, numero, fecha) no existe. Devuelve cuántas insertó."""
    existing_combinations = set(
        Venta.objects.values_list('sku', 'sku_nom', 'numero', 'fecha')
    )
    productos_guardados = [
        _crear_venta(item)
        for item in data
        if (item['sku'], item['sku_nom'], item['numero'], item['fecha']) not in existing_combinations
    ]
    if productos_guardados:
        with transaction.atomic():
            Venta.objects.bulk_create(productos_guardados, batch_size=1000)
        logger.info(f"Se guardaron {len(productos_guardados)} productos en la base de datos")
    else:
        logger.info("No se guardaron productos nuevos en la base de datos")
    return len(productos_guardados)
 
 
def _iterar_bloques_meses(fecha_inicio, fecha_fin, meses_por_bloque):
    """Genera tuplas (fechaini_str, fechafin_str) en formato YYYYMMDD por bloques de N meses."""
    fecha_iter = fecha_inicio.replace(day=1)
    while fecha_iter <= fecha_fin:
        mes_final = fecha_iter.month + meses_por_bloque - 1
        anio_final = fecha_iter.year + (mes_final - 1) // 12
        mes_final = (mes_final - 1) % 12 + 1
        ultimo_dia = calendar.monthrange(anio_final, mes_final)[1]
        fechafin = min(datetime(anio_final, mes_final, ultimo_dia), fecha_fin)
 
        yield fecha_iter.strftime("%Y%m%d"), fechafin.strftime("%Y%m%d")
 
        mes_sig = fecha_iter.month + meses_por_bloque
        anio_sig = fecha_iter.year + (mes_sig - 1) // 12
        mes_sig = (mes_sig - 1) % 12 + 1
        fecha_iter = datetime(anio_sig, mes_sig, 1)
 
 
def guardar_productos(body):
    """Consulta un rango de ventas e inserta las nuevas. Devuelve los registros recibidos.
    Lanza ApiNoDisponibleError si la API falla."""
    fechas = body["data"]
    data = consultar_api(body, contexto=f"Ventas {fechas['fechaini']}-{fechas['fechafin']}")
    logger.info(f"Se obtuvieron {len(data)} productos de la API")
    _insertar_ventas_nuevas(data)
    return data
 
 
@alerta_si_falla("Ventas (carga histórica)")
def guardar_productos_rango_1mes():
    fecha_inicio = datetime(2024, 9, 1)
    fecha_fin = datetime(2025, 8, 31)
 
    bloques_fallidos = []
    for fechaini_str, fechafin_str in _iterar_bloques_meses(fecha_inicio, fecha_fin, 1):
        logger.info(f"Consultando API desde {fechaini_str} hasta {fechafin_str}")
        body = _body_api(SERVICE_VENTAS, {"fechaini": fechaini_str, "fechafin": fechafin_str})
        try:
            guardar_productos(body)
        except ApiNoDisponibleError as e:
            logger.error(f"Bloque {fechaini_str}-{fechafin_str} no se pudo cargar: {e}")
            bloques_fallidos.append(f"{fechaini_str}-{fechafin_str}: {e}")
 
    if bloques_fallidos:
        enviar_alerta_correo(
            datetime.now().strftime("%Y%m%d"),
            razon=f"No se pudo cargar la información de {len(bloques_fallidos)} periodo(s).",
            proceso="Ventas (carga histórica)",
            detalle="\n".join(bloques_fallidos),
        )
 
 
@alerta_si_falla("Ventas (recarga completa)")
def guardar_productos_rango_2meses():
    """
    Recarga completa de la tabla Venta.
    Primero descarga TODOS los bloques; solo si todos llegaron bien, borra la
    tabla e inserta en una sola transacción. Si la API falla a mitad de camino,
    la tabla queda intacta (antes quedaba vacía o a medias).
    """
    fecha_inicio = datetime(2025, 1, 1)
    fecha_fin = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
 
    todos_los_registros = []
    for fechaini_str, fechafin_str in _iterar_bloques_meses(fecha_inicio, fecha_fin, 2):
        logger.info(f"Consultando API desde {fechaini_str} hasta {fechafin_str}")
        body = _body_api(SERVICE_VENTAS, {"fechaini": fechaini_str, "fechafin": fechafin_str})
        try:
            registros = consultar_api(body, contexto=f"Ventas {fechaini_str}-{fechafin_str}")
        except ApiNoDisponibleError as e:
            logger.error(f"Recarga abortada en el bloque {fechaini_str}-{fechafin_str}: {e}")
            enviar_alerta_correo(
                datetime.now().strftime("%Y%m%d"),
                razon="No fue posible consultar la información de ventas en el sistema. "
                      "La información existente no se modificó.",
                proceso="Ventas (recarga completa)",
                detalle=str(e),
            )
            return
        todos_los_registros.extend(registros)
        logger.info(f"Total acumulado: {len(todos_los_registros)} registros")
 
    if not todos_los_registros:
        enviar_alerta_correo(
            datetime.now().strftime("%Y%m%d"),
            razon="El sistema no devolvió información de ventas. La información existente no se modificó.",
            proceso="Ventas (recarga completa)",
        )
        return
 
    with transaction.atomic():
        Venta.objects.all().delete()
        Venta.objects.bulk_create(
            [_crear_venta(item) for item in todos_los_registros],
            batch_size=1000,
        )
    logger.info(f"Recarga completa: {len(todos_los_registros)} registros insertados en Venta")
 
 
@alerta_si_falla("Ventas diarias")
def guardar_productos_diarios():
    fecha_actual = datetime.now().strftime("%Y%m%d")
    # fecha_actual = "20260514"
    body = _body_api(SERVICE_VENTAS, {"fechaini": fecha_actual, "fechafin": fecha_actual})
 
    # 1) Consultar la API (con reintentos)
    try:
        data = consultar_api(body, contexto=f"Ventas diarias {fecha_actual}")
    except ApiNoDisponibleError as e:
        logger.error(f"No se pudieron obtener las ventas del {fecha_actual}: {e}")
        enviar_alerta_correo(
            fecha_actual,
            razon="El sistema no respondió después de varios intentos. "
                  "Las ventas del día no se guardaron.",
            proceso="Ventas diarias",
            detalle=str(e),
        )
        return
 
    logger.info(f"Se obtuvieron {len(data)} productos de la API")
    if not data:
        logger.warning(f"La API retornó 0 productos para la fecha {fecha_actual}")
        enviar_alerta_correo(
            fecha_actual,
            razon="El sistema no devolvió ventas para esta fecha.",
            proceso="Ventas diarias",
        )
        return
 
    # 2) Guardar en BD
    try:
        _insertar_ventas_nuevas(data)
    except Exception as e:
        logger.exception(f"Error al guardar las ventas del {fecha_actual} en la base de datos: {e}")
        enviar_alerta_correo(
            fecha_actual,
            razon="No se pudieron guardar las ventas del día.",
            proceso="Ventas diarias",
            detalle=traceback.format_exc(),
        )
 
 
# ═════════════════════════════════════════════════════════════════════════════
#  EXPORTACIONES A EXCEL
# ═════════════════════════════════════════════════════════════════════════════
def exportar_a_excel(registros):
    """
    Exporta los registros acumulados a un archivo Excel
    """
    try:
        df = pd.DataFrame(registros)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        nombre_archivo = f"ventas_exportadas_{timestamp}.xlsx"
        df.to_excel(nombre_archivo, index=False, engine='openpyxl')
        logger.info(f"Excel generado exitosamente: {nombre_archivo}")
        logger.info(f"Total de registros exportados: {len(registros)}")
        return nombre_archivo
    except Exception as e:
        logger.error(f"Error al exportar a Excel: {e}")
        return None
 
 
def exportar_bd_a_excel(fecha_inicio=None, fecha_fin=None, nombre_archivo=None):
    """
    Exporta datos de la tabla Venta a Excel con filtro opcional por fechas.
 
    Args:
        fecha_inicio: Fecha inicial del filtro (datetime o string 'YYYY-MM-DD'). Si es None, toma desde el registro más antiguo.
        fecha_fin: Fecha final del filtro (datetime o string 'YYYY-MM-DD'). Si es None, toma hasta el registro más reciente.
        nombre_archivo: Nombre personalizado para el archivo. Si es None, genera uno automático.
 
    Returns:
        str: Ruta del archivo Excel generado, o None si hay error.
    """
    try:
        logger.info("=== Iniciando exportación desde Base de Datos ===")
 
        if isinstance(fecha_inicio, str):
            fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d')
        if isinstance(fecha_fin, str):
            fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d')
 
        queryset = Venta.objects.all()
 
        if fecha_inicio:
            fecha_inicio_str = fecha_inicio.strftime('%Y%m%d')
            queryset = queryset.filter(fecha__gte=fecha_inicio_str)
            logger.info(f"Filtro aplicado: fecha >= {fecha_inicio_str}")
 
        if fecha_fin:
            fecha_fin_str = fecha_fin.strftime('%Y%m%d')
            queryset = queryset.filter(fecha__lte=fecha_fin_str)
            logger.info(f"Filtro aplicado: fecha <= {fecha_fin_str}")
 
        total_registros = queryset.count()
        logger.info(f"Total de registros encontrados: {total_registros}")
 
        if total_registros == 0:
            logger.warning("⚠️ No se encontraron registros con los filtros aplicados")
            return None
 
        logger.info("Extrayendo datos de la base de datos...")
        registros = list(queryset.values(*CAMPOS_VENTA))
        logger.info(f"Datos extraídos: {len(registros)} registros")
 
        df = pd.DataFrame(registros)
 
        COLUMNAS_DECIMALES = [
            'iva_porc', 'precio_b', 'precio_d', 'dcto1', 'descuento', 'subtotal',
            'iva', 'venta', 'costo_ult', 'costo_pro', 'costo_vta'
        ]
        COLUMNAS_ENTERAS = ['yyyy', 'mm', 'dd', 'numero', 'cantidad', 'tpper']
 
        for col in COLUMNAS_DECIMALES:
            df[col] = pd.to_numeric(
                df[col].astype(str).str.replace(',', '.', regex=False),
                errors='coerce'
            ).astype('float64')
 
        for col in COLUMNAS_ENTERAS:
            df[col] = pd.to_numeric(df[col], errors='coerce').astype('Int64')
 
        if not nombre_archivo:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            rango = ""
            if fecha_inicio and fecha_fin:
                rango = f"_{fecha_inicio.strftime('%Y%m%d')}_a_{fecha_fin.strftime('%Y%m%d')}"
            elif fecha_inicio:
                rango = f"_desde_{fecha_inicio.strftime('%Y%m%d')}"
            elif fecha_fin:
                rango = f"_hasta_{fecha_fin.strftime('%Y%m%d')}"
            nombre_archivo = f"ventas_bd{rango}_{timestamp}.xlsx"
 
        logger.info(f"Guardando archivo Excel: {nombre_archivo}")
        with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Ventas')
            ws = writer.sheets['Ventas']
            for idx, col in enumerate(df.columns, start=1):
                if col in COLUMNAS_DECIMALES:
                    for (celda,) in ws.iter_rows(min_row=2, min_col=idx, max_col=idx):
                        celda.number_format = '#,##0.00'
 
        ruta_completa = os.path.abspath(nombre_archivo)
 
        logger.info("=" * 60)
        logger.info(f"✅ Excel generado exitosamente")
        logger.info(f"📁 Archivo: {nombre_archivo}")
        logger.info(f"📍 Ubicación: {ruta_completa}")
        logger.info(f"📊 Registros exportados: {len(registros):,}")
        logger.info(f"📋 Columnas: {len(df.columns)}")
        logger.info("=" * 60)
 
        return ruta_completa
 
    except Exception as e:
        logger.error(f"❌ Error al exportar BD a Excel: {e}")
        logger.error(traceback.format_exc())
        return None
 
 
def guardar_productos_desde_excel(ruta_excel: str):
    """
    Lee productos desde un archivo Excel y los guarda en la base de datos.
 
    Args:
        ruta_excel: Ruta al archivo Excel (.xlsx o .xls)
    """
    try:
        COLUMNAS_EXCEL_A_MODELO = {
            "YYYY":         "yyyy",
            "MM":           "mm",
            "DD":           "dd",
            "DOCFECHA":     "fecha",
            "HORA":         "hora",
            "DOCCLASE":     "clase",
            "DOCTIPO":      "tipo",
            "DOCNUMERO":    "numero",
            "DOCVENDE":     "ven_cob",
            "VENCEDULA":    "ven_cc",
            "VENNOMBRE":    "ven_nom",
            "DOCVINCULA":   "ccnit",
            "VINNOMBRE":    "cliente_nom",
            "VINTELEFON":   "telef",
            "VINCIUDAD":    "ciudad",
            "VINDIRECCI":   "direccion",
            "VINGRUPO":     "cliente_grp",
            "VGRNOMBRE":    "cliente_grp_nom",
            "CIUNOMBRE":    "ciudad_nom",
            "VINNEWFEC":    "cliente_creado",
            "MCNZONA":      "zona",
            "ZONNOMBRE":    "zona_nom",
            "MCNBODEGA":    "bod",
            "BODNOMBRE":    "bod_nom",
            "MCNINDINV":    "indinv",
            "MCNPRODUCT":   "sku",
            "MCNUNIDAD":    "umd",
            "PRONOMBRE":    "sku_nom",
            "PROMARCA":     "marca",
            "MARNOMBRE":    "marca_nom",
            "PROLINEA":     "linea",
            "LINNOMBRE":    "linea_nom",
            "PROCATEG1":    "categ1",
            "PARNOMBRE":    "categ1_nom",
            "PROCATEG2":    "categ2",
            "PARNOMBRE1":   "categ2_nom",
            "NOM_GRUPO":    "proveedor_nom",
            "PROPROVEE":    "proveedor",
            "DOCDETALLE":   "detalle",
            "LISTAP":       "listap",
            "METODO_PAG":   "metodo_pago",
            "MCNIVAPORC":   "iva_porc",
            "MCNCANTID":    "cantidad",
            "MCNPRECIOB":   "precio_b",
            "MCNPRECIOD":   "precio_d",
            "DCTO":         "dcto1",
            "DESCUENTO":    "descuento",
            "SUBTOTAL":     "subtotal",
            "IVA":          "iva",
            "VENTA":        "venta",
            "COSTO_ULT":    "costo_ult",
            "COSTO_PRO":    "costo_pro",
            "COSTO_VTA":    "costo_vta",
        }
        df = pd.read_excel(ruta_excel)
        logger.info(f"Se leyeron {len(df)} filas del archivo: {ruta_excel}")
 
        columnas_faltantes = set(COLUMNAS_EXCEL_A_MODELO.keys()) - set(df.columns)
        if columnas_faltantes:
            logger.error(f"El Excel no tiene las columnas requeridas: {columnas_faltantes}")
            return
        df = df.rename(columns=COLUMNAS_EXCEL_A_MODELO)
        df = df.where(pd.notna(df), None)
 
        existing_combinations = set(
            Venta.objects.values_list('sku', 'sku_nom', 'numero', 'fecha')
        )
 
        productos_guardados = []
        for _, item in df.iterrows():
            key = (item['sku'], item['sku_nom'], item['numero'], item['fecha'])
            if key in existing_combinations:
                continue
            CAMPOS_OPCIONALES = ('tpper', 'categ3_nom')  # pueden no venir en el Excel
            datos = {campo: item[campo] for campo in CAMPOS_VENTA if campo not in CAMPOS_OPCIONALES}
            for campo in CAMPOS_OPCIONALES:
                datos[campo] = item.get(campo)
            productos_guardados.append(Venta(**datos))
 
        if productos_guardados:
            Venta.objects.bulk_create(productos_guardados, batch_size=1000)
            logger.info(f"Se guardaron {len(productos_guardados)} productos en la base de datos")
        else:
            logger.info("No se guardaron productos nuevos (todos ya existían o el Excel estaba vacío)")
 
    except FileNotFoundError:
        logger.error(f"No se encontró el archivo: {ruta_excel}")
    except Exception as e:
        logger.error(f"Error al procesar el Excel o guardar en la base de datos: {e}")
 
 
# ═════════════════════════════════════════════════════════════════════════════
#  INVENTARIO
# ═════════════════════════════════════════════════════════════════════════════
def _body_inventario(bods):
    return _body_api(SERVICE_INVENTARIO, {
        "usrmng": "INTG",
        "tipoinv": "INVGN",
        "emp": "101",
        "bods": list(bods),
    })
 
TODAS_LAS_BODEGAS = ['0101', '0102', '0105', '0201', '0202', '0205',
                     '0301', '0302', '0305', '0401', '0402', '0405']
 
 
@alerta_si_falla("Corte de inventario")
def cargar_inv():
    """Guarda una foto del inventario de todas las bodegas con fecha_corte."""
    proceso = "Corte de inventario"
    fecha_hoy = datetime.now().strftime("%Y%m%d")
    logger.info(f"Iniciando la sincronización con la API y las bodegas {', '.join(TODAS_LAS_BODEGAS)}.")
 
    try:
        data = consultar_api(_body_inventario(TODAS_LAS_BODEGAS), contexto=proceso)
    except ApiNoDisponibleError as e:
        logger.error(f"[{proceso}] La API no respondió: {e}")
        enviar_alerta_correo(
            fecha_hoy,
            razon="El sistema no respondió después de varios intentos. "
                  "No se guardó el corte de inventario.",
            proceso=proceso,
            detalle=str(e),
        )
        return HttpResponse("API no disponible", status=503)
 
    if not data:
        logger.warning(f"[{proceso}] La API no devolvió datos para guardar.")
        enviar_alerta_correo(
            fecha_hoy,
            razon="El sistema no devolvió información de inventario. No se guardó el corte.",
            proceso=proceso,
        )
        return HttpResponse("No hay datos para guardar", status=204)
 
    try:
        fecha_corte = timezone.now().replace(microsecond=0)
        nuevos_objetos = [
            Inventario(
                cta=item["cta"],
                marca=item["marca"],
                marca_nom=item["marca_nom"],
                sku=item["sku"],
                sku_nom=item["sku_nom"],
                lpt=item["lpt"],
                bod=item["bod"],
                bod_nom=item["bod_nom"],
                fecha_corte=fecha_corte,
                inv_saldo=item["inv_saldo"],
                inv_trsto=item["inv_trsto"],
                vlr_unit=item["vlr_unit"],
                vlr_total=item["vlr_total"],
            )
            for item in data
        ]
        with transaction.atomic():
            Inventario.objects.bulk_create(nuevos_objetos, batch_size=1000)
        logger.info(f"Se crearon {len(nuevos_objetos)} registros con fecha_corte={fecha_corte}.")
        return HttpResponse("Sincronización completada.", status=200)
 
    except Exception as e:
        logger.exception(f"[{proceso}] Error al guardar inventario: {e}")
        enviar_alerta_correo(
            fecha_hoy,
            razon="No se pudo guardar el corte de inventario.",
            proceso=proceso,
            detalle=traceback.format_exc(),
        )
        return HttpResponse("Error interno", status=500)
 
 
def cargar_inv_desde_excel(archivo_excel):
    logger.info("Iniciando la sincronización desde Excel para las bodegas 0202 y 0205.")
 
    BODEGAS_SYNC = ['0202', '0205']
 
    try:
        try:
            df = pd.read_excel(archivo_excel, dtype=str)
        except Exception as e:
            logger.error(f"No se pudo leer el archivo Excel: {e}")
            return HttpResponse("Error al leer el archivo Excel", status=400)
 
        columnas_requeridas = {
            "MCNCUENTA", "PROMARCA", "MARNOMBRE", "MCNPRODUCT", "PRONOMBRE",
            "FECVENCE", "MCNBODEGA", "BODNOMBRE", "SALDO",
            "UNDS_TRSTO", "VRUNIT", "VRTOTAL",
        }
        columnas_faltantes = columnas_requeridas - set(df.columns)
        if columnas_faltantes:
            logger.error(f"El Excel no contiene las columnas: {columnas_faltantes}")
            return HttpResponse(
                f"Columnas faltantes en el Excel: {columnas_faltantes}", status=400
            )
 
        df = df[df["MCNBODEGA"].isin(BODEGAS_SYNC)].copy()
 
        if df.empty:
            logger.info(f"El Excel no contiene datos para las bodegas {BODEGAS_SYNC}.")
            return HttpResponse("No hay datos para guardar", status=204)
 
        for col in ["SALDO", "UNDS_TRSTO", "VRUNIT", "VRTOTAL"]:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
 
        data = df.to_dict(orient="records")
 
        claves_excel = set()
        data_mapping = {}
        for item in data:
            clave = (
                item["MCNCUENTA"],
                item["MCNPRODUCT"],
                item["MCNBODEGA"],
                item["FECVENCE"]
            )
            claves_excel.add(clave)
            data_mapping[clave] = item
 
        with transaction.atomic():
            todos_existentes = Inventario.objects.filter(
                bod__in=BODEGAS_SYNC
            ).values_list("cta", "sku", "bod", "lpt", "id")
 
            existentes_dict = {}
            claves_existentes = set()
            for cta, sku, bod, lpt, pk in todos_existentes:
                clave = (cta, sku, bod, lpt)
                claves_existentes.add(clave)
                existentes_dict[clave] = pk
 
            nuevos_objetos = []
            for clave in claves_excel:
                if clave not in claves_existentes:
                    item = data_mapping[clave]
                    nuevos_objetos.append(
                        Inventario(
                            cta=item["MCNCUENTA"],
                            marca=item["PROMARCA"],
                            marca_nom=item["MARNOMBRE"],
                            sku=item["MCNPRODUCT"],
                            sku_nom=item["PRONOMBRE"],
                            lpt=item["FECVENCE"],
                            bod=item["MCNBODEGA"],
                            bod_nom=item["BODNOMBRE"],
                            inv_saldo=item["SALDO"],
                            inv_trsto=item["UNDS_TRSTO"],
                            vlr_unit=item["VRUNIT"],
                            vlr_total=item["VRTOTAL"],
                        )
                    )
 
            if nuevos_objetos:
                Inventario.objects.bulk_create(nuevos_objetos, batch_size=1000)
                logger.info(f"Se crearon {len(nuevos_objetos)} registros nuevos.")
 
            claves_a_actualizar = claves_excel & claves_existentes
            if claves_a_actualizar:
                ids_actualizar = [existentes_dict[clave] for clave in claves_a_actualizar]
                existentes_qs = Inventario.objects.filter(id__in=ids_actualizar)
 
                registros_a_actualizar = []
                for inv in existentes_qs:
                    clave = (inv.cta, inv.sku, inv.bod, inv.lpt)
                    item = data_mapping.get(clave)
                    if item is None:
                        continue
                    nuevo_saldo = item["SALDO"]
                    nuevo_trsto = item["UNDS_TRSTO"]
                    if inv.inv_saldo != nuevo_saldo or inv.inv_trsto != nuevo_trsto:
                        inv.inv_saldo = nuevo_saldo
                        inv.inv_trsto = nuevo_trsto
                        inv.vlr_unit = item["VRUNIT"]
                        inv.vlr_total = item["VRTOTAL"]
                        registros_a_actualizar.append(inv)
 
                if registros_a_actualizar:
                    Inventario.objects.bulk_update(
                        registros_a_actualizar,
                        ["inv_saldo", "inv_trsto", "vlr_unit", "vlr_total"],
                        batch_size=1000
                    )
                    logger.info(f"Se actualizaron {len(registros_a_actualizar)} registros existentes.")
 
            claves_a_cero = claves_existentes - claves_excel
            if claves_a_cero:
                ids_a_cero = [existentes_dict[clave] for clave in claves_a_cero]
                cantidad_cero = Inventario.objects.filter(
                    id__in=ids_a_cero,
                    inv_saldo__gt=0
                ).update(inv_saldo=0)
                if cantidad_cero > 0:
                    logger.info(
                        f"Se pusieron en saldo=0 {cantidad_cero} registros "
                        "que no aparecieron en el Excel."
                    )
 
        logger.info("Sincronización desde Excel completada.")
        return HttpResponse("Sincronización desde Excel completada.", status=200)
 
    except Exception as e:
        logger.error(f"Error al sincronizar inventario desde Excel: {e}")
        return HttpResponse("Error interno", status=500)
 
 
# ═════════════════════════════════════════════════════════════════════════════
#  CONFIGURACIÓN PROVEEDOR / SKU
# ═════════════════════════════════════════════════════════════════════════════
def _to_bool(valor) -> bool:
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return False
    return str(valor).strip().lower() in ('true', '1', 'sí', 'si', 'x', 'yes', 'verdadero')
 
 
def _to_int_or_none(valor):
    if valor is None or str(valor).strip() in ('', '-', 'none', 'null'):
        return None
    try:
        return int(float(valor))
    except (ValueError, TypeError):
        return None
 
 
def _normalizar_col_base(valor) -> str:
    valor = str(valor or '').strip().lower()
    if valor in ('cantidadx3', 'cantidad_x3', 'x3', 'cantidad x3', 'cantidad_3', 'cantidad3', '3 meses', '3meses', '3mes'):
        return 'cantidadx3'
    if valor in ('cantidad', 'cantidad_1', 'cantidad1', 'x1', 'un_mes', '1_mes', 'cantidad 1 mes', '1mes', '1 mes'):
        return 'cantidad'
    return 'stock_seguridad'
 
 
def _parsear_texto_pegado(texto: str):
    """
    Acepta texto separado por tabs (pegado de Excel) o por comas.
    Detecta si la primera fila es encabezado.
    """
    texto = (texto or '').strip('\n\r ')
    if not texto:
        return [], []
 
    primera_linea = texto.splitlines()[0]
    delim = '\t' if '\t' in primera_linea else ','
 
    lector = csv.reader(io.StringIO(texto), delimiter=delim)
    filas = [f for f in lector if any(c.strip() for c in f)]
    if not filas:
        return [], []
 
    encabezado_normalizado = [c.strip().lower() for c in filas[0]]
    tiene_encabezado = encabezado_normalizado[:2] == ['proveedor', 'sku']
    filas_datos = filas[1:] if tiene_encabezado else filas
 
    registros, errores = [], []
    for i, fila in enumerate(filas_datos, start=(2 if tiene_encabezado else 1)):
        if len(fila) < 2:
            errores.append(f"Fila {i}: faltan columnas (mínimo proveedor y sku).")
            continue
        fila = fila + [''] * (6 - len(fila))
        proveedor, sku, habilitado, col_base, multiplo, dias_inv = fila[:6]
        if not proveedor.strip() or not sku.strip():
            errores.append(f"Fila {i}: proveedor o sku vacío, se omite.")
            continue
        registros.append({
            'proveedor': proveedor.strip(),
            'sku': sku.strip(),
            'habilitado_traslado': _to_bool(habilitado),
            'col_base': _normalizar_col_base(col_base),
            'multiplo': _to_int_or_none(multiplo),
            'dias_inventario': _to_int_or_none(dias_inv),
        })
    return registros, errores
 
 
def _parsear_excel(archivo):
    wb = load_workbook(archivo, data_only=True)
    ws = wb.active
 
    filas_iter = ws.iter_rows(values_only=True)
    encabezado = [str(c).strip().lower() if c else '' for c in next(filas_iter)]
 
    def idx(*nombres):
        for n in nombres:
            if n in encabezado:
                return encabezado.index(n)
        return None
 
    i_prov = idx('proveedor', 'marca_nom')
    i_sku = idx('sku')
    i_hab = idx('habilitado', 'traslado', 'habilitado_traslado')
    i_col = idx('col_base', 'metodo', 'columna_base')
    i_mul = idx('multiplo', 'múltiplo')
    i_dias = idx('dias_inventario', 'dias_inv', 'días_inventario', 'dias')
 
    if i_prov is None or i_sku is None:
        raise ValueError("El archivo debe tener columnas 'proveedor' y 'sku' en el encabezado.")
 
    registros, errores = [], []
    for i, fila in enumerate(filas_iter, start=2):
        if fila is None or all(c is None for c in fila):
            continue
        proveedor = fila[i_prov]
        sku = fila[i_sku]
        if not proveedor or not sku:
            errores.append(f"Fila {i}: proveedor o sku vacío, se omite.")
            continue
        registros.append({
            'proveedor': str(proveedor).strip(),
            'sku': str(sku).strip(),
            'habilitado_traslado': _to_bool(fila[i_hab]) if i_hab is not None else False,
            'col_base': _normalizar_col_base(fila[i_col]) if i_col is not None else 'stock_seguridad',
            'multiplo': _to_int_or_none(fila[i_mul]) if i_mul is not None else None,
            'dias_inventario': _to_int_or_none(fila[i_dias]) if i_dias is not None else None,
        })
    return registros, errores
 
 
def cargar_config_proveedores(request):
    if request.method == 'POST':
        modo = request.POST.get('modo', 'pegar')
        reemplazar_todo = request.POST.get('reemplazar_todo') == 'on'
 
        try:
            if modo == 'archivo':
                archivo = request.FILES.get('archivo_excel')
                if not archivo:
                    messages.error(request, "Debes seleccionar un archivo Excel.")
                    return redirect('cargar_config_proveedores')
                registros, errores = _parsear_excel(archivo)
            else:
                texto = request.POST.get('texto_pegado', '')
                if not texto.strip():
                    messages.error(request, "Debes pegar los datos en el cuadro de texto.")
                    return redirect('cargar_config_proveedores')
                registros, errores = _parsear_texto_pegado(texto)
        except Exception as e:
            messages.error(request, f"Error leyendo los datos: {e}")
            return redirect('cargar_config_proveedores')
 
        if not registros:
            messages.error(request, "No se encontraron registros válidos para cargar.")
            return redirect('cargar_config_proveedores')
 
        with transaction.atomic():
            if reemplazar_todo:
                ConfigProveedorSku.objects.all().delete()
                ConfigProveedorSku.objects.bulk_create(
                    [ConfigProveedorSku(**r) for r in registros],
                    batch_size=500,
                )
            else:
                for r in registros:
                    ConfigProveedorSku.objects.update_or_create(
                        proveedor=r['proveedor'], sku=r['sku'],
                        defaults={
                            'habilitado_traslado': r['habilitado_traslado'],
                            'col_base': r['col_base'],
                            'multiplo': r['multiplo'],
                            'dias_inventario': r['dias_inventario'],
                        }
                    )
 
        msg = f"{len(registros)} registros guardados correctamente."
        if errores:
            msg += f" ({len(errores)} filas omitidas por errores)"
        messages.success(request, msg)
        for e in errores[:20]:
            messages.warning(request, e)
 
        return redirect('cargar_config_proveedores')
 
    # GET
    total_actual = ConfigProveedorSku.objects.count()
    registros = ConfigProveedorSku.objects.order_by('proveedor', 'sku')[:200]
    return render(request, 'bot_bd/cargar_config_proveedores.html', {
        'total_actual': total_actual,
        'registros': registros,
    })
 
 
def descargar_plantilla_config_proveedores(request):
    ruta = os.path.join(settings.BASE_DIR, 'bot_bd', 'static', 'plantillas', 'plantilla_config_proveedores.xlsx')
    if not os.path.exists(ruta):
        raise Http404("La plantilla no está disponible.")
    return FileResponse(
        open(ruta, 'rb'),
        as_attachment=True,
        filename='plantilla_config_proveedores.xlsx'
    )
 