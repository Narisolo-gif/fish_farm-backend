"""Tests de la configuration du scénario de démonstration (spec § 3 et § 4)."""
import unittest
from datetime import date, timedelta

from outils.donnees_demo.scenario_config import (
    BASSINS,
    FIN_DONNEES,
    LOTS,
    echeances_jusqua,
)
from outils.donnees_demo.schema import FEUILLES, ORDRE_FEUILLES

JOUR_DE_TOURNAGE = FIN_DONNEES.date()

# En-têtes réels du modèle docs/modele_import_pisciculture.xlsx.
COLONNES_MODELE = {
    "Bassins": ("reference_bassin", "nom", "categorie", "statut", "superficie_m2",
                "capacite_max_poissons", "observation"),
    "Hapas": ("reference_hapa", "reference_bassin", "nom", "finalite", "statut", "observation"),
    "Provendes": ("reference_provende", "type_provende", "date_production",
                  "quantite_produite_kg", "remarques"),
    "Reproduction": ("reference_reproduction", "reference_bassin", "espece",
                     "date_mise_en_place", "nombre_individus_mis_en_place", "dont_males",
                     "dont_femelles", "nombre_morts", "date_fin", "observation"),
    "Ponte": ("reference_ponte", "reference_reproduction", "date_ponte", "quantité_oeufs",
              "observation"),
    "Eclosion": ("reference_eclosion", "reference_ponte", "date_eclosion", "nombre_alevins",
                 "observation"),
    "Lots": ("reference_lot", "reference_eclosion", "espece", "quantite_initiale",
             "date_creation", "etape_actuelle", "observation"),
    "Traitements": ("reference_lot", "reference_bassin", "references_hapas", "date_debut",
                    "date_fin", "description", "effectif_initial", "nombre_morts_total",
                    "effectif_final", "statut", "observation"),
    "Stocks": ("reference_lot", "reference_bassin", "reference_hapa", "effectif_entrant",
               "date_mise_en_stock", "finalite", "justification_ecart", "observation"),
    "Grossissement": ("reference_lot_grossissement", "reference_lot_origine",
                      "reference_bassin_stock", "references_hapas_origine",
                      "reference_bassin_grossissement", "espece", "date_mise_en_place",
                      "effectif_initial", "statut", "date_cloture", "observation"),
    "Pesees": ("reference_lot_grossissement", "date_pesee", "classe_taille",
               "nombre_poissons", "poids_total_g", "observation"),
    "Mortalites_Pertes": ("reference_bassin", "reference_hapa", "espece", "date_evenement",
                          "type_evenement", "quantite", "cause_mortalite", "categorie_perte",
                          "justification", "observation"),
}


def _jalons_dates(jalons):
    """Dates d'un lot dans l'ordre métier attendu (les absentes sont ignorées)."""
    ordre = [jalons.reproduction, jalons.ponte, jalons.eclosion, jalons.creation_lot,
             jalons.ouverture_traitement, jalons.cloture_traitement, jalons.mise_en_stock,
             *jalons.ventes, jalons.mise_en_place, jalons.cloture, jalons.evacuation]
    return [d for d in ordre if d is not None]


class ConfigurationScenarioTests(unittest.TestCase):
    def test_references_20_caracteres(self):
        refs = ([b.reference for b in BASSINS] + [h for b in BASSINS for h in b.hapas]
                + [lot.reference_lot for lot in LOTS.values()]
                + [lot.reference_gro for lot in LOTS.values() if lot.reference_gro])
        self.assertTrue(all(len(r) <= 20 for r in refs), [r for r in refs if len(r) > 20])
        self.assertEqual(len(refs), len(set(refs)))

    def test_d_j195_le_jour_de_tournage(self):
        self.assertEqual((JOUR_DE_TOURNAGE - LOTS["D"].jalons.mise_en_place).days, 195)
        self.assertEqual(echeances_jusqua(200)[:4], [30, 60, 75, 90])
        self.assertIn(195, echeances_jusqua(200))

    def test_b_fin_prevue_le_jour_de_tournage(self):
        self.assertEqual(LOTS["B"].jalons.ouverture_traitement + timedelta(days=25),
                         JOUR_DE_TOURNAGE)

    def test_jalons_ordonnes_et_passes(self):
        for cle, lot in LOTS.items():
            dates = _jalons_dates(lot.jalons)
            with self.subTest(lot=cle):
                self.assertEqual(dates, sorted(dates))
                self.assertLessEqual(max(dates), FIN_DONNEES.date())

    def test_etapes_filmees_absentes(self):
        self.assertIsNone(LOTS["A"].jalons.creation_lot)
        self.assertIsNone(LOTS["B"].jalons.cloture_traitement)
        self.assertIsNone(LOTS["C"].jalons.mise_en_place)
        self.assertIsNone(LOTS["D"].jalons.cloture)

    def test_hapas_traitement_libres_pour_a(self):
        self.assertTrue(set(LOTS["A"].hapas_traitement).isdisjoint(LOTS["B"].hapas_traitement))

    def test_h2_libere_l_etang_de_c(self):
        self.assertEqual(LOTS["H2"].bassin_gro, "BAS-GRO-02")
        self.assertLess(LOTS["H2"].jalons.evacuation, JOUR_DE_TOURNAGE)

    def test_h1_carpe_sans_traitement(self):
        self.assertEqual(LOTS["H1"].espece, "CARPE")
        self.assertEqual(LOTS["H1"].parcours, "SANS_TRAITEMENT")
        self.assertIsNone(LOTS["H1"].jalons.ouverture_traitement)

    def test_feuilles_du_modele_conservees(self):
        for feuille, colonnes in COLONNES_MODELE.items():
            with self.subTest(feuille=feuille):
                self.assertEqual(FEUILLES[feuille][:len(colonnes)], colonnes)
        self.assertEqual(FEUILLES["Distributions_Provende"],
                         ("reference_bassin", "reference_hapa", "reference_provende",
                          "date_debut", "date_fin", "quantite_g", "observation"))
        self.assertIn("pourcentage_echantillon", FEUILLES["Pesees"])
        self.assertIn("date_evacuation", FEUILLES["Grossissement"])
        self.assertIn("Parametres_Environnementaux", FEUILLES)
        self.assertIn("Sorties_Vente", FEUILLES)
        self.assertEqual(set(ORDRE_FEUILLES), set(FEUILLES))


if __name__ == "__main__":
    unittest.main()
