"""Route POST lots-grossissement/{id}/expliquer-alerte/ : droits, traduction des erreurs, débit.

Le service IA est simulé (`test_service_ia.service_simule`) : aucun appel réseau, aucun LLM.

L'exemple `docs/contrats/expliquer_alerte.exemple.json` est produit par ce test :
    GENERER_EXEMPLES=1 python manage.py test apps.grossissement.tests.test_expliquer_alerte
"""
import json
import os
import secrets

import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.roles import ADMINISTRATEUR, DIRECTEUR, EMPLOYE, GESTIONNAIRE, SERVICE_IA
from apps.grossissement.models import LotGrossissement

from .test_lot_grossissement import URL_LOTS, OutilsLotGrossissement
from .test_service_ia import ANALYSE, _erreur, _reponse_ok, service_simule
from .test_suivi import DOSSIER_EXEMPLES, _structure


User = get_user_model()

SECRET = secrets.token_urlsafe(32)
INDISPONIBLE = "L'analyse IA n'est pas disponible pour le moment. Réessayez plus tard."


@override_settings(AI_SERVICE_URL="http://ai-service:8001", AI_SERVICE_TOKEN=SECRET)
class ExpliquerAlerteTests(OutilsLotGrossissement, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # compteurs de débit
        _, _, sortie_id, _ = self._sortie_validee("LOT-EXPL", 100, il_y_a_jours=10)
        self.gross = LotGrossissement.objects.get(sortie_stock_id=sortie_id)
        self.url = f"{URL_LOTS}{self.gross.pk}/expliquer-alerte/"

    def _client(self, libelle):
        compte = User.objects.create_user(
            username=f"expl-{secrets.token_hex(4)}", password=secrets.token_urlsafe(16),
            role=Role.objects.get_or_create(libelle=libelle)[0], statut="ACTIF",
        )
        client = APIClient()
        client.force_authenticate(compte)
        client.compte = compte
        return client

    def _expliquer(self, code="AMMONIAC_ELEVE", client=None, url=None):
        return (client or self.client).post(url or self.url, {"code_alerte": code}, format="json")

    # --- Succès et requête envoyée ---------------------------------------

    def test_succes_renvoie_les_trois_parties(self):
        with service_simule(_reponse_ok) as recues:
            reponse = self._expliquer()
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.json(), {
            "id_lot_grossissement": self.gross.pk,
            "code_alerte": "AMMONIAC_ELEVE",
            "analyse": ANALYSE,
        })
        (requete,) = recues
        self.assertEqual(requete.headers["X-Service-Token"], SECRET)
        self.assertEqual(json.loads(requete.content), {"lot_id": self.gross.pk, "code_alerte": "AMMONIAC_ELEVE"})
        # Aucune identité de l'utilisateur ne part vers le service IA.
        self.assertNotIn("Authorization", requete.headers)
        self.assertNotIn(self.user.username, requete.content.decode())

    # --- Erreurs : jamais de détail technique du service IA ---------------

    def test_alerte_disparue_404(self):
        for code in ("ALERTE_INTROUVABLE", "LOT_INTROUVABLE"):
            with self.subTest(code=code), service_simule(_erreur(404, code)):
                reponse = self._expliquer()
            self.assertEqual(reponse.status_code, 404)
            self.assertIn("disparu depuis l'affichage", reponse.data["detail"])
            self.assertNotIn(code, json.dumps(reponse.json()))

    def test_service_indisponible_503_message_simple(self):
        def lent(requete):
            raise httpx.ReadTimeout("lent")

        def refuse(requete):
            raise httpx.ConnectError("refusé")

        cas = {
            "secret refusé": _erreur(401, "APPELANT_NON_AUTORISE"),
            "LLM": _erreur(503, "LLM_INDISPONIBLE"),
            "délai": lent,
            "connexion refusée": refuse,
            "illisible": lambda r: httpx.Response(200, text="<html>"),
        }
        for nom, gestionnaire in cas.items():
            with self.subTest(cas=nom), service_simule(gestionnaire):
                with self.assertLogs("apps.grossissement.service_ia", "WARNING"):
                    reponse = self._expliquer()
            self.assertEqual(reponse.status_code, 503)
            self.assertEqual(reponse.json(), {"detail": INDISPONIBLE})

    def test_configuration_absente_503_sans_appel(self):
        with override_settings(AI_SERVICE_TOKEN=""), service_simule(_reponse_ok) as recues:
            with self.assertLogs("apps.grossissement.service_ia", "WARNING"):
                reponse = self._expliquer()
        self.assertEqual((reponse.status_code, recues), (503, []))
        # Le reste de la plateforme n'est pas touché.
        self.assertEqual(self.client.get(f"{URL_LOTS}{self.gross.pk}/suivi/").status_code, 200)

    def test_lot_inexistant_ou_code_invalide_sans_appel(self):
        with service_simule(_reponse_ok) as recues:
            self.assertEqual(self._expliquer(url=f"{URL_LOTS}999999/expliquer-alerte/").status_code, 404)
            for code in ("ammoniac", "AMMONIAC-ELEVE", "", "A" * 51, "<script>"):
                with self.subTest(code=code):
                    reponse = self._expliquer(code)
                    self.assertEqual(reponse.status_code, 400)
                    self.assertIn("code_alerte", reponse.data)
        self.assertEqual(recues, [])

    # --- Droits -----------------------------------------------------------

    def test_droits(self):
        with service_simule(_reponse_ok) as recues:
            for libelle in (ADMINISTRATEUR, DIRECTEUR, GESTIONNAIRE, EMPLOYE):
                with self.subTest(role=libelle):
                    self.assertEqual(self._expliquer(client=self._client(libelle)).status_code, 200)
            self.assertEqual(self._expliquer(client=self._client(SERVICE_IA)).status_code, 403)
            self.assertEqual(self._expliquer(client=APIClient()).status_code, 401)
            inactif = self._client(EMPLOYE)
            inactif.compte.statut = "INACTIF"  # objet tenu par force_authenticate
            inactif.compte.save(update_fields=["statut"])
            self.assertEqual(self._expliquer(client=inactif).status_code, 403)
        self.assertEqual(len(recues), 4)  # refus : le service IA n'est pas appelé

    def test_lecture_seule_pas_de_get(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    # --- Débit --------------------------------------------------------------

    def test_limite_de_10_par_minute_et_par_utilisateur(self):
        with service_simule(_reponse_ok) as recues:
            for _ in range(10):
                self.assertEqual(self._expliquer().status_code, 200)
            reponse = self._expliquer()
            self.assertEqual(reponse.status_code, 429)
            self.assertIn("Trop de demandes d'explication", reponse.data["detail"])
            # Un autre utilisateur n'est pas bloqué.
            self.assertEqual(self._expliquer(client=self._client(EMPLOYE)).status_code, 200)
        self.assertEqual(len(recues), 11)

    # --- Exemple du contrat (docs/contrats) --------------------------------

    def test_exemple_du_contrat_a_jour(self):
        with service_simule(_reponse_ok):
            succes = self._expliquer()
        with service_simule(_erreur(404, "ALERTE_INTROUVABLE")):
            introuvable = self._expliquer()
        with service_simule(_erreur(503, "LLM_INDISPONIBLE")), self.assertLogs("apps.grossissement.service_ia"):
            indisponible = self._expliquer()
        exemple = {
            "requete": {
                "methode": "POST",
                "url": "/api/v1/grossissement/lots-grossissement/{id}/expliquer-alerte/",
                "corps": {"code_alerte": "AMMONIAC_ELEVE"},
            },
            "reponses": {
                "200": succes.json(),
                "400": self._expliquer("minuscules").json(),
                "404": introuvable.json(),
                "503": indisponible.json(),
            },
        }
        chemin = DOSSIER_EXEMPLES / "expliquer_alerte.exemple.json"
        if os.environ.get("GENERER_EXEMPLES") == "1":
            chemin.write_text(json.dumps(exemple, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return
        self.assertTrue(chemin.exists(), f"Exemple absent : {chemin}")
        self.assertEqual(_structure(json.loads(chemin.read_text(encoding="utf-8"))), _structure(exemple))
