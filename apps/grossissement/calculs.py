"""Calculs purs des indicateurs de grossissement.

Aucun accès à la base ni import Django : les fonctions reçoivent des valeurs
simples et renvoient des Decimal. L'arrondi au demi supérieur n'est appliqué
qu'au résultat final, jamais aux valeurs intermédiaires. Les valeurs non
calculables valent None, jamais zéro.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Callable, Optional

from apps.monitoring.seuils import niveau_atteint

from .alertes import (
    ATTENTION,
    CRITIQUE,
    GRAVITE as GRAVITE_NIVEAU,
    PROVISOIRE,
    construire_alerte,
    trier_par_gravite,
)


ZERO = Decimal("0")
MILLE = Decimal("1000")

# Constantes métier du suivi : seules valeurs à modifier pour changer le
# calendrier, le seuil de vente ou la tolérance de retard.
PREMIERES_ECHEANCES_JOURS = (30, 60)
INTERVALLE_PESEE_JOURS = 15
TOLERANCE_RETARD_PESEE_JOURS = 0
# Poids moyen de vente (g) par espèce : seuil de fin de cycle, exigé à la
# dernière pesée pour clôturer. Seuil CARPE à faire valider par l'exploitant.
SEUIL_POIDS_VENTE_G = {"TILAPIA": 250, "CARPE": 300}
# Traçabilité de ces deux seuils dans les alertes (format commun du catalogue).
SEUIL_TOLERANCE_RETARD = {
    "statut": PROVISOIRE,
    "source": "Règle interne du calendrier des pesées (TOLERANCE_RETARD_PESEE_JOURS)",
}
SEUIL_VENTE = {
    "statut": PROVISOIRE,
    "source": "Seuil de vente à confirmer par l'exploitation (SEUIL_POIDS_VENTE_G)",
}


def seuil_poids_vente(espece):
    return SEUIL_POIDS_VENTE_G[espece]


def _arrondir(valeur, decimales):
    return Decimal(valeur).quantize(
        Decimal(1).scaleb(-decimales),
        rounding=ROUND_HALF_UP,
    )


def _biomasse_exacte(effectif_vivant, poids_moyen_g):
    """Biomasse en kg sans arrondi, pour les calculs intermédiaires."""
    return Decimal(effectif_vivant) * Decimal(poids_moyen_g) / MILLE


def biomasse_kg(effectif_vivant, poids_moyen_g):
    """Biomasse vivante en kg, arrondie à 3 décimales."""
    return _arrondir(_biomasse_exacte(effectif_vivant, poids_moyen_g), 3)


def gmq(poids_moyen_debut, poids_moyen_fin, nombre_jours):
    """Gain moyen quotidien (g/j par poisson), arrondi à 2 décimales.

    None si la période ne compte aucun jour. Un résultat négatif est valide.
    """
    if nombre_jours is None or nombre_jours <= 0:
        return None
    return _arrondir(
        (Decimal(poids_moyen_fin) - Decimal(poids_moyen_debut))
        / Decimal(nombre_jours),
        2,
    )


def ic(provende_kg, biomasse_debut_kg, biomasse_fin_kg):
    """Indice de consommation, arrondi à 2 décimales.

    None si le gain de biomasse est nul ou négatif, ou si aucune provende
    n'a été distribuée (indicateur non interprétable).
    """
    provende = Decimal(provende_kg)
    gain = Decimal(biomasse_fin_kg) - Decimal(biomasse_debut_kg)
    if gain <= 0 or provende == 0:
        return None
    return _arrondir(provende / gain, 2)


def repartir_provende(quantite_kg, biomasses_reference):
    """Répartit une quantité (kg) au prorata des biomasses de référence.

    Chaque part est arrondie à 3 décimales, sauf celle du lot de plus grande
    biomasse (à égalité : le plus petit identifiant), qui reçoit le reste :
    la somme des parts est exactement égale à la quantité. Si la somme des
    biomasses est nulle, rien n'est alloué.
    """
    quantite = Decimal(quantite_kg)
    biomasses = {
        lot_id: Decimal(biomasse)
        for lot_id, biomasse in biomasses_reference.items()
    }
    total = sum(biomasses.values(), ZERO)
    if total <= 0:
        return {}
    principal = min(biomasses, key=lambda lot_id: (-biomasses[lot_id], lot_id))
    parts = {
        lot_id: _arrondir(quantite * biomasse / total, 3)
        for lot_id, biomasse in biomasses.items()
        if lot_id != principal
    }
    parts[principal] = quantite - sum(parts.values(), ZERO)
    return parts


def taille_echantillon_cible(effectif, pourcentage):
    """Nombre de poissons à peser : arrondi supérieur de pourcentage × effectif / 100, minimum 1."""
    cible = (
        Decimal(effectif) * Decimal(pourcentage) / Decimal(100)
    ).to_integral_value(rounding=ROUND_CEILING)
    return max(1, int(cible))


def poids_moyen_echantillon(poids_total_g, nombre_poissons):
    """Poids moyen (g) d'un échantillon, arrondi au demi supérieur à 2 décimales."""
    return _arrondir(Decimal(poids_total_g) / Decimal(nombre_poissons), 2)


