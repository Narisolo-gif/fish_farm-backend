from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import ExpressionWrapper, F, IntegerField, Q, Sum
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from apps.bassins.models import Bassin, Hapa
from apps.effectifs.calculs import (
    CHAMPS_REJEU,
    effectifs_du_bassin,
    effectifs_par_hapa,
    lots_presents_dans_hapa,
    rejouer_compartiment,
)
from apps.effectifs.models import MouvementEffectif

from .calculs import MAX_JOURS_PERIODE, jours_periode, repartir_par_jour
from .models import ConsommationProvende, Provende, TypeProvende
from .signals import distribution_avant_annulation, distribution_avant_enregistrement

# Seuls ces bassins sont organisés en hapas ; ailleurs, la distribution peut cibler le bassin entier.
CATEGORIES_HAPA_OBLIGATOIRE = {
    Bassin.Categorie.TRAITEMENT,
    Bassin.Categorie.STOCKS,
}


def _verifier_hapa_distribution(bassin, hapa):
    """Valide la cible hapa d'une distribution et retourne le hapa verrouillé."""
    if hapa is None:
        if bassin.categorie not in CATEGORIES_HAPA_OBLIGATOIRE:
            return None
        if not Hapa.objects.filter(
            bassin=bassin,
            actif=True,
            statut=Hapa.Statut.ACTIF,
        ).exists():
            raise ValidationError({
                "id_hapa": "Aucun hapa actif dans ce bassin : créez d'abord des hapas."
            })
        raise ValidationError({
            "id_hapa": "Un hapa est obligatoire pour ce bassin."
        })

    try:
        hapa = Hapa.objects.select_for_update().get(pk=hapa.pk)
    except Hapa.DoesNotExist as exc:
        raise ValidationError({"id_hapa": "Hapa introuvable."}) from exc
    if hapa.bassin_id != bassin.pk:
        raise ValidationError({
            "id_hapa": "Le hapa doit appartenir au bassin indiqué."
        })
    if not hapa.actif or hapa.statut != Hapa.Statut.ACTIF:
        raise ValidationError({"id_hapa": "Le hapa sélectionné est inactif."})
    return hapa


@transaction.atomic
def creer_type_provende(validated_data):
    """Crée un type de provende dans une transaction."""

    return TypeProvende.objects.create(**validated_data)


@transaction.atomic
def creer_provende(validated_data):
    """Crée une provende dans une transaction."""

    return Provende.objects.create(**validated_data)


def _date_distribution_de_fin(date_fin):
    """Date-heure stockée pour la fin d'une période : maintenant si c'est aujourd'hui, sinon 23:59."""
    if date_fin >= timezone.localdate():
        return timezone.localtime().replace(second=0, microsecond=0)
    return timezone.make_aware(
        datetime.combine(date_fin, time(23, 59)),
        timezone.get_current_timezone(),
    )


def _verifier_type_provende(bassin, provende):
    """La provende « Traitement » ne s'applique qu'en bassin de traitement, et seule."""
    est_traitement = provende.type_provende.type == TypeProvende.Type.TRAITEMENT
    if bassin.categorie == Bassin.Categorie.TRAITEMENT and not est_traitement:
        raise ValidationError({
            "id_provende": "Un bassin de traitement ne reçoit que la provende de type Traitement."
        })
    if bassin.categorie != Bassin.Categorie.TRAITEMENT and est_traitement:
        raise ValidationError({
            "id_provende": "La provende de type Traitement ne s'utilise qu'en bassin de traitement."
        })


def _effectif_cible(bassin, hapa, jour):
    if hapa is not None:
        return sum(
            effectif
            for (hapa_id, _), effectif in effectifs_par_hapa(bassin.pk, a_la_date=jour).items()
            if hapa_id == hapa.pk
        )
    return sum(effectifs_du_bassin(bassin.pk, a_la_date=jour).values())


