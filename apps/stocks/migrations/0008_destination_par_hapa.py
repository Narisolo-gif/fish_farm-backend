# Retour 6 : destination par hapa à la mise en stock.

from django.db import migrations, models


def copier_destinations(apps, schema_editor):
    """Chaque ligne existante reçoit la finalité de sa mise en stock.

    Une mise en stock ancienne sans finalité laisse ses lignes sans destination.
    """
    MiseEnStockHapa = apps.get_model("stocks", "MiseEnStockHapa")
    for finalite in ("GROSSISSEMENT", "VENTE"):
        MiseEnStockHapa.objects.filter(
            destination__isnull=True,
            mise_en_stock__finalite=finalite,
        ).update(destination=finalite)


class Migration(migrations.Migration):

    dependencies = [
        ('stocks', '0007_miseenstock_finalite'),
    ]

    operations = [
        migrations.AddField(
            model_name='miseenstockhapa',
            name='destination',
            field=models.CharField(blank=True, choices=[('GROSSISSEMENT', 'Grossissement'), ('VENTE', 'Vente')], max_length=20, null=True),
        ),
        migrations.AlterField(
            model_name='miseenstock',
            name='finalite',
            field=models.CharField(blank=True, choices=[('GROSSISSEMENT', 'Grossissement'), ('VENTE', 'Vente'), ('MIXTE', 'Mixte')], max_length=20, null=True),
        ),
        migrations.RunPython(copier_destinations, migrations.RunPython.noop),
    ]
