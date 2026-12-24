"""Croissance, ration et mortalités simulées (module pur, sans Django).

- Croissance : modèle du coefficient de croissance thermique (TGC, Iwama et Tautz
  1981) : la racine cubique du poids progresse avec la somme des degrés-jours
  utiles. Le coefficient est calé pour que chaque phase relie exactement son poids
  de début à son poids de fin ; l'hiver austral ralentit donc la croissance.
- Ration : pourcentage du poids vif selon le poids (table des références,
  interpolée en échelle logarithmique), en grammes entiers.
- Mortalités : survie tirée dans la plage publiée de la phase, morts répartis sur
  des constats périodiques ; pic de stress dans les trois jours qui suivent une
  manipulation ; pics datés et voulus (`Pic`) en plus.
"""
import math
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Optional

from ..scenario_config import FUSEAU

HEURE_CONSTAT = time(7, 30)
JOURS_STRESS_MANIPULATION = 3
PART_STRESS = {"stock_alevinage": 1.0, "grossissement": None}  # None : valeur des références
SEUIL_TEMPERATURE_FROIDE_C = 20.0
INTERVALLE_CONSTAT_JOURS = {"traitement_hormonal": 2, "stock_alevinage": 3, "grossissement": 3}
DECROISSANCE_TRAITEMENT_JOURS = 8.0      # les alevins meurent surtout en début de traitement

CAUSE_INCONNUE = "Inconnue"
CAUSE_STRESS = "Stress de manipulation"
CAUSE_FROID = "Variation de température"


@dataclass(frozen=True)
class Pic:
    jour: object             # date
    pourcentage: float       # % de l'effectif de départ de la phase
    cause: str


@dataclass(frozen=True)
class Evenement:
    instant: datetime
    type: str                # "Mortalité" | "Perte"
    quantite: int
    cause: Optional[str] = None
    categorie: Optional[str] = None
    justification: Optional[str] = None


# --- Croissance -------------------------------------------------------------------

def degres_utiles(espece, temperature, refs):
    """Degrés-jours utiles d'une journée à `temperature` (°C)."""
    v = refs["croissance"][espece.lower()]["valeurs"]
    t_arret, t_opt, t_max = (v["temperature_arret_c"], v["temperature_optimale_c"],
                             v["temperature_maximale_c"])
    if temperature <= t_arret or temperature >= t_max:
        return 0.0
    if temperature <= t_opt:
        return temperature - t_arret
    return (t_opt - t_arret) * (t_max - temperature) / (t_max - t_opt)


def poids_journalier(espece, poids_initial_g, poids_final_g, temperatures, debut, fin, refs):
    """Poids moyen (g) de chaque jour de `debut` à `fin`, extrémités exactes.

    `temperatures` : température moyenne de l'eau par jour (°C), couvrant la période.
    """
    jours = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]
    cumul, cumuls = 0.0, {debut: 0.0}
    for jour in jours[1:]:
        cumul += degres_utiles(espece, temperatures[jour], refs)
        cumuls[jour] = cumul
    racine_0, racine_1 = poids_initial_g ** (1 / 3), poids_final_g ** (1 / 3)
    if cumul == 0:
        return {jour: poids_initial_g for jour in jours}
    return {jour: (racine_0 + (racine_1 - racine_0) * cumuls[jour] / cumul) ** 3 for jour in jours}


# --- Ration -----------------------------------------------------------------------

def pourcentage_ration(espece, poids_g, refs):
    v = refs["rationnement"][espece.lower()]["valeurs"]
    poids, pourcentages = v["poids_g"], v["pourcentage_poids_vif"]
    if poids_g <= poids[0]:
        return pourcentages[0]
    if poids_g >= poids[-1]:
        return pourcentages[-1]
    for (p0, r0), (p1, r1) in zip(zip(poids, pourcentages), zip(poids[1:], pourcentages[1:])):
        if p0 <= poids_g <= p1:
            part = (math.log(poids_g) - math.log(p0)) / (math.log(p1) - math.log(p0))
            return r0 + part * (r1 - r0)
    raise AssertionError("table de rationnement non ordonnée")


