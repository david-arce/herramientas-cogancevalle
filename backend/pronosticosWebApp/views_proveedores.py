"""
Configuración de proveedores / SKU (tabla config_proveedor_sku).

La usa el proceso de carga (bot_bd) para calcular los traslados. Antes vivía en
el servicio carga_bd; aquí solo pueden verla y usarla los administradores
y los usuarios de USUARIOS_CONFIG_PROVEEDORES.
"""
import csv
import io
import logging
import os

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.utils import timezone

from herramientas_cg.frontend import api_login_required, mensajes_json, pantalla_react
from openpyxl import load_workbook
from openpyxl.worksheet.cell_range import MultiCellRange

from .models import ConfigProveedorSku

logger = logging.getLogger(__name__)

TAMANO_MAXIMO_EXCEL = 5 * 1024 * 1024  # 5 MB
RUTA_PLANTILLA = os.path.join(settings.BASE_DIR, 'pronosticosWebApp', 'plantillas',
                              'plantilla_config_proveedores.xlsx')


# Usuarios (además de los superusuarios) que pueden ver y cargar la configuración de proveedores
USUARIOS_CONFIG_PROVEEDORES = ("EVO",)


def puede_configurar_proveedores(user):
    return user.is_authenticated and (
        user.is_superuser or user.username in USUARIOS_CONFIG_PROVEEDORES
    )


def _solo_admin(request):
    if not puede_configurar_proveedores(request.user):
        raise PermissionDenied


def _to_bool(valor) -> bool:
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return False
    return str(valor).strip().lower() in ('true', '1', 'sí', 'si', 'x', 'yes', 'verdadero')


def _to_int_or_none(valor):
    if valor is None or str(valor).strip().lower() in ('', '-', 'none', 'null'):
        return None
    try:
        numero = int(float(valor))
    except (ValueError, TypeError):
        return None
    return numero if numero >= 0 else None  # las columnas son PositiveIntegerField


def _normalizar_col_base(valor) -> str:
    valor = str(valor or '').strip().lower()
    if valor in ('cantidadx3', 'cantidad_x3', 'x3', 'cantidad x3', 'cantidad_3', 'cantidad3', '3 meses', '3meses', '3mes'):
        return 'cantidadx3'
    if valor in ('cantidad', 'cantidad_1', 'cantidad1', 'x1', 'un_mes', '1_mes', 'cantidad 1 mes', '1mes', '1 mes'):
        return 'cantidad'
    return 'stock_seguridad'


def _registro(proveedor, sku, habilitado, col_base, multiplo, dias_inv):
    return {
        'proveedor': str(proveedor).strip()[:100],
        'sku': str(sku).strip()[:20],
        'habilitado_traslado': _to_bool(habilitado),
        'col_base': _normalizar_col_base(col_base),
        'multiplo': _to_int_or_none(multiplo),
        'dias_inventario': _to_int_or_none(dias_inv),
    }


def parsear_texto_pegado(texto: str):
    """Texto pegado de Excel (tabs) o separado por comas; la fila de encabezado es opcional."""
    texto = (texto or '').strip('\n\r ')
    if not texto:
        return [], []

    delim = '\t' if '\t' in texto.splitlines()[0] else ','
    filas = [f for f in csv.reader(io.StringIO(texto), delimiter=delim) if any(c.strip() for c in f)]
    if not filas:
        return [], []

    tiene_encabezado = [c.strip().lower() for c in filas[0]][:2] == ['proveedor', 'sku']
    filas_datos = filas[1:] if tiene_encabezado else filas

    registros, errores = [], []
    for i, fila in enumerate(filas_datos, start=(2 if tiene_encabezado else 1)):
        if len(fila) < 2:
            errores.append(f"Fila {i}: faltan columnas (mínimo proveedor y sku).")
            continue
        fila = fila + [''] * (6 - len(fila))
        if not fila[0].strip() or not fila[1].strip():
            errores.append(f"Fila {i}: proveedor o sku vacío, se omite.")
            continue
        registros.append(_registro(*fila[:6]))
    return registros, errores


def parsear_excel(archivo):
    wb = load_workbook(archivo, read_only=True, data_only=True)
    filas_iter = wb.active.iter_rows(values_only=True)
    encabezado = [str(c).strip().lower() if c else '' for c in next(filas_iter, ())]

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

    def celda(fila, i):
        return fila[i] if i is not None and i < len(fila) else None

    registros, errores = [], []
    for n, fila in enumerate(filas_iter, start=2):
        if not fila or all(c is None for c in fila):
            continue
        proveedor, sku = celda(fila, i_prov), celda(fila, i_sku)
        if proveedor in (None, '') or sku in (None, ''):
            errores.append(f"Fila {n}: proveedor o sku vacío, se omite.")
            continue
        if isinstance(sku, float) and sku.is_integer():
            sku = int(sku)  # 11485.0 -> '11485'
        registros.append(_registro(
            proveedor, sku, celda(fila, i_hab), celda(fila, i_col),
            celda(fila, i_mul), celda(fila, i_dias),
        ))
    wb.close()
    return registros, errores


def _sin_repetidos(registros):
    """Si (proveedor, sku) se repite queda la última fila; la tabla no admite duplicados."""
    unicos = {(r['proveedor'], r['sku']): r for r in registros}
    return list(unicos.values()), len(registros) - len(unicos)


