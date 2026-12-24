"""Tests de l'assemblage du scénario et du contrôle de cohérence (règles R01 à R10)."""
import copy
import unittest
from datetime import date, datetime

from outils.donnees_demo.controle import controler
from outils.donnees_demo.scenario_config import FUSEAU, LOTS, echeances_jusqua
from outils.donnees_demo.schema import FEUILLES
from outils.donnees_demo.simulation.scenario import construire_scenario

SCENARIO = construire_scenario()
TABLES = SCENARIO.tables
D = LOTS["D"]


def _poids_moyen(pesees, reference, jour):
    lignes = [p for p in pesees if p["reference_lot_grossissement"] == reference
              and p["date_pesee"] == jour]
    return sum(p["poids_total_g"] for p in lignes) / sum(p["nombre_poissons"] for p in lignes)


class ScenarioTests(unittest.TestCase):
    def test_feuilles_et_colonnes(self):
        self.assertEqual(set(TABLES), set(FEUILLES))
        for feuille, lignes in TABLES.items():
            for ligne in lignes:
                self.assertEqual(tuple(ligne), FEUILLES[feuille], feuille)

    def test_construire_conforme(self):
        self.assertEqual(controler(TABLES), [])

    def test_d_sous_seuil_jusqu_au_30(self):
        dates = sorted({p["date_pesee"] for p in TABLES["Pesees"]
                        if p["reference_lot_grossissement"] == D.reference_gro})
        jours = [(j - D.jalons.mise_en_place).days for j in dates]
        self.assertEqual(jours, [0] + echeances_jusqua(180))
        for jour in dates:
            self.assertLess(_poids_moyen(TABLES["Pesees"], D.reference_gro, jour), 250)
        self.assertGreaterEqual(SCENARIO.attendus["D"]["poids_30_11"], 250)

    def test_episode_d_oxygene_et_mortalite(self):
        aube = [m for m in TABLES["Parametres_Environnementaux"]
                if m["reference_bassin"] == "BAS-GRO-01"
                and m["date_heure_prelevement"] == datetime(2026, 12, 1, 6, tzinfo=FUSEAU)]
        self.assertEqual(len(aube), 1)
        self.assertLess(aube[0]["oxygene"], 3.0)
        pics = [e for e in TABLES["Mortalites_Pertes"] if e["reference_bassin"] == "BAS-GRO-01"
                and e["cause_mortalite"] == "Manque d'oxygène"]
        self.assertEqual([e["date_evenement"].date() for e in pics], [date(2026, 11, 30)])

    def test_ic_realiste_en_etang(self):
        plages = {"Tilapia": (1.3, 1.9), "Carpe": (1.6, 2.3)}
        for g in TABLES["Grossissement"]:
            ref, bassin = g["reference_lot_grossissement"], g["reference_bassin_grossissement"]
            entree, fin = g["date_mise_en_place"].date(), g["date_cloture"]
            dates = sorted({p["date_pesee"] for p in TABLES["Pesees"]
                            if p["reference_lot_grossissement"] == ref})
            morts = sum(e["quantite"] for e in TABLES["Mortalites_Pertes"]
                        if e["reference_bassin"] == bassin and entree <= e["date_evenement"].date() <= dates[-1])
            kg = sum(d["quantite_g"] for d in TABLES["Distributions_Provende"]
                     if d["reference_bassin"] == bassin and entree < d["date_debut"]
                     and d["date_fin"] < dates[-1]) / 1000
            gain = ((g["effectif_initial"] - morts) * _poids_moyen(TABLES["Pesees"], ref, dates[-1])
                    - g["effectif_initial"] * _poids_moyen(TABLES["Pesees"], ref, dates[0])) / 1000
            bas, haut = plages[g["espece"]]
            with self.subTest(lot=ref):
                # Comparé tel qu'il s'affiche, à 2 décimales.
                self.assertTrue(bas <= round(kg / gain, 2) <= haut, round(kg / gain, 2))

    def test_lot_a_sans_ligne_lots(self):
        self.assertNotIn(LOTS["A"].reference_lot, {l["reference_lot"] for l in TABLES["Lots"]})
        self.assertIn("ECL-2026-T05", {e["reference_eclosion"] for e in TABLES["Eclosion"]})

    def test_deterministe(self):
        self.assertEqual(construire_scenario().tables, TABLES)


class ControleTests(unittest.TestCase):
    def test_controle_detecte_hapa_partage(self):
        tables = copy.deepcopy(TABLES)
        intrus = dict(next(s for s in tables["Stocks"] if s["reference_lot"] == LOTS["C"].reference_lot))
        intrus["reference_lot"] = LOTS["D"].reference_lot
        intrus["date_mise_en_stock"] = datetime(2026, 10, 21, 9, tzinfo=FUSEAU)
        tables["Stocks"].append(intrus)
        self.assertIn("R03", {e.regle for e in controler(tables)})

    def test_controle_detecte_reference_longue(self):
        tables = copy.deepcopy(TABLES)
        tables["Bassins"][0]["reference_bassin"] = "BAS-REFERENCE-TROP-LONGUE"
        self.assertIn("R01", {e.regle for e in controler(tables)})

    def test_controle_detecte_mesure_manquante(self):
        tables = copy.deepcopy(TABLES)
        tables["Parametres_Environnementaux"] = [
            m for m in tables["Parametres_Environnementaux"]
            if not (m["reference_bassin"] == "BAS-GRO-01"
                    and m["date_heure_prelevement"].date() == date(2026, 8, 2))]
        self.assertIn("R09", {e.regle for e in controler(tables)})

    def test_controle_detecte_seuil_atteint_trop_tot(self):
        tables = copy.deepcopy(TABLES)
        for p in tables["Pesees"]:
            if p["reference_lot_grossissement"] == D.reference_gro:
                p["poids_total_g"] = p["nombre_poissons"] * 260.0
        self.assertIn("R07", {e.regle for e in controler(tables)})


if __name__ == "__main__":
    unittest.main()
