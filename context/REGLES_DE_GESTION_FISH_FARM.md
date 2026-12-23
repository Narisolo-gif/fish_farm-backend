# Fish Farm : règles de gestion implémentées

Référence métier de la plateforme de gestion piscicole de Fish Farm Anosy, **alignée sur le code** (branche `fix/refont-sortie-grossissement`, novembre 2026). Les règles marquées **[À CONFIRMER]** ne sont pas tranchées : ne pas les implémenter sans demander.

Documents liés (voir `context/README.md`) :
- `CONTEXTE_INDICATEURS_GROSSISSEMENT.md` : sortie vers le grossissement, pesées, indicateurs.
- `CONTEXTE_CLOTURE_LOT.md` : clôture d'un lot de grossissement, évacuation, historique.
- `CONTEXTE_PHASE4_PAGE_SUIVI.md` : page de suivi de cycle et son contrat JSON.
- `GUIDE_INTEGRATION_FRONTEND.md` : routes, droits, formats et parcours écran par écran.

## 0. Consignes pour l'assistant de code

- Langue : français (messages d'erreur, libellés, commentaires). Noms de code existants conservés (`id_lot`, `id_bassin`, `effectif_entrant`, `code`, `ACTIF`…).
- Ne rien implémenter hors du périmètre demandé. En cas d'ambiguïté métier, poser la question avant de coder.
- Ne pas supprimer `supprimer_traitement` ni `supprimer_mise_en_stock` : outils de nettoyage en phase de test (la suppression d'une mise en stock est rendue inaccessible côté frontend).
- Tests : l'assistant écrit et lance les tests Django (base `test_` séparée) et les tests unitaires sans base. Il **écrit** les collections Postman ; le développeur les **exécute** avec newman.
- Migrations : l'assistant génère les fichiers (`makemigrations --check` sans écart) et peut les essayer sur une copie jetable de la base ; il **n'applique pas** `migrate` sur la base de développement. Il ne commite pas.
- Les règles ci-dessous prévalent sur toute version antérieure (voir `context/archives/` pour l'historique).

## 1. Contexte technique et conventions

- Backend Django 5.2 + Django REST Framework + SimpleJWT ; frontend Next.js (`http://localhost:3000`) ; PostgreSQL 16 ; Docker Compose.
- Chaîne métier : reproduction → ponte → éclosion → lot → traitement → mise en stock → sortie de stock → grossissement → clôture.
- Logique métier dans `services.py` (`@transaction.atomic`, verrous `select_for_update()` sur bassin, lot, hapa) ; validations aussi dans les serializers ; viewsets minces.
- Un lot est créé à partir d'une ou plusieurs éclosions de la même espèce. Chaque éclosion peut être répartie entre plusieurs lots ; la somme des quantités attribuées ne dépasse jamais les alevins obtenus. L'effectif initial du lot est la somme des contributions ; aucun effectif minimum n'est imposé. La composition est définie à la création.
- Erreurs : `ValidationError({"champ": "message"})`, clés alignées sur les champs de l'API (`id_lot`, `id_bassin`, `id_hapa`, `effectif_entrant`, `justification_ecart`, `date_…`, `detail`).
- L'utilisateur est toujours fourni par le serveur (`request.user`). Les dates d'opération sont posées par le serveur, sauf les dates de saisie métier prévues (mise en stock, pesée, mise en bassin, événements, distributions).
- Fuseau du projet : `TIME_ZONE = "Indian/Antananarivo"`. Les dates-heures sont stockées en UTC ; « aujourd'hui » et le jour d'une distribution sont calculés dans ce fuseau.
- Rôles (lus via `user.role.libelle`, utilisateur actif au `statut` `ACTIF`, libellés dans `apps/core/roles.py`) :
  - `Administrateur` : développeur, compte de support, accès à tout ;
  - `Directeur` : directeur des opérations ; démarre et termine chaque événement de production, corrige et annule, gère les référentiels ; seul à réparer une erreur (pas de suppléant) ;
  - `Gestionnaire` : gérante ; gère les comptes (sauf le rôle Administrateur) et consulte la production ;
  - `Employé` : terrain ; saisit les faits observés (mortalité, perte, provende, environnement, pesée) et rapporte les autres événements au directeur.
  Les droits par route sont dans la matrice `MATRICE` (`apps/core/permissions.py`), résumée dans `GUIDE_INTEGRATION_FRONTEND.md` ; conception : `CONCEPTION_MATRICE_PERMISSIONS.md`.
- Rien n'est supprimé physiquement pour les données métier : on annule (`statut`, motif obligatoire, `annulee_par`, `annulee_le`). Exceptions : les deux outils de nettoyage de la section 0.

## 2. Registre d'effectif (app `effectifs`)

### Principe
- `MouvementEffectif` est en **ajout seul** : `save()` sur un mouvement existant et `delete()` lèvent une `ValidationError`.
- Types : `ENTREE`, `SORTIE`, `MORTALITE`, `PERTE`, `AJUSTEMENT_POSITIF`, `VENTE`, `ANNULATION`.
- Effectif = Σ(sens × quantité), **jamais stocké**, toujours calculé (`effectif_vivant`, `effectifs_du_bassin`, `effectifs_par_hapa`). Suivi par bassin + espèce et, quand un hapa existe, par hapa.
- L'effectif n'est **jamais négatif, à aucune date** (contrôle cumulatif à chaque écriture).
- **Un hapa contient un lot à la fois.** Le lot présent dans un compartiment (bassin, hapa, espèce) se lit en **rejouant ses mouvements dans l'ordre** (date, puis ordre d'enregistrement : un lot sorti le matin et un lot entré l'après-midi du même jour sont distingués) : `rejouer_compartiment`, `lots_presents`, `lots_presents_dans_hapa`, `effectifs_lot` (`apps/effectifs/calculs.py`). Un mouvement sans lot est attribué au lot seul présent ; quand le compartiment est vide, plus aucun lot n'y est présent (pas de reliquat d'un lot parti après des morts). Mise en stock et sortie de stock s'appuient sur ce calcul.
- **Effectif vivant d'un lot** : `effectifs_lot(lot)`, par compartiment où il est présent (hapa de traitement ou de stock, bassin de grossissement).
- Historique : la migration `effectifs` 0009 a rattaché au lot présent les mortalités et pertes enregistrées sans lot (seul `lot_origine` vide est complété ; quantités et dates inchangées).
- Correction : uniquement par un mouvement `ANNULATION` lié (`annuler_mouvement`) ; un mouvement n'est annulé qu'une fois ; on n'annule pas une annulation.
- Chaque mouvement est daté (`DateField`) et rattaché à son opération d'origine (lien générique `operation_source`).

### Règle de dépendance (stricte)
- Les apps métier importent `effectifs` ; `effectifs` n'importe **aucune** app métier. Il notifie par signaux Django (`send`, pas `send_robust`, dans la même transaction) :
  - `sortie_stock_avant_annulation` : avant l'annulation d'une sortie de stock ;
  - `mouvement_avant_annulation` : avant un contre-mouvement ;
  - `mouvement_avant_enregistrement` : avant tout nouveau mouvement (registre figé d'un lot de grossissement clôturé).
- Même principe pour `provende`, qui émet `distribution_avant_enregistrement` et `distribution_avant_annulation`.

## 3. Hapas

- Enceinte en filet dans un bassin, qui sépare un groupe de poissons.
- **Obligatoire** dans les bassins de TRAITEMENT et de STOCKS ; **interdit** en GROSSISSEMENT (un bassin de grossissement doit être sans hapa actif).
- Un hapa est **neutre** : la destination des poissons (`GROSSISSEMENT` ou `VENTE`) est portée par la ligne de mise en stock `MiseEnStockHapa.destination`, hapa par hapa (retour 6, 2026-11-29).
- Un hapa de stock destiné au grossissement contient un seul lot. Le mélange reste possible entre lots dont la destination est `VENTE` dans ce hapa ; la provende de ce hapa n'est alors pas attribuable à un seul lot.

## 4. Traitement (app `traitement`)

- Un lot a au plus un traitement (OneToOne). Ouverture possible pour un lot au stade `CREEE` dont le parcours n'est pas `SANS_TRAITEMENT`.
- Bassin actif de catégorie TRAITEMENT ; **un ou plusieurs hapas** (`TraitementHapa`, chacun avec son effectif initial), sans doublon, du même bassin, libres : vides à la date d'ouverture, sans traitement en cours, et **sans mouvement daté après la date d'ouverture** (pas d'ouverture antidatée sous un lot déjà présent). `effectif_initial` = somme des hapas, > 0.
- À l'ouverture : statut `EN_COURS`, une `ENTREE` par hapa, lot au stade `EN_TRAITEMENT`.
- **Durée prévue** (retour 3, 2026-11-29) : **25 jours** (`traitement/calculs.py`, `DUREE_TRAITEMENT_PREVUE_JOURS`, constante du code).
  - Date de fin prévue = ouverture + 25 jours, selon la même convention que `duree_jours`. Elle est indicative : la clôture reste manuelle, à la date choisie.
  - Chaque traitement renvoie `duree_prevue_jours`, `date_fin_prevue`, `jour_de_traitement`, `jours_restants` (négatif en cas de retard) et `etat_duree`.
  - `etat_duree` vaut :
    - `EN_COURS` : traitement ouvert, au plus tard le jour prévu ;
    - `EN_RETARD` : traitement ouvert, après le jour prévu ;
    - `CLOTURE_ANTICIPEE` : clôturé avant le jour prévu ;
    - `CLOTURE_DANS_LES_TEMPS` : clôturé à partir du jour prévu.
  - Filtre de la liste : `?etat_duree=`.
  - L'aperçu de clôture ajoute `date_fin_prevue`, `cloture_anticipee` et un `avertissement` qui ne bloque jamais.
- Mortalités et pertes du traitement saisies **par hapa** (journal `effectifs`) et rattachées au lot présent.
- Effectifs par hapa du traitement (`GET …/{id}/effectifs/`) : `effectif_actuel` est celui **du lot du traitement** (0 une fois le lot mis en stock), pas celui du hapa, qu'un autre lot a pu occuper depuis.
- **Clôture** (Administrateur, Directeur) :
  1. Boîte de validation en lecture seule (`apercu-cloture`) : lot, espèce, bassin, dates (ouverture, clôture = `date_cloture` facultative, aujourd'hui par défaut, durée), effectif initial, effectif final, morts et pertes, taux de survie, `cloturable` / `raison_refus`.
  2. Validation : l'`effectif_final` de chaque hapa est **calculé depuis le registre** (jamais saisi ; refusé s'il dépasse l'effectif initial) ; `date_cloture` saisie ou aujourd'hui par défaut : ni future, ni antérieure à l'ouverture, ni antérieure à un mouvement des hapas du traitement pour l'espèce du lot (les effectifs finaux sont lus à cette date) ; statut `CLOTUREE` ; un `BlocageSaisie` est posé sur chaque hapa.
  3. Le frontend propose ensuite la mise en stock (redirection vers le formulaire) ou non. Sans mise en stock, le lot reste `EN_TRAITEMENT` et les hapas restent bloqués.
- Après la clôture : **aucune mortalité ni perte** sur les hapas du traitement tant que la mise en stock n'est pas faite ; la provende reste permise. Un écart de comptage se justifie à la mise en stock (section 5), jamais par une perte.
- L'Employé et la Gestionnaire consultent et lisent l'aperçu de clôture ; seuls l'Administrateur et le Directeur ouvrent et clôturent un traitement.

## 5. Mise en stock (app `stocks`)

- Un lot a au plus une mise en stock (OneToOne) ; le lot entier est transféré.
- Conditions : lot au stade `CREEE` (sans traitement) ou `EN_TRAITEMENT` avec traitement `CLOTUREE` (le parcours n'est pas contrôlé : un lot `TRAITEMENT_REQUIS` encore `CREEE` peut être mis en stock sans traitement, voir section 12) ; bassin actif de catégorie STOCKS avec au moins un hapa actif ; **un ou plusieurs hapas** de stock (`MiseEnStockHapa`, effectif entrant et **destination** par hapa).
- **Destination par hapa** (retour 6, 2026-11-29) : `GROSSISSEMENT` ou `VENTE`. Le lot reste un seul lot.
  - Sa `finalite` est **calculée** : `GROSSISSEMENT` si tous ses hapas vont au grossissement, `VENTE` s'ils vont tous à la vente, `MIXTE` sinon.
  - Compatibilité : un corps qui ne donne que `finalite` (`GROSSISSEMENT` ou `VENTE`) applique cette destination à tous les hapas. Une finalité qui contredit les destinations est refusée (400 sur `finalite`).
  - Le mélange avec un lot déjà présent se juge hapa par hapa (section 3).
- Stade après la mise en stock : `EN_STOCK`, y compris pour un lot entièrement destiné à la vente. Les poissons « vente » ne font plus l'objet d'un suivi biologique.
- **Clôture manuelle d'un lot 100 % vente** (décision du développeur, 2026-11-29) :
  - `GET /api/v1/stocks/{id}/apercu-cloture/` (tous les rôles, rien n'est écrit) donne les hapas vente non vides, `effectif_restant`, `cloturable` et `raison_refus` ;
  - `POST …/cloturer/` (Administrateur, Directeur) fait passer le lot à `CLOTUREE`, **sans mouvement** ;
  - conditions : finalité `VENTE`, lot `EN_STOCK`, et hapas vente **vides** (tout vendu, ou morts saisis en mortalité) ;
  - un lot `MIXTE` se clôture avec son lot de grossissement.
- `effectif_entrant` (somme des hapas) > 0 et **jamais supérieur** à la référence : `effectif_final` du traitement, ou `quantite_initiale` du lot sans traitement. `ecart_effectif` = entrant − référence ; si non nul, `justification_ecart` obligatoire ; aucun mouvement de perte pour l'écart.
- `date_mise_en_stock` : saisissable, pas dans le futur, et jamais antérieure à la clôture du traitement du lot.
- Dans une transaction : `SORTIE` de chaque hapa de traitement (refusée si son effectif a bougé depuis la clôture), levée des blocages, `ENTREE` dans chaque hapa de stock, lot au stade `EN_STOCK`.
- **Modification** : refusée dès que la mise en stock a des mouvements, donc en pratique toujours (laissé tel quel, décision du 2026-11-17).
- **Suppression** : outil de test (annule les mouvements, rétablit le blocage du traitement, supprime l'opération, rétablit le stade) ; inaccessible côté frontend.
- Il n'existe pas de statut « clôturé » du stock : il est vidé par la sortie (section 8).

## 6. Mortalités et pertes (journal transversal, app `effectifs`)

- Saisie par hapa en TRAITEMENT et en STOCKS ; par **bassin + espèce** ailleurs (grossissement).
- **Mortalité** : poissons morts, comptés ; `cause_mortalite` obligatoire (liste fermée contenant « Inconnue »).
- **Perte** : poissons disparus sans cadavre ; `categorie_perte` et `justification` obligatoires.
- Chaque saisie crée un mouvement `MORTALITE` ou `PERTE`, **rattaché au lot présent** dans le hapa (ou, en grossissement, dans le bassin pour l'espèce) : l'API expose `id_lot` / `reference_lot` et filtre par `?lot=` (liste et totaux). Les morts d'un lot se lisent par lot, jamais par hapa et par date (un hapa vidé puis réoccupé le même jour mélangerait deux lots) ; le rattachement suit le lot d'étape en étape, donc les morts d'une étape se lisent par lot **et** par bassin de l'étape. Refusée si l'effectif devient négatif à une date quelconque, si le hapa est bloqué (traitement clôturé) ou si le registre est figé (lot de grossissement clôturé).
- Correction par annulation de l'événement (Administrateur, Directeur). L'Employé saisit et consulte ; la Gestionnaire consulte.

## 7. Journal de provende (app `provende`)

- La consommation vit dans `provende.ConsommationProvende`, pas dans `effectifs`.
- **Saisie par période** (retour 4, 2026-11-29). Une saisie couvre une période, de `date_debut` au jour de `date_distribution` (sa fin), et enregistre la quantité **réellement donnée** sur toute la période, en grammes (stockée en kg, avec 3 décimales). Une ancienne saisie couvre un seul jour.
  - Route : `POST consommations-provende/periode/` `{id_bassin, id_provende, date_debut, date_fin, lignes: [{id_hapa?, quantite_g}], observation?}`. Une ligne par hapa, toutes les lignes écrites dans une seule transaction.
  - L'ancienne route `POST consommations-provende/` (`date_distribution` + `quantite_kg`) reste acceptée : c'est une période d'un jour, soumise aux mêmes règles.
- Dates : fin ≤ aujourd'hui, début ≤ fin, au plus **31 jours**, début ≥ `Provende.date_creation`.
- Type : la provende `TRAITEMENT` ne s'utilise qu'en bassin de traitement, et c'est la seule acceptée dans ce bassin.
- Cible : hapa obligatoire en TRAITEMENT et en STOCKS ; bassin entier ailleurs, avec une seule ligne. La cible contient des poissons vivants au début et à la fin de la période. Pour un hapa, les **mêmes lots** doivent être présents pendant toute la période (lus dans le registre) ; sinon la saisie est refusée.
- **Pas de chevauchement** avec une saisie valide de la même cible et de la **même provende**. Deux provendes différentes peuvent couvrir la même période. Il n'y a plus de plafond de distributions par jour, ni de ration.
- **Répartition** (`provende/calculs.py`, `repartir_par_jour`) : la quantité d'une période est répartie à parts égales sur ses jours, au gramme près, et le reste va au dernier jour. Tous les lecteurs l'utilisent : l'ICA (`quantites_par_jour`), le contexte IA (clés inchangées), `totaux-journaliers` (sans `distributions_restantes`) et `jours-manquants` (un jour est couvert s'il appartient à une période). L'ICA cumulé est exact ; l'ICA entre deux pesées suppose une distribution régulière sur la période.
- **Cumul** : `GET consommations-provende/cumul/?id_bassin=` donne, par hapa (ou pour le bassin), le total depuis **l'ouverture du stade du lot présent**, et la date de la dernière saisie. L'ouverture du stade est :
  - pour un lot en traitement : l'ouverture du traitement ;
  - pour un lot en stock : la mise en stock ;
  - pour un lot en grossissement : la sortie vers le grossissement.
  Une saisie qui se termine après l'ouverture compte en entier. Si plusieurs lots sont présents, `partage` vaut vrai et l'ouverture retenue est la plus ancienne.
- Autorisée après la clôture d'un traitement.
- En **grossissement** : saisie par bassin, jamais par lot (la répartition entre lots est calculée). Elle est refusée si aucun lot `ACTIF` n'est en place au **début** de la période, ou si la période touche celle d'un lot clôturé (de sa mise en place à sa clôture). L'annulation d'une saisie de cette période est aussi refusée (chiffres biologiques figés).
- Correction par annulation (Administrateur, Directeur). L'Employé saisit et consulte ; la Gestionnaire consulte.

## 8. Sortie de stock

Deux types de sortie (`SortieStock.type_sortie`) ; statuts `VALIDEE` / `ANNULEE` (pas de brouillon).

**Vers le grossissement** (`GROSSISSEMENT`), par le flux unique de la section 9 :
- Le lot doit avoir la finalité `GROSSISSEMENT` ou `MIXTE`.
- Sortie **totale** des hapas « grossissement » du lot (pour un lot `MIXTE`, les hapas « vente » restent en stock). Les lignes par hapa sont calculées par le serveur. Une seule sortie validée de ce type par lot.
- Annulation (Administrateur, Directeur, motif obligatoire) : contre-mouvements, lot d'origine revenu `EN_STOCK`, lot de grossissement supprimé. Elle est refusée si le lot de grossissement a une pesée (même annulée) ou est clôturé.

**Vente** (`VENTE`, retour 6, 2026-11-29) :
- Route : `POST /api/v1/effectifs/sorties-stock/vente/` `{id_lot, date_sortie?, lignes: [{id_hapa, quantite}], observation?}`, réservée à l'Administrateur et au Directeur.
- Chaque hapa doit être un hapa « vente » de ce lot, actif et non bloqué. La quantité doit être positive et ne pas dépasser l'effectif **du lot** dans ce hapa (registre) ; la date ne peut être ni future ni antérieure à la mise en stock.
- La vente peut être partielle, en plusieurs fois. Elle n'enregistre ni prix ni acheteur.
- Écrit une `SortieStock` `VENTE` sans bassin de destination (`effectif_sortant` = `effectif_entrant` = total vendu), ses lignes, et un mouvement `VENTE` par hapa, avec le lot d'origine. Un hapa vidé est libéré.
- Le stade du lot n'est pas modifié : la vente est acceptée pour un lot `EN_STOCK`, `EN_GROSSISSEMENT` ou `CLOTUREE`.
- Aperçu pour le formulaire : `GET …/sorties-stock/apercu-vente/?id_lot=&date=`.
- Annulation : la même route `POST …/sorties-stock/{id}/annuler/` `{motif}`. Les mouvements `VENTE` reçoivent des contre-mouvements `ANNULATION`.

## 9. Grossissement (résumé)

Détail : `CONTEXTE_INDICATEURS_GROSSISSEMENT.md` et `CONTEXTE_CLOTURE_LOT.md`.

- **Sortie et création du lot en une transaction** (Administrateur, Directeur) : aperçu sans écriture, puis validation. Pesée initiale P0 sur échantillon (10 % par défaut) ; `effectif_entrant` ≤ quantité sortie (écart en moins justifié, écart en plus refusé) ; code proposé (`GR-AAAA-NNNN`) modifiable et unique ; bassin GROSSISSEMENT actif, sans hapa, au plus **deux lots `ACTIF`** d'espèces différentes.
- **Pesées** de suivi par lot, sur échantillon ; indicateurs (poids moyen, biomasse, GMQ, ICA) par lot.
- **Seuil de vente par espèce**, jugé sur la **dernière** pesée valide : TILAPIA 250 g, CARPE 300 g **[À CONFIRMER par l'exploitant]**. Simple signal ; précondition de la clôture ; jamais de clôture automatique.
- **Clôture** à la date du jour, sans saisie, puis **évacuation** différable du bassin.
- Statuts du lot de grossissement : `ACTIF`, `CLOTURE`. Stade du lot d'origine : `EN_GROSSISSEMENT`, puis `CLOTUREE` à la clôture.

## 10. Alertes

- **Catalogue unique** : `apps/grossissement/alertes.py` (`CATALOGUE`). Toute alerte y est déclarée (code, niveaux possibles, libellé, règle, unité du seuil, valeurs) et produite par `construire_alerte`, qui refuse un code, un niveau, un seuil ou des valeurs non déclarés. Même forme pour toutes : `{code, niveau, message, seuil: {valeur, unite, statut, source}, valeurs: {…}}`. Niveaux : `info`, `attention`, `critique` ; les alertes sont triées de la plus grave à la moins grave. `seuil.statut` vaut `PROVISOIRE` tant que l'exploitation n'a pas validé le seuil, puis `VALIDE`.
- **Seuils configurables** : modèle `monitoring.SeuilAlerte`, une ligne par règle × groupe d'espèces (`TILAPIA` générique, `CARPE`) × stade (`ALEVINAGE`, `GROSSISSEMENT`, `GENITEURS`) × niveau (`attention`, `critique`), avec la comparaison (`<`, `≥`, `>`), la valeur, les paramètres de mortalité (`nombre_minimal`, `fenetre_jours`, `persistance_jours`), `source`, `justification`, `statut`, `valide_par`, `date_validation`, `date_revue`. Modifiables dans l'admin Django (sans suppression ; historique de l'admin = auteur, date, champs modifiés). Un seuil `VALIDE` exige `valide_par` et `date_validation` (contrainte en base). Valeurs initiales **PROVISOIRES** (migrations `monitoring` 0002, et 0004 pour les composés azotés) : document « Validation seuils alerte - exploitant » et rapport « Seuils alerte ferme piscicole Anosy » (`fish-farm-ai/reports/`).
- **Bassin mixte** (les deux espèces présentes) : aucun seuil stocké ; on prend, niveau par niveau, la valeur la plus prudente des deux espèces (`monitoring.seuils.combiner_groupes`).

| Code | Niveau | Règle | Seuil | Valeurs |
|---|---|---|---|---|
| `PESEE_EN_RETARD` | attention | date de référence > prochaine pesée prévue + tolérance | `TOLERANCE_RETARD_PESEE_JOURS` (0), en `jour`, constante du code | `date_prevue`, `jours_de_retard` |
| `POIDS_VENTE_ATTEINT` | info | poids moyen de la dernière pesée valide ≥ seuil de l'espèce | `SEUIL_POIDS_VENTE_G` (TILAPIA 250, CARPE 300), en `g`, constante du code | `poids_moyen_g`, `date_pesee` |
| `OXYGENE_BAS` | attention, critique | dernière mesure du bassin < seuil (règles d'heure ci-dessous) | `SeuilAlerte` `OXYGENE`, en `mg/L` | `valeur_mg_l`, `date_heure_mesure`, `moment`, `age_heures`, `groupe_especes`, `stade`, `niveau_releve` |
| `TEMPERATURE_ELEVEE` | attention, critique | dernière mesure ≥ ou > seuil ; critique à confirmer | `SeuilAlerte` `TEMPERATURE_HAUTE`, en `°C` | `valeur_c`, `date_heure_mesure`, `moment`, `age_heures`, `groupe_especes`, `stade`, `a_confirmer` |
| `TEMPERATURE_BASSE` | attention, critique | dernière mesure < seuil, à toute heure | `SeuilAlerte` `TEMPERATURE_BASSE`, en `°C` | mêmes valeurs (`a_confirmer` toujours `false`) |
| `AMMONIAC_ELEVE` | attention, critique | dernière mesure > seuil, à toute heure | `SeuilAlerte` `AMMONIAC`, en `mg/L` | `valeur_mg_l`, `date_heure_mesure`, `moment`, `age_heures`, `groupe_especes`, `stade` |
| `AMMONIAC_TOXIQUE` | attention, critique | NH3 estimé (ammoniac total, pH, température de l'eau de la dernière mesure) ≥ seuil | `SeuilAlerte` `AMMONIAC_TOXIQUE`, en `mg/L` de NH3 | `valeur_mg_l` (NH3), `ammoniac_total_mg_l`, `ph`, `temperature_c`, `part_nh3_pct`, puis les valeurs de mesure |
| `NITRITE_ELEVE` | attention, critique | dernière mesure > seuil, à toute heure | `SeuilAlerte` `NITRITE`, en `mg/L` | mêmes valeurs |
| `NITRATE_ELEVE` | attention, critique | dernière mesure ≥ seuil, à toute heure | `SeuilAlerte` `NITRATE`, en `mg/L` | mêmes valeurs |
| `MORTALITE_ELEVEE` | attention, critique | taux de mortalité ≥ seuil, selon quatre règles (ci-dessous) ; une seule alerte, la plus grave | `SeuilAlerte` `MORTALITE_*`, en `%` | `regle`, `morts`, `taux_pct`, `date_debut`, `date_fin`, `fenetre_jours`, `jours_avec_saisie`, `denominateur` `{valeur, type}`, `nombre_minimal_morts` |

- **Qualité de l'eau** (`calculs.alerte_oxygene`, `calculs.alertes_temperature`, données lues par `alertes_lot.py`) : mesures du bassin du lot prises **depuis sa mise en place** et au plus tard à la date de référence ; stade `GROSSISSEMENT` ; groupe `MIXTE` si le registre montre les deux espèces dans le bassin. Moments en heure locale : `AUBE` de 04:00 à 07:00 incluses, `APRES_MIDI` de 12:00 à 18:00 exclue, `AUTRE` sinon (comparé directement). `age_heures` : âge de la mesure à la fin du jour de référence (ou maintenant).
  - Oxygène : une mesure de l'après-midi sous le seuil d'attention passe en critique (`niveau_releve`, le seuil indiqué reste celui franchi) ; si la dernière mesure est d'un autre moment, la dernière mesure de l'aube du même jour est aussi jugée et la plus grave l'emporte (une mesure normale l'après-midi n'efface pas une alerte de l'aube).
  - Chaleur : le niveau critique exige une confirmation (mesure précédente aussi au-dessus du seuil critique, ou mesure prise avant 12:00) ; sinon alerte « attention » avec `a_confirmer = true`. Froid : jugé à toute heure.
  - **Composés azotés** (`calculs.alertes_azote`, une alerte par composé, sur la dernière mesure, à toute heure). Ammoniac et nitrite doivent avoisiner 0 (règle de l'exploitation) : attention > 0, critique > 0,25 mg/L (ppm), pour les deux espèces et les trois stades. L'ammoniac saisi est l'**azote ammoniacal total** (bandelette) : sans correction par le pH et la température, 0,25 couvre le cas défavorable (pH 9, 28 °C : environ 0,12 mg/L total suffit à atteindre 0,05 mg/L de NH3 toxique). Nitrate, peu toxique : attention ≥ 20, critique ≥ 100 mg/L (sources). Comparaison aux sources : `BENCHMARK_SEUILS_AZOTE.md`. Une valeur absente n'est pas jugée.
  - **Ammoniac toxique NH3** (`calculs.alerte_ammoniac_toxique`) : non mesuré, il est **estimé** par Django sur la dernière mesure (Emerson et al. 1975) : pKa = 0,09018 + 2729,92 / (température de l'eau + 273,15) ; part de NH3 = 1 / (10^(pKa − pH) + 1) ; NH3 = ammoniac total × part (4 décimales). Seuils PROVISOIRES sur le NH3 : attention ≥ 0,02, critique ≥ 0,05 mg/L. Non jugé si l'ammoniac, le pH ou la température manque. S'ajoute à `AMMONIAC_ELEVE` (règle de l'exploitation sur le total), qui reste en place.
  - Pas de limite d'âge de la mesure (l'alerte `MESURE_MANQUANTE` n'est pas encore implémentée ; l'âge est fourni).
- **Mortalité** (`calculs.constats_mortalite`, `calculs.alerte_mortalite`, données lues par `alertes_lot.donnees_mortalite`) : morts = mouvements `MORTALITE` **non annulés** du compartiment bassin + espèce du lot, depuis la date de mise en place ; les `PERTE` ne sont pas des morts mais diminuent l'effectif. Seuils de l'espèce du lot, stade `GROSSISSEMENT`.
  - `JOURNALIERE` : morts du jour J / effectif au début de J (fin de J−1 ; effectif initial le jour de la mise en place), avec `nombre_minimal` de morts (5 pour « attention »). Seuils PROVISOIRES 0,2 % / 1 %.
  - `GLISSANTE` : morts de J−4 à J / effectif au début de la fenêtre (coupée à la mise en place). 1 % / 2,5 %.
  - `CYCLE` : morts depuis la mise en place / effectif initial. 10 % / 20 % (tilapia monosexe ou sexe inconnu ; le cas « sexes mélangés », 20 % / 30 %, n'est pas géré : aucune donnée sur le sexe).
  - `APRES_TRANSFERT` : morts du jour de mise en place et des 7 jours suivants / poissons transférés (effectif initial). 3 % / 10 % ; visible pendant cette fenêtre.
  - **Persistance** (`persistance_jours` = 7, règles `JOURNALIERE` et `GLISSANTE`) : l'alerte reste affichée tant qu'un des 7 derniers jours (ou une fenêtre finissant dans ces 7 jours) franchit le seuil ; elle disparaît après 7 jours de suite sous le seuil (document exploitant, règle MPO).
  - Plusieurs règles franchies : une seule alerte, au niveau le plus grave ; à égalité, `JOURNALIERE`, `GLISSANTE`, `CYCLE`, `APRES_TRANSFERT`.
  - **Un jour sans saisie n'est jamais « zéro mort »** : il n'est pas jugé (règle journalière) ; `jours_avec_saisie` indique combien de jours de la période ont une saisie.
  - Non implémentées : « hausse brutale » (comparaison à la moyenne des 7 jours précédents, inconnue quand des jours ne sont pas saisis), règles d'alevinage et de géniteurs.

- Calculées à la volée, jamais stockées, seulement pour un lot `ACTIF`. Le service IA les explique sans les recalculer.
- Plus tard : alerte `MESURE_MANQUANTE` (oxygène de l'aube non saisi, mesure trop ancienne, mortalité du jour non saisie), écart d'effectif entre deux étapes, alertes des stades alevinage et géniteurs.

## 11. Décisions : ne pas implémenter sans nouvelle demande

- Modification d'une mise en stock (aujourd'hui impossible en pratique).
- Prix et acheteur d'une sortie vente (validé par l'exploitant le 2026-11-29 : seulement les quantités).
- Suppression d'une mise en stock depuis le frontend.

## 12. Points ouverts

- Seuil de vente de la carpe (300 g).
- Seuils d'alerte d'oxygène, de température, de mortalité et des composés azotés : **PROVISOIRES**, en attente du retour de l'exploitant (heure et profondeur des mesures, aérateurs, étangs mixtes, tilapias monosexes ou non ; forme lue sur les bandelettes azote : ion NO2-/NO3- ou azote NO2-N/NO3-N).
- Biais de l'ICA calculé sur les poissons vivants seulement : accepté ou non.
- Âge maximal de la dernière pesée pour clôturer un lot de grossissement.
- Unités des paramètres environnementaux (°C, mg/L…), non enregistrées en base. (Droits tranchés : les trois rôles lisent, saisissent et modifient ; seul l'Administrateur supprime une mesure.)
- Attribution de la provende d'un hapa de stock partagé par plusieurs lots (destination `VENTE`).
- Mise en stock d'un lot `TRAITEMENT_REQUIS` sans traitement : aujourd'hui acceptée (aucun contrôle du parcours).
- Fin de vie d'un lot perdu avant le grossissement (effectif nul en traitement ou en stock) : à concevoir. La route `PATCH /api/v1/lots/{id}/cloturer/`, qui forçait `CLOTUREE` sans contrôle, est bloquée (commentée dans `apps/lots/viewsets.py`).

## 13. Décisions écartées (ne pas les réintroduire)

- Finalité portée par le hapa.
- Mortalité ou perte permise après la clôture d'un traitement ; effectif courant du hapa utilisé pour la mise en stock.
- Effectif stocké en colonne ou modifiable.
- Dépendance de `effectifs` ou de `provende` vers les apps de production.
- `send_robust` pour les signaux.
- Consommation de provende dans `effectifs`.
- Brouillon et validation en deux temps pour la sortie vers le grossissement ; création du lot de grossissement par signal.
- Poids initial saisi seul (`poids_initial_g`) : remplacé par la pesée initiale d'échantillon.
- Écart en plus à la sortie vers le grossissement.
- Pesée de bassin couvrant plusieurs lots (`PeseeLot`), pesée par recomptage complet ou par classes de taille (`PeseeGroupe`).
- Suppression physique d'une pesée (remplacée par l'annulation).
- Sortie partielle d'un stock vers le grossissement, répartition entre plusieurs lots.
- Interpolation de la biomasse ou de l'ICA entre deux pesées.
- Clôture automatique au seuil ; poids final ou motif saisis à la clôture ; évacuation automatique à la clôture.
