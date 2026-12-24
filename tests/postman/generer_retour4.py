"""Génère la collection Postman du retour 4 : consommation de provende saisie par période.

Spec : docs/superpowers/specs/2026-11-29-retour-4-provende-par-periode-design.md
Mêmes briques que la collection « flux complet » (generer_flux_complet.py) ; le
scénario est rejoué par apps/core/tests/test_collection_retour4.py.

Régénérer : py tests/postman/generer_retour4.py
Exécuter  : npx newman@6.1.3 run tests/postman/retour4_provende_periode.postman_collection.json
            -e tests/postman/pisciculture_local.postman_environment.json
"""
import json
import pathlib

from generer_flux_complet import (
    D, Etape, bassin, connexions, generer_collection, hapa, naissance, ref, refus, traitement, verif,
)

SORTIE = pathlib.Path(__file__).with_name("retour4_provende_periode.postman_collection.json")
CONSO = "/api/v1/provende/consommations-provende/"
PERIODE = CONSO + "periode/"


def periode(debut, fin, lignes, provende="{{fc_provende_trt}}"):
    return {"id_bassin": "{{fc_bassin_trt}}", "id_provende": provende,
            "date_debut": debut.isoformat(), "date_fin": fin.isoformat(),
            "lignes": [{"id_hapa": "{{fc_hapa_" + cle + "}}", "quantite_g": g} for cle, g in lignes],
            "observation": "Saisie hebdomadaire"}


