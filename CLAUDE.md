# Fish Farm Backend

Backend de gestion d'une pisciculture (carpe, tilapia) : reproduction → ponte → éclosion → lot → traitement (hapas) → mise en stock → sortie de stock → grossissement.

## Stack
- Django 5.2, Django REST Framework, SimpleJWT (accès 30 min, refresh 7 j, rotation + blacklist), django-cors-headers (front sur `http://localhost:3000`).
- PostgreSQL 16 via Docker Compose (services `backend` et `db`, variables DB dans `.env`).
- `AUTH_USER_MODEL = "core.Utilisateur"` (AbstractUser + FK `Role` + `statut`). Rôles : `Administrateur` (support), `Directeur` (production), `Gestionnaire` (comptes, lecture), `Employé` (saisies de terrain), et le rôle technique `Service IA` (hors `TOUS`, seule action `contexte_ia` ; compte créé par `manage.py creer_compte_service_ia`, invisible dans `/api/users/` et `/api/roles/`) ; libellés dans `apps/core/roles.py`. Droits : matrice unique `MATRICE` + `PermissionMatrice` (`apps/core/permissions.py`), chaque viewset déclare sa `ressource` ; refus par défaut ; test de couverture `apps/core/tests/test_matrice_couverture.py`. Garde-fou : seul l'Administrateur attribue le rôle Administrateur ou agit sur un compte Administrateur, `is_superuser` ou `is_staff`. Filet : `DEFAULT_PERMISSION_CLASSES` = `UtilisateurActif`.
- Routes : `config/urls.py`, un préfixe par app sous `/api/v1/<app>/` ; login JWT `/api/auth/login/`, refresh `/api/auth/refresh/`.

## Commandes
```powershell
docker compose up -d --build
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py test apps
```
Données de démonstration (soutenance) : `outils/donnees_demo/` (hors `apps/`), simulation au format de `docs/modele_import_pisciculture.xlsx`, import par rejeu chronologique via l'API dans la base `fishfarm_demo`, fiche de tournage ; voir `outils/donnees_demo/README.md`.
Tests Postman : `tests/postman/` ; collection en vigueur `flux_complet.postman_collection.json`, **générée** par `tests/postman/generer_flux_complet.py` (chaque étape jouée par son rôle réel, refus 403/401 sans écriture, rejouable, remplit une base de démonstration) et rejouée par `apps/core/tests/test_collection_flux_complet.py`. Collection E2E historique 00→12 sur base vide ; ancienne collection grossissement dans `tests/postman/archives/`. Voir `tests/postman/README_TEST.md`.

## Lien avec le service IA (`../fish-farm-ai`, FastAPI)
- Service séparé qui **explique** en langage naturel les alertes produites ici (constat / explication / action proposée). Contexte et feuille de route : `../fish-farm-ai/CLAUDE.md` (sections 2, 7, 9, 10, 11). Référence du jury : le manuel de stage `J:\M2\fish_farm_project\manuel_stage\Manuel_eBIHAR_etu_001644.docx`, qui prime en cas de doute.
- **Django est la source de vérité** : il calcule les indicateurs et produit les alertes, chacune sur un **seuil ou une règle explicite défini ici**. Le service IA ne calcule rien, ne détecte rien et ne lit jamais la base : il passe par l'API Django (compte de service en lecture seule, JWT) et ne reçoit que des agrégats.
- Contrat partagé : `GET /api/v1/grossissement/lots-grossissement/{id}/suivi/` ; il est reflété côté IA par `app/schemas/suivi.py`. Toute modification de ce contrat (en particulier `alertes`) se reporte dans ce schéma et dans les données simulées `app/mock_data.py` (tâche 2.4 de la feuille de route).
- Contexte d'élevage (tâche 2.3) : `GET …/lots-grossissement/{id}/contexte-ia/?date_reference=`, en lecture seule. Il reprend les blocs `lot`, `dernieres_valeurs`, `alertes`, `seuil` et `calendrier.prochaine_pesee` du suivi, et ajoute `contexte_elevage` : agrégats sur 7 jours (`FENETRE_CONTEXTE_JOURS`), fonctions pures dans `agregats.py`, lecture de la base dans `contexte_ia.py`. **Aucune donnée brute, aucun texte libre, aucune identité** (test `test_aucune_donnee_brute`). Exemple : `docs/contrats/contexte_ia.exemple.json` ; justification des champs : `context/CONTEXTE_IA_DONNEES.md`.
- Explication d'une alerte (tâche 3.4) : `POST …/lots-grossissement/{id}/expliquer-alerte/` `{code_alerte}`.
  - Droits : `MATRICE` `expliquer_alerte` = `TOUS`, sans `Service IA`.
  - Django appelle `{AI_SERVICE_URL}/api/v1/ai/analyze` avec `X-Service-Token` (`AI_SERVICE_TOKEN`) et seulement `{lot_id, code_alerte}`. Le client est dans `apps/grossissement/service_ia.py` (httpx, délai `AI_SERVICE_TIMEOUT_S` de 45 s).
  - Réponses : 404 si l'alerte a disparu, 503 avec un message simple sinon, sans aucun détail technique du service IA.
  - Débit : 10 par minute et par utilisateur.
  - Voir `context/EXPLICATION_ALERTE_IA.md` et `docs/contrats/expliquer_alerte.exemple.json`.
