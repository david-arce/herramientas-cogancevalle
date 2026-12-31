"""
Pruebas del backend que usa el front (servicio aparte, carpeta frontend/ del repositorio):
API de sesión, chequeo de las pantallas en JSON (/api/pantalla/), errores y que cada pantalla
de React tenga su chequeo aquí.

    python manage.py test herramientas_cg
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse

from . import frontend
from .api_auth import MENSAJE_CREDENCIALES

# Lo que manda el navegador al abrir una URL como página (no un fetch)
NAVEGADOR = {'HTTP_ACCEPT': 'text/html,application/xhtml+xml'}
ESTATICOS = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}
# El front está junto al backend en el repositorio (no en el despliegue del backend)
RAIZ_FRONT = Path(settings.BASE_DIR).parent / 'frontend'


def ruta_de_ejemplo(patron):
    """'/presupuesto/area/:sede/enviado/:version/' → '/presupuesto/area/x/enviado/1/'."""
    return re.sub(r':([a-z]+)', lambda m: '1' if m.group(1) == 'version' else 'x', patron)


class RutasDelFrontTests(TestCase):
    """frontend/src/rutas.json: las pantallas que sirve el front. Cada una debe tener aquí su
    vista de chequeo (pantalla_react); si no, el front mostraría "Página no encontrada"."""

    def test_cada_pantalla_del_front_tiene_su_chequeo(self):
        rutas = json.loads((RAIZ_FRONT / 'src' / 'rutas.json').read_text(encoding='utf-8'))
        sin_chequeo = set(rutas['sinChequeo'])
        patrones = rutas['pantallas'] + rutas['patrones']
        self.assertGreater(len(patrones), 40)
        for patron in patrones:
            if patron in sin_chequeo:
                continue
            vista = resolve(ruta_de_ejemplo(patron)).func
            self.assertTrue(getattr(vista, 'es_pantalla', False), f'{patron} no tiene @pantalla_react')


@override_settings(STORAGES=ESTATICOS)
class ApiSesionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('qa_usuario', password='clave-de-prueba', first_name='Ana')
        cls.contador = User.objects.create_user('qa_contador', password='clave-de-prueba')
        cls.contador.user_permissions.add(Permission.objects.get(codename='view_tarea'))

    def test_me_sin_sesion(self):
        r = self.client.get(reverse('api_me'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'autenticado': False})
        self.assertIn('csrftoken', r.cookies)  # el login la necesita

    def test_me_con_sesion(self):
        self.client.force_login(self.usuario)
        datos = self.client.get(reverse('api_me')).json()
        self.assertTrue(datos['autenticado'])
        self.assertEqual(datos['usuario']['username'], 'qa_usuario')
        self.assertEqual(datos['usuario']['nombre'], 'Ana')
        self.assertFalse(datos['usuario']['es_superusuario'])
        self.assertFalse(any(datos['permisos'].values()))

    def test_me_de_contador(self):
        self.client.force_login(self.contador)
        permisos = self.client.get(reverse('api_me')).json()['permisos']
        self.assertTrue(permisos['es_contador'])
        self.assertTrue(permisos['ver_tareas'])
        self.assertFalse(permisos['ver_pronosticos'])

    def test_me_de_superusuario(self):
        admin = User.objects.create_superuser('qa_super', password='clave-de-prueba')
        self.client.force_login(admin)
        permisos = self.client.get(reverse('api_me')).json()['permisos']
        self.assertTrue(permisos['ver_pronosticos'])
        self.assertTrue(permisos['puede_clientes_elanco'])
        self.assertTrue(permisos['puede_config_proveedores'])
        self.assertFalse(permisos['es_contador'])
        self.assertFalse(permisos['puede_depurar'])  # solo el usuario "admin"

    def login(self, **datos):
        return self.client.post(reverse('api_login'), {'username': 'qa_usuario', 'password': 'clave-de-prueba', **datos})

    def test_login_correcto(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['redirect'], reverse('dashboard'))
        self.assertTrue(r.json()['autenticado'])
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.id)

    def test_login_con_json(self):
        r = self.client.post(reverse('api_login'), {'username': 'qa_usuario', 'password': 'clave-de-prueba'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)

    def test_login_respeta_next_del_mismo_sitio(self):
        self.assertEqual(self.login(next='/conteo/lista-tareas/').json()['redirect'], '/conteo/lista-tareas/')

    def test_login_ignora_next_externo(self):
        for externo in ('https://otro-sitio.com/', '//otro-sitio.com/', 'javascript:alert(1)'):
            self.client.logout()
            self.assertEqual(self.login(next=externo).json()['redirect'], reverse('dashboard'), externo)

    def test_login_con_clave_incorrecta(self):
        r = self.login(password='otra')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['msg'], MENSAJE_CREDENCIALES)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_de_usuario_inactivo(self):
        User.objects.filter(pk=self.usuario.pk).update(is_active=False)
        self.assertEqual(self.login().status_code, 400)

    def test_login_solo_por_post(self):
        self.assertEqual(self.client.get(reverse('api_login')).status_code, 405)

    def test_login_exige_csrf(self):
        cliente = Client(enforce_csrf_checks=True)
        r = cliente.post(reverse('api_login'), {'username': 'qa_usuario', 'password': 'clave-de-prueba'})
        self.assertEqual(r.status_code, 403)
        # Con la cookie de /api/auth/me/ y la cabecera, como hace el front
        token = cliente.get(reverse('api_me')).cookies['csrftoken'].value
        r = cliente.post(reverse('api_login'), {'username': 'qa_usuario', 'password': 'clave-de-prueba'},
                         HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200)

    def test_logout(self):
        self.client.force_login(self.usuario)
        r = self.client.post(reverse('api_logout'))
        self.assertEqual(r.json()['redirect'], reverse('login'))
        self.assertFalse(self.client.get(reverse('api_me')).json()['autenticado'])

    def test_logout_solo_por_post(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse('api_logout')).status_code, 405)
        self.assertTrue(self.client.get(reverse('api_me')).json()['autenticado'])


@override_settings(STORAGES=ESTATICOS)
class PantallasTests(TestCase):
    """Las URLs de las pantallas ya no devuelven HTML: su chequeo de permisos en JSON."""
    PANTALLAS = ('dashboard', 'clientes_elanco', 'config_proveedores', 'asignar_tareas',
                 'lista_tareas', 'asignar_bodega_usuarios', 'depurar_conteos', 'depurar_inventario')

    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('qa_sin_permisos', password='x')

    def test_login_es_del_front(self):
        # Django solo conserva el nombre 'login' (LOGIN_URL); la pantalla la sirve el front
        for url in (reverse('login'), '/accounts/login/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 404, url)
            self.assertEqual(r['Content-Type'], 'application/json')

    def test_sin_sesion_responde_401(self):
        for nombre in self.PANTALLAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 401, nombre)
            self.assertEqual(r.json()['status'], 'error')

    def test_sin_permiso_responde_403_con_el_motivo(self):
        self.client.force_login(self.usuario)
        for nombre in self.PANTALLAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 403, nombre)
            self.assertEqual(r['Content-Type'], 'application/json')
            self.assertTrue(r.json()['msg'], nombre)

    def test_pantallas_solo_por_get(self):
        admin = User.objects.create_superuser('qa_super', password='x')
        self.client.force_login(admin)
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'ok': True})
        self.assertEqual(self.client.post(reverse('dashboard')).status_code, 405)

    def test_api_pantalla(self):
        url = reverse('api_pantalla')
        self.assertEqual(self.client.get(url, {'ruta': '/conteo/asignar-tareas/'}).status_code, 401)
        self.client.force_login(self.usuario)
        r = self.client.get(url, {'ruta': '/conteo/asignar-tareas/'})
        self.assertEqual(r.status_code, 403)
        self.assertIn('csrftoken', r.cookies)
        self.client.force_login(User.objects.create_user('DBENITEZ'))         # administra el conteo
        self.assertEqual(self.client.get(url, {'ruta': '/conteo/asignar-tareas/?x=1'}).json(), {'ok': True})
        # /conteo/ lleva a la pantalla que le toca
        self.assertEqual(self.client.get(url, {'ruta': '/conteo/'}).json(),
                         {'ok': True, 'redirect': reverse('asignar_tareas')})
        # Lo que no es una pantalla (datos, descargas) o no existe: 404
        for ruta in ('/lista/', '/presupuesto/exportar-excel-presupuestos/', '/no-existe/'):
            self.assertEqual(self.client.get(url, {'ruta': ruta}).status_code, 404, ruta)
        self.assertEqual(self.client.get(url).status_code, 400)

    def test_error_403_en_el_api_es_json(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse('api_pronosticos_contexto'))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r['Content-Type'], 'application/json')
        self.assertEqual(r.json()['status'], 'error')

    def test_api_sin_sesion_responde_401(self):
        r = self.client.get(reverse('api_pronosticos_contexto'))
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()['status'], 'error')


@override_settings(STORAGES=ESTATICOS)
class ErroresYRestosDeDjangoTests(TestCase):
    """Django no devuelve páginas: JSON (con el código), y si el navegador abrió la URL como
    página (una descarga) una redirección a la página de error del front."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('qa_sin_permisos', password='x')

    def test_sin_la_barra_final_redirige_a_la_url_con_barra(self):
        for url in ('/presupuesto/dashboard', '/conteo/lista-tareas', '/login', '/admin'):
            r = self.client.get(url + '?x=1', **NAVEGADOR)
            self.assertRedirects(r, url + '/?x=1', status_code=301, fetch_redirect_response=False)

    def test_404_lleva_a_la_pagina_de_error_o_json(self):
        r = self.client.get('/no-existe/', **NAVEGADOR)
        self.assertRedirects(r, '/error/404/', fetch_redirect_response=False)
        for url, cabeceras in (('/api/no-existe/', NAVEGADOR), ('/no-existe/', {})):
            r = self.client.get(url, **cabeceras)
            self.assertEqual(r.status_code, 404, url)
            self.assertEqual(r['Content-Type'], 'application/json')

    def test_500_lleva_a_la_pagina_de_error_o_json(self):
        r = frontend.error_500(RequestFactory().get('/presupuesto/exportar-excel-presupuestos/', **NAVEGADOR))
        self.assertEqual((r.status_code, r['Location']), (302, '/error/500/'))
        r = frontend.error_500(RequestFactory().get('/api/presupuesto/dashboard/', **NAVEGADOR))
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_accounts_solo_queda_el_nombre_del_login(self):
        for url in ('/accounts/password_reset/', '/accounts/password_change/', '/accounts/logout/'):
            self.assertRedirects(self.client.get(url, **NAVEGADOR), '/error/404/', fetch_redirect_response=False)

    def test_conteo_lleva_a_la_pantalla_que_toca(self):
        self.assertEqual(self.client.get(reverse('conteo')).status_code, 401)
        self.client.force_login(User.objects.create_user('DBENITEZ'))         # administra el conteo
        self.assertEqual(self.client.get(reverse('conteo')).json()['redirect'], reverse('asignar_tareas'))
        contador = User.objects.create_user('CONTADOR1')
        contador.user_permissions.add(Permission.objects.get(codename='view_tarea', content_type__app_label='conteoApp'))
        self.client.force_login(contador)
        self.assertEqual(self.client.get(reverse('conteo')).json()['redirect'], reverse('lista_tareas'))
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse('conteo')).status_code, 403)

    def test_sin_permiso_de_comercial_la_descarga_lleva_a_la_pagina_de_error(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse('exportar_crecimiento_ventas'), **NAVEGADOR)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/error/403/?mensaje='), r['Location'])
        r = self.client.get(reverse('exportar_crecimiento_ventas'))      # con fetch: JSON
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r['Content-Type'], 'application/json')
        r = self.client.post(reverse('exportar_crecimiento_ventas'))     # petición de datos: JSON
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_descarga_sin_datos_lleva_a_la_pagina_de_error_con_el_motivo(self):
        from unittest import mock
        import pandas as pd
        from presupuestoApp import views
        self.client.force_login(User.objects.create_user('admin'))
        with mock.patch.object(views.calculo, 'calcular_comercial', return_value=pd.DataFrame()):
            r = self.client.get(reverse('exportar_crecimiento_ventas'), **NAVEGADOR)
            self.assertRedirects(r, '/error/400/?mensaje=No+hay+datos+para+exportar.', fetch_redirect_response=False)
            r = self.client.get(reverse('exportar_crecimiento_ventas'))
        self.assertEqual((r.status_code, r.json()['msg']), (400, 'No hay datos para exportar.'))
