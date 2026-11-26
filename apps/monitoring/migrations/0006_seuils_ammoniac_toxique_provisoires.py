"""Seuils PROVISOIRES de l'ammoniac toxique NH3 estimé (novembre 2026).

NH3 non mesuré : estimé par Django à partir de l'ammoniac total, du pH et de
la température de l'eau (Emerson et al. 1975). Seuils sur le NH3 :
attention ≥ 0,02, critique ≥ 0,05 mg/L, pour les deux espèces et les trois
stades. Détail : `context/BENCHMARK_SEUILS_AZOTE.md`. Modifiables dans l'admin.
"""
from decimal import Decimal

from django.db import migrations


SOURCE = "Kubitza 2026 (GSA) ; MSD Vet Manual ; Emerson et al. 1975 (calcul du NH3)"
JUSTIFICATION = (
    "NH3 toxique à ne pas dépasser : 0,05 mg/L (tilapia, GSA) ; < 0,05 mg/L « non "
    "considéré comme nocif » (MSD). Croissance du tilapia à 97 % de la normale à "
    "0,01 mg/L, 93 % à 0,05, 72 % à 0,1 (El-Sherif et El-Feky 2008, cités par GSA). "
    "Attention à 0,02 : marge avant le plafond. La carpe est plus sensible (CL50 96 h "
    "1,13–1,30 contre 1,4–2,6 mg/L N-NH3) : mêmes valeurs, déjà prudentes."
)
SEUILS = (("attention", "0.02"), ("critique", "0.05"))


def charger_seuils(apps, schema_editor):
    SeuilAlerte = apps.get_model("monitoring", "SeuilAlerte")
    for groupe in ("TILAPIA", "CARPE"):
        for stade in ("ALEVINAGE", "GROSSISSEMENT", "GENITEURS"):
            for niveau, valeur in SEUILS:
                # Rejouable : un seuil déjà présent (éventuellement modifié) n'est pas écrasé.
                SeuilAlerte.objects.get_or_create(
                    regle="AMMONIAC_TOXIQUE", groupe_especes=groupe, stade=stade, niveau=niveau,
                    defaults={
                        "comparaison": "GE",
                        "valeur": Decimal(valeur),
                        "source": SOURCE,
                        "justification": JUSTIFICATION,
                        "statut": "PROVISOIRE",
                    },
                )


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0005_regle_ammoniac_toxique"),
    ]

    operations = [
        migrations.RunPython(charger_seuils, migrations.RunPython.noop),
    ]
