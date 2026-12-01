"""Tests de l'import par rejeu chronologique (base de test Django, jamais la base de travail).

    python manage.py test outils.donnees_demo.tests_django
"""
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from outils.donnees_demo.exporter import MODELE, ecrire
from outils.donnees_demo.importer import ErreurImport, horloge, importer, planifier
from outils.donnees_demo.scenario_config import FIN_DONNEES, FUSEAU, LOTS
from outils.donnees_demo.simulation.scenario import construire_scenario

H2 = LOTS["H2"]
TABLES_H2 = construire_scenario(lots={"H2": H2}).tables


class PlanificationTests(SimpleTestCase):
    def test_horloge(self):
        with horloge(datetime(2026, 5, 19, 10, tzinfo=FUSEAU)):
            self.assertEqual(timezone.localdate(), date(2026, 5, 19))
            self.assertEqual(timezone.localtime().hour, 10)
        self.assertNotEqual(timezone.localdate(), date(2026, 5, 19))

    def test_ordre_meme_jour(self):
        saisies = planifier(TABLES_H2)
        pesees = [s for s in saisies if s.feuille == "Pesees"]
        self.assertTrue(pesees)
        for pesee in pesees:
            jour = pesee.instant.date()
            avant = [s for s in saisies[:saisies.index(pesee)] if s.instant.date() == jour]
            apres = [s for s in saisies[saisies.index(pesee) + 1:] if s.instant.date() == jour]
            for s in apres:
                with self.subTest(jour=jour, feuille=s.feuille):
                    self.assertNotIn(s.feuille, ("Distributions_Provende", "Mortalites_Pertes"))
            # La mesure de l'aube précède la pesée ; celle de 15:00 vient après, normalement.
            self.assertTrue(any(s.feuille == "Parametres_Environnementaux" and s.instant.hour == 6
                                for s in avant))

    def test_ordre_chronologique(self):
        saisies = planifier(TABLES_H2)
        self.assertEqual(saisies, sorted(saisies, key=lambda s: (s.instant, s.rang)))


@mock.patch.dict(os.environ, {"DEMO_MOT_DE_PASSE": "Demo-Soutenance-2026!"})
class ImportTests(TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.fichier = Path(self.dossier.name) / "h2.xlsx"

    def tearDown(self):
        self.dossier.cleanup()

    def test_refuse_base_non_vide(self):
        from apps.bassins.models import Bassin
        from apps.lots.models import Lot

        Bassin.objects.create(reference="EXISTANT", categorie="STOCKS", capacity=10, statut="ACTIF")
        ecrire(TABLES_H2, MODELE, self.fichier)
        with self.assertRaises(ErreurImport):
            importer(self.fichier, mot_de_passe="x")
        self.assertEqual(Bassin.objects.count(), 1)
        self.assertEqual(Lot.objects.count(), 0)

    def test_import_mini(self):
        from apps.grossissement.models import LotGrossissement
        from apps.lots.models import Lot
        from apps.traitement.models import Traitement

        ecrire(TABLES_H2, MODELE, self.fichier)
        recapitulatif = importer(self.fichier, mot_de_passe="Demo-Soutenance-2026!")
        lot = LotGrossissement.objects.get(code=H2.reference_gro)
        self.assertEqual(lot.statut, LotGrossissement.Statut.CLOTURE)
        self.assertEqual(lot.date_cloture, H2.jalons.cloture)
        self.assertIsNotNone(lot.evacue_le)
        self.assertEqual(timezone.localtime(lot.evacue_le).date(), H2.jalons.evacuation)
        self.assertEqual(Lot.objects.get(reference=H2.reference_lot).stade, "CLOTUREE")
        self.assertEqual(Traitement.objects.get(lot__reference=H2.reference_lot).date_cloture,
                         H2.jalons.cloture_traitement)
        self.assertGreater(recapitulatif["saisies"], 900)

    def test_refus_explicite(self):
        import copy

        tables = copy.deepcopy(TABLES_H2)
        # Incohérence que seul le registre de l'application voit : plus de morts que de vivants
        # en grossissement (le contrôle du fichier ne suit pas l'effectif jour par jour).
        premiere = next(e for e in tables["Mortalites_Pertes"] if e["reference_hapa"] is None)
        premiere["quantite"] = 999999
        ecrire(tables, MODELE, self.fichier)
        with self.assertRaises(ErreurImport) as contexte:
            importer(self.fichier, mot_de_passe="Demo-Soutenance-2026!")
        message = str(contexte.exception)
        self.assertIn("Mortalites_Pertes", message)
        self.assertIn("400", message)


@mock.patch.dict(os.environ, {"DEMO_MOT_DE_PASSE": "Demo-Soutenance-2026!"})
class EssaiTests(TestCase):
    def test_essai_laisse_base_vide(self):
        from apps.bassins.models import Bassin
        from apps.grossissement.models import LotGrossissement

        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "h2.xlsx"
            ecrire(TABLES_H2, MODELE, fichier)
            recapitulatif = importer(fichier, mot_de_passe="Demo-Soutenance-2026!", essai=True)
        self.assertTrue(recapitulatif["essai"])
        self.assertGreater(recapitulatif["saisies"], 900)
        self.assertEqual(Bassin.objects.count(), 0)
        self.assertEqual(LotGrossissement.objects.count(), 0)


class VerificationTests(SimpleTestCase):
    def test_verifier_signale_date(self):
        from outils.donnees_demo.verifier import verifier

        with horloge(FIN_DONNEES + timedelta(days=1)):  # un autre jour que le tournage
            lignes = verifier()
        self.assertTrue(lignes[0].startswith("ÉCHEC date"), lignes[0])
