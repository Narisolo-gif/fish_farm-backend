"""Agrégats du contexte d'élevage transmis au service IA (fonctions pures).

Aucun accès à la base ni import Django, comme `calculs.py` : les fonctions
reçoivent des valeurs simples (lues par `contexte_ia.py`) et renvoient des
agrégats. Le manuel impose que SEULS DES AGRÉGATS quittent la plateforme :
aucune ligne individuelle, aucun texte libre, aucune identité.

Règles communes :
- chaque agrégat porte sa période (`date_debut`, `date_fin`) ;
- une donnée absente vaut None (null en JSON), jamais 0 ; les compteurs de
  saisies (`nombre_mesures`, `jours_avec_saisie`…) disent si elle est fiable.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from .calculs import AUBE, ammoniac_toxique, moment_mesure


# Fenêtre des agrégats : les 7 jours qui finissent à la date de référence
# (même durée que la persistance des alertes de mortalité).
FENETRE_CONTEXTE_JOURS = 7
# Nombre de points de croissance transmis (dernières pesées valides).
POINTS_TENDANCE = 3


def _arrondir(valeur, decimales=2):
    return Decimal(valeur).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


def periode_contexte(date_entree, date_fin, jours=FENETRE_CONTEXTE_JOURS):
    """(date_debut, date_fin) : `jours` jours finissant à `date_fin`, coupés à la mise en place."""
    date_debut = max(date_fin - timedelta(days=jours - 1), date_entree)
    return min(date_debut, date_fin), date_fin


def statistiques(valeurs):
    """{min, moyenne, max, nombre} des valeurs présentes ; None partout si aucune."""
    presentes = [Decimal(v) for v in valeurs if v is not None]
    if not presentes:
        return {"min": None, "moyenne": None, "max": None, "nombre": 0}
    return {
        "min": min(presentes),
        "moyenne": _arrondir(sum(presentes) / len(presentes)),
        "max": max(presentes),
        "nombre": len(presentes),
    }


def agregat_bassin(*, reference, categorie, capacite_poissons, effectifs_par_espece, autres_lots):
    """Bassin du lot : capacité (en poissons), occupation, espèces et autres lots présents.

    `effectifs_par_espece` : {espèce: effectif vivant} du registre (tout le
    bassin) ; `autres_lots` : [{"code", "espece"}] des autres lots actifs.
    """
    presentes = {espece: n for espece, n in effectifs_par_espece.items() if n > 0}
    total = sum(presentes.values())
    return {
        "reference": reference,
        "categorie": categorie,
        "capacite_poissons": capacite_poissons,
        "effectif_vivant_total": total,
        "taux_occupation_pct": (
            _arrondir(Decimal(total) * 100 / capacite_poissons) if capacite_poissons else None
        ),
        "especes_presentes": sorted(presentes),
        "bassin_mixte": len(presentes) > 1,
        "autres_lots": [
            {"code": lot["code"], "espece": lot["espece"]} for lot in autres_lots
        ],
    }


def agregat_eau(mesures, periode):
    """Qualité de l'eau sur la période.

    `mesures` : `calculs.MesureEau` de la période, ordre chronologique, heure
    locale. Seules les dernières valeurs de pH et d'azote sont transmises
    (avec l'horodatage de leur mesure), jamais la liste des mesures.
    """
    date_debut, date_fin = periode
    aube = [m for m in mesures if moment_mesure(m.date_heure) == AUBE and m.oxygene is not None]
    plus_basse_aube = min(aube, key=lambda m: m.oxygene, default=None)
    derniere = mesures[-1] if mesures else None
    return {
        "date_debut": date_debut,
        "date_fin": date_fin,
        "nombre_mesures": len(mesures),
        "oxygene_mg_l": statistiques(m.oxygene for m in mesures),
        "temperature_eau_c": statistiques(m.temperature_eau for m in mesures),
        "oxygene_aube_min": {
            "valeur_mg_l": plus_basse_aube.oxygene if plus_basse_aube else None,
            "date_heure_mesure": plus_basse_aube.date_heure if plus_basse_aube else None,
            "nombre_mesures_aube": len(aube),
        },
        "derniere_mesure": None if derniere is None else {
            "date_heure_mesure": derniere.date_heure,
            "ph": derniere.ph,
            "ammoniac_mg_l": derniere.ammoniac,
            "ammoniac_toxique_estime_mg_l": ammoniac_toxique(
                derniere.ammoniac, derniere.ph, derniere.temperature_eau
            ),
            "nitrite_mg_l": derniere.nitrite,
            "nitrate_mg_l": derniere.nitrate,
        },
    }


def agregat_alimentation(distributions, periode, *, bassin_mixte):
    """Provende distribuée dans le bassin sur la période (distributions annulées exclues).

    `distributions` : [(jour local, type de provende, quantité kg[, id de saisie])].
    Retour 4 : une saisie couvre une période, répartie jour par jour ; elle
    donne une entrée par jour et compte une seule fois dans `nombre_distributions`.
    La provende est saisie par bassin : dans un bassin mixte, elle n'est pas
    attribuable à un lot (`perimetre` = BASSIN, `bassin_mixte` = True).
    """
    date_debut, date_fin = periode
    jours = {entree[0] for entree in distributions}
    total = sum((Decimal(entree[2]) for entree in distributions), Decimal(0))
    saisies = {entree[3] if len(entree) > 3 else rang for rang, entree in enumerate(distributions)}
    return {
        "date_debut": date_debut,
        "date_fin": date_fin,
        "perimetre": "BASSIN",
        "bassin_mixte": bassin_mixte,
        "nombre_distributions": len(saisies),
        "types_provende": sorted({entree[1] for entree in distributions}),
        "quantite_totale_kg": total if distributions else None,
        "jours_nourris": len(jours),
        "moyenne_kg_par_jour_nourri": _arrondir(total / len(jours)) if jours else None,
    }


def _repartition(evenements, total):
    """[(libellé, quantité)] → liste triée (quantité décroissante) et quantité sans libellé."""
    par_libelle = {}
    for libelle, quantite in evenements:
        par_libelle[libelle] = par_libelle.get(libelle, 0) + quantite
    repartition = [
        {"libelle": libelle, "quantite": quantite}
        for libelle, quantite in sorted(par_libelle.items(), key=lambda e: (-e[1], e[0]))
    ]
    ventile = sum(par_libelle.values())
    return repartition, (max(0, total - ventile) if total is not None else None)


def _bloc_effectif(par_jour, evenements, cle_repartition, cle_sans):
    total = sum(par_jour.values()) if par_jour else None
    repartition, sans = _repartition(evenements, total)
    return {
        "total": total,
        "jours_avec_saisie": len(par_jour),
        cle_repartition: repartition,
        cle_sans: sans,
    }


def agregat_mortalite_pertes(*, morts_par_jour, pertes_par_jour, causes, categories, periode):
    """Morts et pertes du lot sur la période.

    Totaux : registre (mouvements MORTALITE et PERTE non annulés, mêmes
    chiffres que l'alerte de mortalité) ; `{jour: quantité}`, seuls les jours
    saisis y figurent. Répartition : événements valides liés à ces mouvements,
    `causes` / `categories` = [(libellé, quantité)]. Un mouvement sans
    événement compte dans `sans_cause` / `sans_categorie`. Aucune saisie sur la
    période : total None (inconnu), jamais 0.
    """
    date_debut, date_fin = periode
    return {
        "date_debut": date_debut,
        "date_fin": date_fin,
        "morts": _bloc_effectif(morts_par_jour, causes, "par_cause", "sans_cause"),
        "pertes": _bloc_effectif(pertes_par_jour, categories, "par_categorie", "sans_categorie"),
    }


def tendance_croissance(series, points=POINTS_TENDANCE):
    """Derniers points de la série du suivi : date, jour de cycle, poids moyen, GMQ."""
    retenus = series[-points:]
    return {
        "date_debut": retenus[0]["date"] if retenus else None,
        "date_fin": retenus[-1]["date"] if retenus else None,
        "nombre_pesees_valides": len(series),
        "points": [
            {
                "date": point["date"],
                "jour_de_cycle": point["jour_de_cycle"],
                "poids_moyen_g": point["poids_moyen"],
                "gmq_periode": point["gmq_periode"],
            }
            for point in retenus
        ],
    }
