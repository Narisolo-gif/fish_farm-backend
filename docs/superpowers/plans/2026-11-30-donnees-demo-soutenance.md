# Données de démonstration (soutenance) — plan d'exécution

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** produire `outils/donnees_demo/sortie/donnees_demo_soutenance.xlsx`, rempli
de données réalistes au format du modèle d'import, et l'importer par l'API dans une
base vide `fishfarm_demo`, prête à filmer le 30/11/2026 au soir.

**Architecture :** un outil autonome dans `outils/donnees_demo/` :
- extraction : climat Open-Meteo et référentiels cités ;
- simulation pure : tables par feuille ;
- export Excel et contrôle de cohérence ;
- import par rejeu chronologique : vues de l'API appelées en interne, rôle réel,
  horloge `django.utils.timezone.now` simulée ;
- vérification « prêt à filmer ».

Aucun fichier de `apps/`, `config/`, des migrations ni de `requirements.txt` ne change.

**Tech Stack :** Python 3 (bibliothèque standard + `openpyxl==3.1.5`), Django 5.2 /
DRF (import seulement), `unittest` pour les modules purs, test runner Django pour
l'import, Docker Compose (service `backend`, base PostgreSQL `db`).

**Spec :** `docs/superpowers/specs/2026-11-30-donnees-demo-soutenance-design.md`
(§ 3 = scénario et bassins, § 4 = contraintes, § 7 = adaptations du modèle).

## Global Constraints

- Ne rien modifier dans `apps/`, `config/`, `requirements.txt`, ni dans les migrations.
- Références des données : **20 caractères au maximum**.
- Fuseau `Indian/Antananarivo` (UTC+3). Dates `AAAA-MM-JJ`, dates-heures
  `AAAA-MM-JJ HH:MM`, heure locale.
- Fin des données : **2026-11-30 06:00**, dernière mesure d'eau comprise. Dernière
  période de provende ≤ 2026-11-29. Aucun événement futur.
- Mesures d'eau : **06:00 et 15:00**, chaque jour, pour chaque bassin occupé (le 30/11 :
  06:00 seulement).
- Seuils de vente : tilapia **250 g**, carpe **300 g**. Calendrier des pesées : J30, J60,
  puis +15 jours, avec J = (date − date de mise en place) en jours.
- Traitement : **25 jours** prévus.
- Échantillon de pesée : **10 %**, arrondi au supérieur, des vivants (`ceil(n/10)`).
- Provende : périodes de 31 jours au plus, sans chevauchement pour une même cible et une
  même provende, quantités en **grammes entiers** ; type Traitement seulement en bassin
  de traitement. Une période ne chevauche jamais un changement de lots dans un hapa.
- Mortalités en détail daté dans `Mortalites_Pertes` ; colonnes totales vides.
- Graine par défaut : **2026**. Même graine → fichier identique, octet pour octet hors
  métadonnées.
- Chaque valeur simulée sans source porte la mention « hypothèse » dans
  `rapport_generation.md`.
- Commentaires, messages et noms en français. Un commit par tâche, messages
  conventionnels (`feat(outils): …`, `test(outils): …`, `docs: …`), avec la ligne
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Ne jamais commiter `.env`.

## Review Focus

1. **Collisions d'ordre le même jour** : sur un jour de pesée, la provende, les
   mortalités et les mesures doivent être enregistrées avant la pesée, sinon elles ne
   sont prises en compte qu'à la pesée suivante (README_TEST, l. 254). Test :
   `test_ordre_meme_jour` (tâche 6).
2. **Données climatiques manquantes en fin de période** : l'archive Open-Meteo a
   quelques jours de retard, et les jours absents jusqu'au 30/11 doivent être comblés,
   sans trou. Test : `test_combler_fin_de_periode` (tâche 2).
3. **Seuil atteint trop tôt** : une pesée de D ≥ 250 g avant le 30/11 ruine la clôture
   filmée. Test : `test_d_sous_seuil_jusqu_au_30` (tâche 4) et la règle `R07` du contrôle
   (tâche 4).
4. **Hapa partagé entre deux lots** : en traitement et en stock, les hapas sont réutilisés
   d'un lot à l'autre. Un chevauchement fait refuser l'ouverture ou la mise en stock.
   Test : règle `R03` (tâche 4).
