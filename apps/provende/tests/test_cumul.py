"""Retour 4 : total cumulé de provende depuis l'ouverture du stade du lot présent."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.bassins.models import Bassin
from apps.grossissement.tests.test_lot_grossissement import OutilsLotGrossissement
from apps.lots.models import Lot
from apps.provende.models import Provende, TypeProvende
from apps.provende.services import annuler_distribution, cumul_par_cible, enregistrer_periode
from apps.traitement.services import creer_traitement

URL = "/api/v1/provende/consommations-provende/cumul/"


class CumulTests(OutilsLotGrossissement, TestCase):
    def setUp(self):
        super().setUp()
        ancien = self.today - timedelta(days=60)
        self.croissance = Provende.objects.create(
            type_provende=TypeProvende.objects.get_or_create(type=TypeProvende.Type.CROISSANCE)[0],
            reference="CUM-CROIS", date_creation=ancien,
        )
        self.traitement = Provende.objects.create(
            type_provende=TypeProvende.objects.get_or_create(type=TypeProvende.Type.TRAITEMENT)[0],
            reference="CUM-TRAIT", date_creation=ancien,
        )

    def _jour(self, decalage):
        return self.today - timedelta(days=decalage)

    def _saisir(self, bassin, hapa, debut, fin, kg, provende=None):
        return enregistrer_periode(
            bassin=bassin, provende=provende or self.croissance,
            date_debut=self._jour(debut), date_fin=self._jour(fin),
            lignes=[{"hapa": hapa, "quantite_kg": Decimal(kg)}], utilisateur=self.user,
        )

    def _cible(self, resultat, hapa=None):
        return next(c for c in resultat["cibles"] if c["id_hapa"] == (hapa.pk if hapa else None))

    def test_cumul_traitement(self):
        lot = self._creer_lot("CUM-T", parcours=Lot.ParcoursProduction.TRAITEMENT_REQUIS)
        bassin = self._bassin("CUM-TRT", Bassin.Categorie.TRAITEMENT)
        hapa = self._hapa(bassin, "CUM-TRT-A")
        creer_traitement({
            "lot": lot, "bassin": bassin, "used_provende": self.traitement, "effectif_initial": 20,
            "date_ouverture": self._jour(6), "hapas": [{"id_hapa": hapa.pk, "effectif_initial": 20}],
        }, utilisateur=self.user)
        self._saisir(bassin, hapa, 6, 3, "0.400", provende=self.traitement)
        self._saisir(bassin, hapa, 2, 1, "0.200", provende=self.traitement)
        cible = self._cible(cumul_par_cible(bassin), hapa)
        self.assertEqual(cible["lot"], {"id": lot.pk, "reference": "CUM-T", "stade": "EN_TRAITEMENT"})
        self.assertEqual(cible["date_ouverture_stade"], self._jour(6))
        self.assertEqual(cible["total_kg"], Decimal("0.600"))
        self.assertEqual(cible["derniere_saisie"], self._jour(1))
        self.assertFalse(cible["partage"])

    def test_cumul_stock_exclut_le_lot_precedent(self):
        self._sortie_validee("CUM-L1", 10, il_y_a_jours=15)   # en stock du J-16 au J-15
        self._saisir(self.bassin_stock, self.hapa_stock, 16, 16, "1.000")
        lot_2, _ = self._mettre_en_stock("CUM-L2", 10, il_y_a_jours=5)
        self._saisir(self.bassin_stock, self.hapa_stock, 4, 1, "4.000")
        cible = self._cible(cumul_par_cible(self.bassin_stock), self.hapa_stock)
        self.assertEqual(cible["lot"]["id"], lot_2.pk)
        self.assertEqual(cible["date_ouverture_stade"], self._jour(5))
        self.assertEqual(cible["total_kg"], Decimal("4.000"))

    def test_cumul_grossissement_partage_et_annulee_exclue(self):
        self._sortie_validee("CUM-G1", 10, il_y_a_jours=15)
        self._saisir(self.bassin_destination, None, 14, 8, "7.000")
        annulee = self._saisir(self.bassin_destination, None, 7, 7, "5.000")[0]
        annuler_distribution(annulee.pk, "Erreur", self.user)
        seul = self._cible(cumul_par_cible(self.bassin_destination))
        self.assertEqual(seul["lot"]["stade"], "EN_GROSSISSEMENT")
        self.assertEqual(seul["date_ouverture_stade"], self._jour(15))
        self.assertEqual(seul["total_kg"], Decimal("7.000"))

        hapa_t = self._hapa(self.bassin_stock, "STOCK-T")
        lot_t, _ = self._mettre_en_stock("CUM-TIL", 10, espece=Lot.Espece.TILAPIA, hapa=hapa_t, il_y_a_jours=9)
        self.assertEqual(self._valider(self._donnees_sortie(lot_t, 10, il_y_a_jours=8)).status_code, 201)
        resultat = cumul_par_cible(self.bassin_destination)
        partage = self._cible(resultat)
        self.assertTrue(partage["partage"])
        self.assertIsNone(partage["lot"])
        self.assertEqual(partage["date_ouverture_stade"], self._jour(15))
        self.assertEqual(resultat["total_kg"], Decimal("7.000"))

    def test_droits_cumul(self):
        self.assertEqual(self.client.get(URL, {"id_bassin": self.bassin_stock.pk}).status_code, 200)
        self.assertEqual(self.client.get(URL).status_code, 400)
        self.assertEqual(APIClient().get(URL, {"id_bassin": self.bassin_stock.pk}).status_code, 401)
