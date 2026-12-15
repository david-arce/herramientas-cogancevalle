from datetime import datetime, timedelta
import hashlib
import math
from io import BytesIO
import logging
import time
from django.db.models import Q
from django.shortcuts import render, redirect, HttpResponse
from django.contrib import messages
from django.db import transaction
import re
import unicodedata
from django.http.response import JsonResponse
from django.views.decorators.http import require_GET
import pandas as pd
from .models import ClienteElanco, ConfigProveedorSku, Producto
from .views_proveedores import puede_configurar_proveedores
import json
import requests
from django.contrib.auth.decorators import login_required
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied
from pronosticosWebApp.models import PronosticoMoviln3, PronosticoMoviln4, PronosticoMoviln5, PronosticoSes, PronosticoSed, Demanda, PronosticoFinal, TrasladoResumenSede
from django.core.cache import cache
from herramientas_cg.frontend import (
    api_login_required, api_permission_required, mensajes_json, pantalla_react,
)
logger = logging.getLogger(__name__)


# Pantalla de pronósticos (React). Los datos salen de api_contexto, /lista/, /chart/...
@pantalla_react
@login_required
@permission_required('pronosticosWebApp.view_demanda', raise_exception=True)
def dashboard(request):
    return None


def _filtros_pronosticos():
    ctx = cache.get('pron_filtros')
    if ctx is None:
        filas = (Demanda.objects
                 .values_list('sku', 'sku_nom', 'marca_nom', 'sede')
                 .distinct().order_by('sku', 'sede'))
        ctx = {
            'items':       list(dict.fromkeys(f[0] for f in filas)),
            'productos':   list(dict.fromkeys(f[1] for f in filas)),
            'proveedores': list(dict.fromkeys(f[2] for f in filas)),
            'sedes':       list(dict.fromkeys(f[3] for f in filas)),
        }
        cache.set('pron_filtros', ctx, 60 * 30)
    return ctx


@require_GET
@api_permission_required('pronosticosWebApp.view_demanda')
def api_contexto(request):
    """Filtros de la pantalla de pronósticos y los botones que ve el usuario."""
    # El permiso depende del usuario: se agrega fuera del contexto cacheado
    return JsonResponse({
        **_filtros_pronosticos(),
        'puede_clientes_elanco': puede_cargar_clientes_elanco(request.user),
        'puede_config_proveedores': puede_configurar_proveedores(request.user),
    })

@api_login_required
def send_data(request):
    if request.method == 'POST':
        data = json.loads(request.body)
        global selected_rows
        selected_rows = data.get('selectedRows', [])
        request.session['sku'] = selected_rows[2]  # Guardar sku en la sesión
        request.session['sku_nom'] = selected_rows[4]  # Guardar sku_nom
        request.session['bod'] = selected_rows[1]  # Guardar bod en la sesión
        request.session['sede'] = selected_rows[8]  # Guardar sede en
        request.session['marca_nom'] = selected_rows[7]  # Guardar marca_nom en la sesión
        
        return JsonResponse({"status": "success", "message": "Datos recibidos correctamente"}) 
    else:
        return JsonResponse({"status": "error", "message": "Método no permitido"}, status=405)

@api_login_required
def demanda(request):
    qs = PronosticoFinal.objects.all()

    # Leer filtros desde query params
    items      = request.GET.getlist('item')       # ?item=X&item=Y
    proveedores = request.GET.getlist('proveedor')
    productos  = request.GET.getlist('producto')
    sedes      = request.GET.getlist('sede')
    
    if items:
        qs = qs.filter(item__in=items)
    if proveedores:
        qs = qs.filter(proveedor__in=proveedores)
    if productos:
        qs = qs.filter(producto__in=productos)
    if sedes:
        qs = qs.filter(sede__in=sedes)

    meses = leer_meses(request.GET.get('meses'))

    data = list(qs.values(
        'id', 'bodega', 'item', 'codigo', 'producto', 'unimed',
        'lotepro', 'proveedor', 'sede', 'cantidad',
        'stock', 'cantidadx3', 'precio', 'fecha', 'detalle', 'categ3_nom',
        'pronostico_mes', 'inventario'
    ))
    for fila in data:
        fila['cantidad_n'] = calcular_cantidad_n(
            fila.pop('pronostico_mes'), fila.pop('inventario'), meses
        )
    return JsonResponse({"productos": data, "meses": meses})


