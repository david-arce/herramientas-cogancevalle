from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bot_bd', '0016_pronosticofinal_pronostico_mes_inventario'),
    ]

    operations = [
        migrations.AddField(
            model_name='pronosticofinal',
            name='metodo_pronostico',
            field=models.CharField(blank=True, max_length=60, null=True),
        ),
    ]
