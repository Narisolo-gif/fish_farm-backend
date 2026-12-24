# Documentation de contexte (backend Fish Farm)

État au 2026-11-17, aligné sur le code de la branche `fix/refont-sortie-grossissement`.

| Document | Pour qui | Contenu |
|---|---|---|
| `REGLES_DE_GESTION_FISH_FARM.md` | toute l'équipe, assistant de code | Règles métier de référence, module par module (registre, hapas, traitement, stock, mortalités, provende, sortie, grossissement), décisions et points ouverts. |
| `CONTEXTE_INDICATEURS_GROSSISSEMENT.md` | backend, frontend | Grossissement : modèle de données, sortie et création du lot, pesées, formules des indicateurs, répartition de la provende. |
| `CONTEXTE_CLOTURE_LOT.md` | backend, frontend | Clôture d'un lot de grossissement, évacuation, registre et provende figés, historique, contrats JSON. |
| `CONTEXTE_PHASE4_PAGE_SUIVI.md` | frontend | Page de suivi de cycle : contrat JSON, correspondance page ↔ contrat, normes d'affichage. |
| `EXPLICATION_ALERTE_IA.md` | backend, frontend | Route `expliquer-alerte` : Django appelle le service IA, traduction des erreurs, configuration, plateforme utilisable sans l'IA. |
| `CONTEXTE_IA_DONNEES.md` | backend, service IA | Route `contexte-ia` : agrégats transmis au service IA, champs exclus et pourquoi. |
| `BENCHMARK_SEUILS_AZOTE.md` | backend, exploitant, service IA | Seuils d'ammoniac, de nitrite et de nitrate : règle demandée, valeurs des sources, valeurs retenues. |
| `GUIDE_INTEGRATION_FRONTEND.md` | frontend | Authentification, conventions de l'API, matrice des droits, parcours écran par écran, points d'attention. |
| `../docs/contrats/*.exemple.json` | frontend, service IA | Réponses réelles de l'API (suivi, liste des lots, contexte IA, explication d'alerte), contrôlées par les tests : données factices. |
| `../tests/postman/README_TEST.md` | backend, recette | Collections Postman et commandes newman. |
| `CONCEPTION_POSTMAN_FLUX_COMPLET.md` | backend, recette | Conception de la collection « flux complet » (scénario, rôles, base de démonstration). |
| `../outils/donnees_demo/README.md` | soutenance, recette | Données de démonstration simulées (Anosy) : génération au format du modèle d'import, import par rejeu dans `fishfarm_demo`, fiche de tournage. |
| `archives/` | historique | Prompts exécutés et anciens plans, **obsolètes** : ne pas s'en servir comme référence. |

Ordre de priorité en cas d'écart : le code et ses tests, puis `REGLES_DE_GESTION_FISH_FARM.md`, puis les autres contextes. Signaler tout écart plutôt que de le corriger en silence.
