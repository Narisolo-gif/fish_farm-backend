# Retour 6 : destination par hapa et sortie vente : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** à la mise en stock, chaque hapa reçoit une destination (grossissement ou vente).
- La sortie vers le grossissement ne prend que les hapas « grossissement ».
- Une nouvelle sortie vente retire du registre les poissons vendus, avec ou sans vente partielle.

**Architecture :**
- Extension des modèles existants, sans nouveau modèle :
  - `MiseEnStockHapa.destination` ;
  - `MiseEnStock.Finalite.MIXTE` ;
  - `SortieStock.TypeSortie.VENTE`.
- La logique reste dans les services : `stocks.services` pour la mise en stock, `effectifs.services` pour les sorties.
- La sortie vente écrit des mouvements `VENTE`, qui existent déjà dans le registre append-only.

**Tech Stack :** Django 5.2, DRF, PostgreSQL, tests `django.test` dans Docker.

**Spec :** `docs/superpowers/specs/2026-11-29-retour-6-destination-par-hapa-design.md`

## Global Constraints

- Noms, messages d'erreur et commentaires en **français** ; erreurs `ValidationError({"<champ API>": "..."})`, avec les clés `id_lot`, `id_hapa`, `hapas`, `lignes`, `date_sortie`.
- Registre **append-only** : on ne fait aucune modification ni suppression de mouvement. L'annulation passe par `annuler_mouvement`.
- Services en `@transaction.atomic`, avec des verrous `select_for_update()` sur le lot, le bassin et les hapas, dans l'ordre des identifiants.
- `effectifs` n'importe pas `grossissement`.
- Droits : `sorties_stock.vente` et `sorties_stock.apercu_vente` = `PILOTAGE`.
- Compatibilité : un `POST /api/v1/stocks/` avec `finalite` et sans `destination` reste valide (frontend actuel, collection Postman).
- Commits : **pas de commit avant la validation du développeur**. Ensuite, un commit par groupe (voir la fin du plan), en messages conventionnels français, avec la ligne `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Ne jamais ajouter : `.env`, `sauvegarde_*.sql`, `docs/cahier_de_retours.xlsx`, `tests/postman/cahier_de_test_flux_complet.xlsx`, `docs/captures_code/`, `docs/mpd/`, `apps/traitement/management/`.
- Commande de test, depuis `fish_farm-backend` : `docker compose -f ../docker-compose.yml exec -T backend python manage.py test <cible>`. Ne jamais lancer deux suites en parallèle.

## Review Focus

1. **Hapa mixte en vente** : deux lots « vente » dans un hapa, on vend le lot A. La quantité maximale est l'effectif **de A** dans ce hapa, pas celui du hapa. Le lot B ne bouge pas. → test `test_vente_hapa_partage_limitee_au_lot` (Task 4).
2. **Annulation d'une vente après une autre vente** : on annule la première de deux ventes partielles. L'effectif est rétabli d'autant, et la seconde reste valide. → test `test_annuler_une_vente_partielle_parmi_deux` (Task 4).
3. **Lot mixte déjà en grossissement** : on vend ensuite ses hapas « vente ». C'est accepté, et le lot de grossissement n'est pas touché. → test `test_vente_apres_sortie_grossissement` (Task 4).
4. **Lot 100 % vente** : il est `CLOTUREE` dès la mise en stock, et sa vente reste possible. → test `test_vente_lot_cloture_tout_vente` (Task 4).
5. **Ancien corps de mise en stock** (`finalite` seule) : toutes les lignes prennent cette destination, et la collection Postman passe sans changement. → test `test_compatibilite_finalite_seule` (Task 2), plus le replay `apps.core.tests.test_collection_flux_complet` (Task 6).

---

### Task 1 : Modèles et migrations

**Files:**
- Modify : `apps/stocks/models.py` (`MiseEnStock.Finalite`, `MiseEnStockHapa`)
- Modify : `apps/effectifs/models.py:349-450` (`SortieStock`)
- Create : `apps/stocks/migrations/0008_destination_par_hapa.py` (schéma, puis `RunPython` qui recopie `mise_en_stock.finalite` dans `destination`, avec retour arrière sans effet)
- Create : `apps/effectifs/migrations/0010_sortie_stock_vente.py`
- Test : `apps/stocks/tests/test_destination.py` (nouveau)

**Interfaces:**
- Produces :
  - `MiseEnStock.Finalite` = `GROSSISSEMENT | VENTE | MIXTE` ;
  - `MiseEnStockHapa.Destination` = `GROSSISSEMENT | VENTE` ;
  - `MiseEnStockHapa.destination` : `CharField(max_length=20, choices=Destination.choices, null=True, blank=True)` ;
  - `SortieStock.TypeSortie` = `GROSSISSEMENT | VENTE` ;
  - `SortieStock.bassin_destination` : `null=True, blank=True`.
- La fonction de migration `copier_destinations(apps, schema_editor)` est définie au niveau du module, pour pouvoir être testée.

- [ ] **Step 1 : écrire les tests qui échouent** (`MigrationDestinationTests`, `ContraintesSortieVenteTests`)
  - `test_copier_destinations_reprend_la_finalite` :
    - créer une mise en stock `VENTE` avec deux lignes, et une mise en stock à finalité vide avec une ligne ;
    - forcer `destination=None`, puis appeler `copier_destinations(django_apps, None)` ;
    - attendu : les deux lignes valent `VENTE`, la ligne de la mise en stock vide reste `None`.
  - `test_sortie_vente_sans_bassin_destination_acceptee` : `SortieStock.objects.create(type_sortie="VENTE", bassin_destination=None, effectif_sortant=5, effectif_entrant=5, …)` ne lève rien.
  - `test_sortie_grossissement_sans_bassin_refusee` : la même chose avec `type_sortie="GROSSISSEMENT"` lève `IntegrityError` (contrainte `sortie_stock_bassin_destination_selon_type`).
  - `test_plusieurs_ventes_validees_pour_un_lot` : deux `SortieStock` `VENTE` validées pour le même lot ne lèvent rien. Deux `GROSSISSEMENT` validées lèvent `IntegrityError`.
- [ ] **Step 2 : lancer et vérifier l'échec** : `… test apps.stocks.tests.test_destination`. Attendu : erreurs `destination` / `VENTE` inconnus.
- [ ] **Step 3 : modèles et migrations.**
  - Contrainte `sortie_stock_bassin_destination_selon_type` : `Q(type_sortie="VENTE", bassin_destination__isnull=True) | Q(type_sortie="GROSSISSEMENT", bassin_destination__isnull=False)`.
  - `sortie_stock_lot_active_unique` reçoit la condition `Q(statut="VALIDEE", type_sortie="GROSSISSEMENT")`.
  - Générer avec `makemigrations`, puis ajouter le `RunPython` dans la migration `stocks`.
- [ ] **Step 4 : lancer et vérifier que les tests passent.** Puis `docker compose -f ../docker-compose.yml exec -T backend python manage.py migrate`. Attendu : `OK`, puis `Applying stocks.0008… OK` et `Applying effectifs.0010… OK`.

### Task 2 : Mise en stock avec une destination par hapa

**Files:**
- Modify : `apps/stocks/services.py:117-365` (`creer_mise_en_stock` et la boucle de contrôle des hapas, lignes 245-292)
- Modify : `apps/stocks/serializers.py:16-23` (`MiseEnStockHapaSerializer`) et `:25-200` (`MiseEnStockSerializer.validate`)
- Test : `apps/stocks/tests/test_destination.py` (classe `MiseEnStockDestinationTests`, mêmes assistants que `test_hapas.MiseEnStockHapaTests` : hériter de cette classe ou en extraire un mixin)
- Modify : `apps/stocks/tests/test_hapas.py:535` (le test `finalite_obligatoire…` devient « finalité ou destinations obligatoires »)

**Interfaces:**
- Consumes : Task 1.
- Produces :
  - `finalite_depuis_destinations(destinations: Iterable[str]) -> str` dans `apps/stocks/services.py` ;
  - `validated_data["lignes_hapas"][i]["destination"]` (str ou absent) ;
  - API : `hapas[].destination` en entrée et en sortie ; `finalite` facultative en entrée et toujours renvoyée.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - `test_finalite_depuis_destinations` :
    - `["GROSSISSEMENT","GROSSISSEMENT"]` → `GROSSISSEMENT` ;
    - `["VENTE"]` → `VENTE` ;
    - `["VENTE","GROSSISSEMENT"]` → `MIXTE`.
  - `test_mise_en_stock_mixte` :
    - lignes H1 G 6 et H2 V 4 ;
    - attendu : `mise.finalite == "MIXTE"`, chaque `MiseEnStockHapa.destination` est correcte, `lot.stade == EN_STOCK`.
  - `test_lot_tout_vente_cloture_des_la_mise_en_stock` : toutes les lignes en V → `lot.stade == CLOTUREE`, `mise.finalite == "VENTE"`.
  - `test_compatibilite_finalite_seule` : `finalite="VENTE"`, lignes sans destination → toutes les lignes en `VENTE`.
  - `test_finalite_incoherente_refusee` : `finalite="GROSSISSEMENT"` avec une ligne V → `ValidationError` sur la clé `finalite`.
  - `test_destination_ou_finalite_obligatoire` : ni finalité ni destination → erreur sur `hapas` ou `finalite`. Le PATCH sur `finalite` reste refusé (reprend l'ancien test).
  - `test_melange_juge_par_hapa` :
    - un lot A mixte (H1 G, H2 V) ;
    - un lot B en V sur H2 → accepté ;
    - un lot C en V sur H1 → refusé (« ne peut pas être mélangé » ou « finalité Grossissement ») ;
    - un lot D en G sur H2 → refusé.
  - `test_api_renvoie_destination` : `POST /api/v1/stocks/` avec `hapas:[{id_hapa, effectif_entrant, destination}]` → la réponse donne `hapas[].destination` et `finalite`.
- [ ] **Step 2 : lancer et vérifier l'échec.**
- [ ] **Step 3 : implémenter.**
  - Serializer : `destination = ChoiceField(choices=MiseEnStockHapa.Destination.choices, required=False)`. `finalite` n'est plus exigée à la création si chaque ligne a une destination ; elle reste immuable en PATCH.
  - Service, dans l'ordre :
    1. compléter les destinations manquantes avec `finalite` ; refuser s'il en manque encore ;
    2. refuser si la `finalite` donnée diffère de `finalite_depuis_destinations` ;
    3. contrôler le mélange **par hapa**, en lisant la destination de la ligne `MiseEnStockHapa` du lot déjà présent dans ce hapa (`hapa`, `mise_en_stock__lot_id`) au lieu de `mise_en_stock__finalite`. Les messages actuels sont gardés. Une ligne existante sans destination donne le message actuel « contient déjà un lot sans finalité » ;
    4. écrire `destination` sur chaque ligne et la finalité calculée sur la mise en stock ;
    5. stade : `CLOTUREE` si la finalité vaut `VENTE`, `EN_STOCK` sinon.
- [ ] **Step 4 : lancer `apps.stocks` et vérifier que tout passe.**

### Task 3 : La sortie vers le grossissement ne prend que les hapas « grossissement »

**Files:**
- Modify : `apps/effectifs/services.py:646-735` (`_verifier_finalite_grossissement`, `calculer_lignes_sortie`)
- Test : `apps/grossissement/tests/test_sortie_destination.py` (nouveau, hérite de `OutilsLotGrossissement` de `test_lot_grossissement.py`)

**Interfaces:**
- Consumes : `MiseEnStockHapa.destination` (Task 1), et la mise en stock mixte (Task 2).
- Produces : `hapas_grossissement_du_lot(lot) -> set[int]`, dans `apps/effectifs/services.py`. Ce sont les identifiants des hapas en destination `GROSSISSEMENT` de la mise en stock du lot.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - `test_lot_mixte_seuls_les_hapas_grossissement_sortent` :
    - mise en stock H1 G 60, H2 V 40, puis `POST /api/v1/grossissement/lots-grossissement/` vers un bassin de grossissement ;
    - attendu : l'aperçu et la sortie ont une seule ligne (H1, 60), `effectif_initial == 60`, l'effectif de H2 vaut toujours 40 (`effectifs_lot`), `lot.stade == EN_GROSSISSEMENT`.
  - `test_lot_tout_vente_refuse_en_sortie_grossissement` : → 400 sur `id_lot`.
  - Non-régression : le fichier existant `apps/grossissement/tests/test_lot_grossissement.py` passe sans changement.
- [ ] **Step 2 : lancer et vérifier l'échec.**
- [ ] **Step 3 : implémenter.**
  - `_verifier_finalite_grossissement` accepte `GROSSISSEMENT` et `MIXTE`.
  - `calculer_lignes_sortie` filtre `hapas_lot` sur `hapas_grossissement_du_lot(lot)`.
  - Le reste est inchangé (lot seul dans le hapa, hapa vidé entièrement, un seul bassin source).
- [ ] **Step 4 : lancer `apps.grossissement` et `apps.effectifs` et vérifier que tout passe.**

### Task 4 : Service de sortie vente et annulation

**Files:**
- Modify : `apps/effectifs/services.py`
  - nouvelles fonctions `apercu_sortie_vente`, `enregistrer_sortie_vente` ;
  - dans `annuler_sortie` (ligne 903), un embranchement selon le type : la vente va dans `_annuler_sortie_vente`, sans signal grossissement.
- Test : `apps/effectifs/tests/test_sortie_vente.py` (nouveau)

**Interfaces:**
- Consumes : Tasks 1 et 2.
- Produces :
  - `apercu_sortie_vente(lot, date_locale) -> list[dict]` : une entrée `{"hapa": Hapa, "effectif": int}` par hapa `VENTE` du lot où son effectif est positif, triée par identifiant de hapa ;
  - `enregistrer_sortie_vente(*, lot, lignes: list[{"hapa": Hapa, "quantite": int}], date_sortie=None, utilisateur, observation="") -> SortieStock`.

- [ ] **Step 1 : écrire les tests qui échouent.** Mise en place : lot mixte H1 G 60, H2 V 40, H3 V 30.
  - `test_apercu_vente` → `[(H2,40),(H3,30)]`.
  - `test_vente_totale_libere_le_hapa` :
    - vente H2 40 ;
    - attendu : une `SortieStock(type_sortie="VENTE", bassin_destination=None, effectif_sortant=40, effectif_entrant=40)`, une ligne, un mouvement `VENTE` de sens −1 avec `lot_origine=lot` ;
    - `lots_presents_dans_hapa(H2.pk) == {}`.
  - `test_vente_partielle_en_deux_fois` : H3 10 puis H3 20 → deux sorties validées, effectif de H3 = 0.
  - `test_quantite_superieure_refusee` : H2 41 → `ValidationError` sur `lignes`, et rien n'est écrit (compteurs de mouvements et de sorties inchangés).
  - `test_hapa_grossissement_refuse` : H1 → `ValidationError` sur `lignes` (« n'est pas un hapa vente de ce lot »).
  - `test_vente_hapa_partage_limitee_au_lot` (Review Focus 1).
  - `test_vente_apres_sortie_grossissement` (Review Focus 3).
  - `test_vente_lot_cloture_tout_vente` (Review Focus 4).
  - `test_date_future_ou_avant_mise_en_stock_refusee` → `ValidationError` sur `date_sortie`.
  - `test_hapa_bloque_refuse` (`BlocageSaisie` actif) → `ValidationError`.
  - `test_annuler_vente_retablit_l_effectif` : `annuler_sortie(sortie.pk, "Erreur", user)` → statut `ANNULEE`, effectif de H2 de nouveau à 40, mouvement `ANNULATION` lié. Un motif vide est refusé.
  - `test_annuler_une_vente_partielle_parmi_deux` (Review Focus 2).
- [ ] **Step 2 : lancer et vérifier l'échec.**
- [ ] **Step 3 : implémenter.**
  - Verrous : le lot, puis le bassin, puis les hapas, par identifiant.
  - L'effectif du lot dans un hapa se lit avec `effectifs_lot(lot.pk, a_la_date=date_locale)` (entrée `id_hapa`).
  - Le hapa doit figurer dans les lignes `VENTE` de la mise en stock du lot.
  - Les mouvements s'écrivent avec `enregistrer_mouvement_operation(operation=sortie, type_mouvement=VENTE, hapa=…, lot_origine=lot, …)`.
  - `_annuler_sortie_vente` annule chaque mouvement `VENTE` de l'opération avec `annuler_mouvement`.
- [ ] **Step 4 : lancer `apps.effectifs` et vérifier que tout passe.**

### Task 5 : API de la sortie vente et droits

**Files:**
- Modify : `apps/effectifs/serializers.py`
  - nouveau `SortieVenteSerializer` (`id_lot`, `date_sortie` facultative, `lignes` : liste non vide de `{id_hapa, quantite ≥ 1}` sans hapa en double, `observation` facultative) ;
  - dans `SortieStockSerializer`, les champs du bassin de destination acceptent `null`.
- Modify : `apps/effectifs/viewsets.py:317-390` (`SortieStockViewSet`)
  - action `vente` (POST, `url_path="vente"`) → 201 avec la sortie sérialisée ;
  - action `apercu_vente` (GET, `url_path="apercu-vente"`, `?id_lot=&date=`) → `{"id_lot", "lignes": [{"id_hapa","nom_hapa","effectif"}]}` ;
  - filtre `?type_sortie=`, dont une valeur inconnue donne 400.
- Modify : `apps/core/permissions.py` (`"sorties_stock": {**LECTURE, "annuler": PILOTAGE, "vente": PILOTAGE, "apercu_vente": PILOTAGE}`)
- Modify : `apps/core/tests/test_matrice_couverture.py` (`ATTENDU`)
- Test : `apps/effectifs/tests/test_sortie_vente_api.py` (nouveau)

**Interfaces:**
- Consumes : Task 4.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - `test_post_vente_201` (corps de réponse : `type_sortie == "VENTE"`, `id_bassin_destination is None`, lignes) ;
  - `test_apercu_vente` ;
  - `test_filtre_type_sortie` ;
  - `test_droits` : Administrateur et Directeur → 201 ; Gestionnaire et Employé → 403 ; Service IA → 403 ; anonyme → 401 ;
  - `test_annulation_par_la_route_existante` : `POST sorties-stock/{id}/annuler/`.
  - Mettre aussi à jour `ATTENDU`.
- [ ] **Step 2 : lancer et vérifier l'échec.**
- [ ] **Step 3 : implémenter le serializer, les actions et la matrice.**
- [ ] **Step 4 : lancer `apps.effectifs` et `apps.core` et vérifier que tout passe.**

### Task 6 : Documentation, exemple de contrat, non-régression complète

**Files:**
- Modify : `context/REGLES_DE_GESTION_FISH_FARM.md` (sections mise en stock et sorties)
- Modify : `context/GUIDE_INTEGRATION_FRONTEND.md` (destination par hapa, routes `vente` et `apercu-vente`)
- Create : `docs/contrats/sortie_vente.exemple.json`, produit par un test `test_exemple_du_contrat_a_jour` dans `test_sortie_vente_api.py`, sur le modèle de `test_expliquer_alerte.py` (`GENERER_EXEMPLES=1`)
- Modify : `CLAUDE.md`
  - registre `effectifs` : la destination par hapa, la sortie vente ;
  - retirer « Sortie de stock à finalité `VENTE` : non implémentée » des décisions ;
  - cycle de vie : lot 100 % vente → `CLOTUREE`.

- [ ] **Step 1 : rédiger la documentation et générer l'exemple** : `GENERER_EXEMPLES=1 … test apps.effectifs.tests.test_sortie_vente_api`.
- [ ] **Step 2 : lancer la suite complète en arrière-plan** : `… test apps`. Attendu : `OK`, avec 407 tests existants plus les nouveaux, et `test_collection_flux_complet` vert (compatibilité de `finalite`).
- [ ] **Step 3 : remettre au développeur** les requêtes de test manuel (Postman ou curl) : une mise en stock mixte, la sortie vers le grossissement, l'aperçu vente, une vente partielle, une annulation. Ensuite, **attendre sa validation**.

### Après la validation du développeur : commits

1. `feat(stocks): destination par hapa à la mise en stock` : Tasks 1 et 2 (modèles, migrations, service, serializer, tests).
2. `feat(effectifs): sortie vente et sortie grossissement limitée aux hapas grossissement` : Tasks 3 à 5.
3. `docs: destination par hapa et sortie vente` : Task 6, avec la spec et ce plan.

Puis `git push -u origin fix/retour-6-destination-par-hapa`. La fusion dans `release/1.1.0` n'interviendra qu'après la validation finale de tous les retours.
