# Fish Farm : guide d'intégration frontend (backend au 2026-11-17)

Pour les développeurs du frontend Next.js : ce que l'API expose, qui a le droit de faire quoi, les formats à gérer et le parcours de chaque écran de production (lot → traitement → stock → grossissement → clôture). Les règles métier détaillées sont dans `REGLES_DE_GESTION_FISH_FARM.md` ; ce guide renvoie aux sections utiles.

Base : `http://localhost:8000`. Toutes les routes métier sont sous `/api/v1/<module>/`.

## 1. Authentification

| Action | Route | Corps / réponse |
|---|---|---|
| Connexion | `POST /api/auth/login/` | `{username, password}` → `{access, refresh}` |
| Rafraîchir | `POST /api/auth/refresh/` | `{refresh}` → `{access, refresh}` (rotation : le refresh précédent est mis en liste noire) |
| Utilisateur courant | `GET /api/auth/me/` | `{id, username, first_name, last_name, email, role, role_id, statut, is_active, …}` |
| Déconnexion | `POST /api/auth/logout/` | voir `apps/core/views.py` |

En-tête : `Authorization: Bearer <access>`. Rôles (`role`) : `Administrateur`, `Directeur`, `Gestionnaire`, `Employé`. Un utilisateur dont le `statut` n'est pas `ACTIF` est refusé (403). Non connecté : 401.

Le frontend masque les actions non permises (section 3), mais le backend reste l'autorité : traiter 403 proprement.

## 2. Conventions de l'API

- **Pas de pagination** : les listes sont des tableaux JSON (prévoir défensivement `data.results ?? data`).
- **Décimaux** : les ressources (lots, pesées, mises en stock, distributions, historique…) renvoient des **chaînes** (`"20.00"`) ; les contrats calculés (suivi, aperçus de clôture et de pesée de grossissement) renvoient des **nombres**. Ne pas recalculer : afficher.
- **Dates** : `AAAA-MM-JJ` ; dates-heures ISO avec décalage `+03:00` (fuseau Indian/Antananarivo). Envoyer les dates-heures avec leur décalage.
- **Erreurs 400** : objet `{champ: message}` où le message est une **chaîne ou une liste de chaînes** selon l'origine (normaliser côté frontend). Clés : nom du champ de l'API (`id_lot`, `id_bassin`, `id_hapa`, `date`, `effectif_entrant`, …), `detail` pour une erreur générale, `non_field_errors` possible. Messages en français, affichables tels quels.
- **Champs inconnus** : les formulaires de grossissement (sortie, pesée, clôture) **refusent** tout champ non prévu (400 sur ce champ) ; ailleurs, les champs en lecture seule envoyés sont ignorés. N'envoyer que les champs du formulaire.
- **Utilisateur et dates d'opération** posés par le serveur : ne jamais envoyer `id_user`, `created_at`, etc.
- **Rien n'est supprimé** : les corrections passent par des actions `annuler` (motif obligatoire). Les `DELETE` existants sont des outils de test (voir section 6).
- **Aperçus** : plusieurs actions ont un appel d'aperçu qui n'écrit rien et renvoie les valeurs préremplies et les erreurs : l'utiliser pour les boîtes de validation.

## 3. Matrice des droits

Source unique : `MATRICE` dans `apps/core/permissions.py` (conception : `CONCEPTION_MATRICE_PERMISSIONS.md`). Toute action absente de la matrice est refusée (403) ; un compte inactif ou sans rôle est refusé partout.

A = Administrateur (support informatique), D = Directeur (directeur des opérations), G = Gestionnaire (gérante), E = Employé (terrain).

