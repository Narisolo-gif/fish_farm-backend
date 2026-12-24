# Données de démonstration pour la soutenance — conception

Date : 2026-11-30 · Soutenance : 2026-12-04 · Branche de départ : `release/1.1.0`

## 1. Intention

Montrer au jury, dans une **vidéo de 3 minutes au plus tournée le 30/11/2026**, que la
plateforme suit un cycle de production **entier, de la création d'un lot jusqu'à sa
clôture**. La base filmée doit être **propre** et remplie de données **réalistes**,
crédibles pour une pisciculture de la côte sud-est de Madagascar (région Anosy,
Taolagnaro) : élevage en hapas, étangs creusés et bassins bétonnés, carpe et tilapia.

Livrables :
1. un **fichier rempli** au format de `docs/modele_import_pisciculture.xlsx` ;
2. ce fichier **importé** dans une base vide par les vraies règles de l'application,
   prêt le 30/11 au matin, avant le tournage.

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Chaque étape de la vidéo (§ 3) est possible le 30/11 et tombe à la bonne échéance.
- Deux lots d'historique terminés : **H1 carpe**, **H2 tilapia**, profils de croissance
  différents.
- Paramètres d'eau **quotidiens, par bassin**, sur toute la période d'occupation,
  cohérents avec le climat de l'Anosy.
- Ration, mortalité et croissance **tirées de sources publiées** si possible, sinon
  simulées, avec la source ou la mention « hypothèse » dans le rapport.
- Processus **reproductible** : même graine → même fichier → même base.

**Non-objectifs**
- Aucune modification de l'application (`apps/`, `config/`, migrations,
  `requirements.txt`). L'outillage vit à part.
- Pas de prix ni d'acheteur pour les ventes. Pas de données réelles de l'exploitation.

**Anti-objectifs**
- Écriture directe en base qui contourne le registre ou les services.
- Dates incohérentes : durée d'étape irréaliste, clôtures le jour de l'import, mesures
  futures.
- Valeurs simulées présentées comme réelles.
- Alertes partout ou nulle part : les écarts sont **voulus et datés**.

## 3. Scénario de la vidéo et état de la base au 30/11 à 06:00

La vidéo enchaîne quatre lots de tilapia, chacun à une étape différente : un seul lot
ne peut pas, le même jour, être créé, traité 25 jours, stocké et grossi.

| Lot | Préparé par l'import (dates passées) | Filmé le 30/11 (vraie date) |
|---|---|---|
| **A** | reproduction (mi-octobre), ponte ≈ 23/11, éclosion ≈ 27/11, **pas de lot** | création du lot depuis l'éclosion, ouverture du traitement dans 2 hapas libres du bassin de traitement |
| **B** | lot ≈ 03/11, traitement ouvert le **05/11** (fin prévue le 30/11) dans 2 hapas du même bassin, mesures d'eau, mortalités et une perte datées, provende « Traitement » | consultation des mesures et des mortalités, **perte de fin de cycle**, aperçu puis **clôture du traitement** (dans les temps), **mise en stock mixte** (hapas grossissement + hapa vente) |
| **C** | traitement ≈ 15/09 → 10/10, **en stock depuis le 10/10** (hapas grossissement, ≈ 15 g fin novembre) | aperçu puis **sortie vers le grossissement** avec pesée initiale, vers l'étang libéré par H2 |
| **D** | cycle complet : reproduction début février, éclosion ≈ 08/03, traitement 10/03 → 04/04, stock 04/04 → 19/05 (hapas grossissement et vente, **vente partielle** en mai), grossissement depuis le **19/05** ; pesées J30 … J180 (dernière ≈ 228 g, sous le seuil) ; épisode récent : pic de mortalité ≈ 25/11, oxygène bas à l'aube le 29/11 et le 30/11 | tableau de bord du suivi, **explication IA** d'une alerte, puis **pesée finale J195** (≈ 255 g, échéance du jour), clôture et **évacuation** |
| **H1** | carpe, **sans traitement hormonal** (masculinisation propre au tilapia), grossissement ≈ février → clôture et évacuation mi-novembre (≥ 300 g, croissance lente en hiver austral) | consultable dans l'historique des clôtures |
| **H2** | tilapia, cycle complet, grossissement ≈ avril → clôture et évacuation début novembre | idem ; son étang accueille C |

