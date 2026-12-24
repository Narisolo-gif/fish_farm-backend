"""Lecture des seuils d'alerte en base."""
from . import seuils as regles_seuils
from .models import SeuilAlerte


def _par_niveau(regle, groupe, stade):
    return {
        ligne.niveau: ligne.en_seuil()
        for ligne in SeuilAlerte.objects.filter(
            regle=regle, groupe_especes=groupe, stade=stade
        )
    }


def seuils_applicables(regle, groupe, stade):
    """Seuils {niveau: Seuil} d'une règle pour un groupe d'espèces et un stade.

    Groupe MIXTE : valeur la plus prudente des seuils TILAPIA et CARPE.
    Dictionnaire vide si aucun seuil n'est défini (pas d'alerte possible).
    """
    if groupe == regles_seuils.MIXTE:
        return regles_seuils.combiner_groupes(
            _par_niveau(regle, regles_seuils.TILAPIA, stade),
            _par_niveau(regle, regles_seuils.CARPE, stade),
        )
    return _par_niveau(regle, groupe, stade)
