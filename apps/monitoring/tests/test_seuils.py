"""Seuils d'alerte : règles pures, valeurs provisoires chargées, contraintes.

`python manage.py test apps.monitoring`
"""
import unittest
from datetime import date
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.monitoring.models import SeuilAlerte
from apps.monitoring.services import seuils_applicables
from apps.monitoring.seuils import (
    Seuil,
    combiner_groupes,
    groupe_especes,
    niveau_atteint,
    plus_prudent,
)


def _seuil(comparaison, valeur, niveau="attention", regle="OXYGENE"):
    return Seuil(
        regle=regle, niveau=niveau, comparaison=comparaison, valeur=D(valeur),
        statut="PROVISOIRE", source="Test",
    )


class SeuilPurTests(unittest.TestCase):
    def test_comparaisons_aux_bornes(self):
        self.assertTrue(_seuil("LT", "3").franchi(D("2.99")))
        self.assertFalse(_seuil("LT", "3").franchi(D("3")))
        self.assertTrue(_seuil("GE", "32").franchi(D("32")))
        self.assertFalse(_seuil("GE", "32").franchi(D("31.99")))
        self.assertFalse(_seuil("GT", "32").franchi(D("32")))
        self.assertTrue(_seuil("GT", "32").franchi(D("32.01")))

    def test_plus_prudent(self):
        # Minimum : la valeur la plus haute se déclenche plus tôt.
        self.assertEqual(plus_prudent(_seuil("LT", "3"), _seuil("LT", "4")).valeur, D("4"))
        # Maximum : la plus basse ; à valeur égale, « ≥ » avant « > ».
        self.assertEqual(plus_prudent(_seuil("GE", "32"), _seuil("GE", "30")).valeur, D("30"))
        self.assertEqual(plus_prudent(_seuil("GT", "26"), _seuil("GE", "26")).comparaison, "GE")

    def test_groupe_especes(self):
        self.assertEqual(groupe_especes({"TILAPIA"}, "TILAPIA"), "TILAPIA")
        self.assertEqual(groupe_especes(set(), "CARPE"), "CARPE")
        self.assertEqual(groupe_especes({"TILAPIA", "CARPE"}, "CARPE"), "MIXTE")
        self.assertEqual(groupe_especes({"TILAPIA"}, "CARPE"), "MIXTE")

    def test_combiner_et_niveau_atteint(self):
        tilapia = {"attention": _seuil("LT", "3"), "critique": _seuil("LT", "1", "critique")}
        carpe = {"attention": _seuil("LT", "4"), "critique": _seuil("LT", "2", "critique")}
        mixte = combiner_groupes(tilapia, carpe)
        self.assertEqual((mixte["attention"].valeur, mixte["critique"].valeur), (D("4"), D("2")))
        self.assertEqual(niveau_atteint(D("1.5"), mixte)[0], "critique")
        self.assertEqual(niveau_atteint(D("3.5"), mixte)[0], "attention")
        self.assertEqual(niveau_atteint(D("4"), mixte), (None, None))


