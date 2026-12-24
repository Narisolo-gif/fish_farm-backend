"""Tests de la croissance, de la ration et des mortalités simulées."""
import random
import unittest
from datetime import date, timedelta

from outils.donnees_demo.references import charger_references
from outils.donnees_demo.simulation.biologie import (
    Pic,
    mortalites,
    poids_journalier,
    ration_g,
)

REFS = charger_references()


def _temperatures(debut, fin, valeur_par_mois):
    jours, jour = {}, debut
    while jour <= fin:
        jours[jour] = valeur_par_mois(jour.month)
        jour += timedelta(days=1)
    return jours


class CroissanceTests(unittest.TestCase):
    def test_extremites_exactes(self):
        debut, fin = date(2026, 5, 19), date(2026, 11, 30)
        poids = poids_journalier("TILAPIA", 15.0, 255.0,
                                 _temperatures(debut, fin, lambda m: 27.0), debut, fin, REFS)
        self.assertAlmostEqual(poids[debut], 15.0, places=6)
        self.assertAlmostEqual(poids[fin], 255.0, places=6)
        valeurs = [poids[j] for j in sorted(poids)]
        self.assertEqual(valeurs, sorted(valeurs))

    def test_croissance_ralentit_en_hiver(self):
        debut, fin = date(2026, 1, 1), date(2026, 12, 31)
        temperatures = _temperatures(debut, fin, lambda m: 21.0 if m in (6, 7, 8) else 28.0)
        poids = poids_journalier("TILAPIA", 15.0, 600.0, temperatures, debut, fin, REFS)
        # À poids comparable (même fenêtre de 10 jours autour d'un poids donné), le gain
        # est plus faible en juillet qu'en mai.
        gain = lambda j: poids[j + timedelta(days=1)] - poids[j]
        self.assertLess(gain(date(2026, 7, 15)) / poids[date(2026, 7, 15)] ** (2 / 3),
                        gain(date(2026, 5, 15)) / poids[date(2026, 5, 15)] ** (2 / 3))


class RationTests(unittest.TestCase):
    def test_ration_decroit_avec_poids(self):
        pourcentages = [ration_g("TILAPIA", p, 1000, REFS) / (p * 1000) for p in (0.05, 1, 10, 100, 300)]
        self.assertEqual(pourcentages, sorted(pourcentages, reverse=True))

    def test_ration_en_grammes_entiers(self):
        self.assertIsInstance(ration_g("CARPE", 50.0, 3000, REFS), int)
        self.assertEqual(ration_g("TILAPIA", 100.0, 0, REFS), 0)


class MortaliteTests(unittest.TestCase):
    def test_survie_dans_la_plage_publiee(self):
        debut, fin = date(2026, 3, 10), date(2026, 4, 3)
        evenements = mortalites("traitement_hormonal", 4000, debut, fin, REFS, random.Random(3))
        total = sum(e.quantite for e in evenements)
        survie = REFS["mortalite"]["traitement_hormonal"]["valeurs"]
        self.assertTrue(4000 * (1 - survie["survie_max"]) - 1 <= total
                        <= 4000 * (1 - survie["survie_min"]) + 1, total)
        self.assertTrue(all(debut < e.instant.date() <= fin for e in evenements))
        self.assertTrue(all(e.type == "Mortalité" and e.cause for e in evenements))

    def test_pic_date_et_cause(self):
        debut, fin = date(2026, 5, 19), date(2026, 11, 29)
        pic = Pic(date(2026, 11, 29), 0.9, "Manque d'oxygène")
        evenements = mortalites("grossissement", 5000, debut, fin, REFS, random.Random(3), pics=[pic])
        du_jour = [e for e in evenements if e.instant.date() == pic.jour and e.cause == pic.cause]
        self.assertEqual(sum(e.quantite for e in du_jour), 45)


if __name__ == "__main__":
    unittest.main()
