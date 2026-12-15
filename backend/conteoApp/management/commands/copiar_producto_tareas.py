"""
Copia los datos del producto a las tareas que aún no los tienen.

    python manage.py copiar_producto_tareas

Ejecutarlo justo después de desplegar: cubre las tareas que la versión anterior
haya creado entre la migración y el despliegue. Se puede repetir.
"""
from importlib import import_module

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

copia = import_module('conteoApp.migrations.0010_copiar_datos_producto')

HUERFANAS = (
    'SELECT COUNT(*) FROM tarea t WHERE t.bod IS NULL '
    'AND NOT EXISTS (SELECT 1 FROM inventario i WHERE i.id = t.producto_id)'
)


class Command(BaseCommand):
    help = 'Copia los datos del producto a las tareas que aún no los tienen.'

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            columnas = {c.name for c in connection.introspection.get_table_description(cursor, 'tarea')}
        if 'producto_id' not in columnas:
            self.stdout.write('La llave producto_id ya se quitó: no hay nada que copiar.')
            return
        with transaction.atomic():
            copiadas, faltan = copia.copiar(connection)
            with connection.cursor() as cursor:
                cursor.execute(HUERFANAS)
                huerfanas = cursor.fetchone()[0]
        self.stdout.write(
            f'Tareas copiadas: {copiadas}. Sin copiar: {faltan - huerfanas}. '
            f'Huérfanas (su fila de inventario ya no existe): {huerfanas}.'
        )
        if faltan > huerfanas:
            raise CommandError('Hay tareas con fila de inventario que quedaron sin datos (bodega vacía).')
        if huerfanas:
            self.stdout.write(self.style.WARNING(
                'Las huérfanas conservan producto_id: solo se recuperan con un respaldo de inventario con los mismos ids.'
            ))
