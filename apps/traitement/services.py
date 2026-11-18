from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from rest_framework.exceptions import NotFound, ValidationError

from apps.bassins.models import Bassin, Hapa
from apps.effectifs.calculs import (
    effectifs_lot,
    effectifs_par_hapa,
)
from apps.effectifs.models import MouvementEffectif
from apps.effectifs.services import (
    annuler_mouvement,
    bloquer_hapa,
    enregistrer_mouvement_operation,
    lever_blocages,
)
from apps.lots.models import Lot

from .models import Traitement, TraitementHapa


@transaction.atomic
def creer_traitement(validated_data, utilisateur):
    """Crée un traitement et ses entrées d’effectif."""
    validated_data = dict(validated_data)
    hapas_data = validated_data.pop("hapas", None)

    lot = Lot.objects.select_for_update().get(
        pk=validated_data["lot"].pk
    )
    bassin = Bassin.objects.select_for_update().get(
        pk=validated_data["bassin"].pk
    )
    if bassin.categorie != Bassin.Categorie.TRAITEMENT:
        raise ValidationError({
            "id_bassin": "Le bassin doit être de catégorie TRAITEMENT."
        })

    if lot.parcours_production == Lot.ParcoursProduction.SANS_TRAITEMENT:
        raise ValidationError({
            "id_lot": "Ce lot a été déclaré sans traitement."
        })

    if Traitement.objects.filter(lot=lot).exists():
        raise ValidationError({
            "id_lot": "Ce lot possède déjà un traitement."
        })

    if lot.stade != Lot.Stade.CREEE:
        raise ValidationError({
            "id_lot": "Seul un lot au stade CREEE peut être mis en traitement."
        })

    if not hapas_data:
        raise ValidationError({
            "hapas": "Les hapas et leurs effectifs initiaux sont obligatoires."
        })

    hapa_ids = [ligne["id_hapa"] for ligne in hapas_data]
    if len(hapa_ids) != len(set(hapa_ids)):
        raise ValidationError({
            "hapas": "Un hapa ne peut être indiqué qu'une seule fois."
        })

    hapas = list(
        Hapa.objects.select_for_update()
        .filter(pk__in=sorted(hapa_ids))
        .order_by("pk")
    )
    hapas_by_id = {hapa.pk: hapa for hapa in hapas}
    if len(hapas_by_id) != len(hapa_ids):
        raise ValidationError({
            "hapas": "Un ou plusieurs hapas sont introuvables."
        })

    effectifs = effectifs_par_hapa(
        bassin.pk,
        a_la_date=validated_data["date_ouverture"],
    )
    for ligne in hapas_data:
        hapa = hapas_by_id[ligne["id_hapa"]]
        if hapa.bassin_id != bassin.pk:
            raise ValidationError({
                "hapas": "Chaque hapa doit appartenir au bassin du traitement."
            })
        if not hapa.actif or hapa.statut != Hapa.Statut.ACTIF:
            raise ValidationError({
                "hapas": f"Le hapa {hapa.nom} est inactif."
            })
        if ligne["effectif_initial"] <= 0:
            raise ValidationError({
                "hapas": "L’effectif initial de chaque hapa doit être positif."
            })
        if any(
            effectif != 0
            for (hapa_id, _), effectif in effectifs.items()
            if hapa_id == hapa.pk
        ):
            raise ValidationError({
                "hapas": f"Le hapa {hapa.nom} doit être vide à la date d’ouverture."
            })
        # Un hapa = un lot : pas d'ouverture antidatée avant l'activité déjà
        # enregistrée dans le hapa (un lot présent plus tard s'y mélangerait).
        if MouvementEffectif.objects.filter(
            hapa=hapa,
            date_evenement__gt=validated_data["date_ouverture"],
        ).exists():
            raise ValidationError({
                "hapas": (
                    f"Le hapa {hapa.nom} a des mouvements après le "
                    f"{validated_data['date_ouverture'].isoformat()} : la date "
                    "d’ouverture ne peut pas les précéder."
                )
            })
        if TraitementHapa.objects.filter(
            hapa=hapa,
            traitement__statut=Traitement.Statut.EN_COURS,
        ).exists():
            raise ValidationError({
                "hapas": f"Le hapa {hapa.nom} est déjà utilisé par un traitement en cours."
            })

    if sum(ligne["effectif_initial"] for ligne in hapas_data) != validated_data[
        "effectif_initial"
    ]:
        raise ValidationError({
            "hapas": "La somme des effectifs initiaux par hapa doit égaler l’effectif initial du traitement."
        })

    validated_data["bassin"] = bassin
    validated_data["utilisateur"] = utilisateur
    validated_data["statut"] = Traitement.Statut.EN_COURS
    validated_data["effectif_final"] = None
    validated_data["date_cloture"] = None
    traitement = Traitement.objects.create(**validated_data)

    lignes_hapas = []
    hapas_by_id = {hapa.pk: hapa for hapa in hapas}
    for ligne in hapas_data:
        hapa = hapas_by_id[ligne["id_hapa"]]
        ligne_traitement = TraitementHapa.objects.create(
            traitement=traitement,
            hapa=hapa,
            effectif_initial=ligne["effectif_initial"],
        )
        lignes_hapas.append(ligne_traitement)

    for ligne in lignes_hapas:
        enregistrer_mouvement_operation(
            operation=traitement,
            bassin=bassin,
            hapa=ligne.hapa,
            espece=lot.espece,
            type_mouvement=MouvementEffectif.TypeMouvement.ENTREE,
            quantite=ligne.effectif_initial,
            date_evenement=traitement.date_ouverture,
            saisi_par=utilisateur,
            lot_origine=lot,
        )

    lot.stade = Lot.Stade.EN_TRAITEMENT
    lot.save(update_fields=["stade", "updated_at"])
    return traitement


