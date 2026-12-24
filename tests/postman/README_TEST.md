# Tests fonctionnels Postman

## Collection « flux complet » (en vigueur)

`flux_complet.postman_collection.json` parcourt toute l'exploitation, avec le rôle réel de chaque saisie selon la matrice des permissions :
- le **directeur** prend les décisions et gère les référentiels : bassins, hapas, provendes, lots, ouverture et clôture des traitements, mises en stock, sorties, annulations, clôture et évacuation ;
- l'**employé** fait les saisies de terrain : mortalités, provende, paramètres environnementaux, pesées, aperçu de clôture du traitement ;
- la **gérante** (Gestionnaire) fait les lectures : suivi, historique, fiches.

Le compte administrateur sert uniquement à la première connexion. Chaque dossier contient aussi des refus attendus : 403 sans rien écrire (la gérante s'attribue le rôle Administrateur, crée un bassin, ouvre un traitement, met en stock, valide une sortie, saisit une pesée ou évacue ; l'employé crée un lot, clôture un traitement, annule une mortalité, corrige une pesée ou clôture un lot), et 401 pour un appel sans jeton.

La collection est **générée** : ne la modifiez pas à la main. Les références sont uniques à chaque exécution (variable `fc_run`), et les dates sont fixes en 2026 : on peut la relancer sur une base qui contient déjà des données.

### Prérequis

1. `docker compose exec backend python manage.py migrate` : la migration crée les quatre rôles, les types de provende et la cause `Inconnue`.
2. Définissez `DEMO_MOT_DE_PASSE` dans le `.env` local, puis renseignez les quatre variables de mot de passe de l'environnement Postman avec cette valeur. Le fichier d'environnement versionné laisse ces champs vides.
3. Créez les comptes absents avec la commande suivante, qui ne touche pas aux comptes existants : `admin_demo` (Administrateur), `directeur_demo` (Directeur), `gestionnaire_demo` (Gestionnaire), `employe_demo` (Employé).

```powershell
docker compose exec backend python manage.py shell -c "import os; from apps.core.models import Role; from django.contrib.auth import get_user_model as g; U = g(); [U.objects.filter(username=n).exists() or U.objects.create_user(n, password=os.environ['DEMO_MOT_DE_PASSE'], role=Role.objects.get(libelle=r), statut='ACTIF') for n, r in (('admin_demo', 'Administrateur'), ('directeur_demo', 'Directeur'), ('gestionnaire_demo', 'Gestionnaire'), ('employe_demo', 'Employé'))]; print([(u.username, u.role.libelle) for u in U.objects.all()])"
```

### Exécution

```powershell
npx newman@6.1.3 run tests/postman/flux_complet.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000"
```

Dans Postman Desktop, importez la collection et l'environnement, puis lancez **Fish Farm — flux complet** en entier, dans l'ordre : chaque dossier réutilise les identifiants des dossiers précédents.

### Régénérer et rejouer

- Cahier de test Excel (une ligne par requête, résultat OK / KO / Bloqué / Non testé, commentaire, synthèse par dossier) : `cahier_de_test_flux_complet.xlsx`, régénéré par `py tests/postman/generer_cahier_de_test.py` (nécessite `openpyxl` ; efface les résultats saisis).
- Régénérer la collection après une modification du scénario (`tests/postman/generer_flux_complet.py`) : `py tests/postman/generer_flux_complet.py`.
- Contrôle de structure, sans base : `py -m unittest discover -s tests/postman -p "test_generer*.py"`.
- Rejeu du scénario par Django sur une base de test, avec les vrais droits (codes HTTP, vérifications, aucun effet pour un refus, deux exécutions de suite) : `docker compose exec backend python manage.py test apps.core.tests.test_collection_flux_complet`. Lancez-le avant newman pour repérer les erreurs de scénario.

### Contenu de la base après exécution (base de démonstration)

| Lot | Espèce | État final |
|---|---|---|
| P | TILAPIA | Traitement (2 000 alevins, clôturé le 2026-01-15), stock le 2026-01-16, grossissement à partir du 2026-02-01 avec dix pesées jusqu'à 320 g, provende toutes les deux semaines et une mortalité corrigée par le directeur. Le cycle est clôturé le jour de l'exécution, le bassin évacué, et le lot d'origine est `CLOTUREE`. |
| T1 | CARPE | Traitement ouvert le 2026-11-01 (`EN_COURS`). |
| T2 | CARPE | Traitement clôturé et lot mis en stock le jour de l'exécution (`EN_STOCK`). |
| G1, G2 | CARPE, TILAPIA | Traités en juin et juillet, en stock le 2026-07-10, entrés le 2026-08-01 dans le même bassin. Pesées J30, J60 et J75, provende hebdomadaire. Les deux lots sont `ACTIF` avec l'alerte `PESEE_EN_RETARD` (pesée J90 prévue le 2026-10-30). |