5. **Import relancé sur une base non vide** : il doit s'arrêter avant toute écriture.
   Test : `test_refuse_base_non_vide` (tâche 6).

---

## Structure des fichiers

```
outils/__init__.py                      (vide : rend l'outil importable par manage.py test)
outils/donnees_demo/
  __init__.py
  README.md                             mode d'emploi pas à pas (quoi / pourquoi / comment)
  scenario_config.py                    dates clés, bassins, hapas, lots, effectifs (§ 3 du spec)
  schema.py                             feuilles et colonnes du fichier (contrat entre tâches)
  climat.py                             extraction Open-Meteo + nettoyage + cache
  referentiels/references.json          rationnement, croissance, mortalité, avec sources
  referentiels/climat_taolagnaro.json   cache du climat (généré, commité)
  simulation/eau.py                     paramètres d'eau
  simulation/biologie.py                croissance, ration, mortalité
  simulation/scenario.py                assemblage → tables
  controle.py                           règles de cohérence R01…R10
  exporter.py                           tables → xlsx (copie du modèle) + rapport
  importer.py                           xlsx → saisies ordonnées → API (Django)
  verifier.py                           vérification « prêt à filmer » (Django)
  generer.py                            point d'entrée : extraire → simuler → contrôler → exporter
  tests/test_*.py                       tests unittest des modules purs
  tests_django/test_import.py           tests Django de l'import et de la vérification
  sortie/                               fichier généré + rapport (commités)
```

Lancement des modules purs dans le conteneur, qui a Python et le dépôt monté sur
`/app` :
`docker compose exec backend python -m unittest discover -s outils/donnees_demo/tests -t .`

---

### Task 1 : socle et configuration du scénario

**Files :**
- Create : `outils/__init__.py`, `outils/donnees_demo/__init__.py`,
  `outils/donnees_demo/scenario_config.py`, `outils/donnees_demo/schema.py`,
  `outils/donnees_demo/tests/__init__.py`,
  `outils/donnees_demo/tests/test_scenario_config.py`

**Interfaces :**
- Produces :
  - `scenario_config.FIN_DONNEES: datetime` (2026-11-30 06:00 local, tz-aware).
  - `scenario_config.DEBUT_DONNEES: date` (2025-10-01).
  - `scenario_config.GRAINE = 2026`.
  - `BASSINS: list[Bassin]`, avec `Bassin(reference, nom, categorie, type_ouvrage,
    superficie_m2, capacite, hapas: tuple[str, ...])`.
  - `LOTS: dict[str, LotPlan]`, clés `"A" "B" "C" "D" "H1" "H2"`, avec
    `LotPlan(cle, espece, parcours, reference_lot, reference_gro | None,
    jalons: Jalons, effectif_alevins, hapas_traitement, hapas_stock: dict[str, str]
    (hapa → "GROSSISSEMENT"|"VENTE"), bassin_gro | None)`.
  - `Jalons(reproduction, ponte, eclosion, creation_lot | None, ouverture_traitement |
    None, cloture_traitement | None, mise_en_stock | None, ventes: tuple[date, ...],
    mise_en_place | None, cloture | None, evacuation | None)`.
  - `schema.FEUILLES: dict[str, tuple[str, ...]]` : les colonnes exactes de chaque
    feuille. On reprend le modèle et on ajoute ce que le spec § 7 prévoit :
    - feuille `Parametres_Environnementaux` ;
    - feuille `Sorties_Vente` ;
    - `Distributions_Provende` en périodes ;
    - `pourcentage_echantillon` dans `Pesees` ;
    - `date_evacuation` dans `Grossissement`.
  - `schema.ORDRE_FEUILLES: tuple[str, ...]`.

Valeurs à figer (spec § 3) :

| Bassin | Hapas |
|---|---|
| `BAS-REP-01` (tilapia) | — |
| `BAS-REP-02` (carpe) | — |
| `BAS-TRT-01` | `HAP-TRT-01` … `HAP-TRT-04` |
| `BAS-STK-01` | `HAP-STK-01` … `HAP-STK-06` |
| `BAS-GRO-01` | — |
| `BAS-GRO-02` | — |
| `BAS-GRO-03` | — |

