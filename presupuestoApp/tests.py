"""
Pruebas del presupuesto por área (tabla vertical presupuesto_area).

    python manage.py test presupuestoApp
"""
import datetime
import io
import json
from pathlib import Path

import pandas as pd
from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from unittest import mock
from urllib.parse import unquote

from django.db.models import Sum
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import views, views_presupuesto_areas as vpa
from .models import Cuenta5Presupuestado, OrdenCuenta
from .models_presupuesto import (
    AsignacionPresupuesto, MESES, PlazoEdicionArea, PresupuestoArea, anio_elaboracion, anio_presupuesto, fecha_mes,
    filas_verticales,
)

AREA = "logistica"
# Nada de años fijos: todo se calcula a partir de la fecha de hoy.
ANIO = anio_presupuesto()


def fila(detalle, base=1000, **extra):
    """Fila horizontal como la envía la grilla."""
    return {
        "mcnzona": "001", "zonnombre": "ALMACEN TULUA", "mcnccosto": "020202",
        "responsable": "PILAR LOZANO", "mcncuenta": "513525", "ctanombre": "ACUEDUCTO",
        "mcndetalle": detalle, "sede_distribucion": 1.0, "proveedor": "EPM",
        **{m: base * i for i, m in enumerate(MESES, start=1)},
        "total": 0, "comentario": "ok", **extra,
    }


def asignar(usuario, presupuesto):
    """El área entra a su presupuesto porque lo tiene asignado (Ajustes → Asignación)."""
    return AsignacionPresupuesto.objects.create(usuario=usuario, presupuesto=presupuesto)


def total_de(f):
    return sum(f[m] for m in MESES)


class AnioAutomaticoTests(TestCase):
    def test_anio_es_el_siguiente_al_actual(self):
        hoy = timezone.localdate()
        self.assertEqual(anio_presupuesto(), hoy.year + 1)
        self.assertEqual(anio_elaboracion(), hoy.year)

    def test_cambia_solo_al_pasar_de_anio(self):
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2030, 12, 31)):
            self.assertEqual(anio_presupuesto(), 2031)
            self.assertEqual(vpa.fecha_limite_automatica(AREA), datetime.date(2030, 10, 15))
            self.assertEqual(vpa.fecha_limite_automatica("gerencia"), datetime.date(2030, 10, 8))
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2031, 1, 1)):
            self.assertEqual(anio_presupuesto(), 2032)
            self.assertEqual(vpa.fecha_limite_automatica(AREA), datetime.date(2031, 10, 15))

    def test_filas_nuevas_usan_el_anio_automatico(self):
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2030, 5, 1)):
            registros = filas_verticales([fila("A")], area=AREA, etapa="auxiliar")
        self.assertEqual({r.fecha.year for r in registros}, {2031})


def abrir_plazo(area=AREA, dias=365):
    """Deja el plazo del área abierto, para que las pruebas no dependan de la fecha de hoy."""
    PlazoEdicionArea.objects.update_or_create(
        area=area, defaults={"fecha_limite": timezone.localdate() + datetime.timedelta(days=dias)}
    )


class PlazoEdicionTests(TestCase):
    """Fecha límite configurable para el ÁREA; el aprobador no tiene fecha límite."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario_area = User.objects.create_user("PLOZANO")
        cls.aprobador = User.objects.create_user("NICOLAS")
        asignar(cls.usuario_area, AREA)

    def post_json(self, nombre, datos, *args):
        return self.client.post(reverse(nombre, args=[AREA, *args]), json.dumps(datos),
                                content_type="application/json")

    def test_sin_configurar_usa_la_automatica(self):
        self.assertEqual(vpa.fecha_limite_edicion(AREA), (vpa.fecha_limite_automatica(AREA), False))
        abrir_plazo(dias=3)
        self.assertEqual(vpa.fecha_limite_edicion(AREA),
                         (timezone.localdate() + datetime.timedelta(days=3), True))

    def test_el_ultimo_dia_todavia_se_puede_editar(self):
        abrir_plazo(dias=0)
        self.client.force_login(self.usuario_area)
        r = self.client.get(reverse("tabla_auxiliar_sede", args=[AREA]))
        self.assertEqual(r.status_code, 200)
        datos = self.client.get(reverse("api_auxiliar_sede", args=[AREA])).json()
        self.assertEqual(datos["fecha_limite"], timezone.localdate().isoformat())   # "Puedes editar hasta el …"
        self.assertFalse(datos["sin_limite"])

    def test_plazo_vencido_bloquea_al_area_en_todo(self):
        abrir_plazo(dias=-1)
        self.client.force_login(self.usuario_area)
        r = self.client.get(reverse("tabla_auxiliar_sede", args=[AREA]))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "El plazo para editar este presupuesto cerró el", status_code=403)
        r = self.client.get(reverse("api_auxiliar_sede", args=[AREA]))
        self.assertEqual(r.status_code, 403)
        self.assertIn("cerró", r.json()["msg"])
        r = self.post_json("guardar_temp_sede", [fila("A")])
        self.assertEqual(r.status_code, 403)
        self.assertIn("cerró", r.json()["message"])
        self.assertEqual(self.client.post(reverse("cargar_base_sede", args=[AREA])).status_code, 403)
        PresupuestoArea.objects.bulk_create(filas_verticales([fila("A")], area=AREA, etapa="auxiliar"))
        r = self.client.post(reverse("subir_presupuesto_sede", args=[AREA]))
        self.assertEqual(r.status_code, 403)
        self.assertIn("cerró", r.json()["msg"])
        self.assertFalse(PresupuestoArea.objects.filter(etapa="proyectado").exists())

    def test_aprobador_no_tiene_fecha_limite(self):
        abrir_plazo(dias=-30)
        self.client.force_login(self.aprobador)
        r = self.client.get(reverse("tabla_auxiliar_sede", args=[AREA]))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self.client.get(reverse("api_auxiliar_sede", args=[AREA])).json()["sin_limite"])
        self.assertIn("sin fecha límite", pantalla_area("AuxiliarSede.jsx"))
        self.assertEqual(self.post_json("guardar_temp_sede", [fila("A")]).json()["status"], "ok")
        self.assertEqual(self.client.post(reverse("subir_presupuesto_sede", args=[AREA])).status_code, 200)
        r = self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        self.assertTrue(r.json()["success"], r.content)

    def test_aprobar_no_depende_de_ninguna_fecha(self):
        PresupuestoArea.objects.bulk_create(
            filas_verticales([fila("A")], area=AREA, etapa="proyectado", version=1))
        self.client.force_login(self.aprobador)
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2099, 12, 31)):
            r = self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        self.assertTrue(r.json()["success"], r.content)

    # ── Pantalla de ajustes ──
    def test_ajustes_solo_aprobador(self):
        self.client.force_login(self.usuario_area)
        self.assertEqual(self.client.get(reverse("ajustes_plazos_edicion")).status_code, 403)
        # La página es de React (solo GET); los datos y el guardado van por el API
        self.assertEqual(self.client.post(reverse("ajustes_plazos_edicion"), {}).status_code, 405)
        self.assertEqual(self.client.get(reverse("api_plazos_edicion")).status_code, 403)
        self.assertEqual(self.client.post(reverse("api_plazos_edicion"), {}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("api_plazos_edicion")).status_code, 401)
        self.assertFalse(PlazoEdicionArea.objects.exists())

    def test_ajustes_guardar_y_quitar(self):
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("ajustes_plazos_edicion")).status_code, 200)
        r = self.client.get(reverse("api_plazos_edicion"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["filas"]), 14)

        fecha = timezone.localdate() + datetime.timedelta(days=10)
        datos = {f"fecha_{a}": "" for a in vpa.SEDE_CONFIG}
        datos[f"fecha_{AREA}"] = fecha.isoformat()
        datos["fecha_gerencia"] = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        r = self.client.post(reverse("api_plazos_edicion"), datos)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["msg"], "Plazos guardados ✅")
        self.assertEqual(PlazoEdicionArea.objects.get(area=AREA).fecha_limite, fecha)
        self.assertEqual(PlazoEdicionArea.objects.get(area=AREA).actualizado_por, "NICOLAS")

        filas = {f["area"]: f for f in r.json()["filas"]}
        self.assertTrue(filas[AREA]["abierto"])
        self.assertEqual(filas[AREA]["dias"], 10)
        self.assertEqual(filas[AREA]["configurada"], fecha.isoformat())
        self.assertFalse(filas["gerencia"]["abierto"])
        self.assertIsNone(filas["tecnologia"]["configurada"])

        datos[f"fecha_{AREA}"] = ""                       # vacío -> vuelve a la automática
        self.client.post(reverse("api_plazos_edicion"), datos)
        self.assertFalse(PlazoEdicionArea.objects.filter(area=AREA).exists())
        self.assertTrue(PlazoEdicionArea.objects.filter(area="gerencia").exists())

    def test_ajustes_fecha_invalida_no_guarda_nada(self):
        self.client.force_login(self.aprobador)
        datos = {f"fecha_{a}": "" for a in vpa.SEDE_CONFIG}
        datos[f"fecha_{AREA}"] = "2026-02-30"
        datos["fecha_gerencia"] = "2026-12-01"
        r = self.client.post(reverse("api_plazos_edicion"), datos)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])
        self.assertTrue(any("fecha inválida" in e for e in r.json()["errores"]))
        self.assertFalse(PlazoEdicionArea.objects.exists())


class ConversionTests(TestCase):
    def test_horizontal_a_vertical_y_de_vuelta(self):
        filas = [fila("A", 100), fila("B", 7)]
        PresupuestoArea.objects.bulk_create(filas_verticales(filas, area=AREA, etapa="auxiliar"))

        self.assertEqual(PresupuestoArea.objects.count(), 24)
        fechas = list(
            PresupuestoArea.objects.filter(linea=1).order_by("fecha").values_list("fecha", flat=True)
        )
        self.assertEqual(fechas, [datetime.date(ANIO, m, 1) for m in range(1, 13)])
        self.assertEqual(PresupuestoArea.objects.de(AREA, "auxiliar").cantidad_lineas(), 2)

        salida = PresupuestoArea.objects.de(AREA, "auxiliar").horizontal()
        self.assertEqual([f["mcndetalle"] for f in salida], ["A", "B"])
        for original, leida in zip(filas, salida):
            for m in MESES:
                self.assertEqual(leida[m], original[m])
            self.assertEqual(leida["total"], total_de(original))
            self.assertEqual(leida["anio"], ANIO)

    def test_anio_de_la_fila_se_respeta(self):
        PresupuestoArea.objects.bulk_create(
            filas_verticales([fila("A", anio=ANIO - 1)], area=AREA, etapa="auxiliar")
        )
        self.assertEqual(
            set(PresupuestoArea.objects.values_list("fecha__year", flat=True)), {ANIO - 1}
        )

    def test_fecha_mes(self):
        self.assertEqual(fecha_mes(ANIO, "marzo"), datetime.date(ANIO, 3, 1))
        self.assertEqual(fecha_mes(ANIO, 12), datetime.date(ANIO, 12, 1))


class FlujoAreaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario_area = User.objects.create_user("PLOZANO", password="x")
        cls.aprobador = User.objects.create_user("NICOLAS", password="x")
        cls.intruso = User.objects.create_user("OTRO", password="x")
        asignar(cls.usuario_area, AREA)
        abrir_plazo()

    def post_json(self, url, datos):
        return self.client.post(url, json.dumps(datos), content_type="application/json")

    def guardar_borrador(self, filas):
        self.client.force_login(self.usuario_area)
        r = self.post_json(reverse("guardar_temp_sede", args=[AREA]), filas)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    # ── Área ──
    def test_guardar_y_leer_borrador(self):
        filas = [fila("A", 10), fila("B", 3)]
        filas[1]["enero"] = ""         # vacío -> 0
        filas[1]["febrero"] = "1500"   # texto numérico
        filas[1]["sede_distribucion"] = ""  # vacío -> 0
        resp = self.guardar_borrador(filas)
        self.assertEqual(resp["msg"], "2 filas guardadas ✅")

        # En la BD: vertical, 12 registros por fila, uno por mes.
        qs = PresupuestoArea.objects.de(AREA, "auxiliar")
        self.assertEqual(qs.count(), 24)
        self.assertEqual(qs.filter(linea=2, fecha=datetime.date(ANIO, 1, 1)).get().valor, 0)
        self.assertEqual(qs.filter(linea=2, fecha=datetime.date(ANIO, 2, 1)).get().valor, 1500)
        self.assertEqual(qs.filter(linea=1).first().zonnombre, "ALMACEN TULUA")
        self.assertEqual(set(qs.filter(linea=2).values_list("sede_distribucion", flat=True)), {0})

        # La API devuelve horizontal, con los nombres nuevos y el total.
        datos = self.client.get(reverse("obtener_temp_sede", args=[AREA])).json()
        self.assertEqual(len(datos), 2)
        a, b = datos
        for campo in ("mcnzona", "zonnombre", "mcnccosto", "mcncuenta", "ctanombre", "mcndetalle"):
            self.assertIn(campo, a)
        for viejo in ("centro_tra", "nombre_cen", "codcosto", "cuenta", "cuenta_mayor", "detalle_cuenta"):
            self.assertNotIn(viejo, a)
        self.assertEqual(a["mcncuenta"], 513525)
        self.assertEqual(a["total"], total_de(filas[0]))
        self.assertEqual(b["enero"], 0)
        self.assertEqual(b["febrero"], 1500)
        self.assertEqual(b["total"], 1500 + sum(3 * i for i in range(3, 13)))

    def test_guardar_reemplaza_y_conserva_el_anio(self):
        self.guardar_borrador([fila("A")])
        leidas = self.client.get(reverse("obtener_temp_sede", args=[AREA])).json()
        leidas[0]["anio"] = ANIO - 1           # p. ej. una fila existente de otro año
        leidas[0]["marzo"] = 99
        self.guardar_borrador(leidas + [fila("nueva")])

        qs = PresupuestoArea.objects.de(AREA, "auxiliar")
        self.assertEqual(qs.count(), 24)
        self.assertEqual(qs.filter(linea=1).values_list("fecha__year", flat=True).distinct().get(), ANIO - 1)
        self.assertEqual(qs.filter(linea=2).values_list("fecha__year", flat=True).distinct().get(), ANIO)
        self.assertEqual(qs.get(linea=1, fecha=datetime.date(ANIO - 1, 3, 1)).valor, 99)

    def test_guardar_no_toca_otras_areas(self):
        PresupuestoArea.objects.bulk_create(filas_verticales([fila("X")], area="tecnologia", etapa="auxiliar"))
        self.guardar_borrador([])
        self.assertEqual(PresupuestoArea.objects.filter(area="tecnologia").count(), 12)

    def test_permisos(self):
        self.client.force_login(self.intruso)
        r = self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("A")])
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.get(reverse("tabla_auxiliar_sede", args=[AREA])).status_code, 403)
        self.assertFalse(PresupuestoArea.objects.exists())

    def test_pantallas_renderizan(self):
        self.guardar_borrador([fila("A")])
        self.assertEqual(self.client.get(reverse("tabla_auxiliar_sede", args=[AREA])).status_code, 200)
        self.assertEqual(self.client.get(reverse("presupuesto_aprobado_sede", args=[AREA])).status_code, 200)

    # ── Versiones ──
    def subir(self):
        self.client.force_login(self.usuario_area)
        r = self.client.post(reverse("subir_presupuesto_sede", args=[AREA]))
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()["version"]

    def test_subir_crea_version_con_mismas_fechas(self):
        self.guardar_borrador([fila("A"), fila("B"), fila("C")])
        self.assertEqual(self.subir(), 1)
        self.assertEqual(self.subir(), 2)

        v1 = PresupuestoArea.objects.de(AREA, "proyectado").filter(version=1)
        self.assertEqual(v1.count(), 36)
        self.assertEqual(set(v1.values_list("fecha_version", flat=True)), {timezone.localdate()})
        self.assertEqual(
            sorted(set(v1.values_list("fecha", flat=True))),
            [datetime.date(ANIO, m, 1) for m in range(1, 13)],
        )

        # El resumen de versiones cuenta filas de la grilla, no registros mensuales.
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("presupuesto_sede", args=[AREA])).status_code, 200)
        versiones = self.client.get(reverse("api_revision_sede", args=[AREA])).json()["versiones"]
        self.assertEqual([v["filas"] for v in versiones], [3, 3])
        self.assertEqual(versiones[0]["fecha"], timezone.localdate().isoformat())

    def test_subir_sin_datos(self):
        self.client.force_login(self.usuario_area)
        r = self.client.post(reverse("subir_presupuesto_sede", args=[AREA]))
        self.assertEqual(r.status_code, 400)

    def test_aprobador_edita_aprueba_y_borra(self):
        self.guardar_borrador([fila("A", 5), fila("B", 6)])
        self.subir()
        PresupuestoArea.objects.filter(version=1).update(fecha_version=datetime.date(2026, 9, 1))

        self.client.force_login(self.aprobador)
        datos = self.client.get(reverse("obtener_presupuesto_sede", args=[AREA]) + "?version=1").json()["data"]
        self.assertEqual(len(datos), 2)
        self.assertEqual(datos[0]["version"], 1)

        datos[1]["diciembre"] = 1
        r = self.post_json(reverse("guardar_version_sede", args=[AREA, 1]), datos)
        self.assertEqual(r.json()["status"], "ok")
        v1 = PresupuestoArea.objects.de(AREA, "proyectado").filter(version=1)
        self.assertEqual(set(v1.values_list("fecha_version", flat=True)), {datetime.date(2026, 9, 1)})
        self.assertEqual(v1.get(linea=2, fecha=datetime.date(ANIO, 12, 1)).valor, 1)

        r = self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        self.assertTrue(r.json()["success"], r.content)
        aprobadas = self.client.get(reverse("obtener_presupuesto_aprobado_sede", args=[AREA])).json()["data"]
        self.assertEqual([f["mcndetalle"] for f in aprobadas], ["A", "B"])
        self.assertEqual(aprobadas[1]["diciembre"], 1)
        self.assertEqual(aprobadas[0]["total"], total_de(fila("A", 5)))

        # Aprobar de nuevo reemplaza, no duplica.
        self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        self.assertEqual(PresupuestoArea.objects.de(AREA, "aprobado").count(), 24)

        r = self.post_json(reverse("borrar_presupuesto_sede", args=[AREA]), {"version": 1})
        self.assertEqual(r.json()["status"], "ok")
        self.assertFalse(PresupuestoArea.objects.filter(version=1).exists())
        self.assertEqual(PresupuestoArea.objects.de(AREA, "auxiliar").count(), 24)

    def test_area_no_puede_aprobar(self):
        self.guardar_borrador([fila("A")])
        self.subir()
        r = self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        self.assertEqual(r.status_code, 403)

    # ── Consolidado y export ──
    def test_consolidado_con_alias(self):
        self.client.force_login(self.aprobador)
        r = self.post_json(reverse("guardar_presupuesto_consolidado", args=["gh"]), [fila("GH", 2)])
        self.assertEqual(r.json()["status"], "ok")
        qs = PresupuestoArea.objects.de("gestion-humana", "aprobado")
        self.assertEqual(qs.count(), 12)
        self.assertEqual(set(qs.values_list("version", flat=True)), {1})
        datos = self.client.get(reverse("obtener_presupuesto_consolidado", args=["gh"])).json()["data"]
        self.assertEqual(datos[0]["total"], total_de(fila("GH", 2)))

    def test_exportar_excel(self):
        PresupuestoArea.objects.bulk_create(
            filas_verticales([fila("A", 1), fila("B", 2)], area=AREA, etapa="aprobado", version=1)
            + filas_verticales([fila("T", 3)], area="tecnologia", etapa="aprobado", version=2)
        )
        self.client.force_login(self.aprobador)  # la descarga pide sesión iniciada
        r = self.client.get(reverse("exportar_excel_presupuestos"))
        self.assertEqual(r.status_code, 200)
        df = pd.read_excel(io.BytesIO(r.content))
        self.assertEqual(len(df), 36)
        for col in ("origen", "linea", "zonnombre", "mcncuenta", "ctanombre", "mes", "fecha", "valor"):
            self.assertIn(col, df.columns)
        self.assertEqual(df["valor"].sum(), total_de(fila("A", 1)) + total_de(fila("B", 2)) + total_de(fila("T", 3)))
        self.assertEqual(list(df["origen"].unique()), ["Logística", "Tecnología"])  # orden de SEDE_CONFIG
        primera = df.iloc[0]
        self.assertEqual((primera["mes"], pd.Timestamp(primera["fecha"]).date()), ("enero", datetime.date(ANIO, 1, 1)))

    def test_exportar_excel_vacio(self):
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("exportar_excel_presupuestos")).status_code, 200)


class CargarPlantillaTests(TestCase):
    """cargar_base_sede lee la tabla externa plantillagastosAAAA del año que corresponda."""

    def crear_plantilla(self, anio, filas):
        tabla = f"plantillagastos{anio}"
        meses = ", ".join(f"{m} double precision" for m in MESES)
        with connection.cursor() as cur:
            cur.execute(
                f'CREATE TABLE {tabla} ("CENTRO_TRA" varchar, "NOMBRE_CEN" varchar, "CODCOSTO" varchar, '
                f'"RESPONSABLE" varchar, "CUENTA" bigint, "CUENTA MAYOR" varchar, "DETALLE CUENTA" varchar, '
                f'"SEDE  DISTRIBUCION" double precision, proveedor varchar, {meses})'
            )
            for f in filas:
                cur.execute(
                    f'INSERT INTO {tabla} VALUES ({", ".join(["%s"] * (9 + 12))})',
                    [f.get(c) for c in ("centro", "nombre", "costo", "resp", "cuenta", "cmayor", "det", "sede", "prov")]
                    + [f.get(m) for m in MESES],
                )

    def setUp(self):
        abrir_plazo()
        usuario = User.objects.create_user("PLOZANO")
        asignar(usuario, AREA)
        self.client.force_login(usuario)

    def cargar(self):
        return self.client.post(reverse("cargar_base_sede", args=[AREA]))

    def test_sin_plantillas(self):
        self.assertEqual(self.cargar().status_code, 404)

    def test_elige_la_del_anio_de_elaboracion(self):
        actual = anio_elaboracion()
        self.crear_plantilla(actual - 1, [{"resp": "PILAR LOZANO", "det": "vieja", "enero": 1}])
        self.crear_plantilla(actual, [{"resp": "PILAR LOZANO", "det": "actual", "enero": 2}])
        r = self.cargar().json()
        self.assertEqual(r["anio_plantilla"], actual)
        self.assertEqual(PresupuestoArea.objects.get(fecha__month=1).mcndetalle, "actual")

    def test_usa_la_mas_reciente_si_aun_no_existe_la_del_anio(self):
        actual = anio_elaboracion()
        self.crear_plantilla(actual - 3, [{"resp": "PILAR LOZANO", "det": "muy vieja"}])
        self.crear_plantilla(actual - 1, [{"resp": "PILAR LOZANO", "det": "reciente"}])
        self.assertEqual(self.cargar().json()["anio_plantilla"], actual - 1)
        self.assertEqual(set(PresupuestoArea.objects.values_list("mcndetalle", flat=True)), {"reciente"})

    def test_cargar_base(self):
        self.crear_plantilla(anio_elaboracion(), [
            {"centro": "001", "nombre": "ADMINISTRACIÓN", "costo": "0102", "resp": "pilar lozano",
             "cuenta": 513525, "cmayor": "ACUEDUCTO", "det": "agua", "prov": "EPM",
             **{m: i * 10 for i, m in enumerate(MESES, 1)}, "abril": 40.0},
            {"resp": "OTRO", "enero": 1},
        ])
        r = self.cargar()
        self.assertEqual(r.json()["msg"], f"1 filas cargadas desde plantilla {anio_elaboracion()} 📂")

        datos = self.client.get(reverse("obtener_temp_sede", args=[AREA])).json()
        self.assertEqual(len(datos), 1)
        f = datos[0]
        self.assertEqual(
            (f["mcnzona"], f["zonnombre"], f["mcnccosto"], f["mcncuenta"], f["ctanombre"], f["mcndetalle"]),
            ("001", "ADMINISTRACIÓN", "0102", 513525, "ACUEDUCTO", "agua"),
        )
        self.assertEqual(f["sede_distribucion"], 0)
        self.assertEqual(f["total"], sum(i * 10 for i in range(1, 13)))
        self.assertEqual(PresupuestoArea.objects.count(), 12)


class MigracionDestinosPorAreaTests(TransactionTestCase):
    """0054: los destinos pasan a ser por área. Se conservan los inequívocos
    (un destino al 100 % y una sola área en 020301); los repartos a mano se quitan."""

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_pasa_a_areas(self):
        apps = self.migrar([("presupuestoApp", "0053_destino_nomina_porcentaje")])
        Mes = apps.get_model("presupuestoApp", "PresupuestoNominaMes")
        D = apps.get_model("presupuestoApp", "DestinoNomina")
        comun = dict(tipo="sueldos", nombre="X", cuenta="510506", linea=1, fecha=datetime.date(ANIO, 1, 1), valor=10)
        Mes.objects.create(cedula="2002", area="Asistencia técnica propia", codcosto="020301", **comun)
        Mes.objects.create(cedula="3003", area="ASISTENCIA TECNICA PROPIA", codcosto="020301", **{**comun, "linea": 2})
        D.objects.create(persona="2002", destino="AT-00001", porcentaje=100)    # inequívoco: se conserva
        D.objects.create(persona="3003", destino="AT-00001", porcentaje=60)     # reparto a mano: se quita
        D.objects.create(persona="3003", destino="AT-00003", porcentaje=40)
        apps = self.migrar([("presupuestoApp", "0054_destino_nomina_por_area")])
        D = apps.get_model("presupuestoApp", "DestinoNomina")
        self.assertEqual(list(D.objects.values_list("persona", "area", "destino")),
                         [("2002", "ASISTENCIA TECNICA PROPIA", "AT-00001")])


class MigracionSegmentosComoExcelTests(TransactionTestCase):
    """0051 pasa CLIENTES/PRODUCTOR a CLIENTE/PRODUCCION, sin tocar nada más, y se revierte."""

    antes = [("presupuestoApp", "0050_codigo_costo_buga_020202")]
    despues = [("presupuestoApp", "0051_segmentos_como_en_excel")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_ida_y_vuelta(self):
        apps = self.migrar(self.antes)
        B = apps.get_model("presupuestoApp", "BdVentasComercial")
        PC = apps.get_model("presupuestoApp", "PresupuestoComercial")
        SV = apps.get_model("presupuestoApp", "PresupuestoCentroSegmentoVentas")
        comun = dict(lapso=202601, centro_de_operacion=1, nombre_centro_de_operacion="ALMACEN TULUA",
                     nombre_linea_n1="HERRAMIENTAS", valor_neto=10, valor_costo=7)
        for seg in ("CLIENTES", "PRODUCTOR", "ASOCIADO", "GENERAL"):
            B.objects.create(nombre_clase_cliente=seg, **comun)
        PC.objects.create(linea="HERRAMIENTAS", year=2027, nombre_centro_de_operacion="ALMACEN TULUA",
                          nombre_clase_cliente="CLIENTES", crecimiento_ventas=0.05)
        SV.objects.create(year=2027, mes=1, nombre_centro_operacion="ALMACEN TULUA", segmento="PRODUCTOR")
        antes = {r["id"]: r for r in B.objects.values()}

        apps = self.migrar(self.despues)
        B = apps.get_model("presupuestoApp", "BdVentasComercial")
        self.assertEqual(sorted(B.objects.values_list("nombre_clase_cliente", flat=True)),
                         ["ASOCIADO", "CLIENTE", "GENERAL", "PRODUCCION"])
        for r in B.objects.values():           # solo cambió el segmento
            self.assertEqual({k: v for k, v in r.items() if k != "nombre_clase_cliente"},
                             {k: v for k, v in antes[r["id"]].items() if k != "nombre_clase_cliente"})
        PC = apps.get_model("presupuestoApp", "PresupuestoComercial")
        self.assertEqual(PC.objects.get().nombre_clase_cliente, "CLIENTE")
        self.assertEqual(PC.objects.get().crecimiento_ventas, 0.05)
        SV = apps.get_model("presupuestoApp", "PresupuestoCentroSegmentoVentas")
        self.assertEqual(SV.objects.get().segmento, "PRODUCCION")

        apps = self.migrar(self.antes)
        B = apps.get_model("presupuestoApp", "BdVentasComercial")
        self.assertEqual(sorted(B.objects.values_list("nombre_clase_cliente", flat=True)),
                         ["ASOCIADO", "CLIENTES", "GENERAL", "PRODUCTOR"])


class MigracionCodigoCostoBugaTests(TransactionTestCase):
    """0050 cambia 020200 -> 020202 en Buga, sin tocar nada más."""

    antes = [("presupuestoApp", "0049_arl_cargo_nomina")]
    despues = [("presupuestoApp", "0050_codigo_costo_buga_020202")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_solo_cambia_el_codigo_de_buga(self):
        apps = self.migrar(self.antes)
        PA = apps.get_model("presupuestoApp", "PresupuestoArea")
        C5 = apps.get_model("presupuestoApp", "Cuenta5Presupuestado")
        base = dict(area=AREA, linea=1, fecha=datetime.date(ANIO, 1, 1), valor=1234, mcncuenta=513525,
                    ctanombre="ACUEDUCTO", mcndetalle="d", responsable="R", mcnzona="002")
        for etapa in ("auxiliar", "proyectado", "aprobado", "preaprobado"):
            PA.objects.create(etapa=etapa, version=None if etapa == "auxiliar" else 1,
                              zonnombre="ALMACEN BUGA", mcnccosto="020200", **base)
        PA.objects.create(etapa="aprobado", version=1, zonnombre=" almacen buga ", mcnccosto="020200", **base)
        PA.objects.create(etapa="aprobado", version=1, zonnombre="ALMACEN BUGA", mcnccosto="0102", **base)
        PA.objects.create(etapa="aprobado", version=1, zonnombre="ALMACEN TULUA", mcnccosto="020200", **base)
        c5 = dict(mcncuenta="513525", mcnfecha=46023, mcnvaldebi=500, zonnombre="ALMACEN BUGA", mcnccosto="020200")
        C5.objects.create(origen_area=AREA, origen_version=3, **c5)
        C5.objects.create(**c5)                                  # cargado por Excel
        C5.objects.create(origen_area="nomina", **c5)            # subido desde nómina
        antes = {r["id"]: r for r in PA.objects.values()}

        apps = self.migrar(self.despues)
        PA = apps.get_model("presupuestoApp", "PresupuestoArea")
        C5 = apps.get_model("presupuestoApp", "Cuenta5Presupuestado")
        codigo = {(r.etapa, r.zonnombre, antes[r.id]["mcnccosto"]): r.mcnccosto for r in PA.objects.all()}
        self.assertEqual(codigo, {
            ("auxiliar", "ALMACEN BUGA", "020200"): "020202",
            ("proyectado", "ALMACEN BUGA", "020200"): "020202",
            ("aprobado", "ALMACEN BUGA", "020200"): "020202",
            ("preaprobado", "ALMACEN BUGA", "020200"): "020200",   # copia de auditoría: intocable
            ("aprobado", " almacen buga ", "020200"): "020202",
            ("aprobado", "ALMACEN BUGA", "0102"): "0102",           # otro código: no se toca
            ("aprobado", "ALMACEN TULUA", "020200"): "020200",      # otro centro: no se toca
        })
        # Ningún otro campo cambió.
        for r in PA.objects.values():
            self.assertEqual({k: v for k, v in r.items() if k != "mcnccosto"},
                             {k: v for k, v in antes[r["id"]].items() if k != "mcnccosto"})
        self.assertEqual(dict(C5.objects.values_list("origen_area", "mcnccosto")),
                         {AREA: "020202", None: "020200", "nomina": "020200"})
        self.assertEqual(C5.objects.get(origen_area=AREA).origen_version, 3)


class MigracionVerticalTests(TransactionTestCase):
    """0030 convierte las filas horizontales en verticales sin perder datos, y se revierte."""

    antes = [("presupuestoApp", "0029_drop_tablas_legacy")]
    despues = [("presupuestoApp", "0030_presupuestoarea_vertical")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_ida_y_vuelta(self):
        SUBIDA = datetime.date(ANIO - 2, 10, 20)   # versión subida hace dos ciclos
        apps = self.migrar(self.antes)
        Viejo = apps.get_model("presupuestoApp", "PresupuestoArea")
        meses_a = {m: i * 100 for i, m in enumerate(MESES, 1)}
        meses_b = {**{m: 5 for m in MESES}, "marzo": None}
        comunes = dict(centro_tra="001", nombre_cen="ALMACEN BUGA", codcosto="020200", responsable="R",
                       cuenta=513525, cuenta_mayor="ACUEDUCTO", detalle_cuenta="d", comentario="c")
        Viejo.objects.create(area="logistica", etapa="auxiliar", **comunes, **meses_a, total=7800)
        Viejo.objects.create(area="logistica", etapa="auxiliar", **comunes, **meses_b, total=55)
        Viejo.objects.create(area="logistica", etapa="aprobado", version=3,
                             fecha=SUBIDA, **comunes, **meses_a, total=7800)

        apps = self.migrar(self.despues)
        Nuevo = apps.get_model("presupuestoApp", "PresupuestoArea")
        self.assertEqual(Nuevo.objects.count(), 36)
        aux = Nuevo.objects.filter(etapa="auxiliar")
        self.assertEqual(sorted(set(aux.values_list("linea", flat=True))), [1, 2])
        self.assertEqual(aux.get(linea=1, fecha__month=4).valor, 400)
        self.assertEqual(aux.get(linea=2, fecha__month=3).valor, 0)   # NULL -> 0
        r = aux.first()
        self.assertEqual((r.mcnzona, r.zonnombre, r.mcnccosto, r.mcncuenta, r.ctanombre, r.mcndetalle),
                         ("001", "ALMACEN BUGA", "020200", 513525, "ACUEDUCTO", "d"))
        # Versión subida en el año N -> presupuesto N+1; borrador -> año siguiente al actual.
        apr = Nuevo.objects.filter(etapa="aprobado")
        self.assertEqual(set(apr.values_list("fecha__year", flat=True)), {SUBIDA.year + 1})
        self.assertEqual(set(apr.values_list("fecha_version", flat=True)), {SUBIDA})
        self.assertEqual(set(aux.values_list("fecha__year", flat=True)), {datetime.date.today().year + 1})

        apps = self.migrar(self.antes)
        Viejo = apps.get_model("presupuestoApp", "PresupuestoArea")
        self.assertEqual(Viejo.objects.count(), 3)
        a = Viejo.objects.get(etapa="aprobado")
        self.assertEqual((a.version, a.fecha, a.total, a.abril, a.cuenta_mayor),
                         (3, SUBIDA, 7800, 400, "ACUEDUCTO"))
        self.assertEqual(sorted(Viejo.objects.filter(etapa="auxiliar").values_list("total", flat=True)), [55, 7800])


class Cuenta5EnvioTests(TestCase):
    """Subir la última versión aprobada de un área a Cuenta 5 presupuestado."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")
        cls.usuario_area = User.objects.create_user("PLOZANO")

    def setUp(self):
        self.client.force_login(self.aprobador)

    def aprobar(self, filas, version):
        PresupuestoArea.objects.filter(area=AREA, etapa="aprobado", version=version).delete()
        PresupuestoArea.objects.bulk_create(filas_verticales(
            filas, area=AREA, etapa="aprobado", version=version, fecha_version=timezone.localdate(),
        ))

    def subir(self, area=AREA):
        return self.client.post(reverse("subir_cuenta5_sede", args=[area]))

    def filas_base(self):
        a = fila("A", 100, comentario="revisar enero", responsable="")   # responsable vacío -> el del área
        a["febrero"] = 0                                                  # los meses en 0 no se suben
        b = fila("B", 10, responsable="OTRA PERSONA", comentario="")
        b["marzo"] = -500                                                 # negativo -> crédito
        sin_cuenta = fila("sin cuenta", 1, mcncuenta=0)
        return [a, b, sin_cuenta]

    def test_estado_sin_aprobar_y_no_permite_subir(self):
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "sin_aprobar")
        r = self.subir()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["estado"]["estado"], "sin_aprobar")
        self.assertFalse(Cuenta5Presupuestado.objects.exists())

    def test_permisos_y_metodo(self):
        self.aprobar([fila("A")], 1)
        self.client.force_login(self.usuario_area)
        self.assertEqual(self.subir().status_code, 403)
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("subir_cuenta5_sede", args=[AREA])).status_code, 405)
        self.assertEqual(self.subir("no-existe").status_code, 404)

    def test_sube_la_ultima_version_aprobada(self):
        self.aprobar([fila("vieja", 999)], 1)
        self.aprobar(self.filas_base(), 2)
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "pendiente")

        r = self.subir()
        self.assertEqual(r.status_code, 200, r.content)
        datos = r.json()
        self.assertTrue(datos["success"])
        self.assertEqual(datos["registros"], 11 + 12)     # A sin febrero + B completo
        self.assertEqual(datos["sin_cuenta"], 1)
        self.assertEqual(datos["estado"]["estado"], "subido")
        self.assertEqual(datos["estado"]["version_subida"], 2)

        qs = Cuenta5Presupuestado.objects.filter(origen_area=AREA)
        self.assertFalse(qs.filter(mcndetalle="vieja").exists())
        self.assertEqual(set(qs.values_list("origen_version", flat=True)), {2})

        enero_a = qs.get(mcndetalle="A", mcnfecha=vpa._serial_excel(datetime.date(ANIO, 1, 1)))
        self.assertEqual(views.excel_serial_to_date(enero_a.mcnfecha), f"{ANIO}-01-01")
        self.assertEqual((enero_a.mcnvaldebi, enero_a.mcnvalcred), (100.0, 0.0))
        self.assertEqual(enero_a.mcncuenta, "513525")
        self.assertEqual((enero_a.mcnccosto, enero_a.mcnzona, enero_a.zonnombre, enero_a.ctanombre),
                         ("020202", "001", "ALMACEN TULUA", "ACUEDUCTO"))
        self.assertIsNone(enero_a.vinnombre)          # no se llena desde presupuesto_area
        self.assertEqual(enero_a.comentario, "revisar enero")
        self.assertEqual(enero_a.responsable, "PILAR LOZANO")          # el del área
        self.assertEqual(qs.filter(mcndetalle="B").first().responsable, "OTRA PERSONA")
        self.assertIsNone(qs.filter(mcndetalle="B").first().comentario)

        marzo_b = qs.get(mcndetalle="B", mcnfecha=vpa._serial_excel(datetime.date(ANIO, 3, 1)))
        self.assertEqual((marzo_b.mcnvaldebi, marzo_b.mcnvalcred), (0.0, 500.0))

        aprobado = PresupuestoArea.objects.de(AREA, "aprobado").filter(version=2).exclude(mcncuenta=0)
        total_aprobado = sum(aprobado.values_list("valor", flat=True))
        total_c5 = sum(d - c for d, c in qs.values_list("mcnvaldebi", "mcnvalcred"))
        self.assertEqual(total_c5, total_aprobado)

    def test_volver_a_subir_reemplaza_y_no_toca_lo_cargado_por_excel(self):
        Cuenta5Presupuestado.objects.create(mcncuenta="510506", mcnvaldebi=7, mcnfecha=46023)
        self.aprobar(self.filas_base(), 1)
        self.subir()
        r = self.subir().json()
        self.assertEqual(r["reemplazados"], 23)
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area=AREA).count(), 23)
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area__isnull=True).count(), 1)

    def test_detecta_desactualizado(self):
        self.aprobar(self.filas_base(), 1)
        self.subir()
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "subido")

        # Re-aprobada la MISMA versión con un cambio -> desactualizado.
        cambiadas = self.filas_base()
        cambiadas[0]["enero"] = 1
        self.aprobar(cambiadas, 1)
        e = vpa.estado_cuenta5(AREA)
        self.assertEqual(e["estado"], "desactualizado")
        self.assertIn("cambió", e["detalle"])

        # Nueva versión aprobada -> desactualizado y lo dice.
        self.aprobar(self.filas_base(), 2)
        e = vpa.estado_cuenta5(AREA)
        self.assertEqual(e["estado"], "desactualizado")
        self.assertIn("v1", e["detalle"])
        self.assertIn("v2", e["detalle"])
        self.subir()
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "subido")

        # Si se borra lo subido (p. ej. "borrar cuenta 5"), vuelve a pendiente.
        Cuenta5Presupuestado.objects.all().delete()
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "pendiente")

    def test_entra_al_consolidado_presupuestado(self):
        self.aprobar([fila("A", 100)], 1)
        self.subir()
        resultado = views.calcular_movimientos("presupuestado", "total")
        self.assertTrue(resultado["success"], resultado)
        enero = sum(reg["meses"].get("Enero", 0) for reg in resultado["data"].values())
        self.assertEqual(enero, 100)
        diciembre = sum(reg["meses"].get("Diciembre", 0) for reg in resultado["data"].values())
        self.assertEqual(diciembre, 1200)

    def test_dashboard_muestra_estado_y_boton(self):
        self.aprobar([fila("A")], 1)
        self.assertEqual(self.client.get(reverse("dashboardPresupuesto")).status_code, 200)
        r = self.client.get(reverse("api_dashboard_presupuesto"))
        self.assertEqual(r.status_code, 200)
        tarjetas = {t["clave"]: t for t in r.json()["tarjetas"]}
        self.assertEqual(len(tarjetas), 15)                     # 14 áreas + nómina
        self.assertEqual(tarjetas["nomina"]["cuenta5"]["estado"], "sin_datos")
        self.assertEqual(tarjetas[AREA]["cuenta5"]["estado"], "pendiente")
        self.assertEqual(tarjetas["tecnologia"]["cuenta5"]["estado"], "sin_aprobar")
        self.assertEqual(tarjetas[AREA]["url_subir"], reverse("subir_cuenta5_sede", args=[AREA]))
        self.assertEqual(tarjetas[AREA]["cuenta5"]["texto"], "Pendiente de subir")
        self.assertEqual(sum(t["cuenta5"]["texto"] == "Sin versión aprobada" for t in tarjetas.values()), 13)
        self.assertEqual(tarjetas["nomina"]["url_subir"], reverse("subir_cuenta5_nomina"))

    def test_pantalla_cuenta5_devuelve_comentario_y_responsable(self):
        self.aprobar([fila("A", comentario="nota")], 1)
        self.subir()
        datos = self.client.get(reverse("obtener_cuenta5_presupuestado") + "?length=100").json()["data"]
        self.assertEqual(datos[0]["comentario"], "nota")
        self.assertEqual(datos[0]["responsable"], "PILAR LOZANO")


class Cuenta5PresupuestadoColumnasTests(TestCase):
    # (Aquí estaba el test de {% static_v %}: ya no quedan plantillas que lo usen y se quitó.)

    def test_pantalla_cuenta5_presupuestado_muestra_comentario_y_responsable(self):
        # La pantalla es de React: sus columnas están en la configuración de TablaCuenta.jsx
        self.client.force_login(User.objects.create_user("NICOLAS"))
        self.assertEqual(self.client.get(reverse("cuenta5_presupuestado")).status_code, 200)
        config = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto"
                  / "cuentas" / "configuracion.js").read_text(encoding="utf-8")
        self.assertIn("label: 'COMENTARIO'", config)
        self.assertIn("label: 'RESPONSABLE'", config)


# ═══════════════════════════════════════════════════════════════════════
#  Nómina en vertical
# ═══════════════════════════════════════════════════════════════════════
from .models_nomina import ArlCargoNomina, CorreccionPersonaNomina, DistribucionNomina, FilaEliminadaNomina, FocoCargoInforme, FocoSinComision  # noqa: E402
from .models_nomina import (  # noqa: E402
    ConceptosNomina, ConfiguracionNomina, PresupuestoNomina, PresupuestoNominaMes,
)
from . import nomina_motor  # noqa: E402
from . import nomina_conceptos as origen_nomina  # noqa: E402


def confirmar_nomina(listo):
    ConfiguracionNomina.objects.update_or_create(pk=1, defaults={"listo": listo})

MESES_N = list(MESES)


def linea_nomina(**kw):
    datos = dict(tipo="sueldos", cedula="1001", nombre="ANA PEREZ", centro="ALMACEN TULUA",
                 area="VENTAS", cargo="ASESOR", concepto="SUELDO", cuenta="510506")
    datos.update({m: 1000 * i for i, m in enumerate(MESES_N, 1)})
    datos.update(kw)
    return PresupuestoNomina(**datos)


class NominaVerticalTests(TestCase):
    """La tabla presupuesto_nomina es vertical; PresupuestoNomina (vista) la muestra horizontal."""

    def test_guardar_crea_12_registros_con_fecha(self):
        f = linea_nomina(); f.save()
        regs = PresupuestoNominaMes.objects.filter(linea=f.pk).order_by("fecha")
        self.assertEqual(regs.count(), 12)
        self.assertEqual([r.fecha for r in regs], [datetime.date(ANIO, m, 1) for m in range(1, 13)])
        self.assertEqual([r.valor for r in regs], [1000 * i for i in range(1, 13)])
        self.assertEqual({r.cedula for r in regs}, {"1001"})
        leida = PresupuestoNomina.objects.get(pk=f.pk)
        self.assertEqual((leida.total, leida.anio), (78000, ANIO))

    def test_editar_borrar_y_operaciones_en_lote(self):
        a = linea_nomina(); a.save()
        a.marzo = -5; a.nombre = "ANA P."; a.save()
        self.assertEqual(PresupuestoNominaMes.objects.get(linea=a.pk, fecha__month=3).valor, -5)
        self.assertEqual(set(PresupuestoNominaMes.objects.filter(linea=a.pk).values_list("nombre", flat=True)),
                         {"ANA P."})

        nuevas = PresupuestoNomina.objects.bulk_create([linea_nomina(cedula=str(i)) for i in range(3)])
        self.assertEqual(len({n.pk for n in nuevas}), 3)
        for n in nuevas:
            n.enero = 1
            n.cuenta = "520506"
        PresupuestoNomina.objects.bulk_update(nuevas, MESES_N + ["total", "cuenta"])
        self.assertEqual(PresupuestoNominaMes.objects.filter(cuenta="520506").count(), 36)
        self.assertEqual(PresupuestoNominaMes.objects.filter(cuenta="520506", fecha__month=1, valor=1).count(), 3)

        suma = PresupuestoNomina.objects.aggregate(e=Sum("enero"), t=Sum("total"))
        self.assertEqual(suma["e"], 1000 + 3)

        PresupuestoNomina.objects.filter(pk__in=[n.pk for n in nuevas]).delete()
        a.delete()
        self.assertFalse(PresupuestoNominaMes.objects.exists())

    def test_json_se_conservan(self):
        f = linea_nomina(historico={"enero": 5}, excluir_de=["prima"]); f.save()
        leida = PresupuestoNomina.objects.get(pk=f.pk)
        self.assertEqual((leida.historico, leida.excluir_de), ({"enero": 5}, ["prima"]))

    def test_pantalla_guardar_edicion(self):
        linea_nomina().save()
        admin = User.objects.create_user("admin")
        self.client.force_login(admin)
        filas = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        self.assertEqual(len(filas), 1)
        filas[0]["abril"] = 999
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps(filas),
                             content_type="application/json")
        self.assertEqual(r.json()["status"], "ok", r.content)
        self.assertEqual(PresupuestoNominaMes.objects.get(linea=filas[0]["id"], fecha__month=4).valor, 999)
        self.assertEqual(self.client.get(reverse("nomina_resumen")).status_code, 200)


class Cuenta5NominaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        self.client.force_login(self.aprobador)
        confirmar_nomina(True)

    def subir(self):
        return self.client.post(reverse("subir_cuenta5_nomina"))

    def test_sin_datos(self):
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "sin_datos")
        self.assertEqual(self.subir().status_code, 400)

    def test_permisos(self):
        self.client.force_login(User.objects.create_user("OTRO"))
        self.assertEqual(self.subir().status_code, 403)
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("subir_cuenta5_nomina")).status_code, 405)

    def test_sube_con_el_mapeo_pedido(self):
        a = linea_nomina(codcosto="020202"); a.febrero = 0; a.marzo = -300; a.save()   # 0 no se sube; negativo -> crédito
        linea_nomina(cedula="2002", nombre="LUIS", cuenta="").save()      # sin cuenta: no se sube
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "pendiente")

        r = self.subir().json()
        self.assertTrue(r["success"], r)
        self.assertEqual((r["registros"], r["sin_cuenta"]), (11, 1))
        self.assertEqual(r["estado"]["estado"], "subido")

        qs = Cuenta5Presupuestado.objects.filter(origen_area="nomina")
        enero = qs.get(mcnfecha=vpa._serial_excel(datetime.date(ANIO, 1, 1)))
        self.assertEqual((enero.mcncuenta, enero.mcnccosto, enero.zonnombre, enero.mcnvincula, enero.vinnombre),
                         ("510506", "020202", "ALMACEN TULUA", "1001", "ANA PEREZ"))
        self.assertEqual((enero.mcnvaldebi, enero.mcnvalcred), (1000.0, 0.0))
        # Solo esos campos (+ la zona del almacén, para las pestañas por sede): lo demás queda vacío.
        self.assertEqual(set(qs.values_list("responsable", flat=True)), {"nomina"})
        self.assertEqual(enero.mcnzona, "001")
        for campo in ("ctanombre", "mcndetalle", "comentario"):
            self.assertIsNone(getattr(enero, campo), campo)
        marzo = qs.get(mcnfecha=vpa._serial_excel(datetime.date(ANIO, 3, 1)))
        self.assertEqual((marzo.mcnvaldebi, marzo.mcnvalcred), (0.0, 300.0))
        self.assertEqual(views.excel_serial_to_date(enero.mcnfecha), f"{ANIO}-01-01")

    def test_zona_por_almacen_y_se_ve_en_la_pestana_de_la_sede(self):
        linea_nomina(centro="ALMACEN BUGA", cuenta="51050601").save()
        linea_nomina(cedula="3", centro="", cuenta="51050602").save()          # aftosa agrupado: sin centro
        # el informe de nómina manda: ALMACEN CALI con CENTRO_TRA 004
        ConceptosNomina.objects.create(anio=ANIO, archivo="x", nombre_cen="ALMACEN CALI", centro_tra="004")
        linea_nomina(cedula="4", centro="ALMACEN CALI", cuenta="51050603").save()
        r = self.subir().json()
        self.assertEqual(r["sin_zona"], 1)
        self.assertIn("solo se ven en Total Base", r["msg"])
        zonas = dict(Cuenta5Presupuestado.objects.values_list("zonnombre", "mcnzona").distinct())
        self.assertEqual(zonas, {"ALMACEN BUGA": "002", "ALMACEN CALI": "004", None: None})
        buga = views.calcular_presupuestado("buga")["data"]
        total_buga = sum(sum(f["meses"].values()) for f in buga.values())
        self.assertEqual(total_buga, sum(1000 * i for i in range(1, 13)))
        self.assertEqual(sum(f["meses"].get("Enero", 0) for f in buga.values()), 1000)

    def test_sin_codcosto_queda_vacio(self):
        linea_nomina(codcosto="").save()
        self.subir()
        self.assertEqual(set(Cuenta5Presupuestado.objects.values_list("mcnccosto", flat=True)), {None})

    def test_reemplaza_y_detecta_cambios(self):
        Cuenta5Presupuestado.objects.create(mcncuenta="510506", mcnvaldebi=1, mcnfecha=1)   # cargado por Excel
        a = linea_nomina(); a.save()
        self.subir()
        self.assertEqual(self.subir().json()["reemplazados"], 12)
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area="nomina").count(), 12)
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area__isnull=True).count(), 1)

        a.enero = 1; a.save()
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "desactualizado")
        self.subir()
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")

    def test_no_se_mezcla_con_las_areas(self):
        linea_nomina().save()
        PresupuestoArea.objects.bulk_create(filas_verticales(
            [fila("A")], area=AREA, etapa="aprobado", version=1, fecha_version=timezone.localdate()))
        self.client.post(reverse("subir_cuenta5_sede", args=[AREA]))
        self.subir()
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area="nomina").count(), 12)
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area=AREA).count(), 12)
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "subido")

    def quitar(self):
        return self.client.post(reverse("quitar_cuenta5_nomina"))

    def test_eliminar_de_presupuesto_solo_quita_lo_de_nomina(self):
        Cuenta5Presupuestado.objects.create(mcncuenta="510506", mcnvaldebi=1, mcnfecha=1)   # cargado por Excel
        Cuenta5Presupuestado.objects.create(mcncuenta="510506", mcnvaldebi=1, mcnfecha=1,
                                            origen_area=AREA)                            # de un área
        linea_nomina().save()
        self.subir()
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")

        r = self.quitar()
        self.assertEqual(r.status_code, 200, r.content)
        datos = r.json()
        self.assertTrue(datos["success"])
        self.assertEqual(datos["eliminados"], 12)
        self.assertEqual(datos["estado"]["estado"], "pendiente")
        self.assertEqual(datos["estado"]["registros_subidos"], 0)
        self.assertFalse(Cuenta5Presupuestado.objects.filter(origen_area="nomina").exists())
        self.assertEqual(Cuenta5Presupuestado.objects.count(), 2)
        # El presupuesto de nómina sigue ahí: se puede volver a subir.
        self.assertTrue(self.subir().json()["success"])

    def test_eliminar_de_presupuesto_sin_nada_subido(self):
        datos = self.quitar().json()
        self.assertTrue(datos["success"])
        self.assertEqual(datos["eliminados"], 0)

    def test_eliminar_de_presupuesto_permisos_y_metodo(self):
        self.client.force_login(User.objects.create_user("OTRO"))
        self.assertEqual(self.quitar().status_code, 403)
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("quitar_cuenta5_nomina")).status_code, 405)

    def test_tarjeta_de_nomina_tiene_boton_eliminar(self):
        self.client.force_login(User.objects.create_user("admin"))
        tarjetas = self.client.get(reverse("api_dashboard_presupuesto")).json()["tarjetas"]
        # Solo la tarjeta de nómina tiene el botón "Eliminar de presupuesto" (url_quitar).
        self.assertEqual([(t["clave"], t["url_quitar"]) for t in tarjetas if t.get("url_quitar")],
                         [("nomina", reverse("quitar_cuenta5_nomina"))])


class DestinosNominaTests(TestCase):
    """Nómina con centro de costo 020301: un destino por área de la persona (el
    reparto entre áreas sale de la distribución de nómina) antes de subirla."""

    PROPIA, CONVENIO = "ASISTENCIA TECNICA PROPIA", "ASISTENCIA TECNICA CONVENIO"

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        from .models_nomina import DestinoNomina
        self.DN = DestinoNomina
        self.client.force_login(self.aprobador)
        confirmar_nomina(True)
        linea_nomina(codcosto="020202").save()                                      # no necesita destino
        # LUIS: técnico sin distribución, todo en AT propia (sueldo + prima)
        linea_nomina(cedula="2002", nombre="LUIS TECNICO", cargo="TECNICO", area=self.PROPIA, codcosto="020301").save()
        linea_nomina(cedula="2002", nombre="LUIS TECNICO", concepto="PRIMA", area=self.PROPIA, codcosto="020301").save()
        # ARCE: repartido por la distribución de nómina: 90 % ventas, 5 % AT propia, 5 % AT convenio
        for area, codcosto, factor in (("VENTAS GASTOS DE PERSONAL", "020202", .9),
                                       (self.PROPIA, "020301", .05), (self.CONVENIO, "20301", .05)):
            linea_nomina(cedula="3003", nombre="ARCE FRANCO", area=area, codcosto=codcosto,
                         **{m: 1000 * i * factor for i, m in enumerate(MESES_N, 1)}).save()
        # Se inserta con SQL: la migración 0048 crea la columna "activa" pero el modelo no la tiene.
        from django.db import connection as conexion
        with conexion.cursor() as cur:
            columnas = {c.name for c in conexion.introspection.get_table_description(cur, "distribucion_nomina")}
            extra = ", activa" if "activa" in columnas else ""
            for area, pct in (("VENTAS GASTOS DE PERSONAL", 90), (self.PROPIA, 5), (self.CONVENIO, 5)):
                cur.execute(f"INSERT INTO distribucion_nomina (cedula, centro, area, porcentaje, actualizado, "
                            f"actualizado_por{extra}) VALUES (%s, %s, %s, %s, NOW(), ''{', TRUE' if extra else ''})",
                            ["3003", "ALMACEN TULUA", area, pct])

    def subir(self):
        return self.client.post(reverse("subir_cuenta5_nomina"))

    def asignar(self, *asignaciones):
        """asignaciones: (persona, área, destino)."""
        datos = {f"destino::{p}||{a}": d for p, a, d in asignaciones}
        return self.client.post(reverse("api_destinos_nomina"), datos, content_type="application/json")

    def asignar_todo(self):
        return self.asignar(("2002", self.PROPIA, "AT-00001"), ("3003", self.PROPIA, "AT-00002"),
                            ("3003", self.CONVENIO, "at-00003"))                 # minúsculas: se normaliza

    def test_partes_salen_de_la_distribucion(self):
        from .destinos_nomina import personas_020301
        personas = {p["persona"]: p for p in personas_020301()}
        self.assertEqual(set(personas), {"2002", "3003"})                       # 1001 es 020202
        self.assertEqual([(x["area"], x["porcentaje"]) for x in personas["2002"]["partes"]], [(self.PROPIA, None)])
        self.assertEqual([(x["area"], x["porcentaje"]) for x in personas["3003"]["partes"]],
                         [(self.CONVENIO, 5), (self.PROPIA, 5)])                # ventas (020202) no aparece

    def test_sin_destino_bloquea_la_subida(self):
        estado = vpa.estado_cuenta5_nomina()
        self.assertEqual((estado["estado"], estado["faltan_destinos"]), ("sin_destinos", 2))
        r = self.subir()
        self.assertEqual(r.status_code, 400)
        self.assertIn("2 persona(s) con centro de costo 020301 sin destino", r.json()["msg"])
        self.assertFalse(Cuenta5Presupuestado.objects.exists())
        # ARCE con solo una de sus dos áreas: sigue bloqueado
        self.asignar(("2002", self.PROPIA, "AT-00001"), ("3003", self.PROPIA, "AT-00002"))
        self.assertEqual(vpa.estado_cuenta5_nomina()["faltan_destinos"], 1)
        self.assertEqual(self.subir().status_code, 400)

    def test_cada_area_sube_con_su_destino(self):
        self.assertEqual(self.asignar_todo().status_code, 200)
        self.assertEqual(sorted(self.DN.objects.values_list("persona", "area", "destino")), [
            ("2002", self.PROPIA, "AT-00001"), ("3003", self.CONVENIO, "AT-00003"), ("3003", self.PROPIA, "AT-00002")])
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "pendiente")
        self.assertTrue(self.subir().json()["success"])
        qs = Cuenta5Presupuestado.objects.filter(origen_area="nomina")
        destinos = lambda **f: set(qs.filter(**f).values_list("mcndestino", flat=True))  # noqa: E731
        self.assertEqual(destinos(mcnvincula="2002"), {"AT-00001"})
        self.assertEqual(destinos(mcnvincula="3003", mcnccosto="020301"), {"AT-00002"})
        self.assertEqual(destinos(mcnvincula="3003", mcnccosto="20301"), {"AT-00003"})
        self.assertEqual(destinos(mcnvincula="3003", mcnccosto="020202"), {None})     # su parte de ventas
        self.assertEqual(destinos(mcnvincula="1001"), {None})
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")
        # Cambiar un destino deja lo subido desactualizado
        self.asignar(("3003", self.CONVENIO, "AT-00004"))
        self.assertEqual(self.DN.objects.get(persona="3003", area=self.CONVENIO).destino, "AT-00004")
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "desactualizado")

    def test_el_consolidado_los_ubica_por_destino(self):
        self.asignar_todo()                                    # AT-00001/02 propia -> 6, AT-00003 convenio -> 7
        self.subir()
        datos = views.calcular_movimientos("presupuestado", "total")["data"]
        total = sum(1000 * i for i in range(1, 13))
        self.assertAlmostEqual(sum(datos["6"]["meses"].values()), 2 * total + total * .05, delta=12)
        self.assertAlmostEqual(sum(datos["7"]["meses"].values()), total * .05, delta=12)

    def test_pantalla_de_ajustes(self):
        self.assertEqual(self.client.get(reverse("ajustes_destinos_nomina")).status_code, 200)
        r = self.client.get(reverse("api_destinos_nomina"))
        self.assertEqual(r.status_code, 200)
        d = r.json()
        personas = {p["persona"]: p for p in d["personas"]}
        self.assertEqual({p["nombre"] for p in d["personas"]}, {"LUIS TECNICO", "ARCE FRANCO"})  # ANA PEREZ no es 020301
        self.assertEqual((d["sin_destino"], len(d["personas"])), (2, 2))
        self.assertEqual(d["separador"], "||")
        self.assertIn(self.CONVENIO, [x["area_clave"] for x in personas["3003"]["partes"]])
        self.assertIn("AT-00001", [o["codigo"] for o in d["opciones"]])
        # Destino que no está en la lista: no se guarda nada
        r = self.asignar(("2002", self.PROPIA, "XX-1"), ("3003", self.PROPIA, "AT-00003"))
        self.assertEqual(r.status_code, 400)
        self.assertTrue(any("no está en la lista" in e for e in r.json()["errores"]))
        self.assertFalse(self.DN.objects.exists())
        # Solo el aprobador
        self.client.force_login(User.objects.create_user("OTRO"))
        self.assertEqual(self.client.get(reverse("ajustes_destinos_nomina")).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_destinos_nomina")).status_code, 403)
        self.assertEqual(self.asignar(("2002", self.PROPIA, "AT-00001")).status_code, 403)
        self.assertFalse(self.DN.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(reverse("api_destinos_nomina")).status_code, 401)

    def test_tarjeta_muestra_enlace_a_ajustes(self):
        self.client.force_login(User.objects.create_user("admin"))
        r = self.client.get(reverse("api_dashboard_presupuesto"))
        tarjeta = {t["clave"]: t for t in r.json()["tarjetas"]}["nomina"]
        self.assertEqual(tarjeta["cuenta5"]["texto"], "Faltan destinos")
        self.assertEqual(tarjeta["url_destinos"], reverse("ajustes_destinos_nomina"))


class ParametrosDecimalesTests(TestCase):
    """Los parámetros de nómina se escriben con coma o con punto decimal: '7,44' es 7,44 %
    (antes el campo numérico del navegador botaba la coma y se guardaba 744)."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        self.Params = ParametrosPresupuestos
        self.Params.objects.create(id=1, incremento_comisiones=5, salario_minimo=1423500)
        self.client.force_login(User.objects.create_user("admin"))

    def guardar(self, **campos):
        return self.client.post(reverse("presupuestoNomina"), campos, HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_leer_parametro(self):
        from .views_nomina import leer_parametro
        casos = {"7,44": 7.44, "7.44": 7.44, " 7,44 % ": 7.44, "12": 12, "0,5": 0.5, "": None, None: None,
                 "1.423.500": 1423500, "1,423,500": 1423500, "1423500": 1423500,
                 "1.423.500,50": 1423500.5, "1,423,500.50": 1423500.5, "$ 200.000,00": 200000}
        for crudo, esperado in casos.items():
            with self.subTest(crudo=crudo):
                self.assertEqual(leer_parametro(crudo), esperado)
        with self.assertRaises(ValueError):
            leer_parametro("abc")

    def test_guarda_con_coma_y_calcula_comisiones(self):
        r = self.guardar(incrementoComisiones="7,44", salarioMinimo="1.423.500", incrementoIPC="5")
        self.assertEqual(r.json()["status"], "ok")
        params = self.Params.objects.get(id=1)
        self.assertEqual((params.incremento_comisiones, params.salario_minimo, params.incremento_ipc),
                         (7.44, 1423500, 5))
        p = nomina_motor.Parametros.cargar()
        fila = PresupuestoNomina(tipo="comisiones", historico={"enero": 1000000, "febrero": 2000000})
        nomina_motor.aplicar_formula(fila, nomina_motor.CONCEPTOS["comisiones"], p)
        self.assertAlmostEqual(fila.enero, 1074400)
        self.assertAlmostEqual(fila.diciembre, 1611600)        # promedio (1.074.400 + 2.148.800) / 2
        # la pantalla lo muestra como se escribió, en un campo de texto (no numérico)
        parametros = tablero_nomina(self.client)["parametros"]
        self.assertEqual((parametros["incrementoComisiones"], parametros["salarioMinimo"]), ("7,44", "1423500"))
        jsx = pantalla_nomina("TableroNomina.jsx")
        self.assertIn("{ nombre: 'incrementoComisiones'", jsx)
        self.assertIn('type="text" id={c.nombre} name={c.nombre} inputMode="decimal"', jsx)

    def test_rechaza_valores_imposibles_sin_guardar_nada(self):
        for campos, mensaje in ((dict(incrementoComisiones="744", incrementoIPC="6"), "demasiado alto"),
                                (dict(incrementoComisiones="abc", incrementoIPC="6"), "no es un número"),
                                (dict(incrementoComisiones="-3", incrementoIPC="6"), "negativo")):
            with self.subTest(campos=campos):
                r = self.guardar(**campos)
                self.assertEqual(r.status_code, 400)
                self.assertIn(mensaje, r.json()["msg"])
                params = self.Params.objects.get(id=1)
                self.assertEqual((params.incremento_comisiones, params.incremento_ipc), (5, None))
        self.assertIn("7,44", self.guardar(incrementoComisiones="744").json()["msg"])   # sugiere el valor


class ComisionesManualesSiguenElPorcentajeTests(TestCase):
    """Con 8 % → 7,44 % el total de comisiones casi no bajaba porque las filas MANUALES
    conservaban su valor. Ahora sus valores se toman como ya incrementados con el
    porcentaje vigente y se ajustan por (1 + nuevo) / (1 + anterior), como las calculadas."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, incremento_comisiones=8, incremento_salarial=10)
        self.client.force_login(User.objects.create_user("admin"))
        p = nomina_motor.Parametros.cargar()
        c = nomina_motor.CONCEPTOS["comisiones"]
        calculada = PresupuestoNomina(tipo="comisiones", origen="sistema", clave="1#0", cedula="1", nombre="A",
                                      historico={"enero": 1000000})
        nomina_motor.aplicar_formula(calculada, c, p)
        calculada.save()
        meses = {m: 4000000 for m in nomina_motor.MESES}
        meses["enero"] = 0                                         # un mes en 0 sigue en 0
        for tipo, cedula in (("comisiones", "2"), ("sueldos", "3")):
            manual = PresupuestoNomina(tipo=tipo, origen="manual", cedula=cedula, nombre="B", **meses)
            manual.calcular_total()
            manual.save()

    def guardar(self, **campos):
        r = self.client.post(reverse("presupuestoNomina"), campos, HTTP_X_REQUESTED_WITH="XMLHttpRequest").json()
        self.assertEqual(r["status"], "ok", r)
        return r

    def fila(self, tipo, cedula):
        return PresupuestoNomina.objects.get(tipo=tipo, cedula=cedula)

    def total_comisiones(self):
        return sum(PresupuestoNomina.objects.filter(tipo="comisiones").values_list("total", flat=True))

    def test_todo_el_total_sigue_el_porcentaje(self):
        antes = self.total_comisiones()
        self.assertEqual(antes, 12 * 1080000 + 11 * 4000000)
        r = self.guardar(incrementoComisiones="7,44", incrementoSalarial="10")
        self.assertEqual(self.fila("comisiones", "1").total, 12 * 1074400)              # calculada
        manual = self.fila("comisiones", "2")
        self.assertEqual(manual.origen, "manual")                                       # sigue siendo manual
        self.assertEqual(manual.enero, 0)
        self.assertEqual(manual.febrero, round(4000000 * 1.0744 / 1.08))                # 3.979.259
        # el total completo baja en la misma proporción (± redondeo de pesos)
        self.assertAlmostEqual(self.total_comisiones() / antes, 1.0744 / 1.08, places=6)
        self.assertIn("Comisiones: 1 fila(s) manuales ajustadas de 8 % a 7,44 %", r["msg"])
        self.assertIn("$44.000.000 → $43.771.849", r["msg"])
        self.assertEqual(r["manuales"], 0)                                              # sin avisos pendientes

    def test_ida_y_vuelta_y_sin_cambio(self):
        self.guardar(incrementoComisiones="7,44")
        self.guardar(incrementoComisiones="7,44")                                       # igual: no se toca
        self.assertEqual(self.fila("comisiones", "2").febrero, 3979259)
        self.guardar(incrementoComisiones="8")
        self.assertAlmostEqual(self.fila("comisiones", "2").febrero, 4000000, delta=1)
        self.guardar(incrementoComisiones="")                                           # vacío = 0 %
        self.assertAlmostEqual(self.fila("comisiones", "2").febrero, 4000000 / 1.08, delta=1)

    def test_las_otras_manuales_no_cambian_y_se_avisa(self):
        r = self.guardar(incrementoComisiones="8", incrementoSalarial="12")
        self.assertEqual(self.fila("sueldos", "3").febrero, 4000000)
        self.assertIn("Sueldos: 1 fila(s) manuales por $44.000.000", r["msg"])
        self.assertEqual(r["manuales"], 1)

    def test_los_derivados_usan_las_comisiones_ajustadas(self):
        nomina_motor.ajustar_manuales(nomina_motor.Parametros(incremento_comisiones=8),
                                      nomina_motor.Parametros(incremento_comisiones=7.44))
        self.assertEqual(self.fila("comisiones", "2").febrero, 3979259)
        # sin cambio de porcentaje no hace nada
        self.assertEqual(nomina_motor.ajustar_manuales(nomina_motor.Parametros(incremento_comisiones=5),
                                                       nomina_motor.Parametros(incremento_comisiones=5)), [])

    def test_restablecer_calculo_no_incrementa_dos_veces(self):
        config = origen_nomina.ConfiguracionNomina.actual()
        config.meses_reales = 12
        config.save()
        manual = self.fila("comisiones", "2")
        datos = self.client.get(reverse("nomina_datos", args=["comisiones"])).json()["data"]
        for d in datos:
            if d["id"] == manual.pk:
                d["_recalcular"] = True
        r = self.client.post(reverse("nomina_guardar", args=["comisiones"]), json.dumps({"filas": datos}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        manual.refresh_from_db()
        self.assertEqual(manual.origen, "sistema")
        self.assertEqual((manual.enero, manual.febrero, manual.diciembre), (0, 4000000, 4000000))

    def test_vista_previa_y_excluir_filas(self):
        otra = PresupuestoNomina(tipo="comisiones", origen="manual", cedula="4", nombre="C",
                                 **{m: 1000000 for m in nomina_motor.MESES})
        otra.calcular_total()
        otra.save()
        manual = self.fila("comisiones", "2")
        previa = self.guardar(action="previa_ajuste", incrementoComisiones="7,44")
        self.assertEqual(len(previa["grupos"]), 1)
        g = previa["grupos"][0]
        self.assertEqual((g["etiqueta"], g["pct_antes_fmt"], g["pct_despues_fmt"]), ("Comisiones", "8", "7,44"))
        filas = {f["cedula"]: f for f in g["filas"]}
        self.assertEqual(set(filas), {"2", "4"})                                  # solo las manuales
        self.assertEqual((filas["2"]["total"], filas["2"]["total_nuevo"], filas["2"]["ajustar"]),
                         (44000000, 43771849, True))
        # la vista previa no guarda nada
        self.assertEqual(nomina_motor.Parametros.cargar().incremento_comisiones, 8)
        self.assertEqual(self.fila("comisiones", "2").febrero, 4000000)
        # sin cambio de porcentaje no hay nada que mostrar
        self.assertEqual(self.guardar(action="previa_ajuste", incrementoComisiones="8")["grupos"], [])

        # se guarda dejando la fila 2 sin ajustar
        r = self.guardar(incrementoComisiones="7,44", ajuste_elegido="1", no_ajustar=[str(manual.pk)])
        self.assertEqual(self.fila("comisiones", "2").febrero, 4000000)            # conserva su valor
        self.assertEqual(self.fila("comisiones", "4").febrero, round(1000000 * 1.0744 / 1.08))
        self.assertIn("1 fila(s) manuales de comisiones conservan su valor", r["msg"])
        self.assertTrue(nomina_motor.no_se_ajusta(self.fila("comisiones", "2")))

        # la elección se recuerda: en la próxima vista previa sale desmarcada y, sin
        # ventana (no_ajustar=None), tampoco se ajusta
        previa = self.guardar(action="previa_ajuste", incrementoComisiones="7")
        self.assertFalse({f["cedula"]: f for f in previa["grupos"][0]["filas"]}["2"]["ajustar"])
        self.guardar(incrementoComisiones="7")
        self.assertEqual(self.fila("comisiones", "2").febrero, 4000000)
        # volver a marcarla la ajusta y quita la marca
        self.guardar(incrementoComisiones="8", ajuste_elegido="1")
        self.assertEqual(self.fila("comisiones", "2").febrero, round(4000000 * 1.08 / 1.07))
        self.assertFalse(nomina_motor.no_se_ajusta(self.fila("comisiones", "2")))

    def test_vista_previa_valida_igual_que_guardar(self):
        r = self.client.post(reverse("presupuestoNomina"), {"action": "previa_ajuste", "incrementoComisiones": "744"},
                             HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 400)
        self.assertIn("demasiado alto", r.json()["msg"])

    def test_la_ventana_esta_en_el_tablero(self):
        jsx = pantalla_nomina("TableroNomina.jsx")
        self.assertIn('id="dlgAjuste"', jsx)
        self.assertIn("previa_ajuste", jsx)

    def test_tablero_muestra_valor_manual(self):
        conceptos = {c["slug"]: c for g in tablero_nomina(self.client)["grupos"] for c in g["conceptos"]}
        self.assertEqual(conceptos["comisiones"]["total_manual_fmt"], "44.000.000")
        self.assertIn("se ajustan cuando cambia el incremento de comisiones", pantalla_nomina("TableroNomina.jsx"))


class BonoCanastaTrimestralTests(TestCase):
    """Bono canasta trimestral: solo el cargo Director Técnico, con los meses en 0, editable."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10)
        comunes = dict(anio=timezone.localdate().year, archivo="prueba", nombre_cen="ALMACEN TULUA",
                       nomcosto="VENTAS", fecha_ingreso=datetime.date(2015, 1, 1))
        for ced, cargo in ((1, "DIRECTOR TÉCNICO"), (2, "Director Tecnico"), (3, "CAJERO"),
                           (4, "SUBDIRECTOR TECNICO")):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", nombrecar=cargo,
                                           concepto_f=2000000, **comunes, **{m: 2000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def filas(self):
        return {f.cedula: f for f in PresupuestoNomina.objects.filter(tipo="bono_canasta_trimestral")}

    def test_solo_directores_tecnicos_en_cero(self):
        filas = self.filas()
        self.assertEqual(set(filas), {"1", "2"})
        for f in filas.values():
            self.assertEqual(f.origen, "sistema")
            self.assertEqual(f.concepto, "BONO CANASTA TRIMESTRAL")
            self.assertTrue(all(getattr(f, m) == 0 for m in MESES_N))
            self.assertEqual(f.total, 0)

    def test_editable_y_se_conserva_al_recalcular(self):
        datos = self.client.get(reverse("nomina_datos", args=["bono_canasta_trimestral"])).json()["data"]
        fila = next(d for d in datos if d["cedula"] == "1")
        fila.update(marzo=350000, junio=350000, _editados=["marzo", "junio"])
        r = self.client.post(reverse("nomina_guardar", args=["bono_canasta_trimestral"]),
                             json.dumps({"filas": datos, "con_editados": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        nomina_motor.recalcular_todo()
        filas = self.filas()
        self.assertEqual((filas["1"].origen, filas["1"].marzo, filas["1"].junio, filas["1"].total),
                         ("manual", 350000, 350000, 700000))
        self.assertEqual(filas["2"].total, 0)                     # el otro sigue calculado en 0
        self.assertEqual(len(filas), 2)                           # sin duplicar al de la fila editada

    def test_aparece_en_el_tablero_y_tiene_su_tabla(self):
        conceptos = {c["etiqueta"]: c for g in tablero_nomina(self.client)["grupos"] for c in g["conceptos"]}
        self.assertEqual(conceptos["Bono canasta trimestral"]["url"],
                         reverse("nomina_tabla", args=["bono_canasta_trimestral"]))
        self.assertEqual(self.client.get(reverse("nomina_tabla", args=["bono_canasta_trimestral"])).status_code, 200)
        self.assertEqual(tabla_nomina(self.client, "bono_canasta_trimestral")["config"]["slug"], "bono_canasta_trimestral")

    def test_variantes_del_cargo(self):
        si = ["DIRECTOR TECNICO", "Director Técnico", "DIRECTORA TÉCNICA", "DIR. TECNICO", "DIR TECN.",
              "  director   técnico  ", "DIRECTOR TÉCNICO ZONA NORTE", "COORDINADOR / DIRECTOR TECNICO",
              "DIRECTOR DE TECNICA", "DIRECTOR-TECNICO", "DIRECTOR\xa0TÉCNICO"]
        no = ["SUBDIRECTOR TECNICO", "DIRECTOR DE TECNOLOGIA", "DIRECTOR COMERCIAL", "TECNICO", "", None,
              "AUXILIAR TECNICO", "DIRECTOR ADMINISTRATIVO Y TECNICO"]
        for cargo in si:
            self.assertTrue(nomina_motor.tiene_bono_canasta_trimestral(cargo), cargo)
        for cargo in no:
            self.assertFalse(nomina_motor.tiene_bono_canasta_trimestral(cargo), cargo)

    def test_al_abrir_la_tabla_se_calcula_si_nunca_se_calculo(self):
        # recién instalado: el concepto no tiene filas porque nadie ha recalculado
        PresupuestoNomina.objects.filter(tipo="bono_canasta_trimestral").delete()
        datos = self.client.get(reverse("nomina_datos", args=["bono_canasta_trimestral"])).json()["data"]
        self.assertEqual(sorted(d["cedula"] for d in datos), ["1", "2"])
        # los conceptos de los que dependen otros no se calculan solos al abrir
        self.assertEqual(nomina_motor.asegurar_calculado("cesantias"), 0)

    def test_director_que_no_esta_en_sueldos(self):
        linea_nomina(tipo="comisiones", cedula="8", nombre="DT SIN SUELDO", cargo="Directora Técnica",
                     origen="manual", centro="ALMACEN TULUA", area="VENTAS").save()
        linea_nomina(tipo="horas_extra", cedula="8", nombre="DT SIN SUELDO", cargo="Directora Técnica",
                     origen="manual", centro="ALMACEN TULUA", area="VENTAS").save()
        nomina_motor.recalcular_todo()
        filas = [f for f in PresupuestoNomina.objects.filter(tipo="bono_canasta_trimestral") if f.cedula == "8"]
        self.assertEqual(len(filas), 1)                            # una sola fila aunque esté en dos conceptos

    def test_un_director_nuevo_en_sueldos_aparece(self):
        linea_nomina(tipo="sueldos", cedula="9", nombre="NUEVO DT", cargo="DIRECTOR TECNICO", origen="manual",
                     centro="ALMACEN TULUA", area="VENTAS").save()
        nomina_motor.recalcular_todo()
        self.assertIn("9", self.filas())


class RevertirRecalculoTests(TestCase):
    """↩️ Revertir último recálculo: antes de cada recálculo se copia la nómina y
    los parámetros; revertir deja todo exactamente como estaba."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, incremento_ipc=10, salario_minimo=1423500, incremento_salarial=10)
        comunes = dict(anio=timezone.localdate().year, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       nombrecar="CAJERO", fecha_ingreso=datetime.date(2015, 1, 1), cuenta="51050601")
        for ced in (1, 2):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", concepto_f=2000000,
                                           **comunes, **{m: 2000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def foto(self):
        """Todo el presupuesto de nómina tal como está (id, tipo, persona, origen, meses)."""
        return sorted((f.pk, f.tipo, f.cedula, f.origen, f.base, f.clave, *(getattr(f, m) for m in MESES_N))
                      for f in PresupuestoNomina.objects.all())

    def post(self, nombre, *args, **datos):
        r = self.client.post(reverse(nombre, args=args), datos, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        return r

    def test_revertir_recalcular_todo_y_las_ediciones_de_despues(self):
        antes = self.foto()
        # se edita a mano y se recalcula: la edición queda, el recálculo cambia filas
        PresupuestoNomina.objects.filter(tipo="sueldos", cedula="1").update(origen="manual", base=3000000)
        intermedio = self.foto()
        self.assertEqual(self.post("nomina_recalcular_todo").status_code, 200)
        PresupuestoNomina.objects.filter(tipo="sueldos", cedula="2").update(enero=1)   # cambio de después
        self.assertNotEqual(self.foto(), intermedio)
        r = self.post("nomina_revertir_recalculo")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("Se revirtió «Recalcular todo»", r.json()["msg"])
        self.assertEqual(self.foto(), intermedio)                  # exactamente como antes del recálculo
        self.assertNotEqual(self.foto(), antes)
        # no queda otro recálculo para revertir
        self.assertFalse(r.json()["quedan"])
        r = self.post("nomina_revertir_recalculo")
        self.assertEqual(r.status_code, 400)
        self.assertIn("No hay ningún recálculo para revertir", r.json()["msg"])

    def test_revertir_guardar_parametros_vuelve_los_parametros(self):
        from .models import ParametrosPresupuestos
        antes = self.foto()
        r = self.post("presupuestoNomina", incrementoSalarial="20", incrementoIPC="10")
        self.assertEqual(r.json()["status"], "ok")
        self.assertEqual(ParametrosPresupuestos.objects.get(id=1).incremento_salarial, 20)
        self.assertNotEqual(self.foto(), antes)
        self.post("nomina_revertir_recalculo")
        self.assertEqual(ParametrosPresupuestos.objects.get(id=1).incremento_salarial, 10)
        self.assertEqual(self.foto(), antes)
        self.assertEqual(nomina_motor.Parametros.cargar().incremento_salarial, 10)

    def test_revertir_varias_veces_y_por_concepto(self):
        f0 = self.foto()
        self.post("presupuestoNomina", incrementoSalarial="15")
        f1 = self.foto()
        r = self.post("nomina_cargar", "bonificaciones_foco")
        self.assertEqual(r.status_code, 200, r.content)
        PresupuestoNomina.objects.filter(tipo="bonificaciones_foco").update(enero=7)    # para notar la diferencia
        self.post("nomina_revertir_recalculo")                    # deshace "Recalcular · Bonificaciones foco"
        self.assertEqual(self.foto(), f1)
        self.post("nomina_revertir_recalculo")                    # y luego "Guardar parámetros"
        self.assertEqual(self.foto(), f0)

    def test_solo_se_guardan_los_ultimos(self):
        from .models_nomina import RespaldoRecalculoNomina
        for _ in range(nomina_motor.RESPALDOS_A_GUARDAR + 3):
            self.post("nomina_recalcular_todo")
        self.assertEqual(RespaldoRecalculoNomina.objects.count(), nomina_motor.RESPALDOS_A_GUARDAR)
        from django.db import connection
        with connection.cursor() as c:
            c.execute("SELECT COUNT(DISTINCT respaldo_id) FROM nomina_respaldo_recalculo_lineas")
            self.assertEqual(c.fetchone()[0], nomina_motor.RESPALDOS_A_GUARDAR)

    def test_boton_en_el_tablero(self):
        jsx = pantalla_nomina("TableroNomina.jsx")
        self.assertIn('id="btnRevertir"', jsx)
        self.assertIn("No hay ningún recálculo para revertir", jsx)            # deshabilitado
        self.assertIn("Último recálculo que se puede revertir", jsx)
        self.assertIsNone(tablero_nomina(self.client)["respaldo"])
        self.post("nomina_recalcular_todo")
        self.assertEqual(tablero_nomina(self.client)["respaldo"]["motivo"], "Recalcular todo")

    def test_lo_subido_a_cuenta5_queda_desactualizado(self):
        confirmar_nomina(True)
        self.post("nomina_recalcular_todo")
        self.client.force_login(User.objects.create_user("NICOLAS"))            # aprobador: sube a Cuenta 5
        self.assertTrue(self.client.post(reverse("subir_cuenta5_nomina")).json()["success"])
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")
        # revertir es de nómina: el aprobador sin Nómina asignada no puede
        self.assertEqual(self.post("nomina_revertir_recalculo").status_code, 403)
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")
        self.client.force_login(User.objects.get(username="admin"))
        self.post("nomina_revertir_recalculo")
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "desactualizado")


class PersonaNuevaEnOtrosConceptosTests(TestCase):
    """Persona nueva en Sueldos con "crear en otros conceptos": el autoguardado la
    crea en cuanto tiene cédula; lo que se escribe después (nombre, centro, área,
    cargo) también debe llegar a esas filas, y el concepto es el habitual."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10)
        self.client.force_login(User.objects.create_user("admin"))
        # filas existentes de Ayuda de transporte con su nombre habitual
        for ced in ("1", "2"):
            linea_nomina(tipo="ayuda_transporte", cedula=ced, nombre=f"P{ced}", concepto="AUXILIO DE MOVILIZACIÓN",
                         origen="manual", centro="ALMACEN TULUA", area="VENTAS GASTOS DE PERSONAL").save()

    def guardar(self, slug, filas):
        r = self.client.post(reverse("nomina_guardar", args=[slug]),
                             json.dumps({"filas": filas, "con_editados": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def datos(self, slug):
        return self.client.get(reverse("nomina_datos", args=[slug])).json()["data"]

    def test_lo_que_se_escribe_despues_llega_a_las_filas_creadas(self):
        crear = ["ayuda_transporte", "comisiones"]
        # 1) el autoguardado manda la fila apenas tiene cédula
        self.guardar("sueldos", [{"id": None, "cedula": "17", "crear_en": crear, "excluir_de": [],
                                  "_editados": ["cedula"]}])
        creadas = {f.tipo: f for f in PresupuestoNomina.objects.filter(cedula="17").exclude(tipo="sueldos")}
        self.assertEqual(set(creadas) & set(crear), set(crear))
        self.assertEqual(creadas["ayuda_transporte"].concepto, "AUXILIO DE MOVILIZACIÓN")   # el habitual
        # 2) luego se escriben nombre, centro, área, cargo, base…
        filas = self.datos("sueldos")
        fila = next(d for d in filas if d["cedula"] == "17")
        fila.update(nombre="VACANTE - ASESOR EXTERNO CALI", centro="ALMACEN CALI", area="VENTAS GASTOS DE PERSONAL",
                    cargo="ASESOR COMERCIAL", concepto="SALARIO BASICO", base=2847701,
                    _editados=["nombre", "centro", "area", "cargo", "concepto", "base"])
        self.guardar("sueldos", filas)
        for f in PresupuestoNomina.objects.filter(cedula="17").exclude(tipo="sueldos"):
            with self.subTest(tipo=f.tipo):
                self.assertEqual((f.nombre, f.centro, f.area, f.cargo),
                                 ("VACANTE - ASESOR EXTERNO CALI", "ALMACEN CALI", "VENTAS GASTOS DE PERSONAL",
                                  "ASESOR COMERCIAL"))
        # 3) si en un concepto se cambia aparte, ya no se pisa
        filas = self.datos("comisiones")
        com = next(d for d in filas if d["cedula"] == "17")
        com.update(area="ADMINISTRACION DE PERSONAL", _editados=["area"])
        self.guardar("comisiones", filas)
        filas = self.datos("sueldos")
        fila = next(d for d in filas if d["cedula"] == "17")
        fila.update(cargo="ASESOR COMERCIAL II", area="VENTAS GASTOS DE PERSONAL", _editados=["cargo"])
        self.guardar("sueldos", filas)
        com = PresupuestoNomina.objects.get(tipo="comisiones", cedula="17")
        self.assertEqual((com.area, com.cargo), ("ADMINISTRACION DE PERSONAL", "ASESOR COMERCIAL II"))
        aux = PresupuestoNomina.objects.get(tipo="ayuda_transporte", cedula="17")
        self.assertEqual((aux.area, aux.cargo), ("VENTAS GASTOS DE PERSONAL", "ASESOR COMERCIAL II"))

    def test_repara_las_que_ya_quedaron_solo_con_la_cedula(self):
        # como quedaron antes del arreglo: solo cédula y el concepto del catálogo
        linea_nomina(tipo="sueldos", cedula="17", nombre="VACANTE - ASESOR EXTERNO CALI", centro="ALMACEN CALI",
                     area="VENTAS GASTOS DE PERSONAL", cargo="ASESOR COMERCIAL", origen="manual").save()
        rota = linea_nomina(tipo="ayuda_transporte", cedula="17", nombre="", centro="", area="", cargo="",
                            concepto="AYUDA DE TRANSPORTE", origen="manual", clave="", cuenta="",
                            **{m: 0 for m in MESES_N})
        rota.save()
        nomina_motor.recalcular_todo()
        rota.refresh_from_db()
        self.assertEqual((rota.nombre, rota.centro, rota.area, rota.cargo, rota.concepto),
                         ("VACANTE - ASESOR EXTERNO CALI", "ALMACEN CALI", "VENTAS GASTOS DE PERSONAL",
                          "ASESOR COMERCIAL", "AUXILIO DE MOVILIZACIÓN"))
        self.assertEqual(rota.historico.get("_creada_desde"),
                         PresupuestoNomina.objects.get(tipo="sueldos", cedula="17").pk)


class EliminarPersonaDeSueldosTests(TestCase):
    """Al eliminar a una persona de Sueldos (sin que le quede fila de sueldo) se
    elimina también de todos los demás conceptos; se puede revertir."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10, incremento_ipc=5)
        self.client.force_login(User.objects.create_user("admin"))
        comunes = dict(origen="manual", centro="ALMACEN TULUA", area="VENTAS GASTOS DE PERSONAL")
        for ced, nombre in (("17", "VACANTE ASESOR"), ("18", "OTRA PERSONA")):
            linea_nomina(tipo="sueldos", cedula=ced, nombre=nombre, cargo="ASESOR COMERCIAL", base=2000000, **comunes).save()
            for tipo in ("comisiones", "ayuda_transporte", "bonificaciones_foco"):
                linea_nomina(tipo=tipo, cedula=ced, nombre=nombre, **comunes).save()
        # el 18 está repartido: dos filas de sueldo
        linea_nomina(tipo="sueldos", cedula="18", nombre="OTRA PERSONA", cargo="ASESOR COMERCIAL", base=2000000,
                     origen="manual", centro="ALMACEN CALI", area="ADMINISTRACION DE PERSONAL").save()
        nomina_motor.recalcular_todo()

    def sueldos_sin(self, **filtro):
        datos = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        quitar = {f.pk for f in PresupuestoNomina.objects.filter(tipo="sueldos", **filtro)}
        return [d for d in datos if d["id"] not in quitar]

    def guardar(self, slug, filas):
        r = self.client.post(reverse("nomina_guardar", args=[slug]),
                             json.dumps({"filas": filas, "con_editados": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def tipos(self, cedula):
        return set(PresupuestoNomina.objects.filter(cedula=cedula).values_list("tipo", flat=True))

    def test_se_elimina_de_todos_los_conceptos_y_se_puede_revertir(self):
        antes = self.tipos("17")
        self.assertTrue({"sueldos", "comisiones", "ayuda_transporte", "bonificaciones_foco"} <= antes)
        r = self.guardar("sueldos", self.sueldos_sin(cedula="17"))
        self.assertEqual(self.tipos("17"), set())                       # en ningún concepto
        self.assertIn("VACANTE ASESOR se eliminó también de:", r["aviso"])
        self.assertIn("Comisiones", r["aviso"])
        self.assertTrue(self.tipos("18"))                               # los demás, intactos
        # no vuelve al recalcular
        nomina_motor.recalcular_todo()
        self.assertEqual(self.tipos("17"), set())
        # y se puede deshacer
        self.client.post(reverse("nomina_revertir_recalculo"))
        self.assertEqual(self.tipos("17"), antes)
        # sin la marca de "eliminada": vuelve a recargarse desde Conceptos normalmente
        from .models_nomina import FilaEliminadaNomina
        self.assertFalse(FilaEliminadaNomina.objects.filter(llave="17").exists())
        self.assertNotIn("17", nomina_motor.personas_retiradas())

    def test_si_le_queda_otra_fila_de_sueldo_no_se_toca(self):
        self.guardar("sueldos", self.sueldos_sin(cedula="18", centro="ALMACEN CALI"))
        self.assertEqual(PresupuestoNomina.objects.filter(tipo="sueldos", cedula="18").count(), 1)
        self.assertTrue({"comisiones", "ayuda_transporte"} <= self.tipos("18"))

    def test_eliminar_en_otro_concepto_no_afecta_a_los_demas(self):
        datos = self.client.get(reverse("nomina_datos", args=["comisiones"])).json()["data"]
        self.guardar("comisiones", [d for d in datos if d["cedula"] != "17"])
        self.assertNotIn("comisiones", self.tipos("17"))
        self.assertTrue({"sueldos", "ayuda_transporte"} <= self.tipos("17"))

    def test_la_tabla_avisa_al_confirmar(self):
        js = (Path(__file__).parent / "static/js/presupuesto_nomina.js").read_text(encoding="utf-8")
        self.assertIn("también se eliminará de TODOS los demás", js)


class PermisosPresupuestoComercialTests(TestCase):
    """Todas las páginas y peticiones del presupuesto comercial piden permiso:
    "admin" o quien tenga "Comercial (ventas)" en Ajustes → Asignación de presupuestos.
    Antes cualquiera con el link entraba (solo la portada lo verificaba)."""

    def rutas(self):
        import re
        from pathlib import Path
        urls = (Path(__file__).parent / "urls.py").read_text(encoding="utf-8")
        tramo = urls[urls.index("path('presupuesto-ventas/'"):urls.index("path('seleccion-cuentas-contables/'")]
        rutas = []
        for nombre in re.findall(r"name=['\"](\w+)['\"]", tramo):
            args = ["x"] if nombre == "estado_importar_bd_ventas_comercial" else []
            rutas.append((nombre, reverse(nombre, args=args)))
        self.assertGreaterEqual(len(rutas), 39)
        return rutas

    # Pantallas (React): solo GET; a un POST responden 405 antes de mirar la sesión
    PAGINAS = {"baseComercial", "presupuestoGeneralVentas", "presupuestoCentroVentas",
               "presupuestoCentroSegmentoVentas", "presupuestoGeneralCostos", "presupuestoCentroCostos",
               "presupuestoCentroSegmentoCostos", "vistaPresupuestoCentroSegmentoLineaCostos",
               "vistaPresupuestoCentroSegmentoLineaVentas", "vistaImportarVentas", "vistaComparativoAnual",
               "presupuestoComercial"}

    def test_sin_sesion_no_entra(self):
        for nombre, url in self.rutas():
            with self.subTest(nombre):
                r = self.client.get(url)
                if r.status_code != 405:                    # las que solo aceptan POST
                    self.assertEqual(r.status_code, 302)
                    self.assertIn("/login/", r["Location"])
                r = self.client.post(url)
                self.assertEqual(r.status_code, 405 if nombre in self.PAGINAS else 401)

    def test_sin_permiso_no_entra(self):
        self.client.force_login(User.objects.create_user("VENDEDOR"))
        for nombre, url in self.rutas():
            with self.subTest(nombre):
                self.assertIn(self.client.get(url).status_code, (403, 405))   # 405: solo POST
                r = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                if nombre in self.PAGINAS:
                    self.assertEqual(r.status_code, 405)
                    continue
                self.assertEqual(r.status_code, 403)
                self.assertIn("No tienes permisos", r.json()["msg"])

    def test_paginas_son_de_react_y_niegan_sin_permiso(self):
        self.assertTrue(self.PAGINAS <= {n for n, _ in self.rutas()})
        self.client.force_login(User.objects.create_user("VENDEDOR"))
        for nombre in self.PAGINAS:
            with self.subTest(nombre):
                r = self.client.get(reverse(nombre))
                self.assertEqual(r.status_code, 403)
                self.assertContains(r, '<meta name="estado-servidor" content="403">', status_code=403)
        self.client.force_login(User.objects.create_user("admin"))
        for nombre in self.PAGINAS:
            with self.subTest(nombre):
                self.assertContains(self.client.get(reverse(nombre)), '<meta name="estado-servidor" content="">')

    def test_admin_y_asignados_si_entran(self):
        from .models_presupuesto import AsignacionPresupuesto
        asignado = User.objects.create_user("COMERCIAL1")
        AsignacionPresupuesto.objects.create(usuario=asignado, presupuesto="comercial")
        for usuario in (User.objects.create_user("admin"), asignado):
            self.client.force_login(usuario)
            with self.subTest(usuario.username):
                self.assertEqual(self.client.get(reverse("baseComercial")).status_code, 200)
        # otra asignación (p. ej. nómina) no da permiso al comercial
        otro = User.objects.create_user("NOMINA1")
        AsignacionPresupuesto.objects.create(usuario=otro, presupuesto="nomina")
        self.client.force_login(otro)
        self.assertEqual(self.client.get(reverse("baseComercial")).status_code, 403)

    def test_las_demas_rutas_no_se_tocan(self):
        # selección de cuentas contables la usan los presupuestos por área: sin el permiso comercial
        # (solo pide sesión iniciada, no el permiso comercial)
        from . import views
        sin_comercial = User.objects.create_user("SIN_COMERCIAL")
        self.client.force_login(sin_comercial)
        with mock.patch.object(views, "CuentasContables") as cuentas:  # tabla no gestionada por Django
            cuentas.objects.values_list.return_value = []
            self.assertEqual(self.client.get(reverse("seleccionCuentasContables")).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("seleccionCuentasContables")).status_code, 401)
        self.assertTrue(hasattr(views.obtener_presupuesto_comercial, "__wrapped__"))


class DestinosComercialesTests(TestCase):
    """Ajustes → Destinos de nómina → Cargos comerciales: asesor comercial, auxiliar
    comercial y asistente técnico comercial llevan un destino VT-00001 … VT-00027."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        from .models_nomina import DestinoNomina
        self.DN = DestinoNomina
        self.client.force_login(self.aprobador)
        confirmar_nomina(True)
        linea_nomina(cedula="5001", nombre="ANA ASESORA", cargo="ASESOR COMERCIAL",
                     area="VENTAS GASTOS DE PERSONAL", codcosto="020202").save()
        linea_nomina(cedula="5002", nombre="BETO AUXILIAR", cargo="Auxiliar Comercial",
                     area="VENTAS GASTOS DE PERSONAL", codcosto="020202").save()
        linea_nomina(cedula="5003", nombre="CAMI ASISTENTE", cargo="ASISTENTE TÉCNICO COMERCIAL",
                     area="VENTAS GASTOS DE PERSONAL", codcosto="020202").save()
        # la asistente también tiene una parte en 020301: esa lleva el destino de su área
        linea_nomina(cedula="5003", nombre="CAMI ASISTENTE", cargo="ASISTENTE TÉCNICO COMERCIAL",
                     area="ASISTENCIA TECNICA PROPIA", codcosto="020301").save()
        linea_nomina(cedula="5004", nombre="DORA GERENTE", cargo="GERENTE COMERCIAL",     # no es de la lista
                     area="VENTAS GASTOS DE PERSONAL", codcosto="020202").save()
        linea_nomina(cedula="5005", nombre="EVA CERO", cargo="ASESOR COMERCIAL",          # todo en 0: no se sube
                     area="VENTAS GASTOS DE PERSONAL", codcosto="020202",
                     **{m: 0 for m in MESES_N}).save()

    def url(self):
        return reverse("api_destinos_nomina")

    def post(self, datos):
        return self.client.post(self.url(), datos, content_type="application/json")

    def asignar(self, **destinos):
        return self.post({f"comercial::{p}": d for p, d in destinos.items()})

    def test_lista_solo_los_cargos_comerciales(self):
        from .destinos_nomina import personas_comerciales
        personas = {p["persona"]: p for p in personas_comerciales()}
        self.assertEqual(set(personas), {"5001", "5002", "5003"})
        self.assertEqual(personas["5003"]["areas"], ["ASISTENCIA TECNICA PROPIA", "VENTAS GASTOS DE PERSONAL"])

    def test_opciones_vt_00001_a_vt_00027(self):
        from .destinos_nomina import opciones_destino_comercial
        codigos = [c for c, _ in opciones_destino_comercial()]
        self.assertEqual(len(codigos), 27)
        self.assertEqual((codigos[0], codigos[-1]), ("VT-00001", "VT-00027"))

    def test_pantalla(self):
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 200)
        d = r.json()
        # DORA GERENTE no es de la lista; EVA CERO está todo en 0
        self.assertEqual([p["nombre"] for p in d["comerciales"]], ["ANA ASESORA", "BETO AUXILIAR", "CAMI ASISTENTE"])
        self.assertEqual(d["prefijo_comercial"], "comercial::")
        codigos = [o["codigo"] for o in d["opciones_comercial"]]
        self.assertIn("VT-00027", codigos)
        self.assertNotIn("VT-00028", codigos)
        self.assertEqual(d["comerciales_sin_destino"], 3)
        # la sección 020301 sigue
        self.assertEqual([(p["persona"], [x["area_clave"] for x in p["partes"]]) for p in d["personas"]],
                         [("5003", ["ASISTENCIA TECNICA PROPIA"])])

    def test_guardar_y_validar(self):
        r = self.asignar(**{"5001": "vt-00005", "5002": "VT-00027"})                  # minúsculas: se normaliza
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["msg"], "Destinos guardados ✅")
        self.assertEqual(sorted(self.DN.objects.values_list("persona", "destino")),
                         [("5001", "VT-00005"), ("5002", "VT-00027")])
        self.assertEqual(r.json()["comerciales_sin_destino"], 1)
        # fuera de la lista (VT-00028 o un AT): no se guarda nada
        for malo in ("VT-00028", "AT-00001"):
            r = self.asignar(**{"5003": malo, "5001": "VT-00001"})
            self.assertEqual(r.status_code, 400)
            self.assertTrue(any("no está en la lista" in e for e in r.json()["errores"]))
        self.assertEqual(self.DN.objects.get(persona="5001").destino, "VT-00005")
        # quitar
        self.asignar(**{"5002": ""})
        self.assertFalse(self.DN.objects.filter(persona="5002").exists())

    def test_no_toca_los_destinos_de_020301(self):
        self.post({"destino::5003||ASISTENCIA TECNICA PROPIA": "AT-00001"})
        self.asignar(**{"5003": "VT-00003"})
        self.assertEqual(sorted(self.DN.objects.values_list("persona", "area", "destino")), [
            ("5003", "*CARGO COMERCIAL*", "VT-00003"), ("5003", "ASISTENCIA TECNICA PROPIA", "AT-00001")])

    def test_sube_con_el_destino_vt(self):
        self.post({"destino::5003||ASISTENCIA TECNICA PROPIA": "AT-00001"})
        # sin destinos comerciales la subida no se bloquea
        self.assertTrue(self.client.post(reverse("subir_cuenta5_nomina")).json()["success"])
        self.asignar(**{"5001": "VT-00010", "5003": "VT-00003"})
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "desactualizado")
        self.assertTrue(self.client.post(reverse("subir_cuenta5_nomina")).json()["success"])
        qs = Cuenta5Presupuestado.objects.filter(origen_area="nomina")
        destinos = lambda **f: set(qs.filter(**f).values_list("mcndestino", flat=True))  # noqa: E731
        self.assertEqual(destinos(mcnvincula="5001"), {"VT-00010"})
        self.assertEqual(destinos(mcnvincula="5002"), {None})                          # sin asignar
        self.assertEqual(destinos(mcnvincula="5003", mcnccosto="020202"), {"VT-00003"})
        self.assertEqual(destinos(mcnvincula="5003", mcnccosto="020301"), {"AT-00001"})  # el de su área
        self.assertEqual(destinos(mcnvincula="5004"), {None})                          # gerente comercial
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")


class MigracionNominaVerticalTests(TransactionTestCase):
    antes = [("presupuestoApp", "0033_plazo_edicion_area")]
    despues = [("presupuestoApp", "0034_presupuesto_nomina_vertical")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_ida_y_vuelta(self):
        self.migrar(self.antes)
        meses = ", ".join(MESES_N)
        with connection.cursor() as cur:
            for i, (tipo, marzo) in enumerate([("sueldos", 300), ("cesantias", -7)], start=1):
                valores = [i * 10 + m for m in range(1, 13)]
                valores[2] = marzo
                cur.execute(
                    f"INSERT INTO presupuesto_nomina (id, tipo, cedula, nombre, centro, area, cargo, concepto, "
                    f"cuenta, base, factor, historico, {meses}, total, origen, clave, centro_origen, "
                    f"area_origen, excluir_de, creado, actualizado, actualizado_por) VALUES "
                    f"(%s, %s, '1', 'N', 'C', 'A', 'G', 'X', '510506', 0, 1, '{{\"enero\": 1}}', "
                    f"{', '.join(['%s'] * 12)}, %s, 'sistema', 'k', '', '', '[]', now(), now(), '')",
                    [40 + i, tipo, *valores, sum(valores)],
                )
        # (SQL directo: los modelos actuales tienen columnas de migraciones posteriores)
        def uno(sql, params=()):
            with connection.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()

        self.migrar(self.despues)
        self.assertEqual(uno("SELECT COUNT(*) FROM presupuesto_nomina")[0], 24)
        self.assertEqual(uno("SELECT valor FROM presupuesto_nomina WHERE linea = 42 "
                             "AND EXTRACT(MONTH FROM fecha) = 3")[0], -7)
        tipo, marzo, historico = uno("SELECT tipo, marzo, historico FROM presupuesto_nomina_lineas WHERE id = 41")
        self.assertEqual((tipo, marzo, json.loads(historico) if isinstance(historico, str) else historico),
                         ("sueldos", 300, {"enero": 1}))
        # Las filas nuevas continúan después de los ids que ya existían.
        nueva = uno("INSERT INTO presupuesto_nomina_lineas (tipo, cedula, nombre, centro, area, cargo, "
                    "concepto, cuenta, base, factor, historico, origen, clave, centro_origen, area_origen, "
                    "excluir_de, creado, actualizado, actualizado_por, enero) VALUES ('t', '', '', '', '', '', "
                    "'', '', 0, 1, '{}', 'manual', '', '', '', '[]', now(), now(), '', 5) RETURNING id")[0]
        self.assertGreater(nueva, 42)
        uno("DELETE FROM presupuesto_nomina_lineas WHERE id = %s RETURNING id", [nueva])

        # 0035 borra la tabla de respaldo.
        self.migrar([("presupuestoApp", "0035_borrar_presupuesto_nomina_respaldo")])
        self.assertNotIn("presupuesto_nomina_respaldo", connection.introspection.table_names())
        self.assertEqual(uno("SELECT COUNT(*) FROM presupuesto_nomina")[0], 24)

        # Y todo se puede revertir: los datos vuelven a la tabla horizontal.
        self.migrar(self.antes)
        with connection.cursor() as cur:
            cur.execute("SELECT id, tipo, marzo, total FROM presupuesto_nomina ORDER BY id")
            filas = cur.fetchall()
        self.assertEqual(filas[0][:3], (41, "sueldos", 300))
        self.assertEqual(filas[1][:3], (42, "cesantias", -7))


class NominaCodcostoTests(TestCase):
    """codcosto sale de conceptos_nomina según el área (NOMCOSTO), igual que la cuenta."""

    def setUp(self):
        anio = timezone.localdate().year
        for nomcosto, codcosto, cuenta in [("VENTAS", "020202", "510506"), ("Ventas", "020202", "510506"),
                                           ("VENTAS", "999999", "510506"),        # minoritario: se ignora
                                           ("ADMINISTRACIÓN", "0102", "510510")]:
            ConceptosNomina.objects.create(anio=anio, archivo="prueba", nomcosto=nomcosto,
                                           codcosto=codcosto, cuenta=cuenta)
        self.client.force_login(User.objects.create_user("admin"))

    def guardar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps(filas),
                             content_type="application/json")
        self.assertEqual(r.json()["status"], "ok", r.content)

    def datos(self):
        return self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]

    def test_mapa_por_area(self):
        mapa = nomina_motor.mapa_codcostos()
        self.assertEqual(nomina_motor.cuenta_para(mapa, "ventas"), "020202")
        self.assertEqual(nomina_motor.cuenta_para(mapa, "Administracion"), "0102")

    def test_se_asigna_al_guardar_y_cambia_con_el_area(self):
        self.guardar([{"cedula": "1", "nombre": "ANA", "area": "VENTAS", "centro": "TULUA",
                       **{m: 10 for m in MESES_N}}])
        fila = self.datos()[0]
        self.assertEqual((fila["codcosto"], fila["cuenta"]), ("020202", "510506"))
        self.assertEqual(set(PresupuestoNominaMes.objects.values_list("codcosto", flat=True)), {"020202"})

        fila["area"] = "ADMINISTRACIÓN"
        self.guardar([fila])
        self.assertEqual(self.datos()[0]["codcosto"], "0102")

    def test_asignar_cuentas_completa_codcosto(self):
        linea_nomina(area="VENTAS", codcosto="", cuenta="").save()
        n = nomina_motor.asignar_cuentas()
        self.assertEqual(n, 1)
        self.assertEqual(PresupuestoNomina.objects.get().codcosto, "020202")

    def test_exportar_incluye_codcosto(self):
        linea_nomina(codcosto="020202").save()
        r = self.client.get(reverse("exportar_excel"))
        df = pd.read_excel(io.BytesIO(r.content))
        self.assertIn("codcosto", df.columns)


class NominaConfirmacionTests(TestCase):
    """Sin confirmar "presupuesto listo" no se puede subir la nómina a Cuenta 5."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin")
        cls.aprobador = User.objects.create_user("NICOLAS")

    def confirmar(self, listo, usuario=None):
        self.client.force_login(usuario or self.admin)
        return self.client.post(reverse("presupuestoNomina"), {"action": "confirmar_listo", "listo": "1" if listo else "0"},
                                HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_sin_confirmar_no_se_sube(self):
        linea_nomina().save()
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "sin_confirmar")
        self.client.force_login(self.aprobador)
        r = self.client.post(reverse("subir_cuenta5_nomina"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("no está confirmado", r.json()["msg"])
        self.assertFalse(Cuenta5Presupuestado.objects.exists())

        r = self.client.get(reverse("api_dashboard_presupuesto"))
        tarjeta = {t["clave"]: t for t in r.json()["tarjetas"]}["nomina"]
        self.assertEqual(tarjeta["cuenta5"]["texto"], "Sin confirmar como listo")

    def test_confirmar_y_quitar(self):
        linea_nomina().save()
        r = self.confirmar(True)
        self.assertEqual(r.json()["status"], "ok")
        config = ConfiguracionNomina.actual()
        self.assertTrue(config.listo)
        self.assertEqual(config.listo_por, "admin")
        self.assertIsNotNone(config.listo_en)
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "pendiente")

        self.client.force_login(self.aprobador)
        self.assertTrue(self.client.post(reverse("subir_cuenta5_nomina")).json()["success"])
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "subido")

        self.confirmar(False)
        config.refresh_from_db()
        self.assertEqual((config.listo, config.listo_por, config.listo_en), (False, "", None))
        self.assertEqual(vpa.estado_cuenta5_nomina()["estado"], "sin_confirmar")

    def test_pantalla_muestra_boton(self):
        self.client.force_login(self.admin)
        jsx = pantalla_nomina("TableroNomina.jsx")
        for texto in ("Confirmar presupuesto listo", "Presupuesto confirmado como listo", "Quitar confirmación"):
            self.assertIn(texto, jsx)
        self.assertFalse(tablero_nomina(self.client)["confirmacion"]["listo"])
        self.confirmar(True)
        confirmacion = tablero_nomina(self.client)["confirmacion"]
        self.assertEqual((confirmacion["listo"], confirmacion["por"]), (True, "admin"))
        self.assertRegex(confirmacion["en"], r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")

    def test_solo_usuarios_de_nomina(self):
        r = self.confirmar(True, usuario=User.objects.create_user("OTRO"))
        self.assertEqual(r.status_code, 403)
        self.assertFalse(ConfiguracionNomina.actual().listo)


# ═══════════════════════════════════════════════════════════════════════
#  URL única (/mi-presupuesto/) y asignación de presupuestos
# ═══════════════════════════════════════════════════════════════════════
class MiPresupuestoTests(TestCase):
    """Una sola URL para todos: cada usuario termina en la plantilla que tiene asignada."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user("PLOZANO")
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        abrir_plazo()
        self.url = reverse("mi_presupuesto")

    def test_sin_sesion_va_al_login_y_vuelve(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn("next=" + self.url, unquote(r["Location"]))

    def test_aprobador_va_al_dashboard(self):
        self.client.force_login(self.aprobador)
        self.assertRedirects(self.client.get(self.url), reverse("dashboardPresupuesto"),
                             fetch_redirect_response=False)
        # En `pnpm dev` la página no pasa por Django: React redirige con lo que dice el API
        self.assertEqual(self.api()["redirigir"], reverse("dashboardPresupuesto"))

    def test_un_area_abierta_entra_directo(self):
        asignar(self.usuario, AREA)
        self.client.force_login(self.usuario)
        r = self.client.get(self.url)
        self.assertRedirects(r, reverse("tabla_auxiliar_sede", args=[AREA]), fetch_redirect_response=False)
        self.assertEqual(self.client.get(r["Location"]).status_code, 200)
        self.assertEqual(self.api()["redirigir"], reverse("tabla_auxiliar_sede", args=[AREA]))

    def test_nomina_y_comercial_entran_directo(self):
        for clave, destino in (("nomina", "presupuestoNomina"), ("comercial", "baseComercial")):
            AsignacionPresupuesto.objects.filter(usuario=self.usuario).delete()
            asignar(self.usuario, clave)
            self.client.force_login(self.usuario)
            self.assertRedirects(self.client.get(self.url), reverse(destino), fetch_redirect_response=False)

    def api(self):
        r = self.client.get(reverse("api_mi_presupuesto"))
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_sin_asignacion_ve_aviso(self):
        self.client.force_login(self.usuario)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)                  # pantalla de React con el aviso
        self.assertEqual(self.api(), {"redirigir": None, "destinos": [], "nombre": "PLOZANO"})

    def test_varios_presupuestos_elige(self):
        asignar(self.usuario, AREA)
        asignar(self.usuario, "tecnologia")
        abrir_plazo("tecnologia")
        self.client.force_login(self.usuario)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        datos = self.api()
        self.assertIsNone(datos["redirigir"])
        self.assertEqual({d["url"] for d in datos["destinos"]},
                         {reverse("tabla_auxiliar_sede", args=[AREA]), reverse("tabla_auxiliar_sede", args=["tecnologia"])})
        self.assertTrue(all(d["editable"] for d in datos["destinos"]))

    def test_plazo_cerrado_no_redirige_y_ofrece_solo_consulta(self):
        asignar(self.usuario, AREA)
        abrir_plazo(dias=-1)
        self.client.force_login(self.usuario)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        datos = self.api()
        self.assertIsNone(datos["redirigir"])
        [d] = datos["destinos"]
        self.assertFalse(d["editable"])                       # "Plazo cerrado … solo consulta"
        self.assertEqual(d["url"], reverse("presupuesto_aprobado_sede", args=[AREA]))
        self.assertEqual(d["fecha_limite"], (timezone.localdate() - datetime.timedelta(days=1)).isoformat())

    def test_ignora_claves_que_ya_no_existen(self):
        AsignacionPresupuesto.objects.create(usuario=self.usuario, presupuesto="area-borrada")
        asignar(self.usuario, AREA)
        self.client.force_login(self.usuario)
        self.assertRedirects(self.client.get(self.url), reverse("tabla_auxiliar_sede", args=[AREA]),
                             fetch_redirect_response=False)


class PermisosPorAsignacionTests(TestCase):
    """La asignación es lo que da (y quita) el permiso de entrar."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user("PLOZANO")
        cls.otro = User.objects.create_user("PQUINTERO")

    def setUp(self):
        abrir_plazo()

    def test_area_sin_asignacion_no_entra_y_con_asignacion_si(self):
        url = reverse("tabla_auxiliar_sede", args=[AREA])
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(url).status_code, 403)
        a = asignar(self.usuario, AREA)
        self.assertEqual(self.client.get(url).status_code, 200)
        # Solo SU área.
        self.assertEqual(self.client.get(reverse("tabla_auxiliar_sede", args=["tecnologia"])).status_code, 403)
        a.delete()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_nomina_por_asignacion(self):
        url = reverse("presupuestoNomina")
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(url).status_code, 403)
        asignar(self.otro, "nomina")
        self.assertNotEqual(self.client.get(url).status_code, 403)

    def test_comercial_por_asignacion(self):
        url = reverse("baseComercial")
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(url).status_code, 403)
        asignar(self.otro, "comercial")
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_sigue_entrando_sin_asignacion(self):
        self.client.force_login(User.objects.create_user("admin"))
        self.assertEqual(self.client.get(reverse("baseComercial")).status_code, 200)
        self.assertEqual(self.client.get(reverse("tabla_auxiliar_sede", args=[AREA])).status_code, 200)


class PanelAsignacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")
        cls.usuario = User.objects.create_user("PLOZANO", first_name="Pilar", last_name="Lozano")
        cls.inactivo = User.objects.create_user("VIEJO", is_active=False)

    def guardar(self, **datos):
        return self.client.post(reverse("guardar_asignacion"), json.dumps(datos), content_type="application/json")

    def test_solo_el_aprobador(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("ajustes_asignaciones")).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_asignaciones")).status_code, 403)
        r = self.guardar(usuario=self.usuario.id, presupuesto=AREA, accion="asignar")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(AsignacionPresupuesto.objects.exists())

    def test_pantalla_lista_usuarios_presupuestos_y_url_unica(self):
        asignar(self.usuario, AREA)
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("ajustes_asignaciones")).status_code, 200)
        r = self.client.get(reverse("api_asignaciones"))
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(datos["url_unica"], "http://testserver" + reverse("mi_presupuesto"))
        self.assertEqual([u["username"] for u in datos["usuarios"]], ["NICOLAS", "PLOZANO"])  # sin inactivos
        self.assertTrue(next(u for u in datos["usuarios"] if u["username"] == "NICOLAS")["aprobador"])
        claves = [p["clave"] for p in datos["presupuestos"]]
        self.assertEqual(set(claves), {*vpa.SEDE_CONFIG, "nomina", "comercial"})
        self.assertEqual(datos["asignaciones"], [{"usuario": self.usuario.id, "presupuesto": AREA}])

    def test_url_unica_con_https_detras_del_proxy(self):
        self.client.force_login(self.aprobador)
        r = self.client.get(reverse("api_asignaciones"), HTTP_X_FORWARDED_PROTO="https",
                            HTTP_HOST="herramientas.up.railway.app")
        self.assertEqual(r.json()["url_unica"], "https://herramientas.up.railway.app" + reverse("mi_presupuesto"))

    def test_asignar_y_quitar(self):
        self.client.force_login(self.aprobador)
        r = self.guardar(usuario=self.usuario.id, presupuesto=AREA, accion="asignar")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["asignaciones"], [{"usuario": self.usuario.id, "presupuesto": AREA}])
        a = AsignacionPresupuesto.objects.get()
        self.assertEqual((a.usuario, a.presupuesto, a.asignado_por), (self.usuario, AREA, "NICOLAS"))

        # Repetir no duplica.
        self.guardar(usuario=self.usuario.id, presupuesto=AREA, accion="asignar")
        self.assertEqual(AsignacionPresupuesto.objects.count(), 1)

        r = self.guardar(usuario=self.usuario.id, presupuesto=AREA, accion="quitar")
        self.assertEqual(r.json()["asignaciones"], [])
        self.assertFalse(AsignacionPresupuesto.objects.exists())

    def test_datos_invalidos(self):
        self.client.force_login(self.aprobador)
        self.assertEqual(self.guardar(usuario=self.usuario.id, presupuesto="no-existe", accion="asignar").status_code, 400)
        self.assertEqual(self.guardar(usuario=self.usuario.id, presupuesto=AREA, accion="borrar").status_code, 400)
        self.assertEqual(self.guardar(usuario=999999, presupuesto=AREA, accion="asignar").status_code, 404)
        self.assertEqual(self.guardar(usuario=self.inactivo.id, presupuesto=AREA, accion="asignar").status_code, 404)
        self.assertEqual(self.guardar(usuario="x", presupuesto=AREA, accion="asignar").status_code, 404)
        self.assertEqual(self.client.get(reverse("guardar_asignacion")).status_code, 405)
        self.assertFalse(AsignacionPresupuesto.objects.exists())

    def test_link_en_el_menu_de_ajustes(self):
        # Menú de las pantallas de presupuesto (LayoutPresupuesto.jsx); ya no quedan plantillas
        menu = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "componentes" / "LayoutPresupuesto.jsx")
        self.assertIn(reverse("ajustes_asignaciones"), menu.read_text(encoding="utf-8"))


class MigracionAsignacionesTests(TransactionTestCase):
    """0037 copia a la tabla los usuarios que antes estaban fijos en el código."""

    antes = [("presupuestoApp", "0036_nomina_codcosto_y_confirmacion")]
    despues = [("presupuestoApp", "0037_asignacion_presupuesto")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_siembra_usuarios_existentes(self):
        self.migrar(self.antes)
        for nombre in ("PLOZANO", "EVALENCIA", "pquintero", "NICOLAS", "admin"):
            User.objects.create_user(nombre)
        apps = self.migrar(self.despues)
        Asignacion = apps.get_model("presupuestoApp", "AsignacionPresupuesto")
        pares = set(Asignacion.objects.values_list("usuario__username", "presupuesto"))
        self.assertEqual(pares, {
            ("PLOZANO", "logistica"),
            ("EVALENCIA", "comercial-costos"), ("EVALENCIA", "comercial"),
            ("pquintero", "nomina"),            # coincide sin importar mayúsculas
        })
        self.migrar(self.antes)                 # reversible
        self.assertNotIn("presupuesto_asignacion", connection.introspection.table_names())


# ═══════════════════════════════════════════════════════════════════════
#  Agrupación y nombres de cuentas (tabla AgrupacionCuenta)
# ═══════════════════════════════════════════════════════════════════════
def _agrupar_como_antes(cuenta, costo):
    """Copia de la lógica que había fija en views.py antes de la tabla."""
    grupos = {
        '54100207_54100211': ['54100207', '54100208', '54100209', '54100210', '54100211'],
        '541009_541033': ['541009', '541033', '54103301', '54103302'],
        '541015_541016': ['541015', '541016'],
        '511015_511016': ['511015', '511016'],
        '51109501_51109502': ['51109501', '51109502'],
    }
    exactas = {c: d for d, cs in grupos.items() for c in cs}
    if cuenta.startswith('4'):
        return cuenta
    if costo.startswith('02040'): cuenta = '5'
    if costo == '020201' and cuenta.startswith('5405'): cuenta = '5405'
    if costo == '0101': cuenta = '5105'
    if cuenta.startswith('541001'): cuenta = '541001'
    if cuenta in exactas:
        return exactas[cuenta]
    for prefijo in ('5230', '541003', '541005', '541006', '541024', '541027', '5415'):
        if cuenta.startswith(prefijo):
            return prefijo
    return cuenta


class AgrupacionMigradaTests(TestCase):
    """La migración copia las reglas del código: el resultado no cambia."""

    def test_mismo_resultado_que_las_reglas_fijas(self):
        from .agrupacion_cuentas import cargar_reglas
        reglas = cargar_reglas()
        cuentas = [
            '54100207', '54100208', '54100211', '54100212', '541009', '54103301', '541033', '541015',
            '541016', '511015', '51109501', '51109502', '5230', '523005', '52300501', '541003',
            '54100301', '541005', '54100501', '541006', '54100699', '541024', '54102401', '541027',
            '5415', '541505', '54150501', '541001', '54100101', '54100199', '541010', '541011',
            '5405', '540505', '510506', '5105', '521015', '615035', '613522', '41750201', '4175',
            '420560', '41659505', '511', '5', '54', '5410', '541', '5412', '54101201',
        ]
        costos = ['020202', '020400', '020401', '020201', '0101', '0203', 'SIN COSTO']
        for cuenta in cuentas:
            for costo in costos:
                self.assertEqual(views.aplicar_agrupaciones(cuenta, costo, reglas),
                                 _agrupar_como_antes(cuenta, costo), (cuenta, costo))

    def test_nombres_migrados(self):
        from .agrupacion_cuentas import cargar_reglas
        reglas = cargar_reglas()
        self.assertEqual(reglas.nombre('54100207_54100211'), 'Tasas Bomberil-otras')
        self.assertEqual(reglas.nombre('541001'), 'Honorarios')
        self.assertEqual(reglas.nombre('AT-00003'), 'Convenio Elanco')
        self.assertEqual(reglas.nombre('5'), 'Proyecto de Aftosa')
        self.assertIsNone(reglas.nombre('541010'))


class AgrupacionCuentasPantallaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")
        cls.area = User.objects.create_user("PLOZANO")

    def post(self, nombre, datos):
        return self.client.post(reverse(nombre), json.dumps(datos), content_type="application/json")

    def guardar(self, **datos):
        return self.post("guardar_agrupacion_cuenta", datos)

    def test_solo_el_aprobador(self):
        self.client.force_login(self.area)
        self.assertEqual(self.client.get(reverse("ajustes_agrupacion_cuentas")).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_agrupacion_cuentas")).status_code, 403)
        self.assertEqual(self.guardar(codigo="X1", nombre="x").status_code, 403)
        self.assertEqual(self.post("eliminar_agrupacion_cuenta", {"id": 1}).status_code, 403)
        self.assertEqual(self.post("vista_previa_agrupacion_cuenta", {}).status_code, 403)

    def test_pantalla_lista_las_reglas_migradas(self):
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("ajustes_agrupacion_cuentas")).status_code, 200)
        r = self.client.get(reverse("api_agrupacion_cuentas"))
        self.assertEqual(r.status_code, 200)
        filas = {f["codigo"]: f for f in r.json()["filas"]}
        self.assertEqual(filas["54100207_54100211"]["cuentas"][0], "54100207")
        self.assertEqual(filas["5230"]["prefijos"], ["5230"])
        menu = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "componentes" / "LayoutPresupuesto.jsx")
        self.assertIn(reverse("ajustes_agrupacion_cuentas"), menu.read_text(encoding="utf-8"))   # enlace en el menú

    def test_agregar_cuenta_a_un_grupo_cambia_el_consolidado(self):
        from .agrupacion_cuentas import cargar_reglas
        from .models import AgrupacionCuenta
        self.client.force_login(self.aprobador)
        self.assertEqual(views.aplicar_agrupaciones("54100212", "020202"), "54100212")
        g = AgrupacionCuenta.objects.get(codigo="54100207_54100211")
        r = self.guardar(id=g.id, codigo=g.codigo, nombre="Tasas y otras",
                         cuentas=g.cuentas + ["54100212"], prefijos=[])
        self.assertEqual(r.status_code, 200, r.content)
        reglas = cargar_reglas()
        self.assertEqual(views.aplicar_agrupaciones("54100212", "020202", reglas), "54100207_54100211")
        self.assertEqual(reglas.nombre("54100207_54100211"), "Tasas y otras")

    def test_crear_prefijo_y_eliminar(self):
        from .models import AgrupacionCuenta
        self.client.force_login(self.aprobador)
        OrdenCuenta.objects.create(mcncuenta="541010", orden=10)
        r = self.guardar(codigo="5410_SERV", nombre="Servicios", cuentas="541010, 541011", prefijos=["541045"])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["agregada_orden"])
        self.assertTrue(OrdenCuenta.objects.filter(mcncuenta="5410_SERV", visible_total=True).exists())
        self.assertEqual(views.aplicar_agrupaciones("54104501", "020202"), "5410_SERV")
        self.assertEqual(views.aplicar_agrupaciones("541011", "020202"), "5410_SERV")
        # El prefijo más largo gana sobre uno más corto de otra fila.
        self.guardar(codigo="5410_GEN", nombre="General", prefijos=["5410"])
        self.assertEqual(views.aplicar_agrupaciones("54104501", "020202"), "5410_SERV")
        self.assertEqual(views.aplicar_agrupaciones("54109999", "020202"), "5410_GEN")

        fila = AgrupacionCuenta.objects.get(codigo="5410_SERV")
        r = self.post("eliminar_agrupacion_cuenta", {"id": fila.id})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(views.aplicar_agrupaciones("541011", "020202"), "5410_GEN")

    def test_validaciones(self):
        from .models import AgrupacionCuenta
        self.client.force_login(self.aprobador)
        casos = [
            dict(codigo="", nombre="x"),
            dict(codigo="mal código", nombre="x"),
            dict(codigo="5230", nombre="duplicado"),
            dict(codigo="N1", nombre=""),
            dict(codigo="N2", nombre="x", cuentas=["41750201"]),
            dict(codigo="N3", nombre="x", prefijos=["4175"]),
            dict(codigo="N4", nombre="x", cuentas=["54100208"]),     # ya está en otra fila
            dict(codigo="N5", nombre="x", prefijos=["5230"]),        # prefijo repetido
            dict(codigo="N6", nombre="x", prefijos=["5"]),           # muy corto
            dict(codigo="N7", nombre="x", cuentas=["54a"]),
        ]
        antes = AgrupacionCuenta.objects.count()
        for caso in casos:
            r = self.guardar(**caso)
            self.assertEqual(r.status_code, 400, caso)
            self.assertTrue(r.json()["errores"], caso)
        self.assertEqual(AgrupacionCuenta.objects.count(), antes)
        g = AgrupacionCuenta.objects.get(codigo="5230")
        r = self.guardar(id=g.id, codigo="OTRO", nombre="x", prefijos=["5230"])
        self.assertEqual(r.status_code, 400)          # el código no se cambia
        self.assertEqual(self.post("eliminar_agrupacion_cuenta", {"id": 999999}).status_code, 404)

    def test_vista_previa(self):
        from .models import AgrupacionCuenta
        self.client.force_login(self.aprobador)
        for cta, nom in (("52300501", "IVA OBSEQUIOS"), ("54100208", "TASA BOMBERIL"), ("54100299", "OTRA TASA")):
            Cuenta5Presupuestado.objects.create(mcncuenta=cta, ctanombre=nom)
        g = AgrupacionCuenta.objects.get(codigo="54100207_54100211")
        r = self.post("vista_previa_agrupacion_cuenta",
                      {"id": g.id, "codigo": g.codigo, "cuentas": ["54100208"], "prefijos": ["541002"]}).json()
        por_cuenta = {f["cuenta"]: f for f in r["filas"]}
        self.assertTrue(por_cuenta["54100208"]["aqui"])
        self.assertEqual(por_cuenta["54100208"]["motivo"], "cuenta exacta")
        self.assertEqual(por_cuenta["54100299"]["motivo"], "empieza por 541002")
        self.assertNotIn("52300501", por_cuenta)
        # Una cuenta exacta de OTRA fila gana sobre el prefijo nuevo.
        r = self.post("vista_previa_agrupacion_cuenta", {"codigo": "NUEVA", "prefijos": ["5410"]}).json()
        f = {x["cuenta"]: x for x in r["filas"]}["54100208"]
        self.assertFalse(f["aqui"])
        self.assertEqual(f["destino"], "54100207_54100211")


def pantalla_area(nombre):
    """Código de una pantalla de React del presupuesto por área (frontend/src/paginas/presupuesto/area/)."""
    return (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto" / "area"
            / nombre).read_text(encoding="utf-8")


def pantalla_nomina(nombre):
    """Código de una pantalla de React de nómina (frontend/src/paginas/presupuesto/nomina/)."""
    return (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto" / "nomina"
            / nombre).read_text(encoding="utf-8")


def pantalla_consolidado(nombre):
    """Código de las pantallas del aprobador en React (frontend/src/paginas/presupuesto/consolidado/)."""
    return (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto" / "consolidado"
            / nombre).read_text(encoding="utf-8")


def js_estatico(nombre):
    """Un JS clásico de presupuestoApp/static/js (el de las tablas de esas pantallas)."""
    return (Path(__file__).resolve().parent / "static" / "js" / nombre).read_text(encoding="utf-8")


def config_pantalla(client, pantalla):
    """Lo que antes ponía la plantilla de una pantalla del aprobador (api_pantalla_consolidado)."""
    r = client.get(reverse("api_pantalla_consolidado", args=[pantalla]))
    assert r.status_code == 200, r.content
    return r.json()


def tablero_nomina(client):
    """Datos del tablero de nómina (lo que antes pintaba dashboard_nomina.html)."""
    r = client.get(reverse("api_tablero_nomina"))
    assert r.status_code == 200, r.content
    return r.json()


def tabla_nomina(client, tipo):
    """Configuración de la pantalla de un concepto (lo que antes iba en pt-config / pt-listas)."""
    r = client.get(reverse("api_tabla_nomina", args=[tipo]))
    assert r.status_code == 200, r.content
    return r.json()


class CerrarSesionEnGrillasTests(TestCase):
    def test_pantallas_de_presupuesto_tienen_cerrar_sesion(self):
        usuario = User.objects.create_user("PLOZANO", first_name="Pilar")
        asignar(usuario, AREA)
        abrir_plazo()
        self.client.force_login(usuario)
        for url in (reverse("tabla_auxiliar_sede", args=[AREA]), reverse("presupuesto_aprobado_sede", args=[AREA])):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(User.objects.create_user("NICOLAS"))
        self.assertEqual(self.client.get(reverse("presupuesto_sede", args=[AREA])).status_code, 200)
        # Las tres pantallas (React) llevan la barra con el saludo y "Cerrar sesión"
        barra = pantalla_area("EsqueletoGrilla.jsx")
        self.assertIn("/api/auth/logout/", barra)
        self.assertIn("Hola, {usuario.nombre || usuario.username}", barra)
        self.assertIn("Cerrar sesión", barra)
        for pantalla in ("AuxiliarSede.jsx", "RevisionSede.jsx", "SoloLecturaSede.jsx"):
            self.assertIn("<BarraUsuario />", pantalla_area(pantalla))


class ComercialGastosTests(TransactionTestCase):
    """0039: 'comercial-costos' pasa a 'comercial-gastos' sin perder datos."""

    antes = [("presupuestoApp", "0038_agrupacion_cuenta")]
    despues = [("presupuestoApp", "0039_renombrar_comercial_gastos")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        self.migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_migracion_ida_y_vuelta(self):
        apps = self.migrar(self.antes)
        usuario = User.objects.create_user("EVALENCIA")
        Area = apps.get_model("presupuestoApp", "PresupuestoArea")
        Plazo = apps.get_model("presupuestoApp", "PlazoEdicionArea")
        Asig = apps.get_model("presupuestoApp", "AsignacionPresupuesto")
        C5 = apps.get_model("presupuestoApp", "Cuenta5Presupuestado")
        Area.objects.create(area="comercial-costos", etapa="auxiliar", linea=1, fecha=datetime.date(ANIO, 1, 1), valor=5)
        Area.objects.create(area="logistica", etapa="auxiliar", linea=1, fecha=datetime.date(ANIO, 1, 1), valor=7)
        Plazo.objects.create(area="comercial-costos", fecha_limite=datetime.date(ANIO, 1, 1))
        Asig.objects.create(usuario_id=usuario.id, presupuesto="comercial-costos")
        C5.objects.create(mcncuenta="511001", origen_area="comercial-costos")

        apps = self.migrar(self.despues)
        for modelo, campo in (("PresupuestoArea", "area"), ("PlazoEdicionArea", "area"),
                              ("AsignacionPresupuesto", "presupuesto"), ("Cuenta5Presupuestado", "origen_area")):
            M = apps.get_model("presupuestoApp", modelo)
            self.assertFalse(M.objects.filter(**{campo: "comercial-costos"}).exists(), modelo)
            self.assertTrue(M.objects.filter(**{campo: "comercial-gastos"}).exists(), modelo)
        self.assertTrue(apps.get_model("presupuestoApp", "PresupuestoArea").objects.filter(area="logistica").exists())

        apps = self.migrar(self.antes)
        self.assertTrue(apps.get_model("presupuestoApp", "PresupuestoArea").objects.filter(area="comercial-costos").exists())


class ComercialGastosVistasTests(TestCase):
    def test_nombre_y_enlaces(self):
        self.assertEqual(vpa.SEDE_CONFIG["comercial-gastos"]["label"], "Comercial y Gastos")
        self.assertNotIn("comercial-costos", vpa.SEDE_CONFIG)
        usuario = User.objects.create_user("EVALENCIA")
        asignar(usuario, "comercial-gastos")
        abrir_plazo("comercial-gastos")
        self.client.force_login(usuario)
        r = self.client.get(reverse("mi_presupuesto"))
        self.assertRedirects(r, "/presupuesto/area/comercial-gastos/auxiliar/", fetch_redirect_response=False)
        self.assertEqual(self.client.get(r["Location"]).status_code, 200)
        # La pantalla (React) titula "Presupuesto <sede_label>"
        self.assertEqual(self.client.get(reverse("api_auxiliar_sede", args=["comercial-gastos"])).json()["sede_label"],
                         "Comercial y Gastos")
        # Un enlace viejo guardado sigue funcionando.
        self.assertRedirects(self.client.get("/presupuesto/area/comercial-costos/auxiliar/"),
                             "/presupuesto/area/comercial-gastos/auxiliar/", fetch_redirect_response=False)

    def test_tarjeta_del_dashboard(self):
        self.client.force_login(User.objects.create_user("NICOLAS"))
        tarjetas = self.client.get(reverse("api_dashboard_presupuesto")).json()["tarjetas"]
        tarjeta = next(t for t in tarjetas if t["clave"] == "comercial-gastos")
        self.assertEqual(tarjeta["titulo"], "Comercial y Gastos")
        self.assertTrue(tarjeta["url_ver"].startswith("/presupuesto/area/comercial-gastos/"))


class OrdenCuentasNombresTests(TestCase):
    """Sincronizar completa los nombres vacíos y el nombre se comparte con Agrupación de cuentas."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        self.client.force_login(self.aprobador)

    def test_sincronizar_completa_nombres_vacios_y_respeta_los_escritos(self):
        from .models import AgrupacionCuenta
        OrdenCuenta.objects.create(mcncuenta="54100207_54100211", orden=10)              # agrupación
        OrdenCuenta.objects.create(mcncuenta="1", orden=20)                              # cuenta clave
        OrdenCuenta.objects.create(mcncuenta="541010", orden=30)                         # con movimientos
        OrdenCuenta.objects.create(mcncuenta="541011", orden=40, ctanombre="Mi nombre")  # ya escrito
        OrdenCuenta.objects.create(mcncuenta="999999", orden=50)                         # desconocida
        Cuenta5Presupuestado.objects.create(mcncuenta="541010", ctanombre="ASEO Y ELEMENTOS",
                                            mcnfecha=46023, mcnvaldebi=10, mcnccosto="020202")
        r = self.client.post(reverse("sincronizar_orden_cuentas"))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertGreaterEqual(r.json()["nombres"], 3)
        nombres = dict(OrdenCuenta.objects.values_list("mcncuenta", "ctanombre"))
        self.assertEqual(nombres["54100207_54100211"], "Tasas Bomberil-otras")
        self.assertEqual(nombres["1"], "Ventas a crédito")
        self.assertEqual(nombres["541010"], "Aseo y elementos")
        self.assertEqual(nombres["541011"], "Mi nombre")
        self.assertEqual(nombres["999999"], "")
        # listar trae el sugerido para las vacías
        data = {d["mcncuenta"]: d for d in self.client.get(reverse("listar_orden_cuentas")).json()["data"]}
        self.assertEqual(data["54100207_54100211"]["sugerido"], "Tasas Bomberil-otras")

    def test_nombre_compartido_en_las_dos_pantallas(self):
        from .models import AgrupacionCuenta
        OrdenCuenta.objects.create(mcncuenta="5230", orden=10, ctanombre="Viejo")
        # Orden de cuentas -> Agrupación
        self.client.post(reverse("guardar_orden_cuentas"), json.dumps({"cuentas": [
            {"mcncuenta": "5230", "ctanombre": "IVA obsequios", "visible_total": True, "visible_sede": True}]}),
            content_type="application/json")
        self.assertEqual(AgrupacionCuenta.objects.get(codigo="5230").nombre, "IVA obsequios")
        # Agrupación -> Orden de cuentas
        g = AgrupacionCuenta.objects.get(codigo="5230")
        self.client.post(reverse("guardar_agrupacion_cuenta"), json.dumps(
            {"id": g.id, "codigo": "5230", "nombre": "Gastos no operacionales", "cuentas": [], "prefijos": ["5230"]}),
            content_type="application/json")
        self.assertEqual(OrdenCuenta.objects.get(mcncuenta="5230").ctanombre, "Gastos no operacionales")

    def test_aviso_de_orden_vacia_solo_si_esta_vacia(self):
        r = self.client.get(reverse("api_agrupacion_cuentas"))
        self.assertTrue(r.json()["orden_vacia"])
        OrdenCuenta.objects.create(mcncuenta="1", orden=10)
        r = self.client.get(reverse("api_agrupacion_cuentas"))
        self.assertFalse(r.json()["orden_vacia"])


class CambiarCodigoFilaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        self.client.force_login(self.aprobador)

    def guardar(self, fila, **cambios):
        datos = {"id": fila.id, "codigo": fila.codigo, "nombre": fila.nombre,
                 "cuentas": fila.cuentas, "prefijos": fila.prefijos, **cambios}
        return self.client.post(reverse("guardar_agrupacion_cuenta"), json.dumps(datos),
                                content_type="application/json")

    def test_cambia_el_codigo_y_se_lleva_orden_y_comentarios(self):
        from .models import AgrupacionCuenta, ComentarioComparativo
        g = AgrupacionCuenta.objects.get(codigo="54100207_54100211")
        OrdenCuenta.objects.create(mcncuenta=g.codigo, orden=70, visible_sede=True)
        ComentarioComparativo.objects.create(sede="tulua", fila_key=g.codigo, mcncuenta=g.codigo, comentario="ojo")
        r = self.guardar(g, codigo="5410_TASAS")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("54100207_54100211 → 5410_TASAS", r.json()["msg"])
        self.assertFalse(AgrupacionCuenta.objects.filter(codigo="54100207_54100211").exists())
        o = OrdenCuenta.objects.get(mcncuenta="5410_TASAS")
        self.assertEqual((o.orden, o.visible_sede, o.ctanombre), (70, True, "Tasas Bomberil-otras"))
        self.assertEqual(ComentarioComparativo.objects.get(sede="tulua").fila_key, "5410_TASAS")
        self.assertEqual(views.aplicar_agrupaciones("54100208", "020202"), "5410_TASAS")

    def test_no_se_puede_cambiar(self):
        from .models import AgrupacionCuenta
        casos = [
            (AgrupacionCuenta.objects.get(codigo="54100207_54100211"), "51_TASAS"),   # cambia de subtotal
            (AgrupacionCuenta.objects.get(codigo="5230"), "5230_IVA"),                # lo usan las tablas
            (AgrupacionCuenta.objects.get(codigo="5"), "5X"),                         # regla fija
            (AgrupacionCuenta.objects.get(codigo="AT-00003"), "AT-99"),               # solo nombre
            (AgrupacionCuenta.objects.get(codigo="541009_541033"), "541015_541016"),  # ya existe
        ]
        for fila, nuevo in casos:
            r = self.guardar(fila, codigo=nuevo)
            self.assertEqual(r.status_code, 400, (fila.codigo, nuevo))
            self.assertTrue(AgrupacionCuenta.objects.filter(codigo=fila.codigo).exists())
        OrdenCuenta.objects.create(mcncuenta="541099", orden=1)
        self.assertEqual(self.guardar(AgrupacionCuenta.objects.get(codigo="541009_541033"),
                                      codigo="541099").status_code, 400)

    def test_lista_indica_si_el_codigo_es_fijo(self):
        r = self.client.get(reverse("api_agrupacion_cuentas"))
        filas = {f["codigo"]: f for f in r.json()["filas"]}
        self.assertEqual(filas["54100207_54100211"]["codigo_fijo"], "")
        self.assertTrue(filas["5415"]["codigo_fijo"])
        self.assertTrue(filas["AT-00003"]["codigo_fijo"])


class FilasCalculadasTests(TestCase):
    """Ajustes → Filas calculadas: qué cuentas suma cada fila sin cuenta propia."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")
        cls.area = User.objects.create_user("PLOZANO")

    def post(self, nombre, datos):
        return self.client.post(reverse(nombre), json.dumps(datos), content_type="application/json")

    def test_por_defecto_son_las_cuentas_que_estaban_en_las_plantillas(self):
        from .subtotales import configuracion_para_tablas
        c = configuracion_para_tablas()
        self.assertEqual(c["OtrosIngresos"]["cuentas"], [
            "41659505", "41659501", "422004", "422507", "422529", "4240900202", "4240900301",
            "4240900401", "4240909501", "4240909503", "4240909901", "4", "420560"])
        self.assertEqual(c["GastosPorServicios"]["cuentas"], ["5", "6", "7", "8", "5230"])
        self.assertEqual(c["51"]["prefijos"], ["51"])
        self.assertEqual(c["54"]["prefijos"], ["54"])
        self.assertEqual(c["VentasNetas"]["prefijos"], ["1", "2", "41750201"])
        self.assertEqual(c["GastosFinancieros"]["prefijos"], ["521005", "521015", "521020", "3", "615035"])
        self.assertEqual(c["AsistenciaTecnica"]["prefijos"], ["AT", "VT"])

    def test_solo_el_aprobador(self):
        self.client.force_login(self.area)
        self.assertEqual(self.client.get(reverse("ajustes_filas_calculadas")).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_filas_calculadas")).status_code, 403)
        self.assertEqual(self.post("guardar_fila_calculada", {"clave": "51"}).status_code, 403)
        self.assertEqual(self.post("restaurar_fila_calculada", {"clave": "51"}).status_code, 403)
        self.assertEqual(self.post("vista_previa_fila_calculada", {"clave": "51"}).status_code, 403)

    def test_guardar_y_restaurar(self):
        from .models import SubtotalCuentas
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("ajustes_filas_calculadas")).status_code, 200)
        r = self.client.get(reverse("api_filas_calculadas"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("OtrosIngresos", [f["clave"] for f in r.json()["filas"]])
        r = self.post("guardar_fila_calculada",
                      {"clave": "OtrosIngresos", "cuentas": "41659505, at-00003 41659505", "prefijos": ["4250"]})
        self.assertEqual(r.status_code, 200, r.content)
        fila = next(f for f in r.json()["filas"] if f["clave"] == "OtrosIngresos")
        self.assertEqual(fila["cuentas"], ["41659505", "AT-00003"])     # sin repetidos, en mayúsculas
        self.assertEqual(fila["prefijos"], ["4250"])
        self.assertTrue(fila["personalizado"])
        self.assertEqual(SubtotalCuentas.objects.get(clave="OtrosIngresos").actualizado_por, "NICOLAS")

        r = self.post("restaurar_fila_calculada", {"clave": "OtrosIngresos"})
        fila = next(f for f in r.json()["filas"] if f["clave"] == "OtrosIngresos")
        self.assertFalse(fila["personalizado"])
        self.assertEqual(len(fila["cuentas"]), 13)
        self.assertFalse(SubtotalCuentas.objects.exists())

    def test_validacion(self):
        self.client.force_login(self.aprobador)
        self.assertEqual(self.post("guardar_fila_calculada", {"clave": "51", "cuentas": ["51 01!"]}).status_code, 400)
        r = self.post("guardar_fila_calculada", {"clave": "51", "cuentas": ["5105"], "prefijos": ["5105"]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("cuenta exacta y como prefijo", r.json()["msg"])
        self.assertEqual(self.post("guardar_fila_calculada", {"clave": "NoExiste"}).status_code, 404)
        # Vacía se permite (la fila queda en 0) y se avisa
        r = self.post("guardar_fila_calculada", {"clave": "GastosFinancieros", "cuentas": [], "prefijos": []})
        self.assertEqual(r.status_code, 200)
        self.assertIn("quedará en 0", r.json()["msg"])

    def test_vista_previa_y_avisos(self):
        OrdenCuenta.objects.create(mcncuenta="511001", ctanombre="Sueldos", orden=10, visible_total=True, visible_sede=True)
        OrdenCuenta.objects.create(mcncuenta="41750105", ctanombre="Devolución", orden=20, visible_total=True, visible_sede=False)
        self.client.force_login(self.aprobador)
        r = self.post("vista_previa_fila_calculada",
                      {"clave": "OtrosIngresos", "cuentas": ["41750105", "511001", "999999"]}).json()
        filas = {f["cuenta"]: f for f in r["filas"]}
        self.assertEqual(set(filas), {"41750105", "511001"})
        self.assertEqual(filas["41750105"]["oculta"], "solo en Total Base")
        self.assertEqual(filas["511001"]["tambien"], ["Gastos de Administración"])   # se contaría dos veces
        self.assertTrue(any("999999 no está en Orden de cuentas" in a for a in r["avisos"]))
        self.assertTrue(any("otra fila calculada" in a for a in r["avisos"]))

    def test_las_tablas_reciben_la_configuracion(self):
        self.client.force_login(self.aprobador)
        self.post("guardar_fila_calculada", {"clave": "GastosPorServicios", "cuentas": ["5", "6", "5230", "529595"]})
        for nombre in ("consolidado_general", "presupuestado_general", "comparativo_general"):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)
            pantalla = nombre.replace("_", "-")
            datos = config_pantalla(self.client, pantalla)
            self.assertEqual(datos["subtotales"]["GastosPorServicios"]["cuentas"], ["5", "6", "5230", "529595"])
        # React deja la configuración en #configSubtotales, donde la lee subtotales.js
        self.assertIn('id="configSubtotales"', pantalla_consolidado("ConsolidadoGeneral.jsx"))
        self.assertIn("/static/js/subtotales.js", pantalla_consolidado("comun.jsx"))
        self.assertIn('getElementById("configSubtotales")', js_estatico("subtotales.js"))


class SubidaLotesExcelTests(TestCase):
    """Subida de los Excel de Cuenta 4 / 5 por lotes: bulk_create, formato compacto y gzip."""

    COLS = ["mcncuenta", "mcnfecha", "mcnvaldebi", "mcnvalcred", "ctanombre"]

    def setUp(self):
        self.client.force_login(User.objects.create_user("NICOLAS"))

    def subir(self, nombre, datos, gzip_=False, **extra):
        import gzip
        cuerpo = json.dumps(datos).encode()
        if gzip_:
            return self.client.post(reverse(nombre), gzip.compress(cuerpo), content_type="application/octet-stream",
                                    HTTP_X_COMPRESION="gzip", **extra)
        return self.client.post(reverse(nombre), cuerpo, content_type="application/json", **extra)

    def test_formato_compacto_con_gzip_conserva_orden_y_valores(self):
        from .models import Cuenta5Base
        filas = [[f"5105{i:02d}", 46023.0 + i, 1000.0 * i, 0.0, "SUELDOS"] for i in range(25)]
        r = self.subir("subir_excel_cuenta5", {"columnas": self.COLS, "filas": filas}, gzip_=True, HTTP_X_LOTE="1/1")
        self.assertEqual(r.json(), {"status": "ok", "insertados": 25})
        guardadas = list(Cuenta5Base.objects.order_by("id").values_list("mcncuenta", "mcnfecha", "mcnvaldebi"))
        self.assertEqual(guardadas, [(f[0], f[1], f[2]) for f in filas])

    def test_formato_anterior_sigue_funcionando_en_las_cuatro_cargas(self):
        from .models import Cuenta4Base, Cuenta4Presupuestado, Cuenta5Base, Cuenta5Presupuestado
        registro = {"mcncuenta": "510506", "mcnfecha": 46023, "mcnvaldebi": 5.0, "mcnvalcred": None}
        for nombre, modelo in (("subir_excel_cuenta5", Cuenta5Base), ("subir_excel_cuenta5_presupuestado", Cuenta5Presupuestado),
                               ("subir_excel_cuenta4", Cuenta4Base), ("subir_excel_cuenta4_presupuestado", Cuenta4Presupuestado)):
            r = self.subir(nombre, {"registros": [registro, registro]})
            self.assertEqual(r.json()["insertados"], 2, nombre)
            self.assertEqual(modelo.objects.filter(mcncuenta="510506").count(), 2, nombre)

    def test_errores_no_guardan_nada_del_lote(self):
        from .models import Cuenta5Base
        r = self.subir("subir_excel_cuenta5", {"columnas": self.COLS + ["no_existe"], "filas": [[1, 2, 3, 4, 5, 6]]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("no_existe", r.json()["message"])
        r = self.subir("subir_excel_cuenta5", {"columnas": self.COLS, "filas": [["5105", 1, 2, 3, "x"], ["5105", 1]]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("fila 2", r.json()["message"])
        r = self.subir("subir_excel_cuenta5", {"registros": [{"id": 99, "mcncuenta": "1"}]})   # la llave no se puede mandar
        self.assertEqual(r.status_code, 400)
        r = self.subir("subir_excel_cuenta5", {"columnas": self.COLS, "filas": [["5105", "no-es-numero", 1, 0, "x"]]})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Cuenta5Base.objects.exists())

    def test_inserta_en_pocas_consultas(self):
        filas = [[f"5105{i % 90:02d}", 46023.0, 1.0, 0.0, "X"] for i in range(2500)]
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            r = self.subir("subir_excel_cuenta5", {"columnas": self.COLS, "filas": filas})
        self.assertEqual(r.json()["insertados"], 2500)
        inserts = [q for q in ctx.captured_queries if q["sql"].lstrip().upper().startswith("INSERT")]
        self.assertLess(len(inserts), 100)          # antes: 2.500 INSERT (uno por fila)


class AccesoCuentasTests(TestCase):
    """Los endpoints de Cuenta 4 / 5 (ver, subir, borrar) piden sesión de admin o NICOLAS."""

    ENDPOINTS = [
        "obtener_cuenta5_base", "subir_excel_cuenta5", "borrar_cuenta5_base",
        "obtener_cuenta5_presupuestado", "subir_excel_cuenta5_presupuestado", "borrar_cuenta5_presupuestado",
        "obtener_cuenta4_base", "subir_excel_cuenta4", "borrar_cuenta4_base",
        "obtener_cuenta4_presupuestado", "subir_excel_cuenta4_presupuestado", "borrar_cuenta4_presupuestado",
    ]

    def test_sin_sesion_responde_401_y_no_borra(self):
        from .models import Cuenta5Base
        Cuenta5Base.objects.create(mcncuenta="5105")
        self.assertEqual(len(self.ENDPOINTS), 12)
        for nombre in self.ENDPOINTS:
            r = self.client.post(reverse(nombre), "{}", content_type="application/json")
            self.assertEqual(r.status_code, 401, nombre)
        self.assertEqual(Cuenta5Base.objects.count(), 1)

    def test_otro_usuario_responde_403(self):
        self.client.force_login(User.objects.create_user("PLOZANO"))
        for nombre in self.ENDPOINTS:
            r = self.client.post(reverse(nombre), "{}", content_type="application/json")
            self.assertEqual(r.status_code, 403, nombre)

    def test_usuario_permitido_entra(self):
        from .models import Cuenta5Base
        Cuenta5Base.objects.create(mcncuenta="5105")
        self.client.force_login(User.objects.create_user("NICOLAS"))
        self.assertEqual(self.client.get(reverse("obtener_cuenta5_base")).json()["recordsTotal"], 1)
        self.assertEqual(self.client.post(reverse("borrar_cuenta5_base")).json()["status"], "ok")
        self.assertFalse(Cuenta5Base.objects.exists())


class FilasCalculadasEnOrdenTests(TestCase):
    """Las filas calculadas (CALC-...) están en Orden de cuentas y las tablas las ubican por esa lista."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def test_ubicar_las_pone_donde_estaban_y_no_mueve_nada(self):
        from . import filas_calculadas as fc
        base = ["1", "2", "41750201", "613522", "4240900101", "4240909502", "5405", "5415", "542005",
                "5105", "511534", "521005", "615035", "AT-00004", "VT-00001", "41659505", "5", "5230"]
        r = fc.ubicar(base)
        self.assertEqual([c for c in r if not fc.es_calculada(c)], base)       # las cuentas no se mueven
        self.assertEqual(r[0], "CALC-VENTAS-NETAS")
        siguiente = lambda c: r[r.index(c) + 1]
        self.assertEqual(siguiente("613522"), "CALC-PCT-COSTO-VENTAS")
        self.assertEqual(siguiente("4240909502"), "CALC-MARGEN-CONTRIBUCION")
        self.assertEqual(r[r.index("5405") - 1], "CALC-GASTOS-VENTAS")
        self.assertEqual(siguiente("511534"), "CALC-UTILIDAD-OPERACIONAL")
        self.assertEqual(r[r.index("5") - 1], "CALC-GASTOS-SERVICIOS")
        self.assertEqual(r[-2:], ["CALC-EXCEDENTES", "CALC-PCT-EXCEDENTES"])
        self.assertEqual(fc.ubicar(r), r)                                       # idempotente
        movida = [c for c in r if c != "CALC-MARGEN-BRUTO"] + ["CALC-MARGEN-BRUTO"]
        self.assertEqual(fc.ubicar(movida), movida)                             # respeta lo que movió el usuario

    def test_migracion_agrega_las_calculadas_a_un_orden_existente(self):
        import importlib
        from django.apps import apps
        from . import filas_calculadas as fc
        mig = importlib.import_module("presupuestoApp.migrations.0041_orden_filas_calculadas")
        cuentas = ["1", "2", "613522", "5405", "5105", "5230"]
        for i, c in enumerate(cuentas):
            OrdenCuenta.objects.create(mcncuenta=c, orden=i * 7 + 3, visible_sede=c != "5230")
        mig.agregar(apps, None)
        filas = list(OrdenCuenta.objects.order_by("orden"))
        self.assertEqual([o.mcncuenta for o in filas], fc.ubicar(cuentas))
        self.assertEqual([o.orden for o in filas], [(i + 1) * 10 for i in range(len(filas))])
        vn = OrdenCuenta.objects.get(mcncuenta="CALC-VENTAS-NETAS")
        self.assertEqual((vn.ctanombre, vn.visible_total, vn.visible_sede), ("VENTAS NETAS", True, True))
        self.assertFalse(OrdenCuenta.objects.get(mcncuenta="CALC-OTROS-INGRESOS").visible_sede)
        mig.agregar(apps, None)
        self.assertEqual(OrdenCuenta.objects.count(), len(filas))
        mig.quitar(apps, None)
        self.assertEqual(sorted(OrdenCuenta.objects.values_list("mcncuenta", flat=True)), sorted(cuentas))

    def test_sincronizar_vuelve_a_agregar_las_que_falten(self):
        for i, c in enumerate(["1", "613522", "5405", "CALC-VENTAS-NETAS"]):
            OrdenCuenta.objects.create(mcncuenta=c, orden=(i + 1) * 10)
        self.client.force_login(self.aprobador)
        with mock.patch.object(views, "_cuentas_detectadas", return_value={}):
            r = self.client.post(reverse("sincronizar_orden_cuentas"))
        self.assertTrue(r.json()["success"], r.content)
        codigos = list(OrdenCuenta.objects.order_by("orden").values_list("mcncuenta", flat=True))
        self.assertEqual(codigos.count("CALC-VENTAS-NETAS"), 1)
        self.assertEqual(codigos[codigos.index("613522") + 1], "CALC-PCT-COSTO-VENTAS")
        self.assertEqual(sum(c.startswith("CALC-") for c in codigos), 17)
        listado = {d["mcncuenta"]: d for d in self.client.get(reverse("listar_orden_cuentas")).json()["data"]}
        self.assertTrue(listado["CALC-MARGEN-BRUTO"]["calculada"])
        self.assertFalse(listado["613522"]["calculada"])

    def test_las_tablas_reciben_el_orden_con_las_calculadas_y_sus_nombres(self):
        self.client.force_login(self.aprobador)
        with mock.patch.object(views, "calcular_movimientos", return_value={"success": True, "data": {}}):
            total = self.client.get(reverse("obtener_consolidado")).json()
            sede = self.client.get(reverse("obtener_presupuestado") + "?sede=tulua").json()
            self.assertEqual(sum(c.startswith("CALC-") for c in total["orden"]), 17)
            self.assertIn("CALC-GASTOS-FINANCIEROS", total["orden"])
            self.assertNotIn("CALC-GASTOS-FINANCIEROS", sede["orden"])     # solo en Total
            self.assertIn("CALC-UTILIDAD-OPERACIONAL", sede["orden"])
            self.assertEqual(total["calculadas"]["CALC-MARGEN-BRUTO"], "Margen Bruto")
            # Renombrada en Orden de cuentas -> las tablas usan ese nombre
            OrdenCuenta.objects.create(mcncuenta="CALC-MARGEN-BRUTO", ctanombre="MARGEN BRUTO TOTAL", orden=10)
            OrdenCuenta.objects.create(mcncuenta="1", orden=5)
            total = self.client.get(reverse("obtener_consolidado")).json()
        self.assertEqual(total["orden"], ["1", "CALC-MARGEN-BRUTO"])
        self.assertEqual(total["calculadas"], {"CALC-MARGEN-BRUTO": "MARGEN BRUTO TOTAL"})

    def test_agrupacion_no_puede_usar_codigos_calc(self):
        self.client.force_login(self.aprobador)
        r = self.client.post(reverse("guardar_agrupacion_cuenta"), json.dumps(
            {"codigo": "CALC-MIO", "nombre": "x", "cuentas": ["541099"]}), content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("reservados", r.json()["msg"])


class CodigoCostoPorCentroTests(TestCase):
    """El código de costo sale SIEMPRE del centro ("Nombre asignación del gasto")."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        self.client.force_login(self.aprobador)

    def aprobar_tal_cual(self, filas):
        """Guarda la versión aprobada SIN pasar por filas_verticales (como datos viejos)."""
        registros = []
        for linea, f in enumerate(filas, start=1):
            for mes in MESES:
                registros.append(PresupuestoArea(
                    area=AREA, etapa="aprobado", version=1, fecha_version=timezone.localdate(),
                    linea=linea, fecha=fecha_mes(ANIO, mes), valor=f[mes],
                    **{c: f.get(c) for c in ("mcnzona", "zonnombre", "mcnccosto", "responsable",
                                             "mcncuenta", "ctanombre", "mcndetalle")},
                ))
        PresupuestoArea.objects.bulk_create(registros)

    def test_subir_usa_el_codigo_del_centro_aunque_lo_guardado_sea_otro(self):
        # Tuluá es 020202 pero la línea quedó guardada con 020201 (plantilla con un
        # código viejo). (Las cuentas 5405… sí van a 020201: CodigoCostoPorCuentaTests.)
        self.aprobar_tal_cual([
            fila("tulua", 100, mcncuenta="541001", mcnccosto="020201"),
            fila("buga", 100, zonnombre="ALMACEN BUGA", mcnccosto="020200"),   # código viejo de Buga
            fila("otro centro", 100, zonnombre="CENTRO NUEVO", mcnccosto="9999"),
        ])
        r = self.client.post(reverse("subir_cuenta5_sede", args=[AREA]))
        self.assertEqual(r.status_code, 200, r.content)
        qs = Cuenta5Presupuestado.objects.filter(origen_area=AREA)
        self.assertEqual(set(qs.filter(mcndetalle="tulua").values_list("mcnccosto", flat=True)), {"020202"})
        self.assertEqual(set(qs.filter(mcndetalle="buga").values_list("mcnccosto", flat=True)), {"020202"})
        # Centro desconocido: se conserva el código guardado.
        self.assertEqual(set(qs.filter(mcndetalle="otro centro").values_list("mcnccosto", flat=True)), {"9999"})

    def test_al_guardar_se_corrige_el_codigo(self):
        regs = filas_verticales([fila("x", 1, zonnombre="almacen tulua ", mcnccosto="020201")],
                                area=AREA, etapa="auxiliar")
        self.assertEqual({r.mcnccosto for r in regs}, {"020202"})

    def test_mapa_igual_al_de_la_grilla(self):
        import pathlib, re as _re
        from .models_presupuesto import CODIGO_COSTO_POR_CENTRO
        js = (pathlib.Path(__file__).parent / "static/js/grilla_presupuesto.js").read_text(encoding="utf-8")
        bloque = _re.search(r"const OPCIONES_NOMBRE_CENTRO = \{(.*?)\};", js, _re.S).group(1)
        en_js = dict(_re.findall(r'"([^"]+)":\s*\{\s*codigoCosto:\s*"([^"]+)"', bloque))
        self.assertEqual(en_js, CODIGO_COSTO_POR_CENTRO)
        # Las cuentas que fijan el código de costo: el mismo mapa que en Python
        from .models_presupuesto import CODIGO_COSTO_POR_CUENTA
        bloque = _re.search(r"const CODIGO_COSTO_POR_CUENTA = \{(.*?)\};", js, _re.S).group(1)
        self.assertEqual(dict(_re.findall(r'"([^"]+)":\s*"([^"]+)"', bloque)), CODIGO_COSTO_POR_CUENTA)


class TablaDinamicaResponsableYBusquedaTests(TestCase):
    """Filtro "responsable" y búsqueda general ("q") en la tabla dinámica."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("NICOLAS")
        enero = vpa._serial_excel(datetime.date(ANIO, 1, 1))
        C = Cuenta5Presupuestado.objects.create
        C(mcncuenta="513525", ctanombre="ACUEDUCTO", vinnombre="EPM", mcndetalle="agua sede",
          responsable="PILAR LOZANO", mcnfecha=enero, mcnvaldebi=100, mcnvalcred=0)
        C(mcncuenta="513525", ctanombre="ACUEDUCTO", vinnombre="EPM", mcndetalle="agua bodega",
          responsable="JUAN PEREZ", mcnfecha=enero, mcnvaldebi=50, mcnvalcred=0)
        C(mcncuenta="512010", ctanombre="ARRENDAMIENTOS", vinnombre="INMOBILIARIA", mcndetalle="local centro",
          responsable="JUAN PEREZ", mcnfecha=enero, mcnvaldebi=300, mcnvalcred=0)

    def setUp(self):
        self.client.force_login(self.user)

    def tabla(self, **params):
        r = self.client.get(reverse("obtener_tabla_dinamica_flexible"),
                            {"group_by": "ctanombre,vinnombre,mcndetalle,mcncuenta", **params})
        self.assertEqual(r.status_code, 200, r.content)
        return {d["mcndetalle"]: d["enero"] for d in r.json()["data"]}

    def test_lista_de_responsables_sale_de_cuenta5_presupuestado(self):
        r = self.client.get(reverse("obtener_valores_filtros"), {"campo": "responsable"})
        self.assertEqual(r.json()["valores"], ["JUAN PEREZ", "PILAR LOZANO"])
        # En cascada: con un filtro de cuenta, solo los responsables de esa cuenta.
        r = self.client.get(reverse("obtener_valores_filtros"), {"campo": "responsable", "mcncuenta": "512010"})
        self.assertEqual(r.json()["valores"], ["JUAN PEREZ"])

    def test_filtro_responsable(self):
        self.assertEqual(self.tabla(responsable="PILAR LOZANO"), {"agua sede": 100})
        self.assertEqual(self.tabla(responsable="JUAN PEREZ"), {"agua bodega": 50, "local centro": 300})

    def test_busqueda_general(self):
        self.assertEqual(self.tabla(q="agua"), {"agua sede": 100, "agua bodega": 50})
        self.assertEqual(self.tabla(q="arrend"), {"local centro": 300})           # nombre de cuenta
        self.assertEqual(self.tabla(q="pilar"), {"agua sede": 100})              # responsable
        self.assertEqual(self.tabla(q="512010"), {"local centro": 300})          # código de cuenta
        self.assertEqual(self.tabla(q="agua", responsable="JUAN PEREZ"), {"agua bodega": 50})
        # La búsqueda también acota las listas de los filtros.
        r = self.client.get(reverse("obtener_valores_filtros"), {"campo": "ctanombre", "q": "pilar"})
        self.assertEqual(r.json()["valores"], ["ACUEDUCTO"])

    def test_registros_del_detalle_respetan_filtros(self):
        r = self.client.get(reverse("obtener_registros_detalle"),
                            {"ctanombre": "ACUEDUCTO", "vinnombre": "EPM", "mcndetalle": "agua sede",
                             "responsable": "JUAN PEREZ"})
        self.assertEqual(r.json()["total"], 0)

    def test_redistribuir_solo_toca_lo_filtrado(self):
        r = self.client.post(reverse("redistribuir_mes"), json.dumps({
            "nivel": "cuenta", "ctanombre": "ACUEDUCTO", "mes": 1, "nuevo_total": 80,
            "filtros": {"responsable": ["JUAN PEREZ"]},
        }), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["actualizados"], 1)
        self.assertEqual(Cuenta5Presupuestado.objects.get(mcndetalle="agua bodega").mcnvaldebi, 80)
        self.assertEqual(Cuenta5Presupuestado.objects.get(mcndetalle="agua sede").mcnvaldebi, 100)

    def test_inflacion_respeta_la_busqueda(self):
        r = self.client.post(reverse("aplicar_inflacion"), json.dumps({
            "porcentaje": 10, "objetivos": [{"nivel": "cuenta", "ctanombre": "ACUEDUCTO"}],
            "filtros": {"q": "bodega"},
        }), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Cuenta5Presupuestado.objects.get(mcndetalle="agua bodega").mcnvaldebi, 55)
        self.assertEqual(Cuenta5Presupuestado.objects.get(mcndetalle="agua sede").mcnvaldebi, 100)


class QuitarCuenta5YRevisionTests(TestCase):
    """Quitar de Cuenta 5 lo subido por un área, y los controles en la pantalla de revisión."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")
        cls.usuario_area = User.objects.create_user("PLOZANO")

    def setUp(self):
        self.client.force_login(self.aprobador)
        PresupuestoArea.objects.bulk_create(filas_verticales(
            [fila("A", 100)], area=AREA, etapa="aprobado", version=1, fecha_version=timezone.localdate()))
        # También una versión enviada, para que la pantalla de revisión tenga qué mostrar.
        PresupuestoArea.objects.bulk_create(filas_verticales(
            [fila("A", 100)], area=AREA, etapa="proyectado", version=1, fecha_version=timezone.localdate()))

    def quitar(self, area=AREA):
        return self.client.post(reverse("quitar_cuenta5_sede", args=[area]))

    def test_quita_solo_lo_del_area(self):
        Cuenta5Presupuestado.objects.create(mcncuenta="510506", mcnvaldebi=7, mcnfecha=46023)        # Excel
        Cuenta5Presupuestado.objects.create(mcncuenta="510506", mcnvaldebi=7, mcnfecha=46023,
                                            origen_area="tecnologia")                                # otra área
        self.client.post(reverse("subir_cuenta5_sede", args=[AREA]))
        self.assertEqual(vpa.estado_cuenta5(AREA)["estado"], "subido")

        r = self.quitar()
        self.assertEqual(r.status_code, 200, r.content)
        datos = r.json()
        self.assertTrue(datos["success"])
        self.assertEqual(datos["eliminados"], 12)
        self.assertEqual(datos["estado"]["estado"], "pendiente")
        self.assertFalse(Cuenta5Presupuestado.objects.filter(origen_area=AREA).exists())
        self.assertEqual(Cuenta5Presupuestado.objects.count(), 2)
        # La versión aprobada sigue ahí: se puede volver a subir.
        self.assertTrue(self.client.post(reverse("subir_cuenta5_sede", args=[AREA])).json()["success"])

    def test_sin_nada_subido(self):
        datos = self.quitar().json()
        self.assertTrue(datos["success"])
        self.assertEqual(datos["eliminados"], 0)

    def test_permisos_y_metodo(self):
        self.client.force_login(self.usuario_area)
        self.assertEqual(self.quitar().status_code, 403)
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("quitar_cuenta5_sede", args=[AREA])).status_code, 405)
        self.assertEqual(self.quitar("no-existe").status_code, 404)

    def test_revision_muestra_estado_y_botones(self):
        self.assertEqual(self.client.get(reverse("presupuesto_sede", args=[AREA])).status_code, 200)
        self.assertEqual(self.client.get(reverse("api_revision_sede", args=[AREA])).json()["cuenta5"]["estado"],
                         "pendiente")
        pantalla = pantalla_area("RevisionSede.jsx")
        self.assertIn('id="cuenta5Grupo"', pantalla)
        self.assertIn("Subir presupuesto", pantalla)
        self.assertIn("Eliminar de presupuesto", pantalla)
        self.assertNotIn("Quitar de Cuenta 5", pantalla)
        self.assertIn("/quitar-cuenta5/", pantalla)
        self.assertTrue(reverse("quitar_cuenta5_sede", args=[AREA]).endswith("/quitar-cuenta5/"))


class TextosYAniosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_tarjetas_dicen_subir_presupuesto(self):
        # Los textos de los botones están en la pantalla de React
        pantalla = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto"
                    / "DashboardPresupuestos.jsx").read_text(encoding="utf-8")
        self.assertIn("Subir presupuesto", pantalla)
        self.assertNotIn("Subir a Cuenta 5", pantalla)

    def test_comparativo_usa_anio_actual_y_siguiente(self):
        datos = config_pantalla(self.client, "comparativo-general")
        actual = timezone.localdate().year
        self.assertEqual(datos["sufijo_consolidado"], f"-{actual % 100:02d}")
        self.assertEqual(datos["sufijo_presupuestado"], f"-{(actual + 1) % 100:02d}")
        js = js_estatico("comparativo_general.js")
        self.assertIn("const ANIO_C = CONFIG_PANTALLA.sufijo_consolidado;", js)
        self.assertIn("const ANIO_P = CONFIG_PANTALLA.sufijo_presupuestado;", js)


class TextosBotonesGrillaTests(TestCase):
    def test_textos_de_la_barra_de_la_grilla(self):
        User.objects.create_user("NICOLAS")
        self.client.force_login(User.objects.get(username="NICOLAS"))
        PresupuestoArea.objects.bulk_create(filas_verticales(
            [fila("A")], area=AREA, etapa="proyectado", version=1, fecha_version=timezone.localdate()))
        self.assertEqual(self.client.get(reverse("presupuesto_sede", args=[AREA])).status_code, 200)
        barra = pantalla_area("EsqueletoGrilla.jsx")
        for texto in ("Exportar a Excel esta tabla", "Descargar plantilla vacía", "Importar archivo Excel"):
            self.assertIn(texto, barra)


class EliminarConsolidadoBaseTests(TestCase):
    """Carga consolidado base: eliminar TODO lo filtrado (no solo lo visible) en la base de datos."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("admin")

    def setUp(self):
        from .models import ConsolidadoTotalBase as T
        self.T = T
        self.client.force_login(self.user)
        objs = []
        for i in range(1500):   # más de las 1.000 filas que pinta la pantalla
            objs.append(T(mcncuenta=str(510000 + i), ctanombre=f"GASTO {i}", mcnfecha=datetime.date(2025, 1, 1),
                          valor=1, sede="tulua", origen="ejecutado"))
        objs += [T(mcncuenta="610000", ctanombre="OTRA", mcnfecha=datetime.date(2025, 2, 1), valor=1,
                   sede="buga", origen="ejecutado"),
                 T(mcncuenta="710000", ctanombre="PPTO", mcnfecha=datetime.date(2026, 1, 1), valor=1,
                   sede="tulua", origen="presupuestado"),
                 T(mcncuenta="810000", ctanombre="VIEJO", mcnfecha=datetime.date(2025, 1, 1), valor=1,
                   sede="TULUA ", origen="ejecutado")]           # dato viejo con mayúsculas/espacio
        T.objects.bulk_create(objs)

    def post(self, **body):
        return self.client.post(reverse("eliminar_filtrado_consolidado_total_base"),
                                json.dumps(body), content_type="application/json")

    def test_contar_no_borra(self):
        r = self.post(accion="contar", filtros={"sede": ["tulua"], "origen": ["ejecutado"]})
        self.assertEqual(r.json()["total"], 1500)
        self.assertEqual(self.T.objects.count(), 1503)

    def test_elimina_todo_lo_filtrado_no_solo_1000(self):
        f = {"sede": ["tulua"], "origen": ["ejecutado"]}
        r = self.post(accion="eliminar", filtros=f, esperado=1500)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["eliminados"], 1500)
        self.assertEqual(sorted(self.T.objects.values_list("ctanombre", flat=True)), ["OTRA", "PPTO", "VIEJO"])

    def test_busqueda_y_fecha(self):
        self.assertEqual(self.post(accion="contar", filtros={"q": "gasto 14"}).json()["total"], 111)  # 14, 140-149, 1400-1499
        self.assertEqual(self.post(accion="contar", filtros={"q": "510000 gasto 0"}).json()["total"], 1)  # "cuenta nombre"
        self.assertEqual(self.post(accion="contar", filtros={"mcnfecha": ["2025-02-01"]}).json()["total"], 1)

    def test_espacios_en_lo_guardado_y_lista_vacia(self):
        # La pantalla muestra "TULUA" (sin espacio): también se encuentra el guardado "TULUA ".
        self.assertEqual(self.post(accion="contar", filtros={"sede": ["TULUA"]}).json()["total"], 1)
        # Filtro activo con "ninguno" marcado: no coincide nada (no borra todo).
        self.assertEqual(self.post(accion="contar", filtros={"sede": []}).json()["total"], 0)

    def test_si_cambiaron_los_datos_no_borra(self):
        r = self.post(accion="eliminar", filtros={"sede": ["buga"]}, esperado=5)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.T.objects.count(), 1503)
        self.assertEqual(self.post(accion="eliminar", filtros={"sede": ["buga"]}).status_code, 400)  # sin "esperado"

    def test_por_ids(self):
        ids = list(self.T.objects.filter(sede="buga").values_list("pk", flat=True))
        self.assertEqual(self.post(accion="eliminar", filtros={"ids": ids}, esperado=1).json()["eliminados"], 1)
        self.assertFalse(self.T.objects.filter(sede="buga").exists())

    def test_requiere_sesion(self):
        self.client.logout()
        self.assertEqual(self.post(accion="contar", filtros={}).status_code, 401)

    def test_borrar_todo_por_sede_tolera_mayusculas(self):
        r = self.client.post(reverse("borrar_consolidado_total_base"),
                             json.dumps({"sede": "tulua", "origen": "ejecutado"}), content_type="application/json")
        self.assertEqual(r.json()["eliminados"], 1501)       # 1500 + "TULUA "
        self.assertEqual(self.T.objects.count(), 2)


class PresupuestoVentasRepartoTests(TestCase):
    """Ventas a crédito / contado / descuentos = proyección del mes × participación (sin el "1 +")."""

    # Ejecutado Tuluá, enero (pantalla Ejecutado) y proyección del centro (Proyección por centro de operación)
    CREDITO, CONTADO, DESCUENTO = 759_222_744, 479_318_539, -6_508_501
    PROYECCION = 1_238_511_267

    def participacion(self):
        netas = self.CREDITO + self.CONTADO + self.DESCUENTO
        return {"1": self.CREDITO / netas, "2": self.CONTADO / netas, "41750201": self.DESCUENTO / netas}

    def test_reparto_tulua_enero(self):
        v = views.repartir_proyeccion(self.PROYECCION, self.participacion())
        # 1.238.511.267 × 61,6236 % = 763.215.018,6. Redondeadas por separado, las tres
        # cuentas suman $1 más que la proyección; ese $1 se le quita a crédito (la de mayor peso).
        self.assertEqual(v["1"], 763_215_018)
        self.assertEqual(v["2"], 481_838_974)          # × 38,9047 %
        self.assertEqual(v["41750201"], -6_542_725)    # × -0,5283 %
        self.assertEqual(sum(v.values()), self.PROYECCION)   # suma exacta (sin $1 de redondeo)

    def test_genera_y_guarda_en_consolidado_total_base(self):
        from .models import ConsolidadoTotalBase as T
        anio_base = timezone.now().year
        for cta, nombre, valor in (("1", "Ventas a crédito", self.CREDITO),
                                   ("2", "Ventas a contado", self.CONTADO),
                                   ("41750201", "Descuentos otorgados x pto pago", self.DESCUENTO)):
            T.objects.create(mcncuenta=cta, ctanombre=nombre, mcnfecha=datetime.date(anio_base, 1, 1),
                             valor=valor, sede="tulua", origen="ejecutado")
        proyeccion = {"ALMACEN TULUA": {m: self.PROYECCION for m in range(1, 13)}}
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            r = views.generar_presupuesto_ventas()
        self.assertEqual(r["sedes_procesadas"], ["tulua"])

        enero = datetime.date(anio_base + 1, 1, 1)
        ppto = dict(T.objects.filter(origen="presupuestado", sede="tulua", mcnfecha=enero)
                    .values_list("mcncuenta", "valor"))
        self.assertEqual(ppto, {"1": 763_215_018, "2": 481_838_974, "41750201": -6_542_725})
        # Ventas netas presupuestadas = proyección (antes daba ~3 veces: 3.715.533.802).
        self.assertEqual(sum(ppto.values()), self.PROYECCION)

        # Volver a generar reemplaza (no duplica).
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            views.generar_presupuesto_ventas()
        self.assertEqual(T.objects.filter(origen="presupuestado", sede="tulua").count(), 36)


class PresupuestoVentasNovDicBrutasTests(TestCase):
    """Noviembre y diciembre: a la proyección (venta neta) se le suma el descuento
    otorgado y esa venta BRUTA se reparte con la participación sobre ventas brutas
    (crédito + contado). Las ventas netas siguen siendo la proyección. Los demás
    meses, igual que antes: participación sobre ventas netas."""

    # Ejecutado Tuluá: enero normal; noviembre con descuentos altos
    ENERO = (759_222_744, 479_318_539, -6_508_501)
    NOVIEMBRE = (4_199_265_569, 1_895_306_593, -197_015_918)
    PROYECCION = 6_000_000_000

    def setUp(self):
        from .models import ConsolidadoTotalBase as T
        self.T = T
        self.anio = timezone.now().year
        for mes, valores in ((1, self.ENERO), (11, self.NOVIEMBRE)):
            for (cta, nombre), valor in zip((("1", "Ventas a crédito"), ("2", "Ventas a contado"),
                                             ("41750201", "Descuentos otorgados x pto pago")), valores):
                T.objects.create(mcncuenta=cta, ctanombre=nombre, mcnfecha=datetime.date(self.anio, mes, 1),
                                 valor=valor, sede="tulua", origen="ejecutado")
        proyeccion = {"ALMACEN TULUA": {m: self.PROYECCION for m in range(1, 13)}}
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            self.r = views.generar_presupuesto_ventas()

    def ppto(self, mes):
        return dict(self.T.objects.filter(origen="presupuestado", sede="tulua", mcncuenta__in=["1", "2", "41750201"],
                                          mcnfecha=datetime.date(self.anio + 1, mes, 1))
                    .values_list("mcncuenta", "valor"))

    def test_noviembre_reparte_la_venta_bruta(self):
        credito, contado, descuento = self.NOVIEMBRE
        brutas = credito + contado
        v = self.ppto(11)
        desc = round(self.PROYECCION * descuento / brutas)                       # −3,23 % de la proyección
        bruta = self.PROYECCION - desc                                           # venta neta + descuento
        self.assertEqual(v["41750201"], desc)
        self.assertEqual(v["1"] + v["2"], bruta)                                 # crédito + contado = venta bruta
        self.assertAlmostEqual(v["1"], bruta * credito / brutas, delta=1)
        self.assertAlmostEqual(v["2"], bruta * contado / brutas, delta=1)
        self.assertEqual(sum(v.values()), self.PROYECCION)                       # ventas netas = proyección, exacto
        self.assertAlmostEqual(self.r["participacion"]["tulua"]["Noviembre"]["1"]
                               + self.r["participacion"]["tulua"]["Noviembre"]["2"], 100, places=3)

    def test_diciembre_sin_ejecutado_usa_la_bruta_del_anio(self):
        v = self.ppto(12)
        self.assertLess(v["41750201"], 0)
        self.assertEqual(v["1"] + v["2"], self.PROYECCION - v["41750201"])
        self.assertEqual(sum(v.values()), self.PROYECCION)

    def test_ejemplo_de_la_pantalla(self):
        # Total Base noviembre: participación bruta del ejecutado y proyección 5.897.556.244
        c, k, d = 4_199_265_569, 1_895_306_593, -197_015_918
        part = {"1": c / (c + k), "2": k / (c + k), "41750201": d / (c + k)}
        v = views.repartir_proyeccion_bruta(5_897_556_244, part)
        self.assertEqual(v["41750201"], -190_647_092)
        self.assertEqual(v["1"] + v["2"], 6_088_203_336)                         # 5.897.556.244 + 190.647.092
        self.assertEqual(sum(v.values()), 5_897_556_244)

    def test_los_demas_meses_siguen_sobre_ventas_netas(self):
        for mes in (1, 6, 10):
            with self.subTest(mes=mes):
                self.assertEqual(sum(self.ppto(mes).values()), self.PROYECCION)   # netas = proyección, exacto
        credito, contado, descuento = self.ENERO
        self.assertAlmostEqual(self.ppto(1)["1"], self.PROYECCION * credito / (credito + contado + descuento), delta=1)


class PresupuestoVentasNovDicLlegaALaProyeccionTests(TestCase):
    """Con las cifras de la pantalla "Proyección presupuesto centro operación - Ventas":
    en noviembre y diciembre las ventas netas presupuestadas (crédito + contado +
    descuentos) de cada sede y del Total Base son exactamente la proyección."""

    NOV = [1_303_664_684, 1_339_035_692, 1_624_924_720, 1_526_901_381]     # total 5.794.526.477
    DIC = [1_267_192_114, 1_288_293_204, 1_608_479_111, 1_465_027_343]     # total 5.628.991.772

    def test_netas_iguales_a_la_proyeccion(self):
        from .models import ConsolidadoTotalBase as T
        anio = timezone.now().year
        sedes = list(views.SEDE_CENTRO_OPERACION.items())[:4]
        proyeccion = {}
        for i, (sede, centro) in enumerate(sedes):
            # ejecutado de cada sede con descuentos altos en noviembre y diciembre
            for mes in range(1, 13):
                descuento = -197_015_918 if mes in (11, 12) else -40_000_000
                for cta, nombre, valor in (("1", "Ventas a crédito", 4_000_000_000 + i * 1_000_000),
                                           ("2", "Ventas a contado", 1_800_000_000 - i * 500_000),
                                           ("41750201", "Descuentos otorgados x pto pago", descuento)):
                    T.objects.create(mcncuenta=cta, ctanombre=nombre, mcnfecha=datetime.date(anio, mes, 1),
                                     valor=valor, sede=sede, origen="ejecutado")
            proyeccion[centro] = {m: 1_000_000_000 for m in range(1, 13)}
            proyeccion[centro][11], proyeccion[centro][12] = self.NOV[i], self.DIC[i]
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            r = views.generar_presupuesto_ventas()
        self.assertEqual(len(r["sedes_procesadas"]), len(sedes))

        def netas(sede, mes):
            return sum(T.objects.filter(origen="presupuestado", sede=sede, mcncuenta__in=["1", "2", "41750201"],
                                        mcnfecha=datetime.date(anio + 1, mes, 1)).values_list("valor", flat=True))
        for i, (sede, _) in enumerate(sedes):
            self.assertEqual(netas(sede, 11), self.NOV[i], sede)
            self.assertEqual(netas(sede, 12), self.DIC[i], sede)
        total = lambda mes: sum(netas(s, mes) for s, _ in sedes)   # noqa: E731  (Total Base)
        self.assertEqual(total(11), 5_794_526_477)
        self.assertEqual(total(12), 5_628_991_772)
        # con el descuento de noviembre escrito a mano en una sede, la venta sigue llegando
        from .models import AjustePresupuestado
        sede0 = sedes[0][0]
        AjustePresupuestado.objects.create(sede=sede0, cuenta="41750201", mes=11, anio=anio + 1, valor=-197_015_918)
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            views.generar_presupuesto_ventas()
        generados = dict(T.objects.filter(origen="presupuestado", sede=sede0, mcncuenta__in=["1", "2"],
                                          mcnfecha=datetime.date(anio + 1, 11, 1)).values_list("mcncuenta", "valor"))
        # en pantalla: crédito + contado generados + el descuento manual = la venta
        self.assertEqual(generados["1"] + generados["2"] - 197_015_918, self.NOV[0])
        ppto = views.calcular_movimientos("presupuestado", "total")["data"]
        en_pantalla = sum(ppto[c]["meses"]["Noviembre"] for c in ("1", "2", "41750201") if c in ppto)
        self.assertEqual(round(en_pantalla), 5_794_526_477)                      # Total Base

        # y crédito + contado = venta + descuento (la venta bruta que se reparte)
        for i, (sede, _) in enumerate(sedes):
            v = dict(T.objects.filter(origen="presupuestado", sede=sede, mcnfecha=datetime.date(anio + 1, 11, 1),
                                      mcncuenta__in=["1", "2", "41750201"]).values_list("mcncuenta", "valor"))
            self.assertEqual(v["1"] + v["2"], self.NOV[i] - v["41750201"])


class PresupuestoCostoVentasTests(TestCase):
    """Costo de ventas presupuestado = ventas netas presupuestadas de la sede × % costo del
    ejecutado de la MISMA sede y mes; la fila "% Costo de Ventas" del presupuestado muestra
    tal cual la del ejecutado de cada pestaña (también Total Base)."""

    # Ejecutado Tuluá (pantalla Comparativo): enero 87,82 %, febrero 90 %; el resto del año sin datos
    EJECUTADO = {1: (759_222_744, 479_318_539, -6_508_501, 1_081_977_357),
                 2: (600_000_000, 400_000_000, 0, 900_000_000)}
    PROYECCION = 1_330_639_488          # ventas netas presupuestadas de cada mes

    def setUp(self):
        from .models import ConsolidadoTotalBase as T
        self.T = T
        self.anio = timezone.now().year
        for mes, (credito, contado, descuento, costo) in self.EJECUTADO.items():
            for cta, nombre, valor in (("1", "Ventas a crédito", credito), ("2", "Ventas a contado", contado),
                                       ("41750201", "Descuentos otorgados x pto pago", descuento),
                                       ("613522", "Costo de ventas", costo)):
                if valor:
                    T.objects.create(mcncuenta=cta, ctanombre=nombre, mcnfecha=datetime.date(self.anio, mes, 1),
                                     valor=valor, sede="tulua", origen="ejecutado")

    def generar(self):
        proyeccion = {"ALMACEN TULUA": {m: self.PROYECCION for m in range(1, 13)}}
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            return views.generar_presupuesto_ventas()

    def costo_ppto(self, mes):
        return self.T.objects.get(origen="presupuestado", sede="tulua", mcncuenta="613522",
                                  mcnfecha=datetime.date(self.anio + 1, mes, 1)).valor

    def test_costo_es_ventas_netas_por_pct_ejecutado(self):
        r = self.generar()
        self.assertEqual(r["sedes_procesadas"], ["tulua"])
        pct_enero = 1_081_977_357 / (759_222_744 + 479_318_539 - 6_508_501)       # 87,82 %
        self.assertEqual(self.costo_ppto(1), round(self.PROYECCION * pct_enero))
        self.assertEqual(self.costo_ppto(2), round(self.PROYECCION * 0.9))       # febrero 90 %
        # Meses sin ejecutado: % del año
        pct_anual = (1_081_977_357 + 900_000_000) / (1_232_032_782 + 1_000_000_000)
        self.assertEqual(self.costo_ppto(7), round(self.PROYECCION * pct_anual))
        self.assertAlmostEqual(r["pct_costo_ventas"]["tulua"]["Enero"], pct_enero * 100, places=3)   # 87,82 %
        self.assertIn("Julio", r["pct_costo_ventas"]["tulua"]["meses_con_pct_del_anio"])

    def test_presupuestado_muestra_el_mismo_pct_que_el_ejecutado(self):
        from .models import Cuenta5Presupuestado
        # Un costo de ventas cargado en el detalle de Cuenta 5 presupuestado no se suma otra vez
        Cuenta5Presupuestado.objects.create(mcncuenta="613522", ctanombre="COSTO DE VENTAS", mcnvaldebi=999_999,
                                            mcnfecha=46023, mcnzona="001")
        self.generar()
        ejec = views.calcular_movimientos("ejecutado", "tulua")["data"]
        ppto = views.calcular_movimientos("presupuestado", "tulua")["data"]
        pct = lambda d, mes: d["613522"]["meses"][mes] / sum(d[c]["meses"].get(mes, 0) for c in ("1", "2", "41750201") if c in d)  # noqa: E731
        for mes in ("Enero", "Febrero"):
            self.assertAlmostEqual(pct(ppto, mes), pct(ejec, mes), places=6, msg=mes)
        self.assertEqual(ppto["613522"]["meses"]["Enero"], self.costo_ppto(1))        # sin el 999.999 del detalle

    def test_cada_pestana_muestra_el_pct_del_ejecutado(self):
        # Buga en el ejecutado: enero con 80 % de costo (Tuluá 87,82 %) y crece mucho más que Tuluá
        for cta, nombre, valor in (("1", "Ventas a crédito", 500_000_000), ("613522", "Costo de ventas", 400_000_000)):
            self.T.objects.create(mcncuenta=cta, ctanombre=nombre, mcnfecha=datetime.date(self.anio, 1, 1),
                                  valor=valor, sede="buga", origen="ejecutado")
        proyeccion = {"ALMACEN TULUA": {m: self.PROYECCION for m in range(1, 13)},
                      "ALMACEN BUGA": {m: 3 * self.PROYECCION for m in range(1, 13)}}
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            views.generar_presupuesto_ventas()
        pct = lambda d: d["613522"]["meses"]["Enero"] / sum(d[c]["meses"].get("Enero", 0) for c in ("1", "2", "41750201") if c in d)  # noqa: E731
        # Cada sede: su costo sale con SU % del ejecutado
        for sede in ("tulua", "buga"):
            self.assertAlmostEqual(pct(views.calcular_movimientos("presupuestado", sede)["data"]),
                                   pct(views.calcular_movimientos("ejecutado", sede)["data"]), places=6, msg=sede)
        # La fila "% Costo de Ventas" del presupuestado = la del ejecutado, en cada pestaña (incluido Total Base)
        self.client.force_login(User.objects.create_user("admin"))
        for sede in ("tulua", "buga", "total"):
            fila = self.client.get(reverse("obtener_presupuestado") + f"?sede={sede}").json()["pct_costo_ejecutado"]
            self.assertAlmostEqual(fila["Enero"] / 100, pct(views.calcular_movimientos("ejecutado", sede)["data"]),
                                   places=9, msg=sede)
        total = self.client.get(reverse("obtener_presupuestado") + "?sede=total").json()["pct_costo_ejecutado"]
        self.assertAlmostEqual(total["Enero"], (1_081_977_357 + 400_000_000) / (1_232_032_782 + 500_000_000) * 100, places=6)

    def test_volver_a_generar_reemplaza(self):
        self.generar()
        self.generar()
        self.assertEqual(self.T.objects.filter(origen="presupuestado", sede="tulua", mcncuenta="613522").count(), 12)

    def test_sin_costo_en_el_ejecutado_no_genera_costo(self):
        self.T.objects.filter(mcncuenta="613522").delete()
        r = self.generar()
        self.assertIn("tulua", r["sedes_sin_costo_ventas"])
        self.assertFalse(self.T.objects.filter(origen="presupuestado", mcncuenta="613522").exists())
        self.assertEqual(self.T.objects.filter(origen="presupuestado", sede="tulua").count(), 36)   # ventas sí (3 cuentas x 12)


class GuardadoDuranteDespliegueTests(TestCase):
    """Si la base de datos no responde (p. ej. durante un despliegue) se responde 503 = "reintenta"."""

    @classmethod
    def setUpTestData(cls):
        cls.aprobador = User.objects.create_user("NICOLAS")

    def setUp(self):
        self.client.force_login(self.aprobador)

    def test_error_de_base_de_datos_responde_503(self):
        from django.db import OperationalError
        with mock.patch.object(vpa.PresupuestoArea.objects, "bulk_create", side_effect=OperationalError("server closed")):
            r = self.client.post(reverse("guardar_temp_sede", args=[AREA]), json.dumps([fila("A")]),
                                 content_type="application/json")
        self.assertEqual(r.status_code, 503)
        self.assertTrue(r.json()["reintentar"])

    def test_datos_invalidos_siguen_siendo_400(self):
        r = self.client.post(reverse("guardar_temp_sede", args=[AREA]), "no es json",
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_reintentar_el_mismo_guardado_no_duplica(self):
        url = reverse("guardar_temp_sede", args=[AREA])
        for _ in range(3):   # la respuesta "se perdió" y el navegador reenvía
            self.assertEqual(self.client.post(url, json.dumps([fila("A"), fila("B")]),
                                              content_type="application/json").status_code, 200)
        self.assertEqual(PresupuestoArea.objects.filter(area=AREA, etapa="auxiliar").count(), 24)

    def test_pantallas_cargan_envio_seguro_antes_que_la_grilla(self):
        PresupuestoArea.objects.bulk_create(filas_verticales(
            [fila("A")], area=AREA, etapa="proyectado", version=1, fecha_version=timezone.localdate()))
        self.assertEqual(self.client.get(reverse("presupuesto_sede", args=[AREA])).status_code, 200)
        carga = pantalla_area("grilla.js")
        self.assertLess(carga.index("cargarScript('/static/js/envio_seguro.js'"),
                        carga.index("cargarScript('/static/js/grilla_presupuesto.js'"))
        # La grilla guarda a nombre del usuario de la sesión (EnvioSeguro separa los respaldos por usuario)
        self.assertEqual(self.client.get(reverse("api_revision_sede", args=[AREA])).json()["usuario"], "NICOLAS")
        self.assertIn("usuario: datos.usuario", pantalla_area("RevisionSede.jsx"))


class ProyeccionSoloLineasDelAnioActualTests(TestCase):
    """La proyección solo muestra línea+centro+segmento con datos en el año actual."""

    def setUp(self):
        self.client.force_login(User.objects.create_user("admin"))
        anio = timezone.now().year
        B = views.BdVentasComercial.objects
        def venta(anio_, linea, centro, seg, neto, costo):
            B.create(lapso=anio_ * 100 + 1, centro_de_operacion={"ALMACEN TULUA": 1, "ALMACEN BUGA": 2}[centro],
                     nombre_centro_de_operacion=centro, nombre_linea_n1=linea, nombre_clase_cliente=seg,
                     valor_neto=neto, valor_costo=costo)
        venta(anio - 1, "ABONOS PARA PASTOS", "ALMACEN TULUA", "CLIENTE", 500, 300)   # solo el año anterior
        venta(anio - 1, "HERRAMIENTAS", "ALMACEN TULUA", "CLIENTE", 100, 60)
        venta(anio, "HERRAMIENTAS", "ALMACEN TULUA", "CLIENTE", 200, 120)
        venta(anio, "HERRAMIENTAS", "ALMACEN BUGA", "PRODUCCION", 50, 30)
        venta(anio, "BIOLOGICOS", "ALMACEN BUGA", "GENERAL", 0, 65)                    # solo costo: se muestra
        self.anio = anio

    def test_solo_combinaciones_con_datos_en_el_anio_actual(self):
        filas = self.client.get(reverse("obtener_presupuesto_comercial")).json()
        combos = sorted((f["linea"], f["nombre_centro_de_operacion"], f["nombre_clase_cliente"]) for f in filas)
        self.assertEqual(combos, [
            ("BIOLOGICOS", "ALMACEN BUGA", "GENERAL"),
            ("HERRAMIENTAS", "ALMACEN BUGA", "PRODUCCION"),
            ("HERRAMIENTAS", "ALMACEN TULUA", "CLIENTE"),
        ])
        self.assertTrue(all(f["year"] == self.anio for f in filas))
        tulua = next(f for f in filas if f["nombre_centro_de_operacion"] == "ALMACEN TULUA")
        self.assertEqual((tulua["ventas"], tulua["costos"]), (200, 120))
        self.assertEqual(tulua["variacion_porcentual_ventas"], 100.0)     # sigue comparando con el año anterior


class ExportarImportarCrecimientosTests(TestCase):
    """"Exportar base Año Actual" sale de lo que muestra la pantalla (sin filas
    viejas ni repetidas) y "Subir Excel" guarda igual que la edición."""

    def setUp(self):
        from .models import PresupuestoComercial
        self.PC = PresupuestoComercial
        self.client.force_login(User.objects.create_user("admin"))
        self.anio = anio = timezone.now().year
        B = views.BdVentasComercial.objects
        def venta(a, linea, seg, neto):
            B.create(lapso=a * 100 + 1, centro_de_operacion=1, nombre_centro_de_operacion="ALMACEN TULUA",
                     nombre_linea_n1=linea, nombre_clase_cliente=seg, valor_neto=neto, valor_costo=neto / 2)
        venta(anio - 1, "ABONOS PARA PASTOS", "CLIENTE", 500)          # solo el año anterior
        venta(anio, "HERRAMIENTAS", "CLIENTE", 1000)
        venta(anio, "HERRAMIENTAS", "PRODUCCION", 400)
        comun = dict(year=anio, nombre_centro_de_operacion="ALMACEN TULUA")
        # Filas de versiones anteriores: línea que ya no está y una combinación repetida
        self.PC.objects.create(linea="ABONOS PARA PASTOS", nombre_clase_cliente="CLIENTE", crecimiento_ventas=3, **comun)
        self.PC.objects.create(linea="HERRAMIENTAS", nombre_clase_cliente="CLIENTE", crecimiento_ventas=5, **comun)
        self.PC.objects.create(linea="HERRAMIENTAS", nombre_clase_cliente="CLIENTE", crecimiento_ventas=5, **comun)

    def exportar(self):
        r = self.client.get(reverse("exportar_crecimiento_ventas"))
        self.assertEqual(r.status_code, 200)
        return pd.read_excel(io.BytesIO(r.content))

    def subir(self, df):
        b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0); b.name = "crec.xlsx"
        return self.client.post(reverse("importar_crecimiento_ventas"), {"file": b})

    def test_exporta_lo_de_la_pantalla_sin_repetidos(self):
        df = self.exportar()
        self.assertEqual(list(df.columns), ["linea", "año", "centro de operación", "clase cliente",
                                            "crecimiento ventas proyectado"])
        filas = [tuple(x) for x in df.itertuples(index=False)]
        self.assertEqual(filas, [
            ("HERRAMIENTAS", self.anio, "ALMACEN TULUA", "CLIENTE", 5.0),
            ("HERRAMIENTAS", self.anio, "ALMACEN TULUA", "PRODUCCION", 0.0),
        ])

    def test_subir_crea_las_que_faltan_y_actualiza_todas_las_copias(self):
        df = self.exportar()
        df["crecimiento ventas proyectado"] = [8, 12]
        df.loc[len(df)] = ["HERRAMIENTAS", self.anio - 1, "ALMACEN TULUA", "CLIENTE", 99]   # otro año
        r = self.subir(df)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("1 fila(s) de otro año se ignoraron", r.json()["mensaje"])
        copias = self.PC.objects.filter(linea="HERRAMIENTAS", nombre_clase_cliente="CLIENTE", year=self.anio)
        self.assertEqual(sorted(copias.values_list("crecimiento_ventas", flat=True)), [8, 8])
        self.assertEqual(self.PC.objects.get(nombre_clase_cliente="PRODUCCION").crecimiento_ventas, 12)  # se creó
        # La pantalla muestra lo subido
        pantalla = {f["nombre_clase_cliente"]: f["crecimiento_ventas"]
                    for f in self.client.get(reverse("obtener_presupuesto_comercial")).json()}
        self.assertEqual(pantalla, {"CLIENTE": 8, "PRODUCCION": 12})
        # Volver a subir lo mismo no cambia nada
        self.assertIn("0 con crecimiento nuevo", self.subir(df).json()["mensaje"])

    def test_celda_vacia_es_cero(self):
        df = self.exportar()
        df["crecimiento ventas proyectado"] = [None, 4]
        self.subir(df)
        self.assertEqual(set(self.PC.objects.filter(linea="HERRAMIENTAS", nombre_clase_cliente="CLIENTE")
                             .values_list("crecimiento_ventas", flat=True)), {0})


class PresupuestoComercialGuardadoTests(TestCase):
    """Autoguardado del presupuesto comercial: rápido, solo lo que cambió, seguro de repetir."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("admin")

    def setUp(self):
        from .models import PresupuestoComercial
        self.PC = PresupuestoComercial
        self.anio = timezone.now().year
        self.client.force_login(self.user)

    def fila(self, linea, crec, centro="ALMACEN BUGA", clase="CLIENTES", year=None):
        return {"linea": linea, "year": year or self.anio, "nombre_centro_de_operacion": centro,
                "nombre_clase_cliente": clase, "crecimiento_ventas": crec}

    def guardar(self, filas):
        return self.client.post(reverse("guardar_presupuesto_comercial"), json.dumps(filas),
                                content_type="application/json")

    def test_cuenta_solo_cambios_reales_y_es_idempotente(self):
        r = self.guardar([self.fila("L1", 5), self.fila("L2", 0)])
        self.assertEqual(r.json()["cambios"], 2)                 # dos filas nuevas
        r = self.guardar([self.fila("L1", 5), self.fila("L2", 3)])
        self.assertEqual(r.json()["cambios"], 1)                 # solo L2 cambió
        r = self.guardar([self.fila("L1", 5), self.fila("L2", 3)])   # reintento del mismo envío
        self.assertEqual(r.json()["cambios"], 0)
        self.assertEqual(self.PC.objects.filter(year=self.anio).count(), 2)
        self.assertEqual(self.PC.objects.get(linea="L2").crecimiento_ventas, 3)

    def test_ignora_otros_anios(self):
        r = self.guardar([self.fila("L1", 9, year=self.anio - 1)])
        self.assertEqual(r.json()["cambios"], 0)
        self.assertFalse(self.PC.objects.exists())

    def test_muchas_filas_con_pocas_consultas(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        filas = [self.fila(f"L{i}", i % 7) for i in range(3000)]
        self.guardar(filas)
        filas = [self.fila(f"L{i}", (i % 7) + 1) for i in range(3000)]
        with CaptureQueriesContext(connection) as q:
            r = self.guardar(filas)
        self.assertEqual(r.json()["cambios"], 3000)
        self.assertLess(len(q), 40)          # antes: 2 consultas por fila (6.000)

    def test_error_de_base_de_datos_responde_503(self):
        from django.db import OperationalError
        with mock.patch.object(self.PC.objects, "bulk_create", side_effect=OperationalError("caida")):
            r = self.guardar([self.fila("L1", 5)])
        self.assertEqual(r.status_code, 503)

    def test_datos_invalidos_400(self):
        self.assertEqual(self.guardar({"no": "lista"}).status_code, 400)

    def test_presupuestado_general_ya_no_genera_ventas_al_entrar(self):
        # Al entrar solo carga lo guardado; generar solo pasa al pulsar "Recalcular presupuesto de ventas".
        js = js_estatico("presupuestado_general.js")
        self.assertEqual(js.count("fetch(URL_GENERAR_VENTAS"), 1)
        self.assertGreater(js.index("fetch(URL_GENERAR_VENTAS"),
                           js.index("btnRecalcular.addEventListener('click'"))

    def test_pantalla_comercial_usa_envio_seguro_y_genera_ventas(self):
        # La pantalla es de React; las URLs que usa están en su código
        self.assertEqual(self.client.get(reverse("presupuestoComercial")).status_code, 200)
        jsx = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto"
               / "comercial" / "PresupuestoComercial.jsx").read_text(encoding="utf-8")
        self.assertIn("/static/js/envio_seguro.js", jsx)
        self.assertIn(f"'{reverse('generar_presupuesto_ventas')}'", jsx)
        self.assertIn(f"'{reverse('guardar_presupuesto_comercial')}'", jsx)
        self.assertTrue(self.client.get(reverse("api_comercial")).json()["puede_generar_ventas"])   # admin

    def test_boton_recalcular_en_presupuestado_general(self):
        self.assertTrue(config_pantalla(self.client, "presupuestado-general")["puede_generar_ventas"])   # admin
        jsx = pantalla_consolidado("PresupuestadoGeneral.jsx")
        self.assertIn('id="recalcularVentasBtn"', jsx)
        self.assertIn("datos.puede_generar_ventas &&", jsx)
        self.assertIn(f"'{reverse('generar_presupuesto_ventas')}'", js_estatico("presupuestado_general.js"))

    def test_boton_recalcular_solo_para_quien_puede_generar(self):
        from .models_presupuesto import AsignacionPresupuesto
        otro = User.objects.create_user("OTRO")
        AsignacionPresupuesto.objects.create(usuario=otro, presupuesto="comercial")
        self.client.force_login(otro)
        self.assertFalse(self.client.get(reverse("api_comercial")).json()["puede_generar_ventas"])


class CerrarSesionComercialTests(TestCase):
    def test_pantallas_comerciales_tienen_cerrar_sesion(self):
        # El saludo y "Cerrar sesión" los pinta LayoutComercial.jsx (todas las pantallas comerciales)
        layout = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "paginas" / "presupuesto"
                  / "comercial" / "LayoutComercial.jsx").read_text(encoding="utf-8")
        self.assertIn("Cerrar sesión", layout)
        self.assertIn("/api/auth/logout/", layout)
        self.assertIn("Hola, {usuario.nombre || usuario.username}", layout)
        User.objects.create_user("admin", first_name="Ana")
        self.client.force_login(User.objects.get(username="admin"))
        self.assertEqual(self.client.get(reverse("api_me")).json()["usuario"]["nombre"], "Ana")


class DobleVersionAlSubirTests(TestCase):
    """Al subir se crean 2 copias: lo que envió el área (auditoría) y la versión de trabajo del revisor."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario_area = User.objects.create_user("PLOZANO", password="x")
        cls.aprobador = User.objects.create_user("NICOLAS", password="x")
        cls.intruso = User.objects.create_user("OTRO", password="x")
        asignar(cls.usuario_area, AREA)
        abrir_plazo()

    def post_json(self, url, datos):
        return self.client.post(url, json.dumps(datos), content_type="application/json")

    def subir(self, filas):
        self.client.force_login(self.usuario_area)
        self.post_json(reverse("guardar_temp_sede", args=[AREA]), filas)
        r = self.client.post(reverse("subir_presupuesto_sede", args=[AREA]))
        self.assertTrue(r.json()["success"], r.content)
        return r.json()["version"]

    def enviado(self, version):
        return self.client.get(reverse("obtener_presupuesto_preaprobado_sede", args=[AREA, version])).json()["data"]

    def test_subir_crea_dos_copias_iguales(self):
        v = self.subir([fila("A", 5), fila("B", 6)])
        self.assertEqual(v, 1)
        pre = PresupuestoArea.objects.de(AREA, "preaprobado").filter(version=1)
        pro = PresupuestoArea.objects.de(AREA, "proyectado").filter(version=1)
        self.assertEqual(pre.count(), 24)
        self.assertEqual(pro.count(), 24)
        campos = ("linea", "fecha", "valor", "mcndetalle", "mcncuenta", "mcnccosto")
        self.assertEqual(sorted(pre.values_list(*campos)), sorted(pro.values_list(*campos)))
        self.assertEqual(self.subir([fila("C", 1)]), 2)       # la numeración sigue

    def test_el_revisor_edita_y_aprueba_sin_tocar_lo_enviado(self):
        self.subir([fila("A", 5), fila("B", 6)])
        self.client.force_login(self.aprobador)
        datos = self.client.get(reverse("obtener_presupuesto_sede", args=[AREA]) + "?version=1").json()["data"]
        datos[0]["enero"] = 999_999
        datos = datos[:1]                                      # y borra la fila B
        self.assertEqual(self.post_json(reverse("guardar_version_sede", args=[AREA, 1]), datos).json()["status"], "ok")
        self.assertTrue(self.client.post(reverse("aprobar_version_sede", args=[AREA, 1])).json()["success"])

        enviado = self.enviado(1)                              # auditoría intacta
        self.assertEqual([f["mcndetalle"] for f in enviado], ["A", "B"])
        self.assertEqual(enviado[0]["enero"], fila("A", 5)["enero"])
        aprobado = self.client.get(reverse("obtener_presupuesto_aprobado_sede", args=[AREA])).json()["data"]
        self.assertEqual([(f["mcndetalle"], f["enero"]) for f in aprobado], [("A", 999_999)])

        v1 = self.client.get(reverse("api_revision_sede", args=[AREA])).json()["versiones"][0]
        self.assertTrue(v1["con_copia"])
        self.assertEqual(v1["total_enviado"], total_de(fila("A", 5)) + total_de(fila("B", 6)))
        self.assertIn("/enviado/${v}/", pantalla_area("RevisionSede.jsx"))
        self.assertEqual(reverse("presupuesto_preaprobado_sede", args=[AREA, 7]), f"/presupuesto/area/{AREA}/enviado/7/")

    def test_borrar_version_borra_las_tres_copias(self):
        self.subir([fila("A", 5)])
        self.client.force_login(self.aprobador)
        self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        r = self.post_json(reverse("borrar_presupuesto_sede", args=[AREA]), {"version": 1})
        self.assertEqual(r.json()["status"], "ok")
        self.assertFalse(PresupuestoArea.objects.filter(area=AREA, version=1).exists())

    def test_vista_de_auditoria(self):
        self.subir([fila("A", 5)])
        self.client.force_login(self.aprobador)
        self.assertEqual(self.client.get(reverse("presupuesto_preaprobado_sede", args=[AREA, 1])).status_code, 200)
        datos = self.client.get(reverse("api_enviado_sede", args=[AREA, 1])).json()
        self.assertIn("lo que envió el área (v1)", datos["titulo"])
        self.assertEqual(datos["url_obtener"], reverse("obtener_presupuesto_preaprobado_sede", args=[AREA, 1]))
        self.client.force_login(self.intruso)
        self.assertEqual(self.client.get(reverse("presupuesto_preaprobado_sede", args=[AREA, 1])).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_enviado_sede", args=[AREA, 1])).status_code, 403)
        self.assertEqual(self.client.get(reverse("obtener_presupuesto_preaprobado_sede", args=[AREA, 1])).status_code, 403)

    def test_version_antigua_sin_copia(self):
        # Versiones subidas antes del cambio: solo existe la proyectada.
        PresupuestoArea.objects.bulk_create(filas_verticales(
            [fila("A")], area=AREA, etapa="proyectado", version=1, fecha_version=timezone.localdate()))
        self.client.force_login(self.aprobador)
        self.assertFalse(self.client.get(reverse("api_revision_sede", args=[AREA])).json()["versiones"][0]["con_copia"])
        aviso = self.client.get(reverse("api_enviado_sede", args=[AREA, 1])).json()["aviso"]
        self.assertIn("no tiene copia de lo que envió el área", "".join(texto for texto, _ in aviso))

    def test_la_copia_no_entra_en_cuenta5_ni_en_consolidados(self):
        self.subir([fila("A", 5)])
        self.client.force_login(self.aprobador)
        self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        self.client.post(reverse("subir_cuenta5_sede", args=[AREA]))
        self.assertEqual(Cuenta5Presupuestado.objects.filter(origen_area=AREA).count(), 12)


class ActualizarBorradorDelAreaTests(TestCase):
    """El revisor pasa su tabla (preaprobado/trabajo o aprobado) al borrador del área, sin que el área la pise."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario_area = User.objects.create_user("PLOZANO", password="x")
        cls.aprobador = User.objects.create_user("NICOLAS", password="x")
        asignar(cls.usuario_area, AREA)
        abrir_plazo()

    def post_json(self, url, datos, **extra):
        return self.client.post(url, json.dumps(datos), content_type="application/json", **extra)

    def preparar(self):
        """El área sube A=5, B=6; el revisor deja solo A con enero=777."""
        self.client.force_login(self.usuario_area)
        self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("A", 5), fila("B", 6)])
        self.client.post(reverse("subir_presupuesto_sede", args=[AREA]))
        self.client.force_login(self.aprobador)
        datos = self.client.get(reverse("obtener_presupuesto_sede", args=[AREA]) + "?version=1").json()["data"]
        datos[0]["enero"] = 777
        self.post_json(reverse("guardar_version_sede", args=[AREA, 1]), datos[:1])

    def borrador(self):
        return self.client.get(reverse("obtener_temp_sede", args=[AREA])).json()

    def test_pasa_la_version_de_trabajo_al_borrador(self):
        self.preparar()
        r = self.post_json(reverse("actualizar_borrador_sede", args=[AREA]), {"origen": "trabajo", "version": 1})
        self.assertTrue(r.json()["success"], r.content)
        b = self.borrador()
        self.assertEqual([(f["mcndetalle"], f["enero"]) for f in b], [("A", 777)])
        # Lo que envió el área (auditoría) no cambia.
        self.assertEqual(len(PresupuestoArea.objects.de(AREA, "preaprobado").values("linea").distinct()), 2)

    def test_pasa_el_aprobado(self):
        self.preparar()
        r = self.post_json(reverse("actualizar_borrador_sede", args=[AREA]), {"origen": "aprobado"})
        self.assertEqual(r.status_code, 400)                      # aún no hay aprobado
        self.client.post(reverse("aprobar_version_sede", args=[AREA, 1]))
        r = self.post_json(reverse("actualizar_borrador_sede", args=[AREA]), {"origen": "aprobado"})
        self.assertTrue(r.json()["success"])
        self.assertEqual([f["enero"] for f in self.borrador()], [777])

    def test_solo_el_revisor(self):
        self.preparar()
        self.client.force_login(self.usuario_area)
        r = self.post_json(reverse("actualizar_borrador_sede", args=[AREA]), {"origen": "trabajo", "version": 1})
        self.assertEqual(r.status_code, 403)

    def test_el_area_no_pisa_la_tabla_del_revisor(self):
        self.client.force_login(self.usuario_area)
        self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("A", 5), fila("B", 6)])
        token = self.client.get(reverse("obtener_temp_sede", args=[AREA]) + "?con_token=1").json()["token"]
        self.client.post(reverse("subir_presupuesto_sede", args=[AREA]))

        # Con su token vigente, el área guarda normal y recibe uno nuevo.
        r = self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("A", 5)], HTTP_X_BORRADOR_TOKEN=str(token))
        self.assertEqual(r.status_code, 200)
        token = r.json()["token"]

        # Reintento del MISMO guardado con el token viejo: no es conflicto.
        r2 = self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("A", 5)], HTTP_X_BORRADOR_TOKEN="1")
        self.assertEqual(r2.status_code, 200, r2.content)

        # El revisor reemplaza el borrador…
        self.client.force_login(self.aprobador)
        self.post_json(reverse("actualizar_borrador_sede", args=[AREA]), {"origen": "trabajo", "version": 1})
        # …y el área, con su pantalla vieja, intenta guardar: se rechaza (409) sin tocar nada.
        self.client.force_login(self.usuario_area)
        r = self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("X", 1)], HTTP_X_BORRADOR_TOKEN=str(token))
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()["conflicto"])
        self.assertEqual([f["mcndetalle"] for f in self.borrador()], ["A", "B"])
        # Sin token (pantallas viejas) se guarda como antes.
        self.assertEqual(self.post_json(reverse("guardar_temp_sede", args=[AREA]), [fila("Y", 1)]).status_code, 200)

    def test_revision_muestra_boton_y_busqueda(self):
        self.preparar()
        self.assertEqual(self.client.get(reverse("presupuesto_sede", args=[AREA])).status_code, 200)
        pantalla = pantalla_area("RevisionSede.jsx")
        self.assertIn("Actualizar preaprobado o aprobado", pantalla)
        self.assertIn('id="busquedaGrilla"', pantalla)
        self.assertEqual(self.client.get(reverse("api_revision_sede", args=[AREA])).json()["borrador_filas"], 2)


class NominaAutoguardadoTests(TestCase):
    """El autoguardado de las tablas de nómina reenvía la tabla completa.

    - Las filas nuevas llevan `_uid`; el servidor devuelve {_uid: id}.
    - Si un envío sí se guardó pero la respuesta se perdió, el reintento
      (mismo contenido, fila nueva aún sin id) NO crea un duplicado.
    """

    def setUp(self):
        self.client.force_login(User.objects.create_user("admin"))
        self.existente = linea_nomina(origen="manual")
        self.existente.save()

    def enviar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": filas}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def tabla(self):
        return self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]

    def nueva(self, **kw):
        fila = {"_uid": "u-1", "cedula": "2002", "nombre": "PEDRO GIL", "centro": "ALMACEN BUGA",
                "area": "VENTAS", "cargo": "CAJERO", "concepto": "SUELDO", **{m: 500 for m in MESES_N}}
        fila.update(kw)
        return fila

    def test_devuelve_el_id_de_cada_fila_nueva(self):
        r = self.enviar(self.tabla() + [self.nueva()])
        self.assertIn("u-1", r["nuevos"])
        self.assertTrue(PresupuestoNomina.objects.filter(pk=r["nuevos"]["u-1"], nombre="PEDRO GIL").exists())

    def test_reintento_con_respuesta_perdida_no_duplica(self):
        envio = self.tabla() + [self.nueva()]
        primero = self.enviar(envio)
        segundo = self.enviar(envio)              # el mismo envío otra vez (la fila nueva sigue sin id)
        self.assertEqual(PresupuestoNomina.objects.filter(tipo="sueldos", nombre="PEDRO GIL").count(), 1)
        self.assertEqual(segundo["nuevos"]["u-1"], primero["nuevos"]["u-1"])
        self.assertEqual(segundo["resumen"].get("reutilizadas"), 1)

    def test_fila_nueva_igual_a_una_existente_mencionada_si_se_crea(self):
        # Duplicar a propósito una fila que sigue en la tabla: son dos filas.
        tabla = self.tabla()
        copia = {k: v for k, v in tabla[0].items() if k not in ("id", "clave")}
        self.enviar(tabla + [dict(copia, _uid="u-2")])
        self.assertEqual(PresupuestoNomina.objects.filter(tipo="sueldos", nombre="ANA PEREZ").count(), 2)

    def test_lo_que_no_llega_se_borra(self):
        self.enviar([])
        self.assertFalse(PresupuestoNomina.objects.filter(tipo="sueldos").exists())

    def test_base_de_datos_caida_responde_503(self):
        from django.db import OperationalError
        with mock.patch.object(nomina_motor, "guardar", side_effect=OperationalError("sin conexión")):
            r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": []}),
                                 content_type="application/json")
        self.assertEqual(r.status_code, 503)

    def test_pantalla_sin_boton_guardar_y_con_autoguardado(self):
        jsx = pantalla_nomina("TablaNomina.jsx")
        self.assertNotIn('data-rol="guardar"', jsx)
        self.assertIn('data-rol="estado"', jsx)
        self.assertEqual(tabla_nomina(self.client, "sueldos")["config"]["usuario"], "admin")

    def test_tablero_boton_parametros_en_su_panel(self):
        jsx = pantalla_nomina("TableroNomina.jsx")
        barra = jsx.split('<div className="pt-barra">')[1].split("</div>")[0]
        self.assertNotIn("btnActualizar", barra)
        panel = jsx.split("function Parametros(")[1].split("function Resumen(")[0]
        self.assertIn('id="btnActualizar"', panel)


class SueldoMinimoProyectadoTests(TestCase):
    """Sueldos con mínimo 1.423.500 e incremento 7 % (mínimo proyectado 1.523.145)."""

    def setUp(self):
        self.p = nomina_motor.Parametros(incremento_salarial=7, salario_minimo=1423500)
        self.c = nomina_motor.CONCEPTOS["sueldos"]
        self.minimo_proy = 1423500 * 1.07                     # 1.523.145

    def meses(self, base):
        return nomina_motor.f_retroactivo(linea_nomina(base=base), self.c, self.p)

    def test_quien_gana_el_minimo_toma_el_minimo_proyectado_todo_el_anio(self):
        self.assertEqual(set(self.meses(1423500).values()), {self.minimo_proy})

    def test_un_poco_mas_del_minimo(self):
        # ene-feb: mínimo proyectado · desde marzo: salario + 7 % con retroactivo sobre lo pagado
        meses = self.meses(1500000)
        nuevo = 1500000 * 1.07                                # 1.605.000
        self.assertEqual(meses["enero"], self.minimo_proy)
        self.assertEqual(meses["febrero"], self.minimo_proy)
        self.assertAlmostEqual(meses["marzo"], nuevo + 2 * (nuevo - self.minimo_proy))   # 1.768.710
        self.assertAlmostEqual(meses["abril"], nuevo)
        self.assertAlmostEqual(meses["diciembre"], nuevo)

    def test_por_encima_del_minimo_proyectado(self):
        meses = self.meses(2000000)
        self.assertEqual(meses["enero"], 2000000)
        self.assertEqual(meses["febrero"], 2000000)
        self.assertAlmostEqual(meses["abril"], 2140000)
        self.assertAlmostEqual(meses["marzo"], 2140000 + 2 * 140000)

    def test_sin_enero_el_retroactivo_es_de_un_solo_mes(self):
        # ingresa en febrero: enero fijo en 0 → marzo = nuevo × 2 − pagado (no × 3)
        fila = linea_nomina(base=2000000, historico={nomina_motor.MESES_CERO: ["enero"]})
        meses = nomina_motor.calcular(fila, self.c, self.p)
        self.assertEqual(meses["enero"], 0)
        self.assertEqual(meses["febrero"], 2000000)
        self.assertEqual(meses["marzo"], 2140000 + 140000)
        self.assertEqual(meses["abril"], 2140000)

    def test_sin_enero_cerca_del_minimo(self):
        fila = linea_nomina(base=1500000, historico={nomina_motor.MESES_CERO: ["enero"]})
        meses = nomina_motor.f_retroactivo(fila, self.c, self.p)
        nuevo = 1500000 * 1.07
        self.assertAlmostEqual(meses["marzo"], nuevo + (nuevo - self.minimo_proy))

    def test_sin_enero_ni_febrero_no_hay_retroactivo(self):
        fila = linea_nomina(base=2000000, historico={nomina_motor.MESES_CERO: ["enero", "febrero"]})
        meses = nomina_motor.calcular(fila, self.c, self.p)
        self.assertEqual((meses["enero"], meses["febrero"]), (0, 0))
        self.assertEqual(meses["marzo"], 2140000)


class NominaCorreccionPersonaTests(TestCase):
    """Cédula / nombre corregidos en un concepto base llegan a TODOS los conceptos
    (aunque no dependan de él, como medios de transporte) y se respetan al
    volver a cargar desde Conceptos."""

    def setUp(self):
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       nombrecar="ASESOR", cuenta="520506")
        for cedula, nombre in [(111, "ANA MAL ESCRITA"), (222, "LUIS PEREZ")]:
            meses = {m: 1500000 for m in MESES_N[:8]}
            ConceptosNomina.objects.create(concepto="001", cedula=cedula, nombre=nombre,
                                           concepto_f=1500000, **comunes, **meses)
            ConceptosNomina.objects.create(concepto="011", cedula=cedula, nombre=nombre,
                                           concepto_f=100000, **comunes, **{m: 100000 for m in MESES_N[:8]})
            ConceptosNomina.objects.create(concepto="389", cedula=cedula, nombre=nombre,
                                           **comunes, **{m: 300000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def personas(self, tipo):
        return sorted(PresupuestoNomina.objects.filter(tipo=tipo).values_list("cedula", "nombre").distinct())

    def editar_sueldo(self, de, **cambios):
        filas = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        for f in filas:
            if f["cedula"] == de:
                f.update(cambios)
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": filas}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_editar_en_sueldos_corrige_todos_los_conceptos(self):
        r = self.editar_sueldo("111", cedula="999", nombre="ANA BIEN ESCRITA")
        self.assertIn("todos los conceptos", r["aviso"])
        esperado = [("222", "LUIS PEREZ"), ("999", "ANA BIEN ESCRITA")]
        for tipo in ("sueldos", "medios_transporte", "comisiones", "cesantias", "prima"):
            self.assertEqual(self.personas(tipo), esperado, tipo)
        self.assertFalse(PresupuestoNomina.objects.filter(cedula="111").exists())

    def test_la_correccion_se_respeta_al_recargar_desde_conceptos(self):
        self.editar_sueldo("111", cedula="999", nombre="ANA BIEN ESCRITA")
        nomina_motor.recargar_bases()
        for tipo in ("sueldos", "medios_transporte", "comisiones"):
            self.assertEqual(self.personas(tipo), [("222", "LUIS PEREZ"), ("999", "ANA BIEN ESCRITA")], tipo)
        # las comisiones reales (bonificación foco) también se buscan con la cédula corregida
        self.assertIn("999", nomina_motor.comisiones_reales(nomina_motor.Contexto()))

    def test_solo_nombre(self):
        self.editar_sueldo("111", nombre="ANA BIEN ESCRITA")
        self.assertEqual(self.personas("medios_transporte"), [("111", "ANA BIEN ESCRITA"), ("222", "LUIS PEREZ")])

    def test_cedula_de_otra_persona_no_se_propaga(self):
        r = self.editar_sueldo("111", cedula="222")
        self.assertIn("ya es de otra persona", r["aviso"])
        self.assertIn(("111", "ANA MAL ESCRITA"), self.personas("medios_transporte"))

    def test_herramienta_del_tablero_para_un_cambio_ya_hecho(self):
        # Caso real: en Sueldos ya se había cambiado la cédula antes de existir la propagación.
        PresupuestoNomina.objects.filter(tipo="sueldos", cedula="111").update(cedula="999", nombre="ANA BIEN")
        r = self.client.post(reverse("presupuestoNomina"),
                             {"action": "corregir_persona", "cedula_actual": "111", "cedula_nueva": "999",
                              "nombre_nuevo": "ana bien"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["status"], "ok", r.content)
        self.assertEqual(self.personas("medios_transporte"), [("222", "LUIS PEREZ"), ("999", "ANA BIEN")])
        self.assertTrue(CorreccionPersonaNomina.objects.filter(cedula_origen="111", cedula="999").exists())
        correcciones = tablero_nomina(self.client)["correcciones"]
        self.assertEqual([(c["cedula_origen"], c["cedula"]) for c in correcciones], [("111", "999")])
        self.assertIn("Correcciones que se aplican al cargar desde Conceptos", pantalla_nomina("TableroNomina.jsx"))

    def test_volver_a_la_original_quita_la_correccion(self):
        self.editar_sueldo("111", cedula="999")
        self.editar_sueldo("999", cedula="111")
        self.assertFalse(CorreccionPersonaNomina.objects.exists())


class NominaDeshacerEliminarTests(TestCase):
    """Deshacer la eliminación de una fila calculada la devuelve calculada
    (con su clave y su histórico), no como fila manual."""

    def setUp(self):
        self.client.force_login(User.objects.create_user("admin"))
        self.fila = linea_nomina(origen="sistema", clave="1001#0", base=1000, historico={"enero": 1000})
        # sus meses son los calculados (como cualquier fila calculada)
        nomina_motor.aplicar_formula(self.fila, nomina_motor.CONCEPTOS["sueldos"], nomina_motor.Parametros.cargar())
        self.fila.save()

    def enviar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": filas}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_fila_restaurada_vuelve_calculada(self):
        datos = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        self.enviar([])                                            # se eliminó por error
        restaurada = dict(datos[0], id=None, _uid="u-r", _restaurada=True)
        r = self.enviar([restaurada])                              # Deshacer
        nueva = PresupuestoNomina.objects.get(pk=r["nuevos"]["u-r"])
        self.assertEqual((nueva.origen, nueva.clave, nueva.historico), ("sistema", "1001#0", {"enero": 1000}))

    def test_sin_marca_una_fila_nueva_sigue_siendo_manual(self):
        datos = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        r = self.enviar(datos + [dict(datos[0], id=None, _uid="u-n", nombre="OTRA")])
        self.assertEqual(PresupuestoNomina.objects.get(pk=r["nuevos"]["u-n"]).origen, "manual")


class NominaTextoEditadoManualTests(TestCase):
    """Cambiar a mano la cédula, el nombre u otro texto de una fila calculada la
    vuelve MANUAL, y al recargar desde Conceptos no se pierde ni se duplica."""

    def setUp(self):
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       nombrecar="ASESOR", cuenta="520506", concepto="001", concepto_f=2000000,
                       **{m: 2000000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(cedula=10, nombre="VACANTE", **comunes)
        ConceptosNomina.objects.create(cedula=20, nombre="LUIS PEREZ", **comunes)
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def guardar_con(self, de, **cambios):
        filas = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        for f in filas:
            if f["cedula"] == de:
                f.update(cambios)
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": filas}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)

    def sueldos(self):
        return sorted(PresupuestoNomina.objects.filter(tipo="sueldos").values_list("cedula", "nombre", "origen"))

    def test_cambiar_nombre_la_vuelve_manual_y_se_conserva_al_recargar(self):
        self.guardar_con("10", nombre="VACANTE - REEMPLAZO OSWALDO CAMPO")
        esperado = [("10", "VACANTE - REEMPLAZO OSWALDO CAMPO", "manual"), ("20", "LUIS PEREZ", "sistema")]
        self.assertEqual(self.sueldos(), esperado)
        nomina_motor.recargar_bases()
        self.assertEqual(self.sueldos(), esperado)

    def test_cambiar_cedula_la_vuelve_manual_sin_duplicar_al_recargar(self):
        self.guardar_con("10", cedula="14")
        self.assertEqual(self.sueldos(), [("14", "VACANTE", "manual"), ("20", "LUIS PEREZ", "sistema")])
        nomina_motor.recargar_bases()
        self.assertEqual(self.sueldos(), [("14", "VACANTE", "manual"), ("20", "LUIS PEREZ", "sistema")])

    def test_cambiar_cargo_tambien_la_vuelve_manual(self):
        self.guardar_con("20", cargo="CAJERO")
        self.assertIn(("20", "LUIS PEREZ", "manual"), self.sueldos())

    def test_sin_cambios_sigue_calculada(self):
        self.guardar_con("20")
        self.assertIn(("20", "LUIS PEREZ", "sistema"), self.sueldos())

    def test_filas_editadas_antes_de_esta_version_no_se_pierden_al_recargar(self):
        # Antes, cambiar el nombre dejaba la fila "calculada"; recargar la reemplazaba.
        PresupuestoNomina.objects.filter(tipo="sueldos", cedula="10").update(nombre="VACANTE - SANCHEZ DAVID")
        nomina_motor.recargar_bases()
        self.assertEqual(self.sueldos(), [("10", "VACANTE - SANCHEZ DAVID", "manual"), ("20", "LUIS PEREZ", "sistema")])


class NominaFilaEliminadaTests(TestCase):
    """Una fila de Conceptos eliminada en pantalla no vuelve al recargar."""

    def setUp(self):
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       nombrecar="ASESOR", cuenta="520506", concepto="001", concepto_f=2000000,
                       **{m: 2000000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(cedula=10, nombre="VACANTE", **comunes)
        ConceptosNomina.objects.create(cedula=20, nombre="LUIS PEREZ", **comunes)
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def datos(self):
        return self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]

    def enviar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": filas}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def cedulas(self):
        return sorted(PresupuestoNomina.objects.filter(tipo="sueldos").values_list("cedula", flat=True))

    def test_no_vuelve_al_cargar_ni_al_recargar_todo(self):
        self.enviar([f for f in self.datos() if f["cedula"] != "10"])
        self.assertEqual(self.cedulas(), ["20"])
        r = self.client.post(reverse("nomina_cargar", args=["sueldos"]))
        self.assertIn("se habían eliminado", r.json()["msg"])
        self.assertEqual(self.cedulas(), ["20"])
        nomina_motor.recargar_bases()
        self.assertEqual(self.cedulas(), ["20"])
        self.assertFalse(PresupuestoNomina.objects.filter(cedula="10").exists())   # tampoco en prestaciones

    def test_deshacer_la_eliminacion_quita_la_marca(self):
        filas = self.datos()
        vacante = next(f for f in filas if f["cedula"] == "10")
        self.enviar([f for f in filas if f["cedula"] != "10"])
        self.enviar([f for f in self.datos()] + [dict(vacante, id=None, _uid="u1", _restaurada=True)])
        self.assertFalse(FilaEliminadaNomina.objects.exists())
        nomina_motor.recargar_bases()
        self.assertEqual(self.cedulas(), ["10", "20"])

    def test_volver_a_cargar_desde_el_tablero(self):
        self.enviar([f for f in self.datos() if f["cedula"] != "10"])
        e = FilaEliminadaNomina.objects.get()
        self.assertEqual((e.tipo, e.llave, e.nombre), ("sueldos", "10", "VACANTE"))
        self.assertEqual([x["id"] for x in tablero_nomina(self.client)["eliminadas"]], [e.pk])
        self.assertIn("Filas eliminadas que no se vuelven a cargar", pantalla_nomina("TableroNomina.jsx"))
        self.client.post(reverse("presupuestoNomina"), {"action": "volver_a_cargar", "id": e.pk},
                         HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        nomina_motor.recargar_bases()
        self.assertEqual(self.cedulas(), ["10", "20"])

    def test_filas_agregadas_en_pantalla_no_se_marcan(self):
        filas = self.datos()
        r = self.enviar(filas + [dict(filas[0], id=None, clave="", _uid="n1", cedula="30", nombre="NUEVA")])
        self.enviar([f for f in self.datos() if f["cedula"] != "30"])
        self.assertFalse(FilaEliminadaNomina.objects.exists(), list(FilaEliminadaNomina.objects.values_list("tipo", "llave")))


class HorasExtraMesesRealesTests(TestCase):
    """Horas extra: histórico de enero hasta el mes elegido (fecha de corte o
    "meses con datos reales"), sin descartar el último; el resto con el promedio."""

    def setUp(self):
        anio = timezone.localdate().year
        valores = {m: (i + 1) * 100 for i, m in enumerate(MESES_N[:9])}      # ene=100 … sep=900
        ConceptosNomina.objects.create(anio=anio, archivo="prueba", concepto="110", cedula=10, nombre="ANA",
                                       nombre_cen="ALMACEN TULUA", nomcosto="VENTAS", **valores)
        self.config = origen_nomina.ConfiguracionNomina.actual()

    def horas(self):
        nomina_motor.recargar_bases()
        return PresupuestoNomina.objects.get(tipo="horas_extra")

    def test_meses_reales_elegidos(self):
        self.config.meses_reales = 8
        self.config.save()
        fila = self.horas()
        self.assertEqual([m for m in MESES_N if m in fila.historico], MESES_N[:8])   # enero..agosto (incluye agosto)
        factor = 1 + (nomina_motor.Parametros.cargar().incremento_salarial or 0) / 100
        self.assertEqual(fila.agosto, round(800 * factor))
        self.assertEqual(fila.septiembre, round(450 * factor))             # promedio de ene..ago = 450

    def test_fecha_de_corte(self):
        ConceptosNomina.objects.update(fecha_corte=datetime.date(timezone.localdate().year, 6, 30))
        fila = self.horas()
        self.assertEqual([m for m in MESES_N if m in fila.historico], MESES_N[:6])   # enero..junio


class AuxilioTransporteBaseTests(TestCase):
    """La base del auxilio de transporte ya no está fija en el código: se edita
    en la pantalla del concepto (o en los parámetros del tablero)."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=7,
                                              auxilio_transporte=10)
        linea_nomina(origen="sistema", base=1500000, **{m: 1500000 for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.client.force_login(User.objects.create_user("admin"))

    def auxilio(self):
        return PresupuestoNomina.objects.get(tipo="auxilio_transporte")

    def test_sin_definir_usa_200000(self):
        f = self.auxilio()
        self.assertEqual((f.base, f.enero), (200000, 220000))

    def test_editar_la_base_recalcula(self):
        r = self.client.post(reverse("nomina_base_editable", args=["auxilio_transporte"]),
                             json.dumps({"valor": 249095}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["valor"], 249095)
        f = self.auxilio()
        self.assertEqual((f.base, f.enero), (249095, round(249095 * 1.1)))
        self.assertTrue(any(d["tipo"] == "auxilio_transporte" for d in r.json()["data"]))

    def test_valor_invalido(self):
        for malo in ("abc", 0, -5):
            r = self.client.post(reverse("nomina_base_editable", args=["auxilio_transporte"]),
                                 json.dumps({"valor": malo}), content_type="application/json")
            self.assertEqual(r.status_code, 400, malo)

    def test_otro_concepto_no_tiene_base_editable(self):
        r = self.client.post(reverse("nomina_base_editable", args=["cesantias"]),
                             json.dumps({"valor": 5}), content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_pantalla_muestra_el_campo(self):
        base = tabla_nomina(self.client, "auxilio_transporte")["config"]["baseEditable"]
        self.assertEqual(base["valor"], 200000)
        self.assertIn('id="baseEditable"', pantalla_nomina("TablaNomina.jsx"))
        self.assertIsNone(tabla_nomina(self.client, "prima")["config"]["baseEditable"])


class HorasExtraSeptiembreTests(TestCase):
    """Datos reales hasta septiembre: septiembre toma su valor real (aunque sea 0)
    y el promedio va desde octubre. También si los meses reales se cambian
    después de cargar y solo se pulsa "Recalcular todo"."""

    def setUp(self):
        self.anio = timezone.localdate().year
        comunes = dict(anio=self.anio, archivo="prueba", cedula=10, nombre="ANA", nombre_cen="ALMACEN TULUA",
                       nomcosto="VENTAS")
        horas = {m: 100000 for m in MESES_N[:7]}                       # ene..jul; ago y sep en 0
        ConceptosNomina.objects.create(concepto="110", **comunes, **horas)
        ConceptosNomina.objects.create(concepto="001", concepto_f=2000000, **comunes,
                                       **{m: 2000000 for m in MESES_N[:9]})    # hay datos hasta septiembre
        self.config = origen_nomina.ConfiguracionNomina.actual()

    def horas(self):
        return PresupuestoNomina.objects.get(tipo="horas_extra")

    def test_septiembre_real_en_cero_y_promedio_desde_octubre(self):
        nomina_motor.recargar_bases()
        f = self.horas()
        self.assertEqual((f.agosto, f.septiembre), (0, 0))
        self.assertGreater(f.octubre, 0)
        self.assertEqual(f.octubre, f.diciembre)

    def test_cambiar_meses_reales_y_recalcular_todo(self):
        self.config.meses_reales = 8
        self.config.save()
        nomina_motor.recargar_bases()
        self.assertGreater(self.horas().septiembre, 0)                  # con 8 meses, septiembre es promedio
        self.config.meses_reales = 9
        self.config.save()
        nomina_motor.recalcular_todo()                                   # sin "Cargar desde Conceptos"
        f = self.horas()
        self.assertEqual(f.septiembre, 0)
        self.assertGreater(f.octubre, 0)


class RestablecerConMesesEnCeroTests(TestCase):
    """Restablecer el cálculo de una fila MANUAL: los meses que estaban en 0 se
    quedan en 0. Si todos estaban en 0 (solo se escribió la base) se calcula
    todo el año."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10)
        self.client.force_login(User.objects.create_user("admin"))

    def manual(self, meses, base=2000000, tipo="sueldos"):
        f = linea_nomina(tipo=tipo, origen="manual", base=base, clave="",
                         **{m: meses.get(m, 0) for m in MESES_N})
        f.save()
        return f

    def restablecer(self, fila, tipo="sueldos", **extra):
        datos = self.client.get(reverse("nomina_datos", args=[tipo])).json()["data"]
        for d in datos:
            if d["id"] == fila.pk:
                d["_recalcular"] = True
                d.update(extra)
        r = self.client.post(reverse("nomina_guardar", args=[tipo]), json.dumps({"filas": datos}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        fila.refresh_from_db()
        return r.json()

    def test_los_meses_en_cero_se_quedan_en_cero(self):
        f = self.manual({m: 1000 for m in MESES_N[3:]})                 # ingresa en abril
        r = self.restablecer(f)
        self.assertEqual(f.origen, "sistema")
        self.assertEqual((f.enero, f.febrero, f.marzo), (0, 0, 0))
        self.assertEqual(f.abril, 2200000)                              # base + 10 %
        self.assertEqual(f.diciembre, 2200000)
        self.assertIn("se dejaron en 0", r["msg"])
        nomina_motor.recalcular_todo()                                  # se respeta al recalcular
        f.refresh_from_db()
        self.assertEqual((f.enero, f.marzo, f.abril), (0, 0, 2200000))

    def test_ingresa_en_febrero_retroactivo_de_un_mes(self):
        f = self.manual({m: 1000 for m in MESES_N[1:]})                 # enero en 0
        self.restablecer(f)
        self.assertEqual((f.enero, f.febrero), (0, 2000000))
        self.assertEqual(f.marzo, 2200000 + 200000)                     # nuevo × 2 − pagado
        self.assertEqual(f.abril, 2200000)
        nomina_motor.recalcular_todo()                                  # se respeta al recalcular
        f.refresh_from_db()
        self.assertEqual(f.marzo, 2400000)

    def test_solo_la_base_calcula_todo_el_anio(self):
        f = self.manual({})
        self.restablecer(f)
        self.assertEqual((f.enero, f.abril, f.diciembre), (2000000, 2200000, 2200000))
        self.assertFalse(nomina_motor.meses_en_cero(f))

    def test_escribir_en_un_mes_fijo_en_cero_lo_libera(self):
        f = self.manual({m: 1000 for m in MESES_N[3:]})
        self.restablecer(f)
        datos = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        datos[0]["marzo"] = 2200000
        self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": datos}),
                         content_type="application/json")
        f.refresh_from_db()
        self.assertNotIn("marzo", nomina_motor.meses_en_cero(f))
        self.assertEqual(f.enero, 0)

    def test_promedio_sin_los_meses_en_cero(self):
        # horas extra (promedio): datos reales hasta agosto; 100.000 al mes desde abril
        config = origen_nomina.ConfiguracionNomina.actual()
        config.meses_reales = 8
        config.save()
        # (ingresó en abril: enero a marzo en 0; de septiembre a diciembre tenía valores escritos)
        f = self.manual({m: 100000 for m in MESES_N[3:]}, base=0, tipo="horas_extra")
        self.restablecer(f, tipo="horas_extra")
        self.assertEqual((f.enero, f.marzo), (0, 0))
        self.assertEqual((f.abril, f.agosto), (110000, 110000))         # real + 10 %
        self.assertEqual(f.septiembre, 110000)                          # promedio de abr-ago, sin diluir con los ceros
        self.assertEqual(f.diciembre, 110000)


class SueldosCrearEnOtrosConceptosTests(TestCase):
    """Persona nueva en Sueldos: se puede crear en cero en los conceptos que no
    dependen de Sueldos (comisiones, horas extra, medios de transporte…)."""

    def setUp(self):
        self.client.force_login(User.objects.create_user("admin"))

    def enviar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]), json.dumps({"filas": filas}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def datos(self):
        return self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]

    def tipos(self, cedula):
        return sorted(PresupuestoNomina.objects.filter(cedula=cedula).exclude(tipo="sueldos")
                      .filter(tipo__in=[c.slug for c in nomina_motor.BASE]).values_list("tipo", flat=True))

    def nueva(self, **kw):
        return {"_uid": "u1", "origen": "manual", "nombre": "", "cedula": "", "centro": "ALMACEN TULUA",
                "area": "VENTAS", "cargo": "CAJERO", "concepto": "SUELDO BASICO",
                "crear_en": ["comisiones", "horas_extra", "medios_transporte", "cesantias", "sueldos"],
                **{m: 0 for m in MESES_N}, **kw}

    def test_se_crea_en_cero_cuando_tiene_cedula(self):
        r = self.enviar([self.nueva(nombre="NUEVO")])                    # todavía sin cédula
        self.assertEqual(self.tipos(""), [])
        filas = self.datos()
        filas[0]["cedula"] = "555"
        r = self.enviar(filas)
        self.assertIn("Fila en cero creada en", r["aviso"])
        # solo conceptos base distintos de sueldos (cesantías es calculado: se ignora)
        self.assertEqual(self.tipos("555"), ["comisiones", "horas_extra", "medios_transporte"])
        otra = PresupuestoNomina.objects.get(tipo="comisiones", cedula="555")
        self.assertEqual((otra.origen, otra.nombre, otra.total, otra.area), ("manual", "NUEVO", 0, "VENTAS"))
        # no se vuelve a crear en el siguiente guardado
        self.enviar(self.datos())
        self.assertEqual(PresupuestoNomina.objects.filter(tipo="comisiones", cedula="555").count(), 1)

    def test_con_cedula_desde_el_inicio_y_sin_duplicar(self):
        linea_nomina(tipo="comisiones", cedula="777", origen="manual").save()
        self.enviar([self.nueva(cedula="777", nombre="ANA")])
        self.assertEqual(self.tipos("777"), ["comisiones", "horas_extra", "medios_transporte"])
        self.assertEqual(PresupuestoNomina.objects.filter(tipo="comisiones", cedula="777").count(), 1)

    def test_sin_elegir_no_crea_nada(self):
        self.enviar([self.nueva(cedula="888", crear_en=[])])
        self.assertEqual(self.tipos("888"), [])

    def test_la_pantalla_lista_los_conceptos(self):
        crear_en = tabla_nomina(self.client, "sueldos")["config"]["crearEnDetalle"]
        self.assertIn("Horas extra", [c["etiqueta"] for c in crear_en])
        self.assertIn('id="dlgCrearEn"', pantalla_nomina("TablaNomina.jsx"))


class AyudaTransportePegarFilaTests(TestCase):
    def test_tiene_boton_pegar_fila(self):
        self.client.force_login(User.objects.create_user("admin"))
        self.assertTrue(tabla_nomina(self.client, "ayuda_transporte")["config"]["conPegar"])
        self.assertIn('data-rol="pegar"', pantalla_nomina("TablaNomina.jsx"))


class AuxilioTransporteRepartidoPorMesTests(TestCase):
    """Una persona con el sueldo en dos filas según el mes: el auxilio de
    transporte de cada mes va a la fila que tiene sueldo ese mes (no mitad y mitad)."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1750905, incremento_salarial=0,
                                              auxilio_transporte=12, base_auxilio_transporte=249095)
        aftosa = ["mayo", "junio", "noviembre", "diciembre"]
        comunes = dict(cedula="1116250847", nombre="PANESSO BARRETO SONNIA LILIANA", origen="manual",
                       cargo="SUPERNUMERARIO", concepto="SALARIO BASICO", base=2151008)
        linea_nomina(area="PROYECTO AFTOSA GASTOS DE PERSONAL", **comunes,
                     **{m: (2344599 if m in aftosa else 0) for m in MESES_N}).save()
        linea_nomina(area="VENTAS GASTOS DE PERSONAL", **comunes,
                     **{m: (0 if m in aftosa else 2344599) for m in MESES_N}).save()
        self.aftosa = aftosa
        nomina_motor.recalcular_todo()

    def test_cada_mes_en_la_fila_con_sueldo(self):
        valor = round(249095 * 1.12)                                       # 278.986
        filas = {f.area: f for f in PresupuestoNomina.objects.filter(tipo="auxilio_transporte")}
        aftosa = filas["PROYECTO AFTOSA GASTOS DE PERSONAL"]
        ventas = filas["VENTAS GASTOS DE PERSONAL"]
        for m in MESES_N:
            esperado_aftosa = valor if m in self.aftosa else 0
            self.assertEqual((m, getattr(aftosa, m)), (m, esperado_aftosa))
            self.assertEqual((m, getattr(ventas, m)), (m, valor - esperado_aftosa))
        self.assertEqual(aftosa.total + ventas.total, valor * 12)

    def test_cuotas_mensuales_sin_valor_usa_el_factor(self):
        class F:  # fila mínima
            def __init__(self, **kw):
                self.cedula, self.factor = "1", 1
                for m in MESES_N:
                    setattr(self, m, kw.get(m, 0))
        a, b = F(enero=100), F()
        cuota = nomina_motor.cuotas_mensuales([a, b], lambda f: f.cedula)
        self.assertEqual((cuota[id(a)]["enero"], cuota[id(b)]["enero"]), (1, 0))
        self.assertEqual((cuota[id(a)]["febrero"], cuota[id(b)]["febrero"]), (0.5, 0.5))


class EditarFilaCalculadaVuelveManualTests(TestCase):
    """En TODOS los conceptos base, editar un mes o un texto de una fila calculada
    la vuelve manual (antes, en los de histórico como auxilio TBC y KIT, comisiones,
    horas extra, bolsa de consumibles o auxilio de educación seguía "calculada")."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10,
                                              incremento_ipc=5, incremento_comisiones=8)
        config = origen_nomina.ConfiguracionNomina.actual()
        config.meses_reales = 8
        config.save()
        self.client.force_login(User.objects.create_user("admin"))

    def fila(self, slug):
        f = PresupuestoNomina(tipo=slug, origen="sistema", clave="9#0", cedula="9", nombre="PRUEBA",
                              centro="ALMACEN TULUA", area="VENTAS", cargo="X", concepto="C", base=1000000,
                              historico={m: 50000 for m in nomina_motor.MESES[:8]})
        nomina_motor.aplicar_formula(f, nomina_motor.CONCEPTOS[slug], nomina_motor.Parametros.cargar())
        f.save()
        return f

    def enviar(self, slug, cambios, editados=None):
        datos = self.client.get(reverse("nomina_datos", args=[slug])).json()["data"]
        datos[0].update(cambios)
        if editados is not None:
            datos[0]["_editados"] = editados
        cuerpo = {"filas": datos, **({"con_editados": True} if editados is not None else {})}
        r = self.client.post(reverse("nomina_guardar", args=[slug]), json.dumps(cuerpo),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_todos_los_conceptos_base(self):
        for c in nomina_motor.BASE:
            for cambio in ("nombre", "marzo", "diciembre"):
                with self.subTest(concepto=c.slug, cambio=cambio):
                    f = self.fila(c.slug)
                    calculado = {m: getattr(f, m) for m in MESES_N}
                    valor = "OTRO" if cambio == "nombre" else calculado[cambio] + 12345
                    self.enviar(c.slug, {cambio: valor}, editados=[cambio])
                    f.refresh_from_db()
                    self.assertEqual(f.origen, "manual")
                    if cambio != "nombre":
                        self.assertEqual(getattr(f, cambio), valor)
                        otro = "enero" if cambio != "enero" else "febrero"
                        self.assertEqual(getattr(f, otro), calculado[otro])      # lo no editado no cambia
                    f.delete()

    def test_pantalla_vieja_no_deshace_lo_recalculado(self):
        a, b = self.fila("auxilio_tbckit"), self.fila("auxilio_tbckit")
        datos = self.client.get(reverse("nomina_datos", args=["auxilio_tbckit"])).json()["data"]
        # mientras la pantalla estaba abierta cambió el IPC y se recalculó todo
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.filter(id=1).update(incremento_ipc=20)
        nomina_motor.recalcular_todo()
        nuevo_b = PresupuestoNomina.objects.get(pk=b.pk).enero
        # la pantalla vieja edita marzo de la fila A y envía TODA la tabla con los valores viejos
        fila_a = next(d for d in datos if d["id"] == a.pk)
        fila_a["marzo"] = 777
        fila_a["_editados"] = ["marzo"]
        self.client.post(reverse("nomina_guardar", args=["auxilio_tbckit"]),
                         json.dumps({"filas": datos, "con_editados": True}), content_type="application/json")
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((b.origen, b.enero), ("sistema", nuevo_b))                # B no se tocó
        self.assertEqual((a.origen, a.marzo, a.enero), ("manual", 777, nuevo_b))   # A: solo marzo


class InteresesCesantiasPersonaEnVariasFilasTests(TestCase):
    """Misma persona en dos filas según el mes: el acumulado de intereses no se
    reinicia cuando una de las filas tiene el mes en 0 (se lleva como una sola línea)."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, intereses_cesantias=12)
        self.aftosa = ["mayo", "junio", "noviembre", "diciembre"]
        self.ces = 218544                                    # cesantías del mes de la persona
        comunes = dict(tipo="cesantias", cedula="1116250847", nombre="PANESSO BARRETO SONNIA LILIANA",
                       origen="sistema", concepto="CESANTÍAS")
        PresupuestoNomina(area="PROYECTO AFTOSA GASTOS DE PERSONAL", clave="a", **comunes,
                          **{m: (self.ces if m in self.aftosa else 0) for m in MESES_N}).save()
        PresupuestoNomina(area="VENTAS GASTOS DE PERSONAL", clave="v", **comunes,
                          **{m: (0 if m in self.aftosa else self.ces) for m in MESES_N}).save()
        ctx = nomina_motor.Contexto()
        nomina_motor.regenerar(ctx, nomina_motor.CONCEPTOS["intereses_cesantias"])
        filas = PresupuestoNomina.objects.filter(tipo="intereses_cesantias")
        self.aftosa_f = filas.get(area__startswith="PROYECTO")
        self.ventas_f = filas.get(area__startswith="VENTAS")

    def test_valores_del_ejemplo(self):
        self.assertEqual((self.aftosa_f.mayo, self.aftosa_f.junio), (19669, 24040))
        self.assertEqual(self.ventas_f.julio, 28411)
        self.assertEqual((self.aftosa_f.julio, self.ventas_f.mayo), (0, 0))

    def test_total_igual_a_una_sola_linea(self):
        una_linea = nomina_motor.intereses_acumulados({m: self.ces for m in MESES_N}, 0.12)
        self.assertAlmostEqual(self.aftosa_f.total + self.ventas_f.total, sum(una_linea.values()), delta=12)


class CalcularSoloAuxilioEducacionTests(TestCase):
    """Botón del tablero: calcula el auxilio de educación (datos del año anterior) y, como todo cambio, recalcula lo demás."""

    def setUp(self):
        self.client.force_login(User.objects.create_user("admin"))
        anio = timezone.localdate().year
        comunes = dict(archivo="prueba", cedula=10, nombre="ANA", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS")
        ConceptosNomina.objects.create(anio=anio, concepto="001", concepto_f=2000000, **comunes,
                                       **{m: 2000000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(anio=anio - 1, concepto="016", diciembre=300000, **comunes)
        self.anio = anio

    def test_boton_y_calculo(self):
        self.assertIn('id="btnCalcularEducacion"', pantalla_nomina("TableroNomina.jsx"))
        datos = tablero_nomina(self.client)
        self.assertEqual((datos["origen"]["anio_educacion"], datos["origen"]["educacion_cargado"]), (self.anio - 1, True))
        self.assertEqual(datos["urls"]["calcular_educacion"], reverse("nomina_cargar", args=["auxilio_educacion"]))
        sueldo = linea_nomina(cedula="10", origen="manual", enero=1)
        sueldo.save()
        r = self.client.post(reverse("nomina_cargar", args=["auxilio_educacion"]))
        self.assertEqual(r.json()["status"], "ok", r.content)
        self.assertTrue(PresupuestoNomina.objects.filter(tipo="auxilio_educacion", cedula="10").exists())
        sueldo.refresh_from_db()
        self.assertEqual(sueldo.enero, 1)                              # lo manual se respeta
        # como todo cambio, recalcula el resto de la nómina
        self.assertTrue(PresupuestoNomina.objects.filter(tipo="cesantias", cedula="10").exists())

    def test_sin_datos_del_anio_anterior_deshabilitado(self):
        ConceptosNomina.objects.filter(anio=self.anio - 1).delete()
        self.assertFalse(tablero_nomina(self.client)["origen"]["educacion_cargado"])
        self.assertIn("No hay datos cargados de", pantalla_nomina("TableroNomina.jsx"))


class IpcActualYEliminadosTests(TestCase):
    """Auxilio de educación = base × (1 + IPC año actual) × (1 + incremento IPC), y
    quien se eliminó de Sueldos no se carga en los demás conceptos."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, ipc_actual=5, incremento_ipc=4, salario_minimo=1423500)
        self.client.force_login(User.objects.create_user("admin"))
        anio = timezone.localdate().year
        for ced, nombre in [(10, "ANA"), (20, "LUIS")]:
            comunes = dict(archivo="prueba", cedula=ced, nombre=nombre, nombre_cen="ALMACEN TULUA", nomcosto="VENTAS")
            ConceptosNomina.objects.create(anio=anio, concepto="001", concepto_f=2000000, **comunes,
                                           **{m: 2000000 for m in MESES_N[:8]})
            ConceptosNomina.objects.create(anio=anio, concepto="389", **comunes, **{m: 300000 for m in MESES_N[:8]})
            ConceptosNomina.objects.create(anio=anio - 1, concepto="016", diciembre=100000, **comunes)
        nomina_motor.recargar_bases()

    def test_formula_auxilio_educacion(self):
        f = PresupuestoNomina.objects.get(tipo="auxilio_educacion", cedula="10")
        self.assertEqual(f.diciembre, round(100000 * 1.05 * 1.04))           # 109.200
        self.assertEqual(f.total, f.diciembre)

    def test_parametro_en_el_tablero(self):
        self.assertEqual(tablero_nomina(self.client)["parametros"]["ipcActual"], "5")
        self.assertIn("{ nombre: 'ipcActual'", pantalla_nomina("TableroNomina.jsx"))
        self.client.post(reverse("presupuestoNomina"), {"ipcActual": "10", "incrementoIPC": "4"},
                         HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        f = PresupuestoNomina.objects.get(tipo="auxilio_educacion", cedula="10")
        self.assertEqual(f.diciembre, round(100000 * 1.10 * 1.04))

    def test_eliminado_de_sueldos_no_se_carga_en_otros_conceptos(self):
        datos = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        self.client.post(reverse("nomina_guardar", args=["sueldos"]),
                         json.dumps({"filas": [d for d in datos if d["cedula"] != "20"]}),
                         content_type="application/json")
        nomina_motor.recargar_bases()
        for tipo in ("sueldos", "comisiones", "auxilio_educacion"):
            self.assertEqual(sorted(PresupuestoNomina.objects.filter(tipo=tipo).values_list("cedula", flat=True)),
                             ["10"], tipo)
        # también con el botón "Calcular auxilio de educación"
        self.client.post(reverse("nomina_cargar", args=["auxilio_educacion"]))
        self.assertFalse(PresupuestoNomina.objects.filter(tipo="auxilio_educacion", cedula="20").exists())



class BaseBonificacionFocoE17Tests(TestCase):
    """La base de la bonificación foco (quien no comisiona) sale del CONCEPTO E17 del año base."""

    def setUp(self):
        self.anio = timezone.localdate().year

    def crear(self, cedula, concepto, enero, nombre_con="CUALQUIER NOMBRE"):
        ConceptosNomina.objects.create(anio=self.anio, archivo="prueba", cedula=cedula, nombre="X",
                                       concepto=concepto, nombre_con=nombre_con, enero=enero)

    def base(self):
        ctx = nomina_motor.Contexto()
        return nomina_motor.base_bonificacion_foco(ctx, comisionan=set(), ingresos={})

    def test_usa_el_codigo_e17_aunque_el_nombre_no_diga_foco(self):
        for ced in (1, 2):
            self.crear(ced, "E17", 250000)
        self.crear(3, "E17", 260000)
        self.crear(4, "X99", 999999, nombre_con="BONIFICACION FOCO")    # el nombre ya no cuenta
        self.assertEqual(self.base(), 250000)                            # el valor que más se repite

    def test_sin_e17_usa_el_valor_por_defecto(self):
        self.crear(1, "X99", 300000, nombre_con="BONIFICACION FOCO")
        self.assertEqual(self.base(), nomina_motor.BONIFICACION_FOCO_FIJA)


class AuxilioAntiguedadTests(TestCase):
    """20 años → 2 SMMLV, 25 → 3, 30 → 4 (mínimo proyectado), en diciembre del año del presupuesto."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1000000, incremento_salarial=10)
        self.anio = timezone.localdate().year                       # año base; presupuesto = +1
        presupuesto = self.anio + 1
        self.personas = {"20": presupuesto - 20, "25": presupuesto - 25, "30": presupuesto - 30,
                         "21": presupuesto - 21, "sin": None}
        for ced, anio_ingreso in self.personas.items():
            cedula = 99 if ced == "sin" else int(ced)
            ConceptosNomina.objects.create(
                anio=self.anio, archivo="prueba", concepto="001", cedula=cedula, nombre=f"P{ced}",
                nombre_cen="ALMACEN TULUA", nomcosto="VENTAS", concepto_f=2000000,
                fecha_ingreso=datetime.date(anio_ingreso, 6, 15) if anio_ingreso else None,
                **{m: 2000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()

    def valores(self):
        return {f.cedula: (f.diciembre, f.total, f.concepto)
                for f in PresupuestoNomina.objects.filter(tipo="auxilio_antiguedad")}

    def test_valores_por_anios(self):
        v = self.valores()
        minimo = 1000000 * 1.10
        self.assertEqual(v["20"][:2], (round(2 * minimo), round(2 * minimo)))
        self.assertEqual(v["25"][0], round(3 * minimo))
        self.assertEqual(v["30"][0], round(4 * minimo))
        self.assertEqual(v["20"][2], "AUXILIO DE ANTIGÜEDAD 20 AÑOS")
        self.assertNotIn("21", v)                                     # no es 20, 25 ni 30
        self.assertNotIn("99", v)                                     # sin fecha de ingreso

    def test_sin_sueldo_en_diciembre_no_recibe(self):
        f = PresupuestoNomina.objects.get(tipo="sueldos", cedula="25")
        f.origen = "manual"
        f.diciembre = 0
        f.save()
        nomina_motor.recalcular_todo()
        self.assertNotIn("25", self.valores())

    def test_aparece_en_el_tablero(self):
        self.client.force_login(User.objects.create_user("admin"))
        etiquetas = [c["etiqueta"] for g in tablero_nomina(self.client)["grupos"] for c in g["conceptos"]]
        self.assertIn("Auxilio de antigüedad", etiquetas)
        self.assertEqual(self.client.get(reverse("nomina_tabla", args=["auxilio_antiguedad"])).status_code, 200)


class ReasignarFilaAOtraPersonaTests(TestCase):
    """Pasar una fila (p. ej. de Bonos Kyrovet) a OTRA persona que ya existe no es
    corregir una cédula: no se propaga, no se guarda corrección y cada quien
    conserva su fecha de ingreso."""

    def setUp(self):
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS")
        ConceptosNomina.objects.create(concepto="001", cedula=1116160108, nombre="HERRERA HINCAPIE ERIKA LUCIA",
                                       fecha_ingreso=datetime.date(anio, 5, 22), concepto_f=2000000,
                                       **comunes, **{m: 2000000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(nombre_con="BONOS CANASTA KYROVET", concepto="K1", cedula=555,
                                       nombre="OTRA PERSONA", fecha_ingreso=datetime.date(anio - 1, 8, 8),
                                       concepto_f=100000, **comunes)
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def test_no_se_propaga_ni_cambia_la_fecha(self):
        datos = self.client.get(reverse("nomina_datos", args=["bonos_kyrovet"])).json()["data"]
        datos[0].update(cedula="1116160108", nombre="HERRERA HINCAPIE ERIKA LUCIA",
                        _editados=["cedula", "nombre"])
        r = self.client.post(reverse("nomina_guardar", args=["bonos_kyrovet"]),
                             json.dumps({"filas": datos, "con_editados": True}), content_type="application/json")
        self.assertIn("ya es de otra persona", r.json()["aviso"])
        self.assertFalse(CorreccionPersonaNomina.objects.exists())
        fechas = nomina_motor.fechas_ingreso(timezone.localdate().year)
        self.assertEqual(fechas["1116160108"], datetime.date(timezone.localdate().year, 5, 22))

    def test_la_fecha_propia_manda_sobre_una_correccion(self):
        anio = timezone.localdate().year
        CorreccionPersonaNomina.objects.create(cedula_origen="555", cedula="1116160108")
        self.assertEqual(nomina_motor.fechas_ingreso(anio)["1116160108"], datetime.date(anio, 5, 22))

    def test_herramienta_del_tablero_no_mezcla_personas_del_excel(self):
        r = self.client.post(reverse("presupuestoNomina"),
                             {"action": "corregir_persona", "cedula_actual": "555", "cedula_nueva": "1116160108"},
                             HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["status"], "error")
        self.assertIn("ya existe en el Excel", r.json()["msg"])


class FocoCargosValorInformeTests(TestCase):
    """Cargos elegidos: la bonificación foco = valor del informe (E17) de cada mes × (1 + IPC)."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, incremento_ipc=10, salario_minimo=1423500)
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       fecha_ingreso=datetime.date(2015, 1, 1))
        for ced, cargo in [(1, "COORDINADOR"), (2, "CAJERO"), (3, "COORDINADOR"), (4, "CAJERO")]:
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", nombrecar=cargo,
                                           concepto_f=2000000, **comunes, **{m: 2000000 for m in MESES_N[:8]})
        # informe: P1 tiene foco en enero y julio; P2 en enero (base general 200.000); P3 sin E17
        ConceptosNomina.objects.create(concepto="E17", cedula=1, nombre="P1", enero=500000, julio=300000, **comunes)
        ConceptosNomina.objects.create(concepto="E17", cedula=2, nombre="P2", enero=200000, **comunes)
        ConceptosNomina.objects.create(concepto="E17", cedula=4, nombre="P4", enero=200000, **comunes)
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def foco(self):
        return {f.cedula: (f.enero, f.julio) for f in PresupuestoNomina.objects.filter(tipo="bonificaciones_foco")}

    def test_sin_cargos_elegidos_calculo_normal(self):
        f = self.foco()
        self.assertEqual(f["1"], (165000, 0))           # 75 % de la base general 200.000 × 1,10
        self.assertEqual(f["2"], (165000, 0))

    def test_cargo_elegido_toma_el_informe_mas_ipc(self):
        r = self.client.post(reverse("presupuestoNomina"), {"action": "foco_cargos_informe", "cargos": ["coordinador"]},
                             HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["status"], "ok")
        self.assertEqual(list(FocoCargoInforme.objects.values_list("cargo", flat=True)), ["COORDINADOR"])
        f = self.foco()
        self.assertEqual(f["1"], (412500, 330000))       # 500.000 y 300.000 × 1,10 · enero al 75 %
        self.assertEqual(f["2"], (165000, 0))            # CAJERO sigue con el cálculo normal (75 %)
        self.assertNotIn("3", f)                         # coordinador sin valor en el informe: no recibe
        nomina_motor.recalcular_todo()                   # se mantiene al recalcular
        self.assertEqual(self.foco()["1"], (412500, 330000))

    def test_tablero_lista_los_cargos(self):
        self.assertIn('idLista="focoCargoLista"', pantalla_nomina("TableroNomina.jsx"))
        self.assertIn("COORDINADOR", [c["cargo"] for c in tablero_nomina(self.client)["foco_cargos"]])


class BonificacionFocoEditarEliminarTests(TestCase):
    """En bonificaciones foco las filas calculadas se pueden editar (pasan a manual)
    o eliminar, y eso se respeta al recalcular."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, incremento_ipc=10, salario_minimo=1423500)
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       nombrecar="CAJERO", fecha_ingreso=datetime.date(2015, 1, 1))
        for ced in (1, 2):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", concepto_f=2000000,
                                           **comunes, **{m: 2000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def datos(self):
        return self.client.get(reverse("nomina_datos", args=["bonificaciones_foco"])).json()["data"]

    def enviar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["bonificaciones_foco"]),
                             json.dumps({"filas": filas, "con_editados": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def foco(self):
        return sorted(PresupuestoNomina.objects.filter(tipo="bonificaciones_foco")
                      .values_list("cedula", "origen", "enero"))

    def test_editar_una_calculada_pasa_a_manual_y_se_respeta(self):
        filas = self.datos()
        uno = next(f for f in filas if f["cedula"] == "1")
        uno.update(enero=123456, _editados=["enero"])
        self.enviar(filas)
        nomina_motor.recalcular_todo()
        self.assertEqual(self.foco(), [("1", "manual", 123456), ("2", "sistema", 181500)])

    def test_eliminar_una_calculada_no_vuelve(self):
        self.enviar([f for f in self.datos() if f["cedula"] != "1"])
        nomina_motor.recalcular_todo()
        self.client.post(reverse("nomina_cargar", args=["bonificaciones_foco"]))     # botón Recalcular
        self.assertEqual([c for c, *_ in self.foco()], ["2"])
        e = FilaEliminadaNomina.objects.get(tipo="bonificaciones_foco")
        nomina_motor.quitar_eliminada(e.pk)                                           # "Volver a cargar"
        nomina_motor.recalcular_todo()
        self.assertEqual([c for c, *_ in self.foco()], ["1", "2"])

    def test_restablecer_calculo_de_una_manual(self):
        filas = self.datos()
        next(f for f in filas if f["cedula"] == "1").update(enero=1, _editados=["enero"])
        self.enviar(filas)
        filas = self.datos()
        next(f for f in filas if f["cedula"] == "1")["_recalcular"] = True
        self.enviar(filas)
        self.assertEqual(self.foco(), [("1", "sistema", 181500), ("2", "sistema", 181500)])

    def test_deshacer_la_eliminacion(self):
        filas = self.datos()
        uno = next(f for f in filas if f["cedula"] == "1")
        self.enviar([f for f in filas if f["cedula"] != "1"])
        self.enviar(self.datos() + [dict(uno, id=None, _uid="u1", _restaurada=True)])
        self.assertEqual(self.foco(), [("1", "sistema", 181500), ("2", "sistema", 181500)])
        self.assertFalse(FilaEliminadaNomina.objects.exists())

    def test_sin_cambios_no_toca_nada(self):
        antes = self.foco()
        self.enviar(self.datos())
        self.assertEqual(self.foco(), antes)


class SeguridadSocialArlTests(TestCase):
    """ARL: las filas agrupadas por centro de costo usan el promedio de ARLPORC del centro;
    las filas por persona (asistencia técnica) usan el ARLPORC de la persona tal cual."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1000000, incremento_salarial=0)
        anio = timezone.localdate().year
        valores = dict(concepto="001", concepto_f=2000000, **{m: 2000000 for m in MESES_N[:8]})

        def persona(cedula, nomcosto, arl, **extra):
            ConceptosNomina.objects.create(anio=anio, archivo="prueba", cedula=cedula, nombre=f"P{cedula}",
                                           nombre_cen="ALMACEN TULUA", nomcosto=nomcosto, arlporc=arl,
                                           **(extra or valores))
        persona(1, "VENTAS", 0.522)
        persona(2, "VENTAS", 6.96)
        persona(2, "VENTAS", 0, concepto="X")               # cuenta en el promedio del centro
        persona(3, "ASISTENCIA TECNICA PROPIA", 4.35)
        persona(4, "ASISTENCIA TECNICA PROPIA", 0.522)
        nomina_motor.recargar_bases()

    def arl(self, **filtro):
        return PresupuestoNomina.objects.get(tipo="seguridad_social", concepto="APORTE A.R.L", **filtro)

    def test_agrupada_usa_el_promedio_del_centro_de_costo(self):
        promedio = round((0.522 + 6.96 + 0) / 3 / 100, 4)    # 0,0249
        self.assertEqual(self.arl(area="VENTAS").enero, round(4000000 * promedio))

    def test_por_persona_usa_el_porcentaje_del_informe(self):
        self.assertEqual(self.arl(cedula="3").enero, round(2000000 * 0.0435))
        self.assertEqual(self.arl(cedula="4").enero, round(2000000 * 0.00522))

    def test_aftosa_usa_un_solo_promedio_del_area(self):
        anio = timezone.localdate().year
        ConceptosNomina.objects.create(anio=anio, archivo="prueba", cedula=5, nombre="P5",
                                       nombre_cen="ALMACEN TULUA", concepto="001",
                                       nomcosto="PROYECTO AFTOSA GASTOS DE PERSONAL", arlporc=1.044)
        area = "PROYECTO AFTOSA GASTOS DE PERSONAL"
        # Cali y Cartago no tienen filas de aftosa en el informe: igual usan 1,04 %
        for ced, centro, valor in (("5", "ALMACEN TULUA", 2344599), ("6", "ALMACEN CALI", 2344599),
                                   ("7", "ALMACEN CARTAGO", 2118822)):
            linea_nomina(cedula=ced, centro=centro, area=area, origen="manual",
                         **{m: valor for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.assertEqual(self.arl(area=area).mayo, round((2344599 * 2 + 2118822) * 0.0104))

    def test_aftosa_sin_filas_en_el_informe_usa_1_04(self):
        area = "PROYECTO AFTOSA GASTOS DE PERSONAL"
        linea_nomina(cedula="6", centro="ALMACEN CALI", area=area, origen="manual",
                     **{m: 2344599 for m in MESES_N}).save()
        # otra área que tampoco está en el informe: sigue con el % por defecto
        linea_nomina(cedula="9", centro="OTRO", area="PROYECTO OTRO", origen="manual",
                     **{m: 1000000 for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.assertEqual(self.arl(area=area).mayo, round(2344599 * 0.0104))
        self.assertEqual(self.arl(area="PROYECTO OTRO").mayo, round(1000000 * nomina_motor.ARL_POR_DEFECTO))

    def test_centro_sin_filas_del_area_usa_el_promedio_del_area(self):
        linea_nomina(cedula="8", centro="ALMACEN CALI", area="VENTAS", origen="manual",
                     **{m: 1000000 for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        promedio = round((0.522 + 6.96 + 0) / 3 / 100, 4)
        self.assertEqual(self.arl(area="VENTAS", centro="ALMACEN CALI").enero, round(1000000 * promedio))

    def test_sin_arl_en_el_excel_usa_el_por_defecto(self):
        linea_nomina(cedula="9", centro="OTRO", area="OTRA", origen="manual",
                     **{m: 1000000 for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.assertEqual(self.arl(area="OTRA").enero, round(1000000 * nomina_motor.ARL_POR_DEFECTO))


class SeguridadSocialAltosPorDevengadoTests(TestCase):
    """Salud, SENA e ICBF: quien devenga más de 10 SMMLV en el mes (sueldo + medios de
    transporte + comisiones + horas extra) cotiza ese mes sobre todo lo que devenga.
    Caso real: gerente con base 17.275.463 (18.830.255 con 9 %) + medios de transporte."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1750905, incremento_salarial=9,
                                              incremento_ipc=7)
        comunes = dict(cedula="31793592", nombre="HINCAPIE BERMUDEZ LEIDY DIANA", centro="ALMACEN TULUA",
                       area="ADMINISTRACION DE PERSONAL", cargo="GERENTE", origen="manual")
        sueldo = [17275463, 17275463, 21939838] + [18830255] * 9
        medios = [1724817, 1724817, 2087029] + [1845554] * 9
        linea_nomina(tipo="sueldos", base=17275463, **comunes, **dict(zip(MESES_N, sueldo))).save()
        linea_nomina(tipo="medios_transporte", **comunes, **dict(zip(MESES_N, medios))).save()
        linea_nomina(tipo="sueldos", cedula="2", nombre="OTRA", centro="ALMACEN TULUA",
                     area="ADMINISTRACION DE PERSONAL", origen="manual", **{m: 3000000 for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.sueldo, self.medios = sueldo, medios

    def aporte(self, concepto):
        return PresupuestoNomina.objects.filter(tipo="seguridad_social", concepto=concepto).first()

    def test_salud_sena_icbf_desde_que_supera_el_tope(self):
        tope = 1750905 * 1.09 * 10                                    # 19.084.864
        salud = self.aporte("APORTE SALUD")
        self.assertIsNotNone(salud)
        for i, m in enumerate(MESES_N):
            devenga = self.sueldo[i] + self.medios[i]
            esperado = round(devenga * 0.085) if devenga > tope else 0
            self.assertEqual((m, getattr(salud, m)), (m, esperado))
        self.assertEqual(salud.enero, 0)                              # 19.000.280 no supera el tope
        self.assertEqual(self.aporte("APORTE SENA").abril, round((18830255 + 1845554) * 0.02))
        self.assertEqual(self.aporte("APORTE I.C.B.F").abril, round((18830255 + 1845554) * 0.03))

    def test_pension_incluye_a_todos(self):
        pension = self.aporte("APORTE PENSIÓN")
        self.assertEqual(pension.enero, round((17275463 + 1724817 + 3000000) * 0.12))


@override_settings(IMPORTAR_VENTAS_EN_SEGUNDO_PLANO=False)
class ImportarVentasComercialDosFormatosTests(TestCase):
    """El informe de ventas se acepta con los encabezados originales (MCNZONA,
    LINNOMBRE, VGRNOMBRE...) y con los del formato alterno (zona, linea_nom,
    cliente_grp_nom, ven_cc, sku...). Ambos guardan lo mismo."""

    def setUp(self):
        super().setUp()
        # el presupuesto comercial pide permiso: admin entra siempre
        self.client.force_login(User.objects.get_or_create(username="admin")[0])

    FILAS = [
        # año, mes, zona, cedula vendedor, sku, línea, grupo cliente, subtotal, costo
        (2025, 7, "001", "66728632", "2542", "MEDICAMENTOS VETERINARIOS BOVINOS", "CLIENTE", "13.700,00", "11.178,00"),
        (2025, 7, "002", "94392534", "798", "HERRAMIENTAS", "PRODUCCION", "44.579,83", "37.746,00"),
        (2025, 7, "002", "1107526548", "6194", "INSTRUMENTAL", "CLIENTE", "5.630,25", "4.781,00"),
        (2025, 7, "001", "1116235756", "100", "HERRAMIENTAS", "CLIENTE", "999.999,00", "1,00"),   # cédula excluida
        (2025, 7, "001", "66728632", "S12", "HERRAMIENTAS", "CLIENTE", "888.888,00", "1,00"),      # producto S
        (2025, 8, "001", "1116279685", "797", "HERRAMIENTAS", "CLIENTE", "-20.798,00", "-18.671,00"),
    ]

    def excel(self, columnas):
        df = pd.DataFrame([dict(zip(columnas, f)) for f in self.FILAS])
        df["extra_que_no_se_usa"] = "x"
        salida = io.BytesIO()
        df.to_excel(salida, index=False)
        salida.seek(0)
        salida.name = "ventas.xlsx"
        return salida

    def subir(self, columnas):
        r = self.client.post(reverse("importar_bd_ventas_comercial"), {"file": self.excel(columnas)})
        return r, list(views.BdVentasComercial.objects.filter(lapso__lt=202600).order_by(
            "lapso", "centro_de_operacion", "nombre_linea_n1", "nombre_clase_cliente").values(
            "lapso", "centro_de_operacion", "nombre_centro_de_operacion", "nombre_linea_n1",
            "nombre_clase_cliente", "valor_neto", "valor_costo"))

    ORIGINAL = ["YYYY", "MM", "MCNZONA", "VENCEDULA", "MCNPRODUCT", "LINNOMBRE", "VGRNOMBRE", "SUBTOTAL", "COSTO_VTA"]
    ALTERNO = ["yyyy", "mm", "zona", "ven_cc", "sku", "linea_nom", "cliente_grp_nom", "subtotal", "costo_vta"]

    def test_formato_alterno_se_importa(self):
        r, filas = self.subir(self.ALTERNO)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(filas), 4)
        buga = [f for f in filas if f["centro_de_operacion"] == 2 and f["nombre_linea_n1"] == "HERRAMIENTAS"][0]
        self.assertEqual(buga["nombre_centro_de_operacion"], "ALMACEN BUGA")
        self.assertEqual(buga["nombre_clase_cliente"], "PRODUCCION")      # tal como viene en el Excel
        self.assertAlmostEqual(buga["valor_neto"], 44579.83)
        self.assertAlmostEqual(buga["valor_costo"], 37746.0)
        self.assertIn("1 eliminada(s) por cédula excluida", r.json()["mensaje"])

    def test_ambos_formatos_guardan_lo_mismo(self):
        _, original = self.subir(self.ORIGINAL)
        _, alterno = self.subir(self.ALTERNO)
        self.assertEqual(original, alterno)

    def test_falta_columna_avisa_ambos_nombres(self):
        r, _ = self.subir([c for c in self.ALTERNO if c != "linea_nom"] + ["otra"])
        self.assertEqual(r.status_code, 400)
        self.assertIn("LINNOMBRE (o linea_nom)", r.json()["mensaje"])


class LectorExcelPorPartesTests(TestCase):
    """lector_excel lee solo las columnas pedidas, con textos compartidos y en línea."""

    def test_lee_columnas_pedidas_igual_que_pandas(self):
        from .lector_excel import leer_columnas_xlsx
        df = pd.DataFrame({"yyyy": [2025, 2025, None], "zona": ["001", "002", None],
                           "subtotal": ["13.700,00", 5630.25, None], "otra": ["a", "b", None],
                           "sku": ["S4", 798, None]})
        b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0)
        leido = leer_columnas_xlsx(b, lambda c: c != "otra")
        self.assertEqual(list(leido.columns), ["yyyy", "zona", "subtotal", "sku"])
        self.assertEqual(len(leido), 2)                       # la fila vacía no cuenta
        self.assertEqual(leido.iloc[0].tolist(), [2025, "001", "13.700,00", "S4"])
        self.assertEqual(leido.iloc[1].tolist(), [2025, "002", 5630.25, 798])

    def test_texto_en_linea_y_avance(self):
        try:
            import xlsxwriter
        except ImportError:
            self.skipTest("xlsxwriter no está instalado")
        from .lector_excel import leer_columnas_xlsx
        b = io.BytesIO()
        wb = xlsxwriter.Workbook(b, {"constant_memory": True, "in_memory": False})
        ws = wb.add_worksheet()
        ws.write_row(0, 0, ["YYYY", "LINNOMBRE"])
        for i in range(1, 6):
            ws.write_row(i, 0, [2025, f"LINEA {i}"])
        wb.close(); b.seek(0)
        avances = []
        leido = leer_columnas_xlsx(b, lambda c: True, al_avanzar=avances.append, cada=2)
        self.assertEqual(leido["LINNOMBRE"].tolist(), [f"LINEA {i}" for i in range(1, 6)])
        self.assertEqual(avances, [2, 4])


class ImportarVentasComercialSegundoPlanoTests(TransactionTestCase):
    """Por defecto el archivo se procesa en segundo plano y se consulta el estado."""

    def setUp(self):
        super().setUp()
        # el presupuesto comercial pide permiso: admin entra siempre
        self.client.force_login(User.objects.get_or_create(username="admin")[0])

    def test_procesa_y_reporta_estado(self):
        import threading, time
        prueba = ImportarVentasComercialDosFormatosTests()
        archivo = prueba.excel(ImportarVentasComercialDosFormatosTests.ALTERNO)
        r = self.client.post(reverse("importar_bd_ventas_comercial"), {"file": archivo})
        self.assertEqual(r.status_code, 202, r.content)
        url = r.json()["url_estado"]
        for hilo in threading.enumerate():
            if hilo.name.startswith("importar-ventas-"):
                hilo.join(60)
        estado = self.client.get(url).json()
        self.assertEqual(estado["status"], "ok", estado)
        self.assertEqual(estado["registros_consolidados"], 4)
        self.assertEqual(views.BdVentasComercial.objects.filter(lapso=202507).count(), 3)
        self.assertEqual(self.client.get(reverse("estado_importar_bd_ventas_comercial",
                                                 args=["0" * 32])).status_code, 404)


class DistribucionAnioSiguienteTests(TestCase):
    """El año siguiente se reparte con el % EXACTO de cada mes del año actual:
    con crecimiento positivo ningún mes queda por debajo del mismo mes actual."""

    def setUp(self):
        from .models import PresupuestoComercial
        anio = timezone.localdate().year
        ventas = [5327, 5297, 5439, 5576, 6042, 5620, 5545, 5123, 4957, 4918, 5191, 5182]
        for a in (anio - 1, anio):
            for mes, v in enumerate(ventas, 1):
                views.BdVentasComercial.objects.create(
                    lapso=a * 100 + mes, centro_de_operacion=1, nombre_centro_de_operacion="ALMACEN TULUA",
                    nombre_linea_n1="HERRAMIENTAS", nombre_clase_cliente="CLIENTES",
                    valor_neto=v * 1_000_000, valor_costo=v * 800_000)
        PresupuestoComercial.objects.create(linea="HERRAMIENTAS", year=anio, crecimiento_ventas=10,
                                            nombre_centro_de_operacion="ALMACEN TULUA",
                                            nombre_clase_cliente="CLIENTES")
        self.anio, self.ventas = anio, ventas

    def test_cada_mes_crece_lo_mismo(self):
        from . import calculo
        filas = calculo.construir_ventas("general")
        siguiente = {f["mes"]: f["total"] for f in filas if f["year"] == self.anio + 1}
        for mes, v in enumerate(self.ventas, 1):
            self.assertAlmostEqual(siguiente[mes], v * 1_000_000 * 1.10, delta=1, msg=f"mes {mes}")


class ProyeccionSinRedondeosIntermediosTests(TestCase):
    """Con crecimiento 0 el año siguiente es IGUAL al actual, mes a mes, aunque
    haya centavos (antes salían unos pesos de diferencia en esos meses)."""

    def setUp(self):
        import random
        azar = random.Random(7)
        anio = timezone.localdate().year
        filas = []
        centros = {1: "ALMACEN TULUA", 2: "ALMACEN BUGA", 3: "ALMACEN CARTAGO"}
        for a in (anio - 1, anio):
            for c, centro in centros.items():
                for seg in ("CLIENTE", "PRODUCCION", "ASOCIADO"):
                    for i in range(20):
                        for mes in range(1, 13):
                            # enero-septiembre en pesos enteros; octubre-diciembre con centavos
                            v = azar.randint(1_000, 9_000_000) + (azar.randint(1, 99) / 100 if mes >= 10 else 0)
                            filas.append(views.BdVentasComercial(
                                lapso=a * 100 + mes, centro_de_operacion=c, nombre_centro_de_operacion=centro,
                                nombre_linea_n1=f"LINEA {i}", nombre_clase_cliente=seg,
                                valor_neto=v, valor_costo=v * 0.8))
        views.BdVentasComercial.objects.bulk_create(filas)
        self.anio = anio

    def test_crecimiento_cero_da_el_mismo_valor_cada_mes(self):
        from . import calculo
        for nivel in ("general", "centro", "centro_segmento"):
            filas = calculo.construir_ventas(nivel)
            dims = [k for k in ("nombre_centro_operacion", "segmento") if k in filas[0]]
            por_anio = {}
            for f in filas:
                por_anio.setdefault(f["year"], {})[tuple(f[d] for d in dims) + (f["mes"],)] = f["total"]
            self.assertEqual(por_anio[self.anio + 1], por_anio[self.anio], nivel)


class ReemplazarAnioVentasTests(TestCase):
    """Resumen ZONA / SEGMENTO / LINEA x mes: reemplaza el valor elegido de todo el año."""

    MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO",
             "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]

    def setUp(self):
        self.client.force_login(User.objects.get_or_create(username="admin")[0])   # permiso comercial
        B = views.BdVentasComercial.objects
        comun = dict(centro_de_operacion=1, nombre_centro_de_operacion="ALMACEN TULUA")
        # 2026: una combinación que viene en el archivo y otra que no
        B.create(lapso=202601, nombre_clase_cliente="ASOCIADO", nombre_linea_n1="AGRICOLA",
                 valor_neto=1, valor_costo=500, **comun)
        B.create(lapso=202601, nombre_clase_cliente="ASOCIADO", nombre_linea_n1="AGRICOLA",
                 valor_neto=2, valor_costo=300, **comun)              # sin consolidar: se suma
        B.create(lapso=202603, nombre_clase_cliente="CLIENTES", nombre_linea_n1="FLETES",
                 valor_neto=999, valor_costo=777, **comun)
        # otro año: no se toca
        B.create(lapso=202501, nombre_clase_cliente="ASOCIADO", nombre_linea_n1="AGRICOLA",
                 valor_neto=111, valor_costo=222, **comun)

    def excel(self):
        filas = [
            ["001", "ASOCIADO", "AGRICOLA", " 13.221.110 ", " 9.859.867 ", " -   "] + [" 1.000 "] * 9 + [" 23.089.977 "],
            ["001", "ASOCIADO", "BIOLOGICO MASCOTAS", 154950, 171800, 117000] + [0] * 9 + [443750],
            ["002", "CLIENTE", "HERRAMIENTAS", "(1.500)"] + [" -   "] * 11 + [" 5 "],      # TOTAL no cuadra
            [None, None, "TOTAL", 1, 1, 1] + [1] * 9 + [12],                                  # fila de total
        ]
        df = pd.DataFrame(filas, columns=["ZONA", "SEGMENTO", "LINEA"] + self.MESES + ["TOTAL"])
        b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0); b.name = "resumen.xlsx"
        return b

    def subir(self, campo="valor_neto", anio=2026):
        return self.client.post(reverse("importar_resumen_anual_ventas"),
                                {"file": self.excel(), "campo": campo, "anio": anio})

    def valor(self, lapso, linea, campo, clase=None):
        qs = views.BdVentasComercial.objects.filter(lapso=lapso, nombre_linea_n1=linea)
        if clase:
            qs = qs.filter(nombre_clase_cliente=clase)
        return qs.aggregate(t=Sum(campo))["t"]

    def test_reemplaza_neto_y_conserva_costo(self):
        r = self.subir()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.valor(202601, "AGRICOLA", "valor_neto"), 13221110)
        self.assertEqual(self.valor(202601, "AGRICOLA", "valor_costo"), 800)       # se conserva (500 + 300)
        self.assertEqual(views.BdVentasComercial.objects.filter(lapso=202601, nombre_linea_n1="AGRICOLA").count(), 1)
        self.assertEqual(self.valor(202603, "AGRICOLA", "valor_neto"), None)        # '-' = 0 y sin costo: no se crea
        self.assertEqual(self.valor(202612, "AGRICOLA", "valor_neto"), 1000)
        self.assertEqual(self.valor(202602, "BIOLOGICO MASCOTAS", "valor_neto"), 171800)
        self.assertEqual(self.valor(202601, "HERRAMIENTAS", "valor_neto", "CLIENTE"), -1500)   # sin renombrar
        self.assertEqual(views.BdVentasComercial.objects.get(lapso=202601, nombre_linea_n1="HERRAMIENTAS")
                         .nombre_centro_de_operacion, "ALMACEN BUGA")
        # combinación que no venía: neto en 0, costo intacto
        self.assertEqual(self.valor(202603, "FLETES", "valor_neto"), 0)
        self.assertEqual(self.valor(202603, "FLETES", "valor_costo"), 777)
        # otro año intacto y la fila TOTAL ignorada
        self.assertEqual(self.valor(202501, "AGRICOLA", "valor_neto"), 111)
        self.assertFalse(views.BdVentasComercial.objects.filter(nombre_linea_n1="TOTAL").exists())
        mensaje = r.json()["mensaje"]
        self.assertIn("1 fila(s) sin zona", mensaje)
        self.assertIn("1 fila(s) donde la suma de los meses no da la columna TOTAL", mensaje)

    def test_reemplaza_costo_y_conserva_neto(self):
        self.subir(campo="valor_costo")
        self.assertEqual(self.valor(202601, "AGRICOLA", "valor_costo"), 13221110)
        self.assertEqual(self.valor(202601, "AGRICOLA", "valor_neto"), 3)
        self.assertEqual(self.valor(202603, "FLETES", "valor_neto"), 999)
        self.assertEqual(self.valor(202603, "FLETES", "valor_costo"), 0)

    def test_valida_campo_anio_y_columnas(self):
        self.assertEqual(self.subir(campo="otro").status_code, 400)
        self.assertEqual(self.subir(anio="x").status_code, 400)
        df = pd.DataFrame({"ZONA": ["001"], "LINEA": ["X"]})
        b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0); b.name = "x.xlsx"
        r = self.client.post(reverse("importar_resumen_anual_ventas"), {"file": b, "campo": "valor_neto", "anio": 2026})
        self.assertEqual(r.status_code, 400)
        self.assertIn("SEGMENTO", r.json()["mensaje"])
        self.assertEqual(self.valor(202601, "AGRICOLA", "valor_neto"), 3)           # no se tocó nada

    def test_pantalla_muestra_selector_de_anio(self):
        # React arma el selector con los años del API (el actual queda elegido)
        self.assertEqual(self.client.get(reverse("vistaImportarVentas")).status_code, 200)
        anio = timezone.now().year
        datos = self.client.get(reverse("api_comercial")).json()
        self.assertEqual(datos["anios_reemplazo"], [anio - 1, anio, anio + 1])
        self.assertEqual(datos["anio_actual"], anio)


class ModoEdicionPresupuestadoTests(TestCase):
    """Modo edición del Presupuestado general: los valores escritos a mano se
    guardan aparte, se muestran por encima del cálculo y recalcular no los toca."""

    setUp = PresupuestoCostoVentasTests.setUp
    generar = PresupuestoCostoVentasTests.generar
    costo_ppto = PresupuestoCostoVentasTests.costo_ppto
    EJECUTADO = PresupuestoCostoVentasTests.EJECUTADO
    PROYECCION = PresupuestoCostoVentasTests.PROYECCION

    def entrar(self, usuario="admin"):
        self.client.force_login(User.objects.create_user(usuario))

    def guardar(self, **datos):
        return self.client.post(reverse("guardar_ajuste_presupuestado"), json.dumps(datos),
                                content_type="application/json")

    def fila(self, sede, cuenta):
        r = self.client.get(reverse("obtener_presupuestado") + f"?sede={sede}").json()
        return next((f for f in r["data"] if f["mcncuenta"] == cuenta), None), r

    def test_valor_manual_reemplaza_al_calculado_y_queda_marcado(self):
        self.generar()
        self.entrar()
        antes, _ = self.fila("tulua", "1")
        r = self.guardar(sede="tulua", cuenta="1", mes="Marzo", valor="1.000.000", ctanombre="Ventas a crédito")
        self.assertEqual(r.status_code, 200, r.content)
        fila, resp = self.fila("tulua", "1")
        self.assertEqual(fila["Marzo"], 1_000_000)
        self.assertEqual(fila["Enero"], antes["Enero"])
        self.assertEqual(fila["total"], antes["total"] - antes["Marzo"] + 1_000_000)
        info = resp["manuales"]["1"]["Marzo"]
        self.assertEqual((info["valor"], info["calculado"], info["usuario"]), (1_000_000, antes["Marzo"], "admin"))

    def test_recalcular_no_toca_los_manuales_y_el_costo_usa_las_ventas_manuales(self):
        self.generar()
        self.entrar()
        self.guardar(sede="tulua", cuenta="1", mes=1, valor=500_000_000)
        ventas = {c: self.T.objects.get(origen="presupuestado", sede="tulua", mcncuenta=c,
                                        mcnfecha=datetime.date(self.anio + 1, 1, 1)).valor for c in ("2", "41750201")}
        pct_enero = 1_081_977_357 / (759_222_744 + 479_318_539 - 6_508_501)
        esperado = round((500_000_000 + ventas["2"] + ventas["41750201"]) * pct_enero)
        self.assertEqual(self.costo_ppto(1), esperado)            # al guardar se actualiza el costo de ventas
        self.generar()                                            # recalcular
        self.assertEqual(self.costo_ppto(1), esperado)            # ... y al recalcular también
        fila, _ = self.fila("tulua", "1")
        self.assertEqual(fila["Enero"], 500_000_000)              # el manual sigue ahí

    def test_total_suma_la_diferencia_de_las_sedes(self):
        self.generar()
        self.entrar()
        total_antes, _ = self.fila("total", "1")
        tulua, _ = self.fila("tulua", "1")
        self.guardar(sede="tulua", cuenta="1", mes="Abril", valor=tulua["Abril"] + 1234)
        total, resp = self.fila("total", "1")
        self.assertEqual(total["Abril"], total_antes["Abril"] + 1234)
        self.assertEqual(resp["manuales"]["1"]["Abril"]["sedes"][0]["sede"], "tulua")

    def test_restablecer_vuelve_al_calculado(self):
        self.generar()
        self.entrar()
        antes, _ = self.fila("tulua", "2")
        self.guardar(sede="tulua", cuenta="2", mes="Mayo", valor=7)
        r = self.guardar(sede="tulua", cuenta="2", mes="Mayo", valor=None).json()
        self.assertTrue(r["restablecido"])
        fila, resp = self.fila("tulua", "2")
        self.assertEqual(fila["Mayo"], antes["Mayo"])
        self.assertEqual(resp["manuales"], {})
        self.assertEqual(views.AjustePresupuestado.objects.count(), 0)

    def test_validaciones_y_permisos(self):
        self.entrar("otro")
        self.assertEqual(self.guardar(sede="tulua", cuenta="1", mes=1, valor=1).status_code, 403)
        self.client.logout()
        self.entrar()
        self.assertEqual(self.guardar(sede="total", cuenta="1", mes=1, valor=1).status_code, 400)
        self.assertEqual(self.guardar(sede="tulua", cuenta="CALC-VentasNetas", mes=1, valor=1).status_code, 400)
        self.assertEqual(self.guardar(sede="tulua", cuenta="1", mes=13, valor=1).status_code, 400)
        self.assertEqual(self.guardar(sede="tulua", cuenta="1", mes=1, valor="abc").status_code, 400)
        self.assertEqual(views.AjustePresupuestado.objects.count(), 0)

    def test_formatos_de_numero(self):
        self.entrar()
        for texto, esperado in (("-7.029.414", -7_029_414), ("1234,5", 1234.5), ("1234.5", 1234.5), ("$ 2.000", 2000)):
            self.guardar(sede="buga", cuenta="5105", mes=1, valor=texto)
            self.assertEqual(views.AjustePresupuestado.objects.get(sede="buga").valor, esperado, texto)

    def test_la_pagina_tiene_el_modo_edicion(self):
        self.entrar()
        self.assertTrue(config_pantalla(self.client, "presupuestado-general")["puede_editar"])
        jsx = pantalla_consolidado("PresupuestadoGeneral.jsx")
        self.assertIn('id="modoEdicionBtn"', jsx)
        self.assertIn("datos.puede_editar &&", jsx)
        js = js_estatico("presupuestado_general.js")
        self.assertIn(f"'{reverse('guardar_ajuste_presupuestado')}'", js)
        self.assertIn("const PUEDE_EDITAR       = !!CONFIG_PANTALLA.puede_editar;", js)
        self.client.logout()
        self.entrar("NICOLAS")
        self.assertTrue(config_pantalla(self.client, "presupuestado-general")["puede_editar"])


class RecalculoPorCambioEnEjecutadoTests(TestCase):
    """Si el ejecutado cambia, al abrir el Presupuestado (o el Comparativo) se
    vuelve a generar el presupuesto de ventas antes de mostrar."""

    setUp = PresupuestoCostoVentasTests.setUp
    generar = PresupuestoCostoVentasTests.generar
    costo_ppto = PresupuestoCostoVentasTests.costo_ppto
    EJECUTADO = PresupuestoCostoVentasTests.EJECUTADO
    PROYECCION = PresupuestoCostoVentasTests.PROYECCION

    def abrir(self):
        proyeccion = {"ALMACEN TULUA": {m: self.PROYECCION for m in range(1, 13)}}
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value=proyeccion):
            return self.client.get(reverse("obtener_presupuestado") + "?sede=tulua").json()

    def test_sin_cambios_no_recalcula(self):
        self.generar()
        self.client.force_login(User.objects.create_user("admin"))
        with mock.patch.object(views, "generar_presupuesto_ventas") as gen:
            r = self.abrir()
        gen.assert_not_called()
        self.assertNotIn("recalculado_por_ejecutado", r)

    def test_cambio_en_el_ejecutado_recalcula_y_conserva_manuales(self):
        self.generar()
        self.client.force_login(User.objects.create_user("admin"))
        self.client.post(reverse("guardar_ajuste_presupuestado"),
                         json.dumps({"sede": "tulua", "cuenta": "2", "mes": 3, "valor": 42}),
                         content_type="application/json")
        costo_antes = self.costo_ppto(2)
        # Cambia el ejecutado de febrero: el costo pasa de 90 % a 50 %
        self.T.objects.filter(origen="ejecutado", mcncuenta="613522",
                              mcnfecha=datetime.date(self.anio, 2, 1)).update(valor=500_000_000)
        r = self.abrir()
        self.assertTrue(r["recalculado_por_ejecutado"]["ok"], r.get("recalculado_por_ejecutado"))
        self.assertNotEqual(self.costo_ppto(2), costo_antes)
        self.assertEqual(self.costo_ppto(2), round(self.PROYECCION * 0.5))
        fila = next(f for f in r["data"] if f["mcncuenta"] == "2")
        self.assertEqual(fila["Marzo"], 42)
        # La segunda vez ya no recalcula
        self.assertNotIn("recalculado_por_ejecutado", self.abrir())

    def test_error_del_calculo_no_rompe_la_pantalla_ni_reintenta(self):
        self.generar()
        self.client.force_login(User.objects.create_user("admin"))
        self.T.objects.create(mcncuenta="1", ctanombre="Ventas a crédito", mcnfecha=datetime.date(self.anio, 3, 1),
                              valor=10, sede="tulua", origen="ejecutado")
        with mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value={}):
            r = self.client.get(reverse("obtener_presupuestado") + "?sede=tulua")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["recalculado_por_ejecutado"]["ok"])
        self.assertTrue(views.EstadoPresupuestoVentas.objects.get().ultimo_error)
        with mock.patch.object(views, "generar_presupuesto_ventas") as gen:
            self.client.get(reverse("obtener_presupuestado") + "?sede=tulua")
        gen.assert_not_called()

    def test_si_nunca_se_genero_no_hace_nada(self):
        self.client.force_login(User.objects.create_user("admin"))
        with mock.patch.object(views, "generar_presupuesto_ventas") as gen:
            self.abrir()
        gen.assert_not_called()


class HuellaEjecutadoTests(TestCase):
    def test_huella_admite_fechas_y_decimales_de_la_configuracion(self):
        import decimal
        cfg = {"VentasNetas": {"cuentas": ["1"], "actualizado": timezone.now()},
               "x": decimal.Decimal("1.5"), "d": datetime.date(2026, 1, 1)}
        with mock.patch("presupuestoApp.subtotales.configuracion_subtotales", return_value=cfg):
            h1 = views.huella_ejecutado()
            h2 = views.huella_ejecutado()
        self.assertTrue(h1)
        self.assertEqual(h1, h2)

    def test_si_la_huella_falla_igual_se_genera(self):
        with mock.patch.object(views, "huella_ejecutado", side_effect=TypeError("x")), \
             mock.patch.object(views, "_proyeccion_ventas_por_centro", return_value={}):
            with self.assertRaises(ValueError):      # sigue hasta el cálculo (sin proyección), no TypeError
                views.generar_presupuesto_ventas()


class CuentasVentasParaAftosaYAsistenciaTests(TestCase):
    """Proyecto aftosa y asistencia técnica (convenio y propia) llevan, por concepto,
    las cuentas 54… de VENTAS GASTOS DE PERSONAL; AT convenio + horas extra → 54050501.
    No importa el CODCOSTO propio del área (020301, 0101…): nunca toman una 51…."""

    AREAS = ("PROYECTO AFTOSA GASTOS DE PERSONAL", "ASISTENCIA TECNICA PROPIA", "Asistencia Técnica Convenio")

    def setUp(self):
        from .models_nomina import ConceptosNomina
        anio = timezone.localdate().year
        filas = [  # (nomcosto, codcosto, código, nombre del concepto, cuenta, veces)
            ("VENTAS GASTOS DE PERSONAL", "020201", "001", "SUELDO BASICO", "54050601", 5),
            ("VENTAS GASTOS DE PERSONAL", "020201", "114", "HORAS EXTRAS DIURNAS", "54051501", 3),
            ("VENTAS GASTOS DE PERSONAL", "020201", "", "CESANTIAS", "54053001", 2),
            ("VENTAS GASTOS DE PERSONAL", "020201", "", "AYUDA DE TRANSPORTE", "54059901", 1),
            ("VENTAS GASTOS DE PERSONAL", "020201", "001", "SUELDO BASICO", "51050601", 1),   # no es 54: no cuenta
            ("PROYECTO AFTOSA GASTOS DE PERSONAL", "0101", "001", "SUELDO BASICO", "52050601", 4),
            ("ASISTENCIA TECNICA CONVENIO", "020301", "001", "SUELDO BASICO", "73050601", 4),
            ("ASISTENCIA TECNICA PROPIA", "020301", "001", "SUELDO BASICO", "73050602", 4),
            ("ADMINISTRACION", "0101", "001", "SUELDO BASICO", "51050601", 4),
        ]
        for nomcosto, codcosto, codigo, nombre, cuenta, veces in filas:
            for _ in range(veces):
                ConceptosNomina.objects.create(anio=anio, archivo="prueba", nomcosto=nomcosto, codcosto=codcosto,
                                               concepto=codigo, nombre_con=nombre, cuenta=cuenta)
        self.ctx = nomina_motor.Contexto()

    def cuenta(self, area, tipo, concepto, cargo=""):
        return self.ctx.cuenta(area, tipo, concepto, cargo)

    def test_cuentas_por_concepto_iguales_a_ventas(self):
        """Cada concepto lleva la misma cuenta que tiene en VENTAS GASTOS DE PERSONAL (020201)."""
        casos = [("sueldos", "SALARIO BASICO", "", "54050301"),
                 ("cesantias", "CESANTÍAS", "", "54051001"),
                 ("intereses_cesantias", "INTERESES CESANTÍAS", "", "54051101"),
                 ("prima", "PRIMA LEGAL", "", "54051201"),
                 ("vacaciones", "VACACIONES", "", "54051601"),
                 ("seguridad_social", "APORTE SALUD", "", "540523"),
                 ("seguridad_social", "APORTE A.R.L", "", "540525"),
                 ("seguridad_social", "APORTE PENSIÓN", "", "540524"),
                 ("seguridad_social", "APORTE CAJAS DE COMPENSACIÓN", "", "540526"),
                 ("auxilio_transporte", "AUXILIO DE TRANSPORTE", "", "54050901"),
                 ("medios_transporte", "MEDIOS DE TRANSPORTE", "", "54059501"),
                 ("bonos_kyrovet", "BONOS CANASTA KYROVET", "", "54059505"),
                 ("comisiones", "COMISIONES", "", "540506"),
                 ("cesantias", "CESANTÍAS", "APRENDIZ DEL SENA REFORMA", "54051002")]
        for area in self.AREAS:
            for tipo, concepto, cargo, esperada in casos:
                with self.subTest(area=area, concepto=concepto, cargo=cargo):
                    self.assertEqual(self.cuenta(area, tipo, concepto, cargo), esperada)
                    self.assertEqual(esperada, nomina_motor.cuenta_por_regla(concepto, "020201", cargo))

    def test_sin_regla_usa_los_datos_de_ventas(self):
        for area in self.AREAS:
            # el mismo concepto en ConceptosNomina de ventas (solo cuentas 54)
            self.assertEqual(self.cuenta(area, "sueldos", "SUELDO BASICO"), "54050601", area)
            self.assertEqual(self.cuenta(area, "ayuda_transporte", "AYUDA DE TRANSPORTE"), "54059901", area)
            # ni regla ni concepto en ventas: la cuenta 54 más usada del área de ventas
            self.assertEqual(self.cuenta(area, "otro", "CONCEPTO RARO"), "54050601", area)

    def test_auxilio_tbc_y_kit(self):
        """Auxilio de movilización TBC y KIT → 54059502 en aftosa y asistencia técnica."""
        for area in self.AREAS + ("ASISTENCIA TECNICA CONVENIOS",):
            for concepto in ("AUXILIO DE MOVILIZACIÓN TBC Y KIT DE BRUCELA", "Auxilio de movilizacion TBC y KIT",
                             "AUXILIO TBC Y KIT", "OTRO NOMBRE DEL INFORME"):
                with self.subTest(area=area, concepto=concepto):
                    self.assertEqual(self.cuenta(area, "auxilio_tbckit", concepto), "54059502")

    def test_horas_extra(self):
        for area in ("ASISTENCIA TECNICA CONVENIO", "ASISTENCIA TECNICA CONVENIOS", "Asistencia Técnica Convenios"):
            self.assertEqual(self.cuenta(area, "horas_extra", "HORAS EXTRA"), "54050501", area)
            self.assertEqual(self.cuenta(area, "", "HORA EXTRA NOCTURNA 75%"), "54050501", area)
            self.assertEqual(self.cuenta(area, "", "HORA DOMINICAL DIURNA O FESTIVA 115%"), "54050501", area)
            # fija para AT convenios, también para el aprendiz de reforma
            self.assertEqual(self.cuenta(area, "horas_extra", "HORAS EXTRA", "APRENDIZ DEL SENA REFORMA"),
                             "54050501", area)
        # las otras áreas: la de horas extra de ventas según el concepto y el cargo
        for area in ("ASISTENCIA TECNICA PROPIA", "PROYECTO AFTOSA GASTOS DE PERSONAL"):
            self.assertEqual(self.cuenta(area, "horas_extra", "HORAS EXTRA"), "54050501", area)
            self.assertEqual(self.cuenta(area, "horas_extra", "HORAS EXTRA", "APRENDIZ DEL SENA REFORMA"),
                             "54050502", area)

    def test_las_demas_areas_no_cambian(self):
        self.assertEqual(self.cuenta("ADMINISTRACION", "sueldos", "SUELDO BASICO"), "51050601")
        self.assertEqual(self.cuenta("VENTAS GASTOS DE PERSONAL", "horas_extra", "HORAS EXTRA"),
                         nomina_motor.cuenta_para(nomina_motor.mapa_cuentas(self.ctx.anio), "VENTAS GASTOS DE PERSONAL"))

    def test_asignar_cuentas_ignora_el_codcosto_propio(self):
        """020301 (AT) daba 510525 para la ARL y 0101 (aftosa) daba 51… en todo: ahora 54… de ventas."""
        filas = [("ASISTENCIA TECNICA CONVENIO", "horas_extra", "HORAS EXTRA", "ASESOR", "54050501"),
                 ("ASISTENCIA TECNICA PROPIA", "seguridad_social", "APORTE A.R.L", "ASESOR", "540525"),
                 ("ASISTENCIA TECNICA PROPIA", "sueldos", "SALARIO BASICO", "ASESOR", "54050301"),
                 ("PROYECTO AFTOSA GASTOS DE PERSONAL", "sueldos", "SALARIO BASICO", "ASESOR", "54050301"),
                 ("PROYECTO AFTOSA GASTOS DE PERSONAL", "cesantias", "CESANTÍAS", "ASESOR", "54051001"),
                 ("PROYECTO AFTOSA GASTOS DE PERSONAL", "seguridad_social", "APORTE SENA", "ASESOR", "54050601"),
                 ("PROYECTO AFTOSA GASTOS DE PERSONAL", "cesantias", "CESANTÍAS",
                  "APRENDIZ DEL SENA REFORMA", "54051002"),
                 ("ASISTENCIA TECNICA PROPIA", "auxilio_tbckit", "AUXILIO TBC Y KIT", "ASESOR", "54059502"),
                 ("ASISTENCIA TECNICA CONVENIO", "auxilio_tbckit", "AUX. TBC KIT", "ASESOR", "54059502"),
                 ("PROYECTO AFTOSA GASTOS DE PERSONAL", "auxilio_tbckit",
                  "AUXILIO DE MOVILIZACIÓN TBC Y KIT DE BRUCELA", "ASESOR", "54059502"),
                 ("ADMINISTRACION", "auxilio_tbckit", "AUXILIO TBC Y KIT", "ASESOR", "54059502"),
                 ("ADMINISTRACION", "sueldos", "SALARIO BASICO", "ASESOR", "510503")]
        for i, (area, tipo, concepto, cargo, _) in enumerate(filas):
            linea_nomina(cedula=str(i), area=area, tipo=tipo, concepto=concepto, cargo=cargo,
                         cuenta="x", codcosto="").save()
        nomina_motor.asignar_cuentas()
        guardadas = {(f.area, f.concepto, f.cargo): f for f in PresupuestoNomina.objects.all()}
        for area, _, concepto, cargo, esperada in filas:
            with self.subTest(area=area, concepto=concepto, cargo=cargo):
                self.assertEqual(guardadas[(area, concepto, cargo)].cuenta, esperada)
        # el CODCOSTO de la fila sigue siendo el de su área (020301 pide destino al subir)
        self.assertEqual(guardadas[("ASISTENCIA TECNICA PROPIA", "APORTE A.R.L", "ASESOR")].codcosto, "020301")
        self.assertEqual(guardadas[("PROYECTO AFTOSA GASTOS DE PERSONAL", "SALARIO BASICO", "ASESOR")].codcosto, "0101")
        self.assertTrue(all(c.startswith("54") for c in PresupuestoNominaMes.objects.exclude(
            area="ADMINISTRACION", tipo="sueldos").values_list("cuenta", flat=True)))


class CodigoCostoPorCuentaTests(TestCase):
    """Presupuesto por área: 5105… va al código de costo 0101 y 5405… al 020201,
    sin importar el centro; las demás cuentas, el código de su centro."""

    def test_regla(self):
        from .models_presupuesto import codigo_costo
        self.assertEqual(codigo_costo("ALMACEN TULUA", 51050601), "0101")
        self.assertEqual(codigo_costo("ADMINISTRACIÓN", "510506"), "0101")
        self.assertEqual(codigo_costo("ADMINISTRACIÓN", 540506), "020201")
        self.assertEqual(codigo_costo("ALMACEN CALI", "54050501"), "020201")
        self.assertEqual(codigo_costo("ALMACEN CALI", 541001), "020202")      # otra 54: el del centro
        self.assertEqual(codigo_costo("ADMINISTRACIÓN", 511001), "0102")
        self.assertEqual(codigo_costo("DESCONOCIDO", 511001, "9999"), "9999")

    def test_al_guardar_y_al_subir_a_cuenta5(self):
        from .models_presupuesto import filas_verticales
        filas = [{"zonnombre": "ALMACEN TULUA", "mcncuenta": 540506, "mcnccosto": "020202", "enero": 10},
                 {"zonnombre": "ADMINISTRACIÓN", "mcncuenta": 510506, "mcnccosto": "0102", "enero": 10},
                 {"zonnombre": "ALMACEN BUGA", "mcncuenta": 541001, "mcnccosto": "", "enero": 10}]
        regs = filas_verticales(filas, area="logistica", etapa="aprobado", version=1)
        self.assertEqual({(r.mcncuenta, r.mcnccosto) for r in regs},
                         {(540506, "020201"), (510506, "0101"), (541001, "020202")})
        for r in regs:
            r.save()
        # Aunque lo guardado tenga un código viejo, al subir manda la cuenta
        from .models_presupuesto import PresupuestoArea
        PresupuestoArea.objects.filter(mcncuenta=540506).update(mcnccosto="020202")
        movs, _, _ = vpa._movimientos_cuenta5("logistica", vpa.SEDE_CONFIG["logistica"], timezone.now())
        self.assertEqual({(m.mcncuenta, m.mcnccosto) for m in movs},
                         {("540506", "020201"), ("510506", "0101"), ("541001", "020202")})

    def test_la_grilla_aplica_la_regla(self):
        import pathlib
        js = (pathlib.Path(__file__).parent / "static/js/grilla_presupuesto.js").read_text(encoding="utf-8")
        self.assertEqual(js.count("row.mcnccosto = codigoCostoFila(row)"), 2)    # al cambiar cuenta y centro
        self.assertIn("mcnccosto: codigoCostoFila({ zonnombre: nombreCen, mcncuenta: codigoCuenta })", js)

class DistribucionActivarDesactivarTests(TestCase):
    """Una distribución se puede desactivar sin borrarla: la persona vuelve a su
    centro/área de origen y, al activarla, se reparte otra vez igual."""

    def setUp(self):
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="prueba", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS",
                       nombrecar="ASESOR", cuenta="520506")
        for cedula, nombre in [(111, "ANA PEREZ"), (222, "LUIS PEREZ")]:
            ConceptosNomina.objects.create(concepto="001", cedula=cedula, nombre=nombre,
                                           concepto_f=3000000, **comunes,
                                           **{m: 3000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.reparto = [{"centro": "ALMACEN BUGA", "area": "VENTAS", "porcentaje": 60},
                        {"centro": "ALMACEN CALI", "area": "VENTAS", "porcentaje": 40}]
        nomina_motor.guardar_distribucion(["111", "222"], self.reparto)
        self.client.force_login(User.objects.create_user("admin"))

    def centros(self, cedula, tipo="sueldos"):
        return sorted(PresupuestoNomina.objects.filter(tipo=tipo, cedula=cedula)
                      .values_list("centro", flat=True))

    def total(self, cedula, tipo="sueldos"):
        return sum(f.total for f in PresupuestoNomina.objects.filter(tipo=tipo, cedula=cedula))

    def activar(self, cedulas, activa):
        r = self.client.post(reverse("nomina_distribucion_activar"),
                             json.dumps({"cedulas": cedulas, "activa": activa}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_desactivar_vuelve_al_origen_sin_borrar(self):
        total = self.total("111")
        self.assertEqual(self.centros("111"), ["ALMACEN BUGA", "ALMACEN CALI"])
        r = self.activar(["111"], False)
        self.assertIn("desactivada", r["msg"])
        self.assertEqual(self.centros("111"), ["ALMACEN TULUA"])
        self.assertEqual(self.centros("111", "cesantias"), ["ALMACEN TULUA"])   # derivados recalculados
        self.assertEqual(self.total("111"), total)
        self.assertEqual(DistribucionNomina.objects.filter(cedula="111").count(), 2)  # no se borra
        self.assertEqual(self.centros("222"), ["ALMACEN BUGA", "ALMACEN CALI"])  # los demás no cambian
        lista = {d["cedula"]: d for d in r["distribuciones"]}
        self.assertFalse(lista["111"]["activa"])
        self.assertTrue(lista["222"]["activa"])
        self.assertEqual(len(lista["111"]["reparto"]), 2)

    def test_activar_de_nuevo_reparte_igual(self):
        antes = sorted(PresupuestoNomina.objects.filter(tipo="sueldos", cedula="111")
                       .values_list("centro", "enero", "marzo", "diciembre"))
        self.activar(["111"], False)
        self.activar(["111"], True)
        despues = sorted(PresupuestoNomina.objects.filter(tipo="sueldos", cedula="111")
                         .values_list("centro", "enero", "marzo", "diciembre"))
        self.assertEqual(antes, despues)

    def test_desactivada_se_respeta_al_recargar_desde_conceptos(self):
        self.activar(["111"], False)
        nomina_motor.recargar_bases()
        self.assertEqual(self.centros("111"), ["ALMACEN TULUA"])
        self.assertEqual(self.centros("222"), ["ALMACEN BUGA", "ALMACEN CALI"])

    def test_desactivar_todas_y_mensaje_si_ya_estaba(self):
        self.activar(["111", "222"], False)
        self.assertFalse(DistribucionNomina.objects.filter(activa=True).exists())
        r = self.activar(["111"], False)
        self.assertIn("ya estaba desactivada", r["msg"])

    def test_aplicar_de_nuevo_la_deja_activa(self):
        self.activar(["111"], False)
        nomina_motor.guardar_distribucion(["111"], self.reparto)
        self.assertTrue(all(DistribucionNomina.objects.filter(cedula="111").values_list("activa", flat=True)))
        self.assertEqual(self.centros("111"), ["ALMACEN BUGA", "ALMACEN CALI"])

    def test_sin_distribucion_guardada_es_error(self):
        r = self.client.post(reverse("nomina_distribucion_activar"),
                             json.dumps({"cedulas": ["999"], "activa": False}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_panel_tiene_el_interruptor(self):
        self.assertIn('id="ndDesactivarTodas"', pantalla_nomina("TablaNomina.jsx"))
        config = tabla_nomina(self.client, "todos")["config"]
        self.assertTrue(config["conDistribucion"])
        self.assertEqual(config["urls"]["activarDistribucion"], reverse("nomina_distribucion_activar"))


class SueldosBorrarEneroTests(TestCase):
    """Sueldos: borrar enero (la persona ingresa en febrero) deja la fila
    calculada con enero fijo en 0 y marzo con UN mes de retroactivo; el
    "Restablecer cálculo" ya no vuelve a generar enero."""

    BASE = 3771852

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=9)
        ConceptosNomina.objects.create(anio=timezone.localdate().year, archivo="x", nombre_cen="ALMACEN TULUA",
                                       nomcosto="VENTAS", nombrecar="ASESOR", cuenta="520506", concepto="001",
                                       cedula=111, nombre="ANA", concepto_f=self.BASE,
                                       **{m: self.BASE for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))
        self.nuevo = round(self.BASE * 1.09)                               # 4.111.319

    def enviar(self, **cambios):
        filas = self.client.get(reverse("nomina_datos", args=["sueldos"])).json()["data"]
        filas[0].update(cambios)
        r = self.client.post(reverse("nomina_guardar", args=["sueldos"]),
                             json.dumps({"con_editados": True, "filas": filas}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return PresupuestoNomina.objects.get(tipo="sueldos", cedula="111")

    def assertUnMesDeRetroactivo(self, f):
        self.assertEqual((f.origen, f.enero, f.febrero, f.abril), ("sistema", 0, self.BASE, self.nuevo))
        self.assertAlmostEqual(f.marzo, 2 * self.BASE * 1.09 - self.BASE, delta=2)   # nuevo × 2 − pagado
        self.assertEqual(nomina_motor.meses_en_cero(f), {"enero"})

    def test_borrar_enero_recalcula_marzo_sin_volverse_manual(self):
        self.assertUnMesDeRetroactivo(self.enviar(enero=0, _editados=["enero"]))

    def test_borrar_y_restablecer_en_el_mismo_envio(self):
        self.assertUnMesDeRetroactivo(self.enviar(enero=0, _editados=["enero"], _recalcular=True))

    def test_restablecer_despues_no_regenera_enero(self):
        self.enviar(enero=0, _editados=["enero"])
        self.assertUnMesDeRetroactivo(self.enviar(_recalcular=True))
        nomina_motor.recalcular_todo()
        self.assertUnMesDeRetroactivo(PresupuestoNomina.objects.get(tipo="sueldos", cedula="111"))

    def test_fila_que_ya_era_manual_con_enero_en_cero(self):
        PresupuestoNomina.objects.filter(tipo="sueldos").update(origen="manual")
        f = PresupuestoNomina.objects.get(tipo="sueldos"); f.enero = 0; f.save()
        self.assertUnMesDeRetroactivo(self.enviar(_recalcular=True))

    def test_escribir_otro_valor_sigue_volviendo_manual(self):
        f = self.enviar(enero=123, _editados=["enero"])
        self.assertEqual((f.origen, f.enero), ("manual", 123))

    def test_volver_a_escribir_enero_lo_libera(self):
        self.enviar(enero=0, _editados=["enero"])
        f = self.enviar(enero=self.BASE, _editados=["enero"])
        self.assertEqual((f.origen, f.enero), ("sistema", self.BASE))
        self.assertAlmostEqual(f.marzo, self.nuevo + 2 * (self.nuevo - self.BASE), delta=2)
        self.assertFalse(nomina_motor.meses_en_cero(f))


class AuxilioTransporteManualTests(TestCase):
    """El auxilio de transporte se puede ajustar a mano: editar una fila calculada
    (pasa a manual), agregar una persona, eliminar una fila o restablecer el
    cálculo. Lo manual se respeta al recalcular y llega a cesantías y prima."""

    AUXILIO = 220000                     # base 200.000 + 10 %

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10,
                                              auxilio_transporte=10, cesantias=8.33, prima=8.33)
        comunes = dict(anio=timezone.localdate().year, archivo="prueba", nombre_cen="ALMACEN TULUA",
                       nomcosto="VENTAS", nombrecar="CAJERO", cuenta="520506")
        for ced in (1, 2):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", concepto_f=1500000,
                                           **comunes, **{m: 1500000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def datos(self):
        return self.client.get(reverse("nomina_datos", args=["auxilio_transporte"])).json()["data"]

    def enviar(self, filas):
        r = self.client.post(reverse("nomina_guardar", args=["auxilio_transporte"]),
                             json.dumps({"filas": filas, "con_editados": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def auxilio(self):
        return sorted(PresupuestoNomina.objects.filter(tipo="auxilio_transporte")
                      .values_list("cedula", "origen", "enero"))

    def cesantias_enero(self, cedula):
        return PresupuestoNomina.objects.get(tipo="cesantias", cedula=cedula).enero

    def test_pantalla_editable(self):
        config = tabla_nomina(self.client, "auxilio_transporte")["config"]
        self.assertEqual(config["urls"]["guardar"], reverse("nomina_guardar", args=["auxilio_transporte"]))
        self.assertFalse(config["soloLectura"])                          # agregar y restablecer cálculo
        self.assertIsNotNone(config["baseEditable"])                     # la base sigue editable
        barra = pantalla_nomina("TablaNomina.jsx")
        rama = "{config.soloAgregar && (" if config.get("derivado") else "{!config.derivado && !config.soloLectura && ("
        barra = barra.split(rama)[1].split("</>")[0]
        self.assertIn('data-rol="agregar"', barra)
        self.assertIn('data-rol="recalcular"', barra)

    def test_editar_pasa_a_manual_se_respeta_y_llega_a_cesantias(self):
        antes = self.cesantias_enero("1")
        filas = self.datos()
        next(f for f in filas if f["cedula"] == "1").update(enero=123456, _editados=["enero"])
        self.enviar(filas)
        self.assertAlmostEqual(self.cesantias_enero("1") - antes, (123456 - self.AUXILIO) * 0.0833, delta=2)
        nomina_motor.recalcular_todo()
        self.client.post(reverse("nomina_base_editable", args=["auxilio_transporte"]),
                         json.dumps({"valor": 300000}), content_type="application/json")
        self.assertEqual(self.auxilio(), [("1", "manual", 123456), ("2", "sistema", 330000)])

    def test_agregar_persona_a_mano(self):
        nueva = {"id": None, "_uid": "u1", "origen": "manual", "cedula": "9", "nombre": "NUEVA",
                 "centro": "ALMACEN TULUA", "area": "VENTAS", "concepto": "AUXILIO DE TRANSPORTE",
                 **{m: 0 for m in MESES_N}, "junio": 250000, "base": 0, "factor": 1}
        self.enviar(self.datos() + [nueva])
        nomina_motor.recalcular_todo()
        self.assertIn(("9", "manual", 0), self.auxilio())
        self.assertEqual(PresupuestoNomina.objects.get(tipo="auxilio_transporte", cedula="9").junio, 250000)

    def test_eliminar_una_calculada_no_vuelve(self):
        self.enviar([f for f in self.datos() if f["cedula"] != "1"])
        nomina_motor.recalcular_todo()
        self.assertEqual([c for c, *_ in self.auxilio()], ["2"])

    def test_restablecer_calculo(self):
        filas = self.datos()
        next(f for f in filas if f["cedula"] == "1").update(enero=1, _editados=["enero"])
        self.enviar(filas)
        filas = self.datos()
        next(f for f in filas if f["cedula"] == "1")["_recalcular"] = True
        self.enviar(filas)
        self.assertEqual(self.auxilio(), [("1", "sistema", self.AUXILIO), ("2", "sistema", self.AUXILIO)])

    def test_sin_cambios_no_toca_nada(self):
        antes = self.auxilio()
        self.enviar(self.datos())
        self.assertEqual(self.auxilio(), antes)


class SeguridadSocialArlPorCargoTests(TestCase):
    """Filas por persona: si la persona no tiene ARLPORC se busca el de su cargo
    (NOMBRECAR); si el cargo tampoco tiene, el promedio del centro."""

    AREA = "ASISTENCIA TECNICA PROPIA"

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1000000, incremento_salarial=0)
        self.anio = timezone.localdate().year
        # el cargo TECNICO DE CAMPO tiene 2,436 % dos veces y 4,35 % una vez → 2,436 %
        for ced, arl in ((1, 2.436), (2, 2.436), (3, 4.35)):
            self.persona(ced, "TECNICO DE CAMPO", arl)
        self.persona(4, "TECNICO DE CAMPO", None)                 # sin ARL propia
        self.persona(5, "TECNICO DE CAMPO", 0)                    # 0 = sin dato
        self.persona(6, "CARGO SIN ARL", None)
        nomina_motor.recargar_bases()

    def persona(self, cedula, cargo, arl):
        ConceptosNomina.objects.create(anio=self.anio, archivo="prueba", cedula=cedula, nombre=f"P{cedula}",
                                       nombre_cen="ALMACEN TULUA", nomcosto=self.AREA, nombrecar=cargo,
                                       arlporc=arl, concepto="001", concepto_f=2000000,
                                       **{m: 2000000 for m in MESES_N[:8]})

    def arl(self, cedula):
        return PresupuestoNomina.objects.get(tipo="seguridad_social", concepto="APORTE A.R.L", cedula=cedula).enero

    def test_con_arl_propia_no_cambia(self):
        self.assertEqual(self.arl("3"), round(2000000 * 0.0435))

    def test_sin_arl_propia_usa_la_del_cargo(self):
        self.assertEqual(self.arl("4"), round(2000000 * 0.02436))
        self.assertEqual(self.arl("5"), round(2000000 * 0.02436))

    def test_cargo_escrito_distinto_en_una_fila_manual(self):
        linea_nomina(cedula="7", nombre="NUEVO", cargo="Técnico  de campo", centro="ALMACEN TULUA",
                     area=self.AREA, origen="manual", **{m: 1000000 for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.assertEqual(self.arl("7"), round(1000000 * 0.02436))

    def test_cargo_sin_arl_usa_el_promedio_del_centro(self):
        promedio = round((2.436 + 2.436 + 4.35 + 0) / 4 / 100, 4)   # ARLPORC no vacíos del centro/área
        self.assertEqual(self.arl("6"), round(2000000 * promedio))


class DistribucionSinRecalcularTests(TestCase):
    """Aplicar una distribución solo reparte los valores que ya existen: no se
    recalcula nada, no aparecen filas fantasma, lo manual se respeta y lo
    eliminado sigue eliminado (también después de "Recalcular todo")."""

    DESTINOS = [("ALMACEN TULUA", "VENTAS GASTOS DE PERSONAL", 18), ("ALMACEN BUGA", "VENTAS GASTOS DE PERSONAL", 18),
                ("ALMACEN CARTAGO", "VENTAS GASTOS DE PERSONAL", 18), ("ALMACEN CALI", "VENTAS GASTOS DE PERSONAL", 18),
                ("ALMACEN TULUA", "ADMINISTRACION DE PERSONAL", 18),
                ("ALMACEN TULUA", "ASISTENCIA TECNICA CONVENIO", 5), ("ALMACEN TULUA", "ASISTENCIA TECNICA PROPIA", 5)]

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=9,
                                              auxilio_transporte=10, cesantias=8.33, prima=8.33, vacaciones=4.17,
                                              intereses_cesantias=12, incremento_ipc=5, incremento_comisiones=5)
        comunes = dict(anio=timezone.localdate().year, archivo="x", nombre_cen="ALMACEN TULUA",
                       nomcosto="VENTAS GASTOS DE PERSONAL", nombrecar="ASESOR", cuenta="520506")
        for ced in (1, 2):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", concepto_f=1800000,
                                           **comunes, **{m: 1800000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(concepto="389", cedula=1, nombre="P1", **comunes,
                                       **{m: (300000 if i in (2, 5) else 0) for i, m in enumerate(MESES_N[:8])})
        ConceptosNomina.objects.create(concepto="011", cedula=1, nombre="P1", concepto_f=100000, **comunes,
                                       **{m: 100000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()

    def distribuir(self):
        nomina_motor.guardar_distribucion(["1"], [{"centro": c, "area": a, "porcentaje": p}
                                                  for c, a, p in self.DESTINOS])

    def totales(self, cedula=None):
        qs = PresupuestoNomina.objects.all() if cedula is None else PresupuestoNomina.objects.filter(cedula=cedula)
        salida = {}
        for f in qs:
            meses = salida.setdefault(f.tipo, dict.fromkeys(MESES_N, 0))
            for m in MESES_N:
                meses[m] += getattr(f, m)
        return salida

    def filas(self, tipo, cedula="1"):
        return sorted(PresupuestoNomina.objects.filter(tipo=tipo, cedula=cedula)
                      .values_list("centro", "area", "origen", "total"))

    def test_los_totales_de_cada_mes_no_cambian_ni_un_peso(self):
        antes = self.totales()
        self.distribuir()
        self.assertEqual(self.totales(), antes)

    def test_las_demas_personas_no_se_tocan(self):
        antes = {(f.pk, f.tipo, f.total) for f in PresupuestoNomina.objects.filter(cedula="2")}
        seguridad = sorted(PresupuestoNomina.objects.filter(tipo="seguridad_social").values_list("pk", "total"))
        self.distribuir()
        self.assertEqual({(f.pk, f.tipo, f.total) for f in PresupuestoNomina.objects.filter(cedula="2")}, antes)
        self.assertEqual(sorted(PresupuestoNomina.objects.filter(tipo="seguridad_social")
                                .values_list("pk", "total")), seguridad)

    def test_reparte_todos_los_conceptos_de_la_persona(self):
        self.distribuir()
        for tipo in ("sueldos", "comisiones", "medios_transporte", "cesantias", "prima", "auxilio_transporte"):
            self.assertEqual(len(self.filas(tipo)), 7, tipo)
        cali = PresupuestoNomina.objects.get(tipo="cesantias", cedula="1", centro="ALMACEN CALI")
        self.assertEqual(cali.clave, "1|ALMACEN CALI|VENTAS GASTOS DE PERSONAL")

    def test_auxilio_eliminado_no_reaparece(self):
        aux = PresupuestoNomina.objects.get(tipo="auxilio_transporte", cedula="1")
        FilaEliminadaNomina.objects.create(tipo="auxilio_transporte", llave=aux.clave, nombre="P1")
        aux.delete()
        self.distribuir()
        self.assertEqual(self.filas("auxilio_transporte"), [])
        nomina_motor.recalcular_todo()
        self.assertEqual(self.filas("auxilio_transporte"), [])

    def test_foco_manual_se_reparte_como_manual_sin_duplicados(self):
        PresupuestoNomina.objects.filter(tipo="bonificaciones_foco", cedula="1").update(
            origen="manual", **{m: (700000 if m == "enero" else 0) for m in MESES_N}, total=700000)
        self.distribuir()
        filas = self.filas("bonificaciones_foco")
        self.assertEqual(len(filas), 7)
        self.assertEqual({o for *_, o, _ in filas}, {"manual"})
        self.assertEqual(sum(t for *_, t in filas), 700000)
        nomina_motor.recalcular_todo()                                  # sigue sin duplicarse
        self.assertEqual(self.filas("bonificaciones_foco"), filas)

    def test_quitar_la_distribucion_vuelve_al_origen_sin_recalcular(self):
        antes = self.totales()
        PresupuestoNomina.objects.filter(tipo="prima", cedula="1").update(enero=12345)   # valor "raro" a propósito
        con_raro = self.totales("1")["prima"]["enero"]
        self.distribuir()
        nomina_motor.quitar_distribucion(["1"])
        for tipo in ("sueldos", "cesantias", "prima", "auxilio_transporte"):
            self.assertEqual({(c, a) for c, a, *_ in self.filas(tipo)},
                             {("ALMACEN TULUA", "VENTAS GASTOS DE PERSONAL")}, tipo)
        self.assertEqual(self.totales("1")["prima"]["enero"], con_raro)              # no se recalculó
        self.assertEqual(self.totales()["sueldos"], antes["sueldos"])


class ArlElegidaPorCargoTests(TestCase):
    """Asistencia técnica: se elige con qué ARL se calcula cada cargo. La ARL
    propia de la persona (Excel) manda; la elegida reemplaza a la automática
    (la más frecuente del cargo) para quien no trae ARL."""

    AREA = "ASISTENCIA TECNICA CONVENIO"

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1000000, incremento_salarial=0)
        self.anio = timezone.localdate().year
        # TECNICO DE CAMPO: 2,436 % (2 personas) y 4,35 % (1 persona) → automática 2,436 %
        for ced, arl in ((1, 2.436), (2, 2.436), (3, 4.35)):
            self.persona(ced, "TECNICO DE CAMPO", arl)
        self.persona(4, "Técnico de campo", None)                 # sin ARL propia
        self.persona(5, "VENDEDOR", 0.522, area="VENTAS")          # no es de asistencia técnica
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def persona(self, cedula, cargo, arl, area=None):
        ConceptosNomina.objects.create(anio=self.anio, archivo="prueba", cedula=cedula, nombre=f"P{cedula}",
                                       nombre_cen="ALMACEN TULUA", nomcosto=area or self.AREA, nombrecar=cargo,
                                       arlporc=arl, concepto="001", concepto_f=2000000,
                                       **{m: 2000000 for m in MESES_N[:8]})

    def arl(self, cedula):
        return PresupuestoNomina.objects.get(tipo="seguridad_social", concepto="APORTE A.R.L", cedula=cedula).enero

    def elegir(self, porcentaje, cargo="TECNICO DE CAMPO"):
        r = self.client.post(reverse("nomina_arl_cargo_guardar"),
                             json.dumps({"cargo": cargo, "porcentaje": porcentaje}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_lista_los_cargos_de_asistencia_con_sus_arl(self):
        data = self.client.get(reverse("nomina_arl_cargos")).json()["data"]
        self.assertEqual([c["cargo"] for c in data], ["TECNICO DE CAMPO"])            # VENDEDOR no
        cargo = data[0]
        self.assertEqual((cargo["personas"], cargo["sin_arl"]), (4, 1))
        self.assertEqual(cargo["opciones"], [{"porcentaje": 2.436, "personas": 2},
                                             {"porcentaje": 4.35, "personas": 1}])
        self.assertAlmostEqual(cargo["automatica"], 2.436)
        self.assertIsNone(cargo["elegida"])

    def test_sin_eleccion_usa_la_automatica(self):
        self.assertEqual(self.arl("4"), round(2000000 * 0.02436))

    def test_la_elegida_se_usa_para_quien_no_trae_arl(self):
        r = self.elegir(4.35)
        self.assertIn("4,35 %", r["msg"])
        self.assertEqual(self.arl("4"), round(2000000 * 0.0435))
        self.assertEqual(r["cargos"][0]["elegida"], 4.35)
        nomina_motor.recalcular_todo()                                  # se respeta al recalcular
        self.assertEqual(self.arl("4"), round(2000000 * 0.0435))

    def test_la_arl_propia_del_excel_manda(self):
        self.elegir(4.35)
        self.assertEqual(self.arl("1"), round(2000000 * 0.02436))

    def test_volver_a_automatica(self):
        self.elegir(4.35)
        self.elegir(None)
        self.assertFalse(ArlCargoNomina.objects.exists())
        self.assertEqual(self.arl("4"), round(2000000 * 0.02436))

    def test_valor_invalido(self):
        r = self.client.post(reverse("nomina_arl_cargo_guardar"),
                             json.dumps({"cargo": "TECNICO DE CAMPO", "porcentaje": 150}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_panel_solo_en_seguridad_social(self):
        self.assertIn('id="panelArlCargo"', pantalla_nomina("TablaNomina.jsx"))
        config = tabla_nomina(self.client, "seguridad_social")["config"]
        self.assertTrue(config["conArlCargo"])
        self.assertEqual(config["urls"]["arlCargos"], reverse("nomina_arl_cargos"))
        self.assertFalse(tabla_nomina(self.client, "prima")["config"]["conArlCargo"])


class FocoDescuentoComisionanTests(TestCase):
    """Bonificación foco: a TODOS se les paga el 75 % de enero (descuento del 25 %),
    comisionen o no y estén o no en la lista "sin comisión". Julio va completo."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_ipc=10,
                                              incremento_comisiones=0)
        config = origen_nomina.ConfiguracionNomina.actual()
        config.meses_reales = 8
        config.save()
        comunes = dict(anio=timezone.localdate().year, archivo="prueba", nombre_cen="ALMACEN TULUA",
                       nomcosto="VENTAS", nombrecar="CAJERO", fecha_ingreso=datetime.date(2015, 1, 1))
        for ced in (1, 2, 3):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", concepto_f=2000000,
                                           **comunes, **{m: 2000000 for m in MESES_N[:8]})
        for ced in (1, 2):                                   # comisionan 600.000 al mes (ene-ago)
            ConceptosNomina.objects.create(concepto="389", cedula=ced, nombre=f"P{ced}",
                                           **comunes, **{m: 600000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(concepto="E17", cedula=3, nombre="P3", enero=200000, **comunes)
        FocoSinComision.objects.create(cedula="2", nombre="P2")          # en la lista: base general
        # P4 comisiona poco: 200.000 al mes (ene-ago)
        ConceptosNomina.objects.create(concepto="001", cedula=4, nombre="P4", concepto_f=2000000,
                                       **comunes, **{m: 2000000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(concepto="389", cedula=4, nombre="P4",
                                       **comunes, **{m: 200000 for m in MESES_N[:8]})
        # P5 ingresó el 1 de julio del año base (180 días) y comisiona 100.000 en julio y agosto
        nuevo = dict(comunes, fecha_ingreso=datetime.date(comunes["anio"], 7, 1))
        ConceptosNomina.objects.create(concepto="001", cedula=5, nombre="P5", concepto_f=2000000,
                                       **nuevo, **{m: 2000000 for m in MESES_N[6:8]})
        ConceptosNomina.objects.create(concepto="389", cedula=5, nombre="P5",
                                       **nuevo, **{m: 100000 for m in MESES_N[6:8]})
        nomina_motor.recargar_bases()

    def foco(self, cedula):
        f = PresupuestoNomina.objects.get(tipo="bonificaciones_foco", cedula=cedula)
        return f.enero, f.julio

    def test_quien_comisiona_tiene_25_de_descuento_solo_en_enero(self):
        # enero: promedio anual de comisiones reales 600.000 − 25 % → 450.000
        # julio: mitad del promedio presupuestado ene-jun (600.000) = 300.000, sin descuento
        self.assertEqual(self.foco("1"), (450000, 300000))

    def test_lista_sin_comision_tambien_75(self):
        self.assertEqual(self.foco("2"), (165000, 0))                      # (200.000 + 10 % IPC) × 75 %

    def test_quien_no_comisiona_tambien_75(self):
        self.assertEqual(self.foco("3"), (165000, 0))

    def test_si_queda_por_debajo_de_la_base_recibe_la_base(self):
        # promedio 200.000 < base 220.000 → base × 75 % = 165.000 (lo mismo que quien no
        # comisiona) · julio sin cambio (200.000 / 2)
        self.assertEqual(self.foco("4"), (165000, 100000))

    def test_la_base_minima_es_proporcional_a_los_dias(self):
        # promedio anual (200.000 + 4 × 100.000) / 12 = 50.000
        # base de quien trabajó 180 días: 220.000 / 360 × 180 = 110.000 → 110.000 × 75 % = 82.500
        self.assertEqual(self.foco("5")[0], 82500)

    def test_nadie_que_comisiona_recibe_menos_que_quien_no(self):
        self.assertGreaterEqual(self.foco("4")[0], self.foco("3")[0])

    def test_si_queda_por_encima_se_deja_el_calculo(self):
        self.assertEqual(self.foco("1")[0], 450000)                         # 450.000 > 220.000

    def test_cargo_nuevo_que_no_esta_en_el_informe_no_toma_la_base(self):
        # persona agregada a mano en el presupuesto (no está en el Excel): sin comisiones
        # reales su enero es 0 y NO sube a la base; julio sale de lo presupuestado
        for tipo, valor in (("sueldos", 2000000), ("comisiones", 400000)):
            linea_nomina(tipo=tipo, cedula="9", nombre="VACANTE ASESOR", cargo="CAJERO", origen="manual",
                         centro="ALMACEN TULUA", area="VENTAS", **{m: valor for m in MESES_N}).save()
        nomina_motor.recalcular_todo()
        self.assertEqual(self.foco("9"), (0, 200000))
        self.assertEqual(self.foco("4")[0], 165000)                         # los del informe sí (75 % de la base)


class CualquierCambioRecalculaTodoTests(TestCase):
    """Cualquier cambio, en el concepto que sea, recalcula todo el presupuesto de nómina."""

    def setUp(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10,
                                              incremento_ipc=10, auxilio_transporte=10, cesantias=8.33,
                                              prima=8.33)
        comunes = dict(anio=timezone.localdate().year, archivo="x", nombre_cen="ALMACEN TULUA",
                       nomcosto="VENTAS", nombrecar="CAJERO", cuenta="520506")
        for ced in (1, 2):
            ConceptosNomina.objects.create(concepto="001", cedula=ced, nombre=f"P{ced}", concepto_f=2000000,
                                           **comunes, **{m: 2000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()
        self.client.force_login(User.objects.create_user("admin"))

    def editar_foco(self):
        filas = self.client.get(reverse("nomina_datos", args=["bonificaciones_foco"])).json()["data"]
        next(f for f in filas if f["cedula"] == "1").update(enero=5, _editados=["enero"])
        r = self.client.post(reverse("nomina_guardar", args=["bonificaciones_foco"]),
                             json.dumps({"filas": filas, "con_editados": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_un_cambio_en_un_concepto_sin_dependientes_recalcula_los_demas(self):
        # Se "desactualizan" a propósito cesantías y seguridad social (como si un parámetro
        # hubiera cambiado sin recalcular). Editar bonificación foco, de la que no depende
        # nada, antes no las tocaba; ahora las recalcula.
        PresupuestoNomina.objects.filter(tipo__in=["cesantias", "seguridad_social"]).update(enero=1)
        r = self.editar_foco()
        self.assertFalse(PresupuestoNomina.objects.filter(tipo="cesantias", enero=1).exists())
        self.assertFalse(PresupuestoNomina.objects.filter(tipo="seguridad_social", enero=1).exists())
        self.assertIn("Todo el presupuesto de nómina recalculado", r["msg"])

    def test_tambien_recalcula_las_formulas_de_los_conceptos_base(self):
        PresupuestoNomina.objects.filter(tipo="sueldos", cedula="2").update(abril=1)   # calculada, desactualizada
        self.editar_foco()
        self.assertEqual(PresupuestoNomina.objects.get(tipo="sueldos", cedula="2").abril, 2200000)

    def test_lo_manual_se_respeta(self):
        self.editar_foco()
        f = PresupuestoNomina.objects.get(tipo="bonificaciones_foco", cedula="1")
        self.assertEqual((f.origen, f.enero), ("manual", 5))


class CuentasPorConceptoYCodcostoTests(TestCase):
    """La cuenta depende del concepto + CODCOSTO (+ cargo para aprendices de
    reforma), no del área. Sin regla, se conserva la cuenta del área."""

    R = "APRENDIZ DEL SENA REFORMA"
    # (concepto en el aplicativo, codcosto, cargo, cuenta esperada) — tal como lo pidió el usuario
    ESPERADO = [
        ("SALARIO BASICO", "020201", "", "54050301"), ("SALARIO BASICO", "020301", "", "54050301"),
        ("SALARIO BASICO", "0101", "", "510503"), ("SALARIO BASICO", "020401", "", "510503"),
        ("APORTE A.R.L", "020201", "", "540525"), ("APORTE A.R.L", "0101", "", "510525"),
        ("APORTE A.R.L", "020401", "", "510525"), ("APORTE A.R.L", "020301", "", "510525"),
        ("APORTE CAJAS DE COMPENSACIÓN", "020201", "", "540526"), ("APORTE CAJAS DE COMPENSACIÓN", "020301", "", "540526"),
        ("APORTE CAJAS DE COMPENSACIÓN", "0101", "", "510526"), ("APORTE CAJAS DE COMPENSACIÓN", "020401", "", "510526"),
        ("APORTE I.C.B.F", "0101", "", "510527"),
        ("APORTE PENSIÓN", "020201", "", "540524"), ("APORTE PENSIÓN", "020301", "", "540524"),
        ("APORTE PENSIÓN", "0101", "", "510524"), ("APORTE PENSIÓN", "020401", "", "510524"),
        ("APORTE SALUD", "020201", "", "540523"), ("APORTE SALUD", "0101", "", "510523"),
        ("APORTE SENA", "0101", "", "510528"),
        ("AUXILIO DE ANTIGÜEDAD 30 AÑOS", "020201", "", "540522"),
        ("AUXILIO DE ANTIGÜEDAD 20 AÑOS", "020201", "", "540522"),
        ("AUXILIO DE EDUCACIÓN", "020201", "", "540522"), ("AUXILIO DE EDUCACIÓN", "020301", "", "540522"),
        ("AUXILIO DE EDUCACIÓN", "0101", "", "510522"),
        ("AUXILIO DE MOVILIZACIÓN", "020201", "", "54059502"), ("AUXILIO DE MOVILIZACIÓN", "020301", "", "54059502"),
        ("AUXILIO DE MOVILIZACIÓN", "0101", "", "51059502"),
        ("AUXILIO DE MOVILIZACIÓN BOLSA DE CONSUMIBLES", "020201", "", "54059502"),
        ("AUXILIO DE MOVILIZACIÓN BOLSA DE CONSUMIBLES", "020301", "", "54059502"),
        ("AUXILIO DE MOVILIZACIÓN TBC Y KIT DE BRUCELA", "020301", "", "54059502"),
        ("AUXILIO DE TRANSPORTE", "020201", "", "54050901"), ("AUXILIO DE TRANSPORTE", "020301", "", "54050901"),
        ("AUXILIO DE TRANSPORTE", "020201", R, "54050902"),
        ("AUXILIO DE TRANSPORTE", "020401", "", "510509"), ("AUXILIO DE TRANSPORTE", "0101", "", "510509"),
        ("BONIFICACIÓN", "0101", "", "510519"), ("BONIFICACIÓN FOCO", "0101", "", "510519"),
        ("BONIFICACIÓN", "020201", "", "540519"), ("BONIFICACIÓN FOCO", "020301", "", "540519"),
        ("BONOS CANASTA KYROVET", "0101", "", "510519"), ("BONOS CANASTA KYROVET", "020201", "", "54059505"),
        ("BONOS CANASTA KYROVET", "020301", "", "54059505"),
        ("CESANTÍAS", "0101", "", "510510"), ("CESANTÍAS", "020401", "", "510510"),
        ("CESANTÍAS", "020201", "", "54051001"), ("CESANTÍAS", "020301", "", "54051001"),
        ("CESANTÍAS", "020201", R, "54051002"),
        ("COMISIONES", "020201", "", "540506"), ("COMISIONES", "020301", "", "540506"),
        ("HORAS EXTRA", "0101", "", "510505"), ("HORAS EXTRA", "020201", "", "54050501"),
        ("HORAS EXTRA", "020201", R, "54050502"),
        ("INTERESES CESANTÍAS", "0101", "", "510511"), ("INTERESES CESANTÍAS", "020401", "", "510511"),
        ("INTERESES CESANTÍAS", "020201", "", "54051101"), ("INTERESES CESANTÍAS", "020301", "", "54051101"),
        ("INTERESES CESANTÍAS", "020201", R, "54051102"),
        ("MEDIOS DE TRANSPORTE", "0101", "", "51059501"), ("MEDIOS DE TRANSPORTE", "020201", "", "54059501"),
        ("MEDIOS DE TRANSPORTE", "020301", "", "54059501"),
        ("PRIMA LEGAL", "0101", "", "510512"), ("PRIMA LEGAL", "020401", "", "510512"),
        ("PRIMA LEGAL", "020201", "", "54051201"), ("PRIMA LEGAL", "020301", "", "54051201"),
        ("PRIMA LEGAL", "020201", R, "54051202"),
        ("SALARIO APRENDIZ", "020201", "", "54050302"), ("SALARIO APRENDIZ REFORMA", "020201", "", "54050302"),
        ("VACACIONES", "0101", "", "510516"), ("VACACIONES", "020401", "", "510516"),
        ("VACACIONES", "020201", "", "54051601"), ("VACACIONES", "020301", "", "54051601"),
        ("VACACIONES", "020201", R, "54051602"),
    ]

    def test_cada_regla_pedida(self):
        for concepto, codcosto, cargo, cuenta in self.ESPERADO:
            with self.subTest(concepto=concepto, codcosto=codcosto, cargo=cargo):
                self.assertEqual(nomina_motor.cuenta_por_regla(concepto, codcosto, cargo), cuenta)

    def test_auxilio_tbc_y_kit_en_cualquier_codcosto(self):
        for codcosto in ("020201", "020301", "0101", "020401", "020202", ""):
            for concepto in ("AUXILIO DE MOVILIZACIÓN TBC Y KIT DE BRUCELA", "AUXILIO DE MOVILIZACION TBC Y KIT",
                             "AUXILIO TBC Y KIT"):
                with self.subTest(codcosto=codcosto, concepto=concepto):
                    self.assertEqual(nomina_motor.cuenta_por_regla(concepto, codcosto), "54059502")
            # con otro nombre, por el tipo del concepto
            self.assertEqual(nomina_motor.cuenta_por_regla("AUX TBC KIT", codcosto, "", "auxilio_tbckit"), "54059502")
        self.assertEqual(nomina_motor.cuenta_por_regla("AUX TBC KIT", "020301"), "")       # sin tipo no se adivina

    def test_nombres_del_informe_como_alias(self):
        for concepto, cuenta in (("APORTE PATRONAL AFP", "540524"), ("PROVISION CESANTIAS", "54051001"),
                                 ("HORA EXTRA NOCTURNA 75%", "54050501"), ("BONOS CANASTA", "54059505"),
                                 ("BONIFICACION MERA LIBERALIDAD", "540519")):
            self.assertEqual(nomina_motor.cuenta_por_regla(concepto, "020201"), cuenta, concepto)

    def test_tildes_mayusculas_y_ceros_a_la_izquierda(self):
        self.assertEqual(nomina_motor.cuenta_por_regla("cesantias", "20201"), "54051001")
        self.assertEqual(nomina_motor.cuenta_por_regla("Salario  Básico", "101"), "510503")

    def test_sin_regla_queda_vacio(self):
        self.assertEqual(nomina_motor.cuenta_por_regla("APORTE SENA", "020201"), "")    # SENA solo 0101
        self.assertEqual(nomina_motor.cuenta_por_regla("OTRO CONCEPTO", "0101"), "")

    def test_de_punta_a_punta(self):
        from .models import ParametrosPresupuestos
        ParametrosPresupuestos.objects.create(id=1, salario_minimo=1423500, incremento_salarial=10,
                                              cesantias=8.33, prima=8.33, auxilio_transporte=10)
        anio = timezone.localdate().year
        comunes = dict(anio=anio, archivo="x", nombre_cen="ALMACEN TULUA", nomcosto="VENTAS GASTOS DE PERSONAL",
                       codcosto="020201", cuenta="999999")             # la cuenta del área ya no manda
        ConceptosNomina.objects.create(concepto="001", nombre_con="SALARIO BASICO", cedula=1, nombre="P1",
                                       nombrecar="ASESOR", concepto_f=2000000, **comunes,
                                       **{m: 2000000 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(concepto="006", nombre_con="SALARIO APRENDIZ REFORMA", cedula=2,
                                       nombre="P2", nombrecar="APRENDIZ DEL SENA REFORMA", concepto_f=1423500,
                                       **comunes, **{m: 1423500 for m in MESES_N[:8]})
        ConceptosNomina.objects.create(concepto="001", nombre_con="SALARIO BASICO", cedula=3, nombre="P3",
                                       nombrecar="CONTADOR", concepto_f=2000000, anio=anio, archivo="x",
                                       nombre_cen="ALMACEN TULUA", nomcosto="CONTABILIDAD", codcosto="0101",
                                       cuenta="888888", **{m: 2000000 for m in MESES_N[:8]})
        nomina_motor.recargar_bases()

        def cuenta(tipo, cedula, **extra):
            return PresupuestoNomina.objects.get(tipo=tipo, cedula=cedula, **extra).cuenta
        self.assertEqual(cuenta("sueldos", "1"), "54050301")
        self.assertEqual(cuenta("cesantias", "1"), "54051001")
        self.assertEqual(cuenta("cesantias", "2"), "54051002")                  # aprendiz de reforma
        self.assertEqual(cuenta("aprendiz", "2"), "54050302")
        self.assertEqual(cuenta("sueldos", "3"), "510503")
        self.assertEqual(cuenta("prima", "3"), "510512")
        self.assertEqual(PresupuestoNomina.objects.get(tipo="seguridad_social", concepto="APORTE PENSIÓN",
                                                       area="VENTAS GASTOS DE PERSONAL").cuenta, "540524")
        # sin regla: conserva la cuenta del área (APORTE SENA solo tiene regla para 0101)
        linea_nomina(tipo="sueldos", concepto="OTRO", cedula="9", area="VENTAS GASTOS DE PERSONAL",
                     cuenta="", codcosto="", origen="manual").save()
        nomina_motor.asignar_cuentas()
        self.assertEqual(cuenta("sueldos", "9"), "999999")

