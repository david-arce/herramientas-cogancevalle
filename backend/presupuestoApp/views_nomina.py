"""
Vistas del presupuesto de nómina.

Antes: ~150 funciones generadas (tabla principal, auxiliar, guardar,
guardar_temp, subir, borrar, cargar... × 18 conceptos) y 36 templates.
Ahora: 8 vistas que reciben el concepto en la URL y un solo template.

Toda la lógica de cálculo está en nomina_motor.py.

Las pantallas (tablero y tabla de cada concepto) son de React: sus URLs sirven la SPA
y los datos salen de api_tablero_nomina / api_tabla_nomina. Las acciones siguen en
las mismas URLs de siempre. Todo exige el presupuesto de Nómina (requiere_nomina).
"""
import dataclasses
import datetime as dt
import json

from functools import wraps

import pandas as pd
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
from django.http import Http404, HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from herramientas_cg.frontend import es_api, pantalla_react

from . import nomina_conceptos as origen
from . import nomina_motor as nomina
from .models import ParametrosPresupuestos
from .decoradores import espera_json
from .models_nomina import ConceptosNomina
from .views_asignaciones import puede_entrar
from .views_presupuesto_areas import APROBADORES

TODOS = 'todos'   # slug de la vista consolidada (todos los conceptos juntos)

# Destinos habituales del panel de distribución (vista consolidada).
# Se pueden agregar otros desde la pantalla.
DESTINOS = [
    {'etiqueta': 'Ventas Tuluá', 'centro': 'ALMACEN TULUA', 'area': 'VENTAS GASTOS DE PERSONAL'},
    {'etiqueta': 'Ventas Buga', 'centro': 'ALMACEN BUGA', 'area': 'VENTAS GASTOS DE PERSONAL'},
    {'etiqueta': 'Ventas Cartago', 'centro': 'ALMACEN CARTAGO', 'area': 'VENTAS GASTOS DE PERSONAL'},
    {'etiqueta': 'Ventas Cali', 'centro': 'ALMACEN CALI', 'area': 'VENTAS GASTOS DE PERSONAL'},
    {'etiqueta': 'Administración', 'centro': 'ALMACEN TULUA', 'area': 'ADMINISTRACION DE PERSONAL'},
    {'etiqueta': 'AT-1 (convenio)', 'centro': 'ALMACEN TULUA', 'area': 'ASISTENCIA TECNICA CONVENIO'},
    {'etiqueta': 'AT-4 (propia)', 'centro': 'ALMACEN TULUA', 'area': 'ASISTENCIA TECNICA PROPIA'},
]

# Valores habituales de cada porcentaje, para avisar si uno queda muy fuera de rango
RANGOS_PARAMETROS = {
    'incremento_salarial': (0, 30), 'incremento_ipc': (0, 30), 'incremento_comisiones': (0, 30),
    'ipc_actual': (0, 30),
    'auxilio_transporte': (0, 30), 'cesantias': (5, 12), 'intereses_cesantias': (8, 15),
    'prima': (5, 12), 'vacaciones': (2, 8),
}

CAMPOS_PARAMETROS = {
    'incrementoSalarial': 'incremento_salarial',
    'incrementoIPC': 'incremento_ipc',
    'ipcActual': 'ipc_actual',
    'auxilioTransporte': 'auxilio_transporte',
    'cesantias': 'cesantias',
    'interesesCesantias': 'intereses_cesantias',
    'prima': 'prima',
    'vacaciones': 'vacaciones',
    'salarioMinimo': 'salario_minimo',
    'incrementoComisiones': 'incremento_comisiones',
    'baseAuxilioTransporte': 'base_auxilio_transporte',
}


# Parámetros en pesos (los demás son porcentajes y deben estar entre 0 y 100)
PARAMETROS_EN_PESOS = {'salario_minimo', 'base_auxilio_transporte'}


def leer_parametro(valor):
    """Número escrito en la pantalla de parámetros, con coma o con punto decimal:
    '7,44' / '7.44' → 7.44 · '1.423.500' / '1,423,500' / '1.423.500,50' → 1423500(.5).
    Vacío → None. Si no es un número → ValueError."""
    texto = str(valor or '').strip().replace(' ', '').replace('%', '').replace('$', '')
    if not texto:
        return None
    if ',' in texto and '.' in texto:
        # el último separador es el decimal; el otro, de miles
        miles = '.' if texto.rfind(',') > texto.rfind('.') else ','
        texto = texto.replace(miles, '').replace(',', '.')
    elif texto.count(',') > 1 or texto.count('.') > 1:
        texto = texto.replace(',', '').replace('.', '')          # solo separadores de miles
    else:
        texto = texto.replace(',', '.')                          # una coma = decimal
    return float(texto)


def valor_parametro(valor):
    """Cómo se muestra un parámetro en su campo: 7.44 → '7,44', 12.0 → '12', None → ''."""
    if valor is None:
        return ''
    return f'{valor:.6f}'.rstrip('0').rstrip('.').replace('.', ',')


def _parametros_del_formulario(post):
    """{campo: valor} leído del formulario y la lista de errores (si hay, no se guarda nada)."""
    valores, errores = {}, []
    for variable, campo in CAMPOS_PARAMETROS.items():
        crudo = post.get(variable)
        etiqueta = nomina.ETIQUETAS_PARAMETRO.get(campo, campo)
        try:
            valor = leer_parametro(crudo)
        except ValueError:
            errores.append(f"{etiqueta}: '{crudo}' no es un número")
            continue
        if valor is not None and valor < 0:
            errores.append(f'{etiqueta}: no puede ser negativo')
        elif valor is not None and campo not in PARAMETROS_EN_PESOS and valor > 100:
            errores.append(f'{etiqueta}: {valor_parametro(valor)} % es demasiado alto '
                           f'(¿quiso escribir {valor_parametro(valor / 100)}?)')
        valores[campo] = valor
    return valores, errores