def ration_g(espece, poids_g, effectif, refs):
    """Ration journalière (g entiers) d'un groupe de `effectif` poissons de `poids_g`."""
    return round(effectif * poids_g * pourcentage_ration(espece, poids_g, refs) / 100)


# --- Mortalités -------------------------------------------------------------------

def _repartir(total, poids):
    """Répartit `total` entier selon `poids` (méthode des plus forts restes)."""
    somme = sum(poids)
    if total <= 0 or somme <= 0:
        return [0] * len(poids)
    bruts = [total * p / somme for p in poids]
    entiers = [math.floor(b) for b in bruts]
    restes = sorted(range(len(poids)), key=lambda i: bruts[i] - entiers[i], reverse=True)
    for i in restes[:total - sum(entiers)]:
        entiers[i] += 1
    return entiers


def mortalites(phase, effectif, debut, fin, refs, rng, pics=(), temperatures=None, survie=None):
    """Constats de mortalité d'une phase, du lendemain de `debut` à `fin` inclus.

    `phase` : "traitement_hormonal" | "stock_alevinage" | "grossissement".
    `survie` : survie hors pics imposée ; sinon tirée dans la plage des références.
    """
    plage = refs["mortalite"][phase]["valeurs"]
    if survie is None:
        survie = rng.uniform(plage["survie_min"], plage["survie_max"])
    total = round(effectif * (1 - survie))
    jours = [debut + timedelta(days=i) for i in range(1, (fin - debut).days + 1)]
    if not jours:
        return []
    part_stress = PART_STRESS.get(phase, 0.0)
    if part_stress is None:
        part_stress = plage.get("pic_transfert_pourcentage", 0.0)
    morts_stress = min(total, round(effectif * part_stress / 100)) if part_stress else 0
    jours_stress = jours[:JOURS_STRESS_MANIPULATION] if morts_stress else []
    if phase == "traitement_hormonal":
        poids = [math.exp(-i / DECROISSANCE_TRAITEMENT_JOURS) for i in range(len(jours))]
    else:
        poids = [0.0 if j in jours_stress else 1.0 for j in jours]
    par_jour = dict(zip(jours, _repartir(total - morts_stress, poids)))
    for jour, n in zip(jours_stress, _repartir(morts_stress, [3, 2, 1][:len(jours_stress)])):
        par_jour[jour] += n

    intervalle = INTERVALLE_CONSTAT_JOURS[phase]
    evenements, cumul_ordinaire, cumul_stress = [], 0, 0
    for rang, jour in enumerate(jours):
        if jour in jours_stress:
            cumul_stress += par_jour[jour]
        else:
            cumul_ordinaire += par_jour[jour]
        constat = rang % intervalle == intervalle - 1 or rang == len(jours) - 1
        instant = datetime.combine(jour, HEURE_CONSTAT, tzinfo=FUSEAU)
        if cumul_stress and (jour not in jours_stress or jour == jours_stress[-1]):
            evenements.append(Evenement(instant, "Mortalité", cumul_stress, CAUSE_STRESS))
            cumul_stress = 0
        if constat and cumul_ordinaire:
            froid = temperatures is not None and temperatures[jour] < SEUIL_TEMPERATURE_FROIDE_C
            evenements.append(Evenement(instant, "Mortalité", cumul_ordinaire,
                                        CAUSE_FROID if froid else CAUSE_INCONNUE))
            cumul_ordinaire = 0
    for pic in pics:
        quantite = round(effectif * pic.pourcentage / 100)
        if quantite and debut < pic.jour <= fin:
            evenements.append(Evenement(datetime.combine(pic.jour, HEURE_CONSTAT, tzinfo=FUSEAU),
                                        "Mortalité", quantite, pic.cause))
    return sorted(evenements, key=lambda e: e.instant)