def _verifier_poissons_et_lot(bassin, hapa, date_debut, date_fin):
    """Poissons vivants au début et à la fin ; pour un hapa, mêmes lots toute la période."""
    champ = "id_hapa" if hapa is not None else "id_bassin"
    for jour in {date_debut, date_fin}:
        if _effectif_cible(bassin, hapa, jour) <= 0:
            raise ValidationError({
                champ: (
                    "Aucun poisson vivant n’est enregistré dans cette cible "
                    f"le {jour.isoformat()}."
                )
            })
    if hapa is None:
        return
    lots = _lots_par_jour_dans_hapa(hapa, date_debut, date_fin)
    pendant = {frozenset(presents) for jour, presents in lots.items() if jour >= date_debut}
    veille = lots.get(date_debut - timedelta(days=1))
    # Un lot sorti et un autre entré le jour même du début : la période mélangerait deux lots.
    change_au_debut = bool(veille) and veille != lots[date_debut]
    if len(pendant) > 1 or change_au_debut:
        raise ValidationError({
            "id_hapa": (
                f"Le lot du hapa {hapa.nom} a changé pendant la période : "
                "saisissez une période par lot."
            )
        })


def _lots_par_jour_dans_hapa(hapa, date_debut, date_fin):
    """{jour: lots présents en fin de journée} aux jours utiles de la période.

    Jours utiles : début, fin, chaque jour de mouvement de la période, et la veille
    du début quand un mouvement tombe le jour du début. Une requête par
    compartiment (bassin, espèce), puis rejeu en mémoire (rejouer_compartiment).
    """
    mouvements = list(
        MouvementEffectif.objects.filter(hapa_id=hapa.pk, date_evenement__lte=date_fin)
        .order_by("date_evenement", "id")
        .values(*CHAMPS_REJEU, "bassin_id", "espece", "date_evenement")
    )
    jours = {date_debut, date_fin}
    jours.update(m["date_evenement"] for m in mouvements if date_debut < m["date_evenement"] <= date_fin)
    if any(m["date_evenement"] == date_debut for m in mouvements):
        jours.add(date_debut - timedelta(days=1))
    compartiments = {}
    for mouvement in mouvements:
        compartiments.setdefault((mouvement["bassin_id"], mouvement["espece"]), []).append(mouvement)
    resultat = {}
    for jour in sorted(jours):
        presents = set()
        for liste in compartiments.values():
            soldes, _ = rejouer_compartiment([m for m in liste if m["date_evenement"] <= jour])
            presents.update(soldes)
        resultat[jour] = frozenset(presents)
    return resultat


def _verifier_chevauchement(bassin, hapa, provende, date_debut, date_fin, cle):
    existantes = ConsommationProvende.objects.filter(
        bassin=bassin,
        provende=provende,
        statut=ConsommationProvende.Statut.VALIDE,
        date_distribution__date__gte=date_debut,
    ).filter(
        Q(date_debut__lte=date_fin)
        | Q(date_debut__isnull=True, date_distribution__date__lte=date_fin)
    )
    existantes = existantes.filter(hapa=hapa) if hapa is not None else existantes.filter(hapa__isnull=True)
    existante = existantes.first()
    if existante is not None:
        debut, fin = jours_periode(existante)
        cible = f"le hapa {hapa.nom}" if hapa is not None else "ce bassin"
        raise ValidationError({
            cle: (
                f"Une saisie de cette provende couvre déjà {cible} du "
                f"{debut.isoformat()} au {fin.isoformat()} : les périodes ne "
                "peuvent pas se chevaucher."
            )
        })


