"""
Presupuesto → Dashboard, Mi presupuesto, Cuenta 4 / 5, Comercial, Áreas (grilla) y Ajustes en React: las páginas solo sirven la SPA y los datos van por JSON.
Por rol: el aprobador entra (200), otro usuario recibe 403 y sin sesión 401 / login.

    python manage.py test presupuestoApp.tests_ajustes_api
"""
import json

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models_presupuesto import AsignacionPresupuesto, PlazoEdicionArea

ESTATICOS = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}

PAGINAS = (
    'dashboardPresupuesto',
    'cuenta5', 'cuenta4', 'cuenta5_presupuestado', 'cuenta4_presupuestado',
    'ajustes_orden_cuentas', 'ajustes_cuentas_contables', 'ajustes_agrupacion_cuentas',
    'ajustes_filas_calculadas', 'ajustes_plazos_edicion', 'ajustes_asignaciones', 'ajustes_destinos_nomina',
)
APIS = (
    'api_dashboard_presupuesto',
    'api_plazos_edicion', 'api_destinos_nomina', 'api_asignaciones', 'api_agrupacion_cuentas', 'api_filas_calculadas',
)
# Acciones que ya respondían JSON: sin sesión, 401 (antes algunas iban al login con un 302)
ACCIONES = (
    'sincronizar_orden_cuentas', 'guardar_orden_cuentas', 'eliminar_orden_cuenta',
    'crear_cuenta_contable', 'actualizar_cuenta_contable', 'eliminar_cuenta_contable',
    'guardar_asignacion',
    'guardar_agrupacion_cuenta', 'eliminar_agrupacion_cuenta', 'vista_previa_agrupacion_cuenta',
    'guardar_fila_calculada', 'restaurar_fila_calculada', 'vista_previa_fila_calculada',
)


