# Données de démonstration de la soutenance

Outil autonome (aucun fichier de `apps/` ni de `config/` n'est modifié) qui produit un
jeu de données **réaliste mais simulé** pour une pisciculture de la côte d'Anosy
(Taolagnaro), le range dans le modèle d'import Excel, puis l'importe dans une base
propre `fishfarm_demo`, prête pour la vidéo du 30/11/2026.

Conception : `docs/superpowers/specs/2026-11-30-donnees-demo-soutenance-design.md`.
Plan : `docs/superpowers/plans/2026-11-30-donnees-demo-soutenance.md`.

## Ce qu'il y a dedans

| Fichier | Rôle |
|---|---|
| `scenario_config.py` | Dates clés, bassins, hapas, lots A, B, C, D, H1, H2. **Décaler le tournage = modifier ce fichier.** |
| `climat.py` | Climat réel de Taolagnaro (Open-Meteo), nettoyé, en cache dans `referentiels/`. |
| `referentiels/references.json` | Rationnement, croissance, mortalités, traitement hormonal, avec leurs sources et leur statut (« publié » / « hypothèse »). |
| `simulation/` | Eau (2 mesures par jour), croissance (modèle TGC), ration, mortalités, assemblage des 15 feuilles. |
| `controle.py` | Contrôle de cohérence (règles R01 à R10), avant l'export et avant l'import. |
| `exporter.py`, `generer.py` | Copie du modèle remplie + `sortie/rapport_generation.md`. |
| `importer.py` | Import par rejeu chronologique, via l'API, avec horloge simulée. |
| `verifier.py` | Vérification « prêt à filmer », répétition générale annulée, `sortie/fiche_tournage.md`. |

## Pas à pas

Les commandes se lancent depuis `fish_farm-backend`. Les conteneurs viennent du
`docker-compose.yml` du dossier parent : on utilise donc `docker exec`. Sous Git Bash,
préfixer par `MSYS_NO_PATHCONV=1`.

0. **Prérequis** (une fois, à refaire si le conteneur est reconstruit) :
   `docker exec fish_farm_backend pip install openpyxl==3.1.5`
1. **Générer le fichier** (pourquoi : simuler puis contrôler avant d'écrire) :
   `docker exec -w /app fish_farm_backend python -m outils.donnees_demo.generer`
   Attendu : `Contrôle : 0 écart(s)`, puis `Contrôle du fichier relu : 0 écart(s)`.
2. **Créer la base propre** (à côté de `fish_farm`, sans y toucher) :
   `docker exec fish_farm_db psql -U fish_farm -d postgres -c "CREATE DATABASE fishfarm_demo;"`
   puis `docker exec -e DB_NAME=fishfarm_demo -w /app fish_farm_backend python manage.py migrate`
3. **Répétition générale de l'import** (tout est joué puis annulé, la base reste vide) :
   `docker exec -e DB_NAME=fishfarm_demo -e DEMO_MOT_DE_PASSE=… -w /app fish_farm_backend python outils/donnees_demo/importer.py --essai outils/donnees_demo/sortie/donnees_demo_soutenance.xlsx`
   Attendu : `ESSAI réussi : 3315 saisies acceptées puis annulées`. En cas de refus : la
   feuille, la ligne et la réponse de l'API sont affichées.
4. **Import réel** : même commande sans `--essai`. Attendu : `Import terminé : 3315 saisies.`
   Les comptes `admin_fish-farm`, `directeur_fish-farm`, `gestionnaire_fish-farm`, `employe_fish-farm` sont
   créés avec le mot de passe `DEMO_MOT_DE_PASSE`.
5. **Compte du service IA** :
   `docker exec -e DB_NAME=fishfarm_demo -w /app fish_farm_backend python manage.py creer_compte_service_ia`
   Le mot de passe affiché va dans le `.env` de `fish-farm-ai`.
6. **Vérifier et produire la fiche de tournage** (le 30/11 seulement) :
   `docker exec -e DB_NAME=fishfarm_demo -w /app fish_farm_backend python outils/donnees_demo/verifier.py`
   Attendu : uniquement des lignes `OK`, puis `Fiche de tournage : …/sortie/fiche_tournage.md`.
7. **Sauvegarder l'état « prêt à filmer »** (hors du dépôt, jamais commité) :
   `docker exec fish_farm_db pg_dump -U fish_farm -Fc fishfarm_demo > ../fishfarm_demo_pret.dump`
8. **Filmer** : mettre `DB_NAME=fishfarm_demo` dans `.env`, puis, **depuis le dossier
   `project/`**, `docker compose up -d backend`. Un `docker restart` ne suffit pas : il
   garde les variables lues à la création du conteneur. Mettre le mot de passe du compte
   de service dans `fish-farm-ai/.env`, puis `docker compose up -d ai-service` et vérifier
   http://localhost:8001/health. Suivre ensuite `sortie/fiche_tournage.md`.
9. **Refaire une prise** (≈ 10 s), depuis `fish_farm-backend`, en PowerShell (qui ne connaît
   pas `<`) comme en Git Bash : copier la sauvegarde dans le conteneur, puis la restaurer.
   `docker cp ../fishfarm_demo_pret.dump fish_farm_db:/tmp/fishfarm_demo_pret.dump`
   `docker exec fish_farm_db pg_restore -U fish_farm -d fishfarm_demo --clean --if-exists /tmp/fishfarm_demo_pret.dump`
   puis `docker restart fish_farm_backend`. Aucun message affiché = restauration réussie.
10. **Revenir à la base de travail** : remettre `DB_NAME=fish_farm` dans `.env`, puis
    `docker compose up -d backend` depuis `project/`.

Tout réimporter : `DROP DATABASE fishfarm_demo;` puis reprendre à l'étape 2.

## Tests

- Modules purs : `docker exec -w /app fish_farm_backend python -m unittest discover -s outils/donnees_demo/tests -t .`
- Import et vérification (base de test temporaire) :
  `docker exec -w /app fish_farm_backend python manage.py test outils.donnees_demo.tests_django`

## Limites à connaître

- Les données sont **simulées**. Seul le climat est réel. Les paramètres d'élevage
  viennent de publications citées, la plupart au statut « hypothèse » tant qu'ils n'ont
  pas été vérifiés sur la source (voir `sortie/rapport_generation.md`).
- La vérification et la fiche ne valent que pour le **30/11/2026**. Un autre jour,
  décaler les dates dans `scenario_config.py`, puis régénérer et réimporter.
- Le modèle d'import a été adapté (spec § 7) : feuilles `Sorties_Vente` et
  `Parametres_Environnementaux`, provende en périodes, une ligne par hapa en traitement,
  `pourcentage_echantillon` et `date_evacuation`.
