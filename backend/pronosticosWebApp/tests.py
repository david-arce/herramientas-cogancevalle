"""
Pruebas del API de pronósticos que usa el front en React: permisos por rol
(superusuario, EVO, usuario con view_demanda, contador, sin permisos, sin sesión).

    python manage.py test pronosticosWebApp
"""
import io

import pandas as pd
from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from .models import ClienteElanco, ConfigProveedorSku, Demanda

ESTATICOS = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def crear_tablas_no_gestionadas(*modelos):
    """demanda y config_proveedor_sku no las crea Django (managed=False)."""
    existentes = connection.introspection.table_names()
    with connection.schema_editor() as editor:
        for modelo in modelos:
            if modelo._meta.db_table not in existentes:
                editor.create_model(modelo)


def excel(filas, columnas=('CCNIT', 'RAZON SOCIAL')):
    buffer = io.BytesIO()
    pd.DataFrame(filas, columns=list(columnas)).to_excel(buffer, index=False)
    return SimpleUploadedFile('clientes.xlsx', buffer.getvalue(), content_type=XLSX)


class Roles:
    @classmethod
    def crear_roles(cls):
        cls.super = User.objects.create_superuser('qa_super', password='x')
        cls.evo = User.objects.create_user('EVO', password='x')
        cls.analista = User.objects.create_user('qa_analista', password='x')
        cls.analista.user_permissions.add(Permission.objects.get(codename='view_demanda'))
        cls.contador = User.objects.create_user('qa_contador', password='x')
        cls.contador.user_permissions.add(Permission.objects.get(codename='view_tarea'))
        cls.sin_permisos = User.objects.create_user('qa_sin_permisos', password='x')

    def como(self, usuario):
        self.client.logout()
        if usuario is not None:
            self.client.force_login(usuario)


@override_settings(STORAGES=ESTATICOS)
class ContextoPronosticosTests(Roles, TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_tablas_no_gestionadas(Demanda)
        cls.crear_roles()
        Demanda.objects.create(yyyy=2026, mm=1, sku='100', sku_nom='PRODUCTO CIEN', marca_nom='MARCA',
                               bod='0101', sede='Tulua', precio=1)

    def setUp(self):
        cache.delete('pron_filtros')

    def contexto(self, usuario):
        self.como(usuario)
        return self.client.get(reverse('api_pronosticos_contexto'))

    def test_superusuario_ve_filtros_y_botones_de_administrador(self):
        datos = self.contexto(self.super).json()
        self.assertEqual(datos['items'], ['100'])
        self.assertEqual(datos['proveedores'], ['MARCA'])
        self.assertEqual(datos['sedes'], ['Tulua'])
        self.assertTrue(datos['puede_clientes_elanco'])
        self.assertTrue(datos['puede_config_proveedores'])

    def test_analista_ve_filtros_sin_botones_de_administrador(self):
        r = self.contexto(self.analista)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['puede_clientes_elanco'])
        self.assertFalse(r.json()['puede_config_proveedores'])

    def test_sin_permiso_view_demanda(self):
        self.assertEqual(self.contexto(self.sin_permisos).status_code, 403)
        self.assertEqual(self.contexto(self.evo).status_code, 403)  # EVO, sin view_demanda

    def test_contador_se_envia_a_sus_tareas(self):
        r = self.contexto(self.contador)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['redirect'], reverse('lista_tareas'))
        # La pantalla también lo redirige (middleware)
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('lista_tareas'),
                             fetch_redirect_response=False)

    def test_sin_sesion(self):
        self.assertEqual(self.contexto(None).status_code, 401)

    def test_pantalla_por_rol(self):
        for usuario, esperado in ((self.super, 200), (self.analista, 200), (self.sin_permisos, 403)):
            self.como(usuario)
            self.assertEqual(self.client.get(reverse('dashboard')).status_code, esperado, usuario)


@override_settings(STORAGES=ESTATICOS)
class EndpointsDatosSinSesionTests(TestCase):
    """Los endpoints de datos que ya existían responden 401 en JSON (antes redirigían)."""

    def test_responden_401(self):
        for nombre in ('lista', 'chart', 'traslados_resumen_json', 'config_proveedor_sku',
                       'api_clientes_elanco', 'api_config_proveedores'):
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 401, nombre)
            self.assertEqual(r.json()['status'], 'error', nombre)
        self.assertEqual(self.client.post(reverse('send_data'), '{}', content_type='application/json').status_code, 401)

    def test_descargas_sin_sesion_van_al_login(self):
        for nombre in ('export_elanco', 'plantilla_clientes_elanco', 'plantilla_config_proveedores',
                       'exportar_config_proveedores'):
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login')), nombre)


