"""Tests de l'extraction et du nettoyage du climat, et des référentiels cités."""
import unittest
from datetime import date, timedelta

from outils.donnees_demo.climat import charger, nettoyer
from outils.donnees_demo.references import charger_references
from outils.donnees_demo.scenario_config import DEBUT_DONNEES, FIN_DONNEES


def _brut(debut, t_min, t_max, pluie=None, rayon=None):
    n = len(t_min)
    return {"daily": {
        "time": [(debut + timedelta(days=i)).isoformat() for i in range(n)],
        "temperature_2m_min": t_min,
        "temperature_2m_max": t_max,
        "precipitation_sum": pluie or [0.0] * n,
        "shortwave_radiation_sum": rayon or [20.0] * n,
    }}


J0 = date(2026, 11, 1)


class NettoyageTests(unittest.TestCase):
    def test_nettoyer_interpole_nulls(self):
        jours = nettoyer(_brut(J0, [20.0, None, 22.0], [28.0, 29.0, 30.0]), J0, J0 + timedelta(days=2))
        self.assertAlmostEqual(jours[1].t_min, 21.0)
        self.assertEqual(jours[1].source, "open-meteo")

    def test_combler_fin_de_periode(self):
        brut = _brut(J0, [20.0] * 25, [28.0] * 25)          # 01/11 → 25/11
        jours = nettoyer(brut, J0, date(2026, 11, 30))
        self.assertEqual([j.jour for j in jours],
                         [J0 + timedelta(days=i) for i in range(30)])
        combles = [j for j in jours if j.source == "comblé"]
        self.assertEqual(len(combles), 5)
        self.assertAlmostEqual(combles[-1].t_max, 28.0)

    def test_nulls_en_fin_sont_combles(self):
        brut = _brut(J0, [20.0, 21.0, None], [28.0, 29.0, None])
        jours = nettoyer(brut, J0, J0 + timedelta(days=2))
        self.assertEqual(jours[2].source, "comblé")

    def test_permute_min_max(self):
        jours = nettoyer(_brut(J0, [30.0], [20.0]), J0, J0)
        self.assertEqual((jours[0].t_min, jours[0].t_max), (20.0, 30.0))

    def test_hors_bornes_interpole(self):
        jours = nettoyer(_brut(J0, [20.0, 99.0, 22.0], [28.0, 28.0, 28.0]), J0, J0 + timedelta(days=2))
        self.assertAlmostEqual(jours[1].t_min, 21.0)

    def test_couverture_complete(self):
        jours = charger()
        attendus = (FIN_DONNEES.date() - DEBUT_DONNEES).days + 1
        self.assertEqual(len(jours), attendus)
        self.assertEqual(jours[0].jour, DEBUT_DONNEES)
        self.assertEqual(jours[-1].jour, FIN_DONNEES.date())
        self.assertTrue(all(5 <= j.t_min <= j.t_max <= 40 for j in jours))


class ReferencesTests(unittest.TestCase):
    def test_references_sourcees(self):
        refs = charger_references()
        for cle in ("rationnement", "croissance", "mortalite", "traitement_hormonal"):
            self.assertIn(cle, refs)
            for nom, entree in refs[cle].items():
                with self.subTest(cle=cle, entree=nom):
                    self.assertTrue(entree["source"])
                    self.assertIn(entree["statut"], ("publié", "hypothèse"))
                    self.assertIn("valeurs", entree)


if __name__ == "__main__":
    unittest.main()