def effectifs_traitement(traitement):
    lignes = list(
        traitement.lignes_hapas.select_related("hapa").order_by("hapa_id")
    )
    if not lignes:
        return []

    # Effectif du lot du traitement (et non du hapa, qu'un autre lot a pu occuper depuis).
    effectifs = {
        ligne["id_hapa"]: ligne["effectif"]
        for ligne in effectifs_lot(traitement.lot_id)
        if ligne["id_bassin"] == traitement.bassin_id
    }
    return [
        {
            "id_hapa": ligne.hapa_id,
            "nom_hapa": ligne.hapa.nom,
            "effectif_initial": ligne.effectif_initial,
            "effectif_actuel": effectifs.get(ligne.hapa_id, 0),
            "effectif_final": ligne.effectif_final,
        }
        for ligne in lignes
    ]


def _effectifs_finaux(bassin_id, espece, lignes, date_cloture):
    """Effectif final de chaque hapa, lu dans le registre à la date de clôture.

    Refusé si un hapa compte plus de poissons qu'à l'ouverture.
    """
    effectifs = effectifs_par_hapa(bassin_id, a_la_date=date_cloture)
    effectifs_final = {}
    for ligne in lignes:
        courant = effectifs.get((ligne.hapa_id, espece), 0)
        if courant > ligne.effectif_initial:
            raise ValidationError({
                "effectif_final": (
                    f"L’effectif calculé du hapa {ligne.hapa.nom} ({courant}) "
                    f"dépasse son effectif initial ({ligne.effectif_initial})."
                )
            })
        effectifs_final[ligne.pk] = courant
    return effectifs_final


def _verifier_date_cloture(traitement, lignes, espece, date_cloture):
    """Date de clôture : ni future, ni avant l'ouverture, ni avant un mouvement des hapas."""
    if date_cloture > timezone.localdate():
        raise ValidationError({
            "date_cloture": "La date de clôture ne peut pas être dans le futur."
        })
    if date_cloture < traitement.date_ouverture:
        raise ValidationError({
            "date_cloture": (
                "La date de clôture ne peut pas précéder l'ouverture du traitement "
                f"({traitement.date_ouverture.isoformat()})."
            )
        })
    if MouvementEffectif.objects.filter(
        bassin_id=traitement.bassin_id,
        hapa_id__in=[ligne.hapa_id for ligne in lignes],
        espece=espece,
        date_evenement__gt=date_cloture,
    ).exists():
        raise ValidationError({
            "date_cloture": (
                "Des mouvements des hapas du traitement sont datés après cette "
                "date : la clôture ne peut pas être antérieure."
            )
        })


def preparer_cloture_traitement(traitement, date_cloture=None):
    """Résumé de la clôture à la date donnée (défaut : aujourd'hui) ; rien n'est écrit."""
    lot = traitement.lot
    date_cloture = date_cloture or timezone.localdate()
    lignes = list(traitement.lignes_hapas.select_related("hapa").order_by("hapa_id"))
    effectif_final = None
    raison = None
    if traitement.statut == Traitement.Statut.CLOTUREE:
        # Clôture figée (éventuellement antidatée) : on montre la vraie date et l'effectif figé.
        raison = "Ce traitement est déjà clôturé."
        date_cloture = traitement.date_cloture or date_cloture
        effectif_final = traitement.effectif_final
    elif not lignes:
        raison = "Traitement sans hapas : supprimez-le et recréez-le."
    else:
        try:
            _verifier_date_cloture(traitement, lignes, lot.espece, date_cloture)
            effectif_final = sum(
                _effectifs_finaux(traitement.bassin_id, lot.espece, lignes, date_cloture).values()
            )
        except ValidationError as exc:
            raison = " ".join(str(message) for message in exc.detail.values())
    morts_et_pertes = (
        traitement.effectif_initial - effectif_final if effectif_final is not None else None
    )
    return {
        "traitement": traitement,
        "date_cloture": date_cloture,
        "duree_jours": (date_cloture - traitement.date_ouverture).days,
        "effectif_final": effectif_final,
        "morts_et_pertes": morts_et_pertes,
        "taux_survie": (
            round(effectif_final * 100 / traitement.effectif_initial, 2)
            if effectif_final is not None and traitement.effectif_initial
            else None
        ),
        "cloturable": raison is None,
        "raison_refus": raison,
    }