@override_settings(STORAGES=ESTATICOS)
class ClientesElancoTests(Roles, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.crear_roles()
        ClienteElanco.objects.create(ccnit='111', razon_social='CLIENTE VIEJO')

    def test_get_por_rol(self):
        for usuario, esperado in ((self.super, 200), (self.evo, 200), (self.analista, 403),
                                  (self.contador, 403), (self.sin_permisos, 403), (None, 401)):
            self.como(usuario)
            r = self.client.get(reverse('api_clientes_elanco'))
            self.assertEqual(r.status_code, esperado, usuario)
        self.como(self.evo)
        datos = self.client.get(reverse('api_clientes_elanco')).json()
        self.assertEqual(datos['total'], 1)
        self.assertEqual(datos['clientes'], [{'ccnit': '111', 'razon_social': 'CLIENTE VIEJO'}])

    def test_pantalla_por_rol(self):
        for usuario, esperado in ((self.super, 200), (self.evo, 200), (self.analista, 403)):
            self.como(usuario)
            self.assertEqual(self.client.get(reverse('clientes_elanco')).status_code, esperado, usuario)

    def test_cargar_excel_reemplaza_la_lista(self):
        self.como(self.evo)
        r = self.client.post(reverse('api_clientes_elanco'),
                             {'archivo': excel([['900.062.314-1', 'UNO'], ['4618974', 'DOS'], ['', 'SIN']])})
        datos = r.json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(datos['total'], 2)
        self.assertEqual(sorted(c['ccnit'] for c in datos['clientes']), ['4618974', '900062314'])
        self.assertEqual(datos['mensajes'][0]['nivel'], 'success')
        self.assertIn('Se cargaron 2 clientes', datos['mensajes'][0]['texto'])
        self.assertFalse(ClienteElanco.objects.filter(ccnit='111').exists())

    def test_cargar_archivo_invalido_no_borra_nada(self):
        self.como(self.super)
        r = self.client.post(reverse('api_clientes_elanco'), {'archivo': excel([['1', 'X']], ('OTRA', 'COSA'))})
        self.assertEqual(r.json()['mensajes'][0]['nivel'], 'error')
        r = self.client.post(reverse('api_clientes_elanco'),
                             {'archivo': SimpleUploadedFile('lista.csv', b'1,2', content_type='text/csv')})
        self.assertIn('.xlsx', r.json()['mensajes'][0]['texto'])
        r = self.client.post(reverse('api_clientes_elanco'), {})
        self.assertEqual(r.json()['mensajes'][0]['texto'], 'Selecciona un archivo de Excel.')
        self.assertEqual(ClienteElanco.objects.count(), 1)

    def test_sin_permiso_no_puede_cargar(self):
        self.como(self.analista)
        r = self.client.post(reverse('api_clientes_elanco'), {'archivo': excel([['1', 'X']])})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(ClienteElanco.objects.count(), 1)

    def test_plantilla_por_rol(self):
        for usuario, esperado in ((self.evo, 200), (self.super, 200), (self.analista, 403)):
            self.como(usuario)
            r = self.client.get(reverse('plantilla_clientes_elanco'))
            self.assertEqual(r.status_code, esperado, usuario)
            if esperado == 200:
                self.assertEqual(r['Content-Type'], XLSX)


@override_settings(STORAGES=ESTATICOS)
class ConfigProveedoresTests(Roles, TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_tablas_no_gestionadas(ConfigProveedorSku)
        cls.crear_roles()
        ConfigProveedorSku.objects.create(proveedor='PROV', sku='*', habilitado_traslado=True,
                                          col_base='cantidad', multiplo=6, dias_inventario=30)

    def test_get_solo_superusuario_y_evo(self):
        for usuario, esperado in ((self.super, 200), (self.evo, 200), (self.analista, 403),
                                  (self.contador, 403), (self.sin_permisos, 403), (None, 401)):
            self.como(usuario)
            self.assertEqual(self.client.get(reverse('api_config_proveedores')).status_code, esperado, usuario)
        self.como(self.super)
        datos = self.client.get(reverse('api_config_proveedores')).json()
        self.assertEqual(datos['total_actual'], 1)
        self.assertEqual(datos['registros'], [{
            'proveedor': 'PROV', 'sku': '*', 'habilitado_traslado': True, 'col_base': 'cantidad',
            'col_base_nombre': 'Cantidad', 'multiplo': 6, 'dias_inventario': 30,
        }])

    def test_pantalla_solo_superusuario_y_evo(self):
        for usuario, esperado in ((self.super, 200), (self.evo, 200), (self.analista, 403)):
            self.como(usuario)
            self.assertEqual(self.client.get(reverse('config_proveedores')).status_code, esperado, usuario)

    def test_pegar_datos(self):
        self.como(self.super)
        texto = 'proveedor\tsku\thabilitado\tcol_base\tmultiplo\tdias\nPROV\t*\tno\tcantidad\t12\t15\nOTRO\t200\tsi\t\t\t\n'
        r = self.client.post(reverse('api_config_proveedores'), {'modo': 'pegar', 'texto_pegado': texto})
        datos = r.json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(datos['total_actual'], 2)
        self.assertEqual(datos['mensajes'][0]['nivel'], 'success')
        prov = ConfigProveedorSku.objects.get(proveedor='PROV', sku='*')
        self.assertFalse(prov.habilitado_traslado)
        self.assertEqual(prov.multiplo, 12)

    def test_pegar_vacio(self):
        self.como(self.super)
        r = self.client.post(reverse('api_config_proveedores'), {'modo': 'pegar', 'texto_pegado': '  '})
        self.assertEqual(r.json()['mensajes'], [{'nivel': 'error', 'texto': 'Debes pegar los datos en el cuadro de texto.'}])

    def test_evo_puede_cargar_y_bajar_la_plantilla(self):
        self.como(self.evo)
        r = self.client.post(reverse('api_config_proveedores'), {'modo': 'pegar', 'texto_pegado': 'X\t1'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ConfigProveedorSku.objects.count(), 2)
        self.assertEqual(self.client.get(reverse('plantilla_config_proveedores')).status_code, 200)

    def test_sin_permiso_no_puede_cargar(self):
        self.como(self.analista)
        r = self.client.post(reverse('api_config_proveedores'), {'modo': 'pegar', 'texto_pegado': 'X\t1'})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(ConfigProveedorSku.objects.count(), 1)

    def test_plantilla_sin_permiso(self):
        self.como(self.analista)
        self.assertEqual(self.client.get(reverse('plantilla_config_proveedores')).status_code, 403)
        self.como(self.super)
        r = self.client.get(reverse('plantilla_config_proveedores'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment', r['Content-Disposition'])

    def desplegable(self, ws, columna):
        """(opciones, última fila) de la lista desplegable de esa columna."""
        validacion = next(v for v in ws.data_validations.dataValidation if str(v.sqref).startswith(columna))
        return validacion.formula1.strip('"').split(','), int(str(validacion.sqref).split(':')[1][1:])

    def test_plantilla_ofrece_todas_las_columnas_base(self):
        self.como(self.super)
        r = self.client.get(reverse('plantilla_config_proveedores'))
        ws = load_workbook(io.BytesIO(b''.join(r.streaming_content))).active
        self.assertEqual(self.desplegable(ws, 'D')[0], [c for c, _ in ConfigProveedorSku.COL_BASE_CHOICES])

    def test_exportar_por_rol(self):
        for usuario, esperado in ((self.super, 200), (self.evo, 200), (self.analista, 403), (self.contador, 403)):
            self.como(usuario)
            self.assertEqual(self.client.get(reverse('exportar_config_proveedores')).status_code, esperado, usuario)

    def test_exportar_todos_y_volver_a_cargar(self):
        ConfigProveedorSku.objects.bulk_create(
            [ConfigProveedorSku(proveedor='MUCHOS', sku=f'{i:04}', col_base='cantidadx3') for i in range(250)]
            + [ConfigProveedorSku(proveedor='=1+1', sku='5', col_base='stock_seguridad')])
        campos = ('proveedor', 'sku', 'habilitado_traslado', 'col_base', 'multiplo', 'dias_inventario')
        antes = sorted(ConfigProveedorSku.objects.values_list(*campos), key=str)
        self.como(self.evo)
        r = self.client.get(reverse('exportar_config_proveedores'))
        self.assertIn('attachment; filename="config_proveedores_', r['Content-Disposition'])

        ws = load_workbook(io.BytesIO(r.content)).active
        filas = list(ws.iter_rows(values_only=True))
        self.assertEqual(filas[0], ('proveedor', 'sku', 'habilitado', 'col_base', 'multiplo', 'dias_inventario'))
        self.assertEqual(len(filas), 1 + 252)                       # todos, no solo los 200 de la pantalla
        self.assertIn(('PROV', '*', 'TRUE', 'cantidad', 6, 30), filas)
        opciones, ultima = self.desplegable(ws, 'D')
        self.assertIn('cantidad', opciones)
        self.assertGreater(ultima, 253)

        r = self.client.post(reverse('api_config_proveedores'), {
            'modo': 'archivo', 'reemplazar_todo': 'on',
            'archivo_excel': SimpleUploadedFile('config.xlsx', r.content, content_type=XLSX)})
        self.assertEqual([m['nivel'] for m in r.json()['mensajes']], ['success'])
        self.assertEqual(sorted(ConfigProveedorSku.objects.values_list(*campos), key=str), antes)
