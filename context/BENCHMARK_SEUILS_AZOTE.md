# Seuils d'alerte des composés azotés (ammoniac, nitrite, nitrate)

État au 2026-11-26. Seuils **PROVISOIRES**, chargés par les migrations `monitoring` 0004 et 0006 (NH3 toxique) et modifiables dans l'admin (`/admin/monitoring/seuilalerte/`). Ce document reprend la démarche du rapport « Seuils alerte ferme piscicole Anosy » (`fish-farm-ai/reports/`) : il compare la règle demandée aux sources et explique les valeurs retenues.

## 1. Demande de l'exploitation

L'ammoniac, le nitrite et le nitrate doivent toujours avoisiner 0 : une valeur supérieure à 0 et inférieure ou égale à 0,25 ppm est inquiétante (**attention**), une valeur supérieure à 0,25 ppm est **critique**. Dans l'eau, 1 ppm = 1 mg/L.

## 2. Ce que disent les sources

| Composé | Valeur | Sens | Source |
|---|---|---|---|
| Ammoniac toxique (NH3) | < 0,05 mg/L | à ne pas dépasser (tilapia) | Kubitza 2026 (GSA) ; MSD : « non considéré comme nocif » |
| Ammoniac toxique (NH3) | 0,1 à 0,2 mg/L | concentration d'alerte (10 % de la CL50 96 h) | Kubitza 2026 (GSA) |
| Ammoniac toxique (NH3) | 0,1 mg/L | croissance du tilapia réduite de 28 % | Kubitza 2026 (GSA) |
| Ammoniac toxique (N-NH3), CL50 96 h | tilapia 1,4–2,6 ; carpe 1,13–1,30 mg/L | létal : la carpe est plus sensible | Kubitza 2026 (GSA), tableau 2 |
| Azote ammoniacal total | 0,76 mg/L à pH 8 ; environ 0,12 mg/L à pH 9 (28 °C) | équivalent du plafond de 0,05 mg/L de NH3 | Kubitza 2026 (GSA), tableau 1 |
| Azote ammoniacal total | < 1 mg/L | toléré par les poissons d'eau douce | MSD Veterinary Manual |
| Azote ammoniacal total | 3–4 mg/L | supporté par carpes et tilapias en étang tropical | FAO, *Site selection for aquaculture* (AC175E) |
| Nitrite | 0 | valeur normale | MSD Veterinary Manual |
| Nitrite (NO2-N) | ≤ 0,1 mg/L | à ne pas dépasser en eau douce | FAO AC175E (Wickins 1982) |
| Nitrite | 0,10 mg/L | toxique dès ce niveau | UF/IFAS, *Nitrite in fish ponds* |
| Nitrite | 0,3–0,5 mg/L | exposition chronique : croissance et résistance aux maladies réduites | Kubitza 2026 (GSA) |
| Nitrite (N-NO2), CL50 96 h | tilapia 8–338 (selon les chlorures) ; carpe 20 mg/L | létal | Kubitza 2026 (GSA), tableau 2 |
| Nitrate | < 20 mg/L | valeur de référence normale en eau douce | MSD Veterinary Manual |
| Nitrate (N-NO3) | ≤ 25 mg/L acceptable ; > 100 mg/L à surveiller | gestion | Kubitza 2026 (GSA) |
| Nitrate (N-NO3) | < 100 mg/L | aucun effet connu sur les poissons | FAO AC175E |
| Nitrate (N-NO3), tilapia | < 500 mg/L | limite en circuit fermé intensif | Kubitza 2026 (GSA) |

## 3. Valeurs retenues (les deux espèces, les trois stades)

| Règle `SeuilAlerte` | Attention | Critique | Pourquoi |
|---|---|---|---|
| `AMMONIAC` | > 0 mg/L | > 0,25 mg/L | Règle demandée, **confirmée** par les sources. On saisit l'azote ammoniacal total sans correction par le pH et la température. Or la part toxique augmente avec eux : l'après-midi, à pH 9 et 28 °C, 0,12 mg/L de total suffit à atteindre le plafond de 0,05 mg/L de NH3. 0,25 couvre ce cas défavorable. |
| `NITRITE` | > 0 mg/L | > 0,25 mg/L | Règle demandée, **confirmée**. La valeur normale est 0 ; 0,1 est la limite recommandée ; l'effet chronique apparaît vers 0,3. |
| `NITRATE` | ≥ 20 mg/L | ≥ 100 mg/L | Règle demandée **non retenue** : le nitrate est peu toxique et toute eau de bassin en contient. Avec 0 / 0,25, l'alerte serait critique en permanence (1 à 5 mg/L dans les données actuelles). Les seuils retenus viennent des sources. |

| `AMMONIAC_TOXIQUE` (NH3 estimé) | ≥ 0,02 mg/L | ≥ 0,05 mg/L | Le NH3 n'est pas mesuré : Django l'estime à partir de l'ammoniac total, du pH et de la température de l'eau de la même mesure (section 3 bis). 0,05 est le plafond recommandé (GSA ; MSD : « non nocif » en dessous). 0,02 laisse une marge : la croissance du tilapia est encore à 97 % de la normale à 0,01, à 93 % à 0,05. |

