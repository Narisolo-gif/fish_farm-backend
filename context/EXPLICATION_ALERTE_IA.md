# Explication d'une alerte par le service IA (`expliquer-alerte`)

État au 2026-11-26 (tâche 3.4 de la feuille de route, `fish-farm-ai/CLAUDE.md` § 10).

## Enchaînement (manuel de stage)

1. L'utilisateur demande l'explication d'une alerte depuis la page de suivi :
   `POST /api/v1/grossissement/lots-grossissement/{id}/expliquer-alerte/`, corps `{"code_alerte": "AMMONIAC_ELEVE"}`.
2. **Django vérifie les droits.** C'est l'action `expliquer_alerte` de la `MATRICE`, ouverte à `TOUS`, c'est-à-dire aux personnes qui voient le suivi. Le rôle `Service IA` en est exclu : 403.
3. Django vérifie ensuite que le lot existe et est visible (`get_object`, 404 sinon), puis que le code est bien formé (A-Z, 0-9, `_` ; 400 sinon). Si l'une de ces vérifications échoue, le service IA n'est pas appelé.
4. Django appelle `POST {AI_SERVICE_URL}/api/v1/ai/analyze` :
   - en-tête `X-Service-Token` : le secret partagé ;
   - corps : **seulement** `{"lot_id", "code_alerte"}`, sans identité d'utilisateur ni autre donnée.
5. Le service IA lit lui-même le contexte agrégé (`contexte-ia`, avec son compte Service IA), appelle le LLM et valide la réponse.
6. Django vérifie la réponse (même lot, même code, trois textes non vides) et renvoie au frontend :
   `{"id_lot_grossissement", "code_alerte", "analyse": {"constat", "explication", "action_proposee"}}`.

Code :
- `apps/grossissement/service_ia.py` : le client, seul endroit qui connaît l'URL, le secret et les codes de réponse ;
- action `expliquer_alerte` de `LotGrossissementViewSet`.

Exemple réel, contrôlé par les tests : `docs/contrats/expliquer_alerte.exemple.json`.

## Erreurs renvoyées au frontend (format habituel `{"detail": "…"}`)

| Situation | Réponse Django |
|---|---|
| Non connecté | 401 |
| Rôle sans droit (`Service IA`) ou compte inactif | 403 |
| Lot inexistant | 404, sans appel au service IA |
| Code d'alerte mal formé | 400 `{"code_alerte": [...]}`, sans appel |
| Service IA : `ALERTE_INTROUVABLE` ou `LOT_INTROUVABLE` | 404 « Cette alerte n'existe plus pour ce lot : elle a peut-être disparu depuis l'affichage. Rechargez le suivi du lot. » |
| Service IA : 401 (secret refusé) | 503, et dans le journal : « secret partagé mal configuré » |
| Service IA : 503, 422, autre erreur, délai dépassé, injoignable, réponse illisible | 503 « L'analyse IA n'est pas disponible pour le moment. Réessayez plus tard. » |
| `AI_SERVICE_URL` ou `AI_SERVICE_TOKEN` absent | 503, sans appel |
| Plus de 10 demandes par minute pour un même utilisateur | 429 « Trop de demandes d'explication. Réessayez dans N secondes. » |

Les détails techniques du service IA (codes, messages, nom du LLM) ne sont jamais renvoyés au frontend. Ils restent dans le journal de Django, **sans jamais le secret**.

## Configuration (environnement, rien en dur)

| Variable | Où | Rôle |
|---|---|---|
| `AI_SERVICE_URL` | docker-compose commun : `http://ai-service:8001` | adresse du service IA dans le réseau Docker |
| `AI_SERVICE_TOKEN` | `.env` du backend, jamais versionné | même valeur que dans `fish-farm-ai/.env` ; jamais affiché ni journalisé |
| `AI_SERVICE_TIMEOUT_S` | facultatif, 45 par défaut | plus long que le travail du service IA (environ 10 s pour lire Django et 30 s pour le LLM) |

Le débit (`DEFAULT_THROTTLE_RATES["expliquer_alerte"] = "10/minute"`) est limité parce que chaque explication coûte un appel au LLM. Le compteur est gardé dans le cache Django : en mémoire, par processus.

## Pourquoi la plateforme reste utilisable sans l'IA

L'IA est une **aide à la décision**. Les alertes, les seuils et les indicateurs sont calculés par Django, la source de vérité, et s'affichent sans elle.
- Le backend ne dépend pas du service IA au démarrage : pas de `depends_on` dans le docker-compose.
- Seule cette route l'appelle, à la demande. Si l'IA est absente, lente ou mal configurée, la route répond 503 avec un message simple. Le suivi, les saisies et toutes les autres routes continuent de fonctionner ; un test le vérifie.
- Le délai d'attente est borné (45 s) : une requête ne reste jamais bloquée indéfiniment.