# ══════════════════════════════════════════════════════════════════════
#  Utilidades
# ══════════════════════════════════════════════════════════════════════

def _concepto_o_404(tipo):
    try:
        return nomina.obtener(tipo)
    except KeyError:
        raise Http404(f'Concepto de nómina desconocido: {tipo}')


def _error(mensaje, codigo=400):
    return JsonResponse({'status': 'error', 'msg': mensaje}, status=codigo)


SIN_PERMISO = '⛔ No tienes permisos para acceder a esta página.'


def puede_nomina(usuario, con_aprobador=False):
    """Quién entra a nómina: "admin" + los usuarios con Nómina asignada (Ajustes → Asignación
    de presupuestos). `con_aprobador`: también el aprobador (las descargas de su barra lateral)."""
    return puede_entrar(usuario, 'nomina') or (con_aprobador and usuario.username in APROBADORES)


def requiere_nomina(vista=None, *, con_aprobador=False):
    """Toda vista de nómina (página, datos o acción) pasa por aquí.
    Sin sesión: login (o 401 en JSON). Sin permiso: 403 en JSON para el API y las peticiones
    de la pantalla; la página de error de React (con el motivo) para lo que se abre en el navegador."""
    def decorador(funcion):
        @wraps(funcion)
        def envuelta(request, *args, **kwargs):
            json_ = es_api(request) or espera_json(request)
            if not request.user.is_authenticated:
                if json_:
                    return JsonResponse({'status': 'error', 'success': False,
                                         'msg': 'Tu sesión terminó: vuelve a iniciar sesión.'}, status=401)
                return redirect_to_login(request.get_full_path())
            if not puede_nomina(request.user, con_aprobador):
                if json_:
                    return JsonResponse({'status': 'error', 'success': False, 'msg': SIN_PERMISO}, status=403)
                raise PermissionDenied(SIN_PERMISO)
            return funcion(request, *args, **kwargs)
        return envuelta
    return decorador(vista) if vista else decorador


def _fecha_hora(valor):
    """'dd/mm/aaaa HH:MM' en la hora local (como el filtro |date de las plantillas)."""
    return timezone.localtime(valor).strftime('%d/%m/%Y %H:%M') if valor else ''


def _fecha(valor):
    return valor.strftime('%d/%m/%Y') if valor else ''


def _pesos(valor):
    """12345678 -> '12.345.678'"""
    return f'{int(round(valor or 0)):,}'.replace(',', '.')


def _nombres(slugs):
    return [nomina.CONCEPTOS[s].etiqueta for s in slugs]


def _listas():
    """Opciones de los desplegables en una sola consulta (sin caché de proceso,
    para que un cargo nuevo aparezca en todos los workers)."""
    centros, areas, cargos = set(), set(), set()
    for centro, area, cargo in (ConceptosNomina.objects
                                .values_list('nombre_cen', 'nomcosto', 'nombrecar').distinct()):
        centros.add(centro)
        areas.add(area)
        cargos.add(cargo)
    ordenar = lambda valores: sorted(v for v in valores if v)  # noqa: E731
    return {'centros': ordenar(centros), 'areas': ordenar(areas), 'cargos': ordenar(cargos)}


def _urls(tipo, derivado=False, permite_manual=False):
    urls = {
        'datos': reverse('nomina_datos', args=[tipo]),
        'cargarBase': reverse('nomina_cargar', args=[tipo]),
        'inicio': reverse('presupuestoNomina'),
        'consolidado': reverse('nomina_tabla', args=[TODOS]),
    }
    if not derivado or permite_manual:
        urls['guardar'] = reverse('nomina_guardar', args=[tipo])
    if not derivado:      # los calculados no se vacían: se recalculan
        urls['borrar'] = reverse('nomina_borrar', args=[tipo])
    return urls


# ══════════════════════════════════════════════════════════════════════
#  Tablero y parámetros
# ══════════════════════════════════════════════════════════════════════

def presupuestoNomina(request):
    """GET: el tablero (React). POST: sus acciones (parámetros, foco, confirmar listo…)."""
    if request.method == 'POST':
        return _acciones_tablero(request)
    return _pantalla_tablero(request)


presupuestoNomina.es_pantalla = True   # su GET es el chequeo de la pantalla (/api/pantalla/)


@pantalla_react
@requiere_nomina
def _pantalla_tablero(request):
    """Solo valida el permiso; los datos los da api_tablero_nomina."""


