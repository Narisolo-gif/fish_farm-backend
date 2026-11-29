
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from rest_framework.exceptions import NotFound, ValidationError

from apps.bassins.models import Bassin, Hapa
from apps.effectifs.calculs import effectif_vivant, effectifs_par_hapa, lots_presents_dans_hapa
from apps.effectifs.models import MouvementEffectif
from apps.effectifs.services import (
    _verifier_hapa,
    annuler_mouvement,
    bloquer_hapa,
    enregistrer_mouvement_operation,
    lever_blocages,
    operation_a_mouvements,
)
from apps.lots.models import Lot
from apps.traitement.models import Traitement, TraitementHapa

from .models import MiseEnStock, MiseEnStockHapa


def _verifier_date_mise_en_stock(date_mise_en_stock):
    if timezone.localtime(date_mise_en_stock).date() > timezone.localdate():
        raise ValidationError({
            "date_mise_en_stock": (
                "La date de mise en stock ne peut pas être dans le futur."
            )
        })


def _verifier_bassin_stock(bassin):
    """Vérifie que le bassin de destination peut recevoir le lot."""
    if bassin.statut != Bassin.Statut.ACTIF:
        raise ValidationError({
            "id_bassin": "Le bassin sélectionné est inactif."
        })

    if bassin.categorie != Bassin.Categorie.STOCKS:
        raise ValidationError({
            "id_bassin": "Le bassin doit être de catégorie STOCKS."
        })


def _verifier_justification(lot, effectif_entrant, justification):
    """Exige une justification lorsqu'un écart doit être expliqué."""
    traitement = getattr(lot, "traitement", None)

    if traitement is not None:
        if traitement.statut != Traitement.Statut.CLOTUREE:
            raise ValidationError({
                "id_lot": (
                    "Le traitement doit être clôturé avant la mise en stock."
                )
            })

        # Un traitement clôturé doit disposer de son effectif final.
        if traitement.effectif_final is None:
            raise ValidationError({
                "id_lot": "L'effectif final du traitement est manquant."
            })

        ecart = effectif_entrant - traitement.effectif_final
    else:
        # Pour un lot sans traitement, la référence est la quantité initiale.
        ecart = effectif_entrant - lot.quantite_initiale

    if ecart != 0 and not (justification or "").strip():
        raise ValidationError({
            "justification_ecart": (
                "Une justification est obligatoire en cas d'écart d'effectif."
            )
        })


def _verifier_effectif_entrant(lot, effectif_entrant):
    """
    Vérifie que l'effectif entrant ne dépasse jamais
    l'effectif de référence autorisé pour ce lot.
    """
    traitement = getattr(lot, "traitement", None)

    if traitement is not None:
        # Un lot traité doit avoir un traitement clôturé.
        if traitement.statut != Traitement.Statut.CLOTUREE:
            raise ValidationError({
                "id_lot": "Le traitement doit être clôturé avant la mise en stock."
            })

        # Impossible de valider un effectif sans effectif final connu.
        if traitement.effectif_final is None:
            raise ValidationError({
                "effectif_entrant": (
                    "L'effectif final du traitement doit être renseigné."
                )
            })

        effectif_reference = traitement.effectif_final

    else:
        # Sans traitement, la référence est la quantité initiale du lot.
        effectif_reference = lot.quantite_initiale

    # Une justification d'écart ne permet jamais de dépasser la référence.
    if effectif_entrant > effectif_reference:
        raise ValidationError({
            "effectif_entrant": (
                f"L'effectif entrant ({effectif_entrant}) ne peut pas "
                f"dépasser l'effectif de référence ({effectif_reference})."
            )
        })

def finalite_depuis_destinations(destinations):
    """Finalité du lot déduite des destinations de ses hapas."""
    destinations = set(destinations)
    if destinations == {MiseEnStockHapa.Destination.GROSSISSEMENT}:
        return MiseEnStock.Finalite.GROSSISSEMENT
    if destinations == {MiseEnStockHapa.Destination.VENTE}:
        return MiseEnStock.Finalite.VENTE
    return MiseEnStock.Finalite.MIXTE


