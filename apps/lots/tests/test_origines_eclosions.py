from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bassins.models import Bassin
from apps.core.models import Role
from apps.core.roles import DIRECTEUR
from apps.ecloserie.models import Eclosion
from apps.reproduction.models import Ponte, Reproduction


URL_LOTS = "/api/v1/lots/"
URL_ECLOSIONS = "/api/v1/ecloserie/"


class OriginesEclosionsLotTests(TestCase):
    def setUp(self):
        role, _ = Role.objects.get_or_create(libelle=DIRECTEUR)
        utilisateur = get_user_model().objects.create_user(
            username="directeur-origines",
            password="test-password",
            role=role,
            statut="ACTIF",
        )
        self.client = APIClient()
        self.client.force_authenticate(utilisateur)
        self.compteur_eclosions = 0

    def _creer_eclosion(self, *, quantite, espece="CARPE"):
        self.compteur_eclosions += 1
        suffixe = str(self.compteur_eclosions)
        bassin = Bassin.objects.create(
            reference=f"REP-ORIGINE-{suffixe}",
            categorie=Bassin.Categorie.REPRODUCTION,
            capacity=10000,
            statut=Bassin.Statut.ACTIF,
        )
        reproduction = Reproduction.objects.create(
            reference=f"REPRO-ORIGINE-{suffixe}",
            bassin=bassin,
            espece=espece,
            date_ajout=timezone.localdate(),
            quantite_male=5,
            quantite_femelle=5,
        )
        ponte = Ponte.objects.create(
            reference=f"PONTE-ORIGINE-{suffixe}",
            reproduction=reproduction,
            date_ponte=timezone.localdate(),
            quantite_oeuf_obtenu=quantite,
        )
        return Eclosion.objects.create(
            reference=f"ECLOSION-ORIGINE-{suffixe}",
            ponte=ponte,
            date_eclosion=timezone.localdate(),
            quantite_alevins_obtenu=quantite,
        )

    def _creer_lot(self, reference, contributions):
        return self.client.post(
            URL_LOTS,
            {
                "reference": reference,
                "eclosions": contributions,
                "date_creation": timezone.now().isoformat(),
                "parcours_production": "SANS_TRAITEMENT",
            },
            format="json",
        )

    def test_creation_agrege_plusieurs_eclosions_de_meme_espece(self):
        premiere = self._creer_eclosion(quantite=100)
        seconde = self._creer_eclosion(quantite=80)

        response = self._creer_lot(
            "LOT-ORIGINES",
            [
                {"id_eclosion": premiere.pk, "quantite_alevins": 30},
                {"id_eclosion": seconde.pk, "quantite_alevins": 45},
            ],
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["quantite_initiale"], 75)
        self.assertEqual(response.data["espece"], "CARPE")
        self.assertIsNone(response.data["id_eclosion"])
        self.assertEqual(
            {
                origine["id_eclosion"]: origine["quantite_alevins"]
                for origine in response.data["eclosions"]
            },
            {premiere.pk: 30, seconde.pk: 45},
        )

    def test_creation_historique_attribue_le_disponible_de_l_eclosion(self):
        eclosion = self._creer_eclosion(quantite=90)

        response = self.client.post(
            URL_LOTS,
            {
                "reference": "LOT-API-HISTORIQUE",
                "id_eclosion": eclosion.pk,
                "date_creation": timezone.now().isoformat(),
                "parcours_production": "SANS_TRAITEMENT",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["quantite_initiale"], 90)
        self.assertEqual(response.data["id_eclosion"], eclosion.pk)
        self.assertEqual(
            response.data["reference_eclosion"],
            eclosion.reference,
        )

    def test_une_eclosion_peut_etre_repartie_sans_surallouer(self):
        eclosion = self._creer_eclosion(quantite=100)

        premiere = self._creer_lot(
            "LOT-PARTAGE-1",
            [{"id_eclosion": eclosion.pk, "quantite_alevins": 70}],
        )
        self.assertEqual(premiere.status_code, 201, premiere.data)

        disponible = self.client.get(f"{URL_ECLOSIONS}{eclosion.pk}/")
        self.assertEqual(disponible.status_code, 200, disponible.data)
        self.assertEqual(disponible.data["quantite_alevins_disponible"], 30)

        refuse = self._creer_lot(
            "LOT-PARTAGE-REFUSE",
            [{"id_eclosion": eclosion.pk, "quantite_alevins": 31}],
        )
        self.assertEqual(refuse.status_code, 400, refuse.data)

        seconde = self._creer_lot(
            "LOT-PARTAGE-2",
            [{"id_eclosion": eclosion.pk, "quantite_alevins": 30}],
        )
        self.assertEqual(seconde.status_code, 201, seconde.data)
        self.assertEqual(seconde.data["quantite_initiale"], 30)

        disponible = self.client.get(f"{URL_ECLOSIONS}{eclosion.pk}/")
        self.assertEqual(disponible.data["quantite_alevins_disponible"], 0)

    def test_un_lot_ne_peut_pas_melanger_les_especes(self):
        carpe = self._creer_eclosion(quantite=50, espece="CARPE")
        tilapia = self._creer_eclosion(quantite=60, espece="TILAPIA")

        response = self._creer_lot(
            "LOT-ESPECES-MIXTES",
            [
                {"id_eclosion": carpe.pk, "quantite_alevins": 20},
                {"id_eclosion": tilapia.pk, "quantite_alevins": 20},
            ],
        )

        self.assertEqual(response.status_code, 400, response.data)

    def test_quantite_eclosion_ne_peut_pas_passer_sous_les_alevins_attribues(self):
        eclosion = self._creer_eclosion(quantite=100)
        lot = self._creer_lot(
            "LOT-QUANTITE-SOURCE",
            [{"id_eclosion": eclosion.pk, "quantite_alevins": 60}],
        )
        self.assertEqual(lot.status_code, 201, lot.data)

        response = self.client.patch(
            f"{URL_ECLOSIONS}{eclosion.pk}/",
            {"quantite_alevins_obtenu": 50},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)

    def test_ponte_source_d_une_eclosion_attribuee_est_protegee(self):
        eclosion = self._creer_eclosion(quantite=100)
        autre = self._creer_eclosion(quantite=50)
        lot = self._creer_lot(
            "LOT-PONTE-PROTEGEE",
            [{"id_eclosion": eclosion.pk, "quantite_alevins": 60}],
        )
        self.assertEqual(lot.status_code, 201, lot.data)

        response = self.client.patch(
            f"{URL_ECLOSIONS}{eclosion.pk}/",
            {"reference_ponte": autre.ponte.reference},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
