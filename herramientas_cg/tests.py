"""
Pruebas del front en React servido por Django: API de sesión, pantallas SPA,
páginas de error (400, 403, 404, 500) y que la build (frontend/dist) esté al día con frontend/src.

    python manage.py test herramientas_cg
"""
import hashlib
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from . import frontend
from .api_auth import MENSAJE_CREDENCIALES

ESTATICOS = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}
RAIZ_FRONT = Path(settings.BASE_DIR) / 'frontend'


def huella_front():
    """Igual que huellaFuente() de frontend/vite.config.js."""
    archivos = ['index.html', 'package.json', 'vite.config.js']
    archivos += [p.relative_to(RAIZ_FRONT).as_posix() for p in (RAIZ_FRONT / 'src').rglob('*') if p.is_file()]
    h = hashlib.sha256()
    for archivo in sorted(archivos):
        contenido = (RAIZ_FRONT / archivo).read_bytes().decode('utf-8').replace('\r\n', '\n')
        h.update(f'{archivo}\n{contenido}\n'.encode('utf-8'))
    return h.hexdigest()


class BuildDelFrontTests(TestCase):
    def test_build_al_dia_con_el_codigo_fuente(self):
        ruta = RAIZ_FRONT / 'dist' / 'build-hash.txt'
        self.assertTrue(ruta.exists(), 'Falta frontend/dist: ejecuta "pnpm build" en frontend/.')
        self.assertEqual(
            ruta.read_text(encoding='utf-8').strip(), huella_front(),
            'frontend/src cambió y la build no: ejecuta "pnpm build" en frontend/ y versiona dist/.')

    def test_index_de_la_build_tiene_la_marca_de_estado(self):
        # responder_spa la reemplaza para mostrar la página de error
        index = (RAIZ_FRONT / 'dist' / 'index.html').read_text(encoding='utf-8')
        self.assertIn(frontend.MARCA_ESTADO, index)
        self.assertIn('/static/front/assets/', index)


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
class PantallasSpaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('qa_sin_permisos', password='x')

    def test_login_sirve_la_spa(self):
        for url in (reverse('login'), '/accounts/login/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn('<div id="root">', r.content.decode())
            self.assertIn('csrftoken', r.cookies)

    def test_sin_sesion_va_al_login(self):
        for nombre in ('dashboard', 'clientes_elanco', 'config_proveedores', 'asignar_tareas',
                       'lista_tareas', 'asignar_bodega_usuarios', 'depurar_conteos', 'depurar_inventario'):
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login') + '?next='), nombre)

    def test_sin_permiso_sirve_la_pagina_de_error(self):
        self.client.force_login(self.usuario)
        for nombre in ('dashboard', 'clientes_elanco', 'config_proveedores', 'asignar_tareas',
                       'lista_tareas', 'asignar_bodega_usuarios', 'depurar_conteos', 'depurar_inventario'):
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 403, nombre)
            self.assertIn('<meta name="estado-servidor" content="403">', r.content.decode(), nombre)

    def test_pantallas_solo_por_get(self):
        admin = User.objects.create_superuser('qa_super', password='x')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        self.assertEqual(self.client.post(reverse('dashboard')).status_code, 405)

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
    """Lo que todavía respondía con HTML o texto de Django: 404 / 500, /accounts/*, /conteo/ y
    los 403 en texto plano. Ahora todo va a la página de error de React (o JSON en el API)."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('qa_sin_permisos', password='x')

    def test_404_es_la_pagina_de_react_o_json_en_el_api(self):
        r = self.client.get('/no-existe/')
        self.assertEqual(r.status_code, 404)
        self.assertIn('<meta name="estado-servidor" content="404">', r.content.decode())
        r = self.client.get('/api/no-existe/')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_500_es_la_pagina_de_react_o_json_en_el_api(self):
        from django.test import RequestFactory
        r = frontend.error_500(RequestFactory().get('/presupuesto/dashboard/'))
        self.assertEqual(r.status_code, 500)
        self.assertIn('<meta name="estado-servidor" content="500">', r.content.decode())
        r = frontend.error_500(RequestFactory().get('/api/presupuesto/dashboard/'))
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_accounts_solo_queda_el_login(self):
        # Cambio / recuperación de contraseña mostraban las plantillas del admin; el front no los usa
        for url in ('/accounts/password_reset/', '/accounts/password_change/', '/accounts/logout/'):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.get('/accounts/login/').status_code, 200)

    def test_conteo_lleva_a_la_pantalla_que_toca(self):
        # Antes mostraba conteoApp/conteo.html, que no existía (error 500)
        r = self.client.get(reverse('conteo'))
        self.assertTrue(r['Location'].startswith(reverse('login') + '?next='))
        self.client.force_login(User.objects.create_user('DBENITEZ'))         # administra el conteo
        self.assertRedirects(self.client.get(reverse('conteo')), reverse('asignar_tareas'),
                             fetch_redirect_response=False)
        contador = User.objects.create_user('CONTADOR1')
        contador.user_permissions.add(Permission.objects.get(codename='view_tarea', content_type__app_label='conteoApp'))
        self.client.force_login(contador)
        self.assertRedirects(self.client.get(reverse('conteo')), reverse('lista_tareas'),
                             fetch_redirect_response=False)
        self.client.force_login(self.usuario)
        r = self.client.get(reverse('conteo'))
        self.assertEqual(r.status_code, 403)
        self.assertIn('<meta name="estado-servidor" content="403">', r.content.decode())

    def test_sin_permiso_de_comercial_la_descarga_da_la_pagina_de_error(self):
        # requiere_presupuesto respondía un texto suelto ("⛔ No tienes permisos…")
        self.client.force_login(self.usuario)
        r = self.client.get(reverse('exportar_crecimiento_ventas'))
        self.assertEqual(r.status_code, 403)
        self.assertIn('<meta name="estado-servidor" content="403">', r.content.decode())
        r = self.client.post(reverse('exportar_crecimiento_ventas'))     # petición de datos: JSON
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_descarga_sin_datos_da_la_pagina_de_error_con_el_motivo(self):
        from unittest import mock
        import pandas as pd
        from presupuestoApp import views
        self.client.force_login(User.objects.create_user('admin'))
        with mock.patch.object(views.calculo, 'calcular_comercial', return_value=pd.DataFrame()):
            r = self.client.get(reverse('exportar_crecimiento_ventas'))
        self.assertEqual(r.status_code, 400)
        html = r.content.decode()
        self.assertIn('<meta name="estado-servidor" content="400">', html)
        self.assertIn('<meta name="mensaje-servidor" content="No hay datos para exportar.">', html)