@override_settings(STORAGES=ESTATICOS)
class AjustesPorRolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user('NICOLAS')
        cls.otro = User.objects.create_user('PLOZANO')

    def test_paginas_sirven_la_spa_solo_al_aprobador(self):
        self.client.force_login(self.aprobador)
        for nombre in PAGINAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 200, nombre)
            self.assertContains(r, 'id="root"', msg_prefix=nombre)
            self.assertContains(r, '<meta name="estado-servidor" content="">', msg_prefix=nombre)
            # Las acciones de la página van por el API: POST a la página no hace nada
            self.assertEqual(self.client.post(reverse(nombre), {}).status_code, 405, nombre)

    def test_paginas_otro_usuario_403_con_la_spa(self):
        self.client.force_login(self.otro)
        for nombre in PAGINAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 403, nombre)
            self.assertContains(r, 'content="403"', status_code=403, msg_prefix=nombre)

    def test_paginas_sin_sesion_van_al_login(self):
        for nombre in PAGINAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login') + '?next='), nombre)

    def test_api_por_rol(self):
        for nombre in APIS:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 401, nombre)
        self.client.force_login(self.otro)
        for nombre in APIS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 403, nombre)
            self.assertEqual(r.json()['status'], 'error', nombre)
        self.client.force_login(self.aprobador)
        for nombre in APIS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 200, nombre)
            self.assertEqual(r['Content-Type'], 'application/json', nombre)

    def test_api_solo_lectura_no_acepta_post(self):
        self.client.force_login(self.aprobador)
        for nombre in ('api_dashboard_presupuesto', 'api_mi_presupuesto', 'api_asignaciones', 'api_agrupacion_cuentas', 'api_filas_calculadas'):
            self.assertEqual(self.client.post(reverse(nombre), {}).status_code, 405, nombre)

    def test_escrituras_del_api_otro_usuario_no_guardan(self):
        self.client.force_login(self.otro)
        r = self.client.post(reverse('api_plazos_edicion'), {'fecha_logistica': '2030-01-01'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(PlazoEdicionArea.objects.exists())
        r = self.client.post(reverse('guardar_asignacion'),
                             json.dumps({'usuario': self.otro.id, 'presupuesto': 'logistica', 'accion': 'asignar'}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 403)
        self.assertFalse(AsignacionPresupuesto.objects.exists())

    def test_acciones_sin_sesion_responden_401(self):
        for nombre in ACCIONES:
            r = self.client.post(reverse(nombre), '{}', content_type='application/json')
            self.assertEqual(r.status_code, 401, nombre)
            self.assertEqual(r.json()['status'], 'error', nombre)

    def test_flag_de_aprobador_en_la_sesion(self):
        self.client.force_login(self.aprobador)
        self.assertTrue(self.client.get(reverse('api_me')).json()['permisos']['es_aprobador_presupuesto'])
        self.client.force_login(self.otro)
        self.assertFalse(self.client.get(reverse('api_me')).json()['permisos']['es_aprobador_presupuesto'])


@override_settings(STORAGES=ESTATICOS)
class MiPresupuestoTests(TestCase):
    """La URL única: cualquiera con sesión entra; el API dice a dónde ir o qué elegir."""

    def test_sin_sesion(self):
        r = self.client.get(reverse('mi_presupuesto'))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith(reverse('login') + '?next='))
        self.assertEqual(self.client.get(reverse('api_mi_presupuesto')).status_code, 401)

    def test_usuario_sin_asignacion_ve_la_spa(self):
        self.client.force_login(User.objects.create_user('SINNADA', first_name='Ana'))
        r = self.client.get(reverse('mi_presupuesto'))
        self.assertContains(r, 'id="root"')
        self.assertEqual(self.client.get(reverse('api_mi_presupuesto')).json(),
                         {'redirigir': None, 'destinos': [], 'nombre': 'Ana'})


@override_settings(STORAGES=ESTATICOS)
class ComercialPorRolTests(TestCase):
    """Presupuesto comercial en React: entran los fijos del catálogo (admin) y los asignados."""

    PAGINAS = ('baseComercial', 'presupuestoGeneralVentas', 'presupuestoComercial',
               'vistaComparativoAnual', 'vistaImportarVentas', 'vistaPresupuestoCentroSegmentoLineaVentas')

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('admin')
        cls.asignado = User.objects.create_user('VENTAS1')
        AsignacionPresupuesto.objects.create(usuario=cls.asignado, presupuesto='comercial')
        cls.otro = User.objects.create_user('OTRO')
        AsignacionPresupuesto.objects.create(usuario=cls.otro, presupuesto='nomina')   # otra asignación no sirve

    def test_paginas(self):
        for nombre in self.PAGINAS:
            with self.subTest(nombre):
                self.client.logout()
                r = self.client.get(reverse(nombre))
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r['Location'].startswith(reverse('login')))
                for usuario in (self.admin, self.asignado):
                    self.client.force_login(usuario)
                    self.assertContains(self.client.get(reverse(nombre)), '<meta name="estado-servidor" content="">')
                self.client.force_login(self.otro)
                r = self.client.get(reverse(nombre))
                self.assertContains(r, '<meta name="estado-servidor" content="403">', status_code=403)

    def test_api_comercial(self):
        url = reverse('api_comercial')
        self.assertEqual(self.client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 401)
        self.client.force_login(self.otro)
        r = self.client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['status'], 'error')
        self.client.force_login(self.asignado)
        self.assertFalse(self.client.get(url).json()['puede_generar_ventas'])
        self.client.force_login(self.admin)
        self.assertTrue(self.client.get(url).json()['puede_generar_ventas'])
        self.assertEqual(self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 405)

    def test_flag_comercial_en_la_sesion(self):
        for usuario, puede in ((self.admin, True), (self.asignado, True), (self.otro, False)):
            self.client.force_login(usuario)
            permisos = self.client.get(reverse('api_me')).json()['permisos']
            self.assertIs(permisos['puede_presupuesto_comercial'], puede, usuario.username)


