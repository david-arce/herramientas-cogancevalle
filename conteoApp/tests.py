"""
Pruebas de conteo: los datos del producto viven en la tarea.

    python manage.py test conteoApp
"""
import datetime
import io
from importlib import import_module
from unittest import mock

import pandas as pd
from django.contrib.auth.models import Permission, User
from django.core.management import CommandError, call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import views
from .models import Inventario, Tarea, UserCity

copia = import_module('conteoApp.migrations.0010_copiar_datos_producto')
CORTE = timezone.make_aware(datetime.datetime(2026, 8, 10, 6))
ESTATICOS = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}


def crear_columna_corte():
    """inventario no la gestiona Django: en la base de pruebas le falta fecha_corte."""
    with connection.cursor() as c:
        columnas = {x.name for x in connection.introspection.get_table_description(c, 'inventario')}
        if 'fecha_corte' not in columnas:
            c.execute('ALTER TABLE inventario ADD COLUMN fecha_corte timestamp with time zone NULL')


def producto(**extra):
    datos = dict(cta='1435', marca='M1', marca_nom='MARCA UNO', sku='100', sku_nom='PRODUCTO CIEN',
                 lpt='20270101', bod='0101', bod_nom='ALMACEN TULUA', fecha_corte=CORTE,
                 inv_saldo=8, inv_trsto=0, vlr_unit='1500.50', vlr_total='12004')
    return Inventario.objects.create(**{**datos, **extra})


@override_settings(STORAGES=ESTATICOS)
class TareaConDatosProductoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_columna_corte()
        cls.admin = User.objects.create_user('PROJAS', password='x')
        UserCity.objects.create(user=cls.admin, ciudad='Tulua')
        cls.contador = User.objects.create_user('contador', password='x')
        cls.contador.user_permissions.add(Permission.objects.get(codename='view_tarea'))
        UserCity.objects.create(user=cls.contador, ciudad='Tulua')

    def setUp(self):
        for nombre, valor in (('get_fecha_asignar', '20260809'), ('_skus_vendidos', ['100', '200'])):
            p = mock.patch.object(views, nombre, return_value=valor)
            p.start()
            self.addCleanup(p.stop)

    def asignar(self):
        self.client.force_login(self.admin)
        return self.client.post(reverse('api_conteo_asignar_accion'), {'accion': 'asignar', 'usuarios': [self.contador.id]})

    def test_asignar_copia_todos_los_datos(self):
        p = producto()
        self.asignar()
        t = Tarea.objects.get()
        p.refresh_from_db()
        for campo in Tarea.CAMPOS_PRODUCTO:
            self.assertEqual(getattr(t, campo), getattr(p, campo), campo)
        self.assertEqual(t.inventario, 8)

    def test_asignar_no_consulta_fila_por_fila(self):
        def consultas():
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as c:
                self.asignar()
            return len(c)
        producto()
        una = consultas()
        Tarea.objects.all().delete()
        for i in range(20):
            producto(lpt=f'2028{i:04}')
        self.assertLessEqual(consultas(), una)  # la primera además crea la sesión
        self.assertEqual(Tarea.objects.count(), 21)

    def test_asignar_dos_veces_no_duplica(self):
        producto()
        self.asignar()
        self.asignar()
        self.assertEqual(Tarea.objects.count(), 1)

    def test_recargar_inventario_no_duplica(self):
        producto()
        self.asignar()
        Inventario.objects.all().delete()
        producto(inv_saldo=6)                        # misma mercancía, otro id
        producto(lpt='20290101')                     # lote nuevo: sí se asigna
        self.asignar()
        self.assertEqual(sorted(Tarea.objects.values_list('lpt', flat=True)), ['20270101', '20290101'])

    def test_filas_repetidas_del_corte_se_asignan_todas_una_vez(self):
        producto()
        producto()
        self.asignar()
        self.assertEqual(Tarea.objects.count(), 2)
        self.asignar()
        self.assertEqual(Tarea.objects.count(), 2)

    def test_pantallas_y_excel_sin_inventario(self):
        producto()
        self.asignar()
        Inventario.objects.all().delete()
        url = reverse('api_conteo_asignar') + f'?filter_all_users=1&fecha_asignacion={datetime.date.today()}&tipo_bodega=0101'
        tarea = self.client.get(url).json()['tareas'][0]
        self.assertEqual((tarea['marca_nom'], tarea['sku_nom'], tarea['lpt'], tarea['vlr_unit']),
                         ('MARCA UNO', 'PRODUCTO CIEN', '20270101', '1500,50'))
        r = self.client.post(reverse('api_conteo_exportar'), {'solo_diferencias': '0', 'tipo_bodega': '0101'})
        df = pd.read_excel(io.BytesIO(r.content), dtype={'Item': str})
        self.assertEqual(list(df.columns), list(views.COLUMNAS_EXPORTACION.values()))
        self.assertEqual((df['Item'][0], df['Marca'][0], df['Valor Unitario'][0]), ('100', 'MARCA UNO', 1500.5))

        self.client.force_login(self.contador)
        tareas = self.client.get(reverse('api_conteo_tareas')).json()['tareas']
        self.assertEqual([t['sku_nom'] for t in tareas], ['PRODUCTO CIEN'])

    def test_conteo_calcula_diferencia_y_cierra(self):
        producto()
        producto(sku='200', sku_nom='PRODUCTO DOSCIENTOS', inv_saldo=5)
        self.asignar()
        a, b = Tarea.objects.get(sku='100'), Tarea.objects.get(sku='200')
        self.client.force_login(self.contador)
        r = self.client.post(reverse('api_conteo_tareas'), {
            'update_tarea': '1', f'conteo_{a.id}': '8', f'conteo_{b.id}': '3',
        })
        self.assertEqual(r.json()['status'], 'ok')
        # Quedan solo las filas con diferencia (la de 100 cuadró)
        self.assertEqual([t['sku_nom'] for t in r.json()['tareas']], ['PRODUCTO DOSCIENTOS'])
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual((a.diferencia, a.consolidado, a.activo), (0, 0, False))
        self.assertEqual((b.diferencia, b.consolidado, b.activo), (-2, -3001.0, True))

    def test_comando_sin_llave_no_hace_nada(self):
        salida = io.StringIO()
        call_command('copiar_producto_tareas', stdout=salida)
        self.assertIn('ya se quitó', salida.getvalue())

    def test_tarea_huerfana_se_muestra_vacia(self):
        Tarea.objects.create(usuario=self.contador, observacion='', inventario=1, conteo=1)
        self.client.force_login(self.contador)
        tarea = self.client.get(reverse('api_conteo_tareas')).json()['tareas'][0]
        # Sin datos de producto: la pantalla muestra las 4 celdas vacías
        self.assertEqual([tarea[c] for c in ('marca_nom', 'sku', 'sku_nom', 'lpt')], [None] * 4)