- La plateforme reste utilisable sans le service IA.
- Feuille de route côté Django (étape 2) : 2.1 catalogue unique des alertes, 2.2 alertes de mortalité, d'oxygène et de température à seuils explicites et configurables, 2.3 contexte d'élevage agrégé pour le service IA.

## Consignes de travail
- Le développeur est apprenti : expliquer chaque étape simplement, en français (**quoi / pourquoi / comment**), et montrer comment vérifier (commande, résultat attendu).
- Un commit par tâche, messages conventionnels en français (`feat(grossissement): …`, `docs: …`, `test: …`). Ne jamais commiter `.env`, ni les sauvegardes SQL.
- Signaler toute ambiguïté métier au lieu de la trancher en silence.

## Documentation
Index : `context/README.md`. Règles métier de référence : `context/REGLES_DE_GESTION_FISH_FARM.md` ; intégration frontend : `context/GUIDE_INTEGRATION_FRONTEND.md` ; contrats JSON : `docs/contrats/`. Les documents de `context/archives/` sont obsolètes. Tout changement de règle dans le code se reporte dans ces documents.

## Apps (`apps/`)
| App | Modèles principaux |
|---|---|
| core | Role, Utilisateur |
| bassins | Bassin (catégorie, statut), Hapa |
| environnement | ParametreEnvironnemental |
| reproduction | Reproduction, Ponte |
| ecloserie | Eclosion (FK Ponte) |
| lots | Lot (OneToOne Eclosion ; `espece`, `stade`, `parcours_production`) |
| traitement | Traitement (OneToOne Lot), TraitementHapa |
| stocks | MiseEnStock (OneToOne Lot, `finalite` calculée), MiseEnStockHapa (`destination`) |
| provende | TypeProvende, Provende, ConsommationProvende |
| effectifs | MouvementEffectif, EvenementMortalitePerte, CauseMortalite, CategoriePerte, BlocageSaisie, SortieStock, SortieStockLigne |
| grossissement | LotGrossissement, Pesee (une par lot et par date), IndicateurLot (cache dérivé, OneToOne Pesee) |
| monitoring | SeuilAlerte (seuils d'alerte configurables dans l'admin ; `seuils.py` pur, `services.seuils_applicables`) |

## Registre `effectifs` (cœur du métier)
- `MouvementEffectif` est un journal **append-only** : `save()` sur un objet existant et `delete()` lèvent une erreur. Une correction se fait **uniquement** par un mouvement `ANNULATION` lié (`annule_mouvement`), via `annuler_mouvement`.
- Les effectifs ne sont jamais stockés : ils se calculent avec Σ(sens × quantité) dans `apps/effectifs/calculs.py` (`effectif_vivant`, `effectifs_du_bassin`, `effectifs_par_hapa`).
- **Un hapa = un lot à la fois.** Présence d'un lot : rejeu ordonné (date, id) des mouvements d'un compartiment bassin/hapa/espèce (`rejouer_compartiment`, `lots_presents`, `lots_presents_dans_hapa`, `effectifs_lot`) ; un mouvement sans lot va au lot seul présent, un compartiment vide n'a plus de lot. Toute mortalité ou perte est rattachée au lot présent (`lot_origine`, exposé `id_lot`, filtre `?lot=`). Effectif d'un lot : `GET /api/v1/lots/{id}/effectif/?date=`. Ouverture de traitement refusée si un hapa a un mouvement après la date d'ouverture. Migration `effectifs` 0009 (`apps/effectifs/rattrapage.py`) : rattrapage des mortalités et pertes historiques sans lot (seule exception au append-only : `lot_origine` vide complété).
- Toute opération qui fait bouger des poissons (traitement, mise en stock, mortalité/perte, sortie) écrit ses mouvements via `apps/effectifs/services.py` (`enregistrer_mouvement_operation`), dans la même transaction.
- La mortalité, la perte et les sorties de stock sont **centralisées dans `effectifs`**, et la consommation dans `provende.ConsommationProvende`. Il n'y a pas de modèle de mortalité ou de consommation par domaine.
- **Provende par période** (retour 4) : une `ConsommationProvende` couvre `date_debut` → jour de `date_distribution` (la fin), quantité en kg avec 3 décimales (saisie en grammes).
  - Saisie : `provende.services.enregistrer_periode` (`POST consommations-provende/periode/`, une ligne par hapa, une transaction). Au plus 31 jours, pas de chevauchement pour une même cible et une même provende, type Traitement seulement en bassin de traitement, mêmes lots dans un hapa pendant toute la période. L'ancienne saisie est une période d'un jour.
  - Lecture : tous les lecteurs passent par `provende.calculs.repartir_par_jour` (parts égales au gramme). Cumul depuis l'ouverture du stade : `cumul_par_cible` (`GET …/cumul/?id_bassin=`).