def echantillon_conforme(nombre_poissons_peses, taille_cible):
    """Vrai si l'échantillon atteint la taille cible."""
    return nombre_poissons_peses >= taille_cible


def pourcentage_reel_echantillon(nombre_poissons_peses, effectif_vivant):
    """Part réellement pesée de l'effectif vivant (%), arrondie à 2 décimales."""
    return _arrondir(
        Decimal(nombre_poissons_peses) * Decimal(100) / Decimal(effectif_vivant),
        2,
    )


# --- Calendrier des pesées, seuil et alertes (information, jamais bloquant) --

def jour_echeance(rang):
    """Jour de cycle de la n-ième pesée prévue : J30, J60, puis tous les 15 jours."""
    if rang <= len(PREMIERES_ECHEANCES_JOURS):
        return PREMIERES_ECHEANCES_JOURS[rang - 1]
    return (
        PREMIERES_ECHEANCES_JOURS[-1]
        + (rang - len(PREMIERES_ECHEANCES_JOURS)) * INTERVALLE_PESEE_JOURS
    )


def date_echeance(date_entree, rang):
    return date_entree + timedelta(days=jour_echeance(rang))


def etat_calendrier(
    date_entree,
    date_reference,
    date_derniere_pesee=None,
    tolerance_jours=TOLERANCE_RETARD_PESEE_JOURS,
):
    """Position du lot dans le calendrier des pesées, sans limite de durée.

    - `etape_courante` : 1 avant J30, 2 de J30 à J59, 3 de J60 à J74, etc. ;
    - `prochaine_pesee` : première échéance strictement postérieure à la
      dernière pesée réalisée (J30 s'il n'y en a pas) : une échéance sautée
      puis rattrapée ne laisse pas de faux retard ;
    - retard : la date de référence dépasse la date prévue plus la tolérance ;
    - `pesees_prevues` : échéances datées au plus tard de la date de référence.
    """
    age = max(0, (date_reference - date_entree).days)
    etape = 1
    while jour_echeance(etape) <= age:
        etape += 1

    reference = date_derniere_pesee or date_entree
    rang = 1
    while date_echeance(date_entree, rang) <= reference:
        rang += 1
    date_prevue = date_echeance(date_entree, rang)
    en_retard = date_reference > date_prevue + timedelta(days=tolerance_jours)

    pesees_prevues = []
    numero = 1
    while date_echeance(date_entree, numero) <= date_reference:
        pesees_prevues.append({
            "numero": numero,
            "jour_cible": jour_echeance(numero),
            "date_prevue": date_echeance(date_entree, numero),
        })
        numero += 1

    return {
        "etape_courante": etape,
        "prochaine_pesee": {
            "numero": rang,
            "jour_cible": jour_echeance(rang),
            "date_prevue": date_prevue,
            "jours_restants": max(0, (date_prevue - date_reference).days),
            "en_retard": en_retard,
            "jours_de_retard": (
                (date_reference - date_prevue).days if en_retard else 0
            ),
        },
        "pesees_prevues": pesees_prevues,
    }


def etat_seuil(pesees, seuil_g):
    """Seuil de vente, jugé sur la dernière pesée (celle qui permet de clôturer).

    `pesees` : objets ayant `date` et `poids_moyen`, dans un ordre quelconque.
    `date_premiere_pesee_au_seuil` reste un repère historique, même si la
    dernière pesée est retombée sous le seuil.
    """
    triees = sorted(pesees, key=lambda pesee: pesee.date)
    au_seuil = [
        pesee for pesee in triees if Decimal(pesee.poids_moyen) >= Decimal(seuil_g)
    ]
    derniere = triees[-1] if triees else None
    atteint = derniere is not None and Decimal(derniere.poids_moyen) >= Decimal(seuil_g)
    return {
        "atteint": atteint,
        "date_premiere_pesee_au_seuil": au_seuil[0].date if au_seuil else None,
        "pesee_au_seuil": derniere if atteint else None,
    }


def _nombre_fr(valeur):
    """260 -> « 260 », 260.5 -> « 260,5 » (messages destinés à l'affichage)."""
    texte = format(Decimal(valeur).normalize(), "f")
    return texte.replace(".", ",")