def _completer_destinations(lignes_hapas, finalite):
    """Destination de chaque ligne ; à défaut, la finalité du lot (ancien corps).

    Renvoie la finalité calculée ; refuse une finalité qui contredit les lignes.
    """
    if finalite is not None and finalite not in MiseEnStock.Finalite.values:
        raise ValidationError({"finalite": "La finalité doit être valide."})
    for ligne in lignes_hapas:
        if not ligne.get("destination"):
            if finalite in MiseEnStockHapa.Destination.values:
                ligne["destination"] = finalite
            else:
                raise ValidationError({
                    "hapas": (
                        "Choisissez la destination (grossissement ou vente) "
                        "de chaque hapa."
                    )
                })
    calculee = finalite_depuis_destinations(
        ligne["destination"] for ligne in lignes_hapas
    )
    if finalite is not None and finalite != calculee:
        raise ValidationError({
            "finalite": (
                "La finalité ne correspond pas aux destinations des hapas "
                f"(attendu : {MiseEnStock.Finalite(calculee).label})."
            )
        })
    return calculee


def _destination_du_lot_dans_hapa(lot_id, hapa_id, finalite_du_lot):
    """Destination d'un lot déjà présent dans un hapa (sa ligne de mise en stock)."""
    destination = (
        MiseEnStockHapa.objects.filter(mise_en_stock__lot_id=lot_id, hapa_id=hapa_id)
        .values_list("destination", flat=True)
        .first()
    )
    if destination is None and finalite_du_lot in MiseEnStockHapa.Destination.values:
        return finalite_du_lot
    return destination


