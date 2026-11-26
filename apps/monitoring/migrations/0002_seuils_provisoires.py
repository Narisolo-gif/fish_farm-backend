"""Seuils d'alerte PROVISOIRES (novembre 2026), à valider par l'exploitation.

Valeurs du document « Validation seuils alerte - exploitant » ; sources et
justifications du rapport « Seuils alerte ferme piscicole Anosy »
(fish-farm-ai/reports/). Aucune norme officielle n'existe : chaque valeur est
une inférence tracée. Elles se modifient ensuite dans l'admin.
"""
from decimal import Decimal

from django.db import migrations


RAPPORT = "Rapport seuils Anosy (nov. 2026)"

LT, GE, GT = "LT", "GE", "GT"
A, C = "attention", "critique"

# (regle, groupe, stade, niveau, comparaison, valeur, source, justification, options)
OXYGENE = [
    ("TILAPIA", "ALEVINAGE", 4, 2,
     "Svobodová 1993 (FAO) : besoin en O2 par kg plus élevé chez les petits poissons",
     "Seuils du grossissement + 1 mg/L ; aucune source tilapia par stade."),
    ("TILAPIA", "GROSSISSEMENT", 3, 1,
     "Boyd & Hanson 2010 ; SRAC 283",
     "Prise alimentaire et croissance réduites vers 3 mg/L ; plancher de gestion 1 mg/L."),
    ("TILAPIA", "GENITEURS", 4, 2,
     "Inférence (aucune source tilapia)",
     "Protéger la ponte et l'incubation buccale."),
    ("CARPE", "ALEVINAGE", 5, 3,
     "FAO X0086E ; WorldFish",
     "Production d'alevins à 5–8 mg/L ; suffocation vers 2 mg/L."),
    ("CARPE", "GROSSISSEMENT", 4, 2,
     "Svobodová 1993 (FAO) ; UF/IFAS FA002",
     "Suffocation à 1,5–2,0 mg/L ; aération d'urgence sous 4 mg/L."),
    ("CARPE", "GENITEURS", 5, 3,
     "FAO, fiche carpe commune",
     "Géniteurs gardés en eau saturée d'oxygène."),
]

# (groupe, stades, haut attention, haut critique, bas attention, bas critique, source, justification)
TEMPERATURE = [
    ("TILAPIA", ("ALEVINAGE", "GROSSISSEMENT"), (GE, 32), (GE, 35), 20, 16,
     "UCC (optimum 27–32 °C) ; FAO T8389E ; SRAC 280 ; OMAFRA",
     "Croissance optimale 27–32 °C ; croissance réduite < 20 °C ; alimentation arrêtée < 16 °C."),
    ("TILAPIA", ("GENITEURS",), (GT, 32), (GE, 35), 24, 22,
     "FAO, fiche tilapia du Nil ; UF/IFAS FA012",
     "Ponte à partir de 24 °C ; ponte toute l'année au-dessus de 22 °C."),
    ("CARPE", ("ALEVINAGE", "GROSSISSEMENT"), (GE, 30), (GE, 33), 18, 12,
     "FAO, fiche carpe commune ; UNESP",
     "Croissance optimale 23–30 °C ; stress dès 32,8 °C ; seuil bas critique théorique sur ce littoral."),
    ("CARPE", ("GENITEURS",), (GT, 26), (GE, 30), 18, 15,
     "FAO, fiche carpe commune",
     "Géniteurs maintenus à 20–24 °C, ponte dès 17–18 °C ; seuil bas critique faiblement fondé."),
]

# (regle, attention, critique, options, source, justification) : grossissement, les deux espèces.
MORTALITE = [
    ("MORTALITE_JOUR", "0.2", "1",
     {A: {"nombre_minimal": 5, "persistance_jours": 7}, C: {"persistance_jours": 7}},
     "MPO Pacifique (1 %/24 h, saumon) ; conversion de la survie par cycle (Rakocy & McGinty)",
     "Morts du jour / effectif au début du jour. Critique : borne MPO transposée du saumon. "
     "Attention et minimum de 5 morts : inférence."),
    ("MORTALITE_GLISSANTE", "1", "2.5",
     {A: {"fenetre_jours": 5, "persistance_jours": 7}, C: {"fenetre_jours": 5, "persistance_jours": 7}},
     "MPO Pacifique (2,5 %/5 j, saumon)",
     "Morts des 5 jours / effectif au début de la fenêtre. Attention : inférence."),
    ("MORTALITE_CYCLE", "10", "20",
     {A: {}, C: {}},
     "Rakocy & McGinty (survie ≥ 90 % en monosexe) ; Springer 2023 (carpe)",
     "Morts depuis la mise en place / effectif initial. Tilapia monosexe ou sexe inconnu "
     "(sexes mélangés : 20 % / 30 %, non géré)."),
    ("MORTALITE_APRES_TRANSFERT", "3", "10",
     {A: {"fenetre_jours": 7}, C: {"fenetre_jours": 7}},
     "J. Appl. Aquaculture 2020 (pertes après transport)",
     "Morts des 7 jours suivant la mise en place / effectif transféré : environ 2 % après un "
     "bon transport, 12 % après un mauvais."),
]


def _lignes():
    for groupe, stade, attention, critique, source, justification in OXYGENE:
        for niveau, valeur in ((A, attention), (C, critique)):
            yield dict(
                regle="OXYGENE", groupe_especes=groupe, stade=stade, niveau=niveau,
                comparaison=LT, valeur=Decimal(valeur), source=f"{RAPPORT} : {source}",
                justification=justification,
            )
    for groupe, stades, haut_a, haut_c, bas_a, bas_c, source, justification in TEMPERATURE:
        for stade in stades:
            for niveau, (comparaison, valeur) in ((A, haut_a), (C, haut_c)):
                yield dict(
                    regle="TEMPERATURE_HAUTE", groupe_especes=groupe, stade=stade,
                    niveau=niveau, comparaison=comparaison, valeur=Decimal(valeur),
                    source=f"{RAPPORT} : {source}", justification=justification,
                )
            for niveau, valeur in ((A, bas_a), (C, bas_c)):
                yield dict(
                    regle="TEMPERATURE_BASSE", groupe_especes=groupe, stade=stade,
                    niveau=niveau, comparaison=LT, valeur=Decimal(valeur),
                    source=f"{RAPPORT} : {source}", justification=justification,
                )
    for regle, attention, critique, options, source, justification in MORTALITE:
        for groupe in ("TILAPIA", "CARPE"):
            for niveau, valeur in ((A, attention), (C, critique)):
                yield dict(
                    regle=regle, groupe_especes=groupe, stade="GROSSISSEMENT",
                    niveau=niveau, comparaison=GE, valeur=Decimal(valeur),
                    source=f"{RAPPORT} : {source}", justification=justification,
                    **options[niveau],
                )


def charger_seuils(apps, schema_editor):
    SeuilAlerte = apps.get_model("monitoring", "SeuilAlerte")
    for ligne in _lignes():
        cle = {k: ligne.pop(k) for k in ("regle", "groupe_especes", "stade", "niveau")}
        # Rejouable : un seuil déjà présent (éventuellement modifié) n'est pas écrasé.
        SeuilAlerte.objects.get_or_create(**cle, defaults={**ligne, "statut": "PROVISOIRE"})


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0001_seuil_alerte"),
    ]

    operations = [
        migrations.RunPython(charger_seuils, migrations.RunPython.noop),
    ]