def alertes_suivi(
    *,
    actif,
    prochaine_pesee,
    seuil,
    seuil_g,
    tolerance_jours=TOLERANCE_RETARD_PESEE_JOURS,
):
    """Alertes du suivi, calculées à la volée, seulement pour un lot actif.

    Format et définitions : `alertes.CATALOGUE` (même forme pour toutes).
    """
    if not actif:
        return []
    alertes = []
    if prochaine_pesee is not None and prochaine_pesee["en_retard"]:
        date_prevue = prochaine_pesee["date_prevue"]
        alertes.append(construire_alerte(
            "PESEE_EN_RETARD",
            message=(
                f"La pesée prévue le {date_prevue.isoformat()} n'a pas été saisie."
            ),
            seuil={"valeur": tolerance_jours, **SEUIL_TOLERANCE_RETARD},
            valeurs={
                "date_prevue": date_prevue,
                "jours_de_retard": prochaine_pesee["jours_de_retard"],
            },
        ))
    pesee = seuil["pesee_au_seuil"]
    if pesee is not None:
        alertes.append(construire_alerte(
            "POIDS_VENTE_ATTEINT",
            message=(
                f"Le poids moyen a atteint {_nombre_fr(pesee.poids_moyen)} g, "
                f"au-delà du seuil de {seuil_g} g : fin de cycle possible."
            ),
            seuil={"valeur": seuil_g, **SEUIL_VENTE},
            valeurs={"poids_moyen_g": pesee.poids_moyen, "date_pesee": pesee.date},
        ))
    return trier_par_gravite(alertes)


# --- Alertes sur la qualité de l'eau (oxygène, température) ----------------------
#
# Règles d'heure de mesure (rapport « Seuils alerte ferme piscicole Anosy ») :
# l'oxygène est au plus bas à l'aube et au plus haut l'après-midi ; la surface
# est la plus chaude l'après-midi. Heures locales (TIME_ZONE du projet).
AUBE = "AUBE"
APRES_MIDI = "APRES_MIDI"
AUTRE = "AUTRE"
HEURES_AUBE = (time(4, 0), time(7, 0))         # bornes incluses
HEURES_APRES_MIDI = (time(12, 0), time(18, 0))  # [12:00, 18:00[
# Une chaleur critique est confirmée par une mesure prise avant cette heure.
HEURE_LIMITE_CONFIRMATION_CHALEUR = time(12, 0)

LIBELLES_MOMENT = {AUBE: "à l'aube", APRES_MIDI: "l'après-midi", AUTRE: ""}
LIBELLES_SEUIL = {ATTENTION: "d'attention", CRITIQUE: "critique"}


@dataclass(frozen=True)
class MesureEau:
    """Une mesure d'eau du bassin ; `date_heure` en heure locale (aware)."""

    date_heure: datetime
    oxygene: Decimal
    temperature_eau: Decimal
    ammoniac: Optional[Decimal] = None
    nitrite: Optional[Decimal] = None
    nitrate: Optional[Decimal] = None
    ph: Optional[Decimal] = None


def moment_mesure(date_heure):
    heure = date_heure.time()
    if HEURES_AUBE[0] <= heure <= HEURES_AUBE[1]:
        return AUBE
    if HEURES_APRES_MIDI[0] <= heure < HEURES_APRES_MIDI[1]:
        return APRES_MIDI
    return AUTRE


def age_heures(date_heure, instant_reference):
    """Âge de la mesure (heures, 1 décimale), jamais négatif."""
    secondes = max(0, (instant_reference - date_heure).total_seconds())
    return _arrondir(Decimal(secondes) / Decimal(3600), 1)


def _quand(mesure):
    """« à l'aube le 2026-11-26 à 05:40 » (messages destinés à l'affichage)."""
    moment = LIBELLES_MOMENT[moment_mesure(mesure.date_heure)]
    horodatage = f"le {mesure.date_heure:%Y-%m-%d} à {mesure.date_heure:%H:%M}"
    return f"{moment} {horodatage}" if moment else horodatage


def _valeurs_mesure(mesure, instant_reference, groupe, stade):
    return {
        "date_heure_mesure": mesure.date_heure,
        "moment": moment_mesure(mesure.date_heure),
        "age_heures": age_heures(mesure.date_heure, instant_reference),
        "groupe_especes": groupe,
        "stade": stade,
    }


def _evaluer_oxygene(mesure, seuils):
    """(niveau, seuil franchi, niveau relevé ?) pour une mesure, ou None."""
    niveau, seuil = niveau_atteint(mesure.oxygene, seuils)
    if niveau is None:
        return None
    if niveau == ATTENTION and moment_mesure(mesure.date_heure) == APRES_MIDI:
        return CRITIQUE, seuil, True
    return niveau, seuil, False