Ordre de la vidéo : A → B → C → D. Pour D, tableau de bord et IA d'abord, clôture
ensuite, car un lot clôturé n'affiche plus d'alertes d'eau ni de mortalité.

Bassins (proposition, voir § 8) :

| Bassin | Type | Rôle |
|---|---|---|
| `BAS-REP-01` | étang | reproduction tilapia, reproductions successives, une seule active à la fois |
| `BAS-REP-02` | étang | reproduction carpe |
| `BAS-TRT-01` | bassin bétonné, 4 hapas | B occupe 2 hapas, A prend les 2 autres |
| `BAS-STK-01` | bassin bétonné, 6 hapas | C (2 hapas), B (2 grossissement + 1 vente), 1 libre |
| `BAS-GRO-01` | étang | D |
| `BAS-GRO-02` | étang | H2, puis C |
| `BAS-GRO-03` | étang | H1 |

## 4. Contraintes (vérifiées dans le code)

- **Références** : 20 caractères au maximum, la longueur de `LotGrossissement.code`.
- **Dates**, toutes jamais dans le futur :

  | Étape | Règle |
  |---|---|
  | Ouverture du traitement | refusée si un hapa a un mouvement après cette date |
  | Clôture du traitement | ≥ ouverture et ≥ dernier mouvement |
  | Mise en stock | ≥ clôture du traitement |
  | Fin d'une période de provende | ≤ aujourd'hui (`provende/services.py:211`) |
  | Pesée | strictement après la dernière pesée valide |
  | Saisie dans le passé | aucune limite (`JOURS_SAISIE_RETROACTIVE = None`) |

- **Clôture d'un lot de grossissement** : date = aujourd'hui, imposée
  (`grossissement/services.py:50`), et dernière pesée valide ≥ 250 g (tilapia) ou
  ≥ 300 g (carpe).
- **Seuil de vente le 30/11, pas avant** : l'avant-dernière pesée de D reste sous 250 g,
  sinon « fin de cycle possible » apparaît plus tôt.
- **Calendrier des pesées** : J = jours depuis la mise en place ; échéances J30, J60
  puis tous les 15 jours ; retard dès le lendemain de l'échéance (tolérance 0).
  30/11 = J195 pour D.
- **Alertes** : jamais stockées. Un lot non `ACTIF` n'affiche que les alertes de pesée
  et de vente (`grossissement/alertes_lot.py:141`). Les alertes à filmer portent donc
  sur D.
- **Bassins de grossissement** : au plus 2 lots actifs ; nouveau lot de même espèce
  refusé tant que le précédent n'est pas évacué.
- **Données de référence** (types de provende, causes, catégories de perte, seuils,
  rôles) : créées par les migrations, rien à importer.
- **Sources externes** consultées sans identité de l'utilisateur ni du projet.

## 5. Approches envisagées

| | Approche | Verdict |
|---|---|---|
| **A** | Rejeu chronologique du fichier par un script hors de `apps/`, qui appelle les vues de l'API en interne (comme `seed_grossissement`), chaque saisie faite par son rôle réel, l'horloge Django réglée sur la date de l'événement | **Retenue** |
| B | Appels HTTP à un serveur qui tourne, sans horloge | Écartée : toutes les clôtures tomberaient le jour de l'import |
| C | Écriture directe en base | Écartée : contourne le registre append-only ; indicateurs et alertes faux |

Horloge simulée sans toucher au code : tout le projet passe par `django.utils.timezone`
(vérifié : aucun `from django.utils.timezone import now`). Le script remplace
`django.utils.timezone.now` (`unittest.mock`), ce qui fixe aussi `localdate()` et
`auto_now_add`. L'horloge n'existe que pendant l'import ; le tournage se fait sur
l'application normale, à la vraie date.

