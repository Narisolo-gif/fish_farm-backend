"""Génère la collection Postman du retour 6 : destination par hapa et sortie vente.

Spec : docs/superpowers/specs/2026-11-29-retour-6-destination-par-hapa-design.md
Mêmes briques que la collection « flux complet » (generer_flux_complet.py) ; le
scénario est rejoué par apps/core/tests/test_collection_retour6.py.

Régénérer : py tests/postman/generer_retour6.py
Exécuter  : npx newman@6.1.3 run tests/postman/retour6_destination_vente.postman_collection.json
            -e tests/postman/pisciculture_local.postman_environment.json
"""
import json
import pathlib

from generer_flux_complet import (
    D, Etape, bassin, connexions, generer_collection, hapa, instant, naissance, refus, verif,
)

SORTIE = pathlib.Path(__file__).with_name("retour6_destination_vente.postman_collection.json")
VENTE = "/api/v1/effectifs/sorties-stock/vente/"
APERCU = "/api/v1/effectifs/sorties-stock/apercu-vente/?id_lot="
LOTS = "/api/v1/lots/"
MISE_EN_STOCK = D(2026, 11, 20)
MISE_EN_PLACE = D(2026, 11, 25)


def ligne(hapa_cle, effectif, destination=None):
    corps = {"id_hapa": "{{fc_hapa_" + hapa_cle + "}}", "effectif_entrant": effectif}
    if destination:
        corps["destination"] = destination
    return corps


def corps_stock(lot, lignes, **extra):
    return {"id_lot": "{{fc_lot_" + lot + "}}", "id_bassin": "{{fc_bassin_r6_stk}}",
            "date_mise_en_stock": instant(MISE_EN_STOCK, "09:00"), "justification_ecart": "",
            "hapas": lignes, **extra}


def vente(nom, role, lot, hapa_cle, quantite, attendu=201, capture=None, verifs=None):
    return Etape(nom, role, "POST", VENTE,
                 {"id_lot": "{{fc_lot_" + lot + "}}",
                  "lignes": [{"id_hapa": "{{fc_hapa_" + hapa_cle + "}}", "quantite": quantite}],
                  "observation": "Vente au marché"},
                 attendu=attendu, capture=capture or {}, verifs=verifs or [])


def apercu(nom, lot, verifs):
    return Etape(nom, "directeur", "GET", APERCU + "{{fc_lot_" + lot + "}}", verifs=verifs)


def stade(lot, attendu):
    return Etape(f"Gérante : le lot {lot.upper()} est {attendu}", "gestionnaire", "GET",
                 LOTS + "{{fc_lot_" + lot + "}}/", verifs=[verif(f"Stade {attendu}", "stade", attendu)])