MESES_POR_DEFECTO = 1.0
MESES_MAXIMO = 36.0


def leer_meses(valor) -> float:
    """
    Convierte los meses digitados en el filtro a número.
    Acepta decimales con punto o coma: '3.5' o '3,5' = 3 meses y 15 días.
    Si el valor no es válido o es <= 0 se usa MESES_POR_DEFECTO.
    """
    try:
        meses = float(str(valor).strip().replace(',', '.'))
    except (TypeError, ValueError):
        return MESES_POR_DEFECTO
    if not math.isfinite(meses) or meses <= 0:
        return MESES_POR_DEFECTO
    return min(meses, MESES_MAXIMO)


def calcular_cantidad_n(pronostico_mes, inventario, meses):
    """
    Cantidad a comprar para N meses, con la misma lógica de
    CANTIDAD 1 MES y CANTIDAD 3 MESES:
        ceil(pronóstico mensual * N - inventario)
    Devuelve None si la fila aún no tiene la base calculada
    (pronostico_final generado antes de este cambio).
    """
    if pronostico_mes is None:
        return None
    # round(..., 6) evita que errores de coma flotante suban una unidad de más
    return math.ceil(round(pronostico_mes * meses - (inventario or 0), 6))

def short_hash(valor: str, length: int = 6) -> str:
    return hashlib.md5(valor.encode()).hexdigest()[:length]