| Lot | Jalons |
|---|---|
| **D** | éclosion 2026-03-08 ; traitement 2026-03-10 → 2026-04-04 ; stock 2026-04-04 ; ventes du hapa vente en mai, avec le solde avant le 19/05 ; mise en place 2026-05-19 ; pas de clôture (filmée) |
| **C** | traitement 2026-09-15 → 2026-10-10 ; stock 2026-10-10 ; pas de sortie (filmée) |
| **B** | lot 2026-11-03 ; ouverture 2026-11-05 ; pas de clôture (filmée) |
| **A** | ponte 2026-11-23 ; éclosion 2026-11-27 ; pas de lot (filmé) |
| **H2** | éclosion ≈ 2026-01-05 ; traitement 2026-01-08 → 2026-02-02 ; stock → 2026-03-20 ; mise en place 2026-03-20 dans `BAS-GRO-02` ; clôture et évacuation 2026-11-05 |
| **H1** | carpe `SANS_TRAITEMENT` ; éclosion 2025-11-20 ; stock 2025-11-25 ; mise en place 2026-01-15 dans `BAS-GRO-03` ; clôture et évacuation 2026-11-15 |

- [ ] **Step 1 : écrire les tests qui échouent** (`test_scenario_config.py`)

```python
def test_references_20_caracteres(self):
    refs = [b.reference for b in BASSINS] + [h for b in BASSINS for h in b.hapas] \
         + [l.reference_lot for l in LOTS.values()] \
         + [l.reference_gro for l in LOTS.values() if l.reference_gro]
    self.assertTrue(all(len(r) <= 20 for r in refs))
    self.assertEqual(len(refs), len(set(refs)))

def test_d_j195_le_30_novembre(self):
    self.assertEqual((date(2026, 11, 30) - LOTS["D"].jalons.mise_en_place).days, 195)
    self.assertIn(195, echeances_jusqua(200))  # 30, 60, 75, …, 195

def test_b_fin_prevue_le_30_novembre(self):
    self.assertEqual(LOTS["B"].jalons.ouverture_traitement + timedelta(days=25), date(2026, 11, 30))

def test_jalons_ordonnes_et_passes(self):
    # pour chaque lot : reproduction < ponte < eclosion ≤ creation ≤ ouverture < cloture_trt
    # ≤ mise_en_stock < ventes < mise_en_place < cloture ≤ evacuation, tous ≤ 2026-11-30
    ...

def test_hapas_traitement_libres_pour_a(self):
    self.assertTrue(set(LOTS["A"].hapas_traitement).isdisjoint(LOTS["B"].hapas_traitement))

def test_feuilles_du_modele_conservees(self):
    # les 13 feuilles de données du modèle sont dans FEUILLES avec leurs colonnes
    # d'origine, sauf Distributions_Provende (remplacée par la version en périodes) ;
    # plus les 2 nouvelles feuilles
    ...
```

- [ ] **Step 2 : lancer les tests, échec attendu.**
  Commande :
  `docker compose exec backend python -m unittest outils.donnees_demo.tests.test_scenario_config -v`
  Attendu : `ModuleNotFoundError`.
- [ ] **Step 3 : écrire `scenario_config.py` et `schema.py`.** Valeurs du tableau
  ci-dessus. `echeances_jusqua(jour_max) -> list[int]` va dans `scenario_config.py`.
- [ ] **Step 4 : relancer, tout passe (6 tests OK).**
- [ ] **Step 5 : commit.** Message : `feat(outils): configuration du scénario de démonstration`.
  Le spec et ce plan sont commités dans le même commit (`docs/superpowers/...`).

---

### Task 2 : climat de Taolagnaro et référentiels cités

**Files :**
- Create : `outils/donnees_demo/climat.py`,
  `outils/donnees_demo/referentiels/references.json`,
  `outils/donnees_demo/referentiels/climat_taolagnaro.json` (généré),
  `outils/donnees_demo/tests/test_climat.py`

**Interfaces :**
- Consumes : `DEBUT_DONNEES`, `FIN_DONNEES`.
- Produces :
  - `climat.JourClimat(jour: date, t_min: float, t_max: float, pluie_mm: float,
    rayonnement_mj: float, source: str)` ; `source` vaut `"open-meteo"` ou
    `"comblé"`.
  - `climat.telecharger(debut, fin) -> dict` : requête HTTP GET, sans en-tête
    d'identification.
  - `climat.nettoyer(brut: dict, debut, fin) -> list[JourClimat]`.
  - `climat.charger() -> list[JourClimat]` : lit le cache.
  - `references.charger_references() -> dict` : un `references.json` par clé
    (`rationnement`, `croissance`, `mortalite`, `traitement_hormonal`), chaque entrée
    `{valeurs, source, page_ou_section, statut: "publié"|"hypothèse"}`.