- `effectifs` ne doit pas importer `grossissement` : il passe par les signaux `sortie_stock_avant_annulation`, `mouvement_avant_annulation` et `mouvement_avant_enregistrement` (`apps/effectifs/signals.py`), consommés par `apps/grossissement/receivers.py`.
- La sortie vers le grossissement est faite par `grossissement.services.valider_sortie_grossissement` (une transaction, sans brouillon ni signal ; `SortieStock.statut` vaut `VALIDEE` ou `ANNULEE`), qui s'appuie sur `effectifs.services.preparer_sortie_stock` et `enregistrer_sortie_stock_validee`. Aperçu : `apercu_sortie_grossissement`.
- **Destination par hapa** (retour 6) : `MiseEnStockHapa.destination` (`GROSSISSEMENT` | `VENTE`), `MiseEnStock.finalite` calculée (`GROSSISSEMENT` | `VENTE` | `MIXTE`, `stocks.services.finalite_depuis_destinations`). Un lot `MIXTE` ne sort vers le grossissement que par ses hapas « grossissement » (`hapas_grossissement_du_lot`). Lot 100 % vente : reste `EN_STOCK`, clôture **manuelle** une fois ses hapas vente vides (`preparer_cloture_vente` / `cloturer_lot_vente`, `GET stocks/{id}/apercu-cloture/` tous les rôles, `POST stocks/{id}/cloturer/` A et D, sans mouvement).
- **Sortie vente** : `effectifs.services.enregistrer_sortie_vente` (`POST sorties-stock/vente/`, aperçu `apercu-vente/`, A et D). `SortieStock` `VENTE` sans bassin de destination, mouvements `VENTE` par hapa, vente partielle possible, ni prix ni acheteur ; annulation par `annuler_sortie`. Spec : `docs/superpowers/specs/2026-11-29-retour-6-destination-par-hapa-design.md`.

## Clôture du traitement (`traitement`)
- Durée prévue (retour 3) : 25 jours (`traitement/calculs.py`, `DUREE_TRAITEMENT_PREVUE_JOURS`), indicative et jamais bloquante.
  - Champs calculés : `date_fin_prevue` (ouverture + 25), `jour_de_traitement`, `jours_restants`, `etat_duree` (`EN_COURS` / `EN_RETARD` / `CLOTURE_ANTICIPEE` / `CLOTURE_DANS_LES_TEMPS`), avec le filtre `?etat_duree=`.
  - L'aperçu de clôture ajoute `cloture_anticipee` et `avertissement`.
- Boîte de validation : `GET /api/v1/traitement/{id}/apercu-cloture/` (tous les rôles, rien n'est écrit) résume lot, espèce, bassin, dates (ouverture, clôture = `date_cloture` facultative, aujourd'hui par défaut, durée ; `?date_cloture=AAAA-MM-JJ`), effectif initial, effectif final calculé depuis le registre, morts et pertes, taux de survie, `cloturable` / `raison_refus` (`preparer_cloture_traitement`).
- `POST …/cloturer/` : **Administrateur et Directeur seulement** (Gestionnaire et Employé : lecture et aperçu). Corps `{date_cloture?}` : ni future, ni avant l'ouverture, ni avant un mouvement des hapas pour l'espèce du lot ; effectifs finaux lus à cette date. Fige les effectifs finaux par hapa et pose un `BlocageSaisie` sur chaque hapa ; le lot reste `EN_TRAITEMENT`. Réponse : `message` et `mise_en_stock_possible` ; le frontend propose alors la mise en stock (qui lève le blocage) ou laisse le lot clôturé et bloqué.

