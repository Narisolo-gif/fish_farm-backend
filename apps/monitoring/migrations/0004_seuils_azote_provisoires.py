"""Seuils PROVISOIRES des composés azotés (novembre 2026), à valider par l'exploitation.

Demande de l'exploitation : ammoniac et nitrite doivent avoisiner 0 ;
> 0 → attention, > 0,25 mg/L (ppm) → critique. Comparaison aux sources :
`context/BENCHMARK_SEUILS_AZOTE.md`. Le nitrate, bien moins toxique, reçoit
des seuils tirés des sources (la règle 0 / 0,25 déclencherait sur toute eau
de bassin). Mêmes valeurs pour les deux espèces et les trois stades : la
règle demandée est déjà plus prudente que les sources pour chacune.
Modifiables ensuite dans l'admin.
"""
from decimal import Decimal

from django.db import migrations


GE, GT = "GE", "GT"
A, C = "attention", "critique"

# (regle, (comparaison, attention), (comparaison, critique), source, justification)
AZOTE = [
    ("AMMONIAC", (GT, "0"), (GT, "0.25"),
     "Exploitation (règle « avoisiner 0 ») ; Kubitza 2026 (GSA) ; MSD Vet Manual ; FAO AC175E",
     "Azote ammoniacal total saisi (bandelette), sans correction pH/température. "
     "NH3 toxique à ne pas dépasser : 0,05 mg/L (tilapia) ; à pH 9 et 28 °C cela "
     "correspond à environ 0,12 mg/L d'azote ammoniacal total, 0,76 à pH 8. "
     "0,25 couvre donc le cas défavorable (après-midi, pH élevé). Les sources tolèrent "
     "jusqu'à 1 mg/L (eau douce, MSD) ou 2 mg/L (tilapia) à pH neutre."),
    ("NITRITE", (GT, "0"), (GT, "0.25"),
     "Exploitation (règle « avoisiner 0 ») ; FAO AC175E (Wickins 1982) ; UF/IFAS ; Kubitza 2026 (GSA)",
     "Valeur normale 0 (MSD). Ne pas dépasser 0,1 mg/L NO2-N en eau douce (FAO) ; "
     "toxique dès 0,10 mg/L (UF/IFAS) ; 0,3–0,5 mg/L en exposition chronique réduit "
     "la croissance et la résistance aux maladies (GSA). La carpe est plus sensible "
     "que le tilapia (CL50 96 h : 20 contre 8–338 mg/L NO2-N)."),
    ("NITRATE", (GE, "20"), (GE, "100"),
     "MSD Vet Manual (eau douce < 20 mg/L) ; Kubitza 2026 (GSA) ; FAO AC175E",
     "Peu toxique : ≤ 25 mg/L NO3-N acceptable, > 100 à surveiller (GSA) ; aucun effet "
     "connu sous 100 mg/L NO3-N (FAO) ; référence normale < 20 mg/L en eau douce (MSD). "
     "Forme saisie (ion ou azote) à confirmer : valeur prise telle quelle, ce qui est "
     "prudent si la bandelette donne l'ion NO3-."),
]
GROUPES = ("TILAPIA", "CARPE")
STADES = ("ALEVINAGE", "GROSSISSEMENT", "GENITEURS")


def _lignes():
    for regle, attention, critique, source, justification in AZOTE:
        for groupe in GROUPES:
            for stade in STADES:
                for niveau, (comparaison, valeur) in ((A, attention), (C, critique)):
                    yield dict(
                        regle=regle, groupe_especes=groupe, stade=stade, niveau=niveau,
                        comparaison=comparaison, valeur=Decimal(valeur), source=source,
                        justification=justification,
                    )


def charger_seuils(apps, schema_editor):
    SeuilAlerte = apps.get_model("monitoring", "SeuilAlerte")
    for ligne in _lignes():
        cle = {k: ligne.pop(k) for k in ("regle", "groupe_especes", "stade", "niveau")}
        # Rejouable : un seuil déjà présent (éventuellement modifié) n'est pas écrasé.
        SeuilAlerte.objects.get_or_create(**cle, defaults={**ligne, "statut": "PROVISOIRE"})


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0003_regles_azote"),
    ]

    operations = [
        migrations.RunPython(charger_seuils, migrations.RunPython.noop),
    ]
