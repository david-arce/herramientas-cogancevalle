import statistics
import numpy as np
from bot_bd.pronosticos.suavizacionExpSimple import PronosticoExpSimple as ses
from bot_bd.pronosticos.suavizacionExpDoble import PronosticoExpDoble as sed
import pandas as pd
import math
from bot_bd.pronosticos.promedioMovil import PronosticoMovil as pm
from statistics import multimode 
from bot_bd.models import LeadTime, Inventario, PronosticoMoviln3, PronosticoMoviln4, PronosticoMoviln5, PronosticoSes, PronosticoSed, Demanda, PronosticoFinal, TrasladoResumenSede, ConfigProveedorSku, Venta
from django.db.models import Sum, Max, StdDev
from datetime import date
from django.db import transaction, connection
from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side
)
from openpyxl.utils import get_column_letter

class Pronosticos:

    def __init__(self):
        pass
    
    def volcar_dataframe(df, model):
         # 1) Obtener sólo los campos válidos del modelo
        valid_fields = {
            f.name for f in model._meta.get_fields()
            if getattr(f, 'concrete', False) and not getattr(f, 'auto_created', False)
        }
        
        # 2) Crear instancias filtrando las claves inválidas
        objs = []
        for _, row in df.iterrows():
            data = row.to_dict()
            kwargs = {k: data[k] for k in data.keys() & valid_fields}
            objs.append(model(**kwargs))

        # 3) Borrar e insertar todo en una transacción atómica
        with transaction.atomic():
            table = model._meta.db_table
            with connection.cursor() as cursor:
                cursor.execute(
                    f'TRUNCATE TABLE "{table}" RESTART IDENTITY CASCADE;'
                )
            batch_size = 500
            for i in range(0, len(objs), batch_size):
                model.objects.bulk_create(objs[i:i+batch_size])

    def pronosticos_dataframes():
        df_demanda = pd.DataFrame(pm.getDataBD())
        (
            df_pronostico_p3
        ) = pm.promedioMovil_3(df_demanda, 3)
        (
            df_pronostico_p4
        ) = pm.promedioMovil_4(df_demanda, 4)
        (
            df_pronostico_p5
        ) = pm.promedioMovil_5(df_demanda, 5)
        (
            df_pronostico_ses
        ) = ses.pronosticoExpSimple(df_demanda, 0.5)
        (
            df_pronostico_sed
        ) = sed.pronosticoExpDoble(df_demanda, 0.5, 0.5, 1)
        
        df_pronostico_p3 = df_pronostico_p3.fillna(0)
        df_pronostico_p4 = df_pronostico_p4.fillna(0)
        df_pronostico_p5 = df_pronostico_p5.fillna(0) 
        df_pronostico_ses = df_pronostico_ses.fillna(0)
        df_pronostico_sed = df_pronostico_sed.fillna(0)
        Pronosticos.volcar_dataframe(df_demanda, Demanda)
        Pronosticos.volcar_dataframe(df_pronostico_p3, PronosticoMoviln3)
        Pronosticos.volcar_dataframe(df_pronostico_p4, PronosticoMoviln4)
        Pronosticos.volcar_dataframe(df_pronostico_p5, PronosticoMoviln5)
        Pronosticos.volcar_dataframe(df_pronostico_ses, PronosticoSes)
        Pronosticos.volcar_dataframe(df_pronostico_sed, PronosticoSed)

    FACTOR_UMBRAL = 0.9
    DIAS_INVENTARIO_DEFAULT = 30   # ← usado cuando el (proveedor, sku) no está configurado
    COLS_BASE_VALIDAS = ('stock_seguridad', 'cantidad', 'cantidadx3')
    
    @staticmethod
    def cargar_productos_config_desde_bd() -> dict:
        """
        Reemplaza al diccionario PRODUCTOS_CONFIG hardcodeado.
        Retorna: {(proveedor, sku): (habilitado, col_base, multiplo, dias_inventario)}
        """
        config = {}
        for row in ConfigProveedorSku.objects.all().values(
            'proveedor', 'sku', 'habilitado_traslado', 'col_base', 'multiplo', 'dias_inventario'
        ):
            dias = row['dias_inventario']
            col_base = row['col_base']
            if col_base not in Pronosticos.COLS_BASE_VALIDAS:      # ← NUEVO
                col_base = 'stock_seguridad'
            config[(row['proveedor'], row['sku'])] = (
                row['habilitado_traslado'],
                col_base,                                          # ← usa el validado
                row['multiplo'],
                dias if dias and dias > 0 else Pronosticos.DIAS_INVENTARIO_DEFAULT,
            )
        return config
    # ──────────────────────────────────────────────────────────────────────────
    # FUNCIÓN: optimizar_traslados_entre_sedes
    #
    # PROPÓSITO:
    #   Redistribuir inventario entre sedes cuando una sede tiene stock de sobra
    #   y otra sede tiene déficit. El objetivo es evitar compras innecesarias
    #   moviendo unidades desde donde sobran hacia donde faltan.
    #
    # PARÁMETROS:
    #   df_total         → DataFrame principal con una fila por (sku, sede, bodega).
    #                       Debe tener columnas: sku, sku_nom, marca_nom, sede, bod,
    #                       inventario, stock_seguridad, cantidadx3, precio.
    #   traslados_config → Diccionario que controla qué productos/proveedores
    #                       participan en la optimización y bajo qué criterio.
    #                       Clave:  (proveedor, sku) — el sku puede ser '*' como comodín
    #                       Valor:  (bool habilitado, str método)
    #                         - habilitado: True/False — si ese producto participa
    #                         - método: 'stock_seguridad' o 'cantidadx3'
    #                                   Define qué columna se usa para detectar
    #                                   sobra/déficit y calcular cuánto trasladar.
    #
    # LÓGICA GENERAL:
    #   1. Para cada producto (agrupado por sku+sku_nom) con más de una sede:
    #      a. Verificar si el proveedor/SKU está habilitado para traslados.
    #      b. Identificar sedes con VALOR NEGATIVO en la columna de referencia
    #         → tienen stock de sobra (les "sobra" respecto al objetivo).
    #      c. Identificar sedes con VALOR POSITIVO en la columna de referencia
    #         → tienen déficit (necesitan más stock).
    #      d. Cruzar orígenes y destinos para trasladar la cantidad mínima posible
    #         que satisfaga el déficit sin vaciar la sede origen.
    #   2. Registrar todos los traslados en df_traslados.
    #   3. Actualizar df_resultado con:
    #      - columnas 'traslado_hacia' y 'traslado_desde' (texto informativo)
    #      - columna 'cantidad_traslado' (positivo = recibe, negativo = envía)
    #      - columna 'stock_seguridad_ajustado' o 'cantidadx3' actualizados
    #
    # RETORNO:
    #   (df_resultado, df_traslados)
    #   df_resultado  → df_total enriquecido con columnas de traslado
    #   df_traslados  → registro detallado de cada traslado realizado
    # ──────────────────────────────────────────────────────────────────────────
    
    # ==============================================================================
    # FUNCIÓN: optimizar_traslados_entre_sedes  
    # ==============================================================================
    @staticmethod
    def optimizar_traslados_entre_sedes(df_total, traslados_config=None):
 
        # ── Función auxiliar: leer configuración para un (proveedor, sku) ────────
        def obtener_config_traslado(proveedor: str, sku: str) -> tuple[bool, str]:
            """
            Determina si un producto está habilitado para traslados y bajo qué método.
 
            Orden de búsqueda:
              1. Coincidencia exacta  → (proveedor, sku)
              2. Comodín de proveedor → (proveedor, '*')
              3. Sin configuración    → retorna (False, 'stock_seguridad') por defecto
 
            Acepta el valor como bool simple o como tupla (bool, str).
            """
            if not traslados_config:
                # Si no se pasó ninguna configuración, ningún producto participa
                return False, 'stock_seguridad'
 
            clave_exacta  = (proveedor, sku)
            clave_comodin = (proveedor, '*')
 
            valor = None
            if clave_exacta in traslados_config:
                valor = traslados_config[clave_exacta]
            elif clave_comodin in traslados_config:
                valor = traslados_config[clave_comodin]
 
            if valor is None:
                # Proveedor/SKU no definido → no participa
                return False, 'stock_seguridad'
 
            if isinstance(valor, tuple):
                # Formato completo: (habilitado: bool, método: str)
                habilitado, metodo = valor
                return bool(habilitado), metodo
 
            # Formato simplificado: solo bool → usa método por defecto
            return bool(valor), 'stock_seguridad'
 
        # ── Log: mostrar qué proveedores tienen traslados habilitados ────────────
        # Se extraen los proveedores que tienen al menos una clave en la config
        # (excluyendo el comodín '*' de nivel global si lo hubiera).
        proveedores_log = sorted({p for (p, _) in (traslados_config or {}) if p != '*'})
        # print(f"Proveedores habilitados para traslados: {', '.join(proveedores_log)}")
 
        # ── Preparar el DataFrame de resultado ───────────────────────────────────
        # Copia independiente para no mutar el DataFrame original.
        df_resultado = df_total.copy()
 
        # Nuevas columnas informativas (se rellenan a medida que se encuentren traslados):
        df_resultado['traslado_desde']           = ''   # texto: "SedeOrigen(cantidad), ..."
        df_resultado['traslado_hacia']           = ''   # texto: "SedeDestino(cantidad), ..."
        df_resultado['cantidad_traslado']        = 0    # neto: positivo=recibe, negativo=envía
        # stock_seguridad_ajustado parte igual al stock_seguridad original;
        # se irá actualizando si el método elegido es 'stock_seguridad'.
        df_resultado['stock_seguridad_ajustado'] = df_resultado['stock_seguridad']
 
        # ── Agrupar por producto (mismo SKU en todas las sedes) ──────────────────
        # Solo tiene sentido redistribuir si el mismo SKU aparece en ≥2 sedes.
        grupos = df_resultado.groupby(['sku', 'sku_nom'])
        traslados_realizados = []   # acumulará un dict por cada traslado
        productos_excluidos  = 0   # contador informativo (no usado más adelante)
 
        for (sku, sku_nom), grupo in grupos:
 
            # Saltar SKUs que solo existen en una sede (no hay a dónde trasladar)
            if len(grupo) <= 1:
                continue
 
            # El proveedor se toma de la primera fila del grupo
            # (se asume que un SKU pertenece a un solo proveedor)
            proveedor = grupo['marca_nom'].iloc[0]
            habilitado, metodo = obtener_config_traslado(str(proveedor), str(sku))
 
            if not habilitado:
                # Este producto no participa en traslados → saltar
                productos_excluidos += 1
                continue
 
            # ── Seleccionar la columna de referencia ─────────────────────────────
            # 'stock_seguridad' → se usa el stock de seguridad calculado:
            #    valor < 0  → sede tiene exceso (inventario > lo que necesita)
            #    valor > 0  → sede tiene déficit (necesita comprar/recibir)
            #
            # 'cantidadx3' → se usa la cantidad objetivo x3 meses:
            #    valor < 0  → sede tiene exceso
            #    valor > 0  → sede tiene déficit
            #
            # Si el método configurado no existe como columna, cae a 'stock_seguridad'.
            col_referencia = (
                metodo
                if metodo in Pronosticos.COLS_BASE_VALIDAS and metodo in df_resultado.columns
                else 'stock_seguridad'
            )
 
            # Copia de trabajo del grupo para no alterar df_resultado todavía
            grupo_trabajo = grupo.copy()
            grupo_trabajo['valor_original'] = grupo_trabajo[col_referencia]  # valor intacto (referencia histórica)
            grupo_trabajo['valor_ajustado']  = grupo_trabajo[col_referencia]  # valor que se irá modificando
 
            # ── Clasificar sedes: sobra (valor < 0) vs. falta (valor > 0) ────────
            # Sede con valor NEGATIVO → su inventario supera el objetivo → puede CEDER stock.
            # Sede con valor POSITIVO → necesita más stock → puede RECIBIR stock.
            sedes_sobra = grupo_trabajo[grupo_trabajo['valor_ajustado'] < 0].copy()
            sedes_falta = grupo_trabajo[grupo_trabajo['valor_ajustado'] > 0].copy()
 
            # Si no hay sedes en ninguna de las dos categorías, no hay traslado posible
            if sedes_sobra.empty or sedes_falta.empty:
                continue
 
            # Ordenar para priorizar los traslados más pequeños primero:
            # - Sede con menor exceso primero (menos negativo = menos excedente)
            # - Sede con menor déficit primero (menos positivo = menos urgente)
            # Esto distribuye el stock de forma más granular antes de agotar
            # las sedes con mayor excedente.
            # se ordena de forma ascendente sobre valor_ajustado, que es positivo cuando hay déficit. Ordenar ascendente significa que el valor más pequeño (menos déficit) queda primero, y el más grande (más déficit) queda al final. De esta forma, se intenta satisfacer primero las sedes que tienen un déficit menor, lo que puede resultar en una distribución más equilibrada del stock.
            # sede con mayor déficit fuera atendida primero, cambiar el orden de sedes_falta a descendente asignar False a sedes_falta
            sedes_sobra = sedes_sobra.sort_values('valor_ajustado', ascending=True)  # menos negativo primero
            sedes_falta = sedes_falta.sort_values('valor_ajustado', ascending=False)   # menos positivo primero
 
            # ── Algoritmo greedy de redistribución ───────────────────────────────
            # Para cada sede origen (con exceso), intenta satisfacer sedes destino (con déficit)
            # en orden de mayor déficit primero, trasladando siempre el mínimo entre:
            #   - cuánto puede dar la sede origen  (stock_disponible)
            #   - cuánto necesita la sede destino  (stock_necesario)
            for idx_sobra, fila_sobra in sedes_sobra.iterrows():
 
                # stock_disponible = exceso actual de esta sede origen
                # Como valor_ajustado es negativo, tomamos su valor absoluto
                stock_disponible = abs(fila_sobra['valor_ajustado'])
 
                if stock_disponible <= 0:
                    continue  # Sede origen ya no tiene exceso
 
                for idx_falta, fila_falta in sedes_falta.iterrows():
 
                    stock_necesario = fila_falta['valor_ajustado']  # positivo = cuánto le falta
 
                    if stock_necesario <= 0:
                        continue  # Sede destino ya fue abastecida en iteraciones anteriores
 
                    # ── Calcular cantidad a trasladar ─────────────────────────────
                    # Se traslada el mínimo entre lo que sobra y lo que falta,
                    # garantizando que ninguna sede quede en peor situación.
                    cantidad_trasladar = min(stock_disponible, stock_necesario)
 
                    if cantidad_trasladar > 0:
                        # Registrar el traslado con toda la información necesaria
                        traslados_realizados.append({
                            'sku':                  sku,
                            'sku_nom':              sku_nom,
                            'marca_nom':            proveedor,
                            'metodo':               col_referencia,          # columna usada como criterio
                            'sede_origen':          fila_sobra['sede'],
                            'bodega_origen':        fila_sobra['bod'],
                            'sede_destino':         fila_falta['sede'],
                            'bodega_destino':       fila_falta['bod'],
                            'cantidad':             cantidad_trasladar,
                            'valor_origen_antes':   fila_sobra['valor_ajustado'],   # para el reporte
                            'valor_destino_antes':  fila_falta['valor_ajustado'],   # para el reporte
                            'inventario_origen':    fila_sobra['inventario'],
                            'inventario_destino':   fila_falta['inventario'],
                            'precio':               fila_sobra['precio'],
                        })
 
                        # ── Actualizar los valores ajustados en las copias locales ──
                        # Sede origen: su exceso disminuye (sube hacia 0)
                        #   Antes: valor_ajustado = -10  (le sobran 10)
                        #   Traslada 7 → valor_ajustado = -10 + 7 = -3  (aún le sobran 3)
                        sedes_sobra.at[idx_sobra, 'valor_ajustado'] += cantidad_trasladar
 
                        # Sede destino: su déficit disminuye (baja hacia 0)
                        #   Antes: valor_ajustado = +8  (le faltan 8)
                        #   Recibe 7 → valor_ajustado = 8 - 7 = 1  (aún le falta 1)
                        sedes_falta.at[idx_falta, 'valor_ajustado'] -= cantidad_trasladar
 
                        # Actualizar stock_disponible para el siguiente ciclo
                        stock_disponible -= cantidad_trasladar
 
                        # Propagar los cambios también a grupo_trabajo
                        # (necesario para escribir correctamente en df_resultado al final)
                        grupo_trabajo.at[idx_sobra, 'valor_ajustado'] = sedes_sobra.at[idx_sobra, 'valor_ajustado']
                        grupo_trabajo.at[idx_falta, 'valor_ajustado'] = sedes_falta.at[idx_falta, 'valor_ajustado']
 
                    # Si la sede origen ya cedió todo su exceso, salir del loop de destinos
                    if stock_disponible <= 0:
                        break
 
            # ── Escribir el resultado final en df_resultado ───────────────────────
            # Dependiendo del método, el ajuste se refleja en columnas distintas:
            for idx in grupo_trabajo.index:
                if col_referencia == 'stock_seguridad':
                    # stock_seguridad se ajusta en su columna espejo; se copia sobre
                    # el original al final del proceso
                    df_resultado.at[idx, 'stock_seguridad_ajustado'] = grupo_trabajo.at[idx, 'valor_ajustado']
                else:
                    # 'cantidad' y 'cantidadx3' se escriben directamente en su columna
                    df_resultado.at[idx, col_referencia] = grupo_trabajo.at[idx, 'valor_ajustado']
 
        # ── Convertir la lista de traslados en DataFrame ─────────────────────────
        df_traslados = pd.DataFrame(traslados_realizados)
 
        # ── Enriquecer df_resultado con textos descriptivos de traslado ──────────
        # Para cada fila de df_resultado se busca si esa sede participó como
        # origen o destino en algún traslado del mismo SKU, y se describe en texto.
        if not df_traslados.empty:
            for idx, row in df_resultado.iterrows():
 
                # ── Traslados donde esta sede fue ORIGEN (envió stock) ────────────
                traslados_salida = df_traslados[
                    (df_traslados['sku'] == row['sku']) &
                    (df_traslados['sede_origen'] == row['sede'])
                ]
                if not traslados_salida.empty:
                    destinos   = traslados_salida['sede_destino'].tolist()
                    cantidades = traslados_salida['cantidad'].tolist()
                    # Texto: "Buga(5), Cali(3)" — sedes que recibieron y cuánto
                    df_resultado.at[idx, 'traslado_hacia']    = ', '.join(
                        [f"{d}({int(c)})" for d, c in zip(destinos, cantidades)]
                    )
                    # cantidad_traslado negativa → la sede está cediendo unidades
                    df_resultado.at[idx, 'cantidad_traslado'] = -sum(cantidades)
 
                # ── Traslados donde esta sede fue DESTINO (recibió stock) ─────────
                traslados_entrada = df_traslados[
                    (df_traslados['sku'] == row['sku']) &
                    (df_traslados['sede_destino'] == row['sede'])
                ]
                if not traslados_entrada.empty:
                    origenes   = traslados_entrada['sede_origen'].tolist()
                    cantidades = traslados_entrada['cantidad'].tolist()
                    # Texto: "Tuluá(7)" — sedes de las que recibió y cuánto
                    df_resultado.at[idx, 'traslado_desde'] = ', '.join(
                        [f"{o}({int(c)})" for o, c in zip(origenes, cantidades)]
                    )
                    # Solo asignar si no hubo también salida (para no sobrescribir el negativo)
                    if df_resultado.at[idx, 'cantidad_traslado'] == 0:
                        df_resultado.at[idx, 'cantidad_traslado'] = sum(cantidades)
 
        return df_resultado, df_traslados
    
    @staticmethod
    def generar_reporte_excel_traslados(df_traslados: pd.DataFrame, filepath: str = "reporte_traslados.xlsx"):
        """
        Genera un reporte Excel de traslados entre sedes con una hoja por sede origen.

        Cada hoja muestra los productos que SALEN de esa sede hacia las otras sedes,
        con columnas individuales por cada sede destino posible.

        Args:
            df_traslados: DataFrame con columnas:
                sku, sku_nom, sede_origen, bodega_origen,
                sede_destino, bodega_destino, cantidad,
                stock_origen_antes, stock_destino_antes,
                inventario_origen, inventario_destino, marca_nom (proveedor)
            filepath: Ruta del archivo Excel a generar
        """
        if df_traslados.empty:
            print("No hay traslados para exportar.")
            return

        wb = Workbook()
        wb.remove(wb.active)  # Quitar hoja por defecto

        # ── Estilos ──────────────────────────────────────────────────────────────
        HEADER_FILL   = PatternFill("solid", start_color="1F4E79")
        SUBHEAD_FILL  = PatternFill("solid", start_color="2E75B6")
        ALT_ROW_FILL  = PatternFill("solid", start_color="DEEAF1")
        TOTAL_FILL    = PatternFill("solid", start_color="BDD7EE")

        H_FONT  = Font(name="Arial", bold=True, color="FFFFFF", size=11)
        SH_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=10)
        REG_FONT = Font(name="Arial", size=10)
        TOT_FONT = Font(name="Arial", bold=True, size=10)
        TITLE_FONT = Font(name="Arial", bold=True, size=13, color="1F4E79")

        CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
        LEFT   = Alignment(horizontal="left",   vertical="center", wrap_text=True)

        thin = Side(style="thin", color="AAAAAA")
        med  = Side(style="medium", color="1F4E79")
        BORDER_THIN = Border(left=thin, right=thin, top=thin, bottom=thin)
        BORDER_MED  = Border(left=med,  right=med,  top=med,  bottom=med)

        # ── Detectar sedes ───────────────────────────────────────────────────────
        todas_sedes = sorted(set(df_traslados["sede_origen"].unique()) |
                            set(df_traslados["sede_destino"].unique()))
        # organizar todas_sedes para que aparezcan en orden 'Tuluá', 'Buga', 'Cartago', 'Cali'
        todas_sedes = sorted(todas_sedes, key=lambda x: ['Tuluá', 'Buga', 'Cartago', 'Cali'].index(x))
        print(todas_sedes)
        # ── Columnas fijas ───────────────────────────────────────────────────────
        COLS_FIJAS = ["SKU", "Proveedor", "Descripción"]

        for sede_actual in todas_sedes:
            # Sedes destino posibles (todas menos la actual)
            sedes_destino = [s for s in todas_sedes if s != sede_actual]

            # Filtrar traslados que SALEN de esta sede
            df_sede = df_traslados[df_traslados["sede_origen"] == sede_actual].copy()

            ws = wb.create_sheet(title=sede_actual)

            # ── Título ──────────────────────────────────────────────────────────
            ws.merge_cells(f"A1:{get_column_letter(len(COLS_FIJAS) + len(sedes_destino))}1")
            titulo = ws["A1"]
            titulo.value = f"TRASLADOS DESDE {sede_actual.upper()}"
            titulo.font  = TITLE_FONT
            titulo.alignment = CENTER
            ws.row_dimensions[1].height = 28

            # ── Encabezados ─────────────────────────────────────────────────────
            todas_cols = COLS_FIJAS + sedes_destino
            for c_idx, col_name in enumerate(todas_cols, start=1):
                cell = ws.cell(row=2, column=c_idx, value=col_name)
                if col_name in COLS_FIJAS:
                    cell.fill = HEADER_FILL
                    cell.font = H_FONT
                else:
                    cell.fill = SUBHEAD_FILL
                    cell.font = SH_FONT
                cell.alignment = CENTER
                cell.border = BORDER_THIN
            ws.row_dimensions[2].height = 36

            # ── Datos ────────────────────────────────────────────────────────────
            if df_sede.empty:
                # Fila indicando que no hay traslados desde esta sede
                msg_col = len(COLS_FIJAS) + len(sedes_destino)
                ws.merge_cells(f"A3:{get_column_letter(msg_col)}3")
                cell = ws["A3"]
                cell.value = "No se realizaron traslados desde esta sede."
                cell.font  = Font(name="Arial", italic=True, color="888888", size=10)
                cell.alignment = CENTER
            else:
                # Agrupar: un registro por (sku, proveedor, descripción)
                # con la cantidad por cada sede destino
                pivot = (
                    df_sede
                    .groupby(["sku", "marca_nom", "sku_nom", "sede_destino"])["cantidad"]
                    .sum()
                    .reset_index()
                )
                pivot_wide = pivot.pivot_table(
                    index=["sku", "marca_nom", "sku_nom"],
                    columns="sede_destino",
                    values="cantidad",
                    fill_value=0
                ).reset_index()
                pivot_wide.columns.name = None

                # Asegurar que existan todas las columnas de sedes destino
                for sd in sedes_destino:
                    if sd not in pivot_wide.columns:
                        pivot_wide[sd] = 0

                # Columnas de destino comienzan en 4 (SKU=1, Proveedor=2, Descripción=3)
                DEST_START = len(COLS_FIJAS) + 1  # = 4

                for r_idx, (_, row) in enumerate(pivot_wide.iterrows(), start=3):
                    fill = ALT_ROW_FILL if r_idx % 2 == 0 else None

                    # SKU
                    c = ws.cell(row=r_idx, column=1, value=str(row["sku"]))
                    c.font = REG_FONT; c.alignment = CENTER; c.border = BORDER_THIN
                    if fill: c.fill = fill

                    # Proveedor
                    c = ws.cell(row=r_idx, column=2, value=str(row["marca_nom"]))
                    c.font = REG_FONT; c.alignment = LEFT; c.border = BORDER_THIN
                    if fill: c.fill = fill

                    # Descripción
                    c = ws.cell(row=r_idx, column=3, value=str(row["sku_nom"]))
                    c.font = REG_FONT; c.alignment = LEFT; c.border = BORDER_THIN
                    if fill: c.fill = fill

                    # Cantidades por sede destino
                    for d_idx, sd in enumerate(sedes_destino, start=DEST_START):
                        val = int(row.get(sd, 0))
                        c = ws.cell(row=r_idx, column=d_idx, value=val if val > 0 else "-")
                        c.font = REG_FONT; c.alignment = CENTER; c.border = BORDER_THIN
                        if fill: c.fill = fill

                # ── Fila de totales ─────────────────────────────────────────────
                total_row = 3 + len(pivot_wide)
                ws.merge_cells(f"A{total_row}:C{total_row}")
                for ci in range(1, len(todas_cols) + 1):
                    c = ws.cell(row=total_row, column=ci)
                    c.fill = TOTAL_FILL
                    c.border = BORDER_THIN
                    c.alignment = CENTER

                ws.cell(row=total_row, column=1).value = "TOTAL"
                ws.cell(row=total_row, column=1).font = TOT_FONT
                ws.cell(row=total_row, column=1).alignment = CENTER

                data_last_row = total_row - 1
                for d_idx in range(DEST_START, DEST_START + len(sedes_destino)):
                    col_letter = get_column_letter(d_idx)
                    c = ws.cell(row=total_row, column=d_idx,
                                value=f"=SUMIF({col_letter}3:{col_letter}{data_last_row},\">0\")")
                    c.font = TOT_FONT; c.alignment = CENTER

            # ── Anchos de columna ────────────────────────────────────────────────
            ws.column_dimensions["A"].width = 14   # SKU
            ws.column_dimensions["B"].width = 22   # Proveedor
            ws.column_dimensions["C"].width = 40   # Descripción
            for d_idx in range(DEST_START, DEST_START + len(sedes_destino)):
                ws.column_dimensions[get_column_letter(d_idx)].width = 18

            # ── Freeze panes ─────────────────────────────────────────────────────
            ws.freeze_panes = "A3"

        wb.save(filepath)
        print(f"✓ Reporte Excel guardado en: {filepath}")
    
    @staticmethod
    def generar_reporte_excel_traslados_factor(
        df_traslados_factor: pd.DataFrame,
        filepath: str = "reporte_traslados_factor.xlsx"
    ):
        if df_traslados_factor.empty:
            print("No hay anotaciones de traslado por factor para exportar.")
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Traslados por factor"

        # ── Estilos ───────────────────────────────────────────────────────────────────
        HEADER_FILL  = PatternFill("solid", start_color="1F4E79")
        ALT_ROW_FILL = PatternFill("solid", start_color="DEEAF1")
        TOTAL_FILL   = PatternFill("solid", start_color="BDD7EE")
        WARN_FILL    = PatternFill("solid", start_color="FFE699")
        EXACT_FILL   = PatternFill("solid", start_color="E2EFDA")
        CONSOL_FILL  = PatternFill("solid", start_color="E8D5F5")   # lila → sedes no-consolidadoras
        RESUMEN_FILL = PatternFill("solid", start_color="C5A3E0")   # lila oscuro → fila consolidadora

        H_FONT     = Font(name="Arial", bold=True, color="FFFFFF", size=11)
        REG_FONT   = Font(name="Arial", size=10)
        TOT_FONT   = Font(name="Arial", bold=True, size=10)
        TITLE_FONT = Font(name="Arial", bold=True, size=13, color="1F4E79")
        WARN_FONT  = Font(name="Arial", size=10, color="C00000", bold=True)
        RESUMEN_FONT = Font(name="Arial", bold=True, size=10, color="4A235A")

        CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
        LEFT   = Alignment(horizontal="left",   vertical="center", wrap_text=True)

        thin = Side(style="thin", color="AAAAAA")
        BORDER_THIN = Border(left=thin, right=thin, top=thin, bottom=thin)

        # ── Título ────────────────────────────────────────────────────────────────────
        NUM_COLS = 13
        ws.merge_cells(f"A1:{get_column_letter(NUM_COLS)}1")
        titulo = ws["A1"]
        titulo.value     = "ANOTACIONES DE TRASLADO — PRODUCTOS SIN PEDIDO PROPIO (FACTOR < UMBRAL)"
        titulo.font      = TITLE_FONT
        titulo.alignment = CENTER
        ws.row_dimensions[1].height = 28

        # ── Encabezados ───────────────────────────────────────────────────────────────
        HEADERS = [
            "SKU",                       # 1
            "Proveedor",                 # 2
            "Descripción",               # 3
            "Sede SIN pedido",           # 4
            "Bodega SIN pedido",         # 5
            "Pedido sede SIN",           # 6
            "Cantidad a trasladar",      # 7  sobrante hacia sede CON / total hacia otras sedes
            "Sede CON pedido",           # 8
            "Bodega CON pedido",         # 9
            "Traslado hacia sedes",      # 10 detalle de a quién trasladar y cuánto
            "División exacta",           # 11
            "Factor",                    # 12
            "Múltiplo",                  # 13
        ]
        for c_idx, header in enumerate(HEADERS, start=1):
            cell = ws.cell(row=2, column=c_idx, value=header)
            cell.fill      = HEADER_FILL
            cell.font      = H_FONT
            cell.alignment = CENTER
            cell.border    = BORDER_THIN
        ws.row_dimensions[2].height = 36

        # ── Datos ─────────────────────────────────────────────────────────────────────
        for r_idx, (_, row) in enumerate(df_traslados_factor.iterrows(), start=3):

            caso        = str(row.get('caso', ''))
            sin_destino = str(row['sede_con_pedido']) == '-'
            es_exacto   = row.get('es_exacto')
            es_resumen  = caso == 'consolidacion_resumen'
            es_consol   = caso == 'consolidacion_total'

            # Color y fuente según tipo de fila
            if es_resumen:
                fill = RESUMEN_FILL
                font = RESUMEN_FONT
            elif es_consol:
                fill = CONSOL_FILL
                font = REG_FONT
            elif sin_destino:
                fill = WARN_FILL
                font = WARN_FONT
            elif es_exacto:
                fill = EXACT_FILL
                font = REG_FONT
            else:
                fill = ALT_ROW_FILL if r_idx % 2 == 0 else None
                font = REG_FONT

            sobrante  = row.get('cantidad_extra', 0)
            pedido_nc = row.get('pedido_nc', '-')
            exacto_texto = 'Sí' if es_exacto else ('No' if es_exacto is False else '-')
            traslado_hacia = str(row.get('traslado_hacia_sedes', '')) or '-'

            valores = [
                str(row['sku']),                                              # 1
                str(row['marca_nom']),                                        # 2
                str(row['sku_nom']),                                          # 3
                str(row['sede_sin_pedido']),                                  # 4
                str(row['bod_sin_pedido']),                                   # 5
                int(pedido_nc) if pedido_nc not in (None, '-') else '-',     # 6
                int(sobrante)  if sobrante else '-',                          # 7
                str(row['sede_con_pedido']),                                  # 8
                str(row['bod_con_pedido']),                                   # 9
                traslado_hacia,                                               # 10
                exacto_texto,                                                 # 11
                float(row['factor'])  if row['factor']  is not None else '-', # 12
                int(row['multiplo'])  if row['multiplo'] is not None else '-',# 13
            ]
            alineaciones = [
                CENTER, LEFT, LEFT,
                CENTER, CENTER,
                CENTER, CENTER,
                CENTER, CENTER,
                LEFT,                  # traslado_hacia_sedes → left porque puede ser largo
                CENTER, CENTER, CENTER,
            ]

            for c_idx, (val, alin) in enumerate(zip(valores, alineaciones), start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                cell.font      = font
                cell.alignment = alin
                cell.border    = BORDER_THIN
                if fill:
                    cell.fill = fill

            # Altura extra para la fila resumen del consolidador (texto largo)
            if es_resumen:
                ws.row_dimensions[r_idx].height = 28

        # ── Fila de totales ───────────────────────────────────────────────────────────
        total_row = 3 + len(df_traslados_factor)
        ws.merge_cells(f"A{total_row}:{get_column_letter(NUM_COLS - 3)}{total_row}")
        for ci in range(1, NUM_COLS + 1):
            cell = ws.cell(row=total_row, column=ci)
            cell.fill      = TOTAL_FILL
            cell.border    = BORDER_THIN
            cell.alignment = CENTER
            cell.font      = TOT_FONT

        col_caso = df_traslados_factor.get('caso', pd.Series(dtype=str))
        n_consolidados = (col_caso == 'consolidacion_total').sum()
        n_resumenes    = (col_caso == 'consolidacion_resumen').sum()
        n_exactos      = df_traslados_factor['es_exacto'].eq(True).sum()  \
                         if 'es_exacto' in df_traslados_factor.columns else 0
        n_sobrante     = df_traslados_factor['es_exacto'].eq(False).sum() \
                         if 'es_exacto' in df_traslados_factor.columns else 0
        n_sin_dest     = (df_traslados_factor['sede_con_pedido'] == '-').sum()

        ws.cell(row=total_row, column=1).value = (
            f"Total registros: {len(df_traslados_factor)}  |  "
            f"Consolidaciones totales: {n_resumenes} productos ({n_consolidados} sedes absorbidas)  |  "
            f"Exactos (sin traslado): {n_exactos}  |  "
            f"Con sobrante: {n_sobrante}  |  "
            f"Sin sede destino: {n_sin_dest}"
        )

        # ── Nota explicativa ──────────────────────────────────────────────────────────
        nota_row = total_row + 2
        ws.merge_cells(f"A{nota_row}:{get_column_letter(NUM_COLS)}{nota_row}")
        nota = ws[f"A{nota_row}"]
        nota.value = (
            f"NOTA: "
            f"Lila oscuro = fila CONSOLIDADORA: esta sede hace el pedido completo y debe trasladar "
            f"las cantidades indicadas en 'Traslado hacia sedes' al recibir la mercancía. "
            f"'Cantidad a trasladar' muestra el total que redistribuye.  "
            f"Lila claro = sedes absorbidas por la consolidadora (no harán pedido propio).  "
            f"Amarillo = sin sede destino (gestión manual).  "
            f"Verde = división exacta, sin sobrante.  "
            f"Blanco/azul = caso normal con sobrante hacia la sede CON pedido.  "
            f"Factor umbral: {Pronosticos.FACTOR_UMBRAL}."
        )
        nota.font      = Font(name="Arial", size=9, italic=True, color="595959")
        nota.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.row_dimensions[nota_row].height = 48

        # ── Anchos de columna ─────────────────────────────────────────────────────────
        anchos = [12, 22, 36, 16, 14, 14, 18, 16, 14, 40, 14, 10, 10]
        for i, ancho in enumerate(anchos, start=1):
            ws.column_dimensions[get_column_letter(i)].width = ancho

        ws.freeze_panes = "A3"
        wb.save(filepath)
        print(f"✓ Reporte de traslados por factor guardado en: {filepath}")
          
    @staticmethod
    def generar_reporte_excel_multiplos(df_ajustados: pd.DataFrame, filepath: str = "reporte_multiplos.xlsx"):
        if df_ajustados.empty:
            print("No hay ítems ajustados para exportar.")
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Aproximación múltiplos"

        HEADER_FILL  = PatternFill("solid", start_color="1F4E79")
        ALT_ROW_FILL = PatternFill("solid", start_color="DEEAF1")
        TOTAL_FILL   = PatternFill("solid", start_color="BDD7EE")

        H_FONT     = Font(name="Arial", bold=True, color="FFFFFF", size=11)
        REG_FONT   = Font(name="Arial", size=10)
        TOT_FONT   = Font(name="Arial", bold=True, size=10)
        TITLE_FONT = Font(name="Arial", bold=True, size=13, color="1F4E79")
        NOTE_FONT  = Font(name="Arial", size=9, italic=True, color="595959")

        CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
        LEFT   = Alignment(horizontal="left",   vertical="center", wrap_text=True)

        thin = Side(style="thin", color="AAAAAA")
        BORDER_THIN = Border(left=thin, right=thin, top=thin, bottom=thin)

        # ── Título ────────────────────────────────────────────────────────────────
        HEADERS = [
            "Proveedor", "SKU", "Descripción", "Sede", "Bodega",
            "Col. base", "Stock antes", "Stock después", "Múltiplo", "Factor"
        ]
        ws.merge_cells(f"A1:{get_column_letter(len(HEADERS))}1")
        titulo = ws["A1"]
        titulo.value     = "REPORTE DE APROXIMACIÓN A MÚLTIPLOS"
        titulo.font      = TITLE_FONT
        titulo.alignment = CENTER
        ws.row_dimensions[1].height = 28

        # ── Encabezados ───────────────────────────────────────────────────────────
        for c_idx, header in enumerate(HEADERS, start=1):
            cell = ws.cell(row=2, column=c_idx, value=header)
            cell.fill      = HEADER_FILL
            cell.font      = H_FONT
            cell.alignment = CENTER
            cell.border    = BORDER_THIN
        ws.row_dimensions[2].height = 36

        # ── Datos ─────────────────────────────────────────────────────────────────
        for r_idx, (_, row) in enumerate(df_ajustados.iterrows(), start=3):
            fill = ALT_ROW_FILL if r_idx % 2 == 0 else None

            col_base    = str(row.get('col_base_usada', 'stock_seguridad'))
            stock_antes = row.get('stock_antes', row.get('stock_seguridad', 0))

            # Stock después: leer la columna base correcta del DataFrame ajustado
            stock_despues = int(row[col_base]) if col_base in row.index else int(row['stock_seguridad'])

            factor_val = row.get('factor_aproximacion', None)
            factor_str = round(float(factor_val), 4) if factor_val is not None else '-'

            valores = [
                str(row['marca_nom']),
                str(row['sku']),
                str(row['sku_nom']),
                str(row['sede']),
                str(row['bod']),
                col_base,
                int(stock_antes),
                stock_despues,
                int(row['multiplo_aplicado']),
                factor_str,
            ]
            alineaciones = [LEFT, CENTER, LEFT, CENTER, CENTER, CENTER, CENTER, CENTER, CENTER, CENTER]

            for c_idx, (val, alin) in enumerate(zip(valores, alineaciones), start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                cell.font      = REG_FONT
                cell.alignment = alin
                cell.border    = BORDER_THIN
                if fill:
                    cell.fill = fill

        # ── Fila de totales ───────────────────────────────────────────────────────
        total_row = 3 + len(df_ajustados)
        ws.merge_cells(f"A{total_row}:E{total_row}")
        for ci in range(1, len(HEADERS) + 1):
            cell = ws.cell(row=total_row, column=ci)
            cell.fill      = TOTAL_FILL
            cell.border    = BORDER_THIN
            cell.alignment = CENTER
            cell.font      = TOT_FONT
        ws.cell(row=total_row, column=1).value = f"Total ítems ajustados: {len(df_ajustados)}"

        # ── Nota explicativa ──────────────────────────────────────────────────────
        nota_row = total_row + 2
        ws.merge_cells(f"A{nota_row}:{get_column_letter(len(HEADERS))}{nota_row}")
        nota = ws[f"A{nota_row}"]
        nota.value = (
            f"NOTA: Se aproxima al múltiplo cuando factor >= {Pronosticos.FACTOR_UMBRAL}  "
            f"(factor = valor_antes / valor_aproximado).  "
            f"Factor < {Pronosticos.FACTOR_UMBRAL} → el producto fue redistribuido a otra sede vía traslado."
        )
        nota.font      = NOTE_FONT
        nota.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.row_dimensions[nota_row].height = 30

        # ── Anchos de columna ─────────────────────────────────────────────────────
        anchos = [28, 12, 42, 12, 10, 16, 14, 14, 10, 10]
        for i, ancho in enumerate(anchos, start=1):
            ws.column_dimensions[get_column_letter(i)].width = ancho

        ws.freeze_panes = "A3"
        wb.save(filepath)
        print(f"✓ Reporte Excel de múltiplos guardado en: {filepath}")
           
    @staticmethod
    def generar_reporte_txt_multiplos(
        df_total: pd.DataFrame,
        resultado_multiplo: pd.Series,
        stock_antes_multiplo: pd.Series,
        cantidadx3_antes_multiplo: pd.Series,
        obtener_multiplo,
        obtener_col_base,
        filepath: str = "reporte_multiplos.txt"
    ):
        """
        Genera un reporte TXT detallado con el factor de aproximación de cada producto
        y el resultado de la operación (aproximado / omitido / sin configuración / valor <= 0).

        Columnas mostradas por fila:
            - Proveedor, SKU, Descripción, Sede, Bodega
            - Columna base usada (stock_seguridad o cantidadx3)
            - Múltiplo configurado
            - Valor antes
            - Valor después (aproximado)
            - Factor  (valor_antes / valor_después)
            - Resultado: APROXIMADO | OMITIDO (factor >= umbral) | SIN CONFIG | VALOR <= 0
        """
        lines = []
        SEP_MAYOR = "=" * 130
        SEP_MENOR = "-" * 130
        UMBRAL    = Pronosticos.FACTOR_UMBRAL

        lines.append(SEP_MAYOR)
        lines.append("REPORTE DETALLADO DE APROXIMACIÓN A MÚLTIPLOS")
        lines.append(f"Factor umbral aplicado: {UMBRAL}  "
                    f"(factor < {UMBRAL} → SE APROXIMA  |  factor >= {UMBRAL} → SE OMITE)")
        lines.append(SEP_MAYOR)
        lines.append("")

        # ── Encabezado de tabla ──────────────────────────────────────────────────────
        header = (
            f"{'Proveedor':<25} {'SKU':<8} {'Descripción':<40} "
            f"{'Sede':<10} {'Bod':<6} {'Col Base':<16} "
            f"{'Múltiplo':>9} {'Antes':>8} {'Después':>9} "
            f"{'Factor':>7}  {'Resultado'}"
        )
        lines.append(header)
        lines.append(SEP_MENOR)

        # Contadores para el resumen final
        cnt_aproximado   = 0
        cnt_omitido      = 0
        cnt_sin_config   = 0
        cnt_valor_cero   = 0

        for idx, row in df_total.iterrows():
            proveedor_str = str(row['marca_nom'])
            sku_str       = str(row['sku'])
            sku_nom_str   = str(row['sku_nom'])[:38]   # truncar para que quepa
            sede_str      = str(row['sede'])
            bod_str       = str(row['bod'])

            multiplo  = obtener_multiplo(proveedor_str, sku_str)
            col_base  = obtener_col_base(proveedor_str, sku_str)
            valor_base = row[col_base]

            # Determinar resultado
            if multiplo is None or multiplo <= 0:
                resultado   = "SIN CONFIG"
                factor_str  = "  -    "
                antes_str   = f"{valor_base:>8.1f}"
                despues_str = f"{valor_base:>9.1f}"
                cnt_sin_config += 1

            elif valor_base <= 0:
                resultado   = f"VALOR <= 0  (base={col_base})"
                factor_str  = "  -    "
                antes_str   = f"{valor_base:>8.1f}"
                despues_str = f"{valor_base:>9.1f}"
                cnt_valor_cero += 1

            else:
                res = resultado_multiplo.loc[idx]
                factor        = res['factor']
                valor_aprox   = res['valor_aproximado']
                fue_aproximado = res['aproximado']

                factor_str  = f"{factor:>7.4f}" if factor is not None else "  -    "
                antes_str   = f"{valor_base:>8.1f}"
                despues_str = f"{valor_aprox:>9.1f}"

                if fue_aproximado:
                    resultado = f"APROXIMADO  ({valor_base:.1f} → {valor_aprox:.1f})"
                    cnt_aproximado += 1
                else:
                    resultado = (
                        f"OMITIDO  (factor {factor:.4f} >= umbral {UMBRAL}) "
                        f"— valor sin cambio: {valor_base:.1f}"
                    )
                    cnt_omitido += 1

            line = (
                f"{proveedor_str:<25} {sku_str:<8} {sku_nom_str:<40} "
                f"{sede_str:<10} {bod_str:<6} {col_base:<16} "
                f"{str(multiplo) if multiplo else '-':>9} "
                f"{antes_str} {despues_str} "
                f"{factor_str}  {resultado}"
            )
            lines.append(line)

        # ── Resumen final ────────────────────────────────────────────────────────────
        lines.append("")
        lines.append(SEP_MAYOR)
        lines.append("RESUMEN")
        lines.append(SEP_MAYOR)
        total = cnt_aproximado + cnt_omitido + cnt_sin_config + cnt_valor_cero
        lines.append(f"  Total de ítems evaluados   : {total}")
        lines.append(f"  Aproximados (factor < {UMBRAL}) : {cnt_aproximado}")
        lines.append(f"  Omitidos   (factor >= {UMBRAL}) : {cnt_omitido}")
        lines.append(f"  Sin configuración de múltiplo : {cnt_sin_config}")
        lines.append(f"  Valor base <= 0               : {cnt_valor_cero}")
        lines.append(SEP_MAYOR)

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write("\n".join(lines))

        print(f"✓ Reporte TXT de múltiplos guardado en: {filepath}")
    
    @staticmethod
    def guardar_reporte_traslados_bd(df_traslados: pd.DataFrame):
        """
        Guarda en base de datos el resumen de traslados entre sedes,
        agrupado por (sku, sede_origen, sede_destino), en lugar de
        generar un archivo Excel con una hoja por sede origen.

        Args:
            df_traslados: DataFrame con columnas:
                sku, sku_nom, sede_origen, bodega_origen,
                sede_destino, bodega_destino, cantidad,
                stock_origen_antes, stock_destino_antes,
                inventario_origen, inventario_destino, marca_nom (proveedor)
        """
        if df_traslados.empty:
            print("No hay traslados para guardar en la base de datos.")
            return

        # ── Mismo groupby que se usaba para armar el pivote por sede ─────────────
        # (sku, marca_nom, sku_nom, sede_origen, sede_destino) → suma de cantidad
        df_resumen = (
            df_traslados
            .groupby(["sku", "marca_nom", "sku_nom", "sede_origen", "sede_destino"])["cantidad"]
            .sum()
            .reset_index()
        )

        # volcar_dataframe filtra automáticamente las columnas válidas del modelo,
        # así que basta con que los nombres coincidan con los campos de TrasladoResumenSede
        Pronosticos.volcar_dataframe(df_resumen, TrasladoResumenSede)

        print(f"✓ {len(df_resumen)} registros de traslados guardados en la base de datos "
            f"(tabla '{TrasladoResumenSede._meta.db_table}').")
    
    def pronosticos():  
        print("guardando pronosticos...")
        # obtener los dataframes de la bd
        CLAVES = ['sku', 'sku_nom', 'bod']

        def leer_pronostico(model, cols_valor, nombre_std):
            # Solo las filas del mes 13 y solo las columnas que se usan
            df_m13 = pd.DataFrame(list(
                model.objects.filter(mm=13).values(*CLAVES, *cols_valor)
            ))
            # Desviación estándar del error calculada en Postgres (sample=True = .std() de pandas)
            df_std = pd.DataFrame(list(
                model.objects.values(*CLAVES)
                    .annotate(**{nombre_std: StdDev('error', sample=True)})
                    .order_by()   # evita que un ordering del Meta rompa el GROUP BY
            ))
            df_std[nombre_std] = pd.to_numeric(df_std[nombre_std], errors='coerce').astype(float)
            return df_m13, df_std

        df_demanda = pd.DataFrame(list(Demanda.objects.all().values())).drop(columns=['id'])
        p3_m13,  std_p3  = leer_pronostico(PronosticoMoviln3, ['ECM', 'promedio_movil'], 'desviacion_estandar_p3')
        p4_m13,  std_p4  = leer_pronostico(PronosticoMoviln4, ['ECM', 'promedio_movil'], 'desviacion_estandar_p4')
        p5_m13,  std_p5  = leer_pronostico(PronosticoMoviln5, ['ECM', 'promedio_movil'], 'desviacion_estandar_p5')
        ses_m13, std_ses = leer_pronostico(PronosticoSes,     ['ECM', 'pronostico_ses'], 'desviacion_estandar_ses')
        sed_m13, std_sed = leer_pronostico(PronosticoSed,     ['ECM', 'pronostico_sed'], 'desviacion_estandar_sed')
        
        fecha_corte_reciente = Inventario.objects.aggregate(Max('fecha_corte'))['fecha_corte__max']

        inv = (
            Inventario.objects
            .filter(fecha_corte=fecha_corte_reciente)
            .values('sku', 'sku_nom', 'bod')
            .annotate(inv_saldo=Sum('inv_saldo'))
        )
        df_inventario = pd.DataFrame(list(inv))
        
        reemplazo = {
            '0102': '0101',
            '0105': '0101',
            '0202': '0201',
            '0205': '0201',
            '0302': '0301',
            '0305': '0301',
            '0402': '0401',
            '0405': '0401'
        }
        # Reemplazar los valores en la columna 'bod' del DataFrame df_inventario
        df_inventario['bod'] = df_inventario['bod'].replace(reemplazo)
        # sumar los valores de inv_saldo por sku, sku_nom y bod
        df_inventario = df_inventario.groupby(['sku', 'sku_nom', 'bod'], as_index=False).agg({'inv_saldo': 'sum'})
        
        # Diccionario de reemplazo
        reemplazos_bod = {
            '0105': '0101',
            '0205': '0201',
            '0305': '0301',
            '0405': '0401'
        }
        
        # eliminar duplicados en df_demanda
        df_demanda_drop = df_demanda.drop_duplicates(subset=['sku', 'sku_nom', 'bod']).reset_index(drop=True)
        
        # Asegúrate de que las columnas relevantes sean tipo string
        df_demanda_drop['bod'] = df_demanda_drop['bod'].astype(str)
        df_inventario['bod'] = df_inventario['bod'].astype(str)
        df_demanda_drop['sku'] = df_demanda_drop['sku'].astype(str)
        df_inventario['sku'] = df_inventario['sku'].astype(str)
        df_demanda_drop['sku_nom'] = df_demanda_drop['sku_nom'].astype(str)
        df_inventario['sku_nom'] = df_inventario['sku_nom'].astype(str)
        
        # Reemplazar los valores en la columna 'bod' del DataFrame df_demanda
        df_demanda_bod = df_demanda_drop.copy()
        df_demanda_bod['bod'] = df_demanda_bod['bod'].replace(reemplazos_bod)
        # Estandariza tipos en ambas tablas antes del merge:
        cols_merge = ['sku', 'bod']
        for col in cols_merge:
            df_demanda_bod[col] = df_demanda_bod[col].astype(str).str.strip()
            df_inventario[col] = df_inventario[col].astype(str).str.strip()
        
        df_demanda_final = pd.merge(
            df_demanda_bod,
            df_inventario[['sku', 'sku_nom', 'bod', 'inv_saldo']],
            on=['sku', 'sku_nom', 'bod'],
            how='left'
        )
        df_demanda_final.rename(columns={'inv_saldo': 'inventario'}, inplace=True)
        # Rellenar con 0 si no hay coincidencia
        df_demanda_final['inventario'] = df_demanda_final['inventario'].fillna(0)
        # Convertir inv_saldo a entero si quieres evitar decimales
        # merged_df['inv_saldo'] = merged_df['inv_saldo'].astype(int)
        
        # Diccionario de reemplazo
        reverse_reemplazos_bod = {
            '0101': '0105',
            '0201': '0205',
            '0301': '0305',
            '0401': '0405'
        }
        df_demanda_final['bod'] = df_demanda_final['bod'].replace(reverse_reemplazos_bod)
        
        
        # extraer los datos de df_pronostico_p3 del mes 13
        # df_total = df_pronostico_p3[df_pronostico_p3['mm'] == 13].copy()
        
        p4_m13.rename(columns={'ECM': 'ECM_P4', 'promedio_movil': 'promedio_movil_p4'}, inplace=True)
        p5_m13.rename(columns={'ECM': 'ECM_P5', 'promedio_movil': 'promedio_movil_p5'}, inplace=True)
        ses_m13.rename(columns={'ECM': 'ECM_SES'}, inplace=True)
        sed_m13.rename(columns={'ECM': 'ECM_SED'}, inplace=True)
        
        df_total = pd.merge(df_demanda_final, p3_m13, on=CLAVES, how='left')
        df_total = pd.merge(df_total, p4_m13,  on=CLAVES, how='left')
        df_total = pd.merge(df_total, p5_m13,  on=CLAVES, how='left')
        df_total = pd.merge(df_total, ses_m13, on=CLAVES, how='left')
        df_total = pd.merge(df_total, sed_m13, on=CLAVES, how='left')
        
        # Asegúrate de que todas las columnas estén en formato numérico
        cols_ecm = ['ECM', 'ECM_P4', 'ECM_P5', 'ECM_SES', 'ECM_SED']
        # df_ecm_total[cols_ecm] = df_ecm_total[cols_ecm].replace(',', '.', regex=True).astype(float)

        # Crear la nueva columna con el valor mínimo por fila
        df_total['ECM_MIN'] = df_total[cols_ecm].min(axis=1)
        df_total['ECM_MIN_COL'] = df_total[cols_ecm].idxmin(axis=1)
        
        def obtener_promedio_movil(row):
            if row['ECM_MIN_COL'] == 'ECM':
                return row['promedio_movil']
            elif row['ECM_MIN_COL'] == 'ECM_P4':
                return row['promedio_movil_p4']
            elif row['ECM_MIN_COL'] == 'ECM_P5':
                return row['promedio_movil_p5']
            elif row['ECM_MIN_COL'] == 'ECM_SES':
                return row['pronostico_ses']
            elif row['ECM_MIN_COL'] == 'ECM_SED':
                return row['pronostico_sed']  
            else:
                return None 
        # Aplicar la función fila por fila
        df_total['MEJOR_PRONOSTICO'] = df_total.apply(obtener_promedio_movil, axis=1)
        df_total['MEJOR_PRONOSTICO'] = np.ceil(df_total['MEJOR_PRONOSTICO'])

        # Nombre del método seleccionado (menor ECM), con los mismos nombres de la gráfica web
        NOMBRES_METODO = {
            'ECM':     'Promedio móvil n=3',
            'ECM_P4':  'Promedio móvil n=4',
            'ECM_P5':  'Promedio móvil n=5',
            'ECM_SES': 'Suavización simple',
            'ECM_SED': 'Suavización doble',
        }
        df_total['METODO_PRONOSTICO'] = df_total['ECM_MIN_COL'].map(NOMBRES_METODO)
        
        # df_ecm_total.to_excel("ECM_total.xlsx", index=False)
        # Claves únicas para agrupar (puedes agregar más si es necesario)
        claves = ['sku', 'sku_nom', 'bod']

        # Crear un índice para llevar la cuenta del pronóstico
        index_pronostico = 0

        # Agrupar el DataFrame como está, sin reordenar
        for _, grupo in df_demanda.groupby(claves):
            # Tomar los últimos 4 registros (ya está ordenado)
            ultimos_4 = grupo.tail(4)
            # Verificar si el total es cero en todos los últimos 4
            if (ultimos_4['total'] == 0).all():
                # Asignar 0 a la posición correspondiente del pronóstico
                # pronostico_final[index_pronostico] = 0
                # obtener el sku, el sku_nom y bod quitando duplicados y luego comparar por sku, sku_nom y bod con el DataFrame df_ecm_total y poner un cero en la columna MEJOR_PRONOSTICO correspondiente
                sku = ultimos_4['sku'].iloc[0]
                sku_nom = ultimos_4['sku_nom'].iloc[0]
                bod = ultimos_4['bod'].iloc[0]
                df_total.loc[(df_total['sku'] == sku) & (df_total['sku_nom'] == sku_nom) & (df_total['bod'] == bod), 'MEJOR_PRONOSTICO'] = 0 
                df_total.loc[(df_total['sku'] == sku) & (df_total['sku_nom'] == sku_nom) & (df_total['bod'] == bod), 'METODO_PRONOSTICO'] = 'Sin demanda (últimos 4 meses en 0)'
            # Aumentar el índice (1 pronóstico por grupo)
            index_pronostico += 1
        
        #---------calcular estadisticas de moda y promedio---------
        def calcular_moda_personalizada(valores):
            modas = multimode(valores)
            if len(modas) == len(set(valores)):
                # No hay moda (todos únicos), retornar el valor más grande
                return max(valores)
            else:
                # Retornar la moda menor (por defecto)
                return modas[0]
        def calcularEstadisticas(grupo, n):
            ultimos_n = grupo.tail(n)
            totales = ultimos_n['total'].tolist()

            moda_val = calcular_moda_personalizada(totales)
            promedio = round(ultimos_n['total'].mean()) if not ultimos_n.empty else None

            fila_resultado = grupo.iloc[[0]].copy()
            fila_resultado['MODA_TOTAL'] = moda_val
            fila_resultado['PROM_TOTAL'] = promedio

            return fila_resultado
        
        def calcular_estadisticas_n(df, n, sufijo):
            claves_est = ['sku', 'sku_nom', 'bod']
            ultimos = df.groupby(claves_est, sort=False).tail(n)
            ultimos = ultimos.assign(total=pd.to_numeric(ultimos['total']))
            out = (
                ultimos.groupby(claves_est, sort=False)['total']
                .agg(
                    moda=lambda s: calcular_moda_personalizada(s.tolist()),
                    promedio='mean',
                )
                .reset_index()
            )
            out['promedio'] = out['promedio'].round()
            return out.rename(columns={'moda': f'moda_{sufijo}', 'promedio': f'promedio_{sufijo}'})

        df_demanda_mod_pro_p3 = calcular_estadisticas_n(df_demanda, 9, 'p3')
        df_demanda_mod_pro_p4 = calcular_estadisticas_n(df_demanda, 8, 'p4')
        df_demanda_mod_pro_p5 = calcular_estadisticas_n(df_demanda, 7, 'p5')

        "NOTA: LA MODA Y EL PROMEDIO EN P3 SON LOS MISMOS VALORES QUE EN SES Y SED. POR ESO NO SE CALCULAN"
        
        # Resta de la cantidad a comprar
        df_total['cantidad'] = df_total['MEJOR_PRONOSTICO'] - df_total['inventario']
        
        df_total = pd.merge(
            df_total,
            df_demanda_mod_pro_p3[['sku', 'sku_nom', 'bod', 'moda_p3', 'promedio_p3']],
            on=['sku', 'sku_nom', 'bod'],
            how='left'
        )
        df_total = pd.merge(
            df_total,
            df_demanda_mod_pro_p4[['sku', 'sku_nom', 'bod', 'moda_p4', 'promedio_p4']],
            on=['sku', 'sku_nom', 'bod'],
            how='left'
        )
        df_total = pd.merge(
            df_total,
            df_demanda_mod_pro_p5[['sku', 'sku_nom', 'bod', 'moda_p5', 'promedio_p5']],
            on=['sku', 'sku_nom', 'bod'],
            how='left'
        )
        
        df_total['cantidadx3'] = (df_total['MEJOR_PRONOSTICO'] * 3) - df_total['inventario']

        tiempo_entrega = LeadTime.objects.all()
        tiempo_entrega = tiempo_entrega.values('marca_nom', 'tiempo_entrega')
        df_tiempo_entrega = pd.DataFrame(list(tiempo_entrega))
        cols_merge = ['marca_nom']
        for col in cols_merge:
            # df_demanda_final[col] = df_demanda_final[col].astype(str).str.strip()
            df_tiempo_entrega[col] = df_tiempo_entrega[col].astype(str).str.strip()

        df_total = pd.merge(
            df_total,
            df_tiempo_entrega[['marca_nom', 'tiempo_entrega']],
            on=['marca_nom'],
            how='left'
        )
        # poner en cero los valores de tiempo_entrega que son nulos
        df_total['tiempo_entrega'] = df_total['tiempo_entrega'].fillna(0)

        # ==============================================================================
        # PRODUCTOS_CONFIG — Configuración unificada de proveedores y SKUs
        #
        # Se carga UNA SOLA VEZ aquí, antes del cálculo del stock de seguridad, porque
        # 'dias_inventario' se necesita en calcularStockSeguridad y el resto de los
        # valores (traslado, col_base, multiplo) se usan más abajo.
        #
        # Estructura de cada entrada:
        #   (proveedor, sku): (traslado: bool, col_base: str, multiplo: int, dias_inventario: int)
        #
        #   traslado        → True/False: si este SKU participa en redistribución entre sedes
        #   col_base        → 'stock_seguridad' o 'cantidadx3': columna de referencia para
        #                     traslados Y para la aproximación al múltiplo de compra
        #   multiplo        → entero: unidad mínima de compra (math.ceil(valor/multiplo)*multiplo)
        #   dias_inventario → entero: días máximos de inventario permitidos para ese producto
        #
        # Comodín '*' en sku aplica a todos los SKUs de ese proveedor que no tengan
        # entrada exacta. Las funciones helper resuelven la búsqueda en este orden:
        #   1. Coincidencia exacta  (proveedor, sku)
        #   2. Comodín de proveedor (proveedor, '*')
        #   3. Valor por defecto    (False, 'stock_seguridad', None, DIAS_INVENTARIO_DEFAULT)
        # ==============================================================================
        PRODUCTOS_CONFIG = Pronosticos.cargar_productos_config_desde_bd()
        
        def _resolver_config(proveedor: str, sku: str) -> tuple[bool, str, int | None, int]:
            """Retorna (traslado, col_base, multiplo, dias_inventario) para (proveedor, sku)."""
            clave_exacta  = (proveedor, sku)
            clave_comodin = (proveedor, '*')
            if clave_exacta in PRODUCTOS_CONFIG:
                return PRODUCTOS_CONFIG[clave_exacta]
            if clave_comodin in PRODUCTOS_CONFIG:
                return PRODUCTOS_CONFIG[clave_comodin]
            return (False, 'stock_seguridad', None, Pronosticos.DIAS_INVENTARIO_DEFAULT)

        def obtener_config_traslado(proveedor: str, sku: str) -> tuple[bool, str]:
            """Retorna (habilitado, metodo) para la optimización de traslados."""
            traslado, col_base, _, _ = _resolver_config(proveedor, sku)
            return traslado, col_base

        def obtener_multiplo(proveedor: str, sku: str) -> int | None:
            """Retorna el múltiplo numérico o None si no hay configuración."""
            return _resolver_config(proveedor, sku)[2]

        def obtener_col_base(proveedor: str, sku: str) -> str:
            """Retorna 'stock_seguridad' o 'cantidadx3'."""
            return _resolver_config(proveedor, sku)[1]

        def obtener_dias_inventario(proveedor: str, sku: str) -> int:
            """Retorna los días de inventario máximos configurados, o el valor por defecto."""
            dias = _resolver_config(proveedor, sku)[3]
            return int(dias) if dias and dias > 0 else Pronosticos.DIAS_INVENTARIO_DEFAULT

        z = 1.960 #97.5% de confianza
        
        # Unir los DataFrames de desviación estándar al DataFrame df_total
        df_total = pd.merge(df_total, std_p3,  on=CLAVES, how='left')
        df_total = pd.merge(df_total, std_p4,  on=CLAVES, how='left')
        df_total = pd.merge(df_total, std_p5,  on=CLAVES, how='left')
        df_total = pd.merge(df_total, std_ses, on=CLAVES, how='left')
        df_total = pd.merge(df_total, std_sed, on=CLAVES, how='left')
        
        # Calcular el stock de seguridad
        def calcularStockSeguridad(row):
            # Determinar qué desviación, moda y promedio usar según ECM_MIN_COL
            if row['ECM_MIN_COL'] == 'ECM':
                desviacion_estandar = row['desviacion_estandar_p3']
                moda = row['moda_p3']
                promedio = row['promedio_p3']
            elif row['ECM_MIN_COL'] == 'ECM_P4':
                desviacion_estandar = row['desviacion_estandar_p4']
                moda = row['moda_p4']
                promedio = row['promedio_p4']
            elif row['ECM_MIN_COL'] == 'ECM_P5':
                desviacion_estandar = row['desviacion_estandar_p5']
                moda = row['moda_p5']
                promedio = row['promedio_p5']
            elif row['ECM_MIN_COL'] == 'ECM_SES':
                desviacion_estandar = row['desviacion_estandar_ses']
                moda = row['moda_p3']
                promedio = row['promedio_p3']
            else:  # ECM_SED
                desviacion_estandar = row['desviacion_estandar_sed']
                moda = row['moda_p3']
                promedio = row['promedio_p3']
            
            # Variables comunes
            mejor_pronostico = int(row['MEJOR_PRONOSTICO'])
            inventario = int(row['inventario'])
            
            # Calcular stock base
            stock = z * desviacion_estandar * math.sqrt(row['tiempo_entrega'])
            
            # Si no hay pronóstico o moda, stock = 0
            if mejor_pronostico == 0 or moda == 0:
                stock = 0
            
            # Calcular stock de seguridad inicial
            stock_seguridad = math.ceil(stock + mejor_pronostico - inventario)
            
            # Calcular días de inventario (SIN usar listas globales)
            if promedio != 0:
                dias_inventario_actual = round((stock / promedio) * 30)
            else:
                dias_inventario_actual = 0

            # Días de inventario máximo configurados para este (proveedor, sku)
            dias_inv_row = int(row.get('dias_inv_config') or Pronosticos.DIAS_INVENTARIO_DEFAULT)

            # Ajustar si excede días de inventario máximo
            if dias_inventario_actual > dias_inv_row:
                stock_seguridad = math.ceil(promedio + mejor_pronostico - inventario)
            
            # Calcular días de inventario final
            if promedio != 0:
                dias_inventario_final_actual = round((stock_seguridad / promedio) * 30)
            else:
                dias_inventario_final_actual = 0
            
            # Retornar múltiples valores como Series
            return pd.Series({
                'stock_seguridad': stock_seguridad,
                'stock_base': stock,
                'dias_inventario': dias_inventario_actual,
                'dias_inventario_final': dias_inventario_final_actual,
                'dias_inv_max': dias_inv_row
            })

        # Días de inventario por (proveedor, sku) — con valor por defecto para los
        # productos que no aparecen en la tabla config_proveedor_sku
        df_total['dias_inv_config'] = df_total.apply(
            lambda r: obtener_dias_inventario(str(r['marca_nom']), str(r['sku'])), axis=1
        )

        df_resultado = df_total.apply(calcularStockSeguridad, axis=1)
        df_total[['stock_seguridad', 'stock_base', 'dias_inventario',
                  'dias_inventario_final', 'dias_inv_max']] = df_resultado

        df_total.reset_index(drop=True, inplace=True)
        #---------------------------------------------------------------CAMBIOS-------------------------------------------------
        
        # ==========================================
        # OPTIMIZACIÓN DE TRASLADOS ENTRE SEDES
        # ==========================================
        # Estructura: { (proveedor, sku): (habilitado: bool, metodo: str) }
        # metodo puede ser 'stock_seguridad' o 'cantidadx3' (cantidad x3 del promedio mensual)
        # Comodín '*' aplica a todos los SKUs de ese proveedor.
        traslados_config_dict = {
            clave: (habilitado, col_base)
            for clave, (habilitado, col_base, _multiplo, _dias) in PRODUCTOS_CONFIG.items()
        }
        df_total, df_traslados = Pronosticos.optimizar_traslados_entre_sedes(df_total, traslados_config_dict)
        
        # Generar reporte de traslados en excel solamente--------------------------------
        # if not df_traslados.empty:
        #     print(f"\n✓ Se realizaron {len(df_traslados)} traslados entre sedes.")
            
        #     # Guardar reporte detallado en archivo
        #     reporte_lines = []
        #     reporte_lines.append("=" * 100)
        #     reporte_lines.append("REPORTE DE TRASLADOS ENTRE SEDES")
        #     reporte_lines.append("=" * 100)
        #     reporte_lines.append("")
            
        #     for idx, traslado in df_traslados.iterrows():
        #         # Stock de seguridad: origen pierde (suma porque es negativo), destino gana (resta porque es positivo)
        #         valor_origen_despues  = traslado['valor_origen_antes'] + traslado['cantidad']
        #         valor_destino_despues = traslado['valor_destino_antes'] - traslado['cantidad']

        #         inv_origen_despues  = traslado['inventario_origen']  - traslado['cantidad']
        #         inv_destino_despues = traslado['inventario_destino'] + traslado['cantidad']

        #         reporte_lines.append(f"Producto: {traslado['sku']} - {traslado['sku_nom']} ({traslado['metodo']})")
        #         reporte_lines.append(
        #             f"  Origen:  {traslado['sede_origen']} (Bodega {traslado['bodega_origen']}) "
        #             f"- Valor antes: {traslado['valor_origen_antes']:.0f}  →  después: {valor_origen_despues:.0f}"
        #         )
        #         reporte_lines.append(
        #             f"  Destino: {traslado['sede_destino']} (Bodega {traslado['bodega_destino']}) "
        #             f"- Valor antes: {traslado['valor_destino_antes']:.0f}  →  después: {valor_destino_despues:.0f}"
        #             f" | Inventario antes: {traslado['inventario_destino']:.0f}  →  después: {inv_destino_despues:.0f}"
        #         )
        #         reporte_lines.append(f"  Cantidad trasladada: {traslado['cantidad']:.0f}")
        #         reporte_lines.append("")
                        
        #         reporte_lines.append("=" * 100)
            
        #     # Guardar archivo de log (opcional - comentado para evitar problemas con permisos)
        #     # with open('log_traslados.txt', 'w', encoding='utf-8') as f:
        #     #     f.write("\n".join(reporte_lines))
        #     # print("\nReporte detallado guardado en: log_traslados.txt")
        #     Pronosticos.generar_reporte_excel_traslados(df_traslados, "reporte_traslados.xlsx")
        # else:
        #     print("\n✓ No se requirieron traslados entre sedes.")
        
        if not df_traslados.empty:
            print(f"\n✓ Se realizaron {len(df_traslados)} traslados entre sedes.")
            Pronosticos.guardar_reporte_traslados_bd(df_traslados)
        else:
            print("\n✓ No se requirieron traslados entre sedes.")
        
        # Actualizar el stock_seguridad con el stock_seguridad_ajustado
        df_total['stock_seguridad'] = df_total['stock_seguridad_ajustado']
        # ==========================================
        # FIN OPTIMIZACIÓN DE TRASLADOS
        # ==========================================
        
        # ==========================================
        # APROXIMACIÓN AL MÚLTIPLO MÁS CERCANO
        # ==========================================
        #
        # OBJETIVO:
        #   Redondear al alza el valor de stock de cada fila al múltiplo configurado
        #   para ese (proveedor, SKU). El múltiplo se aplica sobre la columna que
        #   indique col_base para ese producto:
        #     - 'stock_seguridad' → el resultado se escribe en df_total['stock_seguridad']
        #     - 'cantidadx3'      → el resultado se escribe en df_total['cantidadx3']
        #
        # Esto es importante porque algunos productos usan cantidadx3 como criterio
        # de compra (no stock_seguridad), y la aproximación debe respetar esa columna.
        #
        # FLUJO:
        #   1. obtener_multiplo   → devuelve el múltiplo numérico para (proveedor, sku)
        #   2. obtener_col_base   → devuelve qué columna es la base ('stock_seguridad'
        #                           o 'cantidadx3') para (proveedor, sku)
        #   3. aproximar_stock_a_multiplo → aplica math.ceil(valor / multiplo) * multiplo
        #                                   sobre la columna base y devuelve el par
        #                                   (valor_aproximado, col_base) para poder
        #                                   escribir el resultado en la columna correcta.
        # ==========================================

        def aproximar_stock_a_multiplo(row) -> pd.Series:
            """
            Aproxima el valor de la columna base al múltiplo superior más cercano,
            SIEMPRE QUE el factor de aproximación sea menor al FACTOR_UMBRAL.
        
            Factor de aproximación para múltiplos:
                valor_antes   = valor actual de la columna base
                valor_después = math.ceil(valor_antes / multiplo) * multiplo
                factor        = valor_antes / valor_después
        
            Si factor >= FACTOR_UMBRAL  → se aplica la aproximación (cambio significativo).
            Si factor < FACTOR_UMBRAL  → NO se aproxima (el valor ya está cerca del múltiplo,
                                        el redondeo sería menor al umbral de relevancia).
            """
            proveedor_str = str(row['marca_nom'])
            sku_str       = str(row['sku'])
        
            multiplo = obtener_multiplo(proveedor_str, sku_str)
            col_base = obtener_col_base(proveedor_str, sku_str)
        
            # Sin múltiplo configurado o inválido → sin cambio
            if multiplo is None or multiplo <= 0:
                return pd.Series({
                    'valor_aproximado': row[col_base],
                    'col_destino':      col_base,
                    'factor':           None,
                    'aproximado':       False,
                })
        
            valor_base = row[col_base]
        
            # Valor base <= 0 → no tiene sentido aproximar
            if valor_base <= 0:
                return pd.Series({
                    'valor_aproximado': row[col_base],
                    'col_destino':      col_base,
                    'factor':           None,
                    'aproximado':       False,
                })
        
            # Calcular el valor aproximado al múltiplo superior
            valor_aproximado = math.ceil(valor_base / multiplo) * multiplo
        
            # ── CONDICIÓN DE FACTOR ───────────────────────────────────────────────────
            # factor = valor_antes / valor_después
            # Cuanto más pequeño el factor (más lejos de 1), mayor es el redondeo.
            # Si ya está muy cerca del múltiplo (factor ≥ umbral), no se redondea.
            if valor_aproximado == 0:
                # Evitar división por cero (no debería ocurrir con ceil, pero por seguridad)
                factor = 0.0
            else:
                factor = valor_base / valor_aproximado
        
            if factor < Pronosticos.FACTOR_UMBRAL:
                # El cambio al múltiplo sería demasiado grande → no aproximar
                # (estos casos deberían haberse resuelto vía traslados)
                return pd.Series({
                    'valor_aproximado': row[col_base],
                    'col_destino':      col_base,
                    'factor':           round(factor, 4),
                    'aproximado':       False,
                })
            # ── FIN CONDICIÓN DE FACTOR ───────────────────────────────────────────────
        
            return pd.Series({
                'valor_aproximado': valor_aproximado,
                'col_destino':      col_base,
                'factor':           round(factor, 4),
                'aproximado':       True,                 # marca que SÍ se aplicó
            })
        
        # ── Guardar copias previas para el reporte de múltiplos ──────────────────────
        stock_antes_multiplo      = df_total['stock_seguridad'].copy()
        cantidad_antes_multiplo   = df_total['cantidad'].copy()
        cantidadx3_antes_multiplo = df_total['cantidadx3'].copy()

        # ═══════════════════════════════════════════════════════════════════════════════
        # FASE 0: Pre-calcular el factor para TODOS los ítems ANTES de aproximar,
        #         identificar los que NO cumplirán el factor (serán excluidos del pedido)
        #         y redistribuir su cantidad hacia la sede que SÍ va a pedir.
        # ═══════════════════════════════════════════════════════════════════════════════

        def calcular_factor_previo(row) -> dict:
            """
            Calcula el factor de aproximación sin aplicar cambios al DataFrame.
            Retorna un dict con: multiplo, col_base, valor_base, valor_aproximado, factor, cumple.
            """
            proveedor_str = str(row['marca_nom'])
            sku_str       = str(row['sku'])
            multiplo      = obtener_multiplo(proveedor_str, sku_str)
            col_base      = obtener_col_base(proveedor_str, sku_str)

            if multiplo is None or multiplo <= 0:
                return {'multiplo': multiplo, 'col_base': col_base,
                        'valor_base': None, 'valor_aproximado': None,
                        'factor': None, 'cumple': True}   # sin config → no se toca

            valor_base = row[col_base]

            if valor_base <= 0:
                return {'multiplo': multiplo, 'col_base': col_base,
                        'valor_base': valor_base, 'valor_aproximado': valor_base,
                        'factor': None, 'cumple': True}   # valor <=0 → no se toca

            valor_aproximado = math.ceil(valor_base / multiplo) * multiplo
            factor = (valor_base / valor_aproximado) if valor_aproximado != 0 else 0.0

            # cumple = True  → pasará la aproximación (factor >= umbral)
            # cumple = False → NO pasará (factor < umbral), será candidato a traslado
            cumple = factor >= Pronosticos.FACTOR_UMBRAL

            return {'multiplo': multiplo, 'col_base': col_base,
                    'valor_base': valor_base, 'valor_aproximado': valor_aproximado,
                    'factor': round(factor, 4), 'cumple': cumple}

        factores_previos = df_total.apply(calcular_factor_previo, axis=1)

        # ── Identificar ítems que NO cumplen el factor (excluidos del pedido propio) ──
        # Para cada (sku, sku_nom, col_base) agrupar las sedes:
        #   - sedes_no_cumplen: no van a aproximar → deben recibir traslado
        #   - sedes_cumplen:    sí van a aproximar → deben sumar la cantidad extra
        #
        # La lógica es:
        #   cantidad_extra = valor_base de la sede que no cumple
        #   → se suma a la col_base de la sede que cumple (la de mayor stock)
        #   → antes de aproximar al múltiplo

        def construir_detalle_traslado(sku_val, df_traslados):
            """
            Construye el texto descriptivo de traslados para un SKU.
            Formato: 'De Tuluá trasladar 3 a Buga, De Cali trasladar 5 a Buga'
            """
            if df_traslados.empty:
                return ''
            filas = df_traslados[df_traslados['sku'] == sku_val]
            if filas.empty:
                return ''
            partes = []
            for _, t in filas.iterrows():
                partes.append(
                    f"De {t['sede_origen']} trasladar {int(t['cantidad'])} a {t['sede_destino']}"
                )
            return ', '.join(partes)
        
        traslados_por_factor = []   # anotaciones de traslado interno a generar al final
        # Agrupar por (sku, sku_nom) — mismo producto en distintas sedes
        for (sku_val, sku_nom_val), grupo_idx in df_total.groupby(['sku', 'sku_nom']).groups.items():
            grupo = df_total.loc[grupo_idx]

            idx_no_cumplen = [i for i in grupo_idx if not factores_previos[i]['cumple']
                              and factores_previos[i]['factor'] is not None]
            idx_cumplen    = [i for i in grupo_idx if factores_previos[i]['cumple']
                              and factores_previos[i]['factor'] is not None
                              and factores_previos[i]['valor_base'] is not None
                              and factores_previos[i]['valor_base'] > 0]

            if not idx_no_cumplen:
                continue

            # Detalle de traslados entre sedes para este SKU (del paso anterior)
            detalle_traslado_sedes = construir_detalle_traslado(sku_val, df_traslados)

            # ══════════════════════════════════════════════════════════════════════
            # CASO ESPECIAL: ninguna sede cumple el factor → consolidación total
            # ══════════════════════════════════════════════════════════════════════
            if not idx_cumplen:
                col_base_ref = factores_previos[idx_no_cumplen[0]]['col_base']
                multiplo_ref = factores_previos[idx_no_cumplen[0]]['multiplo']

                idx_consolidador = max(
                    idx_no_cumplen,
                    key=lambda i: df_total.at[i, factores_previos[i]['col_base']]
                )
                fila_consolidador     = df_total.loc[idx_consolidador]
                col_dest_consol       = factores_previos[idx_consolidador]['col_base']
                multiplo_consolidador = factores_previos[idx_consolidador]['multiplo']

                detalle_traslados_hacia = []

                for idx_nc in idx_no_cumplen:
                    if idx_nc == idx_consolidador:
                        continue

                    fila_nc    = df_total.loc[idx_nc]
                    col_base   = factores_previos[idx_nc]['col_base']
                    valor_base = factores_previos[idx_nc]['valor_base']
                    multiplo   = factores_previos[idx_nc]['multiplo']

                    if multiplo and multiplo > 0 and valor_base and valor_base > 0:
                        es_exacto = (valor_base % multiplo) == 0
                        if es_exacto:
                            pedido_nc      = int(valor_base)
                            cantidad_extra = 0
                        else:
                            pedido_nc      = math.floor(valor_base / multiplo) * multiplo
                            cantidad_extra = valor_base - pedido_nc
                    else:
                        es_exacto      = None
                        pedido_nc      = 0
                        cantidad_extra = valor_base if valor_base else 0

                    if pedido_nc > 0:
                        df_total.at[idx_nc, col_base] = pedido_nc
                    else:
                        df_total.at[idx_nc, col_base] = 0

                    if cantidad_extra > 0:
                        df_total.at[idx_consolidador, col_dest_consol] = (
                            df_total.at[idx_consolidador, col_dest_consol] + cantidad_extra
                        )

                    detalle_traslados_hacia.append({
                        'sede':     fila_nc['sede'],
                        'bod':      fila_nc['bod'],
                        'cantidad': pedido_nc,
                        'cantidad_extra': cantidad_extra,
                    })

                    traslados_por_factor.append({
                        'sku':                  sku_val,
                        'sku_nom':              sku_nom_val,
                        'marca_nom':            fila_nc['marca_nom'],
                        'col_base':             col_base,
                        'sede_sin_pedido':      fila_nc['sede'],
                        'bod_sin_pedido':       fila_nc['bod'],
                        'sede_con_pedido':      fila_consolidador['sede'],
                        'bod_con_pedido':       fila_consolidador['bod'],
                        'pedido_nc':            pedido_nc,
                        'cantidad_extra':       cantidad_extra,
                        'es_exacto':            es_exacto,
                        'factor':               factores_previos[idx_nc]['factor'],
                        'multiplo':             multiplo,
                        'caso':                 'consolidacion_total',
                        'traslado_hacia_sedes': detalle_traslado_sedes,
                    })

                # ── NUEVO ─────────────────────────────────────────────────────────
                # Como NINGUNA sede del grupo cumplió el factor individualmente
                # (ni siquiera la consolidadora), no podemos dejar que la Fase 1
                # decida si aproxima o no: se fuerza el redondeo al múltiplo de la
                # consolidadora con el valor YA sumado, para garantizar que ella
                # sea quien haga el pedido. Esto también cubre el caso de un solo
                # sede en el grupo (antes no hacía nada).
                valor_consolidado = df_total.at[idx_consolidador, col_dest_consol]
                if multiplo_consolidador and multiplo_consolidador > 0 and valor_consolidado > 0:
                    valor_aproximado_consolidador = (
                        math.ceil(valor_consolidado / multiplo_consolidador) * multiplo_consolidador
                    )
                    factor_consolidador = (
                        valor_consolidado / valor_aproximado_consolidador
                        if valor_aproximado_consolidador else 0.0
                    )
                    df_total.at[idx_consolidador, col_dest_consol] = valor_aproximado_consolidador
                else:
                    factor_consolidador = factores_previos[idx_consolidador]['factor']
                # ── FIN NUEVO ─────────────────────────────────────────────────────

                if detalle_traslados_hacia:
                    traslados_texto = ', '.join(
                        f"De {fila_consolidador['sede']} trasladar {int(d['cantidad_extra'])} a {d['sede']}"
                        for d in detalle_traslados_hacia if d['cantidad_extra'] > 0
                    )
                    total_a_trasladar = sum(
                        d['cantidad_extra'] for d in detalle_traslados_hacia if d['cantidad_extra'] > 0
                    )
                else:
                    # Grupo de una sola sede: no hay a quién trasladarle, pero de
                    # todas formas se fuerza y reporta el pedido consolidado.
                    traslados_texto   = ''
                    total_a_trasladar = 0

                traslados_por_factor.append({
                    'sku':                  sku_val,
                    'sku_nom':              sku_nom_val,
                    'marca_nom':            fila_consolidador['marca_nom'],
                    'col_base':             col_dest_consol,
                    'sede_sin_pedido':      '— CONSOLIDADORA —',
                    'bod_sin_pedido':       fila_consolidador['bod'],
                    'sede_con_pedido':      fila_consolidador['sede'],
                    'bod_con_pedido':       fila_consolidador['bod'],
                    'pedido_nc':            df_total.at[idx_consolidador, col_dest_consol],
                    'cantidad_extra':       total_a_trasladar,
                    'es_exacto':            None,
                    'factor':               round(factor_consolidador, 4) if factor_consolidador is not None else None,
                    'multiplo':             multiplo_consolidador,
                    'caso':                 'consolidacion_resumen',
                    'traslado_hacia_sedes': traslados_texto,    
                })

                continue
            # ══════════════════════════════════════════════════════════════════════
            # CASO NORMAL: hay sedes que cumplen y sedes que no cumplen
            # ══════════════════════════════════════════════════════════════════════

            # Acumulador para construir la fila resumen del destino al final del grupo
            cantidades_absorbidas_por_destino: dict = {}  # idx_destino → lista de dicts

            for idx_nc in idx_no_cumplen:
                fila_nc    = df_total.loc[idx_nc]
                col_base   = factores_previos[idx_nc]['col_base']
                valor_base = factores_previos[idx_nc]['valor_base']
                multiplo   = factores_previos[idx_nc]['multiplo']

                if multiplo and multiplo > 0 and valor_base and valor_base > 0:
                    es_exacto = (valor_base % multiplo) == 0
                    if es_exacto:
                        pedido_nc      = int(valor_base)
                        cantidad_extra = 0
                    else:
                        pedido_nc      = math.floor(valor_base / multiplo) * multiplo
                        cantidad_extra = valor_base - pedido_nc
                else:
                    es_exacto      = None
                    pedido_nc      = 0
                    cantidad_extra = valor_base if valor_base else 0

                if pedido_nc > 0:
                    df_total.at[idx_nc, col_base] = pedido_nc
                else:
                    df_total.at[idx_nc, col_base] = 0

                idx_destino = max(
                    idx_cumplen,
                    key=lambda i: df_total.at[i, factores_previos[i]['col_base']]
                )
                fila_dest = df_total.loc[idx_destino]
                col_dest  = factores_previos[idx_destino]['col_base']

                if cantidad_extra > 0:
                    df_total.at[idx_destino, col_dest] = (
                        df_total.at[idx_destino, col_dest] + cantidad_extra
                    )

                # Acumular para la fila resumen del destino
                if idx_destino not in cantidades_absorbidas_por_destino:
                    cantidades_absorbidas_por_destino[idx_destino] = []
                cantidades_absorbidas_por_destino[idx_destino].append({
                    'sede':          fila_nc['sede'],
                    'bod':           fila_nc['bod'],
                    'cantidad':      pedido_nc,
                    'cantidad_extra': cantidad_extra,
                    'col_dest':      col_dest,
                })

                traslados_por_factor.append({
                    'sku':                  sku_val,
                    'sku_nom':              sku_nom_val,
                    'marca_nom':            fila_nc['marca_nom'],
                    'col_base':             col_base,
                    'sede_sin_pedido':      fila_nc['sede'],
                    'bod_sin_pedido':       fila_nc['bod'],
                    'sede_con_pedido':      fila_dest['sede'] if cantidad_extra > 0 else '-',
                    'bod_con_pedido':       fila_dest['bod']  if cantidad_extra > 0 else '-',
                    'pedido_nc':            pedido_nc,
                    'cantidad_extra':       cantidad_extra,
                    'es_exacto':            es_exacto if (multiplo and multiplo > 0) else None,
                    'factor':               factores_previos[idx_nc]['factor'],
                    'multiplo':             multiplo,
                    'caso':                 'normal',
                    'traslado_hacia_sedes': detalle_traslado_sedes,
                })

            # ── NUEVO: fila resumen para cada sede destino que absorbió cantidades ──
            for idx_destino, absorciones in cantidades_absorbidas_por_destino.items():
                fila_dest   = df_total.loc[idx_destino]
                col_dest    = absorciones[0]['col_dest']
                total_extra = sum(
                    a['cantidad_extra'] for a in absorciones if a['cantidad_extra'] > 0
                )

                # ── FORZAR aproximación al múltiplo AL FINAL ────────────────────────
                # idx_destino ya absorbió las cantidades de las sedes que no
                # cumplían el factor: es la sede que colocará el pedido consolidado,
                # así que su valor debe quedar SIEMPRE redondeado al múltiplo de
                # compra, sin importar si el factor resultante (53/96 = 0.55, por
                # ejemplo) supera o no el FACTOR_UMBRAL. Ese umbral solo decide si
                # UNA sede pide sola; aquí la decisión de pedir ya está tomada.
                multiplo_destino = factores_previos[idx_destino]['multiplo']
                valor_consolidado_destino = df_total.at[idx_destino, col_dest]
                if multiplo_destino and multiplo_destino > 0 and valor_consolidado_destino > 0:
                    valor_aproximado_destino = (
                        math.ceil(valor_consolidado_destino / multiplo_destino) * multiplo_destino
                    )
                    factor_destino = (
                        valor_consolidado_destino / valor_aproximado_destino
                        if valor_aproximado_destino else 0.0
                    )
                    df_total.at[idx_destino, col_dest] = valor_aproximado_destino
                else:
                    factor_destino = factores_previos[idx_destino]['factor']
                # ── FIN FORZAR ───────────────────────────────────────────────────────

                traslados_texto = ', '.join(
                    f"De {fila_dest['sede']} trasladar {int(a['cantidad_extra'])} a {a['sede']}"
                    for a in absorciones
                    if a['cantidad_extra'] > 0
                )

                traslados_por_factor.append({
                    'sku':                  sku_val,
                    'sku_nom':              sku_nom_val,
                    'marca_nom':            fila_dest['marca_nom'],
                    'col_base':             col_dest,
                    'sede_sin_pedido':      '— CONSOLIDADORA —',
                    'bod_sin_pedido':       fila_dest['bod'],
                    'sede_con_pedido':      fila_dest['sede'],
                    'bod_con_pedido':       fila_dest['bod'],
                    'pedido_nc':            df_total.at[idx_destino, col_dest],
                    'cantidad_extra':       total_extra,
                    'es_exacto':            None,
                    'factor':               round(factor_destino, 4) if factor_destino is not None else None,
                    'multiplo':             multiplo_destino,
                    'caso':                 'consolidacion_resumen',
                    'traslado_hacia_sedes': traslados_texto,
                })
        df_traslados_factor = pd.DataFrame(traslados_por_factor)

        if not df_traslados_factor.empty:
            print(f"\n✓ Redistribución por factor: {len(df_traslados_factor)} ítems "
                  f"cuyo factor no cumplió el umbral fueron absorbidos por otras sedes.")

        # ═══════════════════════════════════════════════════════════════════════════════
        # FASE 1: Aplicar la aproximación fila a fila (ahora con valores ya sumados)
        # ═══════════════════════════════════════════════════════════════════════════════

        resultado_multiplo = df_total.apply(aproximar_stock_a_multiplo, axis=1)

        # ── Escribir cada valor en la columna que le corresponde ─────────────────────
        for idx, res in resultado_multiplo.iterrows():
            if res['aproximado']:
                df_total.at[idx, res['col_destino']] = res['valor_aproximado']

        # ── Reporte de aproximación a múltiplos ──────────────────────────────────────
        mask_ss   = df_total['stock_seguridad'] != stock_antes_multiplo
        mask_cant = df_total['cantidad']        != cantidad_antes_multiplo
        mask_cx3  = df_total['cantidadx3']      != cantidadx3_antes_multiplo
        mask_ajustados = mask_ss | mask_cant | mask_cx3
        ajustados      = mask_ajustados.sum()

        if ajustados > 0:
            print(f"\n✓ Aproximación a múltiplos: {ajustados} ítems ajustados.")

            df_ajustados = df_total[mask_ajustados].copy()
            df_ajustados['col_base_usada'] = df_ajustados.apply(
                lambda row: obtener_col_base(str(row['marca_nom']), str(row['sku'])), axis=1
            )
            _valores_antes = {
                'stock_seguridad': stock_antes_multiplo,
                'cantidad':        cantidad_antes_multiplo,
                'cantidadx3':      cantidadx3_antes_multiplo,
            }
            df_ajustados['stock_antes'] = df_ajustados.apply(
                lambda row: _valores_antes.get(
                    row['col_base_usada'], stock_antes_multiplo
                )[row.name],
                axis=1
            )
            df_ajustados['multiplo_aplicado'] = df_ajustados.apply(
                lambda row: obtener_multiplo(str(row['marca_nom']), str(row['sku'])), axis=1
            )
            df_ajustados['factor_aproximacion'] = resultado_multiplo.loc[mask_ajustados, 'factor']

            # GENERAR REPORTE EXCEL DE AJUSTES POR MÚLTIPLOS--------------------------------------------
            # Pronosticos.generar_reporte_excel_multiplos(df_ajustados, "reporte_multiplos.xlsx")
        else:
            print("\n✓ Aproximación a múltiplos: ningún ítem requirió ajuste.")

        # ── Reporte TXT detallado ─────────────────────────────────────────────────────
        # Pronosticos.generar_reporte_txt_multiplos(
        #     df_total=df_total,
        #     resultado_multiplo=resultado_multiplo,
        #     stock_antes_multiplo=stock_antes_multiplo,
        #     cantidadx3_antes_multiplo=cantidadx3_antes_multiplo,
        #     obtener_multiplo=obtener_multiplo,
        #     obtener_col_base=obtener_col_base,
        #     filepath="reporte_multiplos_detallado.txt"
        # )

        # ═══════════════════════════════════════════════════════════════════════════════
        # FASE 2: Generar reporte de anotaciones de traslado por factor
        # ═══════════════════════════════════════════════════════════════════════════════

        # REPORTE DE TRASLADOS POR FACTOR (si hubo redistribuciones)---------------------------------
        # if not df_traslados_factor.empty:
        #     Pronosticos.generar_reporte_excel_traslados_factor(
        #         df_traslados_factor, "reporte_traslados_factor.xlsx"
        #     )
        # ==========================================
        # FIN APROXIMACIÓN AL MÚLTIPLO
        # ==========================================
        
        # Eliminar productos cuyo stock de seguridad sea menor o igual a cero filtrando primero por marca_nom----------------
        # proveedores_filtrar = ['FAB. Y MERCADEO','HERRADURA LA MONTANA']
        # proveedores_ceros = ['ALL VET', 'BIOS','FAB. Y MERCADEO', 'FERCON', 'FERRAGRO', 'HERRADURA LA MONTANA', 'INSMEVET', 'LHAURA', 'QUIMPAC', 'RENTASAL', 'VITALES']
        # # Filtrar según proveedor
        # df_filtrado = df_total[
        #     ~(  # El ~ niega la condición
        #         (df_total['marca_nom'].isin(proveedores_ceros)) & 
        #         (df_total['stock_seguridad'] <= 0)
        #     )
        # ].reset_index(drop=True)

        # # Reemplazar df_total con el filtrado
        # df_total = df_filtrado
        # FIN ELIMINACIÓN DE PRODUCTOS CON STOCK DE SEGURIDAD <= 0 PARA PROVEEDORES ESPECÍFICOS----------------------------
                
        bodega = df_total['bod'].tolist()
        item = df_total['sku'].tolist()
        codigo = df_total['sku'].tolist()
        producto = df_total['sku_nom'].tolist()
        unimed = df_total['umd'].tolist()
        proveedor = df_total['marca_nom'].tolist()
        sede = df_total['sede'].tolist()
        cantidad = df_total['cantidad'].tolist()
        stock_seguridad = df_total['stock_seguridad'].tolist()
        cantidadx3 = df_total['cantidadx3'].tolist()
        precio = df_total['precio'].tolist()
        # Base para la cantidad a N meses (se calcula en la web según los meses digitados)
        pronostico_mes = df_total['MEJOR_PRONOSTICO'].fillna(0).tolist()
        inventario_actual = df_total['inventario'].fillna(0).tolist()
        metodo_pronostico = df_total['METODO_PRONOSTICO'].where(df_total['METODO_PRONOSTICO'].notna(), None).tolist()
        def obtener_detalle_traslado(sku_val, sede_val):
            if df_traslados_factor.empty:
                return None
            # Solo tomar filas de tipo consolidacion_resumen donde esta sede es la consolidadora
            mask = (
                (df_traslados_factor['sku'] == sku_val) &
                (df_traslados_factor['sede_con_pedido'] == sede_val) &
                (df_traslados_factor['caso'] == 'consolidacion_resumen') &
                (df_traslados_factor['traslado_hacia_sedes'].notna()) &
                (df_traslados_factor['traslado_hacia_sedes'] != '')
            )
            filas = df_traslados_factor[mask]
            if filas.empty:
                return None
            valor = filas['traslado_hacia_sedes'].iloc[0]
            return str(valor)[:255] if valor else None
        detalle = [
            obtener_detalle_traslado(str(df_total['sku'].iloc[i]), str(df_total['sede'].iloc[i]))
            for i in range(len(df_total))
        ]

        # categ3_nom por SKU, tomado de la tabla de ventas (un valor por SKU).
        # Se ignoran nulos y vacíos; si un SKU tuviera varios, se toma uno solo (Max).
        categ3_por_sku = {
            str(row['sku']).strip(): row['categ3_nom']
            for row in (
                Venta.objects
                .exclude(categ3_nom__isnull=True)
                .exclude(categ3_nom='')
                .values('sku')
                .annotate(categ3_nom=Max('categ3_nom'))
                .order_by()
            )
        }
        categ3_nom = [
            categ3_por_sku.get(str(sku_val).strip())
            for sku_val in df_total['sku'].tolist()
        ]
        # obtener el index del DataFrame df_demanda
        # id = list(df_total.index + 1)
        fecha_actual = date.today()
        fecha_formateada = fecha_actual.strftime("%Y/%m/%d")
        
        df_pronosticos = pd.DataFrame(
            {   
                "bodega": bodega, #1
                "item": item, #2
                "codigo": codigo, #3
                "producto": producto, #4
                "unimed": unimed, #5
                "lotepro": ".", #6
                "proveedor": proveedor, #7
                "sede": sede, #8
                "cantidad": cantidad, #9
                "stock": stock_seguridad, #10
                "cantidadx3": cantidadx3, #11
                "precio": precio, #12
                "fecha": fecha_formateada, #13
                "detalle": detalle,
                "categ3_nom": categ3_nom,
                "pronostico_mes": pronostico_mes,
                "inventario": inventario_actual,
                "metodo_pronostico": metodo_pronostico,
            }
        )
        
        Pronosticos.volcar_dataframe(df_pronosticos, PronosticoFinal)
        print("Pronósticos guardados correctamente.")
        # df_pronostico_p3.to_excel("pronostico_p3.xlsx", index=False)
        # df_pronostico_p4.to_excel("pronostico_p4.xlsx", index=False)
        # df_pronostico_p5.to_excel("pronostico_p5.xlsx", index=False)
        # df_pronostico_ses.to_excel("pronostico_ses.xlsx", index=False)
        # df_pronostico_sed.to_excel("pronostico_sed.xlsx", index=False)
        # df_total.to_excel("total.xlsx", index=False)
        
        return (
            df_demanda,
            df_pronosticos,
        )