def alerte_oxygene(mesures, seuils, *, instant_reference, groupe, stade):
    """Alerte OXYGENE_BAS (liste de 0 ou 1 alerte).

    `mesures` : MesureEau du bassin depuis la mise en place, ordre chronologique.
    On juge la dernière mesure et, si elle est d'un autre moment, la dernière
    mesure de l'aube du même jour : une mesure normale l'après-midi n'efface
    pas une alerte de l'aube. La plus grave l'emporte (à égalité : la dernière).
    """
    if not mesures or not seuils:
        return []
    derniere = mesures[-1]
    candidates = [
        mesure for mesure in mesures[:-1]
        if mesure.date_heure.date() == derniere.date_heure.date()
        and moment_mesure(mesure.date_heure) == AUBE
    ][-1:] + [derniere]
    retenue = None
    for mesure in candidates:
        evaluation = _evaluer_oxygene(mesure, seuils)
        if evaluation is None:
            continue
        if retenue is None or GRAVITE_NIVEAU[evaluation[0]] >= GRAVITE_NIVEAU[retenue[1][0]]:
            retenue = (mesure, evaluation)
    if retenue is None:
        return []
    mesure, (niveau, seuil, releve) = retenue
    message = (
        f"Oxygène dissous mesuré à {_nombre_fr(mesure.oxygene)} mg/L {_quand(mesure)}, "
        f"sous le seuil {LIBELLES_SEUIL[seuil.niveau]} de {_nombre_fr(seuil.valeur)} mg/L."
    )
    if releve:
        message += " Niveau relevé à critique : l'oxygène sera plus bas à l'aube."
    return [construire_alerte(
        "OXYGENE_BAS",
        niveau=niveau,
        message=message,
        seuil=seuil.pour_alerte(),
        valeurs={
            "valeur_mg_l": mesure.oxygene,
            **_valeurs_mesure(mesure, instant_reference, groupe, stade),
            "niveau_releve": releve,
        },
    )]


def alertes_temperature(mesures, seuils_haut, seuils_bas, *, instant_reference, groupe, stade):
    """Alertes TEMPERATURE_ELEVEE ou TEMPERATURE_BASSE sur la dernière mesure.

    Chaleur critique confirmée si la mesure précédente est aussi au-dessus du
    seuil critique, ou si la mesure est prise avant midi ; sinon elle reste en
    attention avec `a_confirmer` (la surface est plus chaude l'après-midi).
    Froid : jugé à toute heure.
    """
    if not mesures:
        return []
    derniere = mesures[-1]
    valeurs_mesure = _valeurs_mesure(derniere, instant_reference, groupe, stade)

    niveau, seuil = niveau_atteint(derniere.temperature_eau, seuils_haut)
    if niveau is not None:
        a_confirmer = False
        if niveau == CRITIQUE:
            precedente = mesures[-2] if len(mesures) > 1 else None
            confirmee = (
                derniere.date_heure.time() < HEURE_LIMITE_CONFIRMATION_CHALEUR
                or (precedente is not None and seuil.franchi(precedente.temperature_eau))
            )
            if not confirmee:
                a_confirmer = True
                niveau = ATTENTION
                seuil = seuils_haut.get(ATTENTION, seuil)
        message = (
            f"Température de l'eau mesurée à {_nombre_fr(derniere.temperature_eau)} °C "
            f"{_quand(derniere)}, seuil {LIBELLES_SEUIL[seuil.niveau]} : {seuil.symbole} "
            f"{_nombre_fr(seuil.valeur)} °C."
        )
        if a_confirmer:
            message += " Seuil critique atteint : à confirmer par une seconde mesure."
        return [construire_alerte(
            "TEMPERATURE_ELEVEE",
            niveau=niveau,
            message=message,
            seuil=seuil.pour_alerte(),
            valeurs={
                "valeur_c": derniere.temperature_eau,
                **valeurs_mesure,
                "a_confirmer": a_confirmer,
            },
        )]

    niveau, seuil = niveau_atteint(derniere.temperature_eau, seuils_bas)
    if niveau is None:
        return []
    return [construire_alerte(
        "TEMPERATURE_BASSE",
        niveau=niveau,
        message=(
            f"Température de l'eau mesurée à {_nombre_fr(derniere.temperature_eau)} °C "
            f"{_quand(derniere)}, sous le seuil {LIBELLES_SEUIL[seuil.niveau]} de "
            f"{_nombre_fr(seuil.valeur)} °C."
        ),
        seuil=seuil.pour_alerte(),
        valeurs={"valeur_c": derniere.temperature_eau, **valeurs_mesure, "a_confirmer": False},
    )]


