"""Durée prévue d'un traitement (retour 3) : calculs purs, sans base.

Le traitement dure en principe 25 jours. La date de fin prévue est indicative :
la clôture reste manuelle, à la date choisie. Même convention que `duree_jours`
de l'aperçu de clôture : durée = date de fin − date d'ouverture.
"""
from datetime import timedelta

DUREE_TRAITEMENT_PREVUE_JOURS = 25

EN_COURS = "EN_COURS"
EN_RETARD = "EN_RETARD"
CLOTURE_ANTICIPEE = "CLOTURE_ANTICIPEE"
CLOTURE_DANS_LES_TEMPS = "CLOTURE_DANS_LES_TEMPS"
ETATS_DUREE = (EN_COURS, EN_RETARD, CLOTURE_ANTICIPEE, CLOTURE_DANS_LES_TEMPS)


def date_fin_prevue(date_ouverture):
    return date_ouverture + timedelta(days=DUREE_TRAITEMENT_PREVUE_JOURS)


def etat_duree(date_ouverture, date_cloture, *, aujourdhui):
    """Avancement du traitement par rapport à sa durée prévue.

    Un traitement ouvert est EN_RETARD après sa date de fin prévue (le jour
    prévu lui-même n'est pas un retard). Clôturé, il est CLOTURE_ANTICIPEE avant
    cette date, CLOTURE_DANS_LES_TEMPS à partir d'elle. `jours_restants` est
    négatif en cas de retard.
    """
    fin_prevue = date_fin_prevue(date_ouverture)
    reference = date_cloture or aujourdhui
    if date_cloture is not None:
        etat = CLOTURE_ANTICIPEE if date_cloture < fin_prevue else CLOTURE_DANS_LES_TEMPS
    else:
        etat = EN_RETARD if aujourdhui > fin_prevue else EN_COURS
    return {
        "duree_prevue_jours": DUREE_TRAITEMENT_PREVUE_JOURS,
        "date_fin_prevue": fin_prevue,
        "jour_de_traitement": (reference - date_ouverture).days,
        "jours_restants": (fin_prevue - reference).days,
        "etat_duree": etat,
    }