@requiere_nomina
def _acciones_tablero(request):
    params, _ = ParametrosPresupuestos.objects.get_or_create(id=1)
    accion = request.POST.get('action')

    if accion == 'foco_sin_comision':
        n = nomina.guardar_foco_sin_comision(request.POST.getlist('cedulas'),
                                             request.user.get_username())
        return JsonResponse({'status': 'ok', 'msg': f'{n} persona(s) se calculan como sin comisión '
                                                    '· bonificación foco recalculada ✅'})

    if accion == 'foco_cargos_informe':
        n = nomina.guardar_foco_cargos_informe(request.POST.getlist('cargos'), request.user.get_username())
        return JsonResponse({'status': 'ok', 'msg': f'{n} cargo(s) toman el valor del informe + IPC '
                                                    '· bonificación foco recalculada ✅'})

    if accion == 'confirmar_listo':
        # Confirmar (o quitar la confirmación de) que el presupuesto está listo.
        # Sin confirmar, el dashboard no deja subirlo a Cuenta 5 presupuestado.
        config = origen.ConfiguracionNomina.actual()
        config.listo = request.POST.get('listo') == '1'
        config.listo_por = request.user.get_username() if config.listo else ''
        config.listo_en = timezone.now() if config.listo else None
        config.save(update_fields=['listo', 'listo_por', 'listo_en'])
        msg = ('Presupuesto de nómina confirmado como listo ✅' if config.listo
               else 'Se quitó la confirmación: el presupuesto de nómina queda en edición')
        return JsonResponse({'status': 'ok', 'msg': msg, 'listo': config.listo})

    if accion == 'corregir_persona':
        # Cambiar cédula y/o nombre de una persona en TODOS los conceptos
        try:
            n = nomina.corregir_persona(request.POST.get('cedula_actual'), request.POST.get('cedula_nueva'),
                                        request.POST.get('nombre_nuevo'), request.user.get_username())
        except ValueError as exc:
            return JsonResponse({'status': 'error', 'msg': str(exc)})
        if not n:
            return JsonResponse({'status': 'error',
                                 'msg': 'No hay filas con esa cédula en el presupuesto de nómina'})
        return JsonResponse({'status': 'ok', 'msg': f'{n} filas actualizadas en todos los conceptos '
                                                    '· prestaciones y seguridad social recalculadas ✅'})

    if accion == 'volver_a_cargar':
        nomina.quitar_eliminada(request.POST.get('id'))
        return JsonResponse({'status': 'ok', 'msg': 'La fila volverá en la próxima carga desde Conceptos'})

    if accion == 'quitar_correccion':
        nomina.quitar_correccion(request.POST.get('cedula_origen'))
        return JsonResponse({'status': 'ok', 'msg': 'La corrección ya no se aplicará en las próximas cargas'})

    altas = {'insertar_concepto': ('nombrecar', 'cargo'), 'insertar_nomcosto': ('nomcosto', 'costo')}
    if accion in altas:
        campo, etiqueta = altas[accion]
        valor = ' '.join(request.POST.get(campo, '').upper().split())
        if not valor:
            return JsonResponse({'status': 'error', 'msg': f'Debe ingresar un nombre de {etiqueta}'})
        extra, msg = {}, f"'{valor}' agregado correctamente ✅"
        if campo == 'nomcosto':
            # cada NOMCOSTO corresponde a una cuenta
            cuenta = request.POST.get('cuenta', '').strip()
            actual = nomina.cuenta_para(nomina.mapa_cuentas(origen.anio_base()), valor)
            if actual and cuenta and cuenta != actual:
                return JsonResponse({'status': 'error',
                                     'msg': f"'{valor}' ya existe con la cuenta {actual}"})
            if actual and not cuenta:
                return JsonResponse({'status': 'error',
                                     'msg': f"'{valor}' ya existe (cuenta {actual})"})
            if not cuenta:
                return JsonResponse({'status': 'error', 'msg': 'Indique la cuenta del NOMCOSTO'})
            extra['cuenta'] = cuenta
            msg = f"'{valor}' agregado con la cuenta {cuenta} ✅"
        # fila vacía solo para que el nombre aparezca en los desplegables
        ConceptosNomina.objects.create(anio=origen.anio_base(), archivo='(alta manual)',
                                       cargado_por=request.user.get_username(),
                                       **{campo: valor}, **extra)
        if campo == 'nomcosto':
            n = nomina.asignar_cuentas()
            if n:
                msg += f' · {n} filas de nómina con esa área recibieron la cuenta'
        return JsonResponse({'status': 'ok', 'msg': msg, 'texto': f"{valor} · {extra['cuenta']}"
                             if extra else valor})

    valores, errores = _parametros_del_formulario(request.POST)
    if errores:
        return _error('No se guardó nada · ' + ' · '.join(errores))
    antes = nomina.Parametros.cargar()

    if accion == 'previa_ajuste':
        # Ventana previa al guardar: filas manuales que el cambio de porcentaje ajustaría
        despues = dataclasses.replace(antes, **{campo: valor or 0 for campo, valor in valores.items()})
        grupos = nomina.filas_a_ajustar(antes, despues)
        for g in grupos:
            g['pct_antes_fmt'] = valor_parametro(g['pct_antes'])
            g['pct_despues_fmt'] = valor_parametro(g['pct_despues'])
        return JsonResponse({'status': 'ok', 'grupos': [g for g in grupos if g['filas']]})

    # Filas manuales que el usuario dejó sin ajustar en la ventana (None: no se mostró)
    no_ajustar = None
    if request.POST.get('ajuste_elegido') == '1':
        no_ajustar = [int(i) for i in request.POST.getlist('no_ajustar') if str(i).isdigit()]
    cambiados = [campo for campo, valor in valores.items() if getattr(params, campo) != valor]
    with nomina.bloqueo():
        # copia de la nómina y de los parámetros de antes, para poder revertir
        nomina.crear_respaldo('Guardar parámetros', request.user.get_username())
        for campo, valor in valores.items():
            setattr(params, campo, valor)
        params.save()
        # Cambiar un parámetro afecta a todo: se recalcula el presupuesto completo
        # (y las filas manuales de comisiones siguen al nuevo incremento).
        ajustadas = nomina.recalcular_por_parametros(antes, no_ajustar)
    msg = 'Parámetros guardados y presupuesto recalculado ✅'
    for a in ajustadas:
        if a['filas']:
            msg += (f" · {a['etiqueta']}: {a['filas']} fila(s) manuales ajustadas de "
                    f"{valor_parametro(a['pct_antes'])} % a {valor_parametro(a['pct_despues'])} % "
                    f"(${_pesos(a['antes'])} → ${_pesos(a['despues'])})")
        if a['excluidas']:
            msg += f" · {a['excluidas']} fila(s) manuales de {a['etiqueta'].lower()} conservan su valor"

    # Las filas MANUALES conservan su valor: se avisa cuánto no tomó el porcentaje nuevo
    avisos = [f"{m['etiqueta']}: {m['filas']} fila(s) manuales por ${_pesos(m['total_manual'])} "
              f"de ${_pesos(m['total'])} conservan su valor y no toman el {m['parametro'].lower()}"
              for m in nomina.manuales_que_no_toman(cambiados)]
    if avisos:
        msg += ' · ⚠️ ' + ' · '.join(avisos)
    return JsonResponse({'status': 'ok', 'msg': msg, 'manuales': len(avisos)})



