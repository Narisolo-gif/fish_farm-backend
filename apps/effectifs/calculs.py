from django.db.models import ExpressionWrapper, F, IntegerField, Sum
from django.utils import timezone

from .models import MouvementEffectif


def effectif_vivant(bassin_id, espece, a_la_date=None, hapa_id=None):
    date_reference = a_la_date or timezone.localdate()
    mouvements = MouvementEffectif.objects.filter(
        bassin_id=bassin_id,
        espece=espece,
        date_evenement__lte=date_reference,
    )
    if hapa_id is not None:
        mouvements = mouvements.filter(hapa_id=hapa_id)
    contributions = mouvements.annotate(
        contribution=ExpressionWrapper(
            F("sens") * F("quantite"),
            output_field=IntegerField(),
        )
    ).aggregate(effectif=Sum("contribution"))
    return contributions["effectif"] or 0


def effectifs_du_bassin(bassin_id, a_la_date=None):
    """Retourne les effectifs vivants par espèce dans un bassin à une date."""
    date_reference = a_la_date or timezone.localdate()
    contributions = (
        MouvementEffectif.objects
        .filter(bassin_id=bassin_id, date_evenement__lte=date_reference)
        .annotate(
            contribution=ExpressionWrapper(
                F("sens") * F("quantite"),
                output_field=IntegerField(),
            )
        )
        .values("espece")
        .annotate(effectif=Sum("contribution"))
    )
    return {
        row["espece"]: row["effectif"] or 0
        for row in contributions
    }


def effectifs_par_hapa(bassin_id, a_la_date=None):
    date_reference = a_la_date or timezone.localdate()
    contributions = (
        MouvementEffectif.objects
        .filter(bassin_id=bassin_id, hapa__isnull=False, date_evenement__lte=date_reference)
        .annotate(
            contribution=ExpressionWrapper(
                F("sens") * F("quantite"),
                output_field=IntegerField(),
            )
        )
        .values("hapa_id", "espece")
        .annotate(effectif=Sum("contribution"))
    )
    return {
        (row["hapa_id"], row["espece"]): row["effectif"] or 0
        for row in contributions
    }


def rejouer_compartiment(mouvements):
    """Rejoue, dans l'ordre, les mouvements d'un compartiment (bassin, hapa, espèce).

    `mouvements` : dicts (id, type_mouvement, sens, quantite, lot_origine_id,
    annule_mouvement_id) triés par (date_evenement, id). Renvoie
    `(soldes, attribution)` : effectif par lot présent, et lot retenu pour chaque
    mouvement.

    Règles (un hapa contient un lot à la fois) :
    - un mouvement sans lot (mortalité ancienne, perte…) est attribué au lot
      présent s'il est seul ;
    - une annulation suit le lot du mouvement annulé ;
    - quand le compartiment est vide, plus aucun lot n'y est présent (pas de
      reliquat « fantôme » d'un lot parti après des morts non attribuées).
    """
    soldes = {}
    attribution = {}
    total = 0
    for mouvement in mouvements:
        delta = mouvement["sens"] * mouvement["quantite"]
        total += delta
        lot = mouvement["lot_origine_id"]
        if mouvement["annule_mouvement_id"] in attribution:
            lot = attribution[mouvement["annule_mouvement_id"]]
        if lot is None and len(soldes) == 1:
            lot = next(iter(soldes))
        attribution[mouvement["id"]] = lot
        if lot is not None:
            soldes[lot] = soldes.get(lot, 0) + delta
            if soldes[lot] <= 0:
                del soldes[lot]
        if total <= 0:
            soldes.clear()
    return soldes, attribution


CHAMPS_REJEU = ("id", "type_mouvement", "sens", "quantite", "lot_origine_id", "annule_mouvement_id")


def _mouvements_compartiment(bassin_id, hapa_id, espece, a_la_date=None):
    filtre = {"bassin_id": bassin_id, "espece": espece}
    if hapa_id is None:
        filtre["hapa__isnull"] = True
    else:
        filtre["hapa_id"] = hapa_id
    mouvements = MouvementEffectif.objects.filter(**filtre)
    if a_la_date is not None:
        mouvements = mouvements.filter(date_evenement__lte=a_la_date)
    return mouvements.order_by("date_evenement", "id").values(*CHAMPS_REJEU)


def lots_presents(bassin_id, hapa_id, espece, a_la_date=None):
    """Effectif par lot présent dans un compartiment à une date (défaut : aujourd'hui)."""
    date_reference = a_la_date or timezone.localdate()
    soldes, _ = rejouer_compartiment(
        _mouvements_compartiment(bassin_id, hapa_id, espece, date_reference)
    )
    return soldes


def lots_presents_dans_hapa(hapa_id, a_la_date=None):
    """Effectif par lot présent dans un hapa (au plus un lot en pratique)."""
    date_reference = a_la_date or timezone.localdate()
    resultat = {}
    compartiments = (
        MouvementEffectif.objects.filter(hapa_id=hapa_id, date_evenement__lte=date_reference)
        .values_list("bassin_id", "espece").distinct()
    )
    for bassin_id, espece in compartiments:
        resultat.update(lots_presents(bassin_id, hapa_id, espece, date_reference))
    return resultat


def effectifs_lot(lot_id, a_la_date=None):
    """Effectif vivant d'un lot, par compartiment où il est présent (date défaut : aujourd'hui).

    Liste triée de {id_bassin, id_hapa, effectif} ; vide si le lot n'a plus de poisson.
    """
    date_reference = a_la_date or timezone.localdate()
    compartiments = (
        MouvementEffectif.objects
        .filter(lot_origine_id=lot_id, date_evenement__lte=date_reference)
        .values_list("bassin_id", "hapa_id", "espece").distinct()
    )
    repartition = []
    for bassin_id, hapa_id, espece in sorted(set(compartiments), key=lambda c: (c[0], c[1] or 0)):
        effectif = lots_presents(bassin_id, hapa_id, espece, date_reference).get(lot_id, 0)
        if effectif > 0:
            repartition.append({"id_bassin": bassin_id, "id_hapa": hapa_id, "effectif": effectif})
    return repartition

