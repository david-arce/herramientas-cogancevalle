"""
Quita la llave Tarea.producto (tarea.producto_id).

Ejecutar DESPUÉS de desplegar el código que ya no la usa: la versión anterior deja
de funcionar sin esa columna. Antes de quitarla copia lo que falte y se detiene si
alguna tarea quedaría sin datos. Para aceptarlo (p. ej. en una base de pruebas con
tareas huérfanas), definir PERMITIR_TAREAS_HUERFANAS=1.
"""
import os
from importlib import import_module

from django.db import migrations

copia = import_module('conteoApp.migrations.0010_copiar_datos_producto')


def verificar(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        # Nadie puede crear tareas entre la verificación y el borrado de la columna.
        if connection.vendor == 'postgresql':
            cursor.execute('LOCK TABLE tarea IN ACCESS EXCLUSIVE MODE')
    _, faltan = copia.copiar(connection)
    if faltan and os.getenv('PERMITIR_TAREAS_HUERFANAS') != '1':
        raise RuntimeError(
            f'{faltan} tareas no tienen datos del producto: no se quitó producto_id. '
            'Revisar con: python manage.py copiar_producto_tareas'
        )


class Migration(migrations.Migration):

    dependencies = [
        ('conteoApp', '0010_copiar_datos_producto'),
    ]

    operations = [
        migrations.RunPython(verificar, migrations.RunPython.noop),
        migrations.RemoveField(model_name='tarea', name='producto'),
    ]