@transaction.atomic
def creer_mise_en_stock(validated_data, utilisateur):
    """Enregistre l'entrée en stock, avec une destination par hapa.

    Le lot passe à EN_STOCK, ou à CLOTUREE s'il part entièrement à la vente
    (plus de suivi biologique).
    """
    validated_data = dict(validated_data)
    validated_data.pop("hapa", None)
    finalite_demandee = validated_data.pop("finalite", None) or None
    lignes_hapas = validated_data.pop("lignes_hapas", None)
    finalite = (
        _completer_destinations(lignes_hapas, finalite_demandee)
        if lignes_hapas
        else finalite_demandee
    )
    effectif_client = validated_data.pop("effectif_entrant", None)
    date_mise_en_stock = (
        validated_data.get("date_mise_en_stock") or timezone.now()
    )
    _verifier_date_mise_en_stock(date_mise_en_stock)
    date_evenement = timezone.localtime(date_mise_en_stock).date()

    # Le verrou empêche deux opérations concurrentes sur le même lot.
    lot = Lot.objects.select_for_update().get(
        pk=validated_data["lot"].pk
    )

    # La relation OneToOne protège aussi contre les doublons en base.
    if MiseEnStock.objects.filter(lot=lot).exists():
        raise ValidationError({
            "id_lot": "Ce lot possède déjà une mise en stock."
        })

    # Un lot clôturé ne doit pas revenir dans le circuit de mise en stock.
    if lot.stade not in [
        Lot.Stade.CREEE,
        Lot.Stade.EN_TRAITEMENT,
    ]:
        raise ValidationError({
            "id_lot": (
                f"Le lot ne peut pas être mis en stock depuis le stade "
                f"{lot.get_stade_display()}."
            )
        })

    # Si le lot a un traitement, celui-ci doit être clôturé.
    traitement = getattr(lot, "traitement", None)
    if traitement is not None and traitement.statut != Traitement.Statut.CLOTUREE:
        raise ValidationError({
            "id_lot": "Le traitement doit être clôturé avant la mise en stock."
        })
    if (
        traitement is not None
        and traitement.date_cloture is not None
        and date_evenement < traitement.date_cloture
    ):
        raise ValidationError({
            "date_mise_en_stock": (
                "La mise en stock ne peut pas précéder la clôture du traitement "
                f"({traitement.date_cloture.isoformat()})."
            )
        })
    lignes_traitement = []
    if traitement is not None:
        lignes_traitement = list(
            TraitementHapa.objects.select_for_update()
            .filter(traitement=traitement)
            .select_related("hapa")
            .order_by("hapa_id")
        )
        if not lignes_traitement:
            raise ValidationError({
                "hapas": (
                    "Traitement sans hapas : supprimez-le et recréez-le."
                )
            })

    bassin = validated_data["bassin"]
    _verifier_bassin_stock(bassin)
    hapas_actifs = Hapa.objects.filter(
        bassin=bassin,
        actif=True,
        statut=Hapa.Statut.ACTIF,
    ).exists()
    if not hapas_actifs:
        raise ValidationError({
            "hapas": (
                "Aucun hapa actif dans le bassin de stock : "
                "créez d'abord des hapas."
            )
        })
    if not lignes_hapas:
        raise ValidationError({
            "hapas": "Les hapas et leurs effectifs entrants sont obligatoires."
        })

    hapa_ids = [ligne["hapa"].pk for ligne in lignes_hapas]
    if len(hapa_ids) != len(set(hapa_ids)):
        raise ValidationError({"hapas": "Un hapa ne peut être indiqué qu'une seule fois."})
    hapas = list(
        Hapa.objects.select_for_update()
        .filter(pk__in=sorted(hapa_ids))
        .order_by("pk")
    )
    hapas_by_id = {hapa.pk: hapa for hapa in hapas}
    if len(hapas_by_id) != len(hapa_ids):
        raise ValidationError({"hapas": "Un ou plusieurs hapas sont introuvables."})
    effectifs_existants = effectifs_par_hapa(bassin.pk)
    for ligne in lignes_hapas:
        hapa = hapas_by_id[ligne["hapa"].pk]
        ligne["hapa"] = hapa
        _verifier_hapa(bassin, hapa, champ="hapas")
        if ligne["effectif_entrant"] <= 0:
            raise ValidationError({
                "hapas": "L'effectif entrant de chaque hapa doit être positif."
            })
        if hapa.bassin_id != bassin.pk:
            raise ValidationError({
                "hapas": "Chaque hapa doit appartenir au bassin de stock."
            })
        if any(
            espece_existante != lot.espece and effectif > 0
            for (hapa_id, espece_existante), effectif
            in effectifs_existants.items()
            if hapa_id == hapa.pk
        ):
            raise ValidationError({
                "hapas": "Un hapa ne peut contenir qu'une seule espèce."
            })

    # Lots réellement présents (rejeu du registre : pas de reliquat d'un lot
    # parti après des morts), avec leur finalité de stock.
    presents = [
        (hapa_id, lot_id)
        for hapa_id in sorted(hapa_ids)
        for lot_id in lots_presents_dans_hapa(hapa_id, a_la_date=date_evenement)
    ]
    infos_lots = {
        ligne["pk"]: ligne
        for ligne in Lot.objects.filter(pk__in={lot_id for _, lot_id in presents})
        .values("pk", "reference", "mise_en_stock__finalite")
    }
    mouvements_lots = [
        {
            "hapa_id": hapa_id,
            "lot_origine_id": lot_id,
            "lot_origine__mise_en_stock__finalite": infos_lots[lot_id]["mise_en_stock__finalite"],
        }
        for hapa_id, lot_id in presents
    ]
    destination_par_hapa = {
        ligne["hapa"].pk: ligne["destination"] for ligne in lignes_hapas
    }
    # Mélange jugé hapa par hapa, sur la destination de chaque lot présent.
    for mouvement in mouvements_lots:
        hapa = hapas_by_id[mouvement["hapa_id"]]
        destination = destination_par_hapa[hapa.pk]
        destination_existante = _destination_du_lot_dans_hapa(
            mouvement["lot_origine_id"],
            hapa.pk,
            mouvement["lot_origine__mise_en_stock__finalite"],
        )
        if destination_existante is None:
            raise ValidationError({
                "hapas": (
                    f"Le hapa {hapa.nom} contient déjà un lot sans finalité."
                )
            })
        if destination_existante != destination:
            libelle_finalite = MiseEnStockHapa.Destination(destination_existante).label
            raise ValidationError({
                "hapas": (
                    f"Le hapa {hapa.nom} contient déjà un lot de finalité "
                    f"{libelle_finalite}."
                )
            })
        # Un hapa destiné au grossissement contient le lot seul :
        # la sortie vers le grossissement transfère tout le contenu du hapa.
        if (
            destination == MiseEnStockHapa.Destination.GROSSISSEMENT
            and mouvement["lot_origine_id"] != lot.pk
        ):
            reference = infos_lots[mouvement["lot_origine_id"]]["reference"]
            raise ValidationError({
                "hapas": (
                    f"Le hapa {hapa.nom} contient déjà le lot {reference} : "
                    "un lot destiné au grossissement ne peut pas être mélangé "
                    "avec un autre lot."
                )
            })

    effectif = sum(ligne["effectif_entrant"] for ligne in lignes_hapas)
    if effectif_client is not None and effectif_client != effectif:
        raise ValidationError({
            "effectif_entrant": "L'effectif entrant doit égaler la somme des lignes hapas."
        })

    justification = validated_data.get("justification_ecart", "")

    _verifier_effectif_entrant(lot, effectif)
    _verifier_justification(lot, effectif, justification)

    # Les champs d'identité et le total sont contrôlés côté serveur.
    validated_data["lot"] = lot
    validated_data["utilisateur"] = utilisateur
    validated_data["effectif_entrant"] = effectif
    validated_data["finalite"] = finalite

    mise_en_stock = MiseEnStock.objects.create(**validated_data)
    MiseEnStockHapa.objects.bulk_create([
        MiseEnStockHapa(
            mise_en_stock=mise_en_stock,
            hapa=ligne["hapa"],
            effectif_entrant=ligne["effectif_entrant"],
            destination=ligne["destination"],
        )
        for ligne in lignes_hapas
    ])

    if traitement is not None:
        for ligne in lignes_traitement:
            courant = effectif_vivant(
                traitement.bassin_id,
                lot.espece,
                a_la_date=date_evenement,
                hapa_id=ligne.hapa_id,
            )
            if courant != ligne.effectif_final:
                raise ValidationError({
                    "hapas": (
                        "L'effectif du hapa de traitement a été modifié "
                        "après la clôture."
                    )
                })
            enregistrer_mouvement_operation(
                operation=mise_en_stock,
                bassin=traitement.bassin,
                hapa=ligne.hapa,
                espece=lot.espece,
                type_mouvement=MouvementEffectif.TypeMouvement.SORTIE,
                quantite=ligne.effectif_final,
                date_evenement=date_evenement,
                saisi_par=utilisateur,
                lot_origine=lot,
            )
        lever_blocages(traitement)

    for ligne in lignes_hapas:
        enregistrer_mouvement_operation(
            operation=mise_en_stock,
            bassin=bassin,
            hapa=ligne["hapa"],
            espece=lot.espece,
            type_mouvement=MouvementEffectif.TypeMouvement.ENTREE,
            quantite=ligne["effectif_entrant"],
            date_evenement=date_evenement,
            saisi_par=utilisateur,
            lot_origine=lot,
        )

    # Le changement de stade et la création sont dans la même transaction.
    # Un lot 100 % vente reste EN_STOCK : sa clôture est manuelle (cloturer_lot_vente).
    lot.stade = Lot.Stade.EN_STOCK
    lot.save(update_fields=["stade", "updated_at"])

    return mise_en_stock


