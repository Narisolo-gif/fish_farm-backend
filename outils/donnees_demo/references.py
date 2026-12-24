"""Chargement des référentiels d'élevage cités (`referentiels/references.json`)."""
import json
from pathlib import Path

CHEMIN = Path(__file__).parent / "referentiels" / "references.json"


def charger_references(chemin=CHEMIN):
    """Dictionnaire `{rubrique: {entrée: {valeurs, source, page_ou_section, statut}}}`."""
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    return {cle: valeur for cle, valeur in contenu.items() if not cle.startswith("_")}
