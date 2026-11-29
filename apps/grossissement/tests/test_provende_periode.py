"""Retour 4 : provende par période dans un bassin de grossissement (règles, ICA, contexte IA)."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.grossissement.contexte_ia import contexte_ia_lot
from apps.grossissement.models import LotGrossissement, Pesee
from apps.provende.models import Provende, TypeProvende
from apps.provende.services import enregistrer_periode

from .test_lot_grossissement import OutilsLotGrossissement


class OutilsProvendePeriode(OutilsLotGrossissement):
    def setUp(self):
        super().setUp()
        type_croissance, _ = TypeProvende.objects.get_or_create(type=TypeProvende.Type.CROISSANCE)
        self.provende = Provende.objects.create(
            type_provende=type_croissance, reference="PER-GROSS",
            date_creation=self.today - timedelta(days=60),
        )

    def _jour(self, decalage):
        return self.today - timedelta(days=decalage)

    def _periode(self, debut, fin, kg="7.000"):
        return enregistrer_periode(
            bassin=self.bassin_destination, provende=self.provende,
            date_debut=self._jour(debut), date_fin=self._jour(fin),
            lignes=[{"hapa": None, "quantite_kg": Decimal(kg)}], utilisateur=self.user,
        )


class ProvendePeriodeGrossissementTests(OutilsProvendePeriode, TestCase):
    def test_grossissement_periode_lot_cloture_ou_avant_mise_en_place(self):
        _, _, sortie_id, _ = self._sortie_validee("LOT-PER-G", 10, il_y_a_jours=10)
        gross = LotGrossissement.objects.get(sortie_stock_id=sortie_id)
        with self.assertRaises(ValidationError) as avant:
            self._periode(12, 2)
        self.assertIn("id_bassin", avant.exception.detail)
        self.assertEqual(len(self._periode(9, 4)), 1)

        self._cloturer(gross)
        with self.assertRaises(ValidationError) as cloture:
            self._periode(3, 2)
        self.assertIn("date_distribution", cloture.exception.detail)
        self.assertIn("clôturé", str(cloture.exception.detail))

    def test_ica_periode_egale_saisie_quotidienne(self):
        """7 kg du J-6 au J0, pesée au J-3 : la période compte 4 jours, soit 4 kg (1 kg par jour)."""
        _, _, sortie_id, _ = self._sortie_validee("LOT-PER-ICA", 10, il_y_a_jours=10)
        gross = LotGrossissement.objects.get(sortie_stock_id=sortie_id)
        self._periode(6, 0, kg="7.000")
        pesee = self._peser_au_seuil(gross, jour=self._jour(3))
        indicateur = Pesee.objects.get(pk=pesee.pk).indicateur
        self.assertEqual(indicateur.provende_periode_kg, Decimal("4.000"))

    def test_contexte_ia_cles_inchangees_valeurs_reparties(self):
        _, _, sortie_id, _ = self._sortie_validee("LOT-PER-IA", 10, il_y_a_jours=10)
        gross = LotGrossissement.objects.get(sortie_stock_id=sortie_id)
        self._periode(9, 7, kg="3.000")  # entièrement avant la fenêtre (J-6 à J0)
        self._periode(6, 0, kg="7.000")
        alimentation = contexte_ia_lot(gross, self.today)["contexte_elevage"]["alimentation"]
        self.assertEqual(set(alimentation), {
            "date_debut", "date_fin", "perimetre", "bassin_mixte", "nombre_distributions",
            "types_provende", "quantite_totale_kg", "jours_nourris", "moyenne_kg_par_jour_nourri",
        })
        self.assertEqual(alimentation["nombre_distributions"], 1)
        self.assertEqual(alimentation["jours_nourris"], 7)
        self.assertEqual(Decimal(alimentation["quantite_totale_kg"]), Decimal("7"))
        self.assertEqual(Decimal(alimentation["moyenne_kg_par_jour_nourri"]), Decimal("1"))