def construire_dossiers():
    # Lot M (mixte, 1 000 alevins) : 600 vers le grossissement (HG), 250 + 150 à la vente (HV1, HV2).
    # Lot V (300 alevins) : 100 % vente, dans HV2 qu'il partage avec M.
    # Lot I (100 alevins) : mise en stock incohérente, refusée.
    sortie_m = {"id_lot": "{{fc_lot_m}}", "id_bassin_destination": "{{fc_bassin_r6_gro}}",
                "date_pesee_initiale": MISE_EN_PLACE.isoformat(), "pourcentage_echantillon": "10",
                "nombre_poissons_peses": 60, "poids_total_g": "1200.00",
                "date_mise_en_place": MISE_EN_PLACE.isoformat(), "effectif_entrant": 600}
    return [
        ("00 Connexions", connexions()),
        ("01 Préparation (bassins, hapas, lots)", [
            bassin("R6-STK", "STOCKS"),
            hapa("r6_stk", "HG"), hapa("r6_stk", "HV1"), hapa("r6_stk", "HV2"),
            bassin("R6-GRO", "GROSSISSEMENT"),
            *naissance("m", "TILAPIA", 1000, D(2026, 11, 1), parcours="SANS_TRAITEMENT"),
            *naissance("v", "TILAPIA", 300, D(2026, 11, 1), parcours="SANS_TRAITEMENT"),
            *naissance("i", "TILAPIA", 100, D(2026, 11, 1), parcours="SANS_TRAITEMENT"),
        ]),
        ("02 Mise en stock : destination par hapa", [
            refus("Gérante : mise en stock refusée (403, lecture seule)", "gestionnaire", "POST", "/api/v1/stocks/",
                  corps_stock("m", [ligne("hg", 600, "GROSSISSEMENT"), ligne("hv1", 250, "VENTE"),
                                    ligne("hv2", 150, "VENTE")])),
            Etape("Directeur : mise en stock mixte du lot M (HG grossissement, HV1 et HV2 vente)", "directeur",
                  "POST", "/api/v1/stocks/",
                  corps_stock("m", [ligne("hg", 600, "GROSSISSEMENT"), ligne("hv1", 250, "VENTE"),
                                    ligne("hv2", 150, "VENTE")]),
                  attendu=201, capture={"fc_stock_m": "id"},
                  verifs=[verif("Finalité calculée MIXTE", "finalite", "MIXTE"),
                          verif("HG vers le grossissement", "hapas.0.destination", "GROSSISSEMENT"),
                          verif("HV1 vers la vente", "hapas.1.destination", "VENTE")]),
            stade("m", "EN_STOCK"),
            Etape("Directeur : lot V 100 % vente dans HV2 (hapa vente partagé avec M)", "directeur",
                  "POST", "/api/v1/stocks/", corps_stock("v", [ligne("hv2", 300, "VENTE")]),
                  attendu=201, capture={"fc_stock_v": "id"}, verifs=[verif("Finalité VENTE", "finalite", "VENTE")]),
            stade("v", "EN_STOCK"),
            refus("Directeur : finalité qui contredit les destinations (400)", "directeur", "POST", "/api/v1/stocks/",
                  corps_stock("i", [ligne("hv1", 100, "VENTE")], finalite="GROSSISSEMENT"), attendu=400),
            refus("Directeur : lot I en grossissement dans un hapa vente occupé (400)", "directeur", "POST",
                  "/api/v1/stocks/", corps_stock("i", [ligne("hv1", 100, "GROSSISSEMENT")]), attendu=400),
        ]),
        ("03 Sortie vente", [
            apercu("Directeur : aperçu de la vente du lot M", "m",
                   [verif("HV1 : 250 poissons", "lignes.0.effectif", 250),
                    verif("HV2 : 150 poissons du lot M (pas les 300 du lot V)", "lignes.1.effectif", 150)]),
            refus("Employé : vente refusée (403)", "employe", "POST", VENTE,
                  {"id_lot": "{{fc_lot_m}}", "lignes": [{"id_hapa": "{{fc_hapa_hv1}}", "quantite": 10}]}),
            Etape("Sans jeton : vente refusée (401)", None, "POST", VENTE,
                  {"id_lot": "{{fc_lot_m}}", "lignes": [{"id_hapa": "{{fc_hapa_hv1}}", "quantite": 10}]},
                  attendu=401, refus=True),
            refus("Directeur : vendre plus que l'effectif du lot dans HV1 (400)", "directeur", "POST", VENTE,
                  {"id_lot": "{{fc_lot_m}}", "lignes": [{"id_hapa": "{{fc_hapa_hv1}}", "quantite": 251}]},
                  attendu=400),
            refus("Directeur : vendre depuis le hapa grossissement HG (400)", "directeur", "POST", VENTE,
                  {"id_lot": "{{fc_lot_m}}", "lignes": [{"id_hapa": "{{fc_hapa_hg}}", "quantite": 10}]},
                  attendu=400),
            vente("Directeur : vente partielle de 100 poissons de HV1", "directeur", "m", "hv1", 100,
                  capture={"fc_vente_1": "id"},
                  verifs=[verif("Type VENTE", "type_sortie", "VENTE"),
                          verif("Sans bassin de destination", "id_bassin_destination", None),
                          verif("100 vendus", "effectif_sortant", 100)]),
            Etape("Directeur : annuler la vente partielle (erreur de saisie)", "directeur", "POST",
                  "/api/v1/effectifs/sorties-stock/{{fc_vente_1}}/annuler/", {"motif": "Erreur de saisie"},
                  verifs=[verif("Vente annulée", "statut", "ANNULEE")]),
            apercu("Directeur : HV1 retrouve ses 250 poissons", "m", [verif("HV1 : 250", "lignes.0.effectif", 250)]),
            vente("Directeur : vente totale de HV1 (le hapa se libère)", "directeur", "m", "hv1", 250),
            apercu("Directeur : HV1 n'apparaît plus, il reste HV2", "m",
                   [verif("Premier hapa restant : 150 poissons (HV2)", "lignes.0.effectif", 150)]),
            vente("Directeur : vente de 120 poissons du lot V dans HV2", "directeur", "v", "hv2", 120),
        ]),
        ("04 Clôture manuelle du lot 100 % vente", [
            Etape("Employé : aperçu de la clôture du lot V (180 poissons restants)", "employe", "GET",
                  "/api/v1/stocks/{{fc_stock_v}}/apercu-cloture/",
                  verifs=[verif("Pas encore clôturable", "cloturable", False),
                          verif("180 poissons restants", "effectif_restant", 180)]),
            refus("Directeur : clôture refusée tant qu'il reste du stock (400)", "directeur", "POST",
                  "/api/v1/stocks/{{fc_stock_v}}/cloturer/", attendu=400),
            vente("Directeur : vente des 180 derniers poissons du lot V", "directeur", "v", "hv2", 180),
            refus("Employé : clôture refusée (403)", "employe", "POST", "/api/v1/stocks/{{fc_stock_v}}/cloturer/"),
            Etape("Directeur : clôturer le lot V (hapas vente vides)", "directeur", "POST",
                  "/api/v1/stocks/{{fc_stock_v}}/cloturer/", {},
                  verifs=[verif("Lot clôturé", "stade", "CLOTUREE")]),
            stade("v", "CLOTUREE"),
        ]),
        ("05 Sortie vers le grossissement du lot mixte", [
            Etape("Directeur : aperçu de la sortie de M (seul HG part)", "directeur", "POST",
                  "/api/v1/grossissement/lots-grossissement/apercu-sortie/", sortie_m,
                  verifs=[verif("600 poissons sortent", "quantite_sortie", 600)]),
            Etape("Directeur : sortie de M et création du lot de grossissement", "directeur", "POST",
                  "/api/v1/grossissement/lots-grossissement/", sortie_m, attendu=201,
                  capture={"fc_lgr_m": "id"},
                  verifs=[verif("Lot de grossissement actif", "statut", "ACTIF"),
                          verif("Effectif initial = hapas grossissement", "effectif_initial", 600)]),
            stade("m", "EN_GROSSISSEMENT"),
            apercu("Directeur : HV2 garde ses 150 poissons du lot M", "m",
                   [verif("HV2 : 150", "lignes.0.effectif", 150)]),
            vente("Directeur : vente de HV2 après la sortie vers le grossissement", "directeur", "m", "hv2", 150),
            Etape("Gérante : liste des ventes du lot M", "gestionnaire", "GET",
                  "/api/v1/effectifs/sorties-stock/?type_sortie=VENTE&lot={{fc_lot_m}}",
                  verifs=[verif("Dernière sortie listée : une vente", "0.type_sortie", "VENTE"),
                          verif("Dernière vente : 150 poissons", "0.effectif_sortant", 150)]),
        ]),
    ]


def main():
    collection = generer_collection(construire_dossiers())
    collection["info"]["name"] = "Fish Farm — retour 6 : destination par hapa et sortie vente"
    collection["info"]["description"] = (
        "Mise en stock avec une destination par hapa, sortie vente (partielle, annulation) et sortie vers "
        "le grossissement d'un lot mixte. Généré par tests/postman/generer_retour6.py : ne pas modifier à la main."
    )
    SORTIE.write_text(json.dumps(collection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(len(dossier["item"]) for dossier in collection["item"])
    print(f"{SORTIE.name} : {len(collection['item'])} dossiers, {total} requêtes")


if __name__ == "__main__":
    main()
