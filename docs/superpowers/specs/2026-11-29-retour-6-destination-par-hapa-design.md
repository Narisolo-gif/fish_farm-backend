# Retour 6 : destination par hapa à la mise en stock, et sortie vente

État : proposition du 2026-11-29, validée sur maquette par l'exploitant (maquette « sortie de stock »). À valider par le développeur avant le code.
Branche : `fix/retour-6-destination-par-hapa`, créée depuis `release/1.1.0`.

## 1. Intention

Les exploitants partagent un même lot entre la vente et le grossissement.
- Les poissons destinés à la vente restent en stock **temporairement**. Ils ne font plus l'objet d'un suivi biologique.
- Seuls les poissons destinés au grossissement continuent leur cycle.

Le partage se décide **à la mise en stock, hapa par hapa**. Le lot reste **un seul lot**, avec deux destinations.

## 2. Ce qui est décidé

| Sujet | Décision |
|---|---|
| Où se décide le partage | À la mise en stock, une **destination** par hapa : `GROSSISSEMENT` ou `VENTE`. |
| Finalité du lot | Elle n'est plus saisie : elle est **déduite** des hapas (`GROSSISSEMENT`, `VENTE` ou `MIXTE`). |
| Sortie vers le grossissement | Elle ne prend **que les hapas `GROSSISSEMENT`**. L'effectif initial du lot de grossissement est l'effectif vivant de ces hapas, avec l'écart justifié comme aujourd'hui. |
| Stade du lot d'origine | Il suit la partie grossissement : `EN_STOCK`, puis `EN_GROSSISSEMENT` à la sortie, puis `CLOTUREE` à la clôture du lot de grossissement. |
| Lot 100 % vente | Reste `EN_STOCK` : pas de lot de grossissement, pas de suivi. **Clôture manuelle** (Administrateur, Directeur) quand ses hapas vente sont vides (révision du 2026-11-29 : une clôture automatique empêchait de corriger une mise en stock erronée). |
| Partie vente | Une nouvelle **sortie vente** enregistre les quantités vendues, hapa par hapa. Les poissons sortent du registre et le hapa se libère quand il est vide. |
| Vente partielle | Autorisée, en plusieurs fois : une partie d'un hapa aujourd'hui, le reste plus tard (validé par l'exploitant). |
| Prix, acheteur | Non : seulement la date, les quantités et une observation facultative (validé par l'exploitant). |

## 3. Modèle (écart avec le MCD du manuel : extension seulement)

- `MiseEnStockHapa` reçoit un **nouvel attribut** `destination` (`GROSSISSEMENT` | `VENTE`).
- `MiseEnStock.finalite` reçoit une **nouvelle valeur** `MIXTE` ; elle est désormais calculée.
- `SortieStock.TypeSortie` reçoit une **nouvelle valeur** `VENTE`.
  - `bassin_destination` devient facultatif : il est obligatoire pour `GROSSISSEMENT` et vide pour `VENTE`, ce qu'impose une contrainte.
  - La contrainte « une seule sortie validée par lot » ne vaut plus que pour `GROSSISSEMENT`, puisqu'une vente peut se faire en plusieurs fois.
- Registre : la sortie vente écrit des mouvements `VENTE`, un type qui **existe déjà**, sens négatif, un par hapa. Aucun nouveau modèle.
- Migration des données existantes : chaque ligne reçoit la finalité de sa mise en stock. Une ligne dont la mise en stock n'a pas de finalité (données anciennes) garde une destination vide (*choix du développeur Claude : la colonne accepte le vide, l'API l'exige pour toute nouvelle mise en stock*).

## 4. Règles

### Mise en stock (`stocks.services.creer_mise_en_stock`)
1. Chaque ligne de hapa a une destination.
   - Compatibilité : si l'appel donne encore une `finalite` (`GROSSISSEMENT` ou `VENTE`) sans destination sur les lignes, toutes les lignes prennent cette finalité. L'ancien frontend et la collection Postman continuent de marcher.
   - Si l'appel donne à la fois une finalité et des destinations, elles doivent concorder.
2. Mélange dans un hapa, jugé **hapa par hapa** et non plus sur la finalité du lot :
   - un hapa `GROSSISSEMENT` contient le lot seul (règle actuelle, inchangée) ;
   - un hapa `VENTE` ne peut contenir que d'autres lots en destination `VENTE` (règle actuelle des lots « vente », appliquée hapa par hapa).
3. Finalité calculée : `GROSSISSEMENT` si toutes les lignes le sont, `VENTE` si toutes les lignes le sont, `MIXTE` sinon.
4. Stade du lot : `EN_STOCK`, quelle que soit la finalité. Pour un lot `VENTE` :
   - `GET stocks/{id}/apercu-cloture/` (tous les rôles) indique si la clôture est possible ;
   - `POST stocks/{id}/cloturer/` (Administrateur, Directeur) le passe à `CLOTUREE` sans mouvement, seulement si ses hapas vente sont vides.
5. Tout le reste est inchangé : contrôle de l'effectif de référence, justification d'écart, levée du blocage de traitement.

### Sortie vers le grossissement (`effectifs.services.calculer_lignes_sortie`)
- Le lot doit avoir au moins un hapa `GROSSISSEMENT`, donc une finalité `GROSSISSEMENT` ou `MIXTE`.
- Seuls les hapas `GROSSISSEMENT` du lot sont pris, et chacun est vidé en entier (règle actuelle). Les hapas `VENTE` sont ignorés.
- Inchangé : le lot doit être `EN_STOCK`, les hapas ne doivent pas être bloqués, et le lot doit être seul dans ses hapas « grossissement ».

### Sortie vente (nouveau : `effectifs.services.enregistrer_sortie_vente`)
- Corps : `{id_lot, date_sortie?, lignes: [{id_hapa, quantite}], observation?}`.
  - Une sortie vente concerne un lot. Si un hapa vente contient deux lots, on fait une sortie par lot.
- Contrôles :
  - chaque hapa est un hapa `VENTE` de ce lot, actif et non bloqué ;
  - la quantité est positive et ne dépasse pas l'effectif vivant **du lot dans ce hapa** à la date de sortie, lu dans le registre ;
  - la date n'est pas dans le futur et n'est pas avant la mise en stock.
- Stade du lot accepté : `EN_STOCK`, `EN_GROSSISSEMENT` ou `CLOTUREE`. La partie vente vit à côté du cycle de grossissement.
- Écritures, dans une transaction :
  - une `SortieStock` de type `VENTE`, validée, avec `effectif_sortant` = `effectif_entrant` = le total vendu (il n'y a pas d'écart en vente) ;
  - ses `SortieStockLigne` ;
  - un mouvement `VENTE` par hapa, avec le lot d'origine.
- Annulation : la route d'annulation existante `POST sorties-stock/{id}/annuler/` (motif obligatoire) annule les mouvements par des mouvements `ANNULATION` liés. Le récepteur du grossissement ne s'applique qu'aux sorties `GROSSISSEMENT`.

## 5. API

| Route | Changement |
|---|---|
| `POST /api/v1/stocks/` | `hapas[].destination` ajouté ; `finalite` devient facultative en entrée (compatibilité) et reste renvoyée (calculée). |
| `GET /api/v1/stocks/…` | Chaque hapa renvoie sa `destination`. |
| `POST …/sorties-stock/vente/` (nouveau) | Enregistre une sortie vente ; renvoie la sortie créée. |
| `GET …/sorties-stock/apercu-vente/?id_lot=` (nouveau) | Hapas vente du lot avec leur effectif vivant, pour remplir le formulaire ; rien n'est écrit. |
| `GET …/sorties-stock/` | Champ `type_sortie` (`GROSSISSEMENT` / `VENTE`) ; filtre `?type_sortie=`. |
| Aperçu et validation de la sortie vers le grossissement | Inchangés en forme ; seuls les hapas pris changent. |

Droits (`MATRICE`, ressource `sorties_stock`) : `vente` et `apercu_vente` vont à `PILOTAGE` (Administrateur, Directeur), comme la sortie vers le grossissement (décision du développeur, 2026-11-29).

## 6. Ce qui ne change pas
- Le lot de grossissement, la pesée, la clôture, les alertes, le contexte IA et le service IA.
- Le registre reste append-only et les effectifs restent calculés.

## 7. Tests (TDD)
- Mise en stock :
  - destinations par hapa ;
  - finalité calculée (3 cas) ;
  - lot 100 % vente → `EN_STOCK`, et clôture manuelle (refusée tant qu'il reste des poissons, réservée à A et D) ;
  - compatibilité avec l'ancien corps `finalite` ;
  - incohérence entre finalité et destinations → 400 ;
  - mélange interdit dans un hapa `GROSSISSEMENT` et dans un hapa `VENTE`.
- Sortie vers le grossissement d'un lot mixte : seuls les hapas G partent, les hapas V gardent leur effectif, l'effectif initial du lot de grossissement est juste, le stade passe à `EN_GROSSISSEMENT`.
- Sortie vente :
  - vente totale (le hapa se libère) ;
  - vente partielle en deux fois ;
  - quantité trop élevée → 400 ;
  - hapa `GROSSISSEMENT` refusé ;
  - lot `EN_GROSSISSEMENT` et lot `CLOTUREE` acceptés ;
  - annulation (effectif rétabli, motif obligatoire) ;
  - droits.
- Migration : destinations recopiées depuis la finalité.
- Couverture de la matrice (`ATTENDU`) et collection Postman rejouée sans changement.

## 8. Documentation à reporter
- `context/REGLES_DE_GESTION_FISH_FARM.md` (mise en stock, sorties) ;
- `context/GUIDE_INTEGRATION_FRONTEND.md` (nouveaux champs et routes) ;
- un exemple JSON dans `docs/contrats/` ;
- `CLAUDE.md` : retirer « Sortie de stock à finalité VENTE : non implémentée », et décrire la destination par hapa.

## 9. Hors de ce retour
- Le frontend : formulaire de mise en stock et écran de sortie vente (maquette validée). Un prompt pour le dépôt frontend sera rédigé une fois le backend validé.
- Les retours 4, 3 et 7 : chacun aura sa branche.