def _datos_tablero(request):
    """Todo lo que muestra el tablero, listo para JSON (fechas ya como texto)."""
    params, _ = ParametrosPresupuestos.objects.get_or_create(id=1)
    listas = _listas()
    cuentas = nomina.mapa_cuentas(origen.anio_base())
    resumen = nomina.resumen()
    grupos = [
        {'nombre': grupo, 'conceptos': [
            {'slug': r['slug'], 'etiqueta': r['etiqueta'], 'derivado': r['derivado'],
             'filas': r['filas'], 'manuales': r['manuales'], 'total': r['total'],
             'total_fmt': _pesos(r['total']), 'total_manual_fmt': _pesos(r['total_manual']),
             'depende': r['depende'], 'afecta': r['afecta'],
             'url': reverse('nomina_tabla', args=[r['slug']])}
            for r in resumen if r['grupo'] == grupo]}
        for grupo in nomina.GRUPOS
    ]
    marcados = set(nomina.FocoSinComision.objects.values_list('cedula', flat=True))
    foco = [{'cedula': cedula, 'nombre': nombre, 'marcado': cedula in marcados}
            for cedula, nombre in nomina.personas_que_comisionan()]
    avisos = [f'{nomina.ETIQUETAS_PARAMETRO[campo]}: {getattr(params, campo):g}'
              for campo, (bajo, alto) in RANGOS_PARAMETROS.items()
              if getattr(params, campo, None) and not bajo <= getattr(params, campo) <= alto]
    config = origen.ConfiguracionNomina.actual()
    anio_base = origen.anio_base()
    respaldo = nomina.ultimo_respaldo()            # "Revertir último recálculo"
    meses_reales = origen.meses_reales(anio_base)
    return {
        'usuario': {'nombre': request.user.get_full_name() or request.user.get_username()},
        # texto de cada campo (coma decimal, sin separador de miles ni formato regional)
        'parametros': {variable: valor_parametro(getattr(params, campo))
                       for variable, campo in CAMPOS_PARAMETROS.items()},
        'avisos_parametros': avisos,
        'respaldo': ({'motivo': respaldo.motivo, 'fecha': _fecha_hora(respaldo.creado),
                      'usuario': respaldo.usuario} if respaldo else None),
        'foco_personas': foco,
        'foco_marcados': len(marcados),
        'foco_cargos': _cargos_foco(),
        'foco_cargos_marcados': nomina.FocoCargoInforme.objects.count(),
        'codigo_foco': nomina.CODIGO_FOCO,
        'correcciones': [{**c, 'actualizado': _fecha_hora(c['actualizado'])}
                         for c in nomina.listar_correcciones()],
        'eliminadas': [{'id': e['id'], 'etiqueta': e['etiqueta'], 'nombre': e['nombre'], 'llave': e['llave'],
                        'eliminado': _fecha_hora(e['eliminado']), 'eliminado_por': e['eliminado_por']}
                       for e in nomina.listar_eliminadas()],
        'origen': {
            'anios': [{'anio': a['anio'], 'filas': a['filas'], 'personas': a['personas'],
                       'meses': a['meses'], 'hasta': a['hasta'], 'sin_cuenta': a['sin_cuenta'],
                       'nomcostos': a['nomcostos'], 'con_ingreso': a['con_ingreso'],
                       'corte': _fecha(a['corte']), 'usos': a['usos'], 'cargado': _fecha_hora(a['cargado']),
                       'url_exportar': reverse('nomina_origen_exportar', args=[a['anio']])}
                      for a in origen.resumen_anios()],
            'anio_base': anio_base,
            'anio_educacion': anio_base - 1,
            'educacion_cargado': (anio_base - 1) in origen.anios_cargados(),
            'meses_reales': meses_reales,
            'mes_reales_nombre': nomina.MESES[meses_reales - 1].capitalize() if meses_reales else '—',
            'config_anio': config.anio_base,
            'config_meses': config.meses_reales,
            'anio_sugerido': dt.date.today().year,
            'meses': [[i, m.capitalize()] for i, m in enumerate(nomina.MESES, start=1)],
        },
        'nombres_cargos': listas['cargos'],
        'nombres_costos': [[area, nomina.cuenta_para(cuentas, area)] for area in listas['areas']],
        'grupos': grupos,
        'total_general': _pesos(sum(r['total'] for r in resumen)),
        'confirmacion': {
            'listo': config.listo,
            'por': config.listo_por,
            'en': _fecha_hora(config.listo_en),
        },
        'urls': {
            'acciones': reverse('presupuestoNomina'),
            'consolidado': reverse('nomina_tabla', args=[TODOS]),
            'exportar': reverse('exportar_excel'),
            'exportar_vertical': reverse('exportar_nomina_vertical'),
            'recargar_bases': reverse('nomina_recargar_bases'),
            'recalcular': reverse('nomina_recalcular_todo'),
            'revertir': reverse('nomina_revertir_recalculo'),
            'origen_subir': reverse('nomina_origen_subir'),
            'origen_config': reverse('nomina_origen_config'),
            'origen_borrar': reverse('nomina_origen_borrar'),
            'origen_plantilla': reverse('nomina_origen_plantilla'),
            'calcular_educacion': reverse('nomina_cargar', args=['auxilio_educacion']),
        },
    }


@require_GET
@requiere_nomina
def api_tablero_nomina(request):
    return JsonResponse(_datos_tablero(request))


# ══════════════════════════════════════════════════════════════════════
#  Datos de origen (conceptos_nomina): Excel, año base, meses reales
# ══════════════════════════════════════════════════════════════════════