# exportar a excel elanco
@login_required
def export_elanco(request):
    hoy = datetime.now().date()
    primer_dia_mes_actual = hoy.replace(day=1)
    ultimo_dia_mes_anterior = primer_dia_mes_actual - timedelta(days=1)
    primer_dia_mes_anterior = ultimo_dia_mes_anterior.replace(day=1)

    fecha_inicio = primer_dia_mes_anterior.strftime("%Y%m%d")
    fecha_fin = ultimo_dia_mes_anterior.strftime("%Y%m%d")

    productos = Producto.objects.filter(
        fecha__range=(fecha_inicio, fecha_fin),
        marca__in=["0004"],
    )
    # Clientes que se muestran sin codificar (tabla clientes_elanco): ccnit -> razón social
    clientes_visibles = dict(ClienteElanco.objects.values_list('ccnit', 'razon_social'))

    salida = []
    for p in productos:
        # Vendedor: tal como viene de la BD (sin codificar)
        ven_cob_val = p.ven_cob or ""
        ven_nom_val = p.ven_nom or ""

        ccnit_normalizado = normalizar_ccnit(p.ccnit)
        if ccnit_normalizado in clientes_visibles:
            # Cliente registrado en clientes_elanco -> sin codificar
            ccnit_val = p.ccnit
            ccnit_nom_val = clientes_visibles[ccnit_normalizado] or p.cliente_nom
        elif p.tpper == 1:
            # Persona natural no registrada -> se sigue codificando
            ccnit_val = short_hash(p.ccnit)
            ccnit_nom_val = "cliente_" + ccnit_val
        else:
            ccnit_val = p.ccnit
            ccnit_nom_val = p.cliente_nom

        dopr_ven = "venta" if p.tipo in ["A4", "B2", "C3", "T1"] else "devolución"

        fecha_formateada = p.fecha
        if isinstance(p.fecha, str) and len(p.fecha) == 8:
            fecha_formateada = f"{p.fecha[6:]}/{p.fecha[4:6]}/{p.fecha[:4]}"

        venta_formateada = f"{abs(p.venta):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        salida.append({
            "Distributor SAP Code": "50045723",
            "Distributor Name": "COOP GANA DEL CTRO Y NTE VALLE",
            "Customer CNPJ or CPF": ccnit_val,
            "Company Name or Customer Name": ccnit_nom_val,
            "Customer State": "Colombia",
            "Customer City": "Colombia",
            "Date of Invoice": fecha_formateada,
            "Invoice Number": p.numero,
            "Distributor Product Code": p.sku,
            "Distributor Product Name": p.sku_nom,
            "Product Sold Quantity": abs(p.cantidad),
            "Value": venta_formateada,
            "Sales Operations Classification": dopr_ven,
            "CFOP Number": p.zona,
            "Zone Code Sales": ven_cob_val,
            "Sales Zone Distribtuor": ven_nom_val,
            "State or Producer Registration Number": "",
            "Customer Grouping": "Natural" if p.tpper == 1 else "Juridica",
            "Customer ZIP Code": p.ciudad,
            "Customer Address": "" if p.tpper == 1 else p.direccion,
            "Customer Phone": "" if p.tpper == 1 else p.telef,
            "Customer Email": "",
            "BU divisions": "",
            "Shop Type that made the purchase": "",
        })

    buffer = BytesIO()
    pd.DataFrame(salida).to_excel(buffer, index=False)
    buffer.seek(0)
    
    MESES_ES = {
    1: "enero", 2: "febrero", 3: "marzo", 4: "abril",
    5: "mayo", 6: "junio", 7: "julio", 8: "agosto",
    9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre"
    }

    # fecha_inicio varía dinámicamente
    fecha = datetime.strptime(fecha_inicio, "%Y%m%d")
    nombre_archivo = f"elanco_{MESES_ES[fecha.month]}_{fecha.year}.xlsx"
    response = HttpResponse(
        buffer.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
    return response

# ─────────────────────────────────────────────────────────────────────────────
# Clientes Elanco: clientes que se muestran sin codificar en export_elanco.
# Solo superusuarios y los usuarios de USUARIOS_CLIENTES_ELANCO pueden ver y cargar la tabla.
# ─────────────────────────────────────────────────────────────────────────────
EXTENSIONES_EXCEL = ('.xlsx', '.xlsm')
TAMANO_MAXIMO_EXCEL = 5 * 1024 * 1024  # 5 MB

# Nombres de encabezado aceptados (se comparan sin tildes, espacios ni signos)
ENCABEZADOS_CCNIT = {'ccnit', 'nit', 'cedula', 'cc', 'documento', 'identificacion', 'ccnitcliente'}
ENCABEZADOS_RAZON = {'razonsocial', 'razon', 'nombre', 'cliente', 'nombrecliente', 'clientenom'}


# Usuarios (además de los superusuarios) que pueden cargar la lista de clientes Elanco
USUARIOS_CLIENTES_ELANCO = ("EVO",)


def puede_cargar_clientes_elanco(user):
    return user.is_authenticated and (
        user.is_superuser or user.username in USUARIOS_CLIENTES_ELANCO
    )


def normalizar_ccnit(valor) -> str:
    """
    Deja el ccnit con el mismo formato de productos_venta (solo dígitos, sin DV):
      '900.062.314-1' -> '900062314' | 900062314.0 -> '900062314' | ' 4618974 ' -> '4618974'
    """
    if valor is None:
        return ''
    texto = str(valor).strip()
    if texto.lower() in ('', 'nan', 'none'):
        return ''
    if re.fullmatch(r'\d+\.0+', texto):          # número leído como decimal desde Excel
        texto = texto.split('.')[0]
    texto = texto.split('-')[0]                   # quitar dígito de verificación
    return re.sub(r'[^0-9A-Za-z]', '', texto)     # quitar puntos, comas y espacios


def _normalizar_encabezado(texto) -> str:
    texto = unicodedata.normalize('NFKD', str(texto)).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]', '', texto.lower())


FILAS_BUSQUEDA_ENCABEZADO = 20  # el encabezado puede no estar en la fila 1