class SeuilsProvisoiresTests(TestCase):
    """Valeurs chargées par la migration 0002 (document validé par l'exploitant)."""

    def _valeurs(self, regle, groupe, stade="GROSSISSEMENT"):
        seuils = seuils_applicables(regle, groupe, stade)
        return {niveau: (s.comparaison, s.valeur) for niveau, s in seuils.items()}

    def test_toutes_provisoires_et_sourcees(self):
        # 52 (migration 0002) + 36 composés azotés (0004) + 12 NH3 toxique (0006).
        self.assertEqual(SeuilAlerte.objects.count(), 100)
        self.assertFalse(SeuilAlerte.objects.exclude(statut="PROVISOIRE").exists())
        self.assertFalse(SeuilAlerte.objects.filter(source="").exists())

    def test_oxygene_grossissement(self):
        self.assertEqual(
            self._valeurs("OXYGENE", "TILAPIA"),
            {"attention": ("LT", D("3")), "critique": ("LT", D("1"))},
        )
        self.assertEqual(
            self._valeurs("OXYGENE", "CARPE"),
            {"attention": ("LT", D("4")), "critique": ("LT", D("2"))},
        )
        # Bassin mixte : valeur de la carpe (la plus prudente).
        self.assertEqual(self._valeurs("OXYGENE", "MIXTE"), self._valeurs("OXYGENE", "CARPE"))

    def test_temperature_mixte_prend_chaque_borne_la_plus_prudente(self):
        self.assertEqual(
            self._valeurs("TEMPERATURE_HAUTE", "MIXTE"),
            {"attention": ("GE", D("30")), "critique": ("GE", D("33"))},
        )
        self.assertEqual(
            self._valeurs("TEMPERATURE_BASSE", "MIXTE"),
            {"attention": ("LT", D("20")), "critique": ("LT", D("16"))},
        )
        self.assertEqual(
            self._valeurs("TEMPERATURE_HAUTE", "TILAPIA", "GENITEURS"),
            {"attention": ("GT", D("32")), "critique": ("GE", D("35"))},
        )

    def test_mortalite_grossissement(self):
        jour = seuils_applicables("MORTALITE_JOUR", "TILAPIA", "GROSSISSEMENT")
        self.assertEqual(
            (jour["attention"].valeur, jour["attention"].nombre_minimal), (D("0.2"), 5)
        )
        self.assertEqual(jour["critique"].persistance_jours, 7)
        glissante = seuils_applicables("MORTALITE_GLISSANTE", "CARPE", "GROSSISSEMENT")
        self.assertEqual((glissante["critique"].valeur, glissante["critique"].fenetre_jours), (D("2.5"), 5))
        transfert = seuils_applicables("MORTALITE_APRES_TRANSFERT", "MIXTE", "GROSSISSEMENT")
        self.assertEqual((transfert["attention"].valeur, transfert["attention"].fenetre_jours), (D("3"), 7))

    def test_composes_azotes(self):
        # Règle de l'exploitation : avoisiner 0 ; > 0 attention, > 0,25 mg/L critique.
        for regle in ("AMMONIAC", "NITRITE"):
            for groupe in ("TILAPIA", "CARPE", "MIXTE"):
                for stade in ("ALEVINAGE", "GROSSISSEMENT", "GENITEURS"):
                    with self.subTest(regle=regle, groupe=groupe, stade=stade):
                        self.assertEqual(
                            self._valeurs(regle, groupe, stade),
                            {"attention": ("GT", D("0")), "critique": ("GT", D("0.25"))},
                        )
        # Nitrate : seuils des sources (peu toxique).
        self.assertEqual(
            self._valeurs("NITRATE", "MIXTE"),
            {"attention": ("GE", D("20")), "critique": ("GE", D("100"))},
        )
        ligne = SeuilAlerte.objects.get(
            regle="NITRATE", groupe_especes="CARPE", stade="GROSSISSEMENT", niveau="critique"
        )
        self.assertEqual(ligne.unite, "mg/L")
        ligne.full_clean()  # cohérent pour l'admin (comparaison, ordre des niveaux)
        # NH3 toxique estimé (ammoniac total, pH, température de l'eau).
        self.assertEqual(
            self._valeurs("AMMONIAC_TOXIQUE", "MIXTE", "ALEVINAGE"),
            {"attention": ("GE", D("0.02")), "critique": ("GE", D("0.05"))},
        )

    def test_aucun_seuil_defini(self):
        self.assertEqual(seuils_applicables("MORTALITE_JOUR", "TILAPIA", "ALEVINAGE"), {})

    def test_unites_concordent_avec_le_catalogue(self):
        ligne = SeuilAlerte.objects.get(
            regle="OXYGENE", groupe_especes="CARPE", stade="GROSSISSEMENT", niveau="critique"
        )
        self.assertEqual(ligne.unite, "mg/L")
        self.assertIn("< 2.000 mg/L", str(ligne))


class SeuilAlerteContraintesTests(TestCase):
    def setUp(self):
        self.ligne = SeuilAlerte.objects.get(
            regle="OXYGENE", groupe_especes="TILAPIA", stade="GROSSISSEMENT", niveau="attention"
        )

    def test_validation_exige_auteur_et_date_en_base(self):
        self.ligne.statut = "VALIDE"
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.ligne.save()

    def test_validation_tracee(self):
        utilisateur = get_user_model().objects.create_user(username="directeur", password="x")
        self.ligne.statut = "VALIDE"
        self.ligne.valide_par = utilisateur
        self.ligne.date_validation = date(2026, 12, 1)
        self.ligne.full_clean()
        self.ligne.save()
        self.ligne.refresh_from_db()
        self.assertEqual(self.ligne.statut, "VALIDE")

    def test_unicite(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            SeuilAlerte.objects.create(
                regle="OXYGENE", groupe_especes="TILAPIA", stade="GROSSISSEMENT",
                niveau="attention", comparaison="LT", valeur=D("2"), source="Doublon",
            )

    def test_admin_refuse_une_comparaison_incoherente(self):
        self.ligne.comparaison = "GE"
        with self.assertRaises(ValidationError) as erreur:
            self.ligne.full_clean()
        self.assertIn("comparaison", erreur.exception.message_dict)

    def test_admin_refuse_un_critique_moins_severe(self):
        # Oxygène TILAPIA grossissement : critique < 1 ; attention à 0,5 serait incohérent.
        self.ligne.valeur = D("0.5")
        with self.assertRaises(ValidationError) as erreur:
            self.ligne.full_clean()
        self.assertIn("valeur", erreur.exception.message_dict)
