# Rapport de génération des données de démonstration

Graine : 2026. Données arrêtées au 2026-11-30 06:00 (heure de Taolagnaro).

## Sources

| Rubrique | Entrée | Statut | Source |
|---|---|---|---|
| rationnement | tilapia | hypothèse | Rakocy J.E. (1989), Tank Culture of Tilapia, SRAC Publication n° 282 (tableau de rationnement) ; FAO, Cultured Aquatic Species Information Programme, Oreochromis niloticus |
| rationnement | carpe | hypothèse | FAO, Cultured Aquatic Species Information Programme, Cyprinus carpio (pratiques d'alimentation en étang) |
| croissance | tilapia | hypothèse | FAO, Cultured Aquatic Species Information Programme, Oreochromis niloticus (biologie : croissance optimale 25–30 °C, arrêt vers 16 °C) ; El-Sayed A.-F.M. (2006), Tilapia Culture, CABI |
| croissance | carpe | hypothèse | FAO, Cultured Aquatic Species Information Programme, Cyprinus carpio (croissance optimale 23–30 °C, ralentie sous 13 °C) |
| croissance | modele_tgc | publié | Iwama G.K. et Tautz A.F. (1981), A simple growth model for salmonids in hatcheries, Canadian Journal of Fisheries and Aquatic Sciences 38 : 649–656 (coefficient de croissance thermique, TGC) |
| mortalite | traitement_hormonal | hypothèse | Popma T.J. et Green B.W. (1990), Sex Reversal of Tilapia in Earthen Ponds, Auburn University, Research and Development Series n° 35 |
| mortalite | stock_alevinage | hypothèse | FAO, Cultured Aquatic Species Information Programme, Oreochromis niloticus (nurserie) |
| mortalite | grossissement | hypothèse | FAO, Cultured Aquatic Species Information Programme, Oreochromis niloticus et Cyprinus carpio (grossissement en étang) |
| traitement_hormonal | tilapia | hypothèse | Popma T.J. et Green B.W. (1990), Sex Reversal of Tilapia in Earthen Ponds, Auburn University ; FAO, Oreochromis niloticus |
| climat | taolagnaro | publié | Open-Meteo, API d'archives (réanalyse ERA5), téléchargé par climat.py |

« publié » : valeur vérifiée sur la source ; « hypothèse » : ordre de grandeur cohérent avec la source, à confirmer.

## Hypothèses de simulation (valeurs simulées, sans source directe)

- Facteur « étang » sur la ration de grossissement : {'TILAPIA': 0.71, 'CARPE': 0.63} (productivité naturelle de l'étang, IC visé ≈ 1,6 tilapia, ≈ 1,9 carpe).
- Survie en grossissement tirée entre 0.92 et 0.94.
- Part du stock placée en hapa « Vente » : 18% ; première vente : 60% du hapa.
- Bruit de mesure des pesées : ± 1.5% ; échantillon de 10 %, classes de taille 20 / 60 / 20 %.
- Paramètres d'eau dérivés du climat réel (inertie, cycle jour/nuit, biomasse) ; ammoniac et nitrite à 0 sous 0,10 mg/L (limite de détection d'un kit).
- Épisode voulu : oxygène bas à l'aube les 29 et 30/11 dans BAS-GRO-01 et pic de mortalité « Manque d'oxygène » le 29/11 (lot D), pour l'alerte expliquée par l'IA.
- Pertes datées : fuite de hapa (B), prédation par les hérons (D, H1), débordement du moine (H2).

## Volumes par feuille

| Feuille | Lignes |
|---|---|
| Bassins | 7 |
| Hapas | 10 |
| Provendes | 14 |
| Reproduction | 5 |
| Ponte | 6 |
| Eclosion | 6 |
| Lots | 5 |
| Traitements | 8 |
| Stocks | 9 |
| Grossissement | 3 |
| Pesees | 138 |
| Mortalites_Pertes | 462 |
| Distributions_Provende | 238 |
| Sorties_Vente | 2 |
| Parametres_Environnementaux | 2546 |

## Lots

| Lot | Référence | Espèce | Jalons | Lot de grossissement |
|---|---|---|---|---|
| H1 | LOT-2025-C01 | CARPE | éclosion 2025-11-17, stock 2025-11-25, mise en place 2026-01-15, clôture 2026-11-15 | GR-2026-C01 |
| H2 | LOT-2026-T01 | TILAPIA | éclosion 2026-01-02, traitement 2026-01-08, clôture traitement 2026-02-02, stock 2026-02-02, mise en place 2026-03-20, clôture 2026-11-05 | GR-2026-T01 |
| D | LOT-2026-T02 | TILAPIA | éclosion 2026-03-08, traitement 2026-03-10, clôture traitement 2026-04-04, stock 2026-04-04, mise en place 2026-05-19 | GR-2026-T02 |
| C | LOT-2026-T03 | TILAPIA | éclosion 2026-09-12, traitement 2026-09-15, clôture traitement 2026-10-10, stock 2026-10-10 | — |
| B | LOT-2026-T04 | TILAPIA | éclosion 2026-11-01, traitement 2026-11-05 | — |
| A | LOT-2026-T05 | TILAPIA | éclosion 2026-11-27 | — |

## Valeurs attendues à l'écran le 30/11

- D (LOT-2026-T02) : poids_30_11 = 255.0, effectif_30_11 = 4797, jour_de_cycle = 195
- C (LOT-2026-T03) : poids_30_11 = 15.0, effectif_30_11 = 6438
- B (LOT-2026-T04) : HAP-TRT-01 = 3393, HAP-TRT-02 = 3257

## Étapes filmées (absentes des données)

- A : création du lot depuis l'éclosion ECL-2026-T05, ouverture du traitement (HAP-TRT-03, HAP-TRT-04).
- B : perte de fin de cycle, clôture du traitement, mise en stock (HAP-STK-03 et 04 grossissement, HAP-STK-05 vente).
- C : sortie vers BAS-GRO-02 avec pesée initiale.
- D : suivi, explication IA, pesée finale J195, clôture, évacuation.