def _buscar_columnas_clientes(hojas):
    """
    Recorre las hojas (en orden) y las primeras filas de cada una buscando una fila
    que tenga a la vez un encabezado de CCNIT y uno de RAZON SOCIAL.
    Devuelve (df, fila_encabezado, col_ccnit, col_razon) o None si no lo encuentra.
    """
    for df in hojas.values():
        for i in range(min(FILAS_BUSQUEDA_ENCABEZADO, len(df))):
            col_ccnit = col_razon = None
            for col, valor in df.iloc[i].items():
                if valor is None or pd.isna(valor):
                    continue
                encabezado = _normalizar_encabezado(valor)
                if col_ccnit is None and encabezado in ENCABEZADOS_CCNIT:
                    col_ccnit = col
                elif col_razon is None and encabezado in ENCABEZADOS_RAZON:
                    col_razon = col
            if col_ccnit is not None and col_razon is not None:
                return df, i, col_ccnit, col_razon
    return None


def leer_excel_clientes(archivo):
    """
    Lee el Excel y devuelve (registros, resumen).
    registros = {ccnit: razon_social}; si un ccnit se repite, queda la última fila.
    Lanza ValueError con un mensaje para el usuario si el archivo no sirve.
    """
    try:
        # Se leen TODAS las hojas sin asumir dónde está el encabezado
        hojas = pd.read_excel(archivo, sheet_name=None, header=None, dtype=str)
    except Exception as e:
        raise ValueError(f"No se pudo leer el archivo de Excel ({e}).")

    encontrado = _buscar_columnas_clientes(hojas)
    if encontrado is None:
        raise ValueError(
            "No se encontraron las columnas CCNIT y RAZON SOCIAL en ninguna hoja del archivo "
            f"(hojas revisadas: {', '.join(map(str, hojas.keys())) or 'ninguna'}). "
            "Verifica que los encabezados estén escritos así en una misma fila."
        )
    df, fila_encabezado, col_ccnit, col_razon = encontrado

    registros = {}
    sin_ccnit = 0
    filas = 0
    datos = df.iloc[fila_encabezado + 1:]
    for ccnit, razon in zip(datos[col_ccnit], datos[col_razon]):
        filas += 1
        ccnit_ok = normalizar_ccnit(ccnit)
        if not ccnit_ok:
            sin_ccnit += 1
            continue
        razon_ok = '' if razon is None or str(razon).strip().lower() == 'nan' else str(razon).strip()
        registros[ccnit_ok] = razon_ok[:255]

    if not registros:
        raise ValueError("El archivo no tiene filas con CCNIT válido.")

    resumen = {
        'filas': filas,
        'sin_ccnit': sin_ccnit,
        'duplicados': filas - sin_ccnit - len(registros),
    }
    return registros, resumen


def _solo_clientes_elanco(request):
    if not puede_cargar_clientes_elanco(request.user):
        raise PermissionDenied


@pantalla_react
@login_required
def clientes_elanco(request):
    _solo_clientes_elanco(request)


def _cargar_clientes_elanco(request):
    """Reemplaza la lista con la del Excel. Deja el resultado en `messages`."""
    archivo = request.FILES.get('archivo')
    if not archivo:
        messages.error(request, "Selecciona un archivo de Excel.")
        return
    if not archivo.name.lower().endswith(EXTENSIONES_EXCEL):
        messages.error(request, "El archivo debe ser de Excel (.xlsx).")
        return
    if archivo.size > TAMANO_MAXIMO_EXCEL:
        messages.error(request, "El archivo supera el tamaño máximo de 5 MB.")
        return

    try:
        registros, resumen = leer_excel_clientes(archivo)
    except ValueError as e:
        messages.error(request, str(e))
        return

    # El archivo reemplaza la lista completa
    with transaction.atomic():
        ClienteElanco.objects.all().delete()
        ClienteElanco.objects.bulk_create(
            [ClienteElanco(ccnit=c, razon_social=r) for c, r in registros.items()],
            batch_size=1000,
        )
    logger.info("Clientes Elanco cargados por %s: %s registros", request.user.username, len(registros))

    detalle = f"Se cargaron {len(registros)} clientes."
    if resumen['sin_ccnit']:
        detalle += f" {resumen['sin_ccnit']} filas sin CCNIT se omitieron."
    if resumen['duplicados']:
        detalle += f" {resumen['duplicados']} CCNIT repetidos (se tomó la última fila)."
    messages.success(request, detalle)