def _cargos_foco():
    """Cargos de Sueldos y Comisiones, con cuántas personas tiene cada uno y si está elegido."""
    elegidos = set(nomina.FocoCargoInforme.objects.values_list('cargo', flat=True))
    personas = {}
    for cargo, cedula in (nomina.PresupuestoNomina.objects.filter(tipo__in=['sueldos', 'comisiones'])
                          .exclude(cargo='').values_list('cargo', 'cedula')):
        personas.setdefault(' '.join(cargo.upper().split()), set()).add(cedula)
    for cargo in elegidos:
        personas.setdefault(cargo, set())
    return [{'cargo': cargo, 'personas': len(ceds), 'marcado': cargo in elegidos}
            for cargo, ceds in sorted(personas.items())]


def _entero_o_none(valor):
    try:
        return int(valor) if str(valor or '').strip() else None
    except ValueError:
        return None


@requiere_nomina
@require_POST
def nomina_origen_subir(request):
    archivo = request.FILES.get('archivo')
    if not archivo:
        return _error('Seleccione el archivo de Excel')
    if not archivo.name.lower().endswith(('.xlsx', '.xlsm', '.xls', '.csv')):
        return _error('El archivo debe ser .xlsx, .xls o .csv')

    fecha_corte = None
    if request.POST.get('fecha_corte'):
        try:
            fecha_corte = dt.date.fromisoformat(request.POST['fecha_corte'])
        except ValueError:
            return _error('Fecha de corte inválida')

    try:
        r = origen.importar(
            archivo,
            anio=_entero_o_none(request.POST.get('anio')),
            fecha_corte=fecha_corte,
            reemplazar=True,           # los datos de ese año siempre se reemplazan
            usuario=request.user.get_username(),
            hoja=request.POST.get('hoja') or None,
        )
    except origen.ErrorImportacion as exc:
        return _error(str(exc))

    partes = [f"{r['filas']} filas cargadas para {', '.join(map(str, r['anios']))} ✅"]
    if r['borradas']:
        partes.append(f"se reemplazaron {r['borradas']} filas anteriores")
    for anio, n in r['meses'].items():
        partes.append(f"{anio}: datos hasta {nomina.MESES[n - 1] if n else '—'}")
    if r['omitidas']:
        partes.append(f"{r['omitidas']} filas vacías omitidas")
    if r['ignoradas']:
        partes.append('columnas no reconocidas: ' + ', '.join(r['ignoradas'][:8]))
    if not r['con_columna_cuenta']:
        partes.append('el archivo no trae columna CUENTA')
    if r['cuentas_completadas']:
        partes.append(f"{r['cuentas_completadas']} filas sin cuenta la tomaron de su NOMCOSTO")
    if r['sin_cuenta']:
        partes.append(f"⚠️ {r['sin_cuenta']} filas quedaron sin cuenta (su NOMCOSTO no tiene ninguna)")

    recargados = None
    if request.POST.get('recargar') == '1':
        recargados = nomina.recargar_bases()
        partes.append(f"presupuesto recargado ({recargados.get('_manuales', 0)} filas manuales conservadas)")
    else:
        # sin recargar valores, el presupuesto igual toma las cuentas nuevas
        n = nomina.asignar_cuentas()
        if n:
            partes.append(f'{n} filas del presupuesto con cuenta actualizada')
    return JsonResponse({'status': 'ok', 'msg': ' · '.join(partes),
                         'resultado': r, 'recargados': recargados})


@requiere_nomina
@require_POST
def nomina_origen_config(request):
    anio = _entero_o_none(request.POST.get('anio_base'))
    meses = _entero_o_none(request.POST.get('meses_reales'))
    if meses is not None and not 1 <= meses <= 12:
        return _error('Los meses reales deben estar entre 1 y 12')
    origen.guardar_configuracion(anio, meses)
    msg = 'Configuración guardada ✅'
    if request.POST.get('recargar') == '1':
        nomina.recargar_bases()
        msg += ' · presupuesto recargado y recalculado'
    else:
        msg += ' · se aplica al volver a cargar los conceptos'
    return JsonResponse({'status': 'ok', 'msg': msg})


@requiere_nomina
@require_POST
def nomina_origen_borrar(request):
    anio = _entero_o_none(request.POST.get('anio'))
    if not anio:
        return _error('Indique el año a borrar')
    n = origen.borrar_anio(anio)
    return JsonResponse({'status': 'ok', 'msg': f'{n} filas del {anio} eliminadas ✅'})


@requiere_nomina
@require_POST
def nomina_recargar_bases(request):
    with nomina.bloqueo():
        nomina.crear_respaldo('Recargar desde Conceptos', request.user.get_username())
        conteo = nomina.recargar_bases()
    repetidos = conteo.pop('_repetidos', 0)
    manuales = conteo.pop('_manuales', 0)
    bloqueadas = conteo.pop('_bloqueadas', 0)
    eliminadas = conteo.pop('_eliminadas', 0)
    total = sum(conteo.values())
    msg = (f'{total} filas cargadas desde Conceptos {origen.anio_base()} '
           'y todo el presupuesto recalculado ✅')
    if manuales:
        msg += f' · {manuales} filas propias conservadas'
    if bloqueadas:
        msg += f' · {bloqueadas} persona(s) conservan su fila editada'
    if repetidos:
        msg += f' · {repetidos} repetidas omitidas (la misma persona en otra sede)'
    if eliminadas:
        msg += f' · {eliminadas} no se cargaron porque se habían eliminado'
    return JsonResponse({'status': 'ok', 'conteo': conteo, 'msg': msg})


