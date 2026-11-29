"""Retour 6 : la sortie vers le grossissement ne prend que les hapas « grossissement »."""
from django.test import TestCase
from django.utils import timezone

from apps.effectifs.calculs import effectifs_lot
from apps.effectifs.models import SortieStock
from apps.grossissement.models import LotGrossissement
from apps.lots.models import Lot
from apps.stocks.services import creer_mise_en_stock

from .test_lot_grossissement import OutilsLotGrossissement


class OutilsLotMixte(OutilsLotGrossissement):
    def setUp(self):
        super().setUp()
        self.hapa_vente = self._hapa(self.bassin_stock, "STOCK-V")
        self.hapa_vente_2 = self._hapa(self.bassin_stock, "STOCK-V2")

    def _lot_en_stock(self, reference, lignes):
        """`lignes` : [(hapa, effectif, destination)] ; le lot n'a pas de traitement."""
        total = sum(effectif for _, effectif, _ in lignes)
        lot = self._creer_lot(reference, quantite_initiale=total)
        creer_mise_en_stock(
            {
                "lot": lot,
                "bassin": self.bassin_stock,
                "justification_ecart": "",
                "date_mise_en_stock": timezone.now(),
                "lignes_hapas": [
                    {"hapa": hapa, "effectif_entrant": effectif, "destination": destination}
                    for hapa, effectif, destination in lignes
                ],
            },
            utilisateur=self.user,
        )
        lot.refresh_from_db()
        return lot

    def _effectif_par_hapa(self, lot):
        return {ligne["id_hapa"]: ligne["effectif"] for ligne in effectifs_lot(lot.pk)}


class SortieGrossissementLotMixteTests(OutilsLotMixte, TestCase):
    def test_lot_mixte_seuls_les_hapas_grossissement_sortent(self):
        lot = self._lot_en_stock(
            "LOT-MIXTE", [(self.hapa_stock, 60, "GROSSISSEMENT"), (self.hapa_vente, 40, "VENTE")],
        )
        reponse = self._valider(self._donnees_sortie(lot, 60))
        self.assertEqual(reponse.status_code, 201, reponse.data)

        sortie = SortieStock.objects.get(pk=reponse.data["id_sortie_stock"])
        self.assertEqual(
            list(sortie.lignes.values_list("hapa_id", "quantite")), [(self.hapa_stock.pk, 60)],
        )
        gross = LotGrossissement.objects.get(sortie_stock=sortie)
        self.assertEqual(gross.effectif_initial, 60)
        self.assertEqual(self._effectif_par_hapa(lot).get(self.hapa_vente.pk), 40)
        lot.refresh_from_db()
        self.assertEqual(lot.stade, Lot.Stade.EN_GROSSISSEMENT)

    def test_lot_tout_vente_refuse_en_sortie_grossissement(self):
        lot = self._lot_en_stock("LOT-TOUT-V", [(self.hapa_vente, 40, "VENTE")])
        lot.stade = Lot.Stade.EN_STOCK  # même forcé en stock, il n'a aucun hapa grossissement
        lot.save(update_fields=["stade"])
        reponse = self._valider(self._donnees_sortie(lot, 40))
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("id_lot", reponse.data)
