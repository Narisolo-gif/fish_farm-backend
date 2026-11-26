"""Alertes d'un lot de grossissement : lecture des données, puis règles pures.

Ce module lit la base (mesures d'eau, registre des effectifs, seuils) et
passe des valeurs simples aux fonctions pures de `calculs.py`, qui décident
des alertes. Rien n'est écrit : les alertes sont calculées à chaque lecture.
"""
from bisect import bisect_right
from datetime import datetime, time, timedelta

from django.db.models import ExpressionWrapper, F, IntegerField, Sum
from django.utils import timezone

from apps.effectifs.calculs import effectifs_du_bassin
from apps.effectifs.models import MouvementEffectif
from apps.environnement.models import ParametreEnvironnemental
from apps.monitoring.services import seuils_applicables
from apps.monitoring.seuils import groupe_especes

from .alertes import trier_par_gravite
from .calculs import (
    REGLES_AZOTE,
    REGLES_MORTALITE,
    MesureEau,
    alerte_ammoniac_toxique,
    alerte_mortalite,
    alerte_oxygene,
    alertes_azote,
    alertes_suivi,
    alertes_temperature,
    constats_mortalite,
)


STADE = "GROSSISSEMENT"


def debut_du_jour(jour):
    return timezone.make_aware(datetime.combine(jour, time.min), timezone.get_current_timezone())


def instant_reference(date_reference):
    """Instant auquel on regarde le lot : maintenant, ou la fin du jour de référence passé."""
    return timezone.localtime(min(timezone.now(), debut_du_jour(date_reference + timedelta(days=1))))


def groupe_du_bassin(lot, date_reference):
    """TILAPIA, CARPE, ou MIXTE si le registre montre les deux espèces dans le bassin."""
    presentes = {
        espece
        for espece, effectif in effectifs_du_bassin(lot.bassin_id, date_reference).items()
        if effectif > 0
    }
    return groupe_especes(presentes, lot.espece)


def mesures_eau(lot, date_reference):
    """Mesures utiles aux alertes, en heure locale et dans l'ordre chronologique.

    Seulement depuis la mise en place du lot (une mesure plus ancienne
    concerne un autre cycle) : la dernière, l'avant-dernière (confirmation de
    la chaleur) et toutes celles du jour de la dernière (mesure de l'aube).
    """
    base = ParametreEnvironnemental.objects.filter(
        bassin_id=lot.bassin_id,
        date_heure_prelevement__gte=lot.date_mise_en_place,
        date_heure_prelevement__lt=debut_du_jour(date_reference + timedelta(days=1)),
    ).order_by("-date_heure_prelevement", "-id")
    dernieres = list(base[:2])
    if not dernieres:
        return []
    jour = timezone.localtime(dernieres[0].date_heure_prelevement).date()
    du_jour = list(base.filter(date_heure_prelevement__gte=debut_du_jour(jour)))
    retenues = {mesure.pk: mesure for mesure in [*dernieres, *du_jour]}.values()
    return [
        MesureEau(
            date_heure=timezone.localtime(mesure.date_heure_prelevement),
            oxygene=mesure.oxygene,
            temperature_eau=mesure.temperature_eau,
            ammoniac=mesure.ammoniac,
            nitrite=mesure.nitrite,
            nitrate=mesure.nitrate,
            ph=mesure.ph,
        )
        for mesure in sorted(retenues, key=lambda m: (m.date_heure_prelevement, m.pk))
    ]


def donnees_mortalite(lot, date_reference):
    """Morts saisis par jour et effectif de fin de jour du lot (registre).

    Compartiment du lot : son bassin et son espèce (un seul lot actif par
    espèce et par bassin). Morts : mouvements MORTALITE non annulés depuis la
    mise en place ; les PERTES ne comptent pas comme des morts mais diminuent
    l'effectif, comme tous les mouvements.
    """
    date_entree = timezone.localtime(lot.date_mise_en_place).date()
    mouvements = MouvementEffectif.objects.filter(
        bassin_id=lot.bassin_id,
        espece=lot.espece,
        date_evenement__lte=date_reference,
    )
    morts_par_jour = {
        ligne["date_evenement"]: ligne["morts"]
        for ligne in mouvements.filter(
            type_mouvement=MouvementEffectif.TypeMouvement.MORTALITE,
            date_evenement__gte=date_entree,
            annulations_associees__isnull=True,
        )
        .values("date_evenement")
        .annotate(morts=Sum("quantite"))
    }
    jours, cumuls, cumul = [], [], 0
    for ligne in (
        mouvements.values("date_evenement")
        .annotate(
            delta=Sum(ExpressionWrapper(F("sens") * F("quantite"), output_field=IntegerField()))
        )
        .order_by("date_evenement")
    ):
        cumul += ligne["delta"]
        jours.append(ligne["date_evenement"])
        cumuls.append(cumul)

    def effectif_fin_du_jour(jour):
        rang = bisect_right(jours, jour)
        return cumuls[rang - 1] if rang else 0

    return {
        "morts_par_jour": morts_par_jour,
        "effectif_fin_du_jour": effectif_fin_du_jour,
        "effectif_initial": lot.effectif_initial,
        "date_entree": date_entree,
    }


def alertes_du_lot(lot, date_reference, *, actif, prochaine_pesee, seuil, seuil_g):
    """Toutes les alertes du suivi d'un lot, de la plus grave à la moins grave."""
    alertes = alertes_suivi(
        actif=actif, prochaine_pesee=prochaine_pesee, seuil=seuil, seuil_g=seuil_g
    )
    if not actif:
        return alertes
    groupe = groupe_du_bassin(lot, date_reference)
    contexte = {
        "instant_reference": instant_reference(date_reference),
        "groupe": groupe,
        "stade": STADE,
    }
    mesures = mesures_eau(lot, date_reference)
    alertes += alerte_oxygene(
        mesures, seuils_applicables("OXYGENE", groupe, STADE), **contexte
    )
    alertes += alertes_temperature(
        mesures,
        seuils_applicables("TEMPERATURE_HAUTE", groupe, STADE),
        seuils_applicables("TEMPERATURE_BASSE", groupe, STADE),
        **contexte,
    )
    alertes += alertes_azote(
        mesures,
        {regle: seuils_applicables(regle, groupe, STADE) for regle in REGLES_AZOTE},
        **contexte,
    )
    alertes += alerte_ammoniac_toxique(
        mesures, seuils_applicables("AMMONIAC_TOXIQUE", groupe, STADE), **contexte
    )
    # Mortalité : propre au lot, donc seuils de son espèce (pas du bassin).
    alertes += alerte_mortalite(constats_mortalite(
        **donnees_mortalite(lot, date_reference),
        date_reference=date_reference,
        seuils={
            regle: seuils_applicables(regle, lot.espece, STADE)
            for regle in REGLES_MORTALITE.values()
        },
    ))
    return trier_par_gravite(alertes)
