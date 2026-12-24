"""Catalogue unique des alertes : chaque alerte a la même forme.

Tests purs (sans base) : `python manage.py test apps.grossissement.tests.test_alertes`.
"""
import unittest
from datetime import date
from decimal import Decimal as D

from apps.grossissement.alertes import (
    CATALOGUE,
    CLES_ALERTE,
    CLES_SEUIL,
    NIVEAUX,
    construire_alerte,
    trier_par_gravite,
)
from apps.grossissement.calculs import alertes_suivi, etat_seuil

from .test_calculs import _Pesee


SEUIL = {"valeur": 0, "statut": "PROVISOIRE", "source": "Test"}


class CatalogueTests(unittest.TestCase):
    def test_niveaux(self):
        self.assertEqual(NIVEAUX, ("info", "attention", "critique"))
        self.assertEqual(CATALOGUE["PESEE_EN_RETARD"].niveaux, ("attention",))
        self.assertEqual(CATALOGUE["POIDS_VENTE_ATTEINT"].niveaux, ("info",))

    def test_chaque_definition_est_complete(self):
        for code, definition in CATALOGUE.items():
            with self.subTest(code=code):
                self.assertEqual(definition.code, code)
                self.assertTrue(definition.niveaux)
                self.assertTrue(set(definition.niveaux) <= set(NIVEAUX))
                self.assertTrue(definition.libelle)
                self.assertTrue(definition.regle)
                self.assertTrue(definition.unite_seuil)
                self.assertTrue(definition.valeurs)


class ConstruireAlerteTests(unittest.TestCase):
    def test_forme_commune(self):
        alerte = construire_alerte(
            "PESEE_EN_RETARD",
            message="Texte.",
            seuil=SEUIL,
            valeurs={"date_prevue": date(2026, 3, 17), "jours_de_retard": 8},
        )
        self.assertEqual(set(alerte), CLES_ALERTE)
        self.assertEqual(set(alerte["seuil"]), CLES_SEUIL)
        self.assertEqual(alerte["niveau"], "attention")
        self.assertEqual(
            alerte["seuil"],
            {"valeur": 0, "unite": "jour", "statut": "PROVISOIRE", "source": "Test"},
        )

    def test_code_inconnu_refuse(self):
        with self.assertRaises(KeyError):
            construire_alerte("INCONNUE", message="x", seuil=SEUIL, valeurs={})

    def test_niveau_non_prevu_refuse(self):
        with self.assertRaises(ValueError):
            construire_alerte(
                "PESEE_EN_RETARD", niveau="critique", message="x", seuil=SEUIL,
                valeurs={"date_prevue": date(2026, 1, 1), "jours_de_retard": 1},
            )

    def test_seuil_incomplet_ou_statut_inconnu_refuse(self):
        valeurs = {"date_prevue": date(2026, 1, 1), "jours_de_retard": 1}
        with self.assertRaises(ValueError):
            construire_alerte("PESEE_EN_RETARD", message="x", seuil={"valeur": 0}, valeurs=valeurs)
        with self.assertRaises(ValueError):
            construire_alerte(
                "PESEE_EN_RETARD", message="x",
                seuil={**SEUIL, "statut": "INVENTE"}, valeurs=valeurs,
            )

    def test_valeurs_manquantes_ou_en_trop_refusees(self):
        with self.assertRaises(ValueError):
            construire_alerte(
                "PESEE_EN_RETARD", message="x", seuil=SEUIL,
                valeurs={"date_prevue": date(2026, 1, 1)},
            )
        with self.assertRaises(ValueError):
            construire_alerte(
                "PESEE_EN_RETARD",
                message="x",
                seuil=SEUIL,
                valeurs={"date_prevue": date(2026, 1, 1), "jours_de_retard": 1, "autre": 2},
            )

    def test_tri_par_gravite_stable(self):
        alertes = [
            {"code": "A", "niveau": "info"},
            {"code": "B", "niveau": "attention"},
            {"code": "C", "niveau": "critique"},
            {"code": "D", "niveau": "attention"},
        ]
        self.assertEqual([a["code"] for a in trier_par_gravite(alertes)], ["C", "B", "D", "A"])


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
                self.assertIn(alerte["niveau"], definition.niveaux)
                self.assertEqual(alerte["seuil"]["unite"], definition.unite_seuil)
                self.assertEqual(alerte["seuil"]["statut"], "PROVISOIRE")
                self.assertTrue(alerte["seuil"]["source"])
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
        self.assertEqual((alerte["seuil"]["valeur"], alerte["seuil"]["unite"]), (2, "jour"))