# Composés azotés : (code d'alerte, champ de MesureEau, libellé du message),
# indexés par la règle de SeuilAlerte. Valeurs saisies en mg/L (= ppm).
REGLES_AZOTE = {
    "AMMONIAC": ("AMMONIAC_ELEVE", "ammoniac", "Ammoniac (azote ammoniacal total)"),
    "NITRITE": ("NITRITE_ELEVE", "nitrite", "Nitrite"),
    "NITRATE": ("NITRATE_ELEVE", "nitrate", "Nitrate"),
}


def alertes_azote(mesures, seuils_par_regle, *, instant_reference, groupe, stade):
    """Alertes AMMONIAC_ELEVE, NITRITE_ELEVE et NITRATE_ELEVE sur la dernière mesure.

    `seuils_par_regle` : {"AMMONIAC": {niveau: Seuil}, ...}. Jugé à toute
    heure ; une valeur absente n'est pas jugée (jamais lue comme zéro).
    """
    if not mesures:
        return []
    derniere = mesures[-1]
    alertes = []
    for regle, (code, champ, libelle) in REGLES_AZOTE.items():
        valeur = getattr(derniere, champ)
        if valeur is None:
            continue
        niveau, seuil = niveau_atteint(valeur, seuils_par_regle.get(regle, {}))
        if niveau is None:
            continue
        alertes.append(construire_alerte(
            code,
            niveau=niveau,
            message=(
                f"{libelle} mesuré à {_nombre_fr(valeur)} mg/L {_quand(derniere)}, "
                f"seuil {LIBELLES_SEUIL[seuil.niveau]} : {seuil.symbole} "
                f"{_nombre_fr(seuil.valeur)} mg/L."
            ),
            seuil=seuil.pour_alerte(),
            valeurs={
                "valeur_mg_l": valeur,
                **_valeurs_mesure(derniere, instant_reference, groupe, stade),
            },
        ))
    return alertes


# Ammoniac toxique (NH3 libre) : il n'est pas mesuré, on l'estime à partir de
# l'azote ammoniacal total, du pH et de la température de l'eau de la même
# mesure (Emerson et al. 1975, tables FAO) :
#   pKa = 0,09018 + 2729,92 / T(K) ;  part de NH3 = 1 / (10^(pKa − pH) + 1).
# NH3 est exprimé dans l'unité de l'ammoniac saisi (mg/L).
DECIMALES_NH3 = 4


def part_nh3(ph, temperature_c):
    """Part de l'ammoniac total sous forme toxique NH3 (entre 0 et 1, float)."""
    pka = 0.09018 + 2729.92 / (float(temperature_c) + 273.15)
    return 1 / (10 ** (pka - float(ph)) + 1)


def ammoniac_toxique(ammoniac_total, ph, temperature_c):
    """NH3 estimé (mg/L, Decimal à 4 décimales), ou None si une donnée manque."""
    if ammoniac_total is None or ph is None or temperature_c is None:
        return None
    return _arrondir(
        Decimal(str(float(ammoniac_total) * part_nh3(ph, temperature_c))), DECIMALES_NH3
    )


def alerte_ammoniac_toxique(mesures, seuils, *, instant_reference, groupe, stade):
    """Alerte AMMONIAC_TOXIQUE sur la dernière mesure (liste de 0 ou 1 alerte)."""
    if not mesures or not seuils:
        return []
    derniere = mesures[-1]
    nh3 = ammoniac_toxique(derniere.ammoniac, derniere.ph, derniere.temperature_eau)
    if nh3 is None:
        return []
    niveau, seuil = niveau_atteint(nh3, seuils)
    if niveau is None:
        return []
    part_pct = _arrondir(Decimal(str(part_nh3(derniere.ph, derniere.temperature_eau) * 100)), 2)
    return [construire_alerte(
        "AMMONIAC_TOXIQUE",
        niveau=niveau,
        message=(
            f"Ammoniac toxique (NH3) estimé à {_nombre_fr(nh3)} mg/L {_quand(derniere)} "
            f"(ammoniac total {_nombre_fr(derniere.ammoniac)} mg/L, pH {_nombre_fr(derniere.ph)}, "
            f"eau à {_nombre_fr(derniere.temperature_eau)} °C : {_nombre_fr(part_pct)} % "
            f"sous forme toxique), seuil {LIBELLES_SEUIL[seuil.niveau]} : {seuil.symbole} "
            f"{_nombre_fr(seuil.valeur)} mg/L."
        ),
        seuil=seuil.pour_alerte(),
        valeurs={
            "valeur_mg_l": nh3,
            "ammoniac_total_mg_l": derniere.ammoniac,
            "ph": derniere.ph,
            "temperature_c": derniere.temperature_eau,
            "part_nh3_pct": part_pct,
            **_valeurs_mesure(derniere, instant_reference, groupe, stade),
        },
    )]