@transaction.atomic
def enregistrer_periode(
    *,
    bassin,
    provende,
    date_debut,
    date_fin,
    lignes,
    utilisateur,
    observation="",
    date_distribution=None,
    cle_dates="date_debut",
):
    """Provende réellement donnée sur une période, une ligne par hapa (ou pour le bassin).

    `lignes` : [{"hapa": Hapa | None, "quantite_kg": Decimal}]. Toutes les lignes
    sont écrites dans la même transaction, ou aucune.
    """
    bassin = Bassin.objects.select_for_update().get(pk=bassin.pk)
    if bassin.statut != Bassin.Statut.ACTIF:
        raise ValidationError({"id_bassin": "Le bassin sélectionné est inactif."})

    aujourdhui = timezone.localdate()
    if date_fin > aujourdhui:
        raise ValidationError({"date_fin": "La fin de la période ne peut pas être dans le futur."})
    if date_debut > date_fin:
        raise ValidationError({"date_fin": "La fin de la période ne peut pas précéder son début."})
    if (date_fin - date_debut).days + 1 > MAX_JOURS_PERIODE:
        raise ValidationError({
            "date_fin": f"Une période ne peut pas dépasser {MAX_JOURS_PERIODE} jours."
        })
    if date_debut < provende.date_creation:
        raise ValidationError({
            "id_provende": (
                "La distribution ne peut pas précéder la date de création "
                "de la provende."
            )
        })
    _verifier_type_provende(bassin, provende)

    if not lignes:
        raise ValidationError({"lignes": "Indiquez au moins une quantité."})
    if bassin.categorie not in CATEGORIES_HAPA_OBLIGATOIRE and len(lignes) > 1:
        raise ValidationError({"lignes": "Ce bassin n'a pas de hapa : une seule quantité pour le bassin."})
    hapa_ids = [ligne["hapa"].pk for ligne in lignes if ligne.get("hapa") is not None]
    if len(hapa_ids) != len(set(hapa_ids)):
        raise ValidationError({"lignes": "Un hapa ne peut être indiqué qu'une seule fois."})

    # 1. Cibles et quantités bien formées.
    cibles = []
    for ligne in lignes:
        hapa = _verifier_hapa_distribution(bassin, ligne.get("hapa"))
        quantite_kg = Decimal(ligne["quantite_kg"])
        if quantite_kg < 0:
            raise ValidationError({"quantite_kg": "La quantité ne peut pas être négative."})
        cibles.append((hapa, quantite_kg))

    # 2. Règles des domaines de production (lot clôturé figé, lot en cours) :
    # la raison la plus parlante d'un refus, avant le chevauchement.
    distribution_avant_enregistrement.send(
        sender=ConsommationProvende,
        bassin=bassin,
        date_locale=date_fin,
        date_debut=date_debut,
        date_fin=date_fin,
    )

    # 3. Poissons présents, lot constant, pas de chevauchement.
    for hapa, _ in cibles:
        _verifier_poissons_et_lot(bassin, hapa, date_debut, date_fin)
        _verifier_chevauchement(bassin, hapa, provende, date_debut, date_fin, cle_dates)

    fin = date_distribution or _date_distribution_de_fin(date_fin)
    return [
        ConsommationProvende.objects.create(
            bassin=bassin,
            hapa=hapa,
            provende=provende,
            date_debut=date_debut,
            date_distribution=fin,
            quantite_kg=quantite_kg,
            observation=observation or "",
            utilisateur=utilisateur,
        )
        for hapa, quantite_kg in cibles
    ]


def enregistrer_distribution(validated_data, utilisateur):
    """Ancienne saisie (une distribution datée) : une période d'un seul jour.

    Conservée pour la compatibilité (collection Postman, simulation, frontend
    actuel). Une seule saisie par jour, cible et provende.
    """
    date_distribution = validated_data.get("date_distribution") or timezone.now()
    if timezone.is_naive(date_distribution):
        date_distribution = timezone.make_aware(
            date_distribution,
            timezone.get_current_timezone(),
        )
    date_distribution = date_distribution.replace(second=0, microsecond=0)
    if date_distribution > timezone.now():
        raise ValidationError({
            "date_distribution": "La date et l’heure ne peuvent pas être dans le futur."
        })
    jour = timezone.localtime(date_distribution).date()
    try:
        (distribution,) = enregistrer_periode(
            bassin=validated_data["bassin"],
            provende=validated_data["provende"],
            date_debut=jour,
            date_fin=jour,
            lignes=[{"hapa": validated_data.get("hapa"), "quantite_kg": validated_data["quantite_kg"]}],
            utilisateur=utilisateur,
            observation=validated_data.get("observation", ""),
            date_distribution=date_distribution,
            cle_dates="date_distribution",
        )
    except ValidationError as exc:
        # Les erreurs de dates d'une période d'un jour portent sur la date de distribution.
        detail = exc.detail
        if isinstance(detail, dict) and set(detail) & {"date_debut", "date_fin"}:
            raise ValidationError({
                "date_distribution": detail.get("date_fin") or detail.get("date_debut")
            }) from exc
        raise
    return distribution