Les pesées récentes de G1 et G2 ne font **pas** partie de la collection : elles seront saisies pendant les tests qui suivront l'intégration du frontend (elles lèveront l'alerte de retard).

Les vérifications portent sur les codes HTTP, les identifiants et les champs dont le frontend a besoin (stade, statut, effectifs, calendrier, alerte, évacuation). Les valeurs exactes des indicateurs ne sont pas vérifiées.

## Collection « retour 6 » (destination par hapa, sortie vente)

`retour6_destination_vente.postman_collection.json` (54 requêtes) est **générée** par `generer_retour6.py`, avec les mêmes briques que le flux complet, et rejouée par `apps.core.tests.test_collection_retour6`. Elle utilise les mêmes comptes et le même environnement, crée ses propres bassins, hapas et lots (références uniques), et peut donc être relancée.

| Dossier | Ce qui est vérifié |
|---|---|
| 02 Mise en stock | Lot M mixte (`HG` grossissement, `HV1` et `HV2` vente) → `finalite` `MIXTE`, `EN_STOCK`. Lot V 100 % vente dans `HV2` partagé → reste `EN_STOCK`. Refus : Gérante 403, finalité contradictoire 400, grossissement dans un hapa vente occupé 400. |
| 03 Sortie vente | Aperçu limité au lot (HV2 : 150, et non 450). Refus : Employé 403, sans jeton 401, quantité trop grande 400, hapa grossissement 400. Vente partielle puis annulation (effectif rétabli), vente totale (hapa libéré), vente partielle du lot V. |
| 04 Clôture manuelle | Lot V : aperçu (180 restants, non clôturable), clôture refusée 400, vente du reste, Employé 403, clôture par le Directeur → `CLOTUREE`. |
| 05 Sortie vers le grossissement | Seul `HG` part (600), lot `EN_GROSSISSEMENT`, `HV2` garde ses 150 poissons, puis vente de `HV2`, et liste filtrée `?type_sortie=VENTE`. |

```powershell
npx newman@6.1.3 run tests/postman/retour6_destination_vente.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000"
```

## Collection « retour 4 » (provende par période)

`retour4_provende_periode.postman_collection.json` (38 requêtes) est **générée** par `generer_retour4.py`, avec les briques du flux complet, et rejouée par `apps.core.tests.test_collection_retour4`. Elle utilise les mêmes comptes et le même environnement, et peut être relancée (références uniques).

| Dossier | Ce qui est vérifié |
|---|---|
| 01 Préparation | Provendes Traitement et Croissance ; un bassin de traitement avec deux hapas ; deux lots en traitement depuis le 2026-11-01. |
| 02 Saisie par période | Gérante 403. Semaine du 3 au 9 (TRT-A 700 g, TRT-B 650 g, 7 jours), puis semaine du 10 au 16, qui touche la précédente. Refus 400 : chevauchement, provende Croissance en bassin de traitement, plus de 31 jours, fin dans le futur. |
| 03 Ancienne saisie | Distribution datée du 20 novembre : période d'un jour. Une seconde le même jour avec la même provende est refusée (400). |
| 04 Lecture | Totaux journaliers (0,1 kg par jour), jours manquants (1er et 2 novembre), cumul depuis l'ouverture du traitement (TRT-A 1,9 kg, TRT-B 1,3 kg). |
| 05 Annulation | Employé 403 ; annulation par le Directeur ; le cumul de TRT-A passe à 1,2 kg ; la période annulée peut être ressaisie. |

```powershell
npx newman@6.1.3 run tests/postman/retour4_provende_periode.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000"
```

## Collection « retour 3 » (durée prévue du traitement)

`retour3_duree_traitement.postman_collection.json` est **générée** par `generer_retour3.py` et rejouée par `apps.core.tests.test_collection_retour3`. Elle utilise des dates fixes et passées, pour que les états vérifiés ne changent jamais.

