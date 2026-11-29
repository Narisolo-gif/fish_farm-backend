"""Retour 6 : API de la sortie vente (routes, droits, filtre, annulation, exemple de contrat).

L'exemple `docs/contrats/sortie_vente.exemple.json` est produit par ce test :
    GENERER_EXEMPLES=1 python manage.py test apps.effectifs.tests.test_sortie_vente_api
"""
import json
import os
import secrets

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.roles import ADMINISTRATEUR, DIRECTEUR, EMPLOYE, GESTIONNAIRE, SERVICE_IA
from apps.grossissement.tests.test_sortie_destination import OutilsLotMixte
from apps.grossissement.tests.test_suivi import DOSSIER_EXEMPLES, _structure

User = get_user_model()
URL = "/api/v1/effectifs/sorties-stock/"


class SortieVenteApiTests(OutilsLotMixte, TestCase):
    def setUp(self):
        super().setUp()
        self.lot = self._lot_en_stock(
            "LOT-API-VENTE",
            [(self.hapa_stock, 60, "GROSSISSEMENT"), (self.hapa_vente, 40, "VENTE")],
        )

    def _client(self, libelle):
        compte = User.objects.create_user(
            username=f"vente-{secrets.token_hex(4)}", password=secrets.token_urlsafe(16),
            role=Role.objects.get_or_create(libelle=libelle)[0], statut="ACTIF",
        )
        client = APIClient()
        client.force_authenticate(compte)
        return client

    def _vendre(self, quantite=10, client=None):
        return (client or self.client).post(f"{URL}vente/", {
            "id_lot": self.lot.pk,
            "lignes": [{"id_hapa": self.hapa_vente.pk, "quantite": quantite}],
            "observation": "Vente au marché",
        }, format="json")

    def test_post_vente_201(self):
        reponse = self._vendre(10)
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.assertEqual(reponse.data["type_sortie"], "VENTE")
        self.assertIsNone(reponse.data["id_bassin_destination"])
        self.assertIsNone(reponse.data["reference_bassin_destination"])
        self.assertEqual(reponse.data["effectif_sortant"], 10)
        self.assertEqual(
            [(ligne["id_hapa"], ligne["quantite"]) for ligne in reponse.data["lignes"]],
            [(self.hapa_vente.pk, 10)],
        )

    def test_corps_invalide_400(self):
        for corps in (
            {"id_lot": self.lot.pk, "lignes": []},
            {"id_lot": self.lot.pk, "lignes": [{"id_hapa": self.hapa_vente.pk, "quantite": 0}]},
            {"id_lot": self.lot.pk, "lignes": [
                {"id_hapa": self.hapa_vente.pk, "quantite": 1}, {"id_hapa": self.hapa_vente.pk, "quantite": 1},
            ]},
        ):
            with self.subTest(corps=corps):
                self.assertEqual(self.client.post(f"{URL}vente/", corps, format="json").status_code, 400)

    def test_apercu_vente(self):
        reponse = self.client.get(f"{URL}apercu-vente/", {"id_lot": self.lot.pk})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.data, {
            "id_lot": self.lot.pk,
            "lignes": [{"id_hapa": self.hapa_vente.pk, "nom_hapa": "STOCK-V", "effectif": 40}],
        })
        self.assertEqual(self.client.get(f"{URL}apercu-vente/").status_code, 400)

    def test_filtre_type_sortie(self):
        self._vendre(5)
        sortie_g = self._valider(self._donnees_sortie(self.lot, 60))
        self.assertEqual(sortie_g.status_code, 201, sortie_g.data)
        ventes = self.client.get(URL, {"type_sortie": "VENTE"}).data
        lignes = ventes["results"] if isinstance(ventes, dict) else ventes
        self.assertEqual({sortie["type_sortie"] for sortie in lignes}, {"VENTE"})
        self.assertEqual(self.client.get(URL, {"type_sortie": "AUTRE"}).status_code, 400)

    def test_droits(self):
        for libelle in (ADMINISTRATEUR, DIRECTEUR):
            with self.subTest(role=libelle):
                self.assertEqual(self._vendre(1, client=self._client(libelle)).status_code, 201)
        for libelle in (GESTIONNAIRE, EMPLOYE, SERVICE_IA):
            with self.subTest(role=libelle):
                client = self._client(libelle)
                self.assertEqual(self._vendre(1, client=client).status_code, 403)
                self.assertEqual(
                    client.get(f"{URL}apercu-vente/", {"id_lot": self.lot.pk}).status_code, 403,
                )
        self.assertEqual(self._vendre(1, client=APIClient()).status_code, 401)

    def test_annulation_par_la_route_existante(self):
        sortie_id = self._vendre(10).data["id"]
        reponse = self.client.post(f"{URL}{sortie_id}/annuler/", {"motif": "Erreur"}, format="json")
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.data["statut"], "ANNULEE")
        self.assertEqual(self._effectif_par_hapa(self.lot)[self.hapa_vente.pk], 40)

    def test_exemple_du_contrat_a_jour(self):
        apercu = self.client.get(f"{URL}apercu-vente/", {"id_lot": self.lot.pk}).json()
        succes = self._vendre(10).json()
        trop = self._vendre(1000).json()
        exemple = {
            "apercu": {"methode": "GET", "url": "/api/v1/effectifs/sorties-stock/apercu-vente/?id_lot={id}",
                       "reponse_200": apercu},
            "vente": {
                "methode": "POST", "url": "/api/v1/effectifs/sorties-stock/vente/",
                "corps": {"id_lot": "{id}", "date_sortie": "AAAA-MM-JJTHH:MM (facultative)",
                          "lignes": [{"id_hapa": "{id}", "quantite": 10}], "observation": "facultative"},
                "reponse_201": succes,
                "reponse_400": trop,
            },
        }
        chemin = DOSSIER_EXEMPLES / "sortie_vente.exemple.json"
        if os.environ.get("GENERER_EXEMPLES") == "1":
            chemin.write_text(json.dumps(exemple, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return
        self.assertTrue(chemin.exists(), f"Exemple absent : {chemin}")
        self.assertEqual(_structure(json.loads(chemin.read_text(encoding="utf-8"))), _structure(exemple))