# --- Alertes de mortalité --------------------------------------------------------
#
# Dénominateurs (rapport « Seuils alerte ferme piscicole Anosy ») :
# - JOURNALIERE : morts du jour J / effectif au début du jour J ;
# - GLISSANTE : morts des jours J−N+1 à J / effectif au début du jour J−N+1 ;
# - CYCLE : morts depuis la mise en place / effectif initial ;
# - APRES_TRANSFERT : morts du jour de mise en place et des N jours suivants /
#   poissons transférés (effectif initial).
# Seuls les jours saisis comptent : un jour sans saisie n'est jamais « zéro
# mort », il n'est simplement pas jugé (règle journalière).
JOURNALIERE = "JOURNALIERE"
GLISSANTE = "GLISSANTE"
CYCLE = "CYCLE"
APRES_TRANSFERT = "APRES_TRANSFERT"
# Règle de SeuilAlerte de chaque règle de mortalité, dans l'ordre de priorité
# (à niveau égal, la première l'emporte).
REGLES_MORTALITE = {
    JOURNALIERE: "MORTALITE_JOUR",
    GLISSANTE: "MORTALITE_GLISSANTE",
    CYCLE: "MORTALITE_CYCLE",
    APRES_TRANSFERT: "MORTALITE_APRES_TRANSFERT",
}
TYPES_DENOMINATEUR = {
    JOURNALIERE: "effectif_debut_jour",
    GLISSANTE: "effectif_debut_fenetre",
    CYCLE: "nombre_initial",
    APRES_TRANSFERT: "poissons_manipules",
}


@dataclass(frozen=True)
class ConstatMortalite:
    """Une règle franchie : de quoi construire l'alerte sans rien recalculer."""

    regle: str
    niveau: str
    seuil: object
    morts: int
    taux: Decimal  # exact (l'arrondi n'est fait que pour l'affichage)
    date_debut: date
    date_fin: date
    jours_avec_saisie: int
    denominateur: int


def taux_pourcentage(morts, denominateur):
    """Morts / dénominateur × 100 (exact) ; None si le dénominateur est nul."""
    if denominateur <= 0:
        return None
    return Decimal(morts) * 100 / Decimal(denominateur)


def _jours(debut, fin):
    jour = debut
    while jour <= fin:
        yield jour
        jour += timedelta(days=1)


def _constat(regle, seuil, morts_par_jour, debut, fin, denominateur, minimum_morts=0):
    """ConstatMortalite si la période [debut, fin] franchit le seuil, sinon None."""
    jours_saisis = [jour for jour in _jours(debut, fin) if jour in morts_par_jour]
    morts = sum(morts_par_jour[jour] for jour in jours_saisis)
    taux = taux_pourcentage(morts, denominateur)
    if not jours_saisis or taux is None or morts < minimum_morts or not seuil.franchi(taux):
        return None
    return ConstatMortalite(
        regle=regle, niveau=seuil.niveau, seuil=seuil, morts=morts, taux=taux,
        date_debut=debut, date_fin=fin, jours_avec_saisie=len(jours_saisis),
        denominateur=denominateur,
    )


def _jours_de_persistance(seuil, date_entree, date_reference):
    """Jours jugés, du plus récent au plus ancien (le jour de référence seul par défaut)."""
    persistance = seuil.persistance_jours or 1
    premier = max(date_entree, date_reference - timedelta(days=persistance - 1))
    return reversed(list(_jours(premier, date_reference)))