| Dossier | Ce qui est vérifié |
|---|---|
| 02 Traitement en retard | Lot R ouvert le 2026-10-01, jamais clôturé : `date_fin_prevue` 2026-10-26, `etat_duree` `EN_RETARD`, filtre `?etat_duree=EN_RETARD`, filtre inconnu refusé (400). |
| 03 Clôture anticipée | Lot A ouvert le 2026-11-01 et clôturé le 2026-11-10. L'aperçu donne `cloture_anticipee` et l'avertissement « 16 jours avant la fin prévue » sans bloquer. Le détail donne `CLOTURE_ANTICIPEE`, jour 9 et 16 jours restants, et le filtre correspondant est vérifié. |

```powershell
npx newman@6.1.3 run tests/postman/retour3_duree_traitement.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000"
```

## Anciennes collections

`pisciculture_e2e.postman_collection.json` (séquentielle, base vide) reste en place, mais elle est **obsolète pour la provende** depuis le retour 4 (2026-11-29). Ses étapes 04.08 à 04.10, 07.06 à 07.08 et 10.05 à 10.07 enregistrent plusieurs distributions le même jour, pour la même cible et la même provende, et attendent le refus d'une « quatrième distribution ». Ces saisies sont désormais refusées, car elles se chevauchent. Utilisez la collection « flux complet » et la collection « retour 4 ». `archives/grossissement_sortie_lot.postman_collection.json` est **archivée** : elle est remplacée par la collection « flux complet ». Les sections ci-dessous qui la mentionnent sont conservées pour mémoire.

# Collection E2E (historique)

## Base propre et comptes de test

Les scripts `seed_mock_provendes` ne sont pas nécessaires : les migrations insèrent les types de provende, la cause `Inconnue` et les catégories de perte. Aucun seed de rôles/utilisateurs n'a été trouvé.

Depuis la racine du dépôt, avec Docker Desktop et un `.env` local configuré pour PostgreSQL :

```powershell
docker compose down -v
docker compose up -d --build
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py shell -c "import os; from apps.core.models import Role, Utilisateur; roles={n:Role.objects.get_or_create(libelle=n)[0] for n in ('Administrateur','Gestionnaire','Employé')}; comptes=(('admin_demo','Administrateur'),('gestionnaire_demo','Gestionnaire'),('employe_demo','Employé')); [Utilisateur.objects.get_or_create(username=u, defaults={'role':roles[r], 'statut':'ACTIF'}) for u,r in comptes]; [(lambda x: (x.set_password(os.environ['DEMO_MOT_DE_PASSE']), setattr(x,'is_active',True), x.save()))(Utilisateur.objects.get(username=u)) for u,_ in comptes]"
```

Les identifiants du fichier d'environnement sont **des exemples locaux**. Remplacez-les si vous changez la commande de création. Le service `backend` écoute le port `8000`.

## Exécution

- **Postman Desktop, étape par étape :**
  1. Démarrez Docker Desktop, puis exécutez les commandes de la section précédente depuis la racine du dépôt. Attendez que `backend` et `db` soient démarrés et que la migration ainsi que la création des comptes se terminent.
  2. Dans Postman, cliquez sur **Import** et importez ces deux fichiers :
     - `tests/postman/pisciculture_e2e.postman_collection.json`
     - `tests/postman/pisciculture_local.postman_environment.json`
  3. Dans le sélecteur d'environnement en haut à droite, choisissez **Pisciculture local - exemple**. Vérifiez que `base_url` vaut `http://localhost:8000` et que les trois identifiants (`admin_username`, `manager_username`, `employee_username`) correspondent aux comptes créés par la commande ci-dessus.
  4. Dans la barre latérale **Collections**, ouvrez **Pisciculture - tests fonctionnels E2E**, puis cliquez sur **Run** (ou sur `...` > **Run collection** selon la version de Postman).
  5. Dans le Runner, vérifiez que tous les dossiers sont sélectionnés et conservez leur ordre numérique, de **00 Préparation** à **12 Contrôles finaux**. Ne sélectionnez pas seulement les requêtes individuelles : les dossiers suivants réutilisent des identifiants et des jetons créés par les précédents.
  6. Choisissez l'environnement **Pisciculture local - exemple**, laissez **Iterations** à `1`, puis cliquez sur **Run Pisciculture - tests fonctionnels E2E**.
  7. À la fin, consultez le résumé du Runner et la console Postman pour les assertions et les soldes finaux décrits ci-dessous. Un échec dans un dossier peut entraîner des échecs en cascade dans les dossiers suivants.

  La collection est séquentielle et modifie les données. Elle doit être exécutée sur une base de test vide et ne doit pas être relancée sur les données laissées par un parcours précédent. Pour repartir de zéro, réexécutez la préparation avec `docker compose down -v`, `docker compose up -d --build`, les migrations et la création des comptes ci-dessus.
