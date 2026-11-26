"""Client du service IA (FastAPI) : explication d'une alerte d'un lot.

Seul endroit qui connaît l'URL du service, le secret partagé et ses codes de
réponse. Contrat (dépôt fish-farm-ai, `app/api/analyse.py`) :

    POST {AI_SERVICE_URL}/api/v1/ai/analyze
    en-tête X-Service-Token: {AI_SERVICE_TOKEN}
    corps   {"lot_id": 3, "code_alerte": "AMMONIAC_ELEVE"}
    200 {"lot_id", "code_alerte", "analyse": {"constat", "explication", "action_proposee"}}
    401 APPELANT_NON_AUTORISE ; 404 LOT_INTROUVABLE / ALERTE_INTROUVABLE ;
    422 requête invalide ; 503 LLM_INDISPONIBLE, DONNEES_INDISPONIBLES…

Deux issues seulement pour l'appelant : `AnalyseIntrouvable` (404) ou
`ServiceIAIndisponible` (503). Les détails techniques restent dans le journal,
sans jamais le secret. L'IA est une aide : la plateforme marche sans elle.
"""
import logging

import httpx
from django.conf import settings


journal = logging.getLogger(__name__)

CHEMIN_ANALYSE = "/api/v1/ai/analyze"
EN_TETE_SECRET = "X-Service-Token"
CODES_INTROUVABLE = {"LOT_INTROUVABLE", "ALERTE_INTROUVABLE"}
PARTIES_ANALYSE = ("constat", "explication", "action_proposee")


class ServiceIAIndisponible(Exception):
    """Service non configuré, injoignable, trop lent, en erreur ou réponse illisible."""


class AnalyseIntrouvable(Exception):
    """Le service IA ne trouve pas le lot ou l'alerte (elle a pu disparaître)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def nouveau_client(delai_s):
    """Client HTTP (point de substitution des tests : aucun appel réseau réel)."""
    return httpx.Client(timeout=delai_s, follow_redirects=False)


def _code_erreur(reponse):
    """`detail.code` d'une réponse d'erreur du service IA, ou None."""
    try:
        detail = reponse.json().get("detail")
    except (ValueError, AttributeError):
        return None
    return detail.get("code") if isinstance(detail, dict) else None


def _analyse_valide(corps, lot_id, code_alerte):
    """Les 3 parties de l'analyse (textes non vides), ou None si la réponse est illisible."""
    if not isinstance(corps, dict):
        return None
    if corps.get("lot_id") != lot_id or corps.get("code_alerte") != code_alerte:
        return None
    analyse = corps.get("analyse")
    if not isinstance(analyse, dict):
        return None
    parties = {partie: analyse.get(partie) for partie in PARTIES_ANALYSE}
    if not all(isinstance(texte, str) and texte.strip() for texte in parties.values()):
        return None
    return parties


def expliquer_alerte(lot_id, code_alerte):
    """Analyse en 3 parties {constat, explication, action_proposee} de l'alerte du lot.

    N'envoie que `lot_id` et `code_alerte` : aucune identité, aucune autre donnée
    (le service IA lit lui-même le contexte agrégé `contexte-ia`).
    """
    url = settings.AI_SERVICE_URL.rstrip("/")
    secret = settings.AI_SERVICE_TOKEN
    if not url or not secret:
        journal.warning("Service IA non configuré (AI_SERVICE_URL ou AI_SERVICE_TOKEN absent).")
        raise ServiceIAIndisponible("non configuré")

    try:
        with nouveau_client(settings.AI_SERVICE_TIMEOUT_S) as client:
            reponse = client.post(
                f"{url}{CHEMIN_ANALYSE}",
                json={"lot_id": lot_id, "code_alerte": code_alerte},
                headers={EN_TETE_SECRET: secret},
            )
    except httpx.TimeoutException:
        journal.warning("Service IA : délai dépassé (%s s).", settings.AI_SERVICE_TIMEOUT_S)
        raise ServiceIAIndisponible("délai dépassé")
    except httpx.HTTPError as exc:
        journal.warning("Service IA injoignable : %s.", type(exc).__name__)
        raise ServiceIAIndisponible("injoignable")

    statut = reponse.status_code
    if statut == 200:
        try:
            corps = reponse.json()
        except ValueError:
            corps = None
        analyse = _analyse_valide(corps, lot_id, code_alerte)
        if analyse is None:
            journal.warning("Service IA : réponse 200 illisible.")
            raise ServiceIAIndisponible("réponse illisible")
        return analyse

    code = _code_erreur(reponse)
    if statut == 404 and code in CODES_INTROUVABLE:
        raise AnalyseIntrouvable(code)
    if statut == 401:
        journal.error("Service IA : appel refusé (401), secret partagé mal configuré (AI_SERVICE_TOKEN).")
    else:
        journal.warning("Service IA : réponse %s (code %s).", statut, code)
    raise ServiceIAIndisponible(f"HTTP {statut}")
