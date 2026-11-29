"""Retour 6 : destination par hapa à la mise en stock, et sortie vente (modèle).

Spec : docs/superpowers/specs/2026-11-29-retour-6-destination-par-hapa-design.md
"""
import importlib

from django.apps import apps as django_apps
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.roles import ADMINISTRATEUR
from apps.effectifs.models import SortieStock
from apps.lots.models import Lot
from apps.stocks.models import MiseEnStock, MiseEnStockHapa
from apps.stocks.serializers import MiseEnStockSerializer
from apps.stocks.services import creer_mise_en_stock, finalite_depuis_destinations

from .test_hapas import OutilsMiseEnStock

G = MiseEnStockHapa.Destination.GROSSISSEMENT
V = MiseEnStockHapa.Destination.VENTE


class OutilsDestination(OutilsMiseEnStock):
    def _mise(self, lot, lignes, *, finalite=None):
        """`lignes` : [(hapa, effectif, destination ou None)]."""
        data = {
            "lot": lot,
            "bassin": self.stock,
            "justification_ecart": "",
            "lignes_hapas": [
                {"hapa": hapa, "effectif_entrant": effectif, **({"destination": dest} if dest else {})}
                for hapa, effectif, dest in lignes
            ],
        }
        if finalite:
            data["finalite"] = finalite
        return creer_mise_en_stock(data, self.user)


migration_destination = importlib.import_module("apps.stocks.migrations.0008_destination_par_hapa")


class MigrationDestinationTests(OutilsMiseEnStock, TestCase):
    def test_copier_destinations_reprend_la_finalite(self):
        mise_vente = MiseEnStock.objects.create(
            lot=self._lot(quantite=10), bassin=self.stock,
            finalite=MiseEnStock.Finalite.VENTE, effectif_entrant=10, utilisateur=self.user,
        )
        lignes_vente = [
            MiseEnStockHapa.objects.create(mise_en_stock=mise_vente, hapa=hapa, effectif_entrant=5)
            for hapa in (self.stock_hapa1, self.stock_hapa2)
        ]
        mise_ancienne = MiseEnStock.objects.create(
            lot=self._lot(quantite=10), bassin=self.stock,
            finalite=None, effectif_entrant=10, utilisateur=self.user,
        )
        ligne_ancienne = MiseEnStockHapa.objects.create(
            mise_en_stock=mise_ancienne, hapa=self.stock_hapa1, effectif_entrant=10,
        )
        MiseEnStockHapa.objects.update(destination=None)

        migration_destination.copier_destinations(django_apps, None)

        for ligne in lignes_vente:
            ligne.refresh_from_db()
            self.assertEqual(ligne.destination, MiseEnStockHapa.Destination.VENTE)
        ligne_ancienne.refresh_from_db()
        self.assertIsNone(ligne_ancienne.destination)


