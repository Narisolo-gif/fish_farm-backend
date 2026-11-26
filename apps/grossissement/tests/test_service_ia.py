"""Client du service IA : chaque réponse possible, sans réseau ni LLM.

Le service IA est simulé par `httpx.MockTransport`. Secret généré à chaque test.
"""
import json
import secrets
from contextlib import contextmanager
from unittest import mock

import httpx
from django.test import SimpleTestCase, override_settings

from apps.grossissement import service_ia
from apps.grossissement.service_ia import (
    AnalyseIntrouvable,
    ServiceIAIndisponible,
    expliquer_alerte,
)


URL = "http://ai-service:8001"
SECRET = secrets.token_urlsafe(32)
ANALYSE = {
    "constat": "L'ammoniac total est à 0,5 mg/L.",
    "explication": "Suralimentation probable.",
    "action_proposee": "Réduire la ration et renouveler l'eau.",
}


def _reponse_ok(requete):
    corps = json.loads(requete.content)
    return httpx.Response(200, json={**corps, "analyse": ANALYSE})


def _erreur(statut, code):
    return lambda requete: httpx.Response(statut, json={"detail": {"code": code, "message": "…"}})


@contextmanager
def service_simule(gestionnaire):
    """Remplace le client HTTP par un transport simulé ; renvoie les requêtes reçues."""
    recues = []

    def transport(requete):
        recues.append(requete)
        return gestionnaire(requete)

    def client(delai_s):
        return httpx.Client(transport=httpx.MockTransport(transport), timeout=delai_s)

    with mock.patch.object(service_ia, "nouveau_client", client):
        yield recues


@override_settings(AI_SERVICE_URL=URL, AI_SERVICE_TOKEN=SECRET, AI_SERVICE_TIMEOUT_S=45)
class ClientServiceIATests(SimpleTestCase):
    def test_succes_et_requete_envoyee(self):
        with service_simule(_reponse_ok) as recues:
            self.assertEqual(expliquer_alerte(3, "AMMONIAC_ELEVE"), ANALYSE)
        (requete,) = recues
        self.assertEqual((requete.method, str(requete.url)), ("POST", f"{URL}/api/v1/ai/analyze"))
        self.assertEqual(requete.headers["X-Service-Token"], SECRET)
        # Seuls lot_id et code_alerte partent : aucune identité, aucune autre donnée.
        self.assertEqual(json.loads(requete.content), {"lot_id": 3, "code_alerte": "AMMONIAC_ELEVE"})
        self.assertNotIn("Authorization", requete.headers)

    def test_alerte_ou_lot_introuvable(self):
        for code in ("ALERTE_INTROUVABLE", "LOT_INTROUVABLE"):
            with self.subTest(code=code), service_simule(_erreur(404, code)):
                with self.assertRaises(AnalyseIntrouvable) as erreur:
                    expliquer_alerte(3, "AMMONIAC_ELEVE")
                self.assertEqual(erreur.exception.code, code)

    def test_secret_refuse_journalise_sans_le_secret(self):
        with service_simule(_erreur(401, "APPELANT_NON_AUTORISE")):
            with self.assertLogs("apps.grossissement.service_ia", "ERROR") as journal:
                with self.assertRaises(ServiceIAIndisponible):
                    expliquer_alerte(3, "AMMONIAC_ELEVE")
        texte = "\n".join(journal.output)
        self.assertIn("secret partagé mal configuré", texte)
        self.assertNotIn(SECRET, texte)

    def test_erreurs_du_service_donnent_indisponible(self):
        cas = {
            "503 LLM": _erreur(503, "LLM_INDISPONIBLE"),
            "503 données": _erreur(503, "DONNEES_INDISPONIBLES"),
            "422": _erreur(422, None),
            "404 sans code": lambda r: httpx.Response(404, text="Not Found"),
            "500 HTML": lambda r: httpx.Response(500, text="<html>erreur</html>"),
            "200 JSON illisible": lambda r: httpx.Response(200, text="pas du json"),
            "200 analyse incomplète": lambda r: httpx.Response(
                200, json={"lot_id": 3, "code_alerte": "AMMONIAC_ELEVE", "analyse": {"constat": "x"}}
            ),
            "200 autre lot": lambda r: httpx.Response(
                200, json={"lot_id": 4, "code_alerte": "AMMONIAC_ELEVE", "analyse": ANALYSE}
            ),
        }
        for nom, gestionnaire in cas.items():
            with self.subTest(cas=nom), service_simule(gestionnaire):
                with self.assertLogs("apps.grossissement.service_ia", "WARNING"):
                    with self.assertRaises(ServiceIAIndisponible):
                        expliquer_alerte(3, "AMMONIAC_ELEVE")

    def test_delai_depasse_et_connexion_refusee(self):
        for exception in (httpx.ReadTimeout("lent"), httpx.ConnectTimeout("lent"), httpx.ConnectError("refusé")):
            def gestionnaire(requete, exception=exception):
                raise exception

            with self.subTest(exception=type(exception).__name__), service_simule(gestionnaire):
                with self.assertLogs("apps.grossissement.service_ia", "WARNING"):
                    with self.assertRaises(ServiceIAIndisponible):
                        expliquer_alerte(3, "AMMONIAC_ELEVE")

    def test_delai_configure(self):
        with mock.patch.object(service_ia, "nouveau_client", wraps=service_ia.nouveau_client) as fabrique:
            with mock.patch.object(httpx.Client, "post", side_effect=httpx.ConnectError("x")):
                with self.assertLogs("apps.grossissement.service_ia", "WARNING"):
                    with self.assertRaises(ServiceIAIndisponible):
                        expliquer_alerte(3, "AMMONIAC_ELEVE")
        fabrique.assert_called_once_with(45)

    def test_configuration_absente_sans_appel(self):
        for reglages in ({"AI_SERVICE_URL": ""}, {"AI_SERVICE_TOKEN": ""}):
            with self.subTest(reglages=reglages), override_settings(**reglages):
                with service_simule(_reponse_ok) as recues:
                    with self.assertLogs("apps.grossissement.service_ia", "WARNING"):
                        with self.assertRaises(ServiceIAIndisponible):
                            expliquer_alerte(3, "AMMONIAC_ELEVE")
                self.assertEqual(recues, [])