- Depuis Newman dans un conteneur Docker (Windows/macOS) :

```powershell
$postmanDir = (Resolve-Path .\tests\postman).Path
docker run --rm -v "${postmanDir}:/etc/newman" -w /etc/newman postman/newman:alpine run pisciculture_e2e.postman_collection.json -e pisciculture_local.postman_environment.json --global-var "base_url=http://host.docker.internal:8000"
```

- Depuis Newman sur Linux : utilisez `--network host --global-var "base_url=http://127.0.0.1:8000"` à la place du montage/URL Windows ci-dessus.
- Un dossier isolé exige ses variables/identifiants issus des dossiers prérequis. Exécutez d'abord ces prérequis dans l'ordre; les pré-requêtes nomment le dossier requis si une variable manque.
- Pour isoler ensuite un dossier dans Newman, exportez l'environnement après le parcours complet avec `--export-environment /etc/newman/reprise.postman_environment.json`, puis réutilisez ce fichier avec `-e`; il contient des jetons et identifiants de test, ne le commitez pas.
- Ne lancez pas la collection entre **23:50 et 00:10 heure locale**, afin que les horodatages du jour restent cohérents.

## État final attendu

| Cible | Effectif final |
|---|---:|
| TRT_A / TRT_B | 0 / 0 |
| STK_1 / STK_2 | 0 / 0 |
| STK_3 / STK_4 | 2 000 / 0 |
| GRO | 10 730 |

Les soldes sont lus dans le registre et récapitulés dans la console Postman/Newman. Les sorties de stock de lot C sont annulées puis rejouées; l'ancien lot de grossissement est supprimé.

## Écarts connus entre le scénario demandé et l'API

- Le parcours historique crée une éclosion distincte par lot. L'API permet maintenant de répartir une éclosion entre plusieurs lots et de composer un lot avec plusieurs éclosions de la même espèce.
- Pour vérifier la neutralité d'un hapa après vidage, le parcours annule l'entrée registre du lot de test VENTE sur STK_4, puis y entre le lot C GROSSISSEMENT.
- La sortie du lot B de finalité `VENTE` est refusée (aperçu et validation, 400 sur `id_lot`). Il n'existe plus de brouillon de sortie.
- La liste des mouvements ne filtre pas `type_mouvement` (le paramètre est ignoré). Le test demandé d'un filtre `ENTREE` est conservé et peut échouer.
- Un événement de mortalité ou une distribution sans hapa est accepté en bassin ayant du poisson, malgré les refus attendus dans le scénario. Les assertions sont conservées; si l'API accepte, le test annule ensuite l'enregistrement inattendu.
- Aucun endpoint santé dédié n'existe dans les URLs consultées; la préparation vérifie la disponibilité par une lecture authentifiée réelle.
- Le dossier final attend une seule ligne active de grossissement après clôture de C; l'API `?statut=ACTIF` permet de la vérifier.
- La clôture d'un lot de grossissement exige `poids_final_g` et enregistre un mouvement `SORTIE` de l'effectif vivant : le solde final GRO attendu est donc 0.
- La règle « au plus deux lots d'espèces différentes par bassin » n'a pas de requête dédiée : le scénario n'a pas de second lot CARPE sortable vers GRO pendant que C est actif. Elle est couverte par les tests Django de `apps.grossissement`.
- Les scripts de test sont entourés d'un bloc `{ … }` : sans cela, newman 6 refuse `let data` (conflit avec la variable globale héritée `data` du sandbox).
- Avec `ALLOWED_HOSTS=[]`, Django refuse l'hôte `host.docker.internal` : lancer newman depuis la machine hôte (`npx newman@6.1.3 run … --env-var "base_url=http://localhost:8000"`).
- Constaté le 2026-11-14 sur base vide : des échecs antérieurs (01.12, 05.03, 06.11, 09.x…) empêchent la création de `lot_gross_c`, et toutes les requêtes du lot C du dossier 10 échouent en cascade.

Les modules environnement, pesée/répartition et toute route non présente dans les URLs réelles sont ignorés dans la collection E2E.

