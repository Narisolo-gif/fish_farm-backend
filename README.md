# Fish Farm Backend

API backend de gestion d'une pisciculture de carpes et de tilapias. Elle couvre le cycle de production, de la reproduction au grossissement, et centralise les règles métier, les droits d'accès et le suivi des effectifs.

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Technologies](#technologies)
- [Démarrer en local](#démarrer-en-local)
- [Commandes utiles](#commandes-utiles)
- [API et authentification](#api-et-authentification)
- [Organisation du projet](#organisation-du-projet)
- [Règles importantes](#règles-importantes)
- [Documentation complémentaire](#documentation-complémentaire)
- [Sécurité](#sécurité)

## Fonctionnalités

Le backend accompagne les principales étapes de l'exploitation :

1. Reproduction, ponte et écloserie.
2. Création des lots et suivi du traitement en bassins et hapas.
3. Mises en stock, sorties vers la vente ou le grossissement.
4. Suivi du grossissement : pesées, provende, paramètres environnementaux et alertes.
5. Clôture et évacuation des lots.

Les informations sont exposées par une API REST. Les indicateurs et alertes métier sont calculés par Django ; le service IA associé est facultatif et sert uniquement à expliquer certaines alertes.

## Technologies

- Python 3.12
- Django 5.2 et Django REST Framework
- PostgreSQL 16
- JWT avec SimpleJWT
- Docker Compose

## Démarrer en local

### Prérequis

- Docker Desktop avec Docker Compose
- Git

### 1. Préparer la configuration

Depuis la racine du dépôt, créez le fichier local `.env` à partir du modèle :

```powershell
Copy-Item .env.example .env
```

Ouvrez ensuite `.env` et remplacez au minimum `DJANGO_SECRET_KEY` et `DEMO_MOT_DE_PASSE` par des valeurs locales. Le fichier `.env` ne doit pas être partagé ni commité.

Les paramètres de base de données du `.env.example` correspondent aux valeurs du service PostgreSQL dans `docker-compose.yml`. Si vous changez ces identifiants, mettez à jour les deux configurations.

### 2. Construire et démarrer les services

```powershell
docker compose up -d --build
```

Cette commande démarre l'API et PostgreSQL. L'API est accessible à l'adresse `http://localhost:8000`.

### 3. Initialiser la base

```powershell
docker compose exec backend python manage.py migrate
```

Pour créer un compte administrateur Django destiné à l'administration locale :

```powershell
docker compose exec backend python manage.py createsuperuser
```

L'interface d'administration est accessible à `http://localhost:8000/admin/`.

### 4. Vérifier l'installation

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py test apps
```

La première commande vérifie la configuration Django. La seconde lance les tests des applications.

## Commandes utiles

À lancer depuis le dossier contenant `docker-compose.yml` :

| Besoin | Commande |
| --- | --- |
| Voir l'état des services | `docker compose ps` |
| Consulter les logs de l'API | `docker compose logs -f backend` |
| Arrêter les services | `docker compose down` |
| Appliquer les migrations | `docker compose exec backend python manage.py migrate` |
| Vérifier les migrations en attente | `docker compose exec backend python manage.py makemigrations --check` |
| Ouvrir un shell Django | `docker compose exec backend python manage.py shell` |
| Reconstruire après un changement de dépendances ou du Dockerfile | `docker compose up -d --build` |

> `docker compose down -v` supprime aussi le volume PostgreSQL et donc les données locales. À n'utiliser que si vous souhaitez réellement réinitialiser la base.

## API et authentification

Les ressources métier sont organisées sous `/api/v1/`, avec un préfixe par domaine. Les principales familles sont :

| Préfixe | Domaine |
| --- | --- |
| `/api/v1/bassins/` | Bassins et hapas |
| `/api/v1/environnement/` | Mesures environnementales |
| `/api/v1/reproduction/` | Reproductions et pontes |
| `/api/v1/ecloserie/` | Éclosions |
| `/api/v1/lots/` | Lots et effectifs |
| `/api/v1/traitement/` | Traitements |
| `/api/v1/stocks/` | Mises en stock |
| `/api/v1/effectifs/` | Mouvements, mortalités, pertes et sorties |
| `/api/v1/provende/` | Provendes et consommations |
| `/api/v1/grossissement/` | Lots en grossissement, pesées et suivi |
| `/api/v1/monitoring/` | Seuils d'alerte |

Authentification JWT :

- Connexion : `POST /api/auth/login/`
- Renouvellement : `POST /api/auth/refresh/`
- Transmettre le jeton d'accès dans l'en-tête `Authorization: Bearer <jeton>`.

Les jetons d'accès expirent après 30 minutes et les jetons de renouvellement après 7 jours ; le renouvellement fait tourner le jeton et invalide l'ancien.

Les permissions sont déterminées par une matrice centralisée et le rôle de l'utilisateur. Par défaut, les accès sont refusés si aucune permission explicite ne les autorise. Voir le [guide d'intégration frontend](context/GUIDE_INTEGRATION_FRONTEND.md) pour les détails.

## Organisation du projet

```text
apps/       Applications métier Django
common/     Composants communs aux applications
config/     Paramètres et routes du projet Django
context/    Règles métier et documentation de conception
docs/       Contrats JSON, modèles et documents de référence
outils/     Outils et données de démonstration
tests/      Tests et collections Postman
```

Chaque application métier regroupe généralement ses modèles, serializers, routes et viewsets. Les opérations métier complexes sont placées dans des services afin de préserver les validations et les transactions.

## Règles importantes

- **Django est la source de vérité** pour les données, les indicateurs et les alertes.
- **Les effectifs sont calculés depuis un registre de mouvements** : ils ne sont pas modifiés directement. Une correction passe par l'annulation tracée du mouvement concerné.
- **Les données métier sont conservées** : on annule une opération avec son statut et son motif plutôt que de supprimer son historique.
- **Un hapa n'accueille qu'un lot à la fois.** Les opérations qui déplacent des poissons doivent tenir compte de cette règle.
- **Le service IA est optionnel** : le backend reste utilisable sans lui. Il reçoit seulement les informations prévues par les contrats d'intégration.
- Les dates métier suivent le fuseau `Indian/Antananarivo` ; les dates-heures sont stockées en UTC.

Pour une règle complète ou un cas particulier, se référer à la documentation métier plutôt qu'à ce résumé.

## Documentation complémentaire

- [Index de la documentation](context/README.md)
- [Règles de gestion métier](context/REGLES_DE_GESTION_FISH_FARM.md)
- [Guide d'intégration frontend](context/GUIDE_INTEGRATION_FRONTEND.md)
- [Contrats JSON de l'API](docs/contrats/)
- [Tests fonctionnels Postman](tests/postman/README_TEST.md)
- [Données de démonstration](outils/donnees_demo/README.md)

## Sécurité

Le fichier `.env` contient des paramètres locaux et des secrets : ne le versionnez pas. Remplacez les valeurs d'exemple avant tout usage partagé.

La configuration Docker Compose utilise le serveur de développement Django (`runserver`) et est destinée au développement local. Elle ne constitue pas une configuration de production. Avant un déploiement, configurez notamment `DEBUG=False`, une clé secrète protégée, les hôtes autorisés, CORS et une configuration de serveur adaptée.