def constats_mortalite(
    *,
    morts_par_jour,
    effectif_fin_du_jour: Callable[[date], int],
    effectif_initial,
    date_entree,
    date_reference,
    seuils,
):
    """Règles de mortalité franchies à la date de référence, une par règle au plus.

    `morts_par_jour` : {jour: morts saisis} depuis la mise en place (jours
    saisis seulement). `effectif_fin_du_jour(jour)` : effectif vivant du lot
    à la fin du jour (registre). `seuils` : {règle SeuilAlerte: {niveau: Seuil}}.
    Pour chaque règle, on garde le niveau le plus grave ; pour la persistance,
    le jour (ou la fenêtre) le plus récent qui franchit ce niveau.
    """
    if date_reference < date_entree:
        return []

    def effectif_debut(jour):
        return effectif_initial if jour <= date_entree else effectif_fin_du_jour(jour - timedelta(days=1))

    def premier_constat(regle, periodes):
        for niveau in (CRITIQUE, ATTENTION):
            seuil = seuils.get(REGLES_MORTALITE[regle], {}).get(niveau)
            if seuil is None:
                continue
            for debut, fin, denominateur, minimum in periodes(seuil):
                constat = _constat(regle, seuil, morts_par_jour, debut, fin, denominateur, minimum)
                if constat is not None:
                    return constat
        return None

    def journaliere(seuil):
        for jour in _jours_de_persistance(seuil, date_entree, date_reference):
            yield jour, jour, effectif_debut(jour), seuil.nombre_minimal or 0

    def glissante(seuil):
        fenetre = seuil.fenetre_jours or 1
        for fin in _jours_de_persistance(seuil, date_entree, date_reference):
            debut = max(date_entree, fin - timedelta(days=fenetre - 1))
            yield debut, fin, effectif_debut(debut), seuil.nombre_minimal or 0

    def cycle(seuil):
        yield date_entree, date_reference, effectif_initial, seuil.nombre_minimal or 0

    def apres_transfert(seuil):
        fin = date_entree + timedelta(days=seuil.fenetre_jours or 0)
        # Visible pendant la fenêtre, puis pendant la persistance éventuelle.
        if date_reference <= fin + timedelta(days=seuil.persistance_jours or 0):
            yield date_entree, min(fin, date_reference), effectif_initial, seuil.nombre_minimal or 0

    periodes_par_regle = {
        JOURNALIERE: journaliere,
        GLISSANTE: glissante,
        CYCLE: cycle,
        APRES_TRANSFERT: apres_transfert,
    }
    constats = (premier_constat(regle, periodes) for regle, periodes in periodes_par_regle.items())
    return [constat for constat in constats if constat is not None]


def _message_mortalite(constat):
    taux = _nombre_fr(_arrondir(constat.taux, 2))
    seuil = (
        f"seuil {LIBELLES_SEUIL[constat.niveau]} : {constat.seuil.symbole} "
        f"{_nombre_fr(constat.seuil.valeur)} %"
    )
    periode = f"du {constat.date_debut.isoformat()} au {constat.date_fin.isoformat()}"
    textes = {
        JOURNALIERE: (
            f"{constat.morts} morts le {constat.date_fin.isoformat()}, soit {taux} % de "
            f"l'effectif au début du jour ({constat.denominateur})"
        ),
        GLISSANTE: (
            f"{constat.morts} morts {periode}, soit {taux} % de l'effectif au début de "
            f"la période ({constat.denominateur})"
        ),
        CYCLE: (
            f"{constat.morts} morts depuis la mise en place le "
            f"{constat.date_debut.isoformat()}, soit {taux} % de l'effectif initial "
            f"({constat.denominateur})"
        ),
        APRES_TRANSFERT: (
            f"{constat.morts} morts {periode} après la mise en place, soit {taux} % des "
            f"poissons transférés ({constat.denominateur})"
        ),
    }
    return f"Mortalité élevée : {textes[constat.regle]} ; {seuil}."


def alerte_mortalite(constats):
    """Alerte MORTALITE_ELEVEE (0 ou 1) : la règle la plus grave, puis la plus prioritaire."""
    if not constats:
        return []
    ordre = list(REGLES_MORTALITE)
    constat = min(
        constats,
        key=lambda c: (-GRAVITE_NIVEAU[c.niveau], ordre.index(c.regle)),
    )
    return [construire_alerte(
        "MORTALITE_ELEVEE",
        niveau=constat.niveau,
        message=_message_mortalite(constat),
        seuil=constat.seuil.pour_alerte(),
        valeurs={
            "regle": constat.regle,
            "morts": constat.morts,
            "taux_pct": _arrondir(constat.taux, 2),
            "date_debut": constat.date_debut,
            "date_fin": constat.date_fin,
            "fenetre_jours": (constat.date_fin - constat.date_debut).days + 1,
            "jours_avec_saisie": constat.jours_avec_saisie,
            "denominateur": {
                "valeur": constat.denominateur,
                "type": TYPES_DENOMINATEUR[constat.regle],
            },
            "nombre_minimal_morts": constat.seuil.nombre_minimal,
        },
    )]


@dataclass(frozen=True)
class PeseeCalcul:
    id: object
    date: date
    effectif_vivant: int
    poids_moyen: Decimal


