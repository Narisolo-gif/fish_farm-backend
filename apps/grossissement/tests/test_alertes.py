"""Catalogue unique des alertes : chaque alerte a la même forme.

Tests purs (sans base) : `python manage.py test apps.grossissement.tests.test_alertes`.
"""
import unittest
from datetime import date
from decimal import Decimal as D

from apps.grossissement.alertes import (
    CATALOGUE,
    CLES_ALERTE,
    NIVEAUX,
    construire_alerte,
)
from apps.grossissement.calculs import alertes_suivi, etat_seuil

from .test_calculs import _Pesee


class CatalogueTests(unittest.TestCase):
    def test_codes_connus(self):
        self.assertEqual(set(CATALOGUE), {"PESEE_EN_RETARD", "POIDS_VENTE_ATTEINT"})

    def test_chaque_definition_est_complete(self):
        for code, definition in CATALOGUE.items():
            with self.subTest(code=code):
                self.assertEqual(definition.code, code)
                self.assertIn(definition.niveau, NIVEAUX)
                self.assertTrue(definition.libelle)
                self.assertTrue(definition.regle)
                self.assertTrue(definition.unite_seuil)
                self.assertTrue(definition.valeurs)

    def test_niveaux(self):
        self.assertEqual(CATALOGUE["PESEE_EN_RETARD"].niveau, "attention")
        self.assertEqual(CATALOGUE["POIDS_VENTE_ATTEINT"].niveau, "info")


class ConstruireAlerteTests(unittest.TestCase):
    def test_forme_commune(self):
        alerte = construire_alerte(
            "PESEE_EN_RETARD",
            message="Texte.",
            seuil=0,
            valeurs={"date_prevue": date(2026, 3, 17), "jours_de_retard": 8},
        )
        self.assertEqual(set(alerte), CLES_ALERTE)
        self.assertEqual(alerte["niveau"], "attention")
        self.assertEqual(alerte["seuil"], {"valeur": 0, "unite": "jour"})

    def test_code_inconnu_refuse(self):
        with self.assertRaises(KeyError):
            construire_alerte("INCONNUE", message="x", seuil=0, valeurs={})

    def test_valeurs_manquantes_ou_en_trop_refusees(self):
        with self.assertRaises(ValueError):
            construire_alerte(
                "PESEE_EN_RETARD", message="x", seuil=0, valeurs={"date_prevue": date(2026, 1, 1)}
            )
        with self.assertRaises(ValueError):
            construire_alerte(
                "PESEE_EN_RETARD",
                message="x",
                seuil=0,
                valeurs={"date_prevue": date(2026, 1, 1), "jours_de_retard": 1, "autre": 2},
            )


class AlertesSuiviFormatTests(unittest.TestCase):
    """Les alertes du suivi suivent toutes le format du catalogue."""

    def test_toutes_les_alertes_ont_la_meme_forme(self):
        alertes = alertes_suivi(
            actif=True,
            prochaine_pesee={
                "date_prevue": date(2026, 1, 31), "en_retard": True, "jours_de_retard": 5,
            },
            seuil=etat_seuil([_Pesee(date(2026, 1, 31), D("260.00"))], 250),
            seuil_g=250,
        )
        self.assertEqual(len(alertes), 2)
        for alerte in alertes:
            with self.subTest(code=alerte["code"]):
                definition = CATALOGUE[alerte["code"]]
                self.assertEqual(set(alerte), CLES_ALERTE)
                self.assertEqual(alerte["niveau"], definition.niveau)
                self.assertEqual(alerte["seuil"]["unite"], definition.unite_seuil)
                self.assertEqual(tuple(alerte["valeurs"]), definition.valeurs)

    def test_seuil_de_retard_suit_la_tolerance(self):
        (alerte,) = alertes_suivi(
            actif=True,
            prochaine_pesee={
                "date_prevue": date(2026, 1, 31), "en_retard": True, "jours_de_retard": 5,
            },
            seuil=etat_seuil([], 250),
            seuil_g=250,
            tolerance_jours=2,
        )
        self.assertEqual(alerte["seuil"], {"valeur": 2, "unite": "jour"})
