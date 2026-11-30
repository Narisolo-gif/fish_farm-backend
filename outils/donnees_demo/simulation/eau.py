"""Simulation des paramètres d'eau d'un bassin : deux prélèvements par jour.

Module pur (aucun import Django). Les mesures sont dérivées du climat réel de
Taolagnaro et de la biomasse du bassin :

- température de l'eau : moyenne glissante de l'air (3 jours en étang creusé, plus
  inerte ; 1 jour en bassin bétonné) + 1,5 °C ; aube − 1,2 °C, 15:00 + 1,0 °C ;
- oxygène dissous : plus bas quand l'eau est chaude, au plus bas à l'aube
  (respiration nocturne), d'autant plus que la biomasse est forte ;
- pH : 7,2 à l'aube, 7,9 l'après-midi (photosynthèse) ;
- azote : ammoniac total lié à la biomasse, rapporté à 0 sous la limite de détection
  d'un kit colorimétrique ; nitrite = 30 % de l'ammoniac ; nitrate cumulé, ramené à
  30 % tous les 21 jours (renouvellement d'eau).

Les épisodes (`Episode`) ajoutent un écart daté et voulu, par exemple un manque
d'oxygène à l'aube, pour faire apparaître une alerte précise.
"""
from dataclasses import dataclass
from datetime import datetime, time
from typing import Callable

from ..scenario_config import FIN_DONNEES, FUSEAU

HEURES_PRELEVEMENT = (time(6, 0), time(15, 0))
FENETRE_INERTIE_JOURS = {"ETANG": 3, "BETON": 1}
ECART_EAU_AIR_C = 1.5
ECART_AUBE_C, ECART_APRES_MIDI_C = -1.2, 1.0
OXYGENE_REFERENCE, OXYGENE_PENTE, OXYGENE_BAISSE_NUIT = 7.5, 0.12, 1.5
OXYGENE_BAISSE_BIOMASSE = 0.004          # mg/L par kg / 100 m²
OXYGENE_BORNES = (2.0, 9.0)
PH_AUBE, PH_APRES_MIDI, PH_ECART_MAX = 7.2, 7.9, 0.2
AMMONIAC_BASE, AMMONIAC_BIOMASSE, AMMONIAC_MAX = 0.02, 0.0004, 0.6
LIMITE_DETECTION_AZOTE = 0.10            # mg/L, kit colorimétrique
PART_NITRITE = 0.3
NITRATE_INITIAL, NITRATE_BASE, NITRATE_BIOMASSE = 2.0, 0.15, 0.005
RENOUVELLEMENT_JOURS, PART_RESTANTE_RENOUVELLEMENT = 21, 0.3


@dataclass(frozen=True)
class Episode:
    debut: datetime
    fin: datetime
    effets: dict  # paramètre -> écart ajouté (ex. {"oxygene": -3.0})


def _arrondi(valeur):
    return round(valeur, 2)


def _detecte(valeur):
    return valeur if valeur >= LIMITE_DETECTION_AZOTE else 0.0


def temperatures_eau(bassin, jours):
    """Température moyenne de l'eau (°C) par date, sans bruit (inertie selon l'ouvrage)."""
    fenetre = FENETRE_INERTIE_JOURS[bassin.type_ouvrage]
    resultat = {}
    for rang, jour in enumerate(jours):
        recents = jours[max(0, rang - fenetre + 1):rang + 1]
        moyenne_air = sum((j.t_min + j.t_max) / 2 for j in recents) / len(recents)
        resultat[jour.jour] = moyenne_air + ECART_EAU_AIR_C
    return resultat


def simuler_mesures(bassin, jours, biomasse_kg: Callable, episodes, rng):
    """Mesures du bassin pour chaque jour de `jours` (06:00 et 15:00), jusqu'à FIN_DONNEES.

    Chaque mesure est un dictionnaire aux clés de la feuille
    `Parametres_Environnementaux` ; `date_heure_prelevement` est une date-heure
    locale (Indian/Antananarivo).
    """
    moyennes = temperatures_eau(bassin, jours)
    mesures, nitrate = [], NITRATE_INITIAL
    for rang, jour in enumerate(jours):
        temperature_moyenne = moyennes[jour.jour]
        densite = biomasse_kg(jour.jour) / bassin.superficie_m2 * 100
        if rang and rang % RENOUVELLEMENT_JOURS == 0:
            nitrate *= PART_RESTANTE_RENOUVELLEMENT
        nitrate += NITRATE_BASE + NITRATE_BIOMASSE * densite
        ammoniac = min(AMMONIAC_BASE + AMMONIAC_BIOMASSE * densite, AMMONIAC_MAX)
        for heure in HEURES_PRELEVEMENT:
            instant = datetime.combine(jour.jour, heure, tzinfo=FUSEAU)
            if instant > FIN_DONNEES:
                continue
            aube = heure.hour < 12
            eau = (temperature_moyenne + (ECART_AUBE_C if aube else ECART_APRES_MIDI_C)
                   + rng.gauss(0, 0.15))
            oxygene = OXYGENE_REFERENCE - OXYGENE_PENTE * (eau - 25) + rng.gauss(0, 0.2)
            if aube:
                oxygene -= OXYGENE_BAISSE_NUIT + OXYGENE_BAISSE_BIOMASSE * densite
            ph = (PH_AUBE if aube else PH_APRES_MIDI) + max(
                -PH_ECART_MAX, min(PH_ECART_MAX, rng.gauss(0, 0.06)))
            valeurs = {
                "temperature_eau": eau,
                "temperature_air": jour.t_min if aube else jour.t_max - 0.5,
                "oxygene": oxygene,
                "ph": ph,
                "ammoniac": ammoniac,
                "nitrate": nitrate,
            }
            for episode in episodes:
                if episode.debut <= instant <= episode.fin:
                    for parametre, ecart in episode.effets.items():
                        valeurs[parametre] += ecart
            valeurs["oxygene"] = min(max(valeurs["oxygene"], OXYGENE_BORNES[0]),
                                     OXYGENE_BORNES[1])
            ammoniac_lu = _detecte(valeurs["ammoniac"])
            mesures.append({
                "reference_bassin": bassin.reference,
                "date_heure_prelevement": instant,
                "temperature_eau": _arrondi(valeurs["temperature_eau"]),
                "temperature_air": _arrondi(valeurs["temperature_air"]),
                "oxygene": _arrondi(valeurs["oxygene"]),
                "ph": _arrondi(valeurs["ph"]),
                "nitrite": _arrondi(_detecte(valeurs["ammoniac"] * PART_NITRITE)),
                "nitrate": _arrondi(valeurs["nitrate"]),
                "ammoniac": _arrondi(ammoniac_lu),
                "observation": None,
            })
    return mesures