@dataclass
class LotCalcul:
    id: object
    date_entree: date
    effectif_initial: int
    poids_initial: Optional[Decimal]
    date_cloture: Optional[date] = None
    pesees: list = field(default_factory=list)

    def pesees_triees(self):
        return sorted(self.pesees, key=lambda pesee: pesee.date)

    def poids_reference(self, jour):
        """Dernier poids moyen connu strictement avant le jour, sinon le poids initial."""
        poids = self.poids_initial
        for pesee in self.pesees_triees():
            if pesee.date >= jour:
                break
            poids = pesee.poids_moyen
        return poids


def allouer_provende(
    quantites_par_jour,
    lots,
    effectif_a: Callable[[object, date], int],
):
    """Alloue jour par jour la provende du bassin aux lots présents.

    `quantites_par_jour` : {date locale: quantité totale du jour en kg}.
    `effectif_a(lot_id, jour)` : effectif vivant du lot à ce jour (registre).
    Retourne {lot_id: {jour: part en kg}}.
    """
    allocations = {lot.id: {} for lot in lots}
    for jour in sorted(quantites_par_jour):
        quantite = Decimal(quantites_par_jour[jour])
        if quantite <= 0:
            continue
        references = {}
        for lot in lots:
            if lot.date_entree > jour:
                continue
            if lot.date_cloture is not None and lot.date_cloture < jour:
                continue
            poids = lot.poids_reference(jour)
            if poids is None:
                # Lot ancien sans poids initial ni pesée : référence inconnue.
                continue
            effectif = max(0, effectif_a(lot.id, jour))
            references[lot.id] = _biomasse_exacte(effectif, poids)
        for lot_id, part in repartir_provende(quantite, references).items():
            allocations[lot_id][jour] = part
    return allocations


def calculer_instantanes(lot, parts_par_jour):
    """Instantanés d'indicateurs du lot, une entrée par pesée (ordre chronologique).

    `parts_par_jour` : {jour: part de provende allouée au lot en kg}.
    """
    poids_initial = (
        Decimal(lot.poids_initial) if lot.poids_initial is not None else None
    )
    biomasse_0 = (
        _biomasse_exacte(lot.effectif_initial, poids_initial)
        if poids_initial is not None
        else None
    )
    date_precedente = lot.date_entree
    poids_precedent = poids_initial
    biomasse_precedente = biomasse_0
    provende_cumulee = ZERO
    instantanes = []
    for rang, pesee in enumerate(lot.pesees_triees()):
        if rang == 0:
            dans_periode = lambda jour, fin=pesee.date: lot.date_entree <= jour <= fin
        else:
            dans_periode = (
                lambda jour, debut=date_precedente, fin=pesee.date: debut < jour <= fin
            )
        provende = sum(
            (Decimal(part) for jour, part in parts_par_jour.items() if dans_periode(jour)),
            ZERO,
        )
        provende_cumulee += provende
        poids = Decimal(pesee.poids_moyen)
        biomasse = _biomasse_exacte(pesee.effectif_vivant, poids)
        jour_de_cycle = (pesee.date - lot.date_entree).days
        instantanes.append({
            "pesee_id": pesee.id,
            "effectif_vivant": pesee.effectif_vivant,
            "poids_moyen": poids,
            "biomasse_kg": _arrondir(biomasse, 3),
            "gmq_periode": (
                gmq(poids_precedent, poids, (pesee.date - date_precedente).days)
                if poids_precedent is not None
                else None
            ),
            "gmq_cumule": (
                gmq(poids_initial, poids, jour_de_cycle)
                if poids_initial is not None
                else None
            ),
            "provende_periode_kg": _arrondir(provende, 3),
            "ic_periode": (
                ic(provende, biomasse_precedente, biomasse)
                if biomasse_precedente is not None
                else None
            ),
            "ic_cumule": (
                ic(provende_cumulee, biomasse_0, biomasse)
                if biomasse_0 is not None
                else None
            ),
            "jour_de_cycle": jour_de_cycle,
        })
        date_precedente = pesee.date
        poids_precedent = poids
        biomasse_precedente = biomasse
    return instantanes


# --- Clôture -------------------------------------------------------------------

def ecart_poids_pourcentage(poids_initial, poids_final):
    """Gain relatif du poids moyen (%) : (final − initial) / initial × 100."""
    if poids_initial is None or poids_final is None or Decimal(poids_initial) == 0:
        return None
    return _arrondir(
        (Decimal(poids_final) - Decimal(poids_initial)) * 100 / Decimal(poids_initial),
        2,
    )


def taux_survie(effectif_initial, effectif_final):
    """Part de l'effectif initial encore vivante à la clôture (%)."""
    if effectif_initial is None or effectif_final is None or effectif_initial == 0:
        return None
    return _arrondir(Decimal(effectif_final) * 100 / Decimal(effectif_initial), 2)
