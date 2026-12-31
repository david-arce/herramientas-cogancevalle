from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bot_bd', '0015_pronosticofinal_categ3_nom'),
    ]

    operations = [
        migrations.AddField(
            model_name='pronosticofinal',
            name='pronostico_mes',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='pronosticofinal',
            name='inventario',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
