"""Tests de l'export Excel (copie du modèle) et de sa relecture."""
import hashlib
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from outils.donnees_demo.exporter import MODELE, ecrire, ecrire_rapport, lire, listes_deroulantes
from outils.donnees_demo.references import charger_references
from outils.donnees_demo.scenario_config import FUSEAU
from outils.donnees_demo.schema import FEUILLES
from outils.donnees_demo.simulation.scenario import construire_scenario

SCENARIO = construire_scenario()


def _empreinte(chemin):
    return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()


def _petite_table():
    tables = {feuille: [] for feuille in FEUILLES}
    tables["Bassins"].append({c: None for c in FEUILLES["Bassins"]} | {
        "reference_bassin": "BAS-X", "categorie": "Stocks", "statut": "Actif", "superficie_m2": 120})
    tables["Stocks"].append({c: None for c in FEUILLES["Stocks"]} | {
        "reference_lot": "LOT-X", "reference_bassin": "BAS-X", "reference_hapa": "HAP-X",
        "effectif_entrant": 2500, "finalite": "Vente",
        "date_mise_en_stock": datetime(2026, 4, 4, 17, 30, tzinfo=FUSEAU)})
    tables["Provendes"].append({c: None for c in FEUILLES["Provendes"]} | {
        "reference_provende": "PRV-X", "type_provende": "Croissance",
        "date_production": date(2026, 3, 25), "quantite_produite_kg": 12.5})
    return tables


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.sortie = Path(self.dossier.name) / "sortie.xlsx"

    def tearDown(self):
        self.dossier.cleanup()

    def test_aller_retour(self):
        tables = _petite_table()
        ecrire(tables, MODELE, self.sortie)
        self.assertEqual(lire(self.sortie), tables)

    def test_aller_retour_scenario_complet(self):
        ecrire(SCENARIO.tables, MODELE, self.sortie)
        self.assertEqual(lire(self.sortie), SCENARIO.tables)

    def test_modele_intact(self):
        avant = _empreinte(MODELE)
        ecrire(_petite_table(), MODELE, self.sortie)
        self.assertEqual(_empreinte(MODELE), avant)

    def test_libelles_listes(self):
        classeur = load_workbook(MODELE, read_only=True)
        libelles = {v for ligne in classeur["Listes"].iter_rows(min_row=2, values_only=True)
                    for v in ligne[0::2] if v}
        colonnes = ("categorie", "statut", "type_provende", "espece", "etape_actuelle",
                    "finalite", "type_evenement", "cause_mortalite", "categorie_perte",
                    "classe_taille")
        for feuille, lignes in SCENARIO.tables.items():
            for ligne in lignes:
                for colonne in colonnes:
                    if ligne.get(colonne):
                        self.assertIn(ligne[colonne], libelles, f"{feuille}.{colonne}")

    def test_listes_deroulantes_conservees(self):
        ecrire(_petite_table(), MODELE, self.sortie)
        attendues = listes_deroulantes(MODELE)
        classeur = load_workbook(self.sortie)
        for feuille, listes in attendues.items():
            formules = {dv.formula1 for dv in classeur[feuille].data_validations.dataValidation
                        if dv.type == "list"}
            with self.subTest(feuille=feuille):
                self.assertTrue({f for _, f in listes} <= formules)

    def test_nouvelles_feuilles_et_dictionnaire(self):
        ecrire(_petite_table(), MODELE, self.sortie)
        classeur = load_workbook(self.sortie, read_only=True)
        for feuille in ("Sorties_Vente", "Parametres_Environnementaux"):
            entete = next(classeur[feuille].iter_rows(max_row=1, values_only=True))
            self.assertEqual(tuple(entete), FEUILLES[feuille])
        decrites = {(l[0], l[1]) for l in classeur["Dictionnaire"].iter_rows(min_row=2, values_only=True) if l[0]}
        for feuille, colonnes in FEUILLES.items():
            for colonne in colonnes:
                self.assertIn((feuille, colonne), decrites)

    def test_rapport(self):
        chemin = Path(self.dossier.name) / "rapport.md"
        ecrire_rapport(SCENARIO.tables, charger_references(), 2026, chemin, SCENARIO.attendus)
        texte = chemin.read_text(encoding="utf-8")
        for attendu in ("Graine : 2026", "hypothèse", "Open-Meteo", "Parametres_Environnementaux",
                        "LOT-2026-T02", "255"):
            self.assertIn(attendu, texte)


if __name__ == "__main__":
    unittest.main()