| Domaine / action | A | D | G | E |
|---|:-:|:-:|:-:|:-:|
| Comptes : liste, détail | ✓ | ✓ | ✓ | — |
| Comptes : création, modification, désactivation, réinitialisation du mot de passe | ✓ | — | ✓ | — |
| Attribuer le rôle Administrateur, modifier un compte Administrateur | ✓ | — | — | — |
| Rôles : lecture (affichage) ; mot de passe de son propre compte ; `me` | ✓ | ✓ | ✓ | ✓ |
| Référentiels (bassins, hapas, provendes et types, causes, catégories) : lecture | ✓ | ✓ | ✓ | ✓ |
| Référentiels : création, modification, suppression | ✓ | ✓ | — | — |
| Reproduction, ponte, éclosion, lot : lecture | ✓ | ✓ | ✓ | ✓ |
| Reproduction, ponte, éclosion, lot : création, modification, désactivation, suppression | ✓ | ✓ | — | — |
| Traitement : lecture, effectifs, aperçu de clôture | ✓ | ✓ | ✓ | ✓ |
| Traitement : ouverture, **clôture**, modification, suppression | ✓ | ✓ | — | — |
| Mise en stock : lecture | ✓ | ✓ | ✓ | ✓ |
| Mise en stock : création, modification | ✓ | ✓ | — | — |
| Mise en stock : suppression (outil de test, à ne pas exposer) | ✓ | — | — | — |
| Registre, mortalités, provende, environnement, sorties de stock : lecture, totaux | ✓ | ✓ | ✓ | ✓ |
| **Saisie de terrain** : mortalité, perte, distribution de provende, mesure environnementale, pesée (et son aperçu) | ✓ | ✓ | — | ✓ |
| Corrections : annulation d'un mouvement, d'une mortalité, d'une distribution, d'une sortie, d'une pesée ; correction d'une pesée ; modification et suppression d'une mesure | ✓ | ✓ | — | — |
| Sortie vers le grossissement (aperçu, validation) | ✓ | ✓ | — | — |
| Lots de grossissement : lecture, suivi, origine, aperçu de clôture, historique | ✓ | ✓ | ✓ | ✓ |
| Lot de grossissement : modification, **clôture**, évacuation | ✓ | ✓ | — | — |

## 4. Parcours écran par écran

### 4.1 Lot (`/api/v1/lots/`)
- Création : `{reference, eclosions: [{id_eclosion, quantite_alevins}], date_creation, parcours_production, observations}` (`TRAITEMENT_REQUIS` ou `SANS_TRAITEMENT`). Chaque éclosion peut alimenter plusieurs lots ; la somme attribuée ne peut pas dépasser sa quantité disponible. Toutes les éclosions d'un lot doivent être de la même espèce. L'espèce et la quantité initiale du lot sont calculées par le backend ; aucun minimum n'est imposé. L'ancien champ `id_eclosion` reste accepté et attribue le disponible de cette éclosion.
- L'API des éclosions renvoie `quantite_alevins_disponible`. Le détail du lot renvoie `eclosions` avec la quantité attribuée par origine ; les anciens champs `id_eclosion` et `reference_eclosion` ne sont renseignés que lorsqu'il n'y a qu'une origine.
- Stades : `CREEE` → `EN_TRAITEMENT` → `EN_STOCK` → `EN_GROSSISSEMENT` → `CLOTUREE`. Le stade n'est jamais saisi : il change par les opérations ci-dessous.
- **Effectif vivant d'un lot** (tous les rôles) : `GET /api/v1/lots/{id}/effectif/?date=AAAA-MM-JJ` (défaut : aujourd'hui) → `{id_lot, reference, espece, stade, date, effectif_vivant, repartition: [{id_bassin, reference_bassin, id_hapa, nom_hapa, effectif}]}` ; `id_hapa` / `nom_hapa` à `null` en grossissement ; `effectif_vivant` vaut 0 et `repartition` est vide quand le lot n'a plus de poisson (avant son entrée, après l'évacuation). 400 si la date est invalide.
- Il n'y a **pas** de clôture directe d'un lot : `PATCH /api/v1/lots/{id}/cloturer/` est bloquée (404). La fin de vie d'un lot passe par la clôture du lot de grossissement (4.7).