## Pesées (collection grossissement, archivée)

La pesée sur échantillon est testée dans le dossier **06 Pesées** de `archives/grossissement_sortie_lot.postman_collection.json` (archivée). Ce dossier est autonome : il crée ses bassins, ses lots et leur effectif, avec des références uniques par exécution. On peut donc le lancer seul ou après les dossiers 00 à 05 :

```powershell
npx newman@6.1.3 run tests/postman/archives/grossissement_sortie_lot.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000" --folder "06 Pesées"
```

Valeur à vérifier à la main : le lot A compte 1 000 poissons ; à 10 %, la cible est de 100 poissons ; 100 poissons pour 2 537,50 g donnent 25,375 g, soit **25,38 g** après arrondi.

Une pesée porte sur **un lot** de grossissement et une date (migrations `grossissement` 0007 et 0008 : les anciennes lignes `PeseeLot` deviennent des `Pesee`, identifiants conservés). L'utilisateur saisit seulement la date, le nombre de poissons pesés et le poids total. Le lot, l'espèce, le bassin, l'effectif vivant (lu dans le registre), la taille cible, le poids moyen, le pourcentage réel (`pourcentage_reel` = pesés ÷ vivants) et l'utilisateur sont déduits ou calculés :

```json
{
  "id_lot_grossissement": 7,
  "date": "2026-04-01",
  "nombre_poissons_peses": 100,
  "poids_total_g": "2537.50"
}
```

- `POST /api/v1/grossissement/pesees/apercu/` : formulaire prérempli (effectif vivant, cible, date de la dernière pesée, date minimale ; poids moyen et pourcentage réel si les mesures sont fournies), rien n'est écrit ;
- la date est libre dans le cycle (aucune échéance imposée), au plus aujourd'hui, au plus tôt la mise en place, et strictement après la dernière pesée valide du lot (date unique par lot) ;
- `PATCH …/{id}/` corrige les mesures de la **dernière** pesée valide seulement (date et lot figés) ; `POST …/{id}/annuler/` (motif obligatoire) l'annule, et la précédente redevient corrigeable. Aucune suppression : `DELETE` répond 405 ;
- la fiche du lot expose `poids_moyen_actuel`, `date_derniere_pesee`, `derniers_indicateurs` et, à titre indicatif, `etape_courante`, `prochaine_echeance_pesee` et `pesee_en_retard` (calendrier J30, J60 puis tous les 15 jours, sans limite, jamais bloquant).

Dans le dossier 06, les anciens cas propres à la pesée de bassin (lot d'un autre bassin, lot en double, bassin STOCKS ou inactif, pesée partiellement invalide) sont remplacés par : bassin saisi refusé (déduit du lot), ancien format `lignes` refusé, lot inexistant, aperçu sans puis avec mesures, champ calculé refusé, annulation (refusée si ce n'est pas la dernière ou sans motif) et `DELETE` en 405. Les pesées de A et T du même jour sont deux requêtes (06.37 et 06.37b).

## Sortie vers le grossissement en une seule transaction

Il n'y a plus de brouillon ni de validation en deux temps. Deux appels, réservés à l'Administrateur et au Gestionnaire :

