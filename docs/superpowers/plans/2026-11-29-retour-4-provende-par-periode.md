# Retour 4 : provende par période : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** saisir la provende par période. Une période a une date de début, une date de fin et une quantité réellement donnée, en grammes, par hapa ou par bassin. L'ICA, le contexte IA, les totaux, les jours manquants et un nouveau cumul « depuis l'ouverture du stade » se calculent tous à partir d'une répartition égale de la quantité sur les jours de la période.

**Architecture :**
- `ConsommationProvende` reçoit `date_debut`. `date_distribution` en est la fin, et `quantite_kg` passe à 3 décimales.
- Une fonction pure, `provende/calculs.py`, répartit une période sur ses jours ; tous les lecteurs l'utilisent.
- Saisie : un service `enregistrer_periode`, qui crée plusieurs lignes en une transaction. L'ancienne saisie, `enregistrer_distribution`, devient un cas d'un jour.

**Tech Stack :** Django 5.2, DRF, PostgreSQL ; tests dans Docker.

**Spec :** `docs/superpowers/specs/2026-11-29-retour-4-provende-par-periode-design.md`

## Global Constraints

- Messages et noms en français. Erreurs `ValidationError({"<clé API>": …})`, avec les clés `id_bassin`, `id_hapa`, `id_provende`, `date_debut`, `date_fin`, `lignes`, `date_distribution`.
- `provende` n'importe pas `grossissement` : il passe par les signaux (`distribution_avant_enregistrement` reçoit en plus `date_debut` et `date_fin` ; `date_locale` reste égal à la fin, pour la compatibilité).
- Période ≤ **31 jours**. Pas de chevauchement pour une même cible et une **même provende** (des provendes différentes peuvent se chevaucher).
- Type `TRAITEMENT` seulement en bassin `TRAITEMENT`, et seul type permis dans ce bassin.
- Les clés des contrats `suivi`, `contexte-ia` et `alimentation` ne changent pas.
- Droits : `consommations_provende.periode` = `TERRAIN`, `consommations_provende.cumul` = `TOUS`.
- **Pas de commit avant la validation du développeur.** Ensuite, 3 commits groupés avec `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, sans les fichiers personnels du développeur.
- Tests : `docker compose -f ../docker-compose.yml exec -T backend python manage.py test <cible>`, une seule suite à la fois.

## Review Focus

1. **Deux périodes qui se touchent**, du 1er au 7 puis du 8 au 14 : elles sont acceptées. Du 1er au 7 puis du 7 au 10 : refusé. → `test_periodes_adjacentes_acceptees_chevauchement_refuse` (Task 2).
2. **Ancienne saisie deux fois le même jour**, même cible et même provende : désormais refusée (chevauchement), alors qu'elle était acceptée avant. Les tests anciens qui en dépendent sont adaptés, et chaque adaptation est notée au registre de suivi. → `test_ancienne_saisie_meme_jour_refusee` (Task 2).
3. **Période à cheval sur une pesée** : l'ICA est égal à celui d'une saisie quotidienne équivalente. → `test_ica_periode_egale_saisie_quotidienne` (Task 3).
4. **Hapa dont le lot change pendant la période** (sortie, puis entrée d'un autre lot) : refusé. → `test_lot_change_pendant_la_periode_refuse` (Task 2).
5. **Grossissement : période qui touche un lot clôturé, ou qui commence avant la mise en place** : refusé. → `test_grossissement_periode_lot_cloture_ou_avant_mise_en_place` (Task 2).

---

### Task 1 : Modèle, migration et répartition par jour

**Files :**
- Modify : `apps/provende/models.py` (`ConsommationProvende` : `date_debut = DateField(null=True)` dans la migration de schéma, puis rempli ; `quantite_kg` en `max_digits=10, decimal_places=3`)
- Create : `apps/provende/migrations/00XX_periode.py` : schéma, puis `RunPython` qui pose `date_debut` = jour local de `date_distribution` (fuseau `Indian/Antananarivo`). Le champ reste `null=True` en base, et le service l'impose toujours.
- Create : `apps/provende/calculs.py`
- Test : `apps/provende/tests/test_periode.py` (nouveau)

**Interfaces :**
- Produces :
  - `repartir_par_jour(date_debut: date, date_fin: date, quantite_kg: Decimal) -> dict[date, Decimal]` : parts égales au gramme (0,001 kg), le reste au dernier jour, somme exacte ;
  - `jours_periode(consommation) -> (date_debut, date_fin)` : `date_debut`, ou à défaut le jour local de `date_distribution`, et la fin = jour local de `date_distribution` ;
  - `quantites_par_jour(consommations) -> defaultdict(Decimal)` : somme des répartitions.

- [ ] Tests :
  - `test_repartition_un_jour` ;
  - `test_repartition_sept_jours_exacte` : 1 000 g sur 7 jours → **0,142 kg** les 6 premiers jours et **0,148 kg** le dernier, somme 1,000 kg ;
  - `test_repartition_zero` ;
  - `test_migration_periode_un_jour`.
- [ ] RED, puis implémentation, puis GREEN (`apps.provende.tests.test_periode`), puis `migrate`.

### Task 2 : Saisie par période (service, route, règles)

**Files :**
- Modify : `apps/provende/services.py`
  - nouveau `enregistrer_periode(*, bassin, provende, date_debut, date_fin, lignes, observation, utilisateur) -> list[ConsommationProvende]` ;
  - `enregistrer_distribution` délègue à ce service, avec une période d'un jour : la limite de 3 par jour et le contrôle de la minute sont retirés, et le chevauchement les remplace.
- Modify : `apps/provende/signals.py` (documenter `date_debut` et `date_fin`)
- Modify : `apps/grossissement/receivers.py` (`_refuser_periode_lot_cloture(bassin, debut, fin, action)` refuse un lot clôturé dont la période [mise en place, clôture] **touche** [debut, fin] ; il faut un lot `ACTIF` mis en place au plus tard le `date_debut` ; l'annulation vérifie la période de la saisie)
- Modify : `apps/provende/serializers.py` (`PeriodeConsommationSerializer` : `id_bassin`, `id_provende`, `date_debut`, `date_fin`, `lignes` non vide de `{id_hapa?, quantite_g ≥ 0}`, `observation` ; `ConsommationProvendeSerializer` ajoute `date_debut`, `date_fin`, `nombre_jours` et `quantite_g` en lecture seule)
- Modify : `apps/provende/viewsets.py` (action `periode`, POST, `url_path="periode"` → 201 `[...]`)
- Modify : `apps/core/permissions.py`, `apps/core/tests/test_matrice_couverture.py`
- Test : `apps/provende/tests/test_periode.py`

**Règles** (spec §4), dans l'ordre : bassin actif → dates (fin ≤ aujourd'hui, début ≤ fin, au plus 31 jours, début ≥ création de la provende) → type `TRAITEMENT` → cibles (hapas obligatoires en `TRAITEMENT`/`STOCKS`, sinon une seule ligne sans hapa) → poissons et lot constant → chevauchement → signal → écriture. Une ligne par cible, `date_distribution` = fin à l'heure de la saisie (ou 23:59 locale si la fin est passée), `quantite_kg` = grammes / 1000.

- [ ] Tests :
  - `test_periode_plusieurs_hapas_une_transaction` ;
  - `test_bassin_sans_hapa_une_ligne` ;
  - `test_hapa_manquant_doublon_ou_hors_bassin` ;
  - `test_dates_invalides` (futur, fin < début, 32 jours) ;
  - `test_type_traitement_hors_traitement_et_inverse` ;
  - `test_periodes_adjacentes_acceptees_chevauchement_refuse` ;
  - `test_provendes_differentes_meme_periode_acceptees` ;
  - `test_lot_change_pendant_la_periode_refuse` ;
  - `test_cible_sans_poisson_refusee` ;
  - `test_erreur_sur_une_ligne_rien_ecrit` ;
  - `test_ancienne_saisie_meme_jour_refusee` ;
  - `test_grossissement_periode_lot_cloture_ou_avant_mise_en_place` ;
  - `test_route_periode_et_droits` (Employé 201, Gestionnaire 403, anonyme 401).
- [ ] RED, puis implémentation, puis GREEN. Ensuite, `apps.provende` et `apps.grossissement` en entier : chaque ancien test adapté (3 par jour, unicité de la minute, `distributions_restantes`) donne une ligne `Ruling:` au registre de suivi.

### Task 3 : Lecteurs (ICA, contexte IA, totaux, jours manquants)

**Files :**
- Modify : `apps/grossissement/services.py:697-706` (`quantites_par_jour` vient de `provende.calculs.quantites_par_jour` ; filtre : périodes qui touchent [date_min, date_max])
- Modify : `apps/grossissement/contexte_ia.py:_distributions` (renvoie les jours répartis compris dans la fenêtre, avec un identifiant de saisie) et `agregats.agregat_alimentation` (`nombre_distributions` = nombre de saisies distinctes ; les clés ne changent pas)
- Modify : `apps/provende/services.py` (`total_journalier` à partir de la répartition, sans `distributions_restantes`, avec `nombre_distributions` = nombre de saisies qui couvrent le jour ; `jours_manquants` : un jour est couvert s'il appartient à une période)
- Test : `apps/grossissement/tests/test_provende_periode.py` (ICA et contexte IA), et `apps/provende/tests/test_periode.py` (totaux et jours manquants)

- [ ] Tests :
  - `test_ica_periode_egale_saisie_quotidienne` ;
  - `test_contexte_ia_cles_inchangees_valeurs_reparties` ;
  - `test_totaux_journaliers_repartis` ;
  - `test_jours_manquants_avec_periodes`.
- [ ] RED, puis GREEN. Ensuite, `apps.grossissement` (suivi, contexte IA, exemples JSON) : un exemple JSON ne se régénère que par son propre test.

### Task 4 : Cumul depuis l'ouverture du stade

**Files :**
- Modify : `apps/provende/services.py` (`cumul_par_cible(bassin) -> dict`). Le stade du lot se lit par des requêtes sur les modèles `traitement`, `stocks` et `grossissement`, avec un import paresseux, comme le fait déjà `effectifs` avec `stocks`.
- Modify : `apps/provende/viewsets.py` (action `cumul`, GET, `?id_bassin=`)
- Modify : permissions et `ATTENDU`
- Test : `apps/provende/tests/test_cumul.py`

**Interfaces :**
- Produces : `{"id_bassin", "total_kg", "cibles": [{"id_hapa"|None, "nom_hapa", "lot": {"id","reference","stade"}|None, "partage": bool, "date_ouverture_stade", "total_kg", "derniere_saisie"}]}`.

- [ ] Tests :
  - `test_cumul_traitement` ;
  - `test_cumul_stock` ;
  - `test_cumul_grossissement_partage` ;
  - `test_periode_a_cheval_comptee_en_entier` ;
  - `test_annulee_exclue` ;
  - `test_droits_cumul`.
- [ ] RED, puis GREEN.

### Task 5 : Documentation, collection Postman, suite complète

- Documentation :
  - REGLES §7 ;
  - GUIDE §4.6 ;
  - `CLAUDE.md` ;
  - `docs/contrats/consommation_periode.exemple.json`, généré par un test `GENERER_EXEMPLES` ;
  - `tests/postman/generer_retour4.py`, avec sa collection et `apps/core/tests/test_collection_retour4.py`, sur le modèle du retour 6 ;
  - le README des tests.
- [ ] Rejeu Django des deux collections. Suite complète `apps` → OK. Relecture indépendante de la branche. Puis la commande newman pour le développeur, et **attente de sa validation**.

### Commits (après validation)
1. `feat(provende): saisie de la consommation par période`
2. `feat(grossissement): ICA, contexte IA et cumul depuis les périodes de provende`
3. `docs: provende par période (retour 4)`