@override_settings(STORAGES=ESTATICOS)
class DepuracionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_columna_corte()
        cls.admin = User.objects.create_user('admin', password='x')
        cls.viejo = producto(fecha_corte=CORTE - datetime.timedelta(days=30))
        cls.vigente = producto()
        cls.otra_bodega = producto(bod='0201', fecha_corte=CORTE - datetime.timedelta(days=60))
        cls.tarea = Tarea.objects.create(usuario=cls.admin, **Tarea.datos_producto(cls.viejo))
        Tarea.objects.update(fecha_asignacion='2025-05-01')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_depurar_inventario_conserva_tareas_y_corte_reciente(self):
        url = reverse('api_conteo_depurar_inventario')
        r = self.client.get(url, {'revisar': '1', 'todos': '1'})
        self.assertEqual(r.json()['plan']['filas'], 1)
        self.client.post(url, {'todos': '1', 'confirmacion': 'ELIMINAR'})
        self.assertEqual(set(Inventario.objects.values_list('id', flat=True)), {self.vigente.id, self.otra_bodega.id})
        self.assertEqual(Tarea.objects.get().sku, '100')

    def test_detalle_de_un_corte(self):
        r = self.client.get(reverse('api_conteo_depurar_inventario'), {'ver': f'0101|{CORTE.isoformat()}'})
        self.assertEqual([f['sku_nom'] for f in r.json()['detalle']['filas']], ['PRODUCTO CIEN'])

    def test_depurar_conteos_borra_tareas_y_no_inventario(self):
        url = reverse('api_conteo_depurar_conteos')
        r = self.client.get(url, {'revisar': '1', 'meses': '2025-05'})
        self.assertEqual(r.json()['plan']['tareas'], 1)
        self.client.post(url, {'meses': '2025-05'})          # sin confirmar no borra
        self.assertEqual(Tarea.objects.count(), 1)
        self.client.post(url, {'meses': '2025-05', 'confirmacion': 'ELIMINAR'})
        self.assertEqual((Tarea.objects.count(), Inventario.objects.count()), (0, 3))