- `POST /api/v1/grossissement/lots-grossissement/apercu-sortie/` : aperçu en lecture seule (quantité sortie, lignes par hapa, code proposé, taille cible, poids moyen initial calculé, conformité de l'échantillon, écart). Mêmes contrôles que la validation ; rien n'est écrit.
- `POST /api/v1/grossissement/lots-grossissement/` : sortie totale du stock, mouvements `SORTIE` et `ENTREE`, lot d'origine `EN_GROSSISSEMENT` et création du lot, dans une seule transaction.

```json
{
  "id_lot": 12,
  "id_bassin_destination": 4,
  "date_pesee_initiale": "2026-03-01",
  "pourcentage_echantillon": "10",
  "nombre_poissons_peses": 200,
  "poids_total_g": "4000.00",
  "confirmer_echantillon_non_conforme": false,
  "code": "",
  "date_mise_en_place": "2026-03-02",
  "effectif_entrant": 2000,
  "justification_ecart": ""
}
```

`code` vide : le code proposé (`GR-AAAA-NNNN`) est retenu. Le champ `poids_initial_g` est renommé `poids_moyen_initial` (migration `0006`). Ni l'un ni l'autre n'est accepté en écriture, à la validation comme en `PATCH` du lot : le poids moyen initial est calculé depuis la pesée initiale (P0) et tracé, en lecture seule, avec `date_pesee_initiale`, `pourcentage_echantillon_initial`, `nombre_poissons_peses_initial` et `poids_total_initial_g`. Les anciennes routes `POST /api/v1/effectifs/sorties-stock/` et `PATCH …/{id}/` répondent 405, `…/{id}/valider/` répond 404 ; la lecture et `…/{id}/annuler/` restent disponibles.

Les requêtes adaptées des dossiers 03 à 07 (collection grossissement, archivée) et 08 à 10 (collection E2E) envoient un échantillon P0 à la taille cible (10 %) pesant 20 g par poisson (40 g pour le lot B du dossier 07), soit un `poids_moyen_initial` de 20,00 g, comme l'ancien `poids_initial_g`.

### Dossier « 08 Sortie grossissement »

Dossier indépendant de `archives/grossissement_sortie_lot.postman_collection.json` (archivée) : il se connecte avec les trois comptes de l'environnement et crée ses bassins, ses cinq lots (2 000 poissons chacun) et leurs stocks, à dates fixes (stock le 2026-02-10, pesée initiale le 2026-03-01, mise en bassin le 2026-03-02) et à références uniques par exécution.

```powershell
npx newman@6.1.3 run tests/postman/archives/grossissement_sortie_lot.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000" --folder "08 Sortie grossissement"
```

Scénarios couverts : aperçu sans écriture ; cas nominal (200 poissons pesés pour 4 000 g, soit 20,00 g, aucune `Pesee`) ; écart en moins justifié ; écart sans justification ; écart en plus refusé ; échantillon non conforme (150 pour une cible de 200) refusé puis accepté avec confirmation ; échantillon supérieur à l'effectif entrant ; dates (mise en bassin avant la pesée, date future) ; bassin d'une autre catégorie, avec hapa, déjà à deux lots, de même espèce ; deux espèces dans un même bassin ; code déjà utilisé puis code saisi ; ancien flux refusé ; permissions (employé, sans authentification, compte désactivé) ; trace P0 en lecture seule. Après chaque refus, le dossier vérifie que rien n'a été écrit : aucune sortie, aucun lot de grossissement, stade `EN_STOCK`, effectif du hapa de stock intact.

Écarts avec le scénario demandé :

- **Écart en plus** : refusé, même justifié (décision du 2026-11-14 : l'effectif entrant ne dépasse jamais la quantité sortie, contrainte `sortie_stock_entrant_lte_sortant` conservée).
- **Date bloquée par le blocage de saisie** : non reproductible par l'API. Le blocage porte sur les hapas d'un traitement clôturé, jamais sur un hapa de stock, et `JOURS_SAISIE_RETROACTIVE` est désactivé (`None`). Les deux contrôles sont appliqués par le service, sans requête dédiée.
- **Autres finalités de sortie** : la sortie de stock n'a que le type `GROSSISSEMENT` ; il n'existe pas d'autre finalité à valider « comme avant ».
- **Bassin avec hapa** : l'API refuse la création d'un hapa en bassin de grossissement. Le dossier crée le bassin en `REPRODUCTION`, y ajoute un hapa, puis le passe en `GROSSISSEMENT`.

## Indicateurs (collection grossissement, archivée)

Le dossier **07 Indicateurs** est autonome, à **dates fixes** (cycle de 2026, entrée des lots le 2026-01-01) et à références uniques par exécution : il peut être relancé sur la même base. Il crée ses bassins, ses lots, leurs mortalités et les distributions de provende, puis vérifie l'objet `indicateurs` de chaque pesée :

- un lot seul (S1), dont la biomasse en baisse (IC `null`), une période sans provende, la modification et l'annulation de la dernière pesée (la pesée reste consultable, son instantané disparaît) ;
- deux lots d'espèces différentes dans un même bassin, avec le recalcul croisé de la provende (81,753 kg puis 61,993 kg pour le lot A) ;
- une pesée le jour même de l'entrée (GMQ `null`).

```powershell
npx newman@6.1.3 run tests/postman/archives/grossissement_sortie_lot.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000" --folder "07 Indicateurs"
```

Les instantanés sont recalculés pour tout le bassin à chaque création, correction ou annulation de pesée, à partir des seules pesées valides. L'effectif de chaque pesée est alors relu dans le registre (l'`effectif_vivant` de la pesée reste la trace de la saisie ; celui de `indicateurs` est l'effectif relu). Une distribution ou une mortalité saisie après coup sur une période déjà pesée n'est donc prise en compte qu'à la prochaine opération de pesée du bassin.

## Suivi de cycle (collection grossissement, archivée)

Le dossier **09 Suivi de cycle** teste `GET /api/v1/grossissement/lots-grossissement/{id}/suivi/?date_reference=AAAA-MM-JJ`. Il est autonome, à dates fixes et à références uniques par exécution : il recrée le lot S1 du dossier 07 (entrée le 2026-01-01, pesées de 45 g puis 80 g), puis lit le suivi au 2026-01-11 (aucune pesée), au 2026-03-10 (valeurs de l'exemple du contrat) et au 2026-03-25 (pesée J75 en retard de 8 jours). Il vérifie aussi la liste de sélection (`?statut=ACTIF`, `date_entree`, `jour_de_cycle`), la lecture par un employé, le refus sans connexion, une `date_reference` invalide (400) et un lot inexistant (404).

```powershell
npx newman@6.1.3 run tests/postman/archives/grossissement_sortie_lot.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000" --folder "09 Suivi de cycle"
```

Les exemples du contrat pour le frontend sont dans `docs/contrats/` (`suivi_lot.exemple.json`, `suivi_lot_vide.exemple.json`, `lots_en_cours.exemple.json`). Ils sont produits par l'API à partir du même scénario (`GENERER_EXEMPLES=1 python manage.py test apps.grossissement.tests.test_suivi`) ; sans cette variable, le test vérifie qu'ils ont toujours la structure de la réponse.

Fuseau : le serveur est à l'heure d'Antananarivo (`TIME_ZONE = "Indian/Antananarivo"`). Les dates relatives des collections (`dateOnly`) sont calculées à UTC+3 pour coïncider avec la « date du jour » du serveur.

## Clôture (collection grossissement, archivée)

Le dossier **10 Clôture** est autonome, à dates fixes et à références uniques : il recrée le lot S1 (CARPE, entrée le 2026-01-01, pesées de 45 g puis 80 g), vérifie que la clôture est refusée sous le seuil (300 g pour la carpe), enregistre une pesée finale de 300 g, puis teste l'aperçu, l'ancien format refusé, le refus pour un employé, la clôture (finaux, message, lot d'origine `CLOTUREE`), la seconde clôture refusée, la mortalité et la distribution de provende refusées après la clôture, l'historique, l'évacuation (puis la seconde refusée), le solde nul et le suivi en lecture seule.

```powershell
npx newman@6.1.3 run tests/postman/archives/grossissement_sortie_lot.postman_collection.json -e tests/postman/pisciculture_local.postman_environment.json --env-var "base_url=http://localhost:8000" --folder "10 Clôture"
```

Clôtures adaptées au nouveau flux (dernière pesée ≥ seuil, date du jour, aucun poids ni motif saisi, évacuation à part) : dossier 05 (pesée finale du lot A, aperçu, clôture, évacuation), dossier 06 (pesée finale du lot B à J-6 avant sa mortalité totale, clôture à effectif nul) et dossier 10 de la collection E2E (pesée finale du lot C à 10 %, clôture, évacuation ; l'ancien format est refusé). La collection E2E fait donc désormais une pesée, la seule.

## Clôture du traitement (collection E2E)

Dossier 05 : l'employé lit le résumé de clôture (`GET /api/v1/traitement/{id}/apercu-cloture/`, 05.00a) mais la clôture lui est refusée (403, 05.00b) ; la clôture par l'administrateur (05.01) renvoie `message` et `mise_en_stock_possible`.

## Rôles et matrice des permissions

Prérequis depuis la matrice des permissions (2026-11-17) : la base doit contenir un compte `directeur_demo` (rôle `Directeur`, statut `ACTIF`, mot de passe de l'environnement `director_password`), créé par l'Administrateur après le `migrate`. Les écritures de production faites auparavant par `gestionnaire_demo` passent par le directeur (06.56, 08.70 de la collection grossissement ; 08.11, 09.04 de l'E2E), avec une connexion directeur ajoutée (06.02b, 08.02b, 00.03b). Refus ajoutés : gérante qui corrige une pesée (06.56b), qui ouvre un traitement (00.04a) et qui s'attribue le rôle Administrateur (00.04b à 00.04d).
