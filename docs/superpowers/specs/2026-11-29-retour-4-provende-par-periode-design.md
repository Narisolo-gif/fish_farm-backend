# Retour 4 : consommation de provende saisie par période

État : proposition du 2026-11-29, validée sur maquette par l'exploitant (maquette « consommation provende »). À valider par le développeur avant le code.
Branche : `fix/retour-4-provende-par-periode`, créée depuis `release/1.1.0`.

## 1. Intention

Aujourd'hui, les ouvriers devraient enregistrer chaque distribution (jusqu'à 3 par jour), dans chaque hapa et dans chaque bassin. Ce n'est pas praticable.

À la place, on saisit **une période** (date de début, date de fin) et, pour chaque hapa (ou pour le bassin entier s'il n'a pas de hapa), **la quantité réellement donnée pendant toute la période**, en grammes. La ration n'est pas affichée : elle n'est pas fixe.

## 2. Décisions validées (développeur et exploitant)

| Sujet | Décision |
|---|---|
| Saisie | Partie commune : provende, date de début, date de fin. Une ligne par hapa, ou une seule ligne pour un bassin sans hapa : la quantité réellement distribuée sur la période, **en grammes**. |
| Ration | Ni affichée ni enregistrée, tant que l'exploitant ne le demande pas. |
| Type de provende | La provende `TRAITEMENT` ne s'applique qu'en bassin de traitement. Les autres correspondances type/stade sont à préciser par l'exploitant. |
| Un hapa = un lot | Applicable là où la règle existe déjà : hapas de traitement, et hapas de stock. Si le lot présent change pendant la période, la saisie est refusée. |
| Bassin de grossissement | Pas de hapa : une quantité pour le bassin, partagée par les lots présents. Aucune répartition à la saisie ; l'ICA répartit déjà au prorata de la biomasse, jour par jour. |
| Chevauchement | Refusé, pour une même cible (hapa ou bassin) et une même provende. |
| Limite de 3 distributions par jour | Supprimée. |
| ICA | La quantité d'une période est répartie **à parts égales sur ses jours**, ce qui reconstitue `quantites_par_jour`. Le reste du calcul ne change pas. L'ICA cumulé reste exact ; l'ICA d'une période entre deux pesées suppose une distribution régulière. |
| Tableau de bord | « Distributions restantes » disparaît, remplacé par le **total cumulé depuis l'ouverture du stade du lot présent** jusqu'à la dernière saisie. Une période qui commence avant l'ouverture du stade compte en entier. |

## 3. Modèle (écart avec le MCD du manuel : extension seulement)

`ConsommationProvende` :
- **nouvel attribut** `date_debut` (DateField) ;
- `date_distribution` est conservée et représente **la fin** de la période : la date-heure de saisie, le dernier jour ;
- `quantite_kg` est conservée et passe à **3 décimales**, pour stocker les grammes exactement. L'API reçoit des grammes et les convertit.

Migration : chaque saisie existante devient une période d'un jour (`date_debut` = jour local de `date_distribution`).

Aucun nouveau modèle, aucune fiche de rationnement.

## 4. Règles d'une saisie par période (`provende.services.enregistrer_periode`)

1. Le bassin est actif. La provende ne précède pas `date_debut`.
2. `date_debut` ≤ `date_fin` ≤ aujourd'hui. Une période ne dépasse pas **31 jours**, ce qui évite les erreurs de saisie grossières (validé par le développeur, 2026-11-29).
3. Type de provende : en bassin `TRAITEMENT`, seulement le type `TRAITEMENT` ; ailleurs, jamais le type `TRAITEMENT`.
4. Cibles :
   - bassin de `TRAITEMENT` ou de `STOCKS` : une ligne par hapa (au moins une), hapas actifs du bassin, sans doublon ;
   - autre bassin : une seule ligne, sans hapa.
5. Poissons présents : la cible contient des poissons vivants au début **et** à la fin de la période.
   - Pour un hapa, le **même lot** doit être présent du début à la fin (lu dans le registre, à chaque date de mouvement de la période). Sinon, refus : « Le lot du hapa H a changé pendant la période ».
6. Pas de chevauchement avec une saisie valide de la même cible et de la **même provende**. Deux provendes différentes peuvent couvrir la même période (validé par le développeur).
7. Grossissement : signal `distribution_avant_enregistrement`, étendu avec `date_debut` et `date_fin`. Le récepteur refuse une période qui touche celle d'un lot clôturé, ainsi qu'une période dont le début précède la mise en place du lot `ACTIF`.
8. Quantité de chaque ligne : un entier de grammes ≥ 0, la valeur 0 étant permise pour un hapa non nourri. Toutes les lignes sont enregistrées dans **une transaction**, une `ConsommationProvende` par ligne.

Ancienne saisie (`POST consommations-provende/`, `date_distribution` + `quantite_kg`) : conservée pour la compatibilité (collection Postman, simulation, frontend actuel). C'est une période d'un jour, soumise aux mêmes règles 3 à 7.

