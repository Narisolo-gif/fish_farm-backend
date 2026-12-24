# Retour 4 : consommation de provende saisie par période.

from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import migrations, models


def periodes_d_un_jour(apps, schema_editor):
    """Chaque saisie existante devient une période d'un jour (jour local de la distribution)."""
    ConsommationProvende = apps.get_model("provende", "ConsommationProvende")
    fuseau = ZoneInfo(settings.TIME_ZONE)
    for saisie in ConsommationProvende.objects.filter(date_debut__isnull=True).only("pk", "date_distribution"):
        ConsommationProvende.objects.filter(pk=saisie.pk).update(
            date_debut=saisie.date_distribution.astimezone(fuseau).date()
        )


class Migration(migrations.Migration):

    dependencies = [
        ('provende', '0005_consommationprovende_provende_cons_cible_date_idx'),
    ]

    operations = [
        migrations.AddField(
            model_name='consommationprovende',
            name='date_debut',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='consommationprovende',
            name='quantite_kg',
            field=models.DecimalField(decimal_places=3, max_digits=10),
        ),
        migrations.RunPython(periodes_d_un_jour, migrations.RunPython.noop),
    ]
