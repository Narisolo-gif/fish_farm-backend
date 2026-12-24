"""Seuils d'alerte : comparaison et choix de la valeur la plus prudente.

Module pur (aucun accès à la base ni import Django), comme
`apps/grossissement/calculs.py`. Les seuils eux-mêmes sont stockés dans le
modèle `SeuilAlerte` (modifiable dans l'admin) et chargés par
`services.seuils_applicables`, qui les convertit en objets `Seuil`.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


# Comparaisons : l'alerte se déclenche quand « mesure <comparaison> seuil ».
INFERIEUR = "LT"
SUPERIEUR_OU_EGAL = "GE"
SUPERIEUR = "GT"
SYMBOLES = {INFERIEUR: "<", SUPERIEUR_OU_EGAL: "≥", SUPERIEUR: ">"}

# Groupes d'espèces. MIXTE n'est jamais stocké : il est calculé à partir des
# seuils TILAPIA et CARPE (valeur la plus prudente des deux).
TILAPIA = "TILAPIA"
CARPE = "CARPE"
MIXTE = "MIXTE"

# Unité de chaque règle (affichage dans l'admin ; l'alerte prend celle du
# catalogue `grossissement.alertes`, un test vérifie qu'elles concordent).
UNITES = {
    "OXYGENE": "mg/L",
    "TEMPERATURE_HAUTE": "°C",
    "TEMPERATURE_BASSE": "°C",
    "MORTALITE_JOUR": "%",
    "MORTALITE_GLISSANTE": "%",
    "MORTALITE_CYCLE": "%",
    "MORTALITE_APRES_TRANSFERT": "%",
    "AMMONIAC": "mg/L",
    "AMMONIAC_TOXIQUE": "mg/L",
    "NITRITE": "mg/L",
    "NITRATE": "mg/L",
}
# Règles « minimum » (alerte quand la mesure descend sous le seuil).
REGLES_MINIMUM = {"OXYGENE", "TEMPERATURE_BASSE"}


@dataclass(frozen=True)
class Seuil:
    """Un seuil (une règle, un niveau), tel qu'il s'applique à une mesure."""

    regle: str
    niveau: str
    comparaison: str
    valeur: Decimal
    statut: str
    source: str
    # Paramètres propres à la mortalité (None ailleurs).
    nombre_minimal: Optional[int] = None
    fenetre_jours: Optional[int] = None
    persistance_jours: Optional[int] = None

    @property
    def unite(self):
        return UNITES[self.regle]

    @property
    def symbole(self):
        return SYMBOLES[self.comparaison]

    def franchi(self, mesure):
        """Vrai si la mesure déclenche ce seuil."""
        mesure = Decimal(mesure)
        if self.comparaison == INFERIEUR:
            return mesure < self.valeur
        if self.comparaison == SUPERIEUR_OU_EGAL:
            return mesure >= self.valeur
        return mesure > self.valeur

    def pour_alerte(self):
        """Partie `seuil` d'une alerte (l'unité est ajoutée par le catalogue)."""
        return {"valeur": self.valeur, "statut": self.statut, "source": self.source}


def plus_prudent(premier, second):
    """Seuil qui se déclenche le plus tôt (même règle, même niveau).

    Minimum (oxygène, froid) : la valeur la plus haute. Maximum (chaleur,
    mortalité) : la valeur la plus basse ; à valeur égale, « ≥ » se déclenche
    avant « > ». À égalité parfaite, le premier est gardé.
    """
    if premier.comparaison == INFERIEUR:
        return second if second.valeur > premier.valeur else premier
    if second.valeur != premier.valeur:
        return second if second.valeur < premier.valeur else premier
    if second.comparaison == SUPERIEUR_OU_EGAL and premier.comparaison == SUPERIEUR:
        return second
    return premier


def groupe_especes(especes_presentes, espece_du_lot):
    """TILAPIA ou CARPE si une seule espèce est présente, MIXTE sinon.

    `especes_presentes` : espèces ayant un effectif vivant dans le bassin.
    Bassin vide ou espèce inconnue : on applique la valeur la plus prudente.
    """
    especes = set(especes_presentes) | {espece_du_lot}
    if especes == {TILAPIA}:
        return TILAPIA
    if especes == {CARPE}:
        return CARPE
    return MIXTE


def combiner_groupes(seuils_tilapia, seuils_carpe):
    """Seuils MIXTE : par niveau, le plus prudent des deux espèces.

    Entrées et sortie : {niveau: Seuil}. Un niveau défini pour une seule
    espèce est repris tel quel.
    """
    resultat = {}
    for niveau in set(seuils_tilapia) | set(seuils_carpe):
        tilapia = seuils_tilapia.get(niveau)
        carpe = seuils_carpe.get(niveau)
        if tilapia is None or carpe is None:
            resultat[niveau] = tilapia or carpe
        else:
            resultat[niveau] = plus_prudent(carpe, tilapia)
    return resultat


def niveau_atteint(mesure, seuils, ordre=("critique", "attention")):
    """Niveau le plus grave franchi par la mesure, et son seuil ; (None, None) sinon."""
    for niveau in ordre:
        seuil = seuils.get(niveau)
        if seuil is not None and seuil.franchi(mesure):
            return niveau, seuil
    return None, None
