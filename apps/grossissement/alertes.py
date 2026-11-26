"""Catalogue unique des alertes du suivi de cycle.

Chaque alerte produite par Django est déclarée ici une seule fois : code,
niveaux possibles, libellé, règle de déclenchement, unité du seuil et liste
des valeurs qui l'accompagnent. Toutes les alertes ont la même forme JSON :

    {
        "code": "PESEE_EN_RETARD",
        "niveau": "attention",
        "message": "La pesée prévue le 2026-03-17 n'a pas été saisie.",
        "seuil": {"valeur": 0, "unite": "jour",
                  "statut": "PROVISOIRE", "source": "..."},
        "valeurs": {"date_prevue": "2026-03-17", "jours_de_retard": 8},
    }

- `niveau` : `info`, `attention` ou `critique` ;
- `seuil` : la limite explicite franchie, avec son unité, son statut
  (`PROVISOIRE` tant que l'exploitation ne l'a pas validée, ou `VALIDE`) et
  sa source (le service IA la cite, il ne l'invente jamais) ;
- `valeurs` : les faits mesurés ou calculés par Django, toujours les mêmes
  clés pour un code donné (unité dans le nom quand elle n'est pas évidente).

Module pur : aucun accès à la base ni import Django. Le calcul des
conditions reste dans `calculs.py` ; ce module ne fait que mettre en forme.
"""
from dataclasses import dataclass


INFO = "info"
ATTENTION = "attention"
CRITIQUE = "critique"
NIVEAUX = (INFO, ATTENTION, CRITIQUE)
# Ordre d'affichage : la plus grave d'abord.
GRAVITE = {INFO: 0, ATTENTION: 1, CRITIQUE: 2}

PROVISOIRE = "PROVISOIRE"
VALIDE = "VALIDE"
STATUTS_SEUIL = (PROVISOIRE, VALIDE)

# Clés présentes dans chaque alerte, quel que soit son code.
CLES_ALERTE = {"code", "niveau", "message", "seuil", "valeurs"}
CLES_SEUIL = {"valeur", "unite", "statut", "source"}


@dataclass(frozen=True)
class DefinitionAlerte:
    code: str
    # Niveaux que cette alerte peut prendre (le premier est le niveau par défaut).
    niveaux: tuple
    libelle: str
    # Condition de déclenchement, en clair (documentation, consignes de l'IA).
    regle: str
    unite_seuil: str
    # Noms des valeurs fournies, dans l'ordre d'affichage.
    valeurs: tuple


PESEE_EN_RETARD = DefinitionAlerte(
    code="PESEE_EN_RETARD",
    niveaux=(ATTENTION,),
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
    niveaux=(INFO,),
    libelle="Poids de vente atteint",
    regle=(
        "Le poids moyen de la dernière pesée valide est supérieur ou égal au "
        "seuil de vente de l'espèce (SEUIL_POIDS_VENTE_G)."
    ),
    unite_seuil="g",
    valeurs=("poids_moyen_g", "date_pesee"),
)

# Valeurs communes aux alertes sur une mesure d'eau.
VALEURS_MESURE = ("date_heure_mesure", "moment", "age_heures", "groupe_especes", "stade")

OXYGENE_BAS = DefinitionAlerte(
    code="OXYGENE_BAS",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Oxygène dissous bas",
    regle=(
        "Dernière mesure du bassin (depuis la mise en place) strictement sous le "
        "seuil (SeuilAlerte OXYGENE). Mesure de l'après-midi sous le seuil "
        "d'attention : niveau relevé à critique (l'aube sera plus basse). Une "
        "mesure normale n'efface pas une alerte de l'aube du même jour."
    ),
    unite_seuil="mg/L",
    valeurs=("valeur_mg_l", *VALEURS_MESURE, "niveau_releve"),
)

TEMPERATURE_ELEVEE = DefinitionAlerte(
    code="TEMPERATURE_ELEVEE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Température de l'eau élevée",
    regle=(
        "Dernière mesure au-dessus du seuil (SeuilAlerte TEMPERATURE_HAUTE). "
        "Le niveau critique exige une confirmation (mesure précédente aussi "
        "critique, ou mesure prise avant midi) ; sinon attention « à confirmer »."
    ),
    unite_seuil="°C",
    valeurs=("valeur_c", *VALEURS_MESURE, "a_confirmer"),
)

TEMPERATURE_BASSE = DefinitionAlerte(
    code="TEMPERATURE_BASSE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Température de l'eau basse",
    regle=(
        "Dernière mesure strictement sous le seuil (SeuilAlerte "
        "TEMPERATURE_BASSE), quelle que soit l'heure."
    ),
    unite_seuil="°C",
    valeurs=("valeur_c", *VALEURS_MESURE, "a_confirmer"),
)

# Composés azotés : dernière mesure comparée au seuil, quelle que soit l'heure.
# L'ammoniac saisi est l'azote ammoniacal total (bandelette) : sans correction
# par le pH et la température, ses seuils couvrent le cas le plus défavorable.
# AMMONIAC_TOXIQUE juge en plus le NH3 estimé avec le pH et la température.
AMMONIAC_ELEVE = DefinitionAlerte(
    code="AMMONIAC_ELEVE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Ammoniac (azote ammoniacal total) élevé",
    regle="Dernière mesure au-dessus du seuil (SeuilAlerte AMMONIAC).",
    unite_seuil="mg/L",
    valeurs=("valeur_mg_l", *VALEURS_MESURE),
)