@transaction.atomic
def annuler_distribution(distribution_id, motif, utilisateur):
    distribution = (
        ConsommationProvende.objects
        .select_for_update()
        .get(pk=distribution_id)
    )
    if distribution.statut != ConsommationProvende.Statut.VALIDE:
        raise ValidationError({
            "detail": "Seule une distribution valide peut être annulée."
        })
    if not motif or not motif.strip():
        raise ValidationError({
            "motif": "Le motif d’annulation est obligatoire."
        })

    Bassin.objects.select_for_update().get(pk=distribution.bassin_id)
    if distribution.hapa_id is not None:
        Hapa.objects.select_for_update().get(pk=distribution.hapa_id)
    distribution_avant_annulation.send(
        sender=ConsommationProvende,
        distribution=distribution,
    )

    distribution.statut = ConsommationProvende.Statut.ANNULEE
    distribution.motif_annulation = motif.strip()
    distribution.annulee_par = utilisateur
    distribution.annulee_le = timezone.now()
    distribution.save(update_fields=[
        "statut",
        "motif_annulation",
        "annulee_par",
        "annulee_le",
    ])
    return distribution


def saisies_touchant(bassin_id, date_min, date_max):
    """Saisies valides du bassin dont la période touche [date_min, date_max]."""
    return ConsommationProvende.objects.filter(
        bassin_id=bassin_id,
        statut=ConsommationProvende.Statut.VALIDE,
        date_distribution__date__gte=date_min,
    ).filter(
        Q(date_debut__lte=date_max)
        | Q(date_debut__isnull=True, date_distribution__date__lte=date_max)
    )


def total_journalier(bassin_id, date_min: date, date_max: date, hapa_id=None):
    """Total jour par jour (périodes réparties à parts égales), détaillé par type."""
    saisies = saisies_touchant(bassin_id, date_min, date_max).select_related("provende__type_provende")
    if hapa_id is not None:
        saisies = saisies.filter(hapa_id=hapa_id)

    labels = dict(TypeProvende.Type.choices)
    jours = {}
    for saisie in saisies:
        debut, fin = jours_periode(saisie)
        type_code = saisie.provende.type_provende.type
        for jour, kg in repartir_par_jour(debut, fin, saisie.quantite_kg).items():
            if not date_min <= jour <= date_max:
                continue
            total = jours.setdefault(jour, {
                "date": jour,
                "total_kg": Decimal("0.000"),
                "nombre_distributions": 0,
                "par_type": {},
            })
            total["total_kg"] += kg
            total["nombre_distributions"] += 1
            detail = total["par_type"].setdefault(type_code, {
                "type_provende": labels.get(type_code, type_code),
                "total_kg": Decimal("0.000"),
                "nombre_distributions": 0,
            })
            detail["total_kg"] += kg
            detail["nombre_distributions"] += 1

    resultats = []
    for jour in sorted(jours):
        total = jours[jour]
        par_type = total.pop("par_type")
        total["detail_par_type"] = [par_type[code] for code in sorted(par_type)]
        resultats.append(total)
    return resultats