## Pesée de suivi (`grossissement`)
- Une `Pesee` porte sur un lot de grossissement et une date : la date est libre (≤ aujourd'hui, ≥ mise en place) mais strictement postérieure à la dernière pesée **valide** du lot (`UniqueConstraint` lot + date sur `VALIDEE`).
- Seule la dernière pesée valide d'un lot actif est corrigeable (`modifier_pesee`, date figée) ou annulable (`annuler_pesee`, motif obligatoire) ; jamais de suppression. Une pesée, même annulée, empêche d'annuler la sortie de stock (`lot_a_historique`).
- Échantillon : pourcentage cible → taille cible (confirmation `confirmer_echantillon_non_conforme` si en dessous, comme P0) et `pourcentage_reel` calculé.
- `recalculer_indicateurs_bassin` recalcule tout le bassin à chaque pesée, correction ou annulation, sur les pesées valides, en **relisant l'effectif dans le registre** ; l'`effectif_vivant` stocké sur la pesée n'est qu'une trace de la saisie.
- Calendrier indicatif (`calculs.etat_calendrier`) : J30, J60 puis tous les 15 jours, sans limite. Prochaine pesée = première échéance strictement postérieure à la dernière pesée valide (J30 sinon) ; retard si la date de référence dépasse la date prévue plus `TOLERANCE_RETARD_PESEE_JOURS`. Jamais bloquant.
- Constantes métier en tête de `calculs.py` : calendrier, `TOLERANCE_RETARD_PESEE_JOURS = 0`, `SEUIL_POIDS_VENTE_G = {"TILAPIA": 250, "CARPE": 300}` (jugé sur la **dernière** pesée valide : signal « fin de cycle possible » et précondition de clôture ; jamais de clôture automatique).

## Suivi de cycle (`GET lots-grossissement/{id}/suivi/?date_reference=`)
- `apps/grossissement/suivi.py` (`suivi_lot`) assemble le contrat en **lecture seule** : il lit `IndicateurLot` sans rien recalculer. Tout est vu à `date_reference` (défaut : aujourd'hui) ; pour un lot clôturé, jour de cycle et calendrier s'arrêtent à `date_cloture`, sans prochaine pesée ni alerte.
- Format (`SuiviLotSerializer`) : décimaux en nombres JSON, valeurs non calculables à `null`, toutes les clés toujours présentes, noms et valeurs du code (`ACTIF`, `code`, `CARPE`…). Alertes `PESEE_EN_RETARD` (attention) et `POIDS_VENTE_ATTEINT` (info), calculées à la volée par `calculs.alertes_suivi`.
- **Catalogue unique des alertes** : `apps/grossissement/alertes.py` (`CATALOGUE`, `construire_alerte`). Forme commune `{code, niveau, message, seuil: {valeur, unite, statut, source}, valeurs: {…}}`, niveaux `info` / `attention` / `critique`, tri du plus grave au moins grave ; une nouvelle alerte se déclare d'abord au catalogue (tests `tests/test_alertes.py`).
- **Seuils d'alerte** : `monitoring.SeuilAlerte` (règle × `TILAPIA`/`CARPE` × stade × niveau), valeurs PROVISOIRES chargées par les migrations `monitoring` 0002, 0004 et 0006, modifiables dans l'admin ; bassin mixte = valeur la plus prudente, calculée (`monitoring.seuils`). Les constantes de `calculs.py` (calendrier, seuil de vente) restent dans le code.
- **Alertes du lot** : `alertes_lot.alertes_du_lot` lit les données (mesures d'eau depuis la mise en place, registre, seuils) et appelle les règles pures de `calculs.py` : `alertes_suivi` (pesée, vente), `alerte_oxygene`, `alertes_temperature` (règles d'heure : aube 04:00–07:00, après-midi 12:00–18:00), `alertes_azote` (ammoniac total et nitrite > 0 / > 0,25 mg/L, nitrate ≥ 20 / ≥ 100 mg/L, dernière mesure), `alerte_ammoniac_toxique` (NH3 estimé depuis l'ammoniac total, le pH et la température de l'eau, Emerson 1975 ; ≥ 0,02 / ≥ 0,05 mg/L), `constats_mortalite` + `alerte_mortalite` (une seule `MORTALITE_ELEVEE`, la plus grave ; morts = `MORTALITE` non annulées ; un jour sans saisie n'est jamais zéro). Détail : `context/REGLES_DE_GESTION_FISH_FARM.md` § 10.
- Exemples pour le frontend : `docs/contrats/*.exemple.json`, générés par `GENERER_EXEMPLES=1 python manage.py test apps.grossissement.tests.test_suivi` et contrôlés par ce test.

## Clôture d'un lot de grossissement (voir `context/CONTEXTE_CLOTURE_LOT.md`)
- `preparer_cloture` (aperçu `GET …/{id}/apercu-cloture/`) puis `cloturer_lot_grossissement` (`POST …/cloturer/`, corps `{observation?}`) : lot `ACTIF` et dernière pesée ≥ seuil de l'espèce ; date = aujourd'hui, poids moyen final = dernière pesée, effectif final = registre. Une transaction, **aucun mouvement** ; lot d'origine `CLOTUREE`.
- Évacuation séparée et différable : `evacuer_lot_grossissement` (`POST …/evacuer/`), `SORTIE` de l'effectif final datée de la clôture, `evacue_le` / `evacue_par`. Propriété `evacuation_requise`.
- Registre figé : signal `effectifs.signals.mouvement_avant_enregistrement` (émis par `enregistrer_mouvement`) consommé par `grossissement.receivers.refuser_mouvement_lot_cloture` ; nouveau lot de même espèce refusé tant que le bassin n'est pas évacué.
- Historique : `GET lots-grossissement/historique-clotures/` (écart de poids %, taux de survie, évacuation).
- Provende figée : `provende` émet `distribution_avant_enregistrement` / `distribution_avant_annulation` (`apps/provende/signals.py`, `provende` n'importe pas `grossissement`) ; en bassin GROSSISSEMENT, `grossissement.receivers` refuse une saisie (ou son annulation) dont la période touche celle d'un lot clôturé (mise en place → clôture), et toute saisie sans lot `ACTIF` en place au début de sa période. Traitement et stock ne sont pas concernés.

## Cycle de vie d'un lot (`Lot.stade`)
`CREEE` → `EN_TRAITEMENT` (seulement si `parcours_production = TRAITEMENT_REQUIS` ; bassin de catégorie TRAITEMENT, hapas obligatoires) → `EN_STOCK` → (sortie totale validée et création du lot, une transaction) `EN_GROSSISSEMENT` → `CLOTUREE`. Un lot dont tous les hapas de stock vont à la vente passe de `EN_STOCK` à `CLOTUREE` par la clôture manuelle (`POST stocks/{id}/cloturer/`), une fois ses hapas vente vides.

## Conventions
- Fuseau : `TIME_ZONE = "Indian/Antananarivo"` ; les dates-heures sont stockées en UTC, les dates locales (aujourd'hui, jour d'une distribution) suivent ce fuseau.
- Chaîne des couches : `models` (contraintes en base : `CheckConstraint`, `UniqueConstraint` conditionnelles) → `serializers` → `viewsets` minces → `services.py` pour la logique métier.
- Services : `@transaction.atomic`, verrous `select_for_update()` sur Lot/Bassin/Hapa, erreurs `rest_framework.exceptions.ValidationError({"id_lot": "..."})` dont les clés suivent les champs API (`id_lot`, `id_bassin`, `id_hapa`).
- Rien n'est supprimé physiquement pour les données métier : on annule avec un `statut` et un `motif_annulation` obligatoire (imposé par une contrainte), et on renseigne `annulee_par` / `annulee_le`.
- Les noms, messages d'erreur et commentaires sont en **français**.

## Décisions : ne pas implémenter sans nouvelle demande
- Modification d'une mise en stock : impossible en pratique (refusée dès qu'il existe des mouvements) ; laissée telle quelle.
- Prix et acheteur d'une sortie vente : non enregistrés (validé par l'exploitant).
- `supprimer_mise_en_stock` (suppression physique, outil de test) : conservée côté backend, rendue inaccessible côté frontend.

## Points connus à corriger
- `config/settings.py` : `SECRET_KEY` en dur, `DEBUG=True`. (`ALLOWED_HOSTS` se lit dans `DJANGO_ALLOWED_HOSTS`, défaut `localhost,127.0.0.1,host.docker.internal,backend`.)
- `apps.core.urls` est inclus deux fois (`/api/` et `/api/v1/auth/`).
- `PATCH /api/v1/lots/{id}/cloturer/` bloquée (commentée, 404) : elle forçait `CLOTUREE` sans contrôle. Seule `cloturer_lot_grossissement` clôture un lot ; la fin de vie d'un lot perdu avant le grossissement reste à concevoir.
- Comptes existants : après le `migrate` (migration `core` 0002 qui crée le rôle `Directeur`), réaffecter le compte du directeur au rôle `Directeur` ; `gestionnaire_demo` n'a plus d'écriture en production.
- Mise en stock : le parcours n'est pas contrôlé (un lot `TRAITEMENT_REQUIS` encore `CREEE` peut être mis en stock sans traitement).
