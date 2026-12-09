"""
Permisos por rol de las pantallas y del API de conteo que usa el front en React.

    python manage.py test conteoApp.tests_api
"""
import datetime
from unittest import mock

from django.contrib.auth.models import Permission, User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import api, views
from .models import Tarea, UserCity
from .tests import ESTATICOS, crear_columna_corte, producto

PANTALLAS = ('asignar_tareas', 'lista_tareas', 'asignar_bodega_usuarios', 'depurar_conteos', 'depurar_inventario')


@override_settings(STORAGES=ESTATICOS)
class PermisosConteoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_columna_corte()
        ver_tarea = Permission.objects.get(codename='view_tarea')
        cls.admin_conteo = User.objects.create_user('PROJAS', password='x')        # USUARIOS_ADMIN
        cls.depurador = User.objects.create_user('admin', password='x')            # puede_depurar
        cls.contador = User.objects.create_user('qa_contador', password='x', first_name='Carla')
        cls.contador.user_permissions.add(ver_tarea)
        cls.super = User.objects.create_superuser('qa_super', password='x')        # no está en USUARIOS_ADMIN
        cls.sin_permisos = User.objects.create_user('qa_sin_permisos', password='x')
        for u in (cls.admin_conteo, cls.depurador, cls.contador, cls.sin_permisos):
            UserCity.objects.create(user=u, ciudad='Tulua')

    def setUp(self):
        for modulo in (views, api):
            p = mock.patch.object(modulo, 'get_fecha_asignar', return_value='20260809')
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(views, '_skus_vendidos', return_value=['100'])
        p.start()
        self.addCleanup(p.stop)

    def como(self, usuario):
        self.client.logout()
        if usuario is not None:
            self.client.force_login(usuario)

    def estado(self, usuario, metodo, nombre, datos=None):
        self.como(usuario)
        return getattr(self.client, metodo)(reverse(nombre), datos or {}).status_code

    # ── Pantallas ───────────────────────────────────────────────────────────
    def test_pantallas_por_rol(self):
        esperado = {
            'admin_conteo': {'asignar_tareas': 200, 'asignar_bodega_usuarios': 200, 'lista_tareas': 403,
                             'depurar_conteos': 403, 'depurar_inventario': 403},
            'depurador': {'asignar_tareas': 200, 'asignar_bodega_usuarios': 200, 'lista_tareas': 403,
                          'depurar_conteos': 200, 'depurar_inventario': 200},
            'contador': {'asignar_tareas': 403, 'asignar_bodega_usuarios': 403, 'lista_tareas': 200,
                         'depurar_conteos': 403, 'depurar_inventario': 403},
            # El superusuario tiene todos los permisos de Django, pero no está en USUARIOS_ADMIN
            'super': {'asignar_tareas': 403, 'asignar_bodega_usuarios': 403, 'lista_tareas': 200,
                      'depurar_conteos': 403, 'depurar_inventario': 403},
            'sin_permisos': dict.fromkeys(PANTALLAS, 403),
        }
        for rol, pantallas in esperado.items():
            for nombre, codigo in pantallas.items():
                self.assertEqual(self.estado(getattr(self, rol), 'get', nombre), codigo, f'{rol} {nombre}')

    def test_pantallas_sin_sesion_van_al_login(self):
        for nombre in PANTALLAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login')), nombre)

    # ── API de administración ─────────────────────────────────────────────
    def test_api_de_administracion_por_rol(self):
        llamadas = (
            ('get', 'api_conteo_asignar', None),
            ('get', 'api_conteo_bodega_usuarios', None),
            ('post', 'api_conteo_asignar_accion', {'accion': 'eliminar'}),
            ('post', 'api_conteo_exportar', {'solo_diferencias': '0', 'tipo_bodega': '0101'}),
            ('post', 'api_conteo_bodega_usuarios', {'destino': '0105', 'usuarios': [1]}),
        )
        for metodo, nombre, datos in llamadas:
            for usuario in (self.contador, self.super, self.sin_permisos):
                self.assertEqual(self.estado(usuario, metodo, nombre, datos), 403, f'{usuario} {nombre}')
            self.assertEqual(self.estado(None, metodo, nombre, datos), 401, nombre)

    def test_admin_ve_el_panel_de_su_sede(self):
        self.como(self.admin_conteo)
        datos = self.client.get(reverse('api_conteo_asignar')).json()
        self.assertEqual(datos['ciudad'], 'Tulua')
        self.assertEqual(datos['fecha_asignar'], '2026-08-09')
        self.assertIsNone(datos['tareas'])  # sin consulta todavía
        self.assertIn('Carla', [u['nombre'] for u in datos['usuarios']])
        self.assertNotIn('admin', [u['nombre'] for u in datos['usuarios']])

    def test_admin_mueve_usuarios_de_bodega(self):
        self.como(self.admin_conteo)
        r = self.client.post(reverse('api_conteo_bodega_usuarios'), {'destino': '0105', 'usuarios': [self.contador.id]})
        self.assertEqual(r.json(), {'status': 'ok', 'actualizados': 1})
        datos = self.client.get(reverse('api_conteo_bodega_usuarios')).json()
        self.assertEqual([u['id'] for u in datos['bodega']], [self.contador.id])
        r = self.client.post(reverse('api_conteo_bodega_usuarios'), {'destino': '9999', 'usuarios': [self.contador.id]})
        self.assertEqual(r.status_code, 400)

    def test_exportar_sin_tareas_avisa(self):
        self.como(self.admin_conteo)
        r = self.client.post(reverse('api_conteo_exportar'), {'solo_diferencias': '0', 'tipo_bodega': '0101'})
        self.assertEqual(r.json()['status'], 'vacio')

    def test_api_solo_acepta_su_metodo(self):
        self.como(self.admin_conteo)
        self.assertEqual(self.client.post(reverse('api_conteo_asignar')).status_code, 405)
        self.assertEqual(self.client.get(reverse('api_conteo_asignar_accion')).status_code, 405)

    # ── API del contador ──────────────────────────────────────────────────
    def test_tareas_del_contador_por_rol(self):
        self.assertEqual(self.estado(self.contador, 'get', 'api_conteo_tareas'), 200)
        self.assertEqual(self.estado(self.sin_permisos, 'get', 'api_conteo_tareas'), 403)
        self.assertEqual(self.estado(self.admin_conteo, 'get', 'api_conteo_tareas'), 403)
        self.assertEqual(self.estado(None, 'get', 'api_conteo_tareas'), 401)

    def test_contador_solo_ve_y_guarda_sus_tareas(self):
        producto()
        self.como(self.admin_conteo)
        self.client.post(reverse('api_conteo_asignar_accion'), {'accion': 'asignar', 'usuarios': [self.contador.id]})
        tarea = Tarea.objects.get()
        otro = User.objects.create_user('qa_otro_contador', password='x')
        otro.user_permissions.add(Permission.objects.get(codename='view_tarea'))

        self.como(otro)
        self.assertEqual(self.client.get(reverse('api_conteo_tareas')).json()['tareas'], [])
        self.client.post(reverse('api_conteo_tareas'), {'update_tarea': '1', f'conteo_{tarea.id}': '99'})
        tarea.refresh_from_db()
        self.assertIsNone(tarea.conteo)  # no es suya

        self.como(self.contador)
        r = self.client.post(reverse('api_conteo_tareas'), {'update_tarea': '1', f'conteo_{tarea.id}': '7',
                                                             f'observacion_{tarea.id}': 'ok'})
        self.assertEqual(r.json()['status'], 'ok')
        self.assertEqual([(t['conteo'], t['observacion']) for t in r.json()['tareas']], [(7, 'ok')])
        self.assertEqual(set(r.json()['tareas'][0]), set(api.TAREA_CONTADOR))  # sin inventario ni valores

    # ── Depuración ────────────────────────────────────────────────────────
    def test_depuracion_solo_admin(self):
        for nombre in ('api_conteo_depurar_conteos', 'api_conteo_depurar_inventario'):
            self.assertEqual(self.estado(self.depurador, 'get', nombre), 200, nombre)
            for usuario in (self.admin_conteo, self.super, self.contador, self.sin_permisos):
                self.assertEqual(self.estado(usuario, 'get', nombre), 403, f'{usuario} {nombre}')
                self.assertEqual(self.estado(usuario, 'post', nombre, {'confirmacion': 'ELIMINAR'}), 403,
                                 f'{usuario} {nombre}')
            self.assertEqual(self.estado(None, 'get', nombre), 401, nombre)

    def test_depurar_sin_confirmacion_no_borra(self):
        producto()
        self.como(self.admin_conteo)
        self.client.post(reverse('api_conteo_asignar_accion'), {'accion': 'asignar', 'usuarios': [self.contador.id]})
        Tarea.objects.update(fecha_asignacion=datetime.date(2025, 1, 15))
        self.como(self.depurador)
        r = self.client.post(reverse('api_conteo_depurar_conteos'), {'meses': ['2025-01'], 'confirmacion': 'no'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('ELIMINAR', r.json()['mensajes'][0]['texto'])
        self.assertEqual(Tarea.objects.count(), 1)

    # ── Otros ─────────────────────────────────────────────────────────────
    def test_toggle_verificado_sin_sesion(self):
        r = self.client.post(reverse('toggle_verificado'), {'tarea_id': '1'})
        self.assertEqual(r.status_code, 401)

    def test_contador_no_entra_a_pronosticos(self):
        self.como(self.contador)
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('lista_tareas'),
                             fetch_redirect_response=False)
