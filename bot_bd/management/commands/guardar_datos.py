from django.core.management.base import BaseCommand
from django.utils import timezone
import datetime
import holidays

# Importa la función o el código que hace tu guardado
from bot_bd.views import guardar_productos_rango_2meses, guardar_productos_diarios, exportar_bd_a_excel, guardar_productos_desde_excel, cargar_inv_desde_excel, cargar_inv
from bot_bd.pronosticos.pronosticos import Pronosticos
class Command(BaseCommand):
    help = 'Guarda los productos desde la API en la base de datos.'

    def es_dia_habil(self, fecha: datetime.date) -> bool:
        """Retorna False si es domingo o festivo en Colombia."""
        festivos_co = holidays.Colombia(years=fecha.year)
        
        es_domingo = fecha.weekday() == 6  # 0=lunes, 6=domingo
        es_festivo = fecha in festivos_co
        
        return not (es_domingo or es_festivo)
    
    def handle(self, *args, **options):
        today = datetime.date.today()
        if not self.es_dia_habil(today):
            self.stdout.write(self.style.WARNING(
                f"Hoy {today} es domingo o festivo en Colombia. No se ejecuta el proceso."
            ))
            return
        self.stdout.write(self.style.SUCCESS(f"Iniciando guardado de productos... {timezone.now()}"))
        
        # validar si es el último día del mes actual
        tomorrow = today + datetime.timedelta(days=1)
        
        # cargar_inv_desde_excel("0202,0205.xlsx")
        if tomorrow.day == 1:
            self.stdout.write(self.style.SUCCESS(f"Es el último día del mes, guardando pronósticos y demanda... {timezone.now()}"))
            guardar_productos_rango_2meses() 
            cargar_inv()
            Pronosticos.pronosticos_dataframes() # guarda los pronósticos y la demanda en la base de datos una sola vez al final de cada mes
        else:
            guardar_productos_diarios()
            cargar_inv()  
            
        # guardar_productos_desde_excel("adm.xlsx") 
        # exportar_bd_a_excel('2026-01-01', '2026-09-30') 
        Pronosticos.pronosticos() # guarda el pronostico final. Se ejecuta diario
        self.stdout.write(self.style.SUCCESS(f"Finalizado guardado de productos: {timezone.now()}"))
