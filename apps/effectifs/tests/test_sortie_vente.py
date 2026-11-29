"""Retour 6 : sortie vente depuis les hapas « vente » (service et annulation)."""
from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.effectifs.calculs import lots_presents_dans_hapa
from apps.effectifs.models import BlocageSaisie, MouvementEffectif, SortieStock
from apps.effectifs.services import annuler_sortie, apercu_sortie_vente, enregistrer_sortie_vente
from apps.grossissement.models import LotGrossissement
from apps.grossissement.tests.test_sortie_destination import OutilsLotMixte
from apps.lots.models import Lot

G, V = "GROSSISSEMENT", "VENTE"


class SortieVenteTests(OutilsLotMixte, TestCase):
    def setUp(self):
        super().setUp()
        self.lot = self._lot_en_stock(
            "LOT-VENTE",
            [(self.hapa_stock, 60, G), (self.hapa_vente, 40, V), (self.hapa_vente_2, 30, V)],
        )

    def _vendre(self, lignes, lot=None, **extra):
        return enregistrer_sortie_vente(
            lot=lot or self.lot,
            lignes=[{"hapa": hapa, "quantite": quantite} for hapa, quantite in lignes],
            utilisateur=self.user,
            **extra,
        )

    def _etat(self):
        return MouvementEffectif.objects.count(), SortieStock.objects.count()

    def test_apercu_vente(self):
        self.assertEqual(
            [(ligne["hapa"].pk, ligne["effectif"]) for ligne in apercu_sortie_vente(self.lot, self.today)],
            [(self.hapa_vente.pk, 40), (self.hapa_vente_2.pk, 30)],
        )

    def test_vente_totale_libere_le_hapa(self):
        sortie = self._vendre([(self.hapa_vente, 40)])
        self.assertEqual(
            (sortie.type_sortie, sortie.bassin_destination_id, sortie.effectif_sortant, sortie.effectif_entrant),
            (SortieStock.TypeSortie.VENTE, None, 40, 40),
        )
        self.assertEqual(list(sortie.lignes.values_list("hapa_id", "quantite")), [(self.hapa_vente.pk, 40)])
        mouvements = MouvementEffectif.objects.filter(
            operation_source_content_type=ContentType.objects.get_for_model(SortieStock),
            operation_source_object_id=sortie.pk,
        )
        self.assertEqual(
            list(mouvements.values_list("type_mouvement", "sens", "quantite", "lot_origine_id", "hapa_id")),
            [(MouvementEffectif.TypeMouvement.VENTE, -1, 40, self.lot.pk, self.hapa_vente.pk)],
        )
        self.assertEqual(lots_presents_dans_hapa(self.hapa_vente.pk), {})

    def test_vente_partielle_en_deux_fois(self):
        self._vendre([(self.hapa_vente_2, 10)])
        self._vendre([(self.hapa_vente_2, 20)])
        self.assertEqual(SortieStock.objects.filter(lot=self.lot, statut="VALIDEE").count(), 2)
        self.assertNotIn(self.hapa_vente_2.pk, self._effectif_par_hapa(self.lot))

    def test_quantite_superieure_refusee(self):
        avant = self._etat()
        with self.assertRaises(ValidationError) as erreur:
            self._vendre([(self.hapa_vente, 41)])
        self.assertIn("lignes", erreur.exception.detail)
        self.assertEqual(self._etat(), avant)

    def test_hapa_grossissement_refuse(self):
        with self.assertRaises(ValidationError) as erreur:
            self._vendre([(self.hapa_stock, 10)])
        self.assertIn("n'est pas un hapa vente de ce lot", str(erreur.exception.detail["lignes"]))

    def test_vente_hapa_partage_limitee_au_lot(self):
        autre = self._lot_en_stock("LOT-VENTE-B", [(self.hapa_vente, 25, V)])
        with self.assertRaises(ValidationError):
            self._vendre([(self.hapa_vente, 41)])  # le hapa compte 65, le lot seulement 40
        self._vendre([(self.hapa_vente, 40)])
        self.assertEqual(lots_presents_dans_hapa(self.hapa_vente.pk), {autre.pk: 25})

    def test_vente_apres_sortie_grossissement(self):
        reponse = self._valider(self._donnees_sortie(self.lot, 60))
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.lot.refresh_from_db()
        self.assertEqual(self.lot.stade, Lot.Stade.EN_GROSSISSEMENT)
        gross = LotGrossissement.objects.get(lot_origine=self.lot)
        self._vendre([(self.hapa_vente, 40)])
        gross.refresh_from_db()
        self.assertEqual((gross.statut, gross.effectif_initial), (LotGrossissement.Statut.ACTIF, 60))

    def test_vente_lot_cloture_tout_vente(self):
        lot = self._lot_en_stock("LOT-TOUT-VENTE", [(self._hapa(self.bassin_stock, "STOCK-V3"), 15, V)])
        self.assertEqual(lot.stade, Lot.Stade.CLOTUREE)
        hapa = lot.mise_en_stock.lignes_hapas.get().hapa
        sortie = self._vendre([(hapa, 15)], lot=lot)
        self.assertEqual(sortie.effectif_sortant, 15)

    def test_date_future_ou_avant_mise_en_stock_refusee(self):
        for date_sortie in (timezone.now() + timedelta(days=1), timezone.now() - timedelta(days=3)):
            with self.subTest(date_sortie=date_sortie), self.assertRaises(ValidationError) as erreur:
                self._vendre([(self.hapa_vente, 5)], date_sortie=date_sortie)
            self.assertIn("date_sortie", erreur.exception.detail)

    def test_hapa_bloque_refuse(self):
        BlocageSaisie.objects.create(
            hapa=self.hapa_vente, operation_type="test.blocage", operation_id=1, motif="Test",
        )
        with self.assertRaises(ValidationError) as erreur:
            self._vendre([(self.hapa_vente, 5)])
        self.assertIn("bloqué", str(erreur.exception.detail))

    def test_annuler_vente_retablit_l_effectif(self):
        sortie = self._vendre([(self.hapa_vente, 40)])
        with self.assertRaises(ValidationError):
            annuler_sortie(sortie.pk, " ", self.user)
        sortie = annuler_sortie(sortie.pk, "Erreur de saisie", self.user)
        self.assertEqual(sortie.statut, SortieStock.Statut.ANNULEE)
        self.assertEqual(self._effectif_par_hapa(self.lot)[self.hapa_vente.pk], 40)
        self.assertTrue(MouvementEffectif.objects.filter(
            type_mouvement=MouvementEffectif.TypeMouvement.ANNULATION, hapa=self.hapa_vente,
        ).exists())

    def test_sortie_grossissement_apres_une_vente(self):
        vente = self._vendre([(self.hapa_vente, 10)])
        reponse = self._valider(self._donnees_sortie(self.lot, 60))
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.assertEqual(LotGrossissement.objects.get(lot_origine=self.lot).effectif_initial, 60)
        vente.refresh_from_db()
        self.assertEqual(vente.statut, SortieStock.Statut.VALIDEE)

    def test_annulation_refusee_si_le_hapa_libere_a_ete_reoccupe(self):
        vente = self._vendre([(self.hapa_vente, 40)])
        self._lot_en_stock("LOT-REOCCUPE", [(self.hapa_vente, 20, G)])
        with self.assertRaises(ValidationError) as erreur:
            annuler_sortie(vente.pk, "Erreur de saisie", self.user)
        self.assertIn("detail", erreur.exception.detail)
        vente.refresh_from_db()
        self.assertEqual(vente.statut, SortieStock.Statut.VALIDEE)

    def test_annulation_acceptee_si_le_hapa_accueille_un_autre_lot_vente(self):
        vente = self._vendre([(self.hapa_vente, 40)])
        self._lot_en_stock("LOT-VENTE-SUIVANT", [(self.hapa_vente, 20, V)])
        self.assertEqual(annuler_sortie(vente.pk, "Erreur", self.user).statut, SortieStock.Statut.ANNULEE)

    def test_vente_retroactive_ne_rend_pas_le_lot_negatif(self):
        hier = timezone.now() - timedelta(days=1)
        lot_a = self._lot_en_stock("LOT-A-RETRO", [(self._hapa(self.bassin_stock, "STOCK-P"), 30, V)])
        hapa = lot_a.mise_en_stock.lignes_hapas.get().hapa
        mise = lot_a.mise_en_stock
        mise.date_mise_en_stock = hier - timedelta(days=1)
        mise.save(update_fields=["date_mise_en_stock"])
        MouvementEffectif.objects.filter(lot_origine=lot_a).update(date_evenement=(hier - timedelta(days=1)).date())
        self._lot_en_stock("LOT-B-RETRO", [(hapa, 25, V)])
        self._vendre([(hapa, 20)], lot=lot_a)  # aujourd'hui : A passe à 10
        with self.assertRaises(ValidationError) as erreur:
            self._vendre([(hapa, 30)], lot=lot_a, date_sortie=hier)  # A aurait -20 aujourd'hui
        self.assertIn("lignes", erreur.exception.detail)

    def test_annuler_une_vente_partielle_parmi_deux(self):
        premiere = self._vendre([(self.hapa_vente_2, 10)])
        seconde = self._vendre([(self.hapa_vente_2, 5)])
        annuler_sortie(premiere.pk, "Erreur de saisie", self.user)
        seconde.refresh_from_db()
        self.assertEqual(seconde.statut, SortieStock.Statut.VALIDEE)
        self.assertEqual(self._effectif_par_hapa(self.lot)[self.hapa_vente_2.pk], 25)