class MigracionTests(TransactionTestCase):
    ULTIMA = [('conteoApp', '0011_quitar_producto_tarea')]

    def migrar(self, nombre):
        MigrationExecutor(connection).migrate([('conteoApp', nombre)] if nombre else self.ULTIMA)

    def setUp(self):
        crear_columna_corte()
        self.usuario = User.objects.create_user('historico')
        self.p = producto()
        self.addCleanup(self.dejar_al_dia)

    def dejar_al_dia(self):
        with connection.cursor() as c:
            c.execute('DELETE FROM tarea')
        self.migrar(None)

    def insertar(self, producto_id):
        with connection.cursor() as c:
            c.execute("INSERT INTO tarea (usuario_id, producto_id, fecha_asignacion, activo, verificado, tipo_bodega)"
                      " VALUES (%s, %s, '2025-05-01', TRUE, FALSE, '0101')", [self.usuario.id, producto_id])

    def quitar_fk(self):
        """Como en la base real, donde tarea.producto_id no tiene llave foránea."""
        with connection.cursor() as c:
            for n, d in connection.introspection.get_constraints(c, 'tarea').items():
                if d['foreign_key'] and d['columns'] == ['producto_id']:
                    c.execute(f'ALTER TABLE tarea DROP CONSTRAINT "{n}"')

    def test_copia_el_historico_desde_0008(self):
        self.migrar('0008_tarea_indices')
        self.insertar(self.p.id)
        self.migrar(None)
        t = Tarea.objects.get()
        self.assertEqual((t.sku, t.marca_nom, t.bod, t.fecha_corte, t.inventario), ('100', 'MARCA UNO', '0101', CORTE, 8))
        self.assertEqual(t.fecha_asignacion, datetime.date(2025, 5, 1))

    def test_0011_copia_lo_creado_por_la_version_anterior(self):
        self.migrar('0010_copiar_datos_producto')
        self.quitar_fk()
        self.insertar(self.p.id)
        self.migrar(None)
        self.assertEqual(Tarea.objects.get().sku, '100')

    def test_0011_se_detiene_con_huerfanas(self):
        self.migrar('0010_copiar_datos_producto')
        self.quitar_fk()
        self.insertar(999999)
        salida = io.StringIO()
        call_command('copiar_producto_tareas', stdout=salida)
        self.assertIn('ya no existe): 1.', salida.getvalue())
        with self.assertRaises(RuntimeError):
            self.migrar(None)
        with connection.cursor() as c:
            c.execute('SELECT producto_id FROM tarea')
            self.assertEqual(c.fetchall(), [(999999,)])      # no se perdió nada
        with mock.patch.dict('os.environ', PERMITIR_TAREAS_HUERFANAS='1'):
            self.migrar(None)
        self.assertEqual(Tarea.objects.count(), 1)

    def test_comando_copia_y_no_pisa(self):
        self.migrar('0010_copiar_datos_producto')
        self.insertar(self.p.id)
        salida = io.StringIO()
        call_command('copiar_producto_tareas', stdout=salida)
        self.assertIn('Tareas copiadas: 1. Sin copiar: 0.', salida.getvalue())
        Inventario.objects.update(sku_nom='OTRO NOMBRE')
        call_command('copiar_producto_tareas', stdout=io.StringIO())
        self.assertEqual(Tarea.objects.get().sku_nom, 'PRODUCTO CIEN')

    def test_comando_falla_si_queda_algo_copiable(self):
        self.migrar('0010_copiar_datos_producto')
        self.insertar(self.p.id)
        with mock.patch.object(copia, 'copiar', return_value=(0, 1)), self.assertRaises(CommandError):
            call_command('copiar_producto_tareas', stdout=io.StringIO())