def preparer_cloture_vente(mise_en_stock):
    """Aperçu de la clôture manuelle d'un lot 100 % vente ; rien n'est écrit.

    La clôture n'est possible que si tous les poissons du lot ont quitté ses
    hapas « vente » (vendus, ou morts saisis en mortalité).
    """
    from apps.effectifs.services import apercu_sortie_vente

    lot = mise_en_stock.lot
    lignes = [
        {"id_hapa": ligne["hapa"].pk, "nom_hapa": ligne["hapa"].nom, "effectif": ligne["effectif"]}
        for ligne in apercu_sortie_vente(lot, timezone.localdate())
    ]
    restant = sum(ligne["effectif"] for ligne in lignes)
    raison = None
    if mise_en_stock.finalite != MiseEnStock.Finalite.VENTE:
        raison = (
            "Seul un lot entièrement destiné à la vente se clôture ici ; un lot "
            "avec des hapas grossissement se clôture avec son lot de grossissement."
        )
    elif lot.stade != Lot.Stade.EN_STOCK:
        raison = f"Le lot est au stade {lot.get_stade_display()} : il ne peut pas être clôturé."
    elif restant > 0:
        raison = (
            f"Il reste {restant} poissons dans les hapas vente : vendez-les ou "
            "saisissez les mortalités avant de clôturer."
        )
    return {
        "id_mise_en_stock": mise_en_stock.pk,
        "id_lot": lot.pk,
        "reference_lot": lot.reference,
        "stade": lot.stade,
        "finalite": mise_en_stock.finalite,
        "lignes": lignes,
        "effectif_restant": restant,
        "cloturable": raison is None,
        "raison_refus": raison,
    }