## 6. Chaîne de traitement (ETL)

Dossier `outils/donnees_demo/`, hors `apps/` et non découvert par
`manage.py test apps`. Quatre étapes, chacune lançable seule :

```
1. extraire   → referentiels/*.json  (sources, cache versionné)
2. simuler    → scenario.json        (événements datés, graine fixe)
3. exporter   → sortie/donnees_demo_soutenance.xlsx + rapport_generation.md
4. importer   → base vide, par l'API, horloge simulée
```

### 6.1 Extraire

| Référentiel | Source | Forme |
|---|---|---|
| Climat journalier de Taolagnaro (≈ -25,03 ; 46,99), 2026-01-01 → 2026-11-30 : temp. air min/max, rayonnement, pluie | API d'archives Open-Meteo (NASA POWER en secours), sans clé | téléchargé une fois, cache JSON |
| Rationnement (% du poids vif par jour selon le poids), tilapia et carpe | manuels FAO, fiches WorldFish | retranscrit dans un JSON avec référence (titre, page) |
| Croissance (g/jour selon température et poids), durée de cycle | mêmes sources, élevage en hapa en Afrique de l'Est ou à Madagascar | idem |
| Mortalités de référence (traitement, transfert, grossissement) | idem | idem |
| Traitement hormonal du tilapia (17α-méthyltestostérone, 21–28 jours, en hapa) | FAO | idem |

Limite assumée : aucune donnée brute d'élevage n'est disponible en ligne. Le
« scraping » se limite au climat ; le reste sert de **paramètres** cités. Sans source,
la valeur est marquée « hypothèse » dans le rapport.

### 6.2 Simuler

Module Python pur (sans Django), graine fixe, qui produit la liste des événements datés
du § 3. Il peut reprendre les idées de `apps/grossissement/simulation.py` sans
l'importer.

- **Eau** :
  - température de l'eau dérivée de l'air, avec inertie (étang plus stable que bassin
    bétonné) : ≈ 20–23 °C en juin–août, ≈ 27–30 °C en décembre–mars ;
  - oxygène au plus bas à l'aube, au plus haut l'après-midi, en baisse avec la
    température et la biomasse ;
  - pH 6,8–8,5 avec un cycle jour/nuit ;
  - azote (ammoniac total, nitrite, nitrate) qui suit la biomasse et la provende
    cumulée, et retombe après un renouvellement d'eau.
- **Croissance** : poids moyen journalier = f(température, poids, espèce), calé sur les
  références, avec un léger bruit ; pesées aux échéances, contrainte « < 250 g à J180,
  ≥ 250 g à J195 » pour D.
- **Ration** : % du poids vif × biomasse estimée, par périodes de 31 jours au plus, sans
  chevauchement, une ligne par hapa, en grammes.
- **Mortalité et perte** : mortalité de fond, pics après manipulation (mise en stock,
  transfert), prédation par les oiseaux, fuite ; rattachées au bon hapa et au bon lot ;
  épisode récent de D (§ 3).

### 6.3 Exporter et contrôler

Copie du modèle : lignes d'exemple supprimées, feuilles remplies dans l'ordre du
Lisez-moi, listes déroulantes conservées, adaptations du § 7 ajoutées au Dictionnaire.
`rapport_generation.md` liste les sources, la graine, les volumes et les valeurs
simulées.

Un **contrôle** relit le fichier avant tout import :
- références ≤ 20 caractères et existantes dans leur feuille ;
- dates ordonnées et durées réalistes ;
- un lot par hapa à la fois ;
- traitement : effectif initial − morts et pertes datées = effectif final ;
- écart de stock justifié ;
- provende sans chevauchement ;
- mesures d'eau chaque jour, pour chaque bassin occupé ;
- contraintes du § 4 (seuil de D, J195 au 30/11, H2 évacué avant la sortie de C).

