"""Génère la collection Postman du retour 3 : durée prévue du traitement (25 jours).

Spec : CLAUDE.md, « Clôture du traitement », et context/REGLES_DE_GESTION_FISH_FARM.md § 4.
Mêmes briques que la collection « flux complet » (generer_flux_complet.py) ; le
scénario est rejoué par apps/core/tests/test_collection_retour3.py.

Dates fixes et passées : les états vérifiés (retard, clôture anticipée) ne
changent plus avec le temps.

Régénérer : py tests/postman/generer_retour3.py
Exécuter  : npx newman@6.1.3 run tests/postman/retour3_duree_traitement.postman_collection.json
            -e tests/postman/pisciculture_local.postman_environment.json
"""
import json
import pathlib

from generer_flux_complet import (
    D, Etape, bassin, connexions, generer_collection, hapa, naissance, ref, refus, traitement, verif,
)

SORTIE = pathlib.Path(__file__).with_name("retour3_duree_traitement.postman_collection.json")
TRT = "/api/v1/traitement/"


def construire_dossiers():
    # Lot R : ouvert le 2026-10-01, jamais clôturé → en retard depuis le 2026-10-26.
    # Lot A : ouvert le 2026-11-01, clôturé le 2026-11-10 → clôture anticipée (fin prévue le 2026-11-26).
    return [
        ("00 Connexions", connexions()),
        ("01 Préparation (provende, bassin, lots)", [
            Etape("Directeur : lire les types de provende", "directeur", "GET", "/api/v1/provende/types/",
                  capture={"fc_type_trt": "[type=TRAITEMENT].id"}),
            Etape("Directeur : provende de traitement", "directeur", "POST", "/api/v1/provende/",
                  {"type_provende": "{{fc_type_trt}}", "reference": ref("R3-PROV-TRT"), "date_creation": "2026-09-01"},
                  attendu=201, capture={"fc_provende_trt": "id"}),
            bassin("TRT", "TRAITEMENT"), hapa("trt", "TRT-R"), hapa("trt", "TRT-A"),
            *naissance("r", "CARPE", 300, D(2026, 9, 15)),
            *naissance("a", "CARPE", 300, D(2026, 9, 15)),
        ]),
        ("02 Traitement en retard", [
            *traitement("r", "CARPE", 300, "trt_r", D(2026, 10, 1), []),
            Etape("Gérante : le traitement du lot R est en retard", "gestionnaire", "GET", TRT + "{{fc_trt_r}}/",
                  verifs=[verif("Durée prévue", "duree_prevue_jours", 25),
                          verif("Fin prévue le 26 octobre", "date_fin_prevue", "2026-10-26"),
                          verif("En retard", "etat_duree", "EN_RETARD")]),
            Etape("Gérante : liste des traitements en retard", "gestionnaire", "GET", TRT + "?etat_duree=EN_RETARD",
                  verifs=[verif("Le premier listé est en retard", "0.etat_duree", "EN_RETARD")]),
            refus("Gérante : filtre inconnu (400)", "gestionnaire", "GET", TRT + "?etat_duree=AUTRE", attendu=400),
        ]),
        ("03 Clôture anticipée (avertissement, jamais bloquant)", [
            *traitement("a", "CARPE", 300, "trt_a", D(2026, 11, 1), [], cloture=D(2026, 11, 10), apercu=False),
            Etape("Employé : aperçu de la clôture au 10 novembre", "employe", "GET",
                  TRT + "{{fc_trt_a}}/apercu-cloture/",
                  verifs=[verif("Fin prévue le 26 novembre", "date_fin_prevue", "2026-11-26"),
                          verif("Clôture anticipée", "cloture_anticipee", True),
                          verif("Avertissement", "avertissement",
                                "Clôture anticipée : 16 jours avant la fin prévue (26/11/2026).")]),
            Etape("Gérante : le traitement du lot A est clôturé en avance", "gestionnaire", "GET", TRT + "{{fc_trt_a}}/",
                  verifs=[verif("Clôture anticipée", "etat_duree", "CLOTURE_ANTICIPEE"),
                          verif("Jour 9 de traitement", "jour_de_traitement", 9),
                          verif("16 jours avant la fin prévue", "jours_restants", 16)]),
            Etape("Gérante : liste des clôtures anticipées", "gestionnaire", "GET",
                  TRT + "?etat_duree=CLOTURE_ANTICIPEE",
                  verifs=[verif("Le premier listé est anticipé", "0.etat_duree", "CLOTURE_ANTICIPEE")]),
        ]),
    ]


def main():
    collection = generer_collection(construire_dossiers())
    collection["info"]["name"] = "Fish Farm — retour 3 : durée prévue du traitement"
    collection["info"]["description"] = (
        "Durée prévue de 25 jours : date de fin prévue, retard, clôture anticipée (avertissement non "
        "bloquant) et filtre ?etat_duree=. Généré par tests/postman/generer_retour3.py : ne pas modifier à la main."
    )
    SORTIE.write_text(json.dumps(collection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(len(dossier["item"]) for dossier in collection["item"])
    print(f"{SORTIE.name} : {len(collection['item'])} dossiers, {total} requêtes")


if __name__ == "__main__":
    main()