URL :
`https://archive-api.open-meteo.com/v1/archive?latitude=-25.03&longitude=46.99&start_date=…&end_date=…&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,shortwave_radiation_sum&timezone=Indian%2FAntananarivo`.

Nettoyage :
- valeurs nulles : interpolation linéaire ;
- jours absents en fin de période : moyenne des 7 derniers jours connus, marqués
  `comblé` ;
- `t_min ≤ t_max` (sinon permutation) ;
- bornes plausibles : 5–40 °C, sinon interpolation.

`references.json`, contenu minimal :

| Clé | Contenu |
|---|---|
| `rationnement` tilapia | 10 % à 1 g, 5 % à 10 g, 3 % à 50 g, 2 % à 150 g, 1,5 % à 250 g |
| `rationnement` carpe | courbe analogue |
| `croissance` | facteur de croissance selon la température (optimum 28 °C, nul sous 16 °C pour le tilapia) |
| `mortalite` | 10–20 % en traitement hormonal, 2–5 % au transfert, 5–10 % sur le cycle |

Chaque valeur cite sa source (manuels FAO de l'élevage du tilapia et de la carpe,
fiches WorldFish) ou porte le statut `hypothèse` si la référence exacte n'est pas
vérifiée.

- [ ] **Step 1 : tests qui échouent.**
  - `test_nettoyer_interpole_nulls` : un `null` au milieu donne la moyenne des voisins.
  - `test_combler_fin_de_periode` : brut jusqu'au 2026-11-25, fin au 2026-11-30 → 6
    jours `comblé`, sans trou.
  - `test_permute_min_max`.
  - `test_couverture_complete` : sur le cache commité, un jour par date de
    `DEBUT_DONNEES` à 2026-11-30.
  - `test_references_sourcees` : chaque entrée a `source` et `statut`.
- [ ] **Step 2 : lancer, échec attendu.**
- [ ] **Step 3 : écrire `climat.py`** (`urllib.request`, délai de 30 s) et `references.json`.
  CLI : `python -m outils.donnees_demo.climat --telecharger` écrit le cache.
- [ ] **Step 4 : télécharger le cache, puis relancer les tests, tout passe.**
  Commande : `docker compose exec backend python -m outils.donnees_demo.climat --telecharger`.
  Attendu : `≈ 426 jours, dont N comblés`.
- [ ] **Step 5 : commit.** Message : `feat(outils): climat de Taolagnaro et référentiels sourcés`.

---

### Task 3 : simulation des paramètres d'eau

**Files :**
- Create : `outils/donnees_demo/simulation/__init__.py`, `simulation/eau.py`,
  `tests/test_eau.py`

**Interfaces :**
- Consumes : `JourClimat`, `Bassin`.
- Produces :
  `eau.simuler_mesures(bassin: Bassin, jours: list[JourClimat],
  biomasse_kg: Callable[[date], float], episodes: list[Episode], rng) -> list[dict]`.
  Une ligne par mesure, aux clés de la feuille `Parametres_Environnementaux`.
  `Episode(debut: datetime, fin: datetime, effets: dict[str, float])` : par exemple
  `{"oxygene": -2.5}`.

Règles (spec § 6.2) :
- **Température de l'eau** : moyenne glissante sur 3 jours (étang) ou 1 jour (bassin
  bétonné) de `(t_min + t_max) / 2`, plus 1,5 °C. Aube = moyenne − 1,2 °C ;
  15:00 = moyenne + 1,0 °C.
- **Oxygène** : 15:00 = 7,5 − 0,12 × (T − 25) ; aube = valeur de 15:00 − 1,5 −
  0,004 × biomasse/100 m², borné à [2,0 ; 9,0].