### 6.4 Importer

- **Base propre** : base dédiée `fishfarm_demo` ou volume Docker neuf, `migrate`, puis
  comptes de démonstration (un par rôle, mots de passe dans `.env`).
- Le script lit le fichier, trie les saisies par date-heure (à égalité, ordre logique
  des étapes), puis pour chacune :
  - règle l'horloge sur la date de la saisie ;
  - choisit le rôle : Employé pour les saisies de terrain ; Directeur pour les
    clôtures, mises en stock, sorties et ventes ;
  - appelle la vue de l'API ;
  - garde la correspondance référence → identifiant.
- Pour une période de provende, l'horloge est réglée au lendemain de `date_fin` : la
  fin enregistrée est 23:59.
- Arrêt au premier refus de l'API, avec la ligne du fichier en cause. Rejouable sur une
  base vidée.
- **Vérification finale « prêt à filmer »** au 30/11 à 06:00, qui tente chaque action
  de la vidéo par son aperçu, sans rien écrire :

  | Lot | Vérification |
  |---|---|
  | A | éclosion sans lot, 2 hapas de traitement libres |
  | B | aperçu de clôture `cloturable` et dans les temps |
  | C | aperçu de sortie valide, étang GRO-02 évacué |
  | D | actif, J195, prochaine pesée le 30/11, au moins une alerte d'eau ou de mortalité, dernière pesée < 250 g |

  Le script affiche aussi un récapitulatif comparé au rapport de génération.

## 7. Adaptations du modèle d'import

Validées :
1. **Nouvelle feuille `Parametres_Environnementaux`** : `reference_bassin |
   date_heure_prelevement | temperature_eau | temperature_air | oxygene | ph | nitrite |
   nitrate | ammoniac | observation` (°C, mg/L).
2. **`Distributions_Provende` en périodes** : `reference_bassin | reference_hapa |
   reference_provende | date_debut | date_fin | quantite_g | observation`, une ligne par
   hapa (hapa vide en grossissement), comme `POST consommations-provende/periode/`.

Proposées sans objection (le modèle ne permet pas d'écrire ce que l'API exige) :

3. **Nouvelle feuille `Sorties_Vente`** : `reference_lot | reference_bassin |
   reference_hapa | date_heure_sortie | quantite | observation`.
4. **`Traitements` : une ligne par hapa**, le lot répété, `effectif_initial` du hapa.
5. **`Pesees` : colonne `pourcentage_echantillon`**, les classes de taille décrivant
   l'échantillon (somme des lignes = poissons pesés, pas l'effectif du lot).
6. **`Grossissement` : colonne `date_evacuation`**.

## 8. Décisions prises par moi (à corriger si besoin)

- **Mesures d'eau : deux par jour et par bassin** (06:00 et 15:00), car les règles de
  l'application jugent l'aube (04:00–07:00) et l'après-midi (12:00–18:00). Le 30/11,
  seule la mesure de 06:00 existe.
- **Mortalités en détail daté** dans `Mortalites_Pertes` ; colonnes totales de
  `Reproduction` et `Traitements` vides (le Lisez-moi interdit les deux).
- **Plan des bassins** du § 3 : étangs creusés pour la reproduction et le grossissement,
  bassins bétonnés à hapas pour le traitement et le stock ; tailles et capacités d'une
  petite exploitation.
- **H1 sans traitement hormonal** (point métier : la masculinisation concerne le
  tilapia).
- **D mis en place le 19/05** (J195 le 30/11) plutôt que J165 : plus réaliste à travers
  l'hiver austral.
- Dossier `outils/donnees_demo/`, `openpyxl` installé pour l'outil seul ; un commit par
  étape (`feat(outils): …`, `docs: …`).

## 9. Laissé à la réalisation

Structure interne des modules, formules exactes (inertie thermique, oxygène, azote),
volumes précis, format du cache, tests de l'outil.