class ContraintesSortieVenteTests(OutilsMiseEnStock, TestCase):
    def _sortie(self, lot, type_sortie, bassin_destination):
        return SortieStock.objects.create(
            type_sortie=type_sortie, lot=lot, bassin_destination=bassin_destination,
            espece=lot.espece, effectif_sortant=5, effectif_entrant=5, utilisateur=self.user,
        )

    def test_sortie_vente_sans_bassin_destination_acceptee(self):
        sortie = self._sortie(self._lot(), SortieStock.TypeSortie.VENTE, None)
        self.assertIsNone(sortie.bassin_destination)

    def test_sortie_grossissement_sans_bassin_refusee(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._sortie(self._lot(), SortieStock.TypeSortie.GROSSISSEMENT, None)

    def test_sortie_vente_avec_bassin_refusee(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._sortie(self._lot(), SortieStock.TypeSortie.VENTE, self.stock)

    def test_plusieurs_ventes_validees_pour_un_lot(self):
        lot = self._lot()
        self._sortie(lot, SortieStock.TypeSortie.VENTE, None)
        self._sortie(lot, SortieStock.TypeSortie.VENTE, None)
        self.assertEqual(SortieStock.objects.filter(lot=lot).count(), 2)

        autre = self._lot()
        self._sortie(autre, SortieStock.TypeSortie.GROSSISSEMENT, self.stock)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._sortie(autre, SortieStock.TypeSortie.GROSSISSEMENT, self.stock)


class MiseEnStockDestinationTests(OutilsDestination, TestCase):
    def test_finalite_depuis_destinations(self):
        self.assertEqual(finalite_depuis_destinations([G, G]), MiseEnStock.Finalite.GROSSISSEMENT)
        self.assertEqual(finalite_depuis_destinations([V]), MiseEnStock.Finalite.VENTE)
        self.assertEqual(finalite_depuis_destinations([V, G]), MiseEnStock.Finalite.MIXTE)

    def test_mise_en_stock_mixte(self):
        lot = self._lot(quantite=10)
        mise = self._mise(lot, [(self.stock_hapa1, 6, G), (self.stock_hapa2, 4, V)])
        self.assertEqual(mise.finalite, MiseEnStock.Finalite.MIXTE)
        self.assertEqual(
            dict(mise.lignes_hapas.values_list("hapa_id", "destination")),
            {self.stock_hapa1.pk: G, self.stock_hapa2.pk: V},
        )
        lot.refresh_from_db()
        self.assertEqual(lot.stade, Lot.Stade.EN_STOCK)

    def test_lot_tout_vente_cloture_des_la_mise_en_stock(self):
        lot = self._lot(quantite=10)
        mise = self._mise(lot, [(self.stock_hapa1, 6, V), (self.stock_hapa2, 4, V)])
        self.assertEqual(mise.finalite, MiseEnStock.Finalite.VENTE)
        lot.refresh_from_db()
        self.assertEqual(lot.stade, Lot.Stade.CLOTUREE)

    def test_compatibilite_finalite_seule(self):
        lot = self._lot(quantite=10)
        mise = self._mise(
            lot, [(self.stock_hapa1, 6, None), (self.stock_hapa2, 4, None)],
            finalite=MiseEnStock.Finalite.VENTE,
        )
        self.assertEqual(set(mise.lignes_hapas.values_list("destination", flat=True)), {V})
        self.assertEqual(mise.finalite, MiseEnStock.Finalite.VENTE)

    def test_finalite_incoherente_refusee(self):
        with self.assertRaises(ValidationError) as erreur:
            self._mise(
                self._lot(quantite=10),
                [(self.stock_hapa1, 6, G), (self.stock_hapa2, 4, V)],
                finalite=MiseEnStock.Finalite.GROSSISSEMENT,
            )
        self.assertIn("finalite", erreur.exception.detail)

    def test_destination_ou_finalite_obligatoire(self):
        with self.assertRaises(ValidationError) as erreur:
            self._mise(self._lot(quantite=10), [(self.stock_hapa1, 10, None)])
        self.assertIn("hapas", erreur.exception.detail)
        # Le serializer accepte une création sans finalité si chaque hapa a sa destination.
        lot = self._lot(quantite=10)
        serializer = MiseEnStockSerializer(data={
            "id_lot": lot.pk, "id_bassin": self.stock.pk,
            "hapas": [{"id_hapa": self.stock_hapa1.pk, "effectif_entrant": 10, "destination": V}],
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        sans_rien = MiseEnStockSerializer(data={
            "id_lot": lot.pk, "id_bassin": self.stock.pk,
            "hapas": [{"id_hapa": self.stock_hapa1.pk, "effectif_entrant": 10}],
        })
        self.assertFalse(sans_rien.is_valid())
        self.assertIn("finalite", sans_rien.errors)

    def test_melange_juge_par_hapa(self):
        self._mise(self._lot(quantite=10), [(self.stock_hapa1, 6, G), (self.stock_hapa2, 4, V)])
        # Un autre lot « vente » peut rejoindre le hapa vente.
        self._mise(self._lot(quantite=5), [(self.stock_hapa2, 5, V)])
        # Pas de vente dans le hapa grossissement du lot mixte.
        with self.assertRaises(ValidationError) as vente_dans_g:
            self._mise(self._lot(quantite=5), [(self.stock_hapa1, 5, V)])
        self.assertIn("finalité Grossissement", str(vente_dans_g.exception.detail))
        # Pas de grossissement dans un hapa vente occupé.
        with self.assertRaises(ValidationError) as g_dans_vente:
            self._mise(self._lot(quantite=5), [(self.stock_hapa2, 5, G)])
        self.assertIn("finalité Vente", str(g_dans_vente.exception.detail))

    def test_api_renvoie_destination(self):
        client = APIClient()
        admin = self.user
        admin.role = Role.objects.get_or_create(libelle=ADMINISTRATEUR)[0]
        admin.statut = "ACTIF"
        admin.save()
        client.force_authenticate(admin)
        lot = self._lot(quantite=10)
        reponse = client.post("/api/v1/stocks/", {
            "id_lot": lot.pk, "id_bassin": self.stock.pk, "justification_ecart": "",
            "hapas": [
                {"id_hapa": self.stock_hapa1.pk, "effectif_entrant": 6, "destination": G},
                {"id_hapa": self.stock_hapa2.pk, "effectif_entrant": 4, "destination": V},
            ],
        }, format="json")
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.assertEqual(reponse.data["finalite"], "MIXTE")
        self.assertEqual(
            {ligne["id_hapa"]: ligne["destination"] for ligne in reponse.data["hapas"]},
            {self.stock_hapa1.pk: "GROSSISSEMENT", self.stock_hapa2.pk: "VENTE"},
        )