@transaction.atomic
def cloturer_traitement(traitement_id, date_cloture=None):
    """Calcule puis fige les effectifs du traitement à la date de clôture (défaut : aujourd'hui)."""
    try:
        traitement = Traitement.objects.select_for_update().get(
            pk=traitement_id
        )
    except Traitement.DoesNotExist as exc:
        raise NotFound("Traitement introuvable.") from exc

    if traitement.statut == Traitement.Statut.CLOTUREE:
        raise ValidationError({"detail": "Ce traitement est déjà clôturé."})

    lot = Lot.objects.select_for_update().get(pk=traitement.lot_id)
    bassin = Bassin.objects.select_for_update().get(pk=traitement.bassin_id)
    date_cloture = date_cloture or timezone.localdate()
    lignes = list(
        TraitementHapa.objects.select_for_update()
        .filter(traitement=traitement)
        .select_related("hapa")
        .order_by("hapa_id")
    )

    if not lignes:
        raise ValidationError({
            "hapas": "Traitement sans hapas : supprimez-le et recréez-le."
        })

    list(
        Hapa.objects.select_for_update()
        .filter(pk__in=[ligne.hapa_id for ligne in lignes])
        .order_by("pk")
    )
    _verifier_date_cloture(traitement, lignes, lot.espece, date_cloture)
    effectifs_final = _effectifs_finaux(bassin.pk, lot.espece, lignes, date_cloture)
    effectif_final = sum(effectifs_final.values())

    for ligne in lignes:
        ligne.effectif_final = effectifs_final[ligne.pk]
        ligne.save(update_fields=["effectif_final"])

    traitement.effectif_final = effectif_final
    traitement.date_cloture = date_cloture
    traitement.statut = Traitement.Statut.CLOTUREE
    traitement.save(update_fields=[
        "effectif_final",
        "date_cloture",
        "statut",
        "updated_at",
    ])
    for ligne in lignes:
        bloquer_hapa(
            ligne.hapa,
            traitement,
            "Traitement clôturé : transfert en attente",
        )
    return traitement


@transaction.atomic
def supprimer_traitement(traitement_id):
    """Annule les entrées du traitement puis remet son lot à l’état CREEE."""
    try:
        traitement = Traitement.objects.select_for_update().get(
            pk=traitement_id
        )
    except Traitement.DoesNotExist as exc:
        raise NotFound("Traitement introuvable.") from exc

    lot = Lot.objects.select_for_update().get(pk=traitement.lot_id)

    if hasattr(lot, "mise_en_stock"):
        raise ValidationError({
            "detail": (
                "Ce traitement ne peut pas être supprimé, car le lot "
                "possède déjà une mise en stock."
            )
        })

    lignes = list(
        TraitementHapa.objects.select_for_update()
        .filter(traitement=traitement)
        .order_by("hapa_id")
    )
    bassin = Bassin.objects.select_for_update().get(pk=traitement.bassin_id)
    if lignes:
        list(
            Hapa.objects.select_for_update()
            .filter(pk__in=[ligne.hapa_id for ligne in lignes])
            .order_by("pk")
        )
    mouvements = MouvementEffectif.objects.filter(bassin=bassin)
    if lignes:
        mouvements = mouvements.filter(
            hapa_id__in=[ligne.hapa_id for ligne in lignes]
        )
    else:
        mouvements = mouvements.filter(hapa__isnull=True)

    content_type = ContentType.objects.get_for_model(Traitement)
    mouvements_a_supprimer = (
        mouvements
        .exclude(type_mouvement=MouvementEffectif.TypeMouvement.ANNULATION)
        .filter(annulations_associees__isnull=True)
        .exclude(
            operation_source_content_type=content_type,
            operation_source_object_id=traitement.pk,
            type_mouvement=MouvementEffectif.TypeMouvement.ENTREE,
        )
    )
    if mouvements_a_supprimer.exists():
        raise ValidationError({
            "detail": (
                "Ce traitement ne peut pas être supprimé, car un mouvement "
                "non annulé existe sur le bassin ou ses hapas."
            )
        })

    # TODO: refuser aussi s'il existe des distributions de provende (étape provende).
    entrees = MouvementEffectif.objects.filter(
        operation_source_content_type=content_type,
        operation_source_object_id=traitement.pk,
        type_mouvement=MouvementEffectif.TypeMouvement.ENTREE,
        annulations_associees__isnull=True,
    )
    for mouvement in entrees:
        annuler_mouvement(
            mouvement.pk,
            motif_annulation="Suppression du traitement",
            saisi_par=traitement.utilisateur,
        )

    try:
        lever_blocages(traitement)
        TraitementHapa.objects.filter(traitement=traitement).delete()
        traitement.delete()
    except ProtectedError as exc:
        raise ValidationError({
            "detail": (
                "Ce traitement est référencé par d'autres données "
                "et ne peut pas être supprimé."
            )
        }) from exc

    lot.stade = Lot.Stade.CREEE
    lot.save(update_fields=["stade", "updated_at"])
