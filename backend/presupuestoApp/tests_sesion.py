"""
Las vistas de presupuesto que antes no pedían sesión: sin sesión, las páginas van al
login y los datos (lecturas y escrituras) responden 401 en JSON.

    python manage.py test presupuestoApp.tests_sesion
"""
from django.test import TestCase, override_settings
from django.urls import reverse

ESTATICOS = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}

PAGINAS = (
    ('tabla_dinamica', []),
    ('vista_carga_consolidado_base', []),
)
# Lo que el navegador abre directamente en Django (una descarga, o la URL vieja del consolidado
# por área, que redirige a la pantalla del aprobado): sin sesión, al login
DESCARGAS = (
    ('exportar_excel_presupuestos', []),
    ('presupuesto_consolidado', ['gh']),
)
DATOS = (
    ('seleccionCuentasContables', []),
    ('obtener_consolidado', []),
    ('obtener_presupuestado', []),
    ('obtener_valores_filtros', []),
    ('obtener_temp_sede', ['cali']),
    ('obtener_presupuesto_aprobado_sede', ['cali']),
    ('obtener_presupuesto_consolidado', ['gh']),
)

ESCRITURAS_Y_LECTURAS = (
    ('get', 'listar_orden_cuentas', []),
    ('get', 'obtener_registros_detalle', []),
    ('put', 'editar_registro', [1]),
    ('delete', 'eliminar_registro', [1]),
    ('get', 'obtener_registros_nivel', []),
    ('put', 'renombrar_nivel', []),
    ('post', 'redistribuir_mes', []),
    ('post', 'aplicar_inflacion', []),
    ('delete', 'eliminar_nivel', []),
    ('post', 'cargar_consolidado_total_base', []),
    ('get', 'obtener_consolidado_total_base_raw', []),
    ('post', 'borrar_consolidado_total_base', []),
    ('post', 'eliminar_fila_consolidado_total_base', []),
    ('get', 'obtener_comentarios_comparativo', ['cali']),
)


@override_settings(STORAGES=ESTATICOS)
class VistasSinSesionTests(TestCase):
    def test_paginas_responden_401(self):
        for nombre, args in PAGINAS:
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 401, nombre)  # el front lleva al login

    def test_descargas_van_al_login(self):
        for nombre, args in DESCARGAS:
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login') + '?next='), nombre)

    def test_datos_responden_401(self):
        for nombre, args in DATOS:
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 401, nombre)
            self.assertEqual(r.json()['status'], 'error', nombre)

    def test_escrituras_y_lecturas_sin_sesion_responden_401(self):
        # Antes no pedían sesión (varias son csrf_exempt y modifican datos)
        for metodo, nombre, args in ESCRITURAS_Y_LECTURAS:
            url = reverse(nombre, args=args)
            if metodo == 'get':
                r = self.client.get(url)
            else:
                r = getattr(self.client, metodo)(url, '{}', content_type='application/json')
            self.assertEqual(r.status_code, 401, nombre)
            self.assertEqual(r.json()['status'], 'error', nombre)

    def test_guardar_consolidado_sin_sesion(self):
        r = self.client.post(reverse('guardar_presupuesto_consolidado', args=['gh']), '[]',
                             content_type='application/json')
        self.assertEqual(r.status_code, 401)
