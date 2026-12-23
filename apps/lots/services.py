from django.db import transaction
from django.db.models import Sum
from rest_framework.exceptions import ValidationError

from apps.ecloserie.models import Eclosion

from .models import Lot, LotEclosion


@transaction.atomic
def creer_lot(
    *,
    donnees,
    contributions,
    eclosion_legacy,
    utilisateur_createur,
):
    if contributions is not None:
        sources = [
            (ligne["eclosion"].pk, ligne["quantite_alevins"])
            for ligne in contributions
        ]
        cle_erreur = "eclosions"
    elif eclosion_legacy is not None:
        sources = [(eclosion_legacy.pk, None)]
        cle_erreur = "id_eclosion"
    else:
        raise ValidationError({
            "eclosions": "Au moins une éclosion doit être indiquée."
        })

    ids = [eclosion_id for eclosion_id, _ in sources]
    if len(ids) != len(set(ids)):
        raise ValidationError({
            cle_erreur: "Une éclosion ne peut apparaître qu'une fois."
        })

    eclosions = list(
        Eclosion.objects.select_for_update()
        .select_related("ponte__reproduction")
        .filter(pk__in=ids)
        .order_by("pk")
    )
    par_id = {eclosion.pk: eclosion for eclosion in eclosions}
    if len(par_id) != len(ids):
        raise ValidationError({
            cle_erreur: "Une ou plusieurs éclosions sont introuvables."
        })

    allocations_existantes = dict(
        LotEclosion.objects.filter(eclosion_id__in=ids)
        .values("eclosion_id")
        .annotate(total=Sum("quantite_alevins"))
        .values_list("eclosion_id", "total")
    )

    especes = set()
    quantite_initiale = 0
    lignes_a_creer = []

    for eclosion_id, quantite_demandee in sources:
        eclosion = par_id[eclosion_id]
        if eclosion.statut != Eclosion.Statut.ACTIF:
            raise ValidationError({
                cle_erreur: (
                    f"L'éclosion {eclosion.reference} doit être active."
                )
            })

        espece = eclosion.ponte.reproduction.espece
        if espece not in dict(Lot.Espece.choices):
            raise ValidationError({
                cle_erreur: (
                    f"L'espèce de l'éclosion {eclosion.reference} "
                    "n'est pas valide."
                )
            })
        especes.add(espece)

        deja_attribuee = allocations_existantes.get(eclosion_id, 0)
        disponible = eclosion.quantite_alevins_obtenu - deja_attribuee
        quantite = (
            disponible if quantite_demandee is None else quantite_demandee
        )
        if quantite <= 0 or quantite > disponible:
            raise ValidationError({
                cle_erreur: (
                    f"L'éclosion {eclosion.reference} dispose de "
                    f"{disponible} alevins."
                )
            })

        quantite_initiale += quantite
        lignes_a_creer.append((eclosion, quantite))

    if len(especes) != 1:
        raise ValidationError({
            cle_erreur: "Toutes les éclosions doivent être de la même espèce."
        })

    lot = Lot.objects.create(
        **donnees,
        espece=especes.pop(),
        quantite_initiale=quantite_initiale,
        utilisateur_createur=utilisateur_createur,
    )
    LotEclosion.objects.bulk_create([
        LotEclosion(
            lot=lot,
            eclosion=eclosion,
            quantite_alevins=quantite,
        )
        for eclosion, quantite in lignes_a_creer
    ])
    return lot