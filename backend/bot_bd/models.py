from django.db import models

class Venta(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    dd = models.IntegerField()
    fecha = models.CharField(max_length=50, null=True, blank=True)
    hora = models.CharField(max_length=20, null=True, blank=True)
    clase = models.CharField(max_length=50, null=True, blank=True)
    tipo = models.CharField(max_length=10, null=True, blank=True)
    numero = models.IntegerField(null=True, blank=True)
    ven_cob = models.CharField(max_length=50, null=True, blank=True)
    ven_cc = models.CharField(max_length=50, null=True, blank=True)
    ven_nom = models.CharField(max_length=255, null=True, blank=True)
    ccnit = models.CharField(max_length=50, null=True, blank=True)
    cliente_nom = models.CharField(max_length=255, null=True, blank=True)
    telef = models.CharField(max_length=50, null=True, blank=True)
    ciudad = models.CharField(max_length=50, null=True, blank=True)
    direccion = models.TextField(null=True, blank=True)
    cliente_grp = models.CharField(max_length=50, null=True, blank=True)
    cliente_grp_nom = models.CharField(max_length=255, null=True, blank=True)
    ciudad_nom = models.CharField(max_length=255, null=True, blank=True)
    cliente_creado = models.CharField(max_length=50, null=True, blank=True)
    zona = models.CharField(max_length=50, null=True, blank=True)
    zona_nom = models.CharField(max_length=255, null=True, blank=True)
    bod = models.CharField(max_length=50, null=True, blank=True)
    bod_nom = models.CharField(max_length=255, null=True, blank=True)
    indinv = models.CharField(max_length=10, null=True, blank=True)
    sku = models.CharField(max_length=50, null=True, blank=True)
    umd = models.CharField(max_length=50, null=True, blank=True)
    sku_nom = models.CharField(max_length=255, null=True, blank=True)
    marca = models.CharField(max_length=50, null=True, blank=True)
    marca_nom = models.CharField(max_length=255, null=True, blank=True)
    linea = models.CharField(max_length=50, null=True, blank=True)
    linea_nom = models.CharField(max_length=255, null=True, blank=True)
    categ1 = models.CharField(max_length=50, null=True, blank=True)
    categ1_nom = models.CharField(max_length=255, null=True, blank=True)
    categ2 = models.CharField(max_length=50, null=True, blank=True)
    categ2_nom = models.CharField(max_length=255, null=True, blank=True)
    categ3_nom = models.CharField(max_length=255, null=True, blank=True)
    proveedor = models.CharField(max_length=50, null=True, blank=True)
    proveedor_nom = models.CharField(max_length=255, null=True, blank=True)
    detalle = models.TextField(null=True, blank=True)
    listap = models.TextField(null=True, blank=True)
    metodo_pago = models.CharField(max_length=50, null=True, blank=True)
    iva_porc = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    cantidad = models.IntegerField(null=True, blank=True)
    precio_b = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    precio_d = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    dcto1 = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    descuento = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    subtotal = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    iva = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    venta = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    costo_ult = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    costo_pro = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    costo_vta = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    tpper = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "productos_venta"
        # Usados por conteoApp: última fecha de venta y SKUs vendidos por bodega/fecha.
        indexes = [
            models.Index(fields=["fecha"], name="productos_venta_fecha_idx"),
            models.Index(fields=["bod", "fecha"], name="productos_venta_bod_fecha_idx",
                         include=["sku", "marca_nom"]),
        ]

    def __str__(self):
        return f"venta {self.numero} - {self.sku_nom}"


class Inventario(models.Model):
    cta = models.CharField(max_length=50)
    marca = models.CharField(max_length=50)
    marca_nom = models.CharField(max_length=100)
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    lpt = models.CharField(max_length=20)  
    bod = models.CharField(max_length=10)
    bod_nom = models.CharField(max_length=100)
    fecha_corte = models.DateTimeField(null=True, blank=True)
    inv_saldo = models.IntegerField(null=True, blank=True)
    inv_trsto = models.IntegerField(null=True, blank=True)
    vlr_unit = models.DecimalField(max_digits=20, decimal_places=2)
    vlr_total = models.DecimalField(max_digits=20, decimal_places=2)

    class Meta:
        db_table = "inventario"
        # Usado por conteoApp: corte más reciente y saldo por bodega/SKU.
        indexes = [
            models.Index(fields=["bod", "sku", "fecha_corte"], name="inventario_bod_sku_corte_idx"),
        ]

    def __str__(self):
        return f"{self.sku} - {self.sku_nom}"
    
class LeadTime(models.Model):
    marca_nom = models.CharField(max_length=100)
    tiempo_entrega = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "leadtime"

class PronosticoMoviln3(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)
    bod = models.CharField(max_length=10)
    umd = models.CharField(max_length=10, null=True, blank=True)
    total = models.IntegerField(null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    promedio_movil = models.FloatField(null=True, blank=True)
    error = models.FloatField(null=True, blank=True)
    errorMAPE = models.FloatField(null=True, blank=True)
    errorMAPEPrima = models.FloatField(null=True, blank=True)
    errorECM = models.FloatField(null=True, blank=True)
    MAD = models.FloatField(null=True, blank=True)
    MAPE = models.FloatField(null=True, blank=True)
    MAPE_Prima = models.FloatField(null=True, blank=True)
    ECM = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "pronostico_movil_n3"
        
class PronosticoMoviln4(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)
    bod = models.CharField(max_length=10)
    umd = models.CharField(max_length=10, null=True, blank=True)
    total = models.IntegerField(null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    promedio_movil = models.FloatField(null=True, blank=True)
    error = models.FloatField(null=True, blank=True)
    errorMAPE = models.FloatField(null=True, blank=True)
    errorMAPEPrima = models.FloatField(null=True, blank=True)
    errorECM = models.FloatField(null=True, blank=True)
    MAD = models.FloatField(null=True, blank=True)
    MAPE = models.FloatField(null=True, blank=True)
    MAPE_Prima = models.FloatField(null=True, blank=True)
    ECM = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "pronostico_movil_n4"
    
class PronosticoMoviln5(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)
    bod = models.CharField(max_length=10)
    umd = models.CharField(max_length=10, null=True, blank=True)
    total = models.IntegerField(null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    promedio_movil = models.FloatField(null=True, blank=True)
    error = models.FloatField(null=True, blank=True)
    errorMAPE = models.FloatField(null=True, blank=True)
    errorMAPEPrima = models.FloatField(null=True, blank=True)
    errorECM = models.FloatField(null=True, blank=True)
    MAD = models.FloatField(null=True, blank=True)
    MAPE = models.FloatField(null=True, blank=True)
    MAPE_Prima = models.FloatField(null=True, blank=True)
    ECM = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "pronostico_movil_n5"
    
class PronosticoSes(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)
    bod = models.CharField(max_length=10)
    umd = models.CharField(max_length=10, null=True, blank=True)
    total = models.IntegerField(null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    pronostico_ses = models.FloatField(null=True, blank=True)
    error = models.FloatField(null=True, blank=True)
    errorMAPE = models.FloatField(null=True, blank=True)
    errorMAPEPrima = models.FloatField(null=True, blank=True)
    errorECM = models.FloatField(null=True, blank=True)
    MAD = models.FloatField(null=True, blank=True)
    MAPE = models.FloatField(null=True, blank=True)
    MAPE_Prima = models.FloatField(null=True, blank=True)
    ECM = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "pronostico_ses"
    
class PronosticoSed(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)
    bod = models.CharField(max_length=10)
    umd = models.CharField(max_length=10, null=True, blank=True)
    total = models.IntegerField(null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    pronostico_sed = models.FloatField(null=True, blank=True)
    error = models.FloatField(null=True, blank=True)
    errorMAPE = models.FloatField(null=True, blank=True)
    errorMAPEPrima = models.FloatField(null=True, blank=True)
    errorECM = models.FloatField(null=True, blank=True)
    MAD = models.FloatField(null=True, blank=True)
    MAPE = models.FloatField(null=True, blank=True)
    MAPE_Prima = models.FloatField(null=True, blank=True)
    ECM = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "pronostico_sed"
    
class Demanda(models.Model):
    yyyy = models.IntegerField()
    mm = models.IntegerField()
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)
    bod = models.CharField(max_length=10)
    umd = models.CharField(max_length=10, null=True, blank=True)
    total = models.IntegerField(null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    precio = models.IntegerField()

    class Meta:
        db_table = "demanda"
        
class PronosticoFinal(models.Model):
    bodega = models.CharField(max_length=50, null=True, blank=True)
    item = models.CharField(max_length=50, null=True, blank=True)
    codigo = models.CharField(max_length=50, null=True, blank=True)
    producto = models.CharField(max_length=200, null=True, blank=True)
    unimed = models.CharField(max_length=50, null=True, blank=True)
    lotepro = models.CharField(max_length=10, null=True, blank=True)
    proveedor = models.CharField(max_length=200, null=True, blank=True)
    sede = models.CharField(max_length=50, null=True, blank=True)
    cantidad = models.IntegerField()
    stock = models.IntegerField()
    cantidadx3 = models.IntegerField()
    precio = models.IntegerField()
    fecha = models.CharField(max_length=50, null=True, blank=True)
    detalle = models.CharField(max_length=255, null=True, blank=True)
    categ3_nom = models.CharField(max_length=255, null=True, blank=True)
    # Base para calcular la cantidad a N meses en la web:
    #   cantidad_n = ceil(pronostico_mes * N - inventario)
    pronostico_mes = models.FloatField(null=True, blank=True)  # MEJOR_PRONOSTICO (1 mes)
    inventario = models.FloatField(null=True, blank=True)      # inventario actual de la bodega
    metodo_pronostico = models.CharField(max_length=60, null=True, blank=True)  # método con menor ECM

    class Meta:
        db_table = "pronostico_final"

class TrasladoResumenSede(models.Model):
    """
    Resumen de traslados agrupado por SKU + sede origen + sede destino.
    Equivale a una fila del pivote que mostraba el reporte Excel
    (una hoja por sede origen, una columna por sede destino),
    pero en formato relacional: una fila por combinación origen-destino.
    """
    sku = models.CharField(max_length=50)
    sku_nom = models.CharField(max_length=200)
    marca_nom = models.CharField(max_length=100)   # proveedor
    sede_origen = models.CharField(max_length=50)
    sede_destino = models.CharField(max_length=50)
    cantidad = models.IntegerField()   # total trasladado de origen → destino para ese SKU
    fecha_generacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "traslados_resumen_sede"
        # Evita duplicados si se vuelve a correr con las mismas combinaciones
        unique_together = ("sku", "sede_origen", "sede_destino")

    def __str__(self):
        return f"{self.sku} {self.sede_origen} -> {self.sede_destino}: {self.cantidad}"

class ConfigProveedorSku(models.Model):
    """
    Reemplaza al diccionario PRODUCTOS_CONFIG hardcodeado en Pronosticos.
    Una fila = una regla para (proveedor, sku). sku='*' funciona como comodín.
    """
    COL_BASE_CHOICES = [
        ('stock_seguridad', 'Stock de seguridad'),
        ('cantidad',        'Cantidad'),
        ('cantidadx3', 'Cantidad x3'),
    ]

    proveedor = models.CharField(max_length=100, db_index=True)
    sku = models.CharField(max_length=20, db_index=True)  # puede ser '*'
    habilitado_traslado = models.BooleanField(default=False)
    col_base = models.CharField(max_length=20, choices=COL_BASE_CHOICES, default='stock_seguridad')
    multiplo = models.PositiveIntegerField(null=True, blank=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    dias_inventario = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = 'config_proveedor_sku'
        unique_together = [('proveedor', 'sku')]
        indexes = [
            models.Index(fields=['proveedor', 'sku']),
        ]

    def __str__(self):
        return f"{self.proveedor} - {self.sku}"