- **pH** : 7,2 à l'aube, 7,9 à 15:00, ± 0,2.
- **Azote** :
  - ammoniac total = 0,02 + 0,0004 × biomasse/100 m², borné à 0,6 ;
  - nitrite = ammoniac × 0,3 ;
  - nitrate cumulatif, remis à 30 % tous les 21 jours (renouvellement d'eau).
- Deux décimales, bruit gaussien de faible amplitude.

- [ ] **Step 1 : tests qui échouent.**
  - `test_deux_mesures_par_jour` (06:00 et 15:00, et 06:00 seule le 2026-11-30).
  - `test_aube_plus_froide_et_moins_oxygenee`.
  - `test_hiver_austral` : moyenne de la température de l'eau en juillet comprise entre
    19 et 24 °C, en février entre 26 et 31 °C, sur le cache réel.
  - `test_episode_oxygene_bas` : pour D, l'aube du 2026-11-29 et celle du 2026-11-30
    sont en dessous du seuil d'attention tilapia grossissement (3 mg/L).
  - `test_deterministe` : même graine → mêmes lignes.
- [ ] **Step 2 : lancer, échec attendu.**
- [ ] **Step 3 : implémenter.**
- [ ] **Step 4 : relancer, tout passe.**
- [ ] **Step 5 : commit.** Message : `feat(outils): simulation des paramètres d'eau`.

---

### Task 4 : biologie, assemblage du scénario et contrôle de cohérence

**Files :**
- Create : `simulation/biologie.py`, `simulation/scenario.py`,
  `outils/donnees_demo/controle.py`, `tests/test_biologie.py`, `tests/test_scenario.py`

**Interfaces :**
- Consumes : tâches 1 à 3.
- Produces :
  - `biologie.poids_journalier(espece, poids_initial_g, temperatures: dict[date, float],
    debut, fin, refs, rng) -> dict[date, float]`.
  - `biologie.ration_g(espece, poids_g, effectif, refs) -> int`.
  - `biologie.mortalites(phase, effectif, debut, fin, refs, rng, pics: list[Pic]) ->
    list[Evenement]`, avec `Evenement(instant, type, quantite, cause | categorie,
    justification | None)`.
  - `scenario.construire(graine=GRAINE) -> dict[str, list[dict]]` : nom de feuille →
    lignes, aux colonnes exactes de `schema.FEUILLES`.
  - `controle.controler(tables) -> list[Ecart]`, avec `Ecart(regle: str, feuille: str,
    ligne: int, message: str)`. Une liste vide signifie un fichier conforme.

Règles de contrôle (le code de règle apparaît dans le message) :

| Code | Règle |
|---|---|
| R01 | références ≤ 20 caractères, uniques, et existantes dans leur feuille d'origine |
| R02 | aucune date après 2026-11-30 06:00 ; dernière provende ≤ 2026-11-29 |
| R03 | un seul lot par hapa à un instant donné |
| R04 | traitement : effectif initial du hapa − Σ morts et pertes datées = effectif final |
| R05 | écart de stock justifié |
| R06 | provende sans chevauchement, ≤ 31 jours, sans changement de lots dans la période, type Traitement seulement en bassin de traitement |
| R07 | D : toutes les pesées < 250 g ; H1 ≥ 300 g et H2 ≥ 250 g à la pesée du jour de clôture |
| R08 | pesées : uniquement aux échéances, sauf la pesée du jour de clôture de H1 et H2 ; échantillon ≥ `ceil(vivants/10)` |
| R09 | deux mesures d'eau par jour pour chaque bassin occupé (reproduction active, hapa occupé, lot de grossissement en place) |
| R10 | H2 évacué avant 2026-11-30 (`BAS-GRO-02` libre pour C) |

Paramètres de calage :

| Lot | Croissance | Effectifs |
|---|---|---|
| D | 15 g à la mise en place ; 228 g ± 4 à J180 ; poids attendu ≈ 255 g à J195, non écrit (pesée filmée) | 2 hapas × 4 000 alevins |
| H2 | ≈ 1,1 g/jour, de 15 g à ≈ 265 g en ≈ 230 jours | |
| H1 | 10 g → ≈ 320 g en 304 jours, ralentie de juin à août | 3 000 |

Survies : ≈ 85 % en traitement, ≈ 95 % en stock, ≈ 92 % en grossissement.

Épisodes datés de D :
- pic de mortalité le 2026-11-25 : cause « Manque d'oxygène », environ 0,8 % de
  l'effectif ;
- oxygène bas à l'aube du 2026-11-29 et du 2026-11-30 (tâche 3).

Pour B, des pertes par prédation pendant le traitement ; la perte de fin de cycle est
filmée, elle ne figure pas dans les données.

- [ ] **Step 1 : tests qui échouent.**
  - `test_croissance_ralentit_en_hiver` : gain journalier de juillet < gain de février,
    à poids comparable.
  - `test_ration_decroit_avec_poids` : % du poids vif décroissant.
  - `test_d_sous_seuil_jusqu_au_30` : dernière pesée de D = J180, < 250 g ; poids simulé
    au 30/11 ≥ 250 g.
  - `test_construire_conforme` : `controler(construire()) == []`.
  - `test_controle_detecte_hapa_partage` : une table modifiée à la main (deux lots dans
    `HAP-STK-01` le même jour) donne un `Ecart` R03.
  - `test_controle_detecte_reference_longue` : donne un `Ecart` R01.
  - `test_feuilles_et_colonnes` : chaque table a exactement les colonnes de
    `schema.FEUILLES`.
- [ ] **Step 2 : lancer, échec attendu.**
- [ ] **Step 3 : implémenter `biologie.py`, `scenario.py` et `controle.py`.**
  `construire` parcourt les jalons de `LOTS` et produit :
  - les bassins, les hapas ;
  - les provendes, un lot par type et par trimestre ;
  - les reproductions, avec `date_fin` = date de désactivation (une seule active par
    bassin et par espèce) ;
  - les pontes, les éclosions, les lots (A n'a pas de ligne `Lots`) ;
  - les traitements (une ligne par hapa), les stocks ;
  - les sorties vente, les grossissements, les pesées (classes de taille de
    l'échantillon) ;
  - les mortalités et pertes, la provende par périodes alignées sur les jalons et sur
    les veilles de pesée, et l'eau.
- [ ] **Step 4 : relancer, tout passe.**
- [ ] **Step 5 : commit.** Message : `feat(outils): simulation du scénario et contrôle de cohérence`.

---

### Task 5 : export Excel et rapport

**Files :**
- Create : `outils/donnees_demo/exporter.py`, `outils/donnees_demo/generer.py`,
  `tests/test_exporter.py`
- Produit (commité) : `outils/donnees_demo/sortie/donnees_demo_soutenance.xlsx`,
  `outils/donnees_demo/sortie/rapport_generation.md`

**Interfaces :**
- Consumes : `scenario.construire`, `controle.controler`, `schema`,
  `references.charger_references`.
- Produces :
  - `exporter.ecrire(tables, chemin_modele, chemin_sortie) -> None`.
  - `exporter.lire(chemin) -> dict[str, list[dict]]` : l'inverse exact, réutilisé par
    l'import.
  - `exporter.ecrire_rapport(tables, refs, graine, chemin) -> None`.
  - CLI : `python -m outils.donnees_demo.generer [--graine N]`, qui sort avec le code 1
    et liste les écarts si `controler` n'est pas vide.

Règles d'export :
- copie de `docs/modele_import_pisciculture.xlsx` ; le modèle lui-même n'est pas modifié ;
- lignes d'exemple supprimées ;
- styles d'en-tête repris pour les colonnes ajoutées (orange = conditionnel) ;
- nouvelles feuilles insérées après `Distributions_Provende` ;
- lignes ajoutées au `Dictionnaire` pour chaque colonne nouvelle ;
- dates en vraies dates Excel, avec le format `yyyy-mm-dd` ou `yyyy-mm-dd hh:mm` ;
- listes déroulantes conservées.

Contenu du rapport : graine, sources (avec leur statut), volumes par feuille, liste des
valeurs « hypothèse », récapitulatif par lot (dates, effectifs, poids).

- [ ] **Step 1 : tests qui échouent.**
  - `test_aller_retour` : `lire(ecrire(t)) == t`, sur une petite table.
  - `test_modele_intact` : l'empreinte SHA-256 du modèle est inchangée après l'export.
  - `test_libelles_listes` : les valeurs de liste écrites (`Tilapia`, `Clôturé`…)
    appartiennent à la feuille `Listes`.
- [ ] **Step 2 : lancer, échec attendu.**
- [ ] **Step 3 : implémenter.** Installer d'abord `openpyxl` dans le conteneur :
  `docker compose exec backend pip install openpyxl==3.1.5`.
- [ ] **Step 4 : relancer les tests, puis générer le fichier.**
  Commande : `docker compose exec backend python -m outils.donnees_demo.generer`.
  Attendu : `Contrôle : 0 écart`, puis les chemins du fichier et du rapport.
- [ ] **Step 5 : commit.** Message : `feat(outils): export du fichier de démonstration et rapport`.

---

### Task 6 : import par rejeu chronologique

**Files :**
- Create : `outils/donnees_demo/importer.py`, `outils/donnees_demo/tests_django/__init__.py`,
  `outils/donnees_demo/tests_django/test_import.py`

**Interfaces :**
- Consumes : `exporter.lire`. Le modèle du `ClientInterne` est
  `apps/grossissement/management/commands/seed_grossissement.py:41-64` : on recopie le
  principe, sans importer la commande. Les corps des requêtes ont pour modèle les briques
  de `tests/postman/generer_flux_complet.py:123-275`.
- Produces :
  - `importer.Saisie(instant: datetime, rang: int, role: str, methode: str,
    chemin: str, corps: dict, cle: str | None, feuille: str, ligne: int)`.
  - `importer.planifier(tables) -> list[Saisie]`, triée par `(instant, rang)`.
  - `importer.horloge(instant)` : context manager qui patche
    `django.utils.timezone.now`.
  - `importer.importer(chemin_xlsx, *, mot_de_passe) -> dict` : renvoie un
    récapitulatif.
  - CLI : `python outils/donnees_demo/importer.py <xlsx>`, qui lance `django.setup()`
    avec `DJANGO_SETTINGS_MODULE=config.settings`.

Correspondance des saisies :

| Saisie | Instant | Rôle |
|---|---|---|
| Bassins, hapas, provendes | `DEBUT_DONNEES` 07:00 | Directeur |
| Reproduction | `date_mise_en_place` 08:00 | Directeur |
| Désactivation `POST reproduction/reproductions/{id}/desactiver/` | `date_fin` 18:00 | Directeur |
| Ponte, éclosion, lot | date 09:00 | Directeur |
| Ouverture du traitement (`hapas` = lignes du lot) | `date_debut` 08:00 | Directeur |
| Mortalité / perte | son instant | Employé |
| Clôture du traitement `{date_cloture}` | `date_fin` 17:00 | Directeur |
| Mise en stock, avec `destination` par hapa (`Hapas.finalite`, ou `Stocks.finalite`) | `date_mise_en_stock` | Directeur |
| Vente | son instant | Directeur |
| Sortie vers le grossissement | `date_mise_en_place` | Directeur |
| Pesée | 10:00 | Employé |
| Période de provende | `date_fin + 1` à 00:05 | Employé |
| Mesure d'eau | son instant | Employé |
| Clôture du grossissement | `date_cloture` 16:00 | Directeur |
| Évacuation | `date_evacuation` 17:00 | Directeur |

Le `rang`, à instant égal, suit l'ordre : création → eau → mortalité → provende →
pesée → clôture → évacuation.

Les comptes `admin_demo`, `directeur_demo`, `gestionnaire_demo` et `employe_demo` sont
créés s'ils sont absents (mot de passe : variable d'environnement
`DEMO_MOT_DE_PASSE`, obligatoire). Le script refuse de tourner si la base contient
déjà un `Bassin`. Au premier statut HTTP inattendu, il s'arrête et affiche la feuille,
la ligne, le chemin et la réponse.

- [ ] **Step 1 : tests qui échouent** (Django, base de test).
  - `test_ordre_meme_jour` : pour un jour de pesée, `planifier` place la provende, les
    mortalités et l'eau avant la pesée.
  - `test_horloge` : dans `horloge(datetime(2026,5,19,10,tzinfo=…))`,
    `timezone.localdate() == date(2026,5,19)`.
  - `test_refuse_base_non_vide` : avec un `Bassin` existant, l'import lève une erreur
    avant toute écriture.
  - `test_import_mini` : un mini-classeur (1 tilapia complet sur 60 jours, construit par
    `scenario` avec des jalons réduits et écrit par `exporter`) s'importe. Résultat :
    lot `CLOTUREE`, `evacue_le` renseigné, `date_cloture` = date du fichier.
  - `test_refus_explicite` : une pesée avant la mise en place lève une erreur qui cite
    `Pesees`, la ligne et la réponse 400.
- [ ] **Step 2 : lancer, échec attendu.**
  Commande :
  `docker compose exec -e DEMO_MOT_DE_PASSE=x backend python manage.py test outils.donnees_demo.tests_django -v 2`.
- [ ] **Step 3 : implémenter `importer.py`.**
- [ ] **Step 4 : relancer, tout passe.**
  Lancer aussi `docker compose exec backend python manage.py test apps` : attendu, la
  suite existante reste au vert, sans changement.
- [ ] **Step 5 : commit.** Message : `feat(outils): import par rejeu chronologique avec horloge simulée`.

---

### Task 7 : vérification « prêt à filmer », import réel et mode d'emploi

**Files :**
- Create : `outils/donnees_demo/verifier.py`, `outils/donnees_demo/README.md` ;
  tests ajoutés dans `tests_django/test_import.py`
- Modify : `context/README.md` (une ligne vers l'outil), `CLAUDE.md` (une ligne dans la
  section Commandes)

**Interfaces :**
- Consumes : la base importée, les modèles et les vues de `apps/` (lecture et aperçus
  seulement).
- Produces : `verifier.verifier() -> list[str]` : une ligne `OK`/`ÉCHEC` par contrôle.
  CLI : code 1 si au moins un `ÉCHEC`.

Contrôles (à la vraie date, sans horloge) :

| Lot | Contrôles |
|---|---|
| A | une éclosion sans lot ; `HAP-TRT-03` et `HAP-TRT-04` vides |
| B | `GET traitement/{id}/apercu-cloture/` → `cloturable` vrai, `cloture_anticipee` faux |
| C | `POST lots-grossissement/apercu-sortie/` vers `BAS-GRO-02` → 200 |
| D | `ACTIF` ; `jour_de_cycle` = 195 ; `calendrier.prochaine_pesee` = 2026-11-30, sans retard ; au moins une alerte `OXYGENE` ou `MORTALITE_ELEVEE` ; aucune `POIDS_VENTE_ATTEINT` ; `apercu-cloture` refuse (seuil non atteint) |
| H1 et H2 | présents dans `historique-clotures/`, évacués |

Ces contrôles n'ont de sens que **le 30/11**. Lancés un autre jour, ils signalent
l'écart de date au lieu d'échouer en silence.

- [ ] **Step 1 : tests qui échouent.** `test_verifier_signale_date` : hors du 30/11, la
  première ligne est `ÉCHEC date`.
- [ ] **Step 2 : lancer, échec attendu.**
- [ ] **Step 3 : implémenter `verifier.py` et écrire le README** (en français, quoi /
  pourquoi / comment, résultats attendus).
  Étapes du README :
  1. Créer la base :
     `docker compose exec db psql -U fish_farm -c "CREATE DATABASE fishfarm_demo;"`
  2. Migrer :
     `docker compose exec -e DB_NAME=fishfarm_demo backend python manage.py migrate`
  3. Importer :
     `docker compose exec -e DB_NAME=fishfarm_demo -e DEMO_MOT_DE_PASSE=… backend python outils/donnees_demo/importer.py outils/donnees_demo/sortie/donnees_demo_soutenance.xlsx`
  4. Créer le compte du service IA :
     `docker compose exec -e DB_NAME=fishfarm_demo backend python manage.py creer_compte_service_ia`
  5. Vérifier :
     `docker compose exec -e DB_NAME=fishfarm_demo backend python outils/donnees_demo/verifier.py`
  6. Pour filmer : mettre `DB_NAME=fishfarm_demo` dans `.env` (non commité), puis
     `docker compose up -d`. Pour revenir à la base de travail, remettre l'ancienne
     valeur.
  7. Rejouer l'import : `DROP DATABASE fishfarm_demo;`, puis reprendre à l'étape 1.
- [ ] **Step 4 : dérouler les étapes du README sur la vraie base.** Attendus :
  - import terminé sans refus ; le récapitulatif affiche 6 lots, dont 2 clôturés et
    évacués, et D actif à J195 ;
  - `verifier.py` affiche uniquement des `OK` ;
  - `manage.py test apps` est vert sur la base de travail.
- [ ] **Step 5 : commit.** Message : `docs: mode d'emploi des données de démonstration`.
  Le commit contient `verifier.py`, le README, `context/README.md` et `CLAUDE.md`.