@transaction.atomic
def cloturer_lot_vente(mise_en_stock_id):
    """Clôture manuelle d'un lot 100 % vente dont les hapas vente sont vides.

    Aucun mouvement : le lot passe seulement à CLOTUREE.
    """
    mise_en_stock = MiseEnStock.objects.select_related("lot").get(pk=mise_en_stock_id)
    lot = Lot.objects.select_for_update().get(pk=mise_en_stock.lot_id)
    mise_en_stock.lot = lot
    apercu = preparer_cloture_vente(mise_en_stock)
    if not apercu["cloturable"]:
        raise ValidationError({"id_lot": apercu["raison_refus"]})
    lot.stade = Lot.Stade.CLOTUREE
    lot.save(update_fields=["stade", "updated_at"])
    return lot


@transaction.atomic
def modifier_mise_en_stock(mise_en_stock_id, validated_data):
    """Modifie une mise en stock sans changer son lot de rattachement."""

    try:
        mise = MiseEnStock.objects.select_for_update().get(
            pk=mise_en_stock_id
        )
    except MiseEnStock.DoesNotExist as exc:
        raise NotFound("Mise en stock introuvable.") from exc

    # Le verrou du lot protège également son cycle de vie.
    lot = Lot.objects.select_for_update().get(pk=mise.lot_id)

    if operation_a_mouvements(mise):
        raise ValidationError({
            "detail": (
                "Une mise en stock référencée par le registre ne peut pas "
                "être modifiée."
            )
        })

    if lot.stade != Lot.Stade.EN_STOCK:
        raise ValidationError({
            "detail": "Cette mise en stock ne peut plus être modifiée."
        })

    bassin = validated_data.get("bassin", mise.bassin)
    effectif = validated_data.get(
        "effectif_entrant",
        mise.effectif_entrant,
    )
    justification = validated_data.get(
        "justification_ecart",
        mise.justification_ecart,
    )
    date_mise_en_stock = validated_data.get(
        "date_mise_en_stock",
        mise.date_mise_en_stock,
    )
    _verifier_date_mise_en_stock(date_mise_en_stock)
    _verifier_bassin_stock(bassin)
    _verifier_justification(lot, effectif, justification)

    # Seuls les champs modifiables sont appliqués.
    for champ in (
        "bassin",
        "effectif_entrant",
        "date_mise_en_stock",
        "justification_ecart",
        "observation",
    ):
        if champ in validated_data:
            setattr(mise, champ, validated_data[champ])

    mise.save()
    return mise


