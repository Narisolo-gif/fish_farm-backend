"""Rattrapage de l'historique : rattacher au lot les mouvements enregistrés sans lot.

Avant la correction « un hapa = un lot », une mortalité ou une perte saisie dans
un hapa où traînait le reliquat d'un lot parti restait sans lot. On rejoue chaque
compartiment (bassin, hapa, espèce) dans l'ordre et on complète `lot_origine`
quand le lot présent est connu. Quantités, sens et dates ne changent pas.

Exception assumée au journal append-only : seul le champ `lot_origine` vide est
complété, par `QuerySet.update` (le `save()` du modèle refuse toute modification).
Utilisé par la migration effectifs 0009 avec le modèle historique.
"""
from apps.effectifs.calculs import CHAMPS_REJEU, rejouer_compartiment

TYPES_A_RATTACHER = ("MORTALITE", "PERTE", "AJUSTEMENT_POSITIF", "ANNULATION")


def rattacher_mouvements_sans_lot(modele):
    """Complète `lot_origine` des mouvements sans lot ; renvoie le nombre rattaché."""
    compartiments = (
        modele.objects.filter(lot_origine__isnull=True, type_mouvement__in=TYPES_A_RATTACHER)
        .values_list("bassin_id", "hapa_id", "espece")
        .distinct()
    )
    rattaches = 0
    for bassin_id, hapa_id, espece in set(compartiments):
        filtre = {"bassin_id": bassin_id, "espece": espece}
        if hapa_id is None:
            filtre["hapa__isnull"] = True
        else:
            filtre["hapa_id"] = hapa_id
        mouvements = list(
            modele.objects.filter(**filtre).order_by("date_evenement", "id").values(*CHAMPS_REJEU)
        )
        _, attribution = rejouer_compartiment(mouvements)
        par_lot = {}
        for mouvement in mouvements:
            lot_id = attribution.get(mouvement["id"])
            if (
                mouvement["lot_origine_id"] is None
                and lot_id is not None
                and mouvement["type_mouvement"] in TYPES_A_RATTACHER
            ):
                par_lot.setdefault(lot_id, []).append(mouvement["id"])
        for lot_id, ids in par_lot.items():
            rattaches += modele.objects.filter(pk__in=ids, lot_origine__isnull=True).update(
                lot_origine_id=lot_id
            )
    return rattaches