@requiere_nomina
@require_GET
def nomina_origen_plantilla(request):
    respuesta = HttpResponse(
        origen.plantilla_excel(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    respuesta['Content-Disposition'] = 'attachment; filename="Plantilla_Conceptos_Nomina.xlsx"'
    return respuesta


@requiere_nomina
@require_GET
def nomina_origen_exportar(request, anio):
    campos = ['anio', 'fecha_corte', *[c.lower() for c in origen.COLUMNAS_PLANTILLA]]
    df = pd.DataFrame(list(ConceptosNomina.objects.filter(anio=anio).order_by('id').values(*campos)))
    if not df.empty:
        df.columns = [c.upper() for c in df.columns]
    return _respuesta_excel(df, f'Conceptos_Nomina_{anio}.xlsx', str(anio))


# ══════════════════════════════════════════════════════════════════════
#  Distribución por persona (vista consolidada)
# ══════════════════════════════════════════════════════════════════════

def _json(request):
    try:
        cuerpo = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return None
    return cuerpo if isinstance(cuerpo, dict) else None


def _mensaje_distribucion(r, accion):
    return (f"{accion} para {r['personas']} persona(s) · {r['filas']} filas repartidas "
            '· valores repartidos tal cual, sin recalcular ✅')


@requiere_nomina
@require_GET
def nomina_distribucion(request):
    return JsonResponse({'data': nomina.listar_distribuciones()})


@requiere_nomina
@require_POST
def nomina_distribucion_aplicar(request):
    cuerpo = _json(request)
    if cuerpo is None:
        return _error('JSON inválido')
    try:
        r = nomina.guardar_distribucion(cuerpo.get('cedulas') or [], cuerpo.get('reparto') or [],
                                        request.user.get_username())
    except ValueError as exc:
        return _error(str(exc))
    return JsonResponse({'status': 'ok', 'msg': _mensaje_distribucion(r, 'Distribución aplicada'),
                         'resultado': r, 'distribuciones': nomina.listar_distribuciones()})


@requiere_nomina
@require_POST
def nomina_distribucion_quitar(request):
    cuerpo = _json(request)
    if cuerpo is None:
        return _error('JSON inválido')
    cedulas = cuerpo.get('cedulas') or []
    if not cedulas:
        return _error('Seleccione al menos una persona')
    r = nomina.quitar_distribucion(cedulas, request.user.get_username())
    return JsonResponse({'status': 'ok',
                         'msg': _mensaje_distribucion(r, 'Distribución quitada (vuelve a su centro/área de origen)'),
                         'resultado': r, 'distribuciones': nomina.listar_distribuciones()})


@requiere_nomina
@require_POST
def nomina_distribucion_activar(request):
    """Activa o desactiva la distribución de esas personas sin borrarla."""
    cuerpo = _json(request)
    if cuerpo is None:
        return _error('JSON inválido')
    activa = bool(cuerpo.get('activa'))
    try:
        r = nomina.activar_distribucion(cuerpo.get('cedulas') or [], activa, request.user.get_username())
    except ValueError as exc:
        return _error(str(exc))
    if not r['personas']:
        msg = f"La distribución ya estaba {'activa' if activa else 'desactivada'}"
    elif activa:
        msg = _mensaje_distribucion(r, 'Distribución activada')
    else:
        msg = (f"Distribución desactivada para {r['personas']} persona(s): vuelven a su centro/área "
               'de origen (el reparto queda guardado) · valores sin recalcular ✅')
    return JsonResponse({'status': 'ok', 'msg': msg, 'resultado': r,
                         'distribuciones': nomina.listar_distribuciones()})


# ══════════════════════════════════════════════════════════════════════
#  ARL por cargo (seguridad social de asistencia técnica)
# ══════════════════════════════════════════════════════════════════════

@requiere_nomina
@require_GET
def nomina_arl_cargos(request):
    return JsonResponse({'data': nomina.arl_cargos_asistencia()})


@requiere_nomina
@require_POST
def nomina_arl_cargo_guardar(request):
    """Elige la ARL de un cargo ({cargo, porcentaje}); porcentaje null = automática."""
    cuerpo = _json(request)
    if cuerpo is None:
        return _error('JSON inválido')
    crudo = cuerpo.get('porcentaje')
    porcentaje = None if crudo in (None, '') else nomina.numero(crudo, None)
    if crudo not in (None, '') and porcentaje is None:
        return _error('Porcentaje inválido')
    try:
        filas, recalculados = nomina.guardar_arl_cargo(cuerpo.get('cargo'), porcentaje,
                                                      request.user.get_username())
    except ValueError as exc:
        return _error(str(exc))
    cargo = nomina.texto(cuerpo.get('cargo')).upper()
    eleccion = (f'{porcentaje:g} %'.replace('.', ',') if porcentaje is not None
                else 'automática (la más frecuente del cargo)')
    return _respuesta_cambio('seguridad_social',
                             f'ARL de {cargo}: {eleccion} · seguridad social recalculada ({filas} filas) ✅',
                             recalculados, cargos=nomina.arl_cargos_asistencia())


@requiere_nomina
@require_POST
def nomina_recalcular_todo(request):
    with nomina.bloqueo():
        nomina.crear_respaldo('Recalcular todo', request.user.get_username())
        nomina.recalcular_todo()
    return JsonResponse({'status': 'ok', 'msg': 'Todo el presupuesto de nómina fue recalculado ✅'})


@requiere_nomina
@require_POST
def nomina_revertir_recalculo(request):
    """Deja la nómina y los parámetros como estaban antes del último recálculo."""
    try:
        respaldo = nomina.revertir_ultimo_recalculo(request.user.get_username())
    except ValueError as exc:
        return _error(str(exc))
    creado = timezone.localtime(respaldo.creado)
    return JsonResponse({
        'status': 'ok',
        'msg': f'Se revirtió «{respaldo.motivo}» del {creado:%d/%m/%Y %H:%M}: la nómina quedó como estaba antes ✅',
        'quedan': bool(nomina.ultimo_respaldo()),
    })


@requiere_nomina
@require_GET
def nomina_resumen(request):
    return JsonResponse({'data': nomina.resumen()})


# ══════════════════════════════════════════════════════════════════════
#  Tabla de un concepto (o de todos)
# ══════════════════════════════════════════════════════════════════════

@pantalla_react
@requiere_nomina
def nomina_tabla(request, tipo):
    """Página (React) de un concepto o de todos; los datos los da api_tabla_nomina."""
    if tipo != TODOS:
        _concepto_o_404(tipo)


@require_GET
@requiere_nomina
def api_tabla_nomina(request, tipo):
    """Configuración de la pantalla de un concepto (la que antes iba en pt-config / pt-listas)."""
    if tipo != TODOS and tipo not in nomina.CONCEPTOS:
        return _error(f'Concepto de nómina desconocido: {tipo}', 404)
    return JsonResponse(_config_tabla(request, tipo))


def _config_tabla(request, tipo):
    params = nomina.Parametros.cargar()

    if tipo == TODOS:
        config = {
            'slug': TODOS, 'etiqueta': 'Presupuesto de nómina consolidado',
            'soloLectura': True, 'seleccionable': True, 'conCedula': True, 'tituloBase': 'Base',
            'conDistribucion': True, 'destinos': DESTINOS,
            'urls': {'datos': reverse('nomina_datos', args=[TODOS]),
                     'inicio': reverse('presupuestoNomina'),
                     'distribuciones': reverse('nomina_distribucion'),
                     'distribuir': reverse('nomina_distribucion_aplicar'),
                     'quitarDistribucion': reverse('nomina_distribucion_quitar'),
                     'activarDistribucion': reverse('nomina_distribucion_activar')},
            'parametros': [], 'depende': [], 'afecta': [],
        }
        return {'config': config, 'titulo': config['etiqueta'], 'listas': _listas()}

    c = _concepto_o_404(tipo)
    config = {
        'slug': c.slug,
        'etiqueta': c.etiqueta,
        'derivado': c.derivado,
        # los calculados son de solo lectura, salvo los que admiten filas a mano
        'soloLectura': c.derivado and not c.permite_manual,
        'soloAgregar': c.derivado and c.permite_manual,
        'conCedula': c.con_cedula,
        'conPegar': c.con_pegar,
        'tituloBase': c.titulo_base,
        # concepto que se pone solo al crear una fila en esta pantalla
        'conceptoNuevo': (c.carga or {}).get('concepto') or c.etiqueta.upper(),
        'parametros': [{'etiqueta': nomina.ETIQUETAS_PARAMETRO[p], 'valor': getattr(params, p)}
                       for p in c.parametros],
        # valor en pesos que se edita en esta misma pantalla (p. ej. base del auxilio de transporte)
        'baseEditable': ({'campo': c.base_editable, 'etiqueta': nomina.ETIQUETAS_PARAMETRO[c.base_editable],
                          'valor': getattr(params, c.base_editable) or nomina.BASES_POR_DEFECTO.get(c.base_editable),
                          'url': reverse('nomina_base_editable', args=[c.slug])}
                         if c.base_editable else None),
        'depende': _nombres(c.depende),
        'afecta': _nombres(nomina.afectados_por(c.slug)),
        # para el diálogo "qué se actualiza con esta fila"
        'afectaDetalle': [
            {'slug': d, 'etiqueta': nomina.CONCEPTOS[d].etiqueta, 'depende': list(nomina.CONCEPTOS[d].depende),
             'dependeNombres': _nombres(s for s in nomina.CONCEPTOS[d].depende
                                        if s == c.slug or s in nomina.afectados_por(c.slug))}
            for d in nomina.afectados_por(c.slug)
        ],
        'urls': {**_urls(c.slug, c.derivado, c.permite_manual),
                 **({'arlCargos': reverse('nomina_arl_cargos'), 'guardarArlCargo': reverse('nomina_arl_cargo_guardar')}
                    if c.slug == 'seguridad_social' else {})},
        # seguridad social: elegir la ARL de cada cargo de asistencia técnica
        'conArlCargo': c.slug == 'seguridad_social',
        # al agregar una persona: conceptos (que no dependen de este) donde crearla en cero
        'crearEnDetalle': ([{'slug': s, 'etiqueta': nomina.CONCEPTOS[s].etiqueta}
                            for s in nomina.conceptos_para_crear(c.slug)] if c.crea_en_otros else []),
        # la copia local del autoguardado es por usuario
        'usuario': request.user.get_username(),
    }
    return {
        'config': config,
        'titulo': f'Presupuesto nómina - {c.etiqueta}',
        'listas': _listas(),
    }


@requiere_nomina
@require_GET
def nomina_datos(request, tipo):
    if tipo != TODOS:
        _concepto_o_404(tipo)
        nomina.asegurar_calculado(tipo)       # concepto nuevo que nunca se ha calculado
    return JsonResponse({'data': nomina.listar(None if tipo == TODOS else tipo)})


def _respuesta_cambio(tipo, mensaje, recalculados, **extra):
    if recalculados:
        # cualquier cambio recalcula todo (nomina_motor.propagar)
        mensaje += ' · Todo el presupuesto de nómina recalculado'
    return JsonResponse({
        'status': 'ok', 'msg': mensaje,
        'recalculados': _nombres(recalculados),
        'data': nomina.listar(tipo),
        **extra,
    })


@requiere_nomina
@require_POST
def nomina_guardar(request, tipo):
    _concepto_o_404(tipo)
    try:
        cuerpo = json.loads(request.body.decode('utf-8') or '[]')
    except (ValueError, UnicodeDecodeError):
        return _error('JSON inválido')
    filas = cuerpo.get('filas') if isinstance(cuerpo, dict) else cuerpo
    if not isinstance(filas, list):
        return _error('Se esperaba una lista de filas')

    try:
        resumen, recalculados = nomina.guardar(tipo, filas, request.user.get_username(),
                                               con_editados=isinstance(cuerpo, dict) and bool(cuerpo.get('con_editados')))
    except ValueError as exc:
        return _error(str(exc))
    except DatabaseError:
        # Base de datos no disponible (p. ej. durante un despliegue): 503 para
        # que el autoguardado del navegador reintente solo.
        return _error('La base de datos no está disponible en este momento; se reintentará.', 503)
    except Exception as exc:                      # noqa: BLE001
        return _error(f'No se pudo guardar: {exc}', 500)

    nuevos = resumen.pop('nuevos', {})
    avisos = resumen.pop('avisos', [])
    mensaje = (f"Guardado ✅ ({resumen.get('creadas', 0)} nuevas, "
               f"{resumen.get('actualizadas', 0)} actualizadas, "
               f"{resumen.get('eliminadas', 0)} eliminadas)")
    if resumen.get('calculadas'):
        mensaje += f" · {resumen['calculadas']} filas calculadas sin cambios"
    if resumen.get('calculadas_editadas'):
        mensaje += f" · {resumen['calculadas_editadas']} fila(s) calculada(s) pasaron a manual"
    if resumen.get('meses_cero'):
        mensaje += f" · {resumen['meses_cero']} mes(es) se dejaron en 0 (la fila sigue calculada)"
    aviso = ' · '.join(avisos)
    if resumen.get('personas_corregidas'):
        aviso = (f"Cédula / nombre actualizado en todos los conceptos para "
                 f"{resumen['personas_corregidas']} persona(s) ✅" + (' · ' + aviso if aviso else ''))
    return _respuesta_cambio(tipo, mensaje, recalculados, resumen=resumen, nuevos=nuevos, aviso=aviso)


@requiere_nomina
@require_POST
def nomina_base_editable(request, tipo):
    """Guarda el valor base editable de un concepto (p. ej. la base del auxilio
    de transporte) y vuelve a calcular ese concepto y los que dependen de él."""
    c = _concepto_o_404(tipo)
    if not c.base_editable:
        return _error('Este concepto no tiene un valor base editable')
    crudo = (_json(request) or {}).get('valor')
    try:
        valor = float(crudo) if isinstance(crudo, (int, float)) else nomina.numero(crudo, None)
    except (TypeError, ValueError):
        valor = None
    if valor is None:
        return _error('Escriba un valor numérico')
    if not 0 < valor < 100_000_000:
        return _error('El valor debe ser mayor que 0')
    params, _ = ParametrosPresupuestos.objects.get_or_create(id=1)
    setattr(params, c.base_editable, valor)
    params.save(update_fields=[c.base_editable])
    creadas, recalculados, *_ = nomina.cargar_base(c.slug)
    return _respuesta_cambio(tipo, f'{nomina.ETIQUETAS_PARAMETRO[c.base_editable]}: {_pesos(valor)} · '
                                   f'{c.etiqueta} recalculado ({creadas} filas) ✅', recalculados, valor=valor)


@requiere_nomina
@require_POST
def nomina_cargar(request, tipo):
    c = _concepto_o_404(tipo)
    try:
        with nomina.bloqueo():
            nomina.crear_respaldo(f"{'Recalcular' if c.derivado else 'Cargar desde Conceptos'} · {c.etiqueta}",
                                  request.user.get_username())
            creadas, recalculados, repetidos, conservadas, bloqueadas, omitidas = nomina.cargar_base(tipo)
    except Exception as exc:                      # noqa: BLE001
        return _error(f'No se pudo cargar: {exc}', 500)
    origen = 'calculadas' if c.derivado else 'cargadas desde Conceptos'
    mensaje = f'{creadas} filas {origen} ✅'
    if conservadas:
        mensaje += f' · {conservadas} filas propias conservadas'
    if bloqueadas:
        mensaje += f' · {bloqueadas} persona(s) conservan su fila editada en lugar de la calculada'
    if repetidos:
        mensaje += f' · {repetidos} repetidas omitidas (la misma persona en otra sede)'
    if omitidas:
        mensaje += f' · {omitidas} no se cargaron porque se habían eliminado'
    return _respuesta_cambio(tipo, mensaje, recalculados)


@requiere_nomina
@require_POST
def nomina_borrar(request, tipo):
    c = _concepto_o_404(tipo)
    eliminadas, recalculados = nomina.borrar(tipo)
    mensaje = (f'Concepto recalculado: {eliminadas} filas ✅' if c.derivado
               else f'{eliminadas} filas eliminadas ✅')
    return _respuesta_cambio(tipo, mensaje, recalculados)


# ══════════════════════════════════════════════════════════════════════
#  Exportación a Excel (una sola consulta: ya está todo en una tabla)
# ══════════════════════════════════════════════════════════════════════

def _dataframe_nomina(vertical):
    filas = nomina.listar()
    if not filas:
        return pd.DataFrame()
    df = pd.DataFrame(filas).drop(columns=['historico', 'clave', 'tipo'], errors='ignore')
    if 'excluir_de' in df.columns:
        df['excluir_de'] = df['excluir_de'].apply(
            lambda v: ', '.join(nomina.CONCEPTOS[x].etiqueta for x in (v or []) if x in nomina.CONCEPTOS))
        df = df.rename(columns={'excluir_de': 'no_actualiza'})
    df = df.rename(columns={'tipo_nombre': 'origen_concepto'})
    for columna in df.select_dtypes(include=['datetimetz']).columns:
        df[columna] = df[columna].dt.tz_localize(None)
    if vertical:
        fijas = [c for c in df.columns if c not in nomina.MESES]
        df = df.melt(id_vars=fijas, value_vars=nomina.MESES, var_name='mes', value_name='valor')
    return df


def _respuesta_excel(df, nombre_archivo, hoja):
    respuesta = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    with pd.ExcelWriter(respuesta, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name=hoja, index=False)
    return respuesta


@requiere_nomina(con_aprobador=True)
def exportar_excel_nomina(request):
    """Una fila por registro, con los 12 meses en columnas."""
    return _respuesta_excel(_dataframe_nomina(False), 'Presupuesto_Nomina.xlsx', 'Presupuesto')


@requiere_nomina(con_aprobador=True)
def exportar_nomina_vertical(request):
    """Una fila por registro y mes (formato largo, para tablas dinámicas)."""
    return _respuesta_excel(_dataframe_nomina(True),
                            'Presupuesto_Nomina_Vertical.xlsx', 'Presupuesto Nómina')