@transaction.atomic
def supprimer_mise_en_stock(mise_en_stock_id):
    """Supprime l'opération et rétablit le stade antérieur du lot."""

    try:
        mise = MiseEnStock.objects.select_for_update().get(
            pk=mise_en_stock_id
        )
    except MiseEnStock.DoesNotExist as exc:
        raise NotFound("Mise en stock introuvable.") from exc

    lot = Lot.objects.select_for_update().get(pk=mise.lot_id)

    # Ne pas réinitialiser un lot qui a déjà progressé au-delà du stock.
    if lot.stade != Lot.Stade.EN_STOCK:
        raise ValidationError({
            "detail": (
                "La mise en stock ne peut pas être supprimée : "
                "le lot n'est plus au stade EN_STOCK."
            )
        })

    mouvements = MouvementEffectif.objects.filter(
        operation_source_content_type=ContentType.objects.get_for_model(mise),
        operation_source_object_id=mise.pk,
        type_mouvement__in=[
            MouvementEffectif.TypeMouvement.ENTREE,
            MouvementEffectif.TypeMouvement.SORTIE,
        ],
    )
    lignes_hapas = list(mise.lignes_hapas.all())
    if lignes_hapas:
        mouvement_stock = MouvementEffectif.objects.filter(
            bassin_id=mise.bassin_id,
            hapa_id__in=[ligne.hapa_id for ligne in lignes_hapas],
            annule_mouvement__isnull=True,
            annulations_associees__isnull=True,
        ).exclude(type_mouvement=MouvementEffectif.TypeMouvement.ANNULATION)
    else:
        mouvement_stock = MouvementEffectif.objects.filter(
            bassin_id=mise.bassin_id,
            hapa__isnull=True,
            annule_mouvement__isnull=True,
            annulations_associees__isnull=True,
        ).exclude(type_mouvement=MouvementEffectif.TypeMouvement.ANNULATION)
    mouvement_stock = mouvement_stock.exclude(
        operation_source_content_type=ContentType.objects.get_for_model(mise),
        operation_source_object_id=mise.pk,
        type_mouvement=MouvementEffectif.TypeMouvement.ENTREE,
    )
    if mouvement_stock.exists():
        raise ValidationError({
            "detail": (
                "La mise en stock ne peut pas être supprimée après un autre "
                "mouvement sur les hapas concernés."
            )
        })

    # TODO: refuser aussi s'il existe des distributions de provende (étape provende)
    # NB: outil de nettoyage de test
    for mouvement in mouvements.filter(
        annule_mouvement__isnull=True,
        annulations_associees__isnull=True,
    ).order_by("id"):
        annuler_mouvement(
            mouvement.pk,
            motif_annulation="Suppression de la mise en stock",
            saisi_par=mise.utilisateur,
        )

    traitement = getattr(lot, "traitement", None)
    if (
        traitement is not None
        and traitement.statut == Traitement.Statut.CLOTUREE
    ):
        for ligne in traitement.lignes_hapas.select_related("hapa").all():
            bloquer_hapa(
                ligne.hapa,
                traitement,
                "Traitement clôturé : transfert en attente",
            )

    try:
        mise.lignes_hapas.all().delete()
        mise.delete()
    except ProtectedError as exc:
        raise ValidationError({
            "detail": (
                "Cette mise en stock est référencée par d'autres données "
                "et ne peut pas être supprimée."
            )
        }) from exc

    # Le lot revient à l'étape qu'il occupait avant la mise en stock.
    lot.stade = (
        Lot.Stade.EN_TRAITEMENT
        if traitement is not None
        else Lot.Stade.CREEE
    )
    lot.save(update_fields=["stade", "updated_at"])