@pantalla_react
@login_required
def config_proveedores(request):
    _solo_admin(request)


def _cargar_config(request):
    """Guarda la configuración pegada o del Excel. Deja el resultado en `messages`."""
    modo = request.POST.get('modo', 'pegar')
    reemplazar_todo = request.POST.get('reemplazar_todo') == 'on'
    try:
        if modo == 'archivo':
            archivo = request.FILES.get('archivo_excel')
            if not archivo:
                messages.error(request, "Debes seleccionar un archivo Excel.")
                return
            if not archivo.name.lower().endswith(('.xlsx', '.xlsm')):
                messages.error(request, "El archivo debe ser de Excel (.xlsx).")
                return
            if archivo.size > TAMANO_MAXIMO_EXCEL:
                messages.error(request, "El archivo supera el tamaño máximo de 5 MB.")
                return
            registros, errores = parsear_excel(archivo)
        else:
            texto = request.POST.get('texto_pegado', '')
            if not texto.strip():
                messages.error(request, "Debes pegar los datos en el cuadro de texto.")
                return
            registros, errores = parsear_texto_pegado(texto)
    except Exception as e:
        messages.error(request, f"Error leyendo los datos: {e}")
        return

    if not registros:
        messages.error(request, "No se encontraron registros válidos para cargar.")
        return
    registros, repetidos = _sin_repetidos(registros)

    with transaction.atomic():
        if reemplazar_todo:
            ConfigProveedorSku.objects.all().delete()
            ConfigProveedorSku.objects.bulk_create(
                [ConfigProveedorSku(**r) for r in registros], batch_size=500,
            )
        else:
            for r in registros:
                ConfigProveedorSku.objects.update_or_create(
                    proveedor=r['proveedor'], sku=r['sku'],
                    defaults={k: v for k, v in r.items() if k not in ('proveedor', 'sku')},
                )
    logger.info("Configuración de proveedores cargada por %s: %s registros (reemplazar_todo=%s)",
                request.user.username, len(registros), reemplazar_todo)

    msg = f"{len(registros)} registros guardados correctamente."
    if errores:
        msg += f" ({len(errores)} filas omitidas por errores)"
    if repetidos:
        msg += f" {repetidos} filas repetidas (se tomó la última)."
    messages.success(request, msg)
    for e in errores[:20]:
        messages.warning(request, e)


@api_login_required
def api_config_proveedores(request):
    """GET: registros actuales (primeros 200). POST: carga (modo pegar/archivo)."""
    _solo_admin(request)
    if request.method == 'POST':
        _cargar_config(request)
    elif request.method != 'GET':
        return JsonResponse({'status': 'error', 'msg': 'Método no permitido'}, status=405)
    registros = [
        {
            'proveedor': r.proveedor,
            'sku': r.sku,
            'habilitado_traslado': r.habilitado_traslado,
            'col_base': r.col_base,
            'col_base_nombre': r.get_col_base_display(),
            'multiplo': r.multiplo,
            'dias_inventario': r.dias_inventario,
        }
        for r in ConfigProveedorSku.objects.order_by('proveedor', 'sku')[:200]
    ]
    return JsonResponse({
        'total_actual': ConfigProveedorSku.objects.count(),
        'registros': registros,
        'mensajes': mensajes_json(request),
    })


@login_required
def plantilla_config_proveedores(request):
    _solo_admin(request)
    if not os.path.exists(RUTA_PLANTILLA):
        raise Http404("La plantilla no está disponible.")
    return FileResponse(open(RUTA_PLANTILLA, 'rb'), as_attachment=True,
                        filename='plantilla_config_proveedores.xlsx')


def _excel_config(registros):
    """Los registros sobre la plantilla (encabezados y desplegables), sin sus ejemplos ni la nota:
    el archivo se puede editar y volver a cargar."""
    wb = load_workbook(RUTA_PLANTILLA)
    ws = wb.active
    for rango in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(rango))
    ultima = ws.max_row
    ws.delete_rows(2, ultima)
    for fila in range(2, ultima + 1):
        ws.row_dimensions.pop(fila, None)   # la nota tiene un alto propio
    ws.column_dimensions['F'].width = 16

    fila = 1
    for fila, r in enumerate(registros, start=2):
        for columna, texto in ((1, r.proveedor), (2, r.sku)):
            celda = ws.cell(fila, columna, texto)
            celda.data_type = 's'           # siempre texto, aunque empiece por "="
        ws.cell(fila, 3, 'TRUE' if r.habilitado_traslado else 'FALSE')
        ws.cell(fila, 4, r.col_base)
        ws.cell(fila, 5, r.multiplo)
        ws.cell(fila, 6, r.dias_inventario)

    # Los desplegables cubren todas las filas y algunas más para agregar registros
    for validacion in ws.data_validations.dataValidation:
        letra = str(validacion.sqref)[0]
        validacion.sqref = MultiCellRange(f'{letra}2:{letra}{fila + 200}')
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


@login_required
def exportar_config_proveedores(request):
    """Excel con todos los registros (la pantalla solo muestra los primeros 200)."""
    _solo_admin(request)
    contenido = _excel_config(ConfigProveedorSku.objects.order_by('proveedor', 'sku'))
    respuesta = HttpResponse(
        contenido, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    respuesta['Content-Disposition'] = (
        f'attachment; filename="config_proveedores_{timezone.localdate():%Y-%m-%d}.xlsx"')
    return respuesta