Annulation : inchangée (motif obligatoire). Le signal d'annulation porte la période.

## 5. Lecteurs mis à jour (répartition égale par jour)

- Fonction pure `provende.calculs.repartir_par_jour(date_debut, date_fin, quantite_kg) -> {jour: kg}`. La répartition est exacte au gramme près : le reste va au dernier jour, et la somme est égale à la quantité.
- **ICA** (`grossissement.services`, construction de `quantites_par_jour`) : il utilise cette répartition. `allouer_provende` et `calculer_instantanes` ne changent pas.
- **Contexte IA** (`contexte_ia._distributions`) : il renvoie les jours répartis compris dans la fenêtre de 7 jours. Les clés du bloc `alimentation` **ne changent pas**, donc le service IA n'a rien à modifier :
  - `nombre_distributions` = nombre de saisies qui touchent la fenêtre ;
  - `jours_nourris` = jours couverts ;
  - `moyenne_kg_par_jour_nourri` = total ÷ jours couverts.
- **Totaux journaliers** (`totaux-journaliers`) : le total de chaque jour vient de la répartition. Le champ `distributions_restantes` est **supprimé**.
- **Jours manquants** (`jours-manquants`) : un jour est couvert s'il appartient à une période valide.

## 6. API

| Route | Changement |
|---|---|
| `POST /api/v1/provende/consommations-provende/periode/` (nouveau) | `{id_bassin, id_provende, date_debut, date_fin, lignes: [{id_hapa?, quantite_g}], observation?}` → 201 `{lignes créées}`. |
| `GET …/consommations-provende/` | Chaque saisie renvoie aussi `date_debut`, `date_fin`, `nombre_jours` et `quantite_g`. |
| `GET …/consommations-provende/cumul/?id_bassin=` (nouveau) | Pour chaque hapa (ou pour le bassin) : `lot` présent (référence, stade), `date_ouverture_stade`, `total_kg` depuis cette date, `derniere_saisie` (date de fin), et `partage` (plusieurs lots). Plus le total du bassin. |
| `GET …/totaux-journaliers/` | `distributions_restantes` est retiré. |

Ouverture du stade du lot présent :
- `EN_TRAITEMENT` → `Traitement.date_ouverture` ;
- `EN_STOCK` → `MiseEnStock.date_mise_en_stock` ;
- en grossissement → `LotGrossissement.date_mise_en_place` du lot `ACTIF`.

Droits (`MATRICE`, ressource `consommations_provende`) :
- `periode` = `TERRAIN`, comme la saisie actuelle ;
- `cumul` = `TOUS`.

## 7. Ce qui ne change pas
- Le calcul de l'ICA (répartition par biomasse, ICA de période, ICA cumulé), les seuils, les alertes.
- Les contrats `suivi` et `contexte-ia` : mêmes clés.

## 8. Tests (TDD)
- `repartir_par_jour` : 1 jour, 7 jours, un reste non divisible (somme exacte), 0 g.
- Saisie par période :
  - plusieurs hapas en une transaction ;
  - bassin de grossissement : une ligne ;
  - un hapa manquant ou en double → 400 ;
  - un chevauchement → 400 (et deux périodes qui se touchent sans se chevaucher → OK) ;
  - une date future, une fin avant le début, plus de 31 jours → 400 ;
  - un type `TRAITEMENT` hors traitement, et l'inverse → 400 ;
  - un lot qui change pendant la période → 400 ;
  - un lot clôturé, ou une saisie avant la mise en place, en grossissement → 400 ;
  - une erreur sur une ligne : rien n'est écrit ;
  - droits.
- Compatibilité : l'ancienne saisie fonctionne (période d'un jour). Une deuxième saisie le même jour pour la même cible et la même provende est désormais refusée (chevauchement).
- ICA : une période de 7 jours à cheval sur une pesée donne la même valeur qu'une saisie quotidienne équivalente.
- Contexte IA : les clés `alimentation` sont inchangées, et les valeurs reflètent la répartition.
- Totaux journaliers et jours manquants, sur des périodes.
- Cumul : ouverture du stade selon le stade, une période à cheval sur l'ouverture comptée en entier, bassin partagé.
- Migration : les anciennes saisies deviennent des périodes d'un jour.
- Collection Postman « flux complet » rejouée sans changement, plus une collection « retour 4 ».

## 9. Documentation à reporter
- `context/REGLES_DE_GESTION_FISH_FARM.md` §7 ;
- `GUIDE_INTEGRATION_FRONTEND.md` §4.6 ;
- `CLAUDE.md` ;
- un exemple `docs/contrats/consommation_periode.exemple.json`.

## 10. Hors de ce retour
- Le frontend, qui recevra un prompt après validation.
- Une fiche de rationnement, et les correspondances entre type de provende et stade.