def construire_dossiers():
    # Deux lots en traitement depuis le 2026-11-01 : A dans TRT-A, B dans TRT-B.
    semaine_1 = (D(2026, 11, 3), D(2026, 11, 9))
    semaine_2 = (D(2026, 11, 10), D(2026, 11, 16))
    return [
        ("00 Connexions", connexions()),
        ("01 Préparation (provendes, bassin, deux lots en traitement)", [
            Etape("Directeur : lire les types de provende", "directeur", "GET", "/api/v1/provende/types/",
                  capture={"fc_type_trt": "[type=TRAITEMENT].id", "fc_type_croissance": "[type=CROISSANCE].id"}),
            Etape("Directeur : provende de traitement", "directeur", "POST", "/api/v1/provende/",
                  {"type_provende": "{{fc_type_trt}}", "reference": ref("R4-PROV-TRT"), "date_creation": "2026-10-01"},
                  attendu=201, capture={"fc_provende_trt": "id"}),
            Etape("Directeur : provende de croissance", "directeur", "POST", "/api/v1/provende/",
                  {"type_provende": "{{fc_type_croissance}}", "reference": ref("R4-PROV-CROIS"),
                   "date_creation": "2026-10-01"},
                  attendu=201, capture={"fc_provende_croissance": "id"}),
            bassin("TRT", "TRAITEMENT"), hapa("trt", "TRT-A"), hapa("trt", "TRT-B"),
            *naissance("a", "CARPE", 500, D(2026, 10, 20)),
            *traitement("a", "CARPE", 500, "trt_a", D(2026, 11, 1), []),
            *naissance("b", "CARPE", 400, D(2026, 10, 20)),
            *traitement("b", "CARPE", 400, "trt_b", D(2026, 11, 1), []),
        ]),
        ("02 Saisie par période", [
            refus("Gérante : saisie refusée (403, lecture seule)", "gestionnaire", "POST", PERIODE,
                  periode(*semaine_1, [("trt_a", 700)])),
            Etape("Employé : semaine du 3 au 9 novembre (TRT-A 700 g, TRT-B 650 g)", "employe", "POST", PERIODE,
                  periode(*semaine_1, [("trt_a", 700), ("trt_b", 650)]), attendu=201,
                  capture={"fc_saisie_a1": "0.id"},
                  verifs=[verif("Période de 7 jours", "0.nombre_jours", 7),
                          verif("TRT-A : 700 g", "0.quantite_g", 700),
                          verif("TRT-B : 650 g", "1.quantite_g", 650)]),
            Etape("Employé : semaine suivante, du 10 au 16 (périodes qui se touchent)", "employe", "POST", PERIODE,
                  periode(*semaine_2, [("trt_a", 700), ("trt_b", 650)]), attendu=201),
            refus("Employé : période qui chevauche la précédente (400)", "employe", "POST", PERIODE,
                  periode(D(2026, 11, 16), D(2026, 11, 18), [("trt_a", 300)]), attendu=400),
            refus("Employé : provende de croissance en bassin de traitement (400)", "employe", "POST", PERIODE,
                  periode(D(2026, 11, 17), D(2026, 11, 18), [("trt_a", 300)], "{{fc_provende_croissance}}"),
                  attendu=400),
            refus("Employé : période de plus de 31 jours (400)", "employe", "POST", PERIODE,
                  periode(D(2026, 10, 15), D(2026, 11, 18), [("trt_a", 300)]), attendu=400),
            refus("Employé : fin de période dans le futur (400)", "employe", "POST", PERIODE,
                  periode(D(2098, 12, 31), D(2099, 1, 1), [("trt_a", 300)]), attendu=400),
        ]),
        ("03 Ancienne saisie (une distribution datée)", [
            Etape("Employé : distribution du 20 novembre (période d'un jour)", "employe", "POST", CONSO,
                  {"id_bassin": "{{fc_bassin_trt}}", "id_hapa": "{{fc_hapa_trt_a}}", "id_provende": "{{fc_provende_trt}}",
                   "date_distribution": "2026-11-20T07:00:00+03:00", "quantite_kg": "0.500"}, attendu=201,
                  verifs=[verif("Un seul jour", "nombre_jours", 1), verif("500 g", "quantite_g", 500)]),
            refus("Employé : seconde distribution le même jour, même provende (400)", "employe", "POST", CONSO,
                  {"id_bassin": "{{fc_bassin_trt}}", "id_hapa": "{{fc_hapa_trt_a}}", "id_provende": "{{fc_provende_trt}}",
                   "date_distribution": "2026-11-20T15:00:00+03:00", "quantite_kg": "0.500"}, attendu=400),
        ]),
        ("04 Lecture : totaux, jours manquants, cumul", [
            Etape("Gérante : totaux journaliers de TRT-A (100 g par jour)", "gestionnaire", "GET",
                  CONSO + "totaux-journaliers/?bassin={{fc_bassin_trt}}&hapa={{fc_hapa_trt_a}}"
                  "&date_min=2026-11-03&date_max=2026-11-04",
                  verifs=[verif("3 novembre : 0,1 kg", "0.total_kg", 0.1),
                          verif("4 novembre : 0,1 kg", "1.total_kg", 0.1)]),
            Etape("Gérante : jours sans saisie de TRT-A du 1er au 16 novembre", "gestionnaire", "GET",
                  CONSO + "jours-manquants/?bassin={{fc_bassin_trt}}&hapa={{fc_hapa_trt_a}}"
                  "&date_min=2026-11-01&date_max=2026-11-16",
                  verifs=[verif("1er novembre non couvert", "0", "2026-11-01"),
                          verif("2 novembre non couvert", "1", "2026-11-02")]),
            Etape("Gérante : cumul depuis l'ouverture du traitement", "gestionnaire", "GET",
                  CONSO + "cumul/?id_bassin={{fc_bassin_trt}}",
                  verifs=[verif("TRT-A : lot en traitement", "cibles.0.lot.stade", "EN_TRAITEMENT"),
                          verif("Ouverture du stade", "cibles.0.date_ouverture_stade", "2026-11-01"),
                          verif("TRT-A : 0,7 + 0,7 + 0,5 kg", "cibles.0.total_kg", 1.9),
                          verif("TRT-B : 0,65 + 0,65 kg", "cibles.1.total_kg", 1.3)]),
        ]),
        ("05 Correction par annulation", [
            refus("Employé : annulation refusée (403)", "employe", "POST", CONSO + "{{fc_saisie_a1}}/annuler/",
                  {"motif": "Erreur"}),
            Etape("Directeur : annuler la première semaine de TRT-A", "directeur", "POST",
                  CONSO + "{{fc_saisie_a1}}/annuler/", {"motif": "Quantité mal pesée"},
                  verifs=[verif("Saisie annulée", "statut", "ANNULEE")]),
            Etape("Gérante : le cumul de TRT-A baisse de 0,7 kg", "gestionnaire", "GET",
                  CONSO + "cumul/?id_bassin={{fc_bassin_trt}}",
                  verifs=[verif("TRT-A : 1,2 kg", "cibles.0.total_kg", 1.2)]),
            Etape("Employé : ressaisir la première semaine (la période est libérée)", "employe", "POST", PERIODE,
                  periode(*semaine_1, [("trt_a", 680)]), attendu=201),
        ]),
    ]


def main():
    collection = generer_collection(construire_dossiers())
    collection["info"]["name"] = "Fish Farm — retour 4 : provende par période"
    collection["info"]["description"] = (
        "Saisie de la consommation de provende par période (une ligne par hapa), règles (chevauchement, "
        "31 jours, type Traitement), ancienne saisie, totaux, jours manquants, cumul et annulation. "
        "Généré par tests/postman/generer_retour4.py : ne pas modifier à la main."
    )
    SORTIE.write_text(json.dumps(collection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(len(dossier["item"]) for dossier in collection["item"])
    print(f"{SORTIE.name} : {len(collection['item'])} dossiers, {total} requêtes")


if __name__ == "__main__":
    main()