### 4.2 Traitement (`/api/v1/traitement/`) — règles : section 4
1. **Ouvrir** : `POST /` `{id_lot, id_bassin, id_used_provende, date_ouverture, effectif_initial, observation, hapas: [{id_hapa, effectif_initial}]}` ; somme des hapas = `effectif_initial` ; lot `CREEE`, bassin TRAITEMENT.
2. **Suivre** : `GET /{id}/` (avec les effectifs par hapa) ou `GET /{id}/effectifs/` (`effectif_actuel` = effectif **du lot** dans chaque hapa, 0 une fois le lot parti) ; mortalités et pertes **du lot** : `GET /api/v1/effectifs/evenements-mortalite-perte/?lot=<id_lot>&bassin=<id_bassin_du_traitement>` (4.5), jamais par hapa et date ; provende par hapa (4.6).
3. **Clôturer** (A, D) :
   - bouton « Clôturer » → `GET /{id}/apercu-cloture/` → boîte de validation en lecture seule : `reference_lot`, `espece`, `reference_bassin`, `date_ouverture`, `date_cloture` (la date demandée, aujourd'hui par défaut ; pour un traitement déjà clôturé, sa vraie date de clôture), `duree_jours`, `effectif_initial`, `effectif_final`, `morts_et_pertes`, `taux_survie` ; si `cloturable` est faux, afficher `raison_refus` et désactiver « OK » ;
   - la boîte de validation peut proposer une date de clôture (aujourd'hui par défaut) : `GET /{id}/apercu-cloture/?date_cloture=AAAA-MM-JJ` ; la date ne peut être ni future, ni avant l'ouverture, ni avant un mouvement des hapas pour l'espèce du lot (sinon `cloturable` est faux et `raison_refus` l'explique ; le `POST` répond 400 sur la clé `date_cloture`) ;
   - « OK » → `POST /{id}/cloturer/` (corps vide, ou `{"date_cloture": "AAAA-MM-JJ"}`) → réponse : le traitement (`statut: "CLOTUREE"`, `effectif_final`, `hapas`…), `message`, `mise_en_stock_possible: true` ;
   - dialogue « Mettre en stock maintenant ? » : **Oui** → formulaire de mise en stock (4.3) prérempli avec le lot ; **Non** → le lot reste `EN_TRAITEMENT`, ses hapas sont bloqués (aucune mortalité ni perte) jusqu'à la mise en stock.

4. **Durée prévue** (retour 3) : chaque traitement renvoie `duree_prevue_jours` (25), `date_fin_prevue`, `jour_de_traitement`, `jours_restants` (négatif en cas de retard) et `etat_duree` (`EN_COURS`, `EN_RETARD`, `CLOTURE_ANTICIPEE` ou `CLOTURE_DANS_LES_TEMPS`).
   - Dans le détail, afficher « Jour N sur 25 », la date de fin prévue et un badge **En retard**.
   - Dans la liste, ajouter le badge et un filtre `GET /?etat_duree=EN_RETARD`.
   - Dans la boîte de clôture, afficher `avertissement` quand `cloture_anticipee` vaut vrai (« Clôture anticipée : N jours avant la fin prévue »). Le bouton « OK » reste actif.

### 4.3 Mise en stock (`/api/v1/stocks/`) — règles : section 5
- `POST /` `{id_lot, id_bassin, date_mise_en_stock, justification_ecart, observation, hapas: [{id_hapa, effectif_entrant, destination: "GROSSISSEMENT" | "VENTE"}]}` (retour 6, 2026-11-29).
  - Le formulaire demande la **destination de chaque hapa** et ne demande plus la finalité. La réponse renvoie `finalite` calculée (`GROSSISSEMENT`, `VENTE` ou `MIXTE`) et `hapas[].destination`.
  - L'ancien corps `finalite` sans destination reste accepté.
  - Si tous les hapas sont « vente », indiquer qu'il n'y aura pas de suivi biologique. Le lot reste `EN_STOCK`.
  - **Clôture manuelle d'un lot 100 % vente** (A, D) : bouton « Clôturer le lot » dans le détail de la mise en stock.
    - Il est piloté par `GET /api/v1/stocks/{id}/apercu-cloture/`, qui renvoie `{cloturable, raison_refus, effectif_restant, lignes}`. Bouton désactivé, avec la raison affichée, tant que les hapas vente ne sont pas vides.
    - La clôture elle-même : `POST /api/v1/stocks/{id}/cloturer/` → `{id_lot, reference_lot, stade: "CLOTUREE"}`.
- `date_mise_en_stock` : ni future, ni antérieure à la date de clôture du traitement (400 sur la clé `date_mise_en_stock`) ; le formulaire prend la date de clôture comme date minimale.
- Afficher la référence d'effectif (effectif final du traitement, ou quantité initiale du lot sans traitement) : l'effectif entrant ne la dépasse jamais ; tout écart exige `justification_ecart`.
- Pas de modification ni de suppression depuis l'interface (section 6). Le stock est vidé par la sortie vers le grossissement (4.7), qui prend les hapas « grossissement », et par la sortie vente (ci-dessous), qui vide les hapas « vente ».

**Sortie vente** (A, D) : maquette « Sortie vente ». Exemple : `docs/contrats/sortie_vente.exemple.json`.
1. Préremplir avec `GET /api/v1/effectifs/sorties-stock/apercu-vente/?id_lot=&date=`, qui renvoie `{id_lot, lignes: [{id_hapa, nom_hapa, effectif}]}` : les hapas « vente » du lot où il reste des poissons.
2. Enregistrer avec `POST /api/v1/effectifs/sorties-stock/vente/` `{id_lot, date_sortie?, lignes: [{id_hapa, quantite}], observation?}`.
   - Réponse 201 : la sortie, avec `type_sortie: "VENTE"` et `id_bassin_destination: null`.
   - Réponse 400 sur la clé `lignes` si la quantité dépasse l'effectif du lot dans le hapa ; vente partielle permise.
3. La liste des sorties se filtre par `?type_sortie=VENTE|GROSSISSEMENT`. L'annulation passe par la même route `…/{id}/annuler/` `{motif}`.

### 4.4 Registre (`/api/v1/effectifs/`)
- `GET solde/?bassin=&espece=&date=` → `{bassin, reference_bassin, espece, date, effectif_vivant}`.
- `GET par-hapa/?bassin=&date=` → effectifs par hapa.
- `GET /?bassin=&espece=&date_evenement=` → mouvements (lecture seule).
- `POST /{id}/annuler/` (A, D) `{motif_annulation, date_annulation?}`.

### 4.5 Mortalité et perte (`/api/v1/effectifs/evenements-mortalite-perte/`) — section 6
- `POST /` `{type_evenement: "MORTALITE" | "PERTE", id_bassin, id_hapa (traitement, stock), espece, quantite, date_evenement, id_cause (mortalité) | id_categorie + justification (perte), observation}`.
- Chaque événement porte `id_lot` et `reference_lot` : le lot présent dans le hapa (ou dans le bassin pour l'espèce, en grossissement) au moment de la saisie. Filtres : `?lot=`, `?hapa=`, `?bassin=`, `?espece=`, `?type_evenement=`, `?statut=`, `?date_min=`, `?date_max=`. Pour afficher les morts d'un lot, filtrer **par lot** : un hapa vidé puis réoccupé le même jour ferait compter au nouveau lot les morts de l'ancien. Une liste vide signifie 0 mortalité, 0 perte. Le lot suit ses poissons d'étape en étape : pour une étape, **combiner** le lot et le lieu (`?lot=<id>&bassin=<id_bassin_stock>` dans le suivi du stock), sinon les morts du traitement s'affichent aussi en stock.
- Listes : `GET /api/v1/effectifs/causes-mortalite/?actif=true`, `GET /api/v1/effectifs/categories-perte/`.
- Totaux : `GET /totaux/`, mêmes filtres (dont `?lot=`) ; identifiant non numérique → 400. Annulation (A, D) : `POST /{id}/annuler/` `{motif}`.
- Refus à prévoir : hapa bloqué (traitement clôturé), lot de grossissement clôturé (registre figé), effectif insuffisant.

### 4.6 Provende (`/api/v1/provende/`) — section 7
- Référentiels : `GET types/`, `GET /` (provendes).
- **Saisie par période** (retour 4, maquette « consommation provende »), exemple dans `docs/contrats/consommation_periode.exemple.json`.
  - Formulaire : partie commune (provende, date de début, date de fin), puis une ligne par hapa actif du bassin, ou une seule ligne pour un bassin sans hapa, avec la quantité **réellement donnée** en grammes. Pas de ration affichée.
  - Envoi : `POST consommations-provende/periode/` `{id_bassin, id_provende, date_debut, date_fin, lignes: [{id_hapa?, quantite_g}], observation?}` → 201, avec la liste des saisies créées.
  - Erreurs 400, à afficher : `date_fin` (futur, fin avant début, plus de 31 jours), `id_provende` (type Traitement hors bassin de traitement, ou l'inverse), `id_hapa` (pas de poisson, ou lot qui change pendant la période), `date_debut` (chevauchement avec une saisie de la même provende), `lignes`, `id_bassin` ou `date_distribution` (grossissement sans lot en cours, ou lot clôturé).
  - Liste des provendes : en bassin de traitement, ne proposer que le type Traitement ; ailleurs, tous les types sauf Traitement.
- Lecture : chaque saisie renvoie `date_debut`, `date_fin`, `nombre_jours` et `quantite_g`. L'ancienne route `POST consommations-provende/` reste acceptée, comme une période d'un jour.
- Tableau de bord :
  - `GET consommations-provende/cumul/?id_bassin=` → `{id_bassin, total_kg, cibles: [{id_hapa, nom_hapa, lot {id, reference, stade} | null, partage, date_ouverture_stade, total_kg, derniere_saisie}]}`. C'est le total depuis l'ouverture du stade ; il **remplace « Distributions restantes »**.
  - `GET consommations-provende/totaux-journaliers/` (périodes réparties par jour ; `distributions_restantes` est supprimé ; `total_kg` est en kg avec 3 décimales ; `nombre_distributions` = nombre de saisies qui couvrent ce jour) et `GET consommations-provende/jours-manquants/`.
  - La liste `GET consommations-provende/?date_min=&date_max=` retient une saisie dès que sa période touche l'intervalle.
- Annulation (A, D) : `POST consommations-provende/{id}/annuler/` `{motif}`.
- En grossissement : refus si aucun lot n'est en cours au début de la période, ou si la période touche celle d'un lot clôturé.

### 4.7 Grossissement (`/api/v1/grossissement/`) — `CONTEXTE_INDICATEURS_GROSSISSEMENT.md`
**Sortie du stock et création du lot** (A, D), un écran en trois blocs sans brouillon :
1. bloc sortie : lot en stock (finalité `GROSSISSEMENT` ou `MIXTE` : seuls ses hapas « grossissement » partent) et bassin de destination ;
2. bloc pesée initiale : `date_pesee_initiale`, `pourcentage_echantillon` (10), `nombre_poissons_peses`, `poids_total_g` ;
3. bloc lot : `code` (prérempli avec `code_propose`), `date_mise_en_place`, `effectif_entrant`, `justification_ecart`, `observation`.
- À chaque changement : `POST lots-grossissement/apercu-sortie/` (mêmes champs, facultatifs) → valeurs calculées et erreurs, rien n'est écrit.
- « Valider » : `POST lots-grossissement/` → 201 avec le lot. « Annuler » : rien à appeler.
- Échantillon sous la cible : 400 `{"echantillon_non_conforme": message, "lignes_non_conformes": [...]}` → demander confirmation, puis renvoyer avec `confirmer_echantillon_non_conforme: true`.

**Fiche et liste des lots** : `GET lots-grossissement/?statut=ACTIF|CLOTURE&espece=&bassin=&date_min=&date_max=`, `GET lots-grossissement/{id}/` (dont `poids_moyen_actuel`, `derniers_indicateurs`, `prochaine_echeance_pesee`, `pesee_en_retard`, `evacuation_requise`), `GET lots-grossissement/{id}/origine/` (parcours du lot d'origine), `PATCH lots-grossissement/{id}/` `{observation, pourcentage_groupe_pesee}` (A, D, lot actif).

**Pesée** (depuis la fiche du lot) :
- formulaire : `POST pesees/apercu/` `{id_lot_grossissement, date?, nombre_poissons_peses?, poids_total_g?}` → effectif vivant, cible, poids moyen, pourcentage réel, dernière pesée, date minimale ;
- enregistrer : `POST pesees/` `{id_lot_grossissement, date, nombre_poissons_peses, poids_total_g, pourcentage_echantillon?, observation?}` (même mécanisme de confirmation que P0) ;
- corriger la dernière pesée (A, D) : `PATCH pesees/{id}/` `{nombre_poissons_peses?, poids_total_g?, pourcentage_echantillon?, observation?}` (date figée) ;
- annuler la dernière pesée (A, D) : `POST pesees/{id}/annuler/` `{motif}` ;
- liste : `GET pesees/?lot=&bassin=&statut=&date_min=&date_max=`.

**Suivi de cycle** : `GET lots-grossissement/{id}/suivi/` — contrat et normes de la page dans `CONTEXTE_PHASE4_PAGE_SUIVI.md`, données factices dans `docs/contrats/`.

**Clôture** (A, D) — `CONTEXTE_CLOTURE_LOT.md` :
1. lien « Clôturer le lot » (si `seuil.fin_cycle_possible`) → `GET lots-grossissement/{id}/apercu-cloture/` → formulaire en lecture seule (date, effectifs initial et final, poids moyens initial et final, écart %) ; si `cloturable` est faux, afficher `raison_refus` (par exemple « faire une pesée finale ») ;
2. « Valider » → `POST lots-grossissement/{id}/cloturer/` `{observation?}` → lot clôturé + `message` + `evacuation_requise` ;
3. dialogue « Évacuer le bassin ? » : **Oui** → `POST lots-grossissement/{id}/evacuer/` ; **Non** → rien ; l'action reste disponible sur la fiche tant que `evacuation_requise` est vrai.

**Historique des clôtures** : `GET lots-grossissement/historique-clotures/?espece=&bassin=&date_min=&date_max=` ; le lien « détails » ouvre le suivi du lot en lecture seule.

**Annuler une sortie vers le grossissement** (A, D, correction d'erreur) : `POST /api/v1/effectifs/sorties-stock/{id}/annuler/` `{motif}` ; refusée dès que le lot a une pesée ou est clôturé.

## 5. Données de test

- `docs/contrats/*.exemple.json` : réponses réelles du suivi et de la liste des lots (données factices).
- `python manage.py seed_grossissement` : scénarios de grossissement simulés (préfixe `SIM-`).
- Collections Postman `tests/postman/` (voir `README_TEST.md`) : exemples de requêtes et de réponses pour chaque parcours.

## 6. Points d'attention (état du backend)

1. `PATCH /api/v1/lots/{id}/cloturer/` est bloquée (404) depuis le 2026-11-17 : elle forçait `CLOTUREE` sans contrôle. Un lot perdu avant le grossissement (traitement ou stock à effectif nul) n'a pas encore de fin de vie.
2. Depuis la matrice des permissions (2026-11-17), le **Directeur** porte toutes les décisions de production et les corrections ; la Gestionnaire (gérante) gère les comptes et lit la production ; l'Employé saisit les faits de terrain. Un compte existant doit être réaffecté au rôle `Directeur` pour retrouver les écritures de production.
3. `/api/v1/environnement/` exige depuis le 2026-11-17 un utilisateur connecté et actif (401 sans jeton) : les trois rôles lisent, saisissent et modifient ; seul l'Administrateur supprime une mesure (403 sinon). Envoyer le jeton sur tous ses appels.
4. `DELETE /api/v1/stocks/{id}/` et `DELETE /api/v1/traitement/{id}/` sont des outils de test : ne pas les exposer.
5. Une mise en stock n'est pas modifiable en pratique (refus dès qu'elle a des mouvements) : ne pas proposer de modification.
6. Depuis le 2026-11-29 (retour 6), la destination se choisit par hapa à la mise en stock, et la sortie vente existe (4.3). Un lot 100 % vente reste `EN_STOCK`. On le clôture à la main une fois ses hapas vente vides (4.3).
7. Les routes d'authentification sont aussi exposées sous `/api/v1/auth/auth/…` (inclusion en double) : utiliser `/api/auth/…`.
8. Jetons (depuis le 2026-11-26) : accès **30 minutes**, refresh 7 jours renouvelé à chaque usage (rotation, ancien en liste noire). Le frontend doit renouveler l'accès sur 401 puis rejouer la requête (fait par `src/lib/apiClient.ts`) ; sans activité pendant 7 jours, l'utilisateur se reconnecte.

## Explication d'une alerte par l'IA

Bouton « Expliquer » sur une alerte du suivi : `POST /api/v1/grossissement/lots-grossissement/{id}/expliquer-alerte/` avec `{"code_alerte": alerte.code}`.
- **200** : afficher `analyse.constat`, `analyse.explication` et `analyse.action_proposee`.
- **404** ou **503** : afficher `detail` tel quel. Le reste de la page reste utilisable.
- **429** : trop de demandes ; afficher `detail`.

La réponse peut prendre jusqu'à environ 45 s : affichez un indicateur de chargement et désactivez le bouton pendant l'attente. Le frontend n'appelle jamais le service IA directement. Détail : `EXPLICATION_ALERTE_IA.md`.