class AreasPorRolTests(TestCase):
    """Presupuesto por área (la grilla) en React: el aprobador entra a todo; el área, solo a lo suyo
    (y a editar mientras el plazo esté abierto); los demás reciben 403."""

    AREA = 'logistica'

    @classmethod
    def setUpTestData(cls):
        import datetime
        from django.utils import timezone
        cls.aprobador = User.objects.create_user('NICOLAS')
        cls.area = User.objects.create_user('PLOZANO')
        AsignacionPresupuesto.objects.create(usuario=cls.area, presupuesto=cls.AREA)
        cls.otro = User.objects.create_user('OTRO')
        AsignacionPresupuesto.objects.create(usuario=cls.otro, presupuesto='tecnologia')   # otra área no sirve
        PlazoEdicionArea.objects.create(area=cls.AREA, fecha_limite=timezone.localdate() + datetime.timedelta(days=30))

    def paginas(self):
        return {
            'tabla_auxiliar_sede': [self.AREA], 'presupuesto_sede': [self.AREA],
            'presupuesto_aprobado_sede': [self.AREA], 'presupuesto_preaprobado_sede': [self.AREA, 1],
        }

    def apis(self):
        return {
            'api_auxiliar_sede': [self.AREA], 'api_revision_sede': [self.AREA],
            'api_aprobado_sede': [self.AREA], 'api_enviado_sede': [self.AREA, 1],
        }

    def test_sin_sesion_login_o_401(self):
        for nombre, args in self.paginas().items():
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login')), nombre)
        for nombre, args in self.apis().items():
            self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 401, nombre)

    def test_aprobador_entra_a_todo(self):
        self.client.force_login(self.aprobador)
        for nombre, args in self.paginas().items():
            r = self.client.get(reverse(nombre, args=args))
            self.assertContains(r, '<meta name="estado-servidor" content="">', msg_prefix=nombre)
            self.assertEqual(self.client.post(reverse(nombre, args=args)).status_code, 405, nombre)
        for nombre, args in self.apis().items():
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 200, nombre)
            self.assertEqual(self.client.post(reverse(nombre, args=args)).status_code, 405, nombre)
        datos = self.client.get(reverse('api_revision_sede', args=[self.AREA])).json()
        self.assertIsNone(datos['redirigir'])
        self.assertEqual(datos['versiones'], [])

    def test_area_entra_a_lo_suyo_y_la_revision_la_manda_a_su_pantalla(self):
        self.client.force_login(self.area)
        for nombre in ('tabla_auxiliar_sede', 'presupuesto_aprobado_sede', 'presupuesto_preaprobado_sede'):
            r = self.client.get(reverse(nombre, args=self.paginas()[nombre]))
            self.assertContains(r, '<meta name="estado-servidor" content="">', msg_prefix=nombre)
        auxiliar = reverse('tabla_auxiliar_sede', args=[self.AREA])
        self.assertRedirects(self.client.get(reverse('presupuesto_sede', args=[self.AREA])), auxiliar,
                             fetch_redirect_response=False)
        # En `pnpm dev` la página no pasa por Django: React redirige con lo que dice el API
        datos = self.client.get(reverse('api_revision_sede', args=[self.AREA])).json()
        self.assertEqual(datos, {'redirigir': auxiliar})
        datos = self.client.get(reverse('api_auxiliar_sede', args=[self.AREA])).json()
        self.assertEqual((datos['sede'], datos['usuario'], datos['sin_limite']), (self.AREA, 'PLOZANO', False))

    def test_otro_usuario_403_en_paginas_y_api(self):
        self.client.force_login(self.otro)
        for nombre, args in self.paginas().items():
            r = self.client.get(reverse(nombre, args=args))
            self.assertContains(r, '<meta name="estado-servidor" content="403">', status_code=403, msg_prefix=nombre)
            self.assertContains(r, 'No tienes permisos para acceder', status_code=403, msg_prefix=nombre)
        for nombre, args in self.apis().items():
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 403, nombre)
            self.assertEqual(r.json()['status'], 'error', nombre)
        # Los datos de la grilla tampoco: ni el borrador ni el aprobado ni las versiones
        for nombre in ('obtener_temp_sede', 'obtener_presupuesto_aprobado_sede', 'obtener_presupuesto_sede'):
            self.assertEqual(self.client.get(reverse(nombre, args=[self.AREA])).status_code, 403, nombre)
        self.client.force_login(self.area)
        for nombre in ('obtener_temp_sede', 'obtener_presupuesto_aprobado_sede'):
            self.assertEqual(self.client.get(reverse(nombre, args=[self.AREA])).status_code, 200, nombre)

    def test_sede_que_no_existe_403_y_clave_vieja_redirige(self):
        self.client.force_login(self.aprobador)
        r = self.client.get(reverse('presupuesto_sede', args=['no-existe']))
        self.assertContains(r, 'Sede no configurada', status_code=403)
        self.assertEqual(self.client.get(reverse('api_revision_sede', args=['no-existe'])).status_code, 403)
        self.assertRedirects(self.client.get(reverse('presupuesto_sede', args=['gh'])),
                             reverse('presupuesto_sede', args=['gestion-humana']), fetch_redirect_response=False)

    def test_el_motivo_del_403_va_escapado(self):
        from herramientas_cg.frontend import responder_spa
        from django.test import RequestFactory
        html = responder_spa(RequestFactory().get('/'), status=403, mensaje='<b>"x"</b>').content.decode()
        self.assertIn('<meta name="mensaje-servidor" content="&lt;b&gt;&quot;x&quot;&lt;/b&gt;">', html)