AMMONIAC_TOXIQUE = DefinitionAlerte(
    code="AMMONIAC_TOXIQUE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Ammoniac toxique (NH3) élevé",
    regle=(
        "NH3 estimé sur la dernière mesure (ammoniac total × part toxique selon le pH "
        "et la température de l'eau, Emerson 1975) au-dessus du seuil (SeuilAlerte "
        "AMMONIAC_TOXIQUE). Non jugé si l'une des trois valeurs manque."
    ),
    unite_seuil="mg/L",
    valeurs=(
        "valeur_mg_l", "ammoniac_total_mg_l", "ph", "temperature_c", "part_nh3_pct",
        *VALEURS_MESURE,
    ),
)

NITRITE_ELEVE = DefinitionAlerte(
    code="NITRITE_ELEVE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Nitrite élevé",
    regle="Dernière mesure au-dessus du seuil (SeuilAlerte NITRITE).",
    unite_seuil="mg/L",
    valeurs=("valeur_mg_l", *VALEURS_MESURE),
)

NITRATE_ELEVE = DefinitionAlerte(
    code="NITRATE_ELEVE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Nitrate élevé",
    regle="Dernière mesure au-dessus du seuil (SeuilAlerte NITRATE).",
    unite_seuil="mg/L",
    valeurs=("valeur_mg_l", *VALEURS_MESURE),
)

MORTALITE_ELEVEE = DefinitionAlerte(
    code="MORTALITE_ELEVEE",
    niveaux=(ATTENTION, CRITIQUE),
    libelle="Mortalité élevée",
    regle=(
        "Mortalités enregistrées (non annulées) du lot, depuis sa mise en place, "
        "rapportées à un dénominateur défini par règle : JOURNALIERE (effectif au "
        "début du jour, avec un nombre minimal de morts), GLISSANTE (effectif au "
        "début de la fenêtre), CYCLE (effectif initial), APRES_TRANSFERT (poissons "
        "transférés à la mise en place). Seuils SeuilAlerte MORTALITE_*. Une "
        "alerte JOURNALIERE ou GLISSANTE reste affichée tant qu'un des jours de "
        "persistance a franchi le seuil. Si plusieurs règles se déclenchent, la "
        "plus grave l'emporte (à égalité : JOURNALIERE, GLISSANTE, CYCLE, "
        "APRES_TRANSFERT). Un jour sans saisie ne compte jamais pour zéro mort."
    ),
    unite_seuil="%",
    valeurs=(
        "regle",
        "morts",
        "taux_pct",
        "date_debut",
        "date_fin",
        "fenetre_jours",
        "jours_avec_saisie",
        "denominateur",
        "nombre_minimal_morts",
    ),
)

CATALOGUE = {
    definition.code: definition
    for definition in (
        PESEE_EN_RETARD,
        POIDS_VENTE_ATTEINT,
        OXYGENE_BAS,
        TEMPERATURE_ELEVEE,
        TEMPERATURE_BASSE,
        AMMONIAC_ELEVE,
        AMMONIAC_TOXIQUE,
        NITRITE_ELEVE,
        NITRATE_ELEVE,
        MORTALITE_ELEVEE,
    )
}


def construire_alerte(code, *, message, seuil, valeurs, niveau=None):
    """Alerte au format commun ; refuse ce que le catalogue ne déclare pas.

    `seuil` : {"valeur", "statut", "source"} (l'unité vient du catalogue).
    `niveau` : facultatif si l'alerte n'a qu'un niveau possible.
    KeyError si le code est inconnu, ValueError si le niveau, le seuil ou les
    clés de `valeurs` ne correspondent pas à la définition : une erreur de
    programmation se voit dans les tests, pas dans la réponse de l'API.
    """
    definition = CATALOGUE[code]
    niveau = niveau or definition.niveaux[0]
    if niveau not in definition.niveaux:
        raise ValueError(f"Alerte {code} : niveau {niveau!r} non prévu {definition.niveaux}.")
    if set(seuil) != CLES_SEUIL - {"unite"} or seuil["statut"] not in STATUTS_SEUIL:
        raise ValueError(f"Alerte {code} : seuil incomplet ou statut inconnu ({seuil}).")
    if set(valeurs) != set(definition.valeurs):
        raise ValueError(
            f"Alerte {code} : valeurs attendues {definition.valeurs}, "
            f"reçues {tuple(valeurs)}."
        )
    return {
        "code": definition.code,
        "niveau": niveau,
        "message": message,
        "seuil": {
            "valeur": seuil["valeur"],
            "unite": definition.unite_seuil,
            "statut": seuil["statut"],
            "source": seuil["source"],
        },
        # Ordre du catalogue, quel que soit l'ordre fourni.
        "valeurs": {nom: valeurs[nom] for nom in definition.valeurs},
    }


def trier_par_gravite(alertes):
    """La plus grave d'abord ; à gravité égale, l'ordre de production est gardé."""
    return sorted(alertes, key=lambda alerte: -GRAVITE[alerte["niveau"]])