@api_login_required
def api_clientes_elanco(request):
    """GET: lista de clientes. POST (multipart, campo `archivo`): reemplaza la lista."""
    _solo_clientes_elanco(request)
    if request.method == 'POST':
        _cargar_clientes_elanco(request)
    elif request.method != 'GET':
        return JsonResponse({'status': 'error', 'msg': 'Método no permitido'}, status=405)
    clientes = list(ClienteElanco.objects.values('ccnit', 'razon_social'))
    return JsonResponse({
        'clientes': clientes,
        'total': len(clientes),
        'mensajes': mensajes_json(request),
    })


@login_required
def plantilla_clientes_elanco(request):
    if not puede_cargar_clientes_elanco(request.user):
        raise PermissionDenied
    buffer = BytesIO()
    pd.DataFrame(columns=['CCNIT', 'RAZON SOCIAL']).to_excel(buffer, index=False)
    buffer.seek(0)
    response = HttpResponse(
        buffer.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="plantilla_clientes_elanco.xlsx"'
    return response


@api_login_required
def get_chart(request):
    # 1) Producto a graficar: se recibe directo en la URL (?sku=&sku_nom=&bod=&sede=&marca_nom=).
    #    No se usa la sesión: con SESSION_ENGINE=cached_db y varios workers de gunicorn,
    #    cada worker tiene su propia caché en memoria y podía devolver el producto anterior.
    #    La sesión queda solo como respaldo por compatibilidad.
    def param(nombre):
        return request.GET.get(nombre) or request.session.get(nombre)

    sku       = param('sku')
    sku_nom   = param('sku_nom')
    bod       = param('bod')
    sede      = param('sede')
    marca_nom = param('marca_nom')

    if not all([sku, sku_nom, bod]):
        return JsonResponse({
            "status": "error",
            "message": "Selecciona una fila antes de generar la gráfica"
        }, status=400)

    filtros = {
        'sku': sku,
        'sku_nom': sku_nom,
        'bod': bod,
    }

    # 2) Consultas ligeras: values_list trae sólo la columna que necesitas
    list_demanda = list(
        Demanda.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('total', flat=True)
    )

    list_prom3 = list(
        PronosticoMoviln3.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('promedio_movil', flat=True)
    )

    list_prom4 = list(
        PronosticoMoviln4.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('promedio_movil', flat=True)
    )

    list_prom5 = list(
        PronosticoMoviln5.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('promedio_movil', flat=True)
    )

    list_ses = list(
        PronosticoSes.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('pronostico_ses', flat=True)
    )

    list_sed = list(
        PronosticoSed.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('pronostico_sed', flat=True)
    )
    # Convertir los valores a enteros
    list_prom3 = [int(x) for x in list_prom3]
    list_prom4 = [int(x) for x in list_prom4]
    list_prom5 = [int(x) for x in list_prom5]
    list_ses = [int(x) for x in list_ses]
    list_sed = [int(x) for x in list_sed]

    # 3) Obtener los meses (números) via la misma consulta de demanda
    meses_nums = list(
        Demanda.objects
        .filter(**filtros)
        .order_by('yyyy','mm')
        .values_list('mm', flat=True)
    )

    nombres = ['Enero','Febrero','Marzo','Abril','Mayo','Junio',
               'Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre']
    list_meses = [nombres[m-1] for m in meses_nums]
    list_meses.append('Pronóstico')

    # 4) Armar el JSON de ECharts
    chart = {
        "title": {
            "text": "Pronósticos",
            "subtext": f"Producto: {sku_nom} | Sede: {sede} | Proveedor: {marca_nom}"
        },
        "tooltip": {"trigger": "axis"},
        "legend": {
            "data": [
                "Demanda", "Promedio móvil n=3", "Promedio móvil n=4",
                "Promedio móvil n=5", "Suavización simple", "Suavización doble"
            ]
        },
        "grid": {"left":"3%","right":"4%","bottom":"3%","containLabel":True},
        "toolbox": {"feature":{"saveAsImage":{}}},
        "xAxis": {"type":"category","boundaryGap":False,"data":list_meses},
        "yAxis": {"type":"value"},
        "series": [
            {"name":"Demanda",             "type":"line","data":list_demanda},
            {"name":"Promedio móvil n=3",  "type":"line","data":list_prom3},
            {"name":"Promedio móvil n=4",  "type":"line","data":list_prom4},
            {"name":"Promedio móvil n=5",  "type":"line","data":list_prom5},
            {"name":"Suavización simple",  "type":"line","data":list_ses},
            {"name":"Suavización doble",   "type":"line","data":list_sed},
        ]
    }
    return JsonResponse(chart)

@api_login_required
def traslados_resumen_json(request):
    """
    Devuelve el reporte de traslados entre sedes ya pivoteado
    (una 'hoja' por sede origen, con una columna por sede destino),
    replicando la misma estructura que tenía el Excel original,
    para que el frontend los agregue como hojas adicionales al workbook.

    Acepta los mismos filtros que la vista `demanda`:
        ?item=X&item=Y&proveedor=A&producto=B&sede=C
    """
    qs = TrasladoResumenSede.objects.all()

    # Leer filtros desde query params (mismos nombres que usa /demanda)
    items       = request.GET.getlist('item')        # -> sku
    proveedores = request.GET.getlist('proveedor')    # -> marca_nom
    productos   = request.GET.getlist('producto')     # -> sku_nom
    sedes       = request.GET.getlist('sede')         # -> sede_origen / sede_destino

    if items:
        qs = qs.filter(sku__in=items)
    if proveedores:
        qs = qs.filter(marca_nom__in=proveedores)
    if productos:
        qs = qs.filter(sku_nom__in=productos)
    if sedes:
        # Se conserva el traslado si la sede filtrada participa como origen o como destino
        qs = qs.filter(Q(sede_origen__in=sedes) | Q(sede_destino__in=sedes))

    qs = qs.values('sku', 'sku_nom', 'marca_nom', 'sede_origen', 'sede_destino', 'cantidad')
    df = pd.DataFrame(list(qs))

    if df.empty:
        return JsonResponse({"hojas": {}})

    # mismo orden que usaba el reporte original
    ORDEN_SEDES = ['Tuluá', 'Buga', 'Cartago', 'Cali']
    todas_sedes = sorted(
        set(df['sede_origen'].unique()) | set(df['sede_destino'].unique()),
        key=lambda x: ORDEN_SEDES.index(x) if x in ORDEN_SEDES else len(ORDEN_SEDES)
    )

    hojas = {}
    for sede_actual in todas_sedes:
        sedes_destino = [s for s in todas_sedes if s != sede_actual]
        df_sede = df[df['sede_origen'] == sede_actual].copy()

        headers = ["SKU", "Proveedor", "Descripción"] + sedes_destino
        rows = []

        if not df_sede.empty:
            pivot_wide = df_sede.pivot_table(
                index=["sku", "marca_nom", "sku_nom"],
                columns="sede_destino",
                values="cantidad",
                fill_value=0
            ).reset_index()
            pivot_wide.columns.name = None

            for sd in sedes_destino:
                if sd not in pivot_wide.columns:
                    pivot_wide[sd] = 0
            # Ordenar alfabéticamente por marca_nom (proveedor)
            pivot_wide = pivot_wide.sort_values(
                by="marca_nom",
                key=lambda col: col.str.lower(),
                kind="mergesort"  # estable, mantiene orden relativo si hay empates
            )
            for _, row in pivot_wide.iterrows():
                fila = [str(row['sku']), str(row['marca_nom']), str(row['sku_nom'])]
                for sd in sedes_destino:
                    val = int(row.get(sd, 0))
                    fila.append(val if val > 0 else '')
                rows.append(fila)

        hojas[sede_actual] = {"headers": headers, "rows": rows}

    return JsonResponse({"hojas": hojas})

@api_login_required
def config_proveedor_sku_json(request):
    """
    Devuelve el mapeo proveedor|sku -> col_base (stock_seguridad / cantidadx3)
    usado por el frontend para poblar la columna AUTOMATIZACION.
    """
    qs = ConfigProveedorSku.objects.all().values('proveedor', 'sku', 'col_base')
    config = {f"{row['proveedor']}|{row['sku']}": row['col_base'] for row in qs}
    return JsonResponse({"config": config})