def jours_manquants(bassin_id, date_min: date, date_max: date, hapa_id=None):
    nombre_jours = (date_max - date_min).days + 1
    if nombre_jours <= 0:
        raise ValidationError({
            "date_max": "La date de fin doit être égale ou postérieure à la date de début."
        })
    if nombre_jours > 366:
        raise ValidationError({
            "date_max": "La période ne peut pas dépasser 366 jours."
        })

    bassin = Bassin.objects.get(pk=bassin_id)
    hapa_obligatoire = bassin.categorie in CATEGORIES_HAPA_OBLIGATOIRE
    if hapa_id is not None:
        cible = Hapa.objects.filter(
            pk=hapa_id,
            bassin_id=bassin_id,
            actif=True,
            statut=Hapa.Statut.ACTIF,
        ).first()
        if cible is None:
            raise ValidationError({"hapa": "Hapa actif introuvable dans ce bassin."})
        cibles_hapas = [cible]
    elif hapa_obligatoire:
        cibles_hapas = list(
            Hapa.objects.filter(
                bassin_id=bassin_id,
                actif=True,
                statut=Hapa.Statut.ACTIF,
            ).order_by("pk")
        )
    else:
        cibles_hapas = []

    par_hapa = hapa_obligatoire or hapa_id is not None
    if par_hapa:
        cibles_ids = [hapa.pk for hapa in cibles_hapas]
        initial = effectifs_par_hapa(
            bassin_id,
            a_la_date=date_min - timedelta(days=1),
        )
        effectifs = {
            hapa.pk: {
                espece: effectif
                for (id_hapa, espece), effectif in initial.items()
                if id_hapa == hapa.pk
            }
            for hapa in cibles_hapas
        }
        changements = {}
        mouvements = (
            MouvementEffectif.objects
            .filter(
                bassin_id=bassin_id,
                hapa_id__in=cibles_ids,
                date_evenement__gte=date_min,
                date_evenement__lte=date_max,
            )
            .annotate(
                contribution=ExpressionWrapper(
                    F("sens") * F("quantite"),
                    output_field=IntegerField(),
                )
            )
            .values("date_evenement", "hapa_id", "espece")
            .annotate(variation=Sum("contribution"))
        )
        for mouvement in mouvements:
            jour_cibles = changements.setdefault(
                mouvement["date_evenement"],
                {},
            )
            jour_especes = jour_cibles.setdefault(mouvement["hapa_id"], {})
            jour_especes[mouvement["espece"]] = mouvement["variation"] or 0
    else:
        cibles_ids = []
        effectifs = {
            None: effectifs_du_bassin(
                bassin_id,
                a_la_date=date_min - timedelta(days=1),
            )
        }
        changements = {}
        mouvements = (
            MouvementEffectif.objects
            .filter(
                bassin_id=bassin_id,
                date_evenement__gte=date_min,
                date_evenement__lte=date_max,
            )
            .annotate(
                contribution=ExpressionWrapper(
                    F("sens") * F("quantite"),
                    output_field=IntegerField(),
                )
            )
            .values("date_evenement", "espece")
            .annotate(variation=Sum("contribution"))
        )
        for mouvement in mouvements:
            changements.setdefault(mouvement["date_evenement"], {})[
                mouvement["espece"]
            ] = mouvement["variation"] or 0

    # Un jour est couvert s'il appartient à la période d'une saisie valide (retour 4).
    saisies = saisies_touchant(bassin_id, date_min, date_max)
    saisies = saisies.filter(hapa_id__in=cibles_ids) if par_hapa else saisies.filter(hapa__isnull=True)
    jours_avec_distribution = set()
    for saisie in saisies:
        debut, fin = jours_periode(saisie)
        jour_couvert = max(debut, date_min)
        while jour_couvert <= min(fin, date_max):
            jours_avec_distribution.add((saisie.hapa_id, jour_couvert) if par_hapa else jour_couvert)
            jour_couvert += timedelta(days=1)

    resultats = {cible: [] for cible in (cibles_ids if par_hapa else [None])}
    jour = date_min
    while jour <= date_max:
        changements_du_jour = changements.get(jour, {})
        for cible in resultats:
            variations = (
                changements_du_jour.get(cible, {})
                if par_hapa
                else changements_du_jour
            )
            for espece, variation in variations.items():
                effectifs[cible][espece] = (
                    effectifs[cible].get(espece, 0) + variation
                )
            a_distribution = (
                (cible, jour) in jours_avec_distribution
                if par_hapa
                else jour in jours_avec_distribution
            )
            if sum(effectifs[cible].values()) > 0 and not a_distribution:
                resultats[cible].append(jour)
        jour += timedelta(days=1)

    if hapa_id is not None:
        return resultats[hapa_id]
    if par_hapa:
        noms = {hapa.pk: hapa.nom for hapa in cibles_hapas}
        return [
            {
                "id_hapa": cible,
                "nom_hapa": noms[cible],
                "jours_manquants": jours,
            }
            for cible, jours in resultats.items()
        ]
    return resultats[None]

