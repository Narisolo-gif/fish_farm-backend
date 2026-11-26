"""Catalogue unique des alertes du suivi de cycle.

Chaque alerte produite par Django est déclarée ici une seule fois : code,
niveau, libellé, règle de déclenchement et unité du seuil, et liste des
valeurs qui l'accompagnent. Toutes les alertes ont la même forme JSON :

    {
        "code": "PESEE_EN_RETARD",
        "niveau": "attention",
        "message": "La pesée prévue le 2026-03-17 n'a pas été saisie.",
        "seuil": {"valeur": 0, "unite": "jour"},
        "valeurs": {"date_prevue": "2026-03-17", "jours_de_retard": 8},
    }

- `seuil` : la limite explicite qui a déclenché l'alerte (le service IA la
  cite, il ne l'invente jamais) ;
- `valeurs` : les faits mesurés ou calculés par Django, toujours les mêmes
  clés pour un code donné (unité dans le nom quand elle n'est pas évidente).

Module pur : aucun accès à la base ni import Django. Le calcul des
conditions reste dans `calculs.py` ; ce module ne fait que mettre en forme.
"""
from dataclasses import dataclass


INFO = "info"
ATTENTION = "attention"
NIVEAUX = (INFO, ATTENTION)

# Clés présentes dans chaque alerte, quel que soit son code.
CLES_ALERTE = {"code", "niveau", "message", "seuil", "valeurs"}


@dataclass(frozen=True)
class DefinitionAlerte:
    code: str
    niveau: str
    libelle: str
    # Condition de déclenchement, en clair (documentation, consignes de l'IA).
    regle: str
    unite_seuil: str
    # Noms des valeurs fournies, dans l'ordre d'affichage.
    valeurs: tuple


PESEE_EN_RETARD = DefinitionAlerte(
    code="PESEE_EN_RETARD",
    niveau=ATTENTION,
    libelle="Pesée en retard",
    regle=(
        "La date de référence dépasse la date de la prochaine pesée prévue "
        "de plus que la tolérance (TOLERANCE_RETARD_PESEE_JOURS)."
    ),
    unite_seuil="jour",
    valeurs=("date_prevue", "jours_de_retard"),
)

POIDS_VENTE_ATTEINT = DefinitionAlerte(
    code="POIDS_VENTE_ATTEINT",
    niveau=INFO,
    libelle="Poids de vente atteint",
    regle=(
        "Le poids moyen de la dernière pesée valide est supérieur ou égal au "
        "seuil de vente de l'espèce (SEUIL_POIDS_VENTE_G)."
    ),
    unite_seuil="g",
    valeurs=("poids_moyen_g", "date_pesee"),
)

CATALOGUE = {
    definition.code: definition
    for definition in (PESEE_EN_RETARD, POIDS_VENTE_ATTEINT)
}


def construire_alerte(code, *, message, seuil, valeurs):
    """Alerte au format commun ; refuse un code inconnu ou des valeurs non déclarées.

    KeyError si le code n'est pas au catalogue, ValueError si les clés de
    `valeurs` ne sont pas exactement celles de la définition : une erreur de
    programmation se voit dans les tests, pas dans la réponse de l'API.
    """
    definition = CATALOGUE[code]
    if set(valeurs) != set(definition.valeurs):
        raise ValueError(
            f"Alerte {code} : valeurs attendues {definition.valeurs}, "
            f"reçues {tuple(valeurs)}."
        )
    return {
        "code": definition.code,
        "niveau": definition.niveau,
        "message": message,
        "seuil": {"valeur": seuil, "unite": definition.unite_seuil},
        # Ordre du catalogue, quel que soit l'ordre fourni.
        "valeurs": {nom: valeurs[nom] for nom in definition.valeurs},
    }