class NominaPorRolTests(TestCase):
    """Nómina en React: entran "admin" y quienes tienen Nómina asignada. Antes solo el tablero lo
    revisaba; los datos y las acciones (borrar, recalcular, subir…) dejaban pasar a cualquiera con sesión.
    Las dos descargas de la barra lateral del aprobador también las puede usar el aprobador."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('admin')
        cls.asignado = User.objects.create_user('NOMINA1')
        AsignacionPresupuesto.objects.create(usuario=cls.asignado, presupuesto='nomina')
        cls.aprobador = User.objects.create_user('NICOLAS')          # aprobador, sin Nómina asignada
        cls.otro = User.objects.create_user('OTRO')
        AsignacionPresupuesto.objects.create(usuario=cls.otro, presupuesto='comercial')

    PAGINAS = [('presupuestoNomina', []), ('nomina_tabla', ['sueldos']), ('nomina_tabla', ['todos'])]
    APIS = [('api_tablero_nomina', []), ('api_tabla_nomina', ['sueldos']), ('api_tabla_nomina', ['todos'])]
    DATOS = [('nomina_datos', ['sueldos']), ('nomina_resumen', []), ('nomina_distribucion', []),
             ('nomina_arl_cargos', [])]
    DESCARGAS = [('nomina_origen_plantilla', []), ('nomina_origen_exportar', [2025])]
    DESCARGAS_APROBADOR = [('exportar_excel', []), ('exportar_nomina_vertical', [])]
    ACCIONES = [('nomina_recalcular_todo', []), ('nomina_revertir_recalculo', []), ('nomina_recargar_bases', []),
                ('nomina_borrar', ['sueldos']), ('nomina_cargar', ['sueldos']), ('nomina_origen_borrar', []),
                ('nomina_origen_config', []), ('nomina_origen_subir', []), ('nomina_guardar', ['sueldos']),
                ('nomina_distribucion_aplicar', []), ('nomina_arl_cargo_guardar', []),
                ('presupuestoNomina', [])]

    def xhr(self, metodo, nombre, args, **datos):
        return getattr(self.client, metodo)(reverse(nombre, args=args), datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_sin_sesion_login_o_401(self):
        for nombre, args in self.PAGINAS + self.DESCARGAS + self.DESCARGAS_APROBADOR:
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login')), nombre)
        for nombre, args in self.APIS:
            self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 401, nombre)
        for nombre, args in self.DATOS:
            self.assertEqual(self.xhr('get', nombre, args).status_code, 401, nombre)
        for nombre, args in self.ACCIONES:
            self.assertEqual(self.xhr('post', nombre, args).status_code, 401, nombre)

    def test_admin_y_asignado_entran(self):
        for usuario in (self.admin, self.asignado):
            self.client.force_login(usuario)
            for nombre, args in self.PAGINAS:
                r = self.client.get(reverse(nombre, args=args))
                self.assertContains(r, '<meta name="estado-servidor" content="">', msg_prefix=nombre)
            self.assertEqual(self.client.post(reverse('nomina_tabla', args=['sueldos'])).status_code, 405)
            for nombre, args in self.APIS + self.DATOS:
                self.assertEqual(self.xhr('get', nombre, args).status_code, 200, f'{usuario} {nombre}')
            for nombre, args in self.APIS:
                self.assertEqual(self.client.post(reverse(nombre, args=args)).status_code, 405, nombre)
            for nombre, args in self.DESCARGAS + self.DESCARGAS_APROBADOR:
                r = self.client.get(reverse(nombre, args=args))
                self.assertEqual(r.status_code, 200, nombre)
                self.assertIn('spreadsheetml', r['Content-Type'], nombre)
            r = self.xhr('post', 'presupuestoNomina', [], action='confirmar_listo', listo='1')
            self.assertEqual(r.json()['status'], 'ok')
        datos = self.client.get(reverse('api_tablero_nomina')).json()
        self.assertEqual(datos['confirmacion']['por'], 'NOMINA1')
        self.assertEqual(datos['urls']['acciones'], reverse('presupuestoNomina'))
        tabla = self.client.get(reverse('api_tabla_nomina', args=['sueldos'])).json()
        self.assertEqual((tabla['config']['slug'], tabla['config']['usuario']), ('sueldos', 'NOMINA1'))
        self.assertEqual(set(tabla['listas']), {'centros', 'areas', 'cargos'})

    def test_sin_nomina_403_en_todo(self):
        from .models_nomina import ConfiguracionNomina
        for usuario in (self.otro, self.aprobador):
            self.client.force_login(usuario)
            for nombre, args in self.PAGINAS:
                r = self.client.get(reverse(nombre, args=args))
                self.assertContains(r, '<meta name="estado-servidor" content="403">', status_code=403, msg_prefix=nombre)
                self.assertContains(r, 'No tienes permisos para acceder', status_code=403, msg_prefix=nombre)
            for nombre, args in self.APIS:
                r = self.client.get(reverse(nombre, args=args))
                self.assertEqual(r.status_code, 403, nombre)
                self.assertEqual(r.json()['status'], 'error', nombre)
            for nombre, args in self.DATOS:
                self.assertEqual(self.xhr('get', nombre, args).status_code, 403, f'{usuario} {nombre}')
            for nombre, args in self.DESCARGAS:
                self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 403, nombre)
            for nombre, args in self.ACCIONES:
                self.assertEqual(self.xhr('post', nombre, args, action='confirmar_listo', listo='1').status_code,
                                 403, f'{usuario} {nombre}')
        self.assertFalse(ConfiguracionNomina.actual().listo)              # la acción no se ejecutó

    def test_descargas_de_la_barra_lateral_tambien_para_el_aprobador(self):
        self.client.force_login(self.aprobador)
        for nombre, args in self.DESCARGAS_APROBADOR:
            self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 200, nombre)
        self.client.force_login(self.otro)
        for nombre, args in self.DESCARGAS_APROBADOR:
            self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 403, nombre)

    def test_concepto_que_no_existe_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('nomina_tabla', args=['no-existe'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('api_tabla_nomina', args=['no-existe'])).status_code, 404)


@override_settings(STORAGES=ESTATICOS)
class ConsolidadoAprobadorPorRolTests(TestCase):
    """Consolidado, presupuestado y comparativo generales, tabla dinámica y carga de la base
    consolidada en React: solo el aprobador (admin / NICOLAS). Antes las tres primeras revisaban
    el usuario solo al abrir la página, y la tabla dinámica, la carga de la base y todos sus datos y
    acciones (editar, borrar, inflación, borrar la base…) dejaban pasar a cualquiera con sesión."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('admin')
        cls.nicolas = User.objects.create_user('NICOLAS')
        cls.otro = User.objects.create_user('OTRO')
        AsignacionPresupuesto.objects.create(usuario=cls.otro, presupuesto='comercial')
        cls.area = User.objects.create_user('AREA1')
        AsignacionPresupuesto.objects.create(usuario=cls.area, presupuesto='tecnologia')

    PAGINAS = [('consolidado_general', []), ('presupuestado_general', []), ('comparativo_general', []),
               ('tabla_dinamica', []), ('vista_carga_consolidado_base', [])]
    APIS = [('api_pantalla_consolidado', [p]) for p in (
        'consolidado-general', 'presupuestado-general', 'comparativo-general', 'tabla-dinamica',
        'carga-consolidado-base')]
    DATOS = [('obtener_consolidado', []), ('obtener_presupuestado', []), ('obtener_valores_filtros', []),
             ('obtener_tabla_dinamica_flexible', []), ('obtener_registros_detalle', []),
             ('obtener_registros_nivel', []), ('obtener_consolidado_total_base_raw', []),
             ('obtener_comentarios_comparativo', ['cali']), ('obtener_presupuesto_consolidado', ['gh'])]
    ACCIONES = [('put', 'editar_registro', [1]), ('delete', 'eliminar_registro', [1]),
                ('put', 'renombrar_nivel', []), ('post', 'redistribuir_mes', []), ('post', 'aplicar_inflacion', []),
                ('delete', 'eliminar_nivel', []), ('post', 'cargar_consolidado_total_base', []),
                ('post', 'borrar_consolidado_total_base', []), ('post', 'eliminar_fila_consolidado_total_base', []),
                ('post', 'eliminar_filtrado_consolidado_total_base', []),
                ('post', 'guardar_comentario_comparativo', [])]

    def accion(self, metodo, nombre, args, datos):
        return getattr(self.client, metodo)(reverse(nombre, args=args), json.dumps(datos),
                                            content_type='application/json')

    def test_sin_sesion_login_o_401(self):
        for nombre, args in self.PAGINAS:
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login')), nombre)
        for nombre, args in self.APIS + self.DATOS:
            self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 401, nombre)
        for metodo, nombre, args in self.ACCIONES:
            self.assertEqual(self.accion(metodo, nombre, args, {}).status_code, 401, nombre)

    def test_sin_permiso_403_y_no_toca_nada(self):
        from .models import ComentarioComparativo, ConsolidadoTotalBase
        import datetime
        fila = ConsolidadoTotalBase.objects.create(mcncuenta='510000', ctanombre='GASTO', valor=1,
                                                   mcnfecha=datetime.date(2025, 1, 1), sede='tulua', origen='ejecutado')
        cuerpo = {'sede': 'tulua', 'origen': 'ejecutado', 'id': fila.id, 'accion': 'eliminar', 'filtros': {},
                  'fila_key': '5105', 'comentario': 'x', 'registros': []}
        for usuario in (self.otro, self.area):
            self.client.force_login(usuario)
            for nombre, args in self.PAGINAS:
                r = self.client.get(reverse(nombre, args=args))
                self.assertContains(r, '<meta name="estado-servidor" content="403">', status_code=403,
                                    msg_prefix=f'{usuario} {nombre}')
            for nombre, args in self.APIS + self.DATOS:
                r = self.client.get(reverse(nombre, args=args))
                self.assertEqual(r.status_code, 403, f'{usuario} {nombre}')
                self.assertEqual(r['Content-Type'], 'application/json', nombre)
            for metodo, nombre, args in self.ACCIONES:
                self.assertEqual(self.accion(metodo, nombre, args, cuerpo).status_code, 403, f'{usuario} {nombre}')
        self.assertTrue(ConsolidadoTotalBase.objects.filter(id=fila.id).exists())
        self.assertFalse(ComentarioComparativo.objects.exists())

    def test_aprobador_entra(self):
        for usuario in (self.admin, self.nicolas):
            self.client.force_login(usuario)
            for nombre, args in self.PAGINAS:
                r = self.client.get(reverse(nombre, args=args))
                self.assertContains(r, '<meta name="estado-servidor" content="">', msg_prefix=nombre)
                self.assertEqual(self.client.post(reverse(nombre, args=args)).status_code, 405, nombre)
            for nombre, args in self.APIS:
                self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 200, f'{usuario} {nombre}')
            for nombre, args in (('obtener_consolidado_total_base_raw', []), ('obtener_comentarios_comparativo', ['cali']),
                                 ('obtener_presupuesto_consolidado', ['gh'])):
                self.assertEqual(self.client.get(reverse(nombre, args=args)).status_code, 200, f'{usuario} {nombre}')
        carga = self.client.get(reverse('api_pantalla_consolidado', args=['carga-consolidado-base'])).json()
        self.assertEqual(carga['anio_presupuesto'], carga['anio_actual'] + 1)
        self.assertIn(['tulua', 'Tuluá'], carga['sedes'])
        self.assertEqual(carga['origenes'][0][0], 'ejecutado')
        pres = self.client.get(reverse('api_pantalla_consolidado', args=['presupuestado-general'])).json()
        self.assertTrue(pres['puede_generar_ventas'] and pres['puede_editar'])
        self.assertIn('subtotales', pres)

    def test_pantalla_que_no_existe_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('api_pantalla_consolidado', args=['no-existe'])).status_code, 404)

    def test_consolidado_por_area_lleva_al_aprobado(self):
        # Sus plantillas ya no existían y la página daba error 500
        self.client.force_login(self.admin)
        r = self.client.get(reverse('presupuesto_consolidado', args=['gh']))
        self.assertRedirects(r, reverse('presupuesto_aprobado_sede', args=['gestion-humana']), fetch_redirect_response=False)
        r = self.client.get(reverse('presupuesto_consolidado', args=['tecnologia']))
        self.assertRedirects(r, reverse('presupuesto_aprobado_sede', args=['tecnologia']), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('presupuesto_consolidado', args=['no-existe'])).status_code, 404)
        # Quien no tiene el área: la pantalla del aprobado responde 403
        self.client.force_login(self.otro)
        r = self.client.get(reverse('presupuesto_consolidado', args=['gh']), follow=True)
        self.assertEqual(r.status_code, 403)


