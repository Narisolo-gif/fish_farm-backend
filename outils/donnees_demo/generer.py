"""Génère le fichier de démonstration : simuler → contrôler → exporter → rapport.

    python -m outils.donnees_demo.generer [--graine 2026]

Sort avec le code 1, sans rien écrire, si le contrôle de cohérence trouve un écart.
"""
import argparse
import sys

from .controle import controler
from .exporter import MODELE, RAPPORT, SORTIE, ecrire, ecrire_rapport, lire
from .references import charger_references
from .scenario_config import GRAINE
from .simulation.scenario import construire_scenario


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--graine", type=int, default=GRAINE)
    options = parser.parse_args(arguments)
    scenario = construire_scenario(options.graine)
    ecarts = controler(scenario.tables)
    print(f"Contrôle : {len(ecarts)} écart(s)")
    for ecart in ecarts[:50]:
        print(f"  {ecart.feuille} ligne {ecart.ligne} — {ecart.message}")
    if ecarts:
        return 1
    note = (f"Données de démonstration SIMULÉES (graine {options.graine}) à partir du climat réel "
            "de Taolagnaro et de références d'élevage citées : voir rapport_generation.md.")
    ecrire(scenario.tables, MODELE, SORTIE, note=note)
    relu = controler(lire(SORTIE))
    print(f"Contrôle du fichier relu : {len(relu)} écart(s)")
    if relu:
        return 1
    ecrire_rapport(scenario.tables, charger_references(), options.graine, RAPPORT, scenario.attendus)
    print(f"Fichier : {SORTIE}")
    print(f"Rapport : {RAPPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