def _ouverture_du_stade(lot):
    """Date d'ouverture du stade en cours du lot, ou None (lot clôturé, sans stade suivi)."""
    from apps.effectifs.models import SortieStock
    from apps.lots.models import Lot

    if lot.stade == Lot.Stade.EN_TRAITEMENT:
        traitement = getattr(lot, "traitement", None)
        return traitement.date_ouverture if traitement is not None else None
    if lot.stade == Lot.Stade.EN_STOCK:
        mise_en_stock = getattr(lot, "mise_en_stock", None)
        return timezone.localtime(mise_en_stock.date_mise_en_stock).date() if mise_en_stock else None
    if lot.stade == Lot.Stade.EN_GROSSISSEMENT:
        sortie = (
            SortieStock.objects.filter(
                lot=lot, statut=SortieStock.Statut.VALIDEE, type_sortie=SortieStock.TypeSortie.GROSSISSEMENT,
            )
            .order_by("-date_sortie")
            .first()
        )
        return timezone.localtime(sortie.date_sortie).date() if sortie else None
    return None


def _lots_de_la_cible(bassin, hapa):
    from apps.effectifs.calculs import lots_presents
    from apps.lots.models import Lot

    if hapa is not None:
        ids = set(lots_presents_dans_hapa(hapa.pk))
    else:
        ids = set()
        for espece in effectifs_du_bassin(bassin.pk):
            ids.update(lots_presents(bassin.pk, None, espece))
    return list(
        Lot.objects.filter(pk__in=ids).select_related("traitement", "mise_en_stock").order_by("pk")
    )


def cumul_par_cible(bassin):
    """Total de provende donné depuis l'ouverture du stade du lot présent, par cible.

    Une cible est un hapa (bassins à hapas) ou le bassin entier. Une saisie
    dont la période se termine après l'ouverture compte en entier. Bassin
    partagé par plusieurs lots : `partage` = True, ouverture la plus ancienne.
    """
    if bassin.categorie in CATEGORIES_HAPA_OBLIGATOIRE:
        cibles = list(
            Hapa.objects.filter(bassin=bassin, actif=True, statut=Hapa.Statut.ACTIF).order_by("pk")
        )
    else:
        cibles = [None]

    resultats = []
    total_bassin = Decimal("0.000")
    for hapa in cibles:
        lots = _lots_de_la_cible(bassin, hapa)
        ouvertures = [jour for jour in (_ouverture_du_stade(lot) for lot in lots) if jour is not None]
        ouverture = min(ouvertures) if ouvertures else None
        saisies = ConsommationProvende.objects.filter(
            bassin=bassin, statut=ConsommationProvende.Statut.VALIDE,
        )
        saisies = saisies.filter(hapa=hapa) if hapa is not None else saisies.filter(hapa__isnull=True)
        total = None
        derniere = None
        if ouverture is not None:
            retenues = [s for s in saisies if jours_periode(s)[1] >= ouverture]
            total = sum((s.quantite_kg for s in retenues), Decimal("0.000"))
            derniere = max((jours_periode(s)[1] for s in retenues), default=None)
            total_bassin += total
        resultats.append({
            "id_hapa": hapa.pk if hapa is not None else None,
            "nom_hapa": hapa.nom if hapa is not None else None,
            "lot": (
                {"id": lots[0].pk, "reference": lots[0].reference, "stade": lots[0].stade}
                if len(lots) == 1
                else None
            ),
            "partage": len(lots) > 1,
            "date_ouverture_stade": ouverture,
            "total_kg": total,
            "derniere_saisie": derniere,
        })
    return {"id_bassin": bassin.pk, "total_kg": total_bassin, "cibles": resultats}