@override_settings(STORAGES=ESTATICOS)
class HuecosAprobadorYCsrfTests(TestCase):
    """La descarga de todos los aprobados era para cualquiera con sesión, y las acciones de la
    tabla dinámica (editar, eliminar, renombrar, redistribuir, inflación) no pedían el token CSRF."""

    ACCIONES_TD = [('put', 'editar_registro', [999999]), ('delete', 'eliminar_registro', [999999]),
                   ('put', 'renombrar_nivel', []), ('post', 'redistribuir_mes', []),
                   ('post', 'aplicar_inflacion', []), ('delete', 'eliminar_nivel', [])]

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('admin')
        cls.otro = User.objects.create_user('OTRO')
        AsignacionPresupuesto.objects.create(usuario=cls.otro, presupuesto='tecnologia')

    def test_exportar_aprobados_solo_el_aprobador(self):
        self.client.force_login(self.otro)
        r = self.client.get(reverse('exportar_excel_presupuestos'))
        self.assertContains(r, '<meta name="estado-servidor" content="403">', status_code=403)
        self.client.force_login(self.admin)
        r = self.client.get(reverse('exportar_excel_presupuestos'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('spreadsheetml', r['Content-Type'])

    def test_tabla_dinamica_pide_el_token_csrf(self):
        from django.test import Client
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        for metodo, nombre, args in self.ACCIONES_TD:
            r = getattr(cliente, metodo)(reverse(nombre, args=args), '{}', content_type='application/json')
            self.assertEqual(r.status_code, 403, nombre)
            self.assertEqual(r['Content-Type'], 'application/json', nombre)
            self.assertIn('recárgala', r.json()['error'], nombre)
        # Con el token de la cookie (lo que manda tabla_dinamica.js) pasa la verificación
        cliente.get(reverse('tabla_dinamica'))
        token = cliente.cookies['csrftoken'].value
        r = cliente.put(reverse('editar_registro', args=[999999]), '{}', content_type='application/json',
                        HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 404)          # no existe el registro: ya no es el 403 del CSRF
        r = cliente.post(reverse('aplicar_inflacion'), '{}', content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertNotEqual(r.status_code, 403)

    # Comercial, Cuenta 4/5 y pronósticos: también piden el token CSRF (api.js, cargaLotes.js y
    # envio_seguro.js lo mandan). get_chart es GET: el CSRF no aplica, pero tampoco queda exento.
    VISTAS_CON_TOKEN = [
        'importar_bd_ventas_comercial', 'guardar_presupuesto_comercial', 'importar_crecimiento_ventas',
        'obtener_cuenta5_base', 'subir_excel_cuenta5', 'borrar_cuenta5_base',
        'obtener_cuenta5_presupuestado', 'subir_excel_cuenta5_presupuestado', 'borrar_cuenta5_presupuestado',
        'obtener_cuenta4_base', 'subir_excel_cuenta4', 'borrar_cuenta4_base',
        'obtener_cuenta4_presupuestado', 'subir_excel_cuenta4_presupuestado', 'borrar_cuenta4_presupuestado',
        'send_data',
    ]

    def test_ninguna_vista_queda_exenta_de_csrf(self):
        from django.test import Client
        from django.urls import resolve
        for nombre in self.VISTAS_CON_TOKEN + ['chart']:
            self.assertFalse(getattr(resolve(reverse(nombre)).func, 'csrf_exempt', False), nombre)
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        for nombre in self.VISTAS_CON_TOKEN:
            r = cliente.post(reverse(nombre))            # sin token: se rechaza antes de llegar a la vista
            self.assertEqual(r.status_code, 403, nombre)
            self.assertIn('recárgala', r.json()['msg'], nombre)