### 3 bis. Estimation du NH3 (Emerson et al. 1975, tables FAO)

pKa = 0,09018 + 2729,92 / (T + 273,15), avec T la température de l'eau en °C ; part de NH3 = 1 / (10^(pKa − pH) + 1) ; NH3 = ammoniac total × part. Exemples pour 0,25 mg/L d'ammoniac total :

| Eau | Part de NH3 | NH3 | Alerte `AMMONIAC_TOXIQUE` |
|---|---|---|---|
| pH 7, 28 °C | 0,69 % | 0,0017 mg/L | aucune |
| pH 8, 20 °C | 3,81 % | 0,0095 mg/L | aucune |
| pH 8, 30 °C | 7,43 % | 0,0186 mg/L | aucune |
| pH 9, 28 °C | 41,16 % | 0,1029 mg/L | critique |

`AMMONIAC_ELEVE` (règle de l'exploitation sur le total) reste en place : les deux alertes se complètent. La première signale toute présence d'ammoniac, la seconde son danger réel du moment. Une donnée manquante (ammoniac, pH ou température) empêche l'estimation : rien n'est deviné.

- **Espèces.** Les valeurs sont les mêmes pour la carpe et le tilapia. La carpe est plus sensible, mais la règle demandée est déjà plus prudente que les sources pour les deux espèces.
- **Format de l'alerte.** Codes `AMMONIAC_ELEVE`, `NITRITE_ELEVE` et `NITRATE_ELEVE`, une alerte par composé, jugée sur la dernière mesure du bassin depuis la mise en place du lot. `valeurs` : `valeur_mg_l`, `date_heure_mesure`, `moment`, `age_heures`, `groupe_especes`, `stade`.

## 4. Points à confirmer avec l'exploitant

1. **Forme lue sur les bandelettes** : ion (NO2-, NO3-) ou azote (NO2-N, NO3-N) ? Les seuils des sources sont souvent exprimés en azote ; 1 mg/L de NO3-N correspond à 4,4 mg/L de NO3-. Les seuils retenus s'appliquent à la valeur saisie telle quelle, ce qui est prudent si la bandelette donne l'ion.
2. **Niveau « attention » inatteignable depuis le formulaire.** Le formulaire du frontend propose ammoniac 0 / 0,5 / 1…, nitrite 0 / 1 / 5… et nitrate 0 / 10 / 20 / 25 / 50 / 100 / 250 mg/L. Pour l'ammoniac et le nitrite, toute valeur non nulle choisie est donc critique, et l'attention (de 0 à 0,25) ne peut pas être saisie. Il faut ajouter des graduations fines (0,1 ; 0,25) si la bandelette les propose (dépôt frontend).
3. **Traces permanentes.** Les données de démonstration (nitrite 0,05, ammoniac 0,02) déclenchent une alerte « attention » sur chaque lot. C'est voulu (« doit avoisiner 0 ») ; à revoir si l'exploitant juge ces traces normales.
4. **Mesures du pH et de la température** : prises au même moment que l'ammoniac (même prélèvement) ; le pH monte l'après-midi (photosynthèse), une mesure du matin sous-estime alors le NH3 de l'après-midi.
5. **Les deux alertes ammoniac** : faut-il garder `AMMONIAC_ELEVE` sur le total une fois le NH3 estimé ? Gardée pour l'instant (règle demandée).

## Sources

- Kubitza F., *Water quality impacts on health and performance of fish and shrimp, Part 3: the nitrogenous compounds ammonia, nitrite and nitrate*, Global Seafood Alliance, 2026 : https://www.globalseafood.org/advocate/water-quality-impacts-on-health-and-performance-of-fish-and-shrimp-part-3-the-nitrogenous-compounds-ammonia-nitrite-and-nitrate/
- FAO, *Site selection for aquaculture: chemical features of water* (AC175E), section azote : https://www.fao.org/4/ac175e/AC175E18.htm
- MSD Veterinary Manual, *"Normal" reference ranges for routine water quality analysis* : https://www.msdvetmanual.com/multimedia/table/normal-reference-ranges-for-routine-water-quality-analysis
- UF/IFAS, *Nitrite in fish ponds* : https://irrec.ifas.ufl.edu/media/irrecifasufledu/teach-aquaculture-/module-5/Nitrite-in-Fish-Ponds.pdf
- SRAC 4603, *Managing ammonia in fish ponds* : https://www.srac.msstate.edu/pdfs/Fact%20Sheets/4603%20Managing%20Ammonia%20in%20Fish%20Ponds.pdf
- Revue sur le bien-être du tilapia du Nil (PMC12089788), azote ammoniacal total optimal < 2 mg/L : https://pmc.ncbi.nlm.nih.gov/articles/PMC12089788/ (citée d'après un résumé de recherche ; l'article n'a pas pu être lu en entier).
