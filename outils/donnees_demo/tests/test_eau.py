"""Tests de la simulation des paramètres d'eau (spec § 6.2)."""
import random
import statistics
import unittest
from datetime import date, datetime, time

from outils.donnees_demo.climat import charger
from outils.donnees_demo.scenario_config import BASSINS, FUSEAU
from outils.donnees_demo.simulation.eau import Episode, simuler_mesures

ETANG = next(b for b in BASSINS if b.reference == "BAS-GRO-01")
SEUIL_ATTENTION_OXYGENE_TILAPIA = 3.0
CLIMAT = charger()


def _jours(debut, fin):
    return [j for j in CLIMAT if debut <= j.jour <= fin]


def _mesures(debut, fin, biomasse=0.0, episodes=(), graine=1):
    return simuler_mesures(ETANG, _jours(debut, fin), lambda _jour: biomasse,
                           list(episodes), random.Random(graine))


def _a(jour, heure):
    return datetime.combine(jour, heure, tzinfo=FUSEAU)


class EauTests(unittest.TestCase):
    def test_deux_mesures_par_jour(self):
        mesures = _mesures(date(2026, 11, 28), date(2026, 11, 30))
        instants = [m["date_heure_prelevement"] for m in mesures]
        self.assertEqual(instants, [
            _a(date(2026, 11, 28), time(6)), _a(date(2026, 11, 28), time(15)),
            _a(date(2026, 11, 29), time(6)), _a(date(2026, 11, 29), time(15)),
            _a(date(2026, 11, 30), time(6)),
        ])
        self.assertTrue(all(m["reference_bassin"] == "BAS-GRO-01" for m in mesures))

    def test_aube_plus_froide_et_moins_oxygenee(self):
        mesures = _mesures(date(2026, 2, 1), date(2026, 2, 28))
        aube = [m for m in mesures if m["date_heure_prelevement"].hour == 6]
        apres_midi = [m for m in mesures if m["date_heure_prelevement"].hour == 15]
        for a, p in zip(aube, apres_midi):
            self.assertLess(a["temperature_eau"], p["temperature_eau"])
            self.assertLess(a["oxygene"], p["oxygene"])
            self.assertLess(a["ph"], p["ph"])

    def test_hiver_austral(self):
        juillet = _mesures(date(2026, 7, 1), date(2026, 7, 31))
        fevrier = _mesures(date(2026, 2, 1), date(2026, 2, 28))
        moyenne = lambda ms: statistics.mean(m["temperature_eau"] for m in ms)
        self.assertTrue(19 <= moyenne(juillet) <= 24, moyenne(juillet))
        self.assertTrue(26 <= moyenne(fevrier) <= 31, moyenne(fevrier))

    def test_episode_oxygene_bas(self):
        episode = Episode(_a(date(2026, 11, 29), time(0)), _a(date(2026, 11, 30), time(8)),
                          {"oxygene": -3.0})
        mesures = _mesures(date(2026, 11, 20), date(2026, 11, 30), biomasse=1100,
                           episodes=[episode])
        aubes = {m["date_heure_prelevement"].date(): m["oxygene"]
                 for m in mesures if m["date_heure_prelevement"].hour == 6}
        self.assertLess(aubes[date(2026, 11, 29)], SEUIL_ATTENTION_OXYGENE_TILAPIA)
        self.assertLess(aubes[date(2026, 11, 30)], SEUIL_ATTENTION_OXYGENE_TILAPIA)
        self.assertGreaterEqual(aubes[date(2026, 11, 28)], SEUIL_ATTENTION_OXYGENE_TILAPIA)

    def test_sans_episode_aucune_alerte_oxygene(self):
        mesures = _mesures(date(2026, 1, 1), date(2026, 11, 30), biomasse=1100)
        self.assertGreaterEqual(min(m["oxygene"] for m in mesures), 4.0)

    def test_ammoniac_sous_seuil_detection_rapporte_zero(self):
        mesures = _mesures(date(2026, 11, 1), date(2026, 11, 10), biomasse=0.0)
        self.assertTrue(all(m["ammoniac"] == 0.0 and m["nitrite"] == 0.0 for m in mesures))
        self.assertTrue(all(0 < m["nitrate"] < 20 for m in mesures))

    def test_deterministe(self):
        debut, fin = date(2026, 6, 1), date(2026, 6, 30)
        self.assertEqual(_mesures(debut, fin, graine=7), _mesures(debut, fin, graine=7))
        self.assertNotEqual(_mesures(debut, fin, graine=7), _mesures(debut, fin, graine=8))


if __name__ == "__main__":
    unittest.main()
