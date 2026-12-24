"""Climat journalier de Taolagnaro (Anosy) : extraction Open-Meteo, nettoyage, cache.

Extraction : une requête à l'API d'archives Open-Meteo (gratuite, sans clé, sans
aucune donnée d'identification). Nettoyage : interpolation des valeurs nulles ou
hors bornes, permutation min/max inversés, et comblement des derniers jours (l'archive
a quelques jours de retard) par la moyenne des 7 derniers jours connus, marqués
« comblé ». Le résultat est mis en cache dans `referentiels/climat_taolagnaro.json`.

    python -m outils.donnees_demo.climat --telecharger
"""
import argparse
import json
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from .scenario_config import DEBUT_DONNEES, FIN_DONNEES

LATITUDE, LONGITUDE = -25.03, 46.99          # Taolagnaro (Fort-Dauphin)
URL_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
VARIABLES = ("temperature_2m_max", "temperature_2m_min", "precipitation_sum",
             "shortwave_radiation_sum")
BORNES_TEMPERATURE = (5.0, 40.0)
JOURS_MOYENNE_COMBLEMENT = 7
CACHE = Path(__file__).parent / "referentiels" / "climat_taolagnaro.json"


@dataclass(frozen=True)
class JourClimat:
    jour: date
    t_min: float
    t_max: float
    pluie_mm: float
    rayonnement_mj: float
    source: str  # "open-meteo" | "comblé"


def telecharger(debut, fin):
    """Archive journalière brute d'Open-Meteo (dictionnaire JSON)."""
    parametres = urllib.parse.urlencode({
        "latitude": LATITUDE, "longitude": LONGITUDE,
        "start_date": debut.isoformat(), "end_date": fin.isoformat(),
        "daily": ",".join(VARIABLES), "timezone": "Indian/Antananarivo",
    })
    with urllib.request.urlopen(f"{URL_ARCHIVE}?{parametres}", timeout=30) as reponse:
        return json.load(reponse)


def _valide(cle, valeur):
    if valeur is None:
        return False
    if cle.startswith("temperature"):
        return BORNES_TEMPERATURE[0] <= valeur <= BORNES_TEMPERATURE[1]
    return valeur >= 0


def _interpoler(valeurs, cle):
    """Remplace les valeurs invalides par interpolation linéaire entre voisins valides."""
    resultat = list(valeurs)
    indices = [i for i, v in enumerate(valeurs) if _valide(cle, v)]
    if not indices:
        raise ValueError(f"Aucune valeur exploitable pour {cle}.")
    for i, v in enumerate(valeurs):
        if _valide(cle, v):
            continue
        avant = max((j for j in indices if j < i), default=None)
        apres = min((j for j in indices if j > i), default=None)
        if avant is None or apres is None:
            resultat[i] = valeurs[avant if apres is None else apres]
        else:
            poids = (i - avant) / (apres - avant)
            resultat[i] = valeurs[avant] + poids * (valeurs[apres] - valeurs[avant])
    return resultat


def nettoyer(brut, debut, fin):
    """Liste continue de `JourClimat` de `debut` à `fin` inclus."""
    quotidien = brut["daily"]
    # Les jours après la dernière température valide sont absents de l'archive :
    # ils seront comblés (et marqués comme tels), pas recopiés.
    dernier = max(
        (i for i in range(len(quotidien["time"]))
         if _valide("temperature", quotidien["temperature_2m_min"][i])
         and _valide("temperature", quotidien["temperature_2m_max"][i])),
        default=-1,
    )
    quotidien = {cle: valeurs[:dernier + 1] for cle, valeurs in quotidien.items()}
    dates = [date.fromisoformat(t) for t in quotidien["time"]]
    series = {cle: _interpoler(quotidien[cle], cle) for cle in VARIABLES}
    par_jour = {}
    for i, jour in enumerate(dates):
        if not debut <= jour <= fin:
            continue
        t_min, t_max = sorted((series["temperature_2m_min"][i], series["temperature_2m_max"][i]))
        par_jour[jour] = JourClimat(jour, round(t_min, 1), round(t_max, 1),
                                    round(series["precipitation_sum"][i], 1),
                                    round(series["shortwave_radiation_sum"][i], 2), "open-meteo")
    jours, jour = [], debut
    while jour <= fin:
        if jour not in par_jour:
            recents = jours[-JOURS_MOYENNE_COMBLEMENT:]
            if not recents:
                raise ValueError(f"Aucune donnée climatique avant le {jour}.")
            moyenne = lambda attr: round(sum(getattr(j, attr) for j in recents) / len(recents), 2)
            par_jour[jour] = JourClimat(jour, moyenne("t_min"), moyenne("t_max"),
                                        moyenne("pluie_mm"), moyenne("rayonnement_mj"), "comblé")
        jours.append(par_jour[jour])
        jour += timedelta(days=1)
    return jours


def ecrire_cache(jours, chemin=CACHE):
    contenu = {
        "source": f"Open-Meteo, API d'archives ({URL_ARCHIVE}), "
                  f"latitude {LATITUDE}, longitude {LONGITUDE}",
        "jours": [{**asdict(j), "jour": j.jour.isoformat()} for j in jours],
    }
    chemin.write_text(json.dumps(contenu, ensure_ascii=False, indent=1), encoding="utf-8")


def charger(chemin=CACHE):
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    return [JourClimat(**{**j, "jour": date.fromisoformat(j["jour"])}) for j in contenu["jours"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--telecharger", action="store_true",
                        help="Interroge Open-Meteo et réécrit le cache.")
    options = parser.parse_args()
    fin = FIN_DONNEES.date()
    if options.telecharger:
        jours = nettoyer(telecharger(DEBUT_DONNEES, fin), DEBUT_DONNEES, fin)
        ecrire_cache(jours)
    else:
        jours = charger()
    combles = sum(j.source == "comblé" for j in jours)
    print(f"{len(jours)} jours, dont {combles} comblés ({jours[0].jour} → {jours[-1].jour}).")


if __name__ == "__main__":
    main()
