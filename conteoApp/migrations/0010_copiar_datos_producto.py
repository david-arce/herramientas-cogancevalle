"""
Copia a cada tarea los datos de su fila de inventario (una sola sentencia SQL).

Se puede repetir sin riesgo: solo toca las tareas que aún no tienen los datos y
no cambia un inventario ya guardado. Ver el comando copiar_producto_tareas.
"""
from django.db import migrations

CAMPOS = ('cta', 'marca', 'marca_nom', 'sku', 'sku_nom', 'lpt', 'bod', 'bod_nom', 'fecha_corte', 'vlr_unit')

# bod es obligatorio en inventario: si está vacío, la tarea no se ha copiado.
PENDIENTES = 'SELECT COUNT(*) FROM tarea WHERE bod IS NULL'


def pendientes(cursor):
    cursor.execute(PENDIENTES)
    return cursor.fetchone()[0]


def copiar(connection):
    """Devuelve (tareas copiadas, tareas que quedaron sin datos)."""
    with connection.cursor() as cursor:
        antes = pendientes(cursor)
        # Base nueva (o de pruebas): no hay nada que copiar. La tabla inventario no
        # la gestiona Django y ahí puede no tener todas las columnas.
        if not antes:
            return 0, 0
        asignaciones = ', '.join(f'{c} = i.{c}' for c in CAMPOS)
        cursor.execute(
            f'UPDATE tarea SET {asignaciones}, inventario = COALESCE(tarea.inventario, i.inv_saldo) '
            'FROM inventario i WHERE i.id = tarea.producto_id AND tarea.bod IS NULL'
        )
        despues = pendientes(cursor)
        return antes - despues, despues


def ejecutar(apps, schema_editor):
    copiar(schema_editor.connection)


class Migration(migrations.Migration):

    dependencies = [
        ('conteoApp', '0009_tarea_datos_producto'),
    ]

    operations = [
        migrations.RunPython(ejecutar, migrations.RunPython.noop),
    ]
