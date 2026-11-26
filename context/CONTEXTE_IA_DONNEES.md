# Contexte d'élevage transmis au service IA (`contexte-ia`)

État au 2026-11-26 (tâche 2.3 de la feuille de route, `fish-farm-ai/CLAUDE.md` § 10).

## Principe (manuel de stage)

- **Seuls des indicateurs agrégés quittent la plateforme**, jamais les données brutes.
- **Django est la seule source de vérité.** Il calcule tous les agrégats. Le service IA ne calcule rien et ne lit jamais la base : il appelle cette route et explique les alertes en langage naturel.

## Route

`GET /api/v1/grossissement/lots-grossissement/{id}/contexte-ia/?date_reference=AAAA-MM-JJ`

- Lecture seule (`POST` → 405). Authentification obligatoire (401 sinon). Droits : ceux de `suivi` (`MATRICE` `lots_grossissement.contexte_ia` = tous les rôles). Le compte de service en lecture seule sera créé par la tâche 3.1.
- `date_reference` : aujourd'hui par défaut ; un format invalide donne 400.
- Exemple réel, contrôlé par les tests : `docs/contrats/contexte_ia.exemple.json`. Pour le régénérer : `GENERER_EXEMPLES=1 python manage.py test apps.grossissement.tests.test_contexte_ia`.
- Code :
  - `apps/grossissement/agregats.py` : fonctions pures ;
  - `apps/grossissement/contexte_ia.py` : lecture de la base et assemblage ;
  - action `contexte_ia` de `LotGrossissementViewSet`.

## Contenu

| Bloc | Origine | Pourquoi il est transmis |
|---|---|---|
| `lot`, `dernieres_valeurs`, `alertes`, `seuil`, `calendrier.prochaine_pesee` | `suivi_lot`, réutilisé tel quel (même format que la page de suivi) | Les alertes à expliquer, avec les faits que Django a déjà calculés. |
| `contexte_elevage.bassin` | référence, catégorie, capacité (en poissons), effectif vivant du bassin (registre), taux d'occupation, espèces présentes, autres lots (`code`, `espece`) | La densité et la cohabitation des espèces expliquent le stress, l'oxygène et la mortalité. |
| `contexte_elevage.eau` | mesures de la fenêtre : nombre, min / moyenne / max d'oxygène et de température de l'eau, oxygène minimal à l'aube (avec sa date et son heure, et le nombre de mesures de l'aube), dernière mesure de pH, d'ammoniac total, de NH3 estimé, de nitrite et de nitrate | Ce sont les causes les plus fréquentes d'une alerte. On transmet des agrégats, pas la liste des prélèvements. |
| `contexte_elevage.alimentation` | distributions valides du bassin : types de provende, total en kg, nombre de distributions, jours nourris, moyenne en kg par jour nourri | Une suralimentation ou un changement d'aliment explique l'oxygène, l'azote et la croissance. |
| `contexte_elevage.mortalite_pertes` | totaux : mouvements `MORTALITE` et `PERTE` non annulés du registre (mêmes chiffres que l'alerte de mortalité) ; répartition par libellé de `CauseMortalite` et de `CategoriePerte` (événements valides liés) ; `sans_cause` / `sans_categorie` | L'IA relie les morts à leurs causes déclarées sans voir les saisies. |
| `contexte_elevage.tendance_croissance` | 3 derniers points de la série du suivi : date, jour de cycle, poids moyen, GMQ de la période | La croissance ralentit ou non. |

- **Fenêtre.** Les 7 jours qui finissent à la date de référence (`FENETRE_CONTEXTE_JOURS = 7`, même durée que la persistance des alertes de mortalité). Elle est coupée à la mise en place du lot. Pour un lot clôturé, elle s'arrête à la date de clôture.
- **Période.** Chaque agrégat porte sa période (`date_debut`, `date_fin`).
- **Donnée absente : `null`, jamais 0.** Exemples : aucune mesure, aucune distribution, aucune mortalité saisie. Les compteurs (`nombre_mesures`, `nombre`, `jours_nourris`, `jours_avec_saisie`, `nombre_pesees_valides`) disent à l'IA si l'agrégat est fiable. Un jour sans saisie n'est jamais « zéro mort ».
- **Hapas.** Un bassin de grossissement n'en a pas : tout est agrégé au niveau du bassin.

## Exclu, et pourquoi

| Exclu | Pourquoi |
|---|---|
| Identités : `utilisateur`, `id_user`, `saisi_par`, `annulee_par`, `validee_par`, `evacue_par`, noms d'utilisateurs | Données personnelles, inutiles pour expliquer une alerte. |
| Textes libres : `observation`, `justification`, `justification_ecart`, `remarques`, `motif`, `motif_annulation` | On ne sait pas ce qu'ils contiennent : noms, informations personnelles ou commerciales. Ils ne sont pas agrégeables. |
| Lignes individuelles : prélèvements, distributions, mouvements, événements, la série complète et `pesee_id` | Données brutes : le manuel n'autorise que des agrégats. |
| Références de provende (`Provende.reference`) | Le type suffit (`CROISSANCE`, `FINITION`…). |
| Horodatages de saisie (`created_at`, `updated_at`, `saisi_le`, `annulee_le`) | Ils décrivent l'activité des personnes, pas l'élevage. |
| Distributions annulées, mortalités et pertes annulées | Elles ne se sont pas produites. |
| Ration en % de la biomasse | Non calculée (décision du 2026-11-26) : la biomasse viendrait d'une pesée vieille de 15 à 30 jours, et la provende d'un bassin mixte n'est pas attribuable à un lot. `alimentation.bassin_mixte` le signale. |

Le test `test_contexte_ia.test_aucune_donnee_brute` parcourt toute la réponse :
- il refuse toutes ces clés ;
- il vérifie qu'aucun texte libre saisi, aucun nom d'utilisateur et aucune référence de provende n'apparaît.

## Côté service IA (tâche 2.4, autre dépôt)

`app/schemas/` reflétera ce contrat et `app/mock_data.py` s'alignera sur l'exemple. Toute modification de ce contrat se reporte dans ces deux fichiers.
