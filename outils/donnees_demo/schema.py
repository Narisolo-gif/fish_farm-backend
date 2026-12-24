"""Feuilles et colonnes du fichier de démonstration (contrat entre les étapes).

Reprend `docs/modele_import_pisciculture.xlsx` avec les adaptations du spec § 7 :
nouvelles feuilles `Parametres_Environnementaux` et `Sorties_Vente`,
`Distributions_Provende` en périodes, `pourcentage_echantillon` dans `Pesees`,
`date_evacuation` dans `Grossissement`. Les colonnes ajoutées à une feuille
existante sont placées après les colonnes d'origine (règle du Lisez-moi).
"""

FEUILLES = {
    "Bassins": ("reference_bassin", "nom", "categorie", "statut", "superficie_m2",
                "capacite_max_poissons", "observation"),
    "Hapas": ("reference_hapa", "reference_bassin", "nom", "finalite", "statut", "observation"),
    "Provendes": ("reference_provende", "type_provende", "date_production",
                  "quantite_produite_kg", "remarques"),
    "Reproduction": ("reference_reproduction", "reference_bassin", "espece",
                     "date_mise_en_place", "nombre_individus_mis_en_place", "dont_males",
                     "dont_femelles", "nombre_morts", "date_fin", "observation"),
    "Ponte": ("reference_ponte", "reference_reproduction", "date_ponte", "quantité_oeufs",
              "observation"),
    "Eclosion": ("reference_eclosion", "reference_ponte", "date_eclosion", "nombre_alevins",
                 "observation"),
    "Lots": ("reference_lot", "reference_eclosion", "espece", "quantite_initiale",
             "date_creation", "etape_actuelle", "observation"),
    # Une ligne par hapa : `references_hapas` ne contient alors qu'un hapa.
    "Traitements": ("reference_lot", "reference_bassin", "references_hapas", "date_debut",
                    "date_fin", "description", "effectif_initial", "nombre_morts_total",
                    "effectif_final", "statut", "observation"),
    "Stocks": ("reference_lot", "reference_bassin", "reference_hapa", "effectif_entrant",
               "date_mise_en_stock", "finalite", "justification_ecart", "observation"),
    "Grossissement": ("reference_lot_grossissement", "reference_lot_origine",
                      "reference_bassin_stock", "references_hapas_origine",
                      "reference_bassin_grossissement", "espece", "date_mise_en_place",
                      "effectif_initial", "statut", "date_cloture", "observation",
                      "date_evacuation"),
    "Pesees": ("reference_lot_grossissement", "date_pesee", "classe_taille",
               "nombre_poissons", "poids_total_g", "observation", "pourcentage_echantillon"),
    "Mortalites_Pertes": ("reference_bassin", "reference_hapa", "espece", "date_evenement",
                          "type_evenement", "quantite", "cause_mortalite", "categorie_perte",
                          "justification", "observation"),
    "Distributions_Provende": ("reference_bassin", "reference_hapa", "reference_provende",
                               "date_debut", "date_fin", "quantite_g", "observation"),
    "Sorties_Vente": ("reference_lot", "reference_bassin", "reference_hapa",
                      "date_heure_sortie", "quantite", "observation"),
    "Parametres_Environnementaux": ("reference_bassin", "date_heure_prelevement",
                                    "temperature_eau", "temperature_air", "oxygene", "ph",
                                    "nitrite", "nitrate", "ammoniac", "observation"),
}

# Ordre de remplissage du Lisez-moi, nouvelles feuilles à la fin.
ORDRE_FEUILLES = (
    "Bassins", "Hapas", "Provendes", "Reproduction", "Ponte", "Eclosion", "Lots",
    "Traitements", "Stocks", "Grossissement", "Pesees", "Mortalites_Pertes",
    "Distributions_Provende", "Sorties_Vente", "Parametres_Environnementaux",
)
