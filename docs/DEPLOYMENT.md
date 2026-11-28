# Déploiement, exploitation et rollback

## Image Docker

`backend/Dockerfile` construit une image unique pour tous les hébergeurs :

- base `python:3.11-slim`, dépendances de `requirements.txt` installées sans cache ;
- `WORKDIR /app`, code copié dans l'image ;
- `EXPOSE 8000`, écoute sur `${PORT:-8000}` avec `--proxy-headers` (respect de
  `X-Forwarded-*` derrière un proxy TLS) ;
- aucun secret dans l'image : `backend/.dockerignore` exclut `.env`, les tests, les bases
  SQLite et les caches.

```bash
# Construire et étiqueter par commit
docker build -t bizsense-backend:$(git rev-parse --short HEAD) backend

# Vérifier qu'aucun secret n'a été copié
docker run --rm --entrypoint sh bizsense-backend:<sha> -c 'ls -a /app | grep -E "^\.env$" || echo "aucun .env dans l image"'
```

Les migrations sont dans l'image : l'étape de release peut les exécuter sans le dépôt.

## Développement local (Compose)

`docker-compose.yml` démarre PostgreSQL 16 et le backend.

```bash
docker compose up --build -d          # démarrer
docker compose logs -f backend        # suivre les logs
docker compose ps                     # état et santé
docker compose down                   # arrêter (les données restent dans le volume)
docker compose down -v                # arrêter et supprimer les données locales
```

- PostgreSQL écoute uniquement sur `127.0.0.1:5432` (pas d'exposition réseau) ;
- les identifiants `bizsense/bizsense` sont des valeurs de **développement** ;
- le code est monté depuis `./backend` et uvicorn tourne avec `--reload` ;
- au démarrage, le backend applique automatiquement `alembic upgrade head` ;
- `GET http://127.0.0.1:8000/health/ready` doit renvoyer `checks.database: true`.

Pour changer de base sans toucher au fichier : `DATABASE_URL=... docker compose up -d backend`.

## Mise en production

### 1. Préparer la configuration

Injectez les variables par le gestionnaire de secrets de la plateforme
([`ENVIRONMENT_VARIABLES.md`](ENVIRONMENT_VARIABLES.md)). Minimum viable :

```
APP_ENV=production
DEBUG=false
DATABASE_URL=postgresql+psycopg://bizsense:...@db-interne:5432/bizsense
AUTH_SECRET_KEY=<32+ caractères aléatoires>
CORS_ORIGINS=https://app.example.com
FRONTEND_APP_URL=https://app.example.com
PRIVACY_CONTACT_EMAIL=contact@example.com
```

En `APP_ENV=production`, le service refuse de démarrer si la configuration est incomplète.
C'est volontaire : un service qui démarre est un service configuré.

### 2. Appliquer les migrations, puis démarrer

```bash
# Étape de release, réseau privé, secrets montés en fichier
docker run --rm --env-file /run/secrets/bizsense.env \
  bizsense-backend:<sha> alembic upgrade head

# Vérifier la tête
docker run --rm --env-file /run/secrets/bizsense.env \
  bizsense-backend:<sha> alembic current

# Démarrer le service
docker run -d --name bizsense-backend --restart unless-stopped \
  -p 127.0.0.1:8000:8000 --env-file /run/secrets/bizsense.env \
  bizsense-backend:<sha>
```

Ne publiez le port que sur la boucle locale et placez un proxy TLS (Nginx, Caddy, ALB)
devant le service.

### 3. Frontend

```bash
# Cloudflare Pages : VITE_API_BASE_URL reste vide (proxy same-origin /api/*).
npm ci && npm run build
```

Publiez `dist/`. En production, `VITE_API_BASE_URL` est **vide** et les appels passent par
la Function Cloudflare Pages `functions/api/[[path]].js`, qui relaie vers `API_ORIGIN`.
Aucune URL de backend n'est figée dans le bundle. Un build local sans variable continue
d'appeler `http://127.0.0.1:8000`.

La base du back-office est configurable au build : `VITE_ADMIN_BASE_PATH`
(défaut `/espace-pilotage`). Une réécriture SPA doit servir `index.html` pour toute route
inconnue, sinon un rafraîchissement direct renvoie 404 (voir
[`CLOUDFLARE_PAGES.md`](CLOUDFLARE_PAGES.md) et [`SPA_FALLBACK_ADMIN.md`](SPA_FALLBACK_ADMIN.md)).

### 3 bis. Render (backend)

`render.yaml` déclare un seul service : `bizsense-backend`.

- `plan: starter` : instance persistante, sans mise en veille (le plan `free` s'endort
  après 15 min et fait attendre 30 à 60 s à la première requête) ;
- `region: frankfurt`, alignée sur la région Neon `eu-central-1` ;
- `healthCheckPath: /health/ready` ;
- `preDeployCommand: python -m scripts.migrate` : une seule migration, avant la bascule
  du trafic, avec `DB_AUTO_MIGRATE=false` pour ne pas migrer à chaque démarrage ;
- `CORS_ORIGINS` et `FRONTEND_APP_URL` pointent sur `https://bizsense-ai.pages.dev`,
  l'origine réelle du frontend.

Le site statique Render `bizsense-web` a été retiré : le frontend est servi exclusivement
par Cloudflare Pages.

### 4. Premier administrateur

Aucun compte Admin n'existe dans une base neuve. Créez-le côté serveur, de façon
interactive (le mot de passe n'apparaît ni en argument ni dans l'historique) :

```bash
docker run --rm -it --env-file /run/secrets/bizsense.env \
  bizsense-backend:<sha> python -m scripts.create_super_admin
```

La commande refuse un second `SUPER_ADMIN` actif et exige un mot de passe de 12 caractères
minimum. Connectez-vous ensuite sur `/espace-pilotage/login` (base configurable par
`VITE_ADMIN_BASE_PATH`).

Ce chemin n'est **pas** un mécanisme de sécurité : la protection réelle est portée par le
backend (`get_current_admin_user` + permissions), qui refuse tout jeton marchand.

## Exploitation

### Vérifier

```bash
curl -fsS https://api.example.com/health          # {"status":"ok",...}
curl -fsS https://api.example.com/health/ready | jq .checks
```

`/health/ready` ne renvoie 200 que si la base est **joignable** et **à la révision
Alembic du code** (`checks.database` et `checks.schema`). Un schéma en retard, en avance
ou indéterminable donne `503` avec `status: degraded` ; les logs serveur nomment les
révisions courante et attendue, la réponse publique ne les expose pas. Les canaux
externes (WhatsApp, IA, e-mail) sont signalés séparément dans `checks` / `missing`, sans
exposer de secret.

Une sonde en échec ne migre jamais : la correction reste `python -m scripts.migrate`,
exécutée par un humain ou par `preDeployCommand`.

#### Compatibilité de schéma et rollback

Le contrôle distingue quatre écarts :

| État de la base | Statut interne | Readiness |
|---|---|---|
| révision = tête du code | `ok` | 200 |
| révision connue mais antérieure | `behind` | 503 |
| identifiant `NNNN_…` postérieur à la tête | `ahead` | 503 |
| identifiant inconnu du code | `unknown_revision` | 503 |
| base injoignable | `unavailable` | 503 |

`ahead` repose sur la convention de nommage `NNNN_slug` du projet : un identifiant
Alembic est une chaîne opaque, rien ne prouve formellement qu'une révision inconnue soit
plus récente. Le statut sert au diagnostic, jamais à autoriser le trafic : **une base plus
récente ne rend pas un ancien backend « prêt »**. Les erreurs de chargement Alembic
(`alembic.ini` absent, plusieurs têtes) donnent `unknown_revision`, jamais un 500.

Conséquence directe sur un **rollback Render** : après une migration, redéployer l'image
précédente place le backend face à une base en avance, donc en `503` permanent. Un
rollback ne se fait pas en recliquant sur l'image précédente :

1. restaurer la sauvegarde prise avant la migration (voir
   [`BACKUP_AND_RESTORE.md`](BACKUP_AND_RESTORE.md)), ou
2. exécuter `alembic downgrade <révision de l'image cible>` dans une fenêtre de
   maintenance, puis redéployer l'image ;
3. vérifier `/health/ready` avant de rouvrir le trafic.

#### Migrations futures : expand / contract

Pour que ce contrôle ne transforme pas chaque release en pari, découper toute migration
destructrice en deux releases :

1. **Expand** — uniquement additif et rétrocompatible : nouvelle table, colonne
   `nullable` avec valeur par défaut, index créé en `CONCURRENTLY`. L'ancien code continue
   de fonctionner ; c'est la seule forme acceptable pour une migration appliquée avant le
déploiement.
2. **Bascule** — le nouveau code écrit dans les deux emplacements (ou lit l'ancien et le
   nouveau), puis les données sont recopiées et vérifiées.
3. **Contract** — suppression de l'ancienne colonne ou table, `NOT NULL`, renommage :
   uniquement dans une release *ultérieure*, quand plus aucun code déployé ne l'utilise.

Ne jamais renommer, supprimer ou rendre `NOT NULL` un objet dans la même release que le
code qui cesse de s'en servir : c'est précisément ce qui rend le rollback impossible.

### Logs

Les logs sortent sur la sortie standard (uvicorn) et sont collectés par l'hébergeur.
`hide_parameters=True` empêche l'écriture des paramètres SQL. Ne journalisez jamais les
en-têtes d'authentification ni les corps de requêtes complets.

### Mise à jour

1. sauvegarde de la base ([`BACKUP_AND_RESTORE.md`](BACKUP_AND_RESTORE.md)) ;
2. construction de l'image étiquetée par le nouveau commit ;
3. `alembic upgrade head` (job de release) ;
4. démarrage de la nouvelle image, vérification de `/health/ready` ;
5. contrôle fonctionnel : connexion marchand, `/api/auth/me`, back-office ;
6. conservation de l'image précédente pour un rollback rapide.

Sur une plateforme qui reconstruit depuis Git (Render), l'ordre est le même : le
déploiement doit précéder la bascule du trafic, et la migration doit être un job explicite
si plusieurs instances tournent.

### Arrêt

```bash
docker stop bizsense-backend        # arrêt propre, la base reste
docker compose down                 # en local
```

Un arrêt ne doit jamais être suivi d'un `down -v`, d'un `DROP DATABASE` ou d'une
restauration « pour repartir propre » sur une base de production.

## Rollback

### Application seule (cas courant, sans changement de schéma)

```bash
docker stop bizsense-backend && docker rename bizsense-backend bizsense-backend-failed
docker run -d --name bizsense-backend --restart unless-stopped \
  -p 127.0.0.1:8000:8000 --env-file /run/secrets/bizsense.env \
  bizsense-backend:<sha-précédent>
curl -fsS https://api.example.com/health/ready
```

Aucune migration à annuler : le schéma reste compatible avec l'image précédente.

### Application et schéma (rollback coordonné)

Si la mise à jour a appliqué une migration incompatible avec l'ancien code — cas de
`0014` avec `values_callable` — l'ordre est **code d'abord, schéma ensuite** :

```bash
# 1. redémarrer l'image précédente (écrit et lit les rôles en majuscules)
# 2. vérifier que les lectures fonctionnent (connexion, /api/auth/me, Admin)
# 3. rétrograder le schéma
docker run --rm --env-file /run/secrets/bizsense.env \
  bizsense-backend:<sha-précédent> alembic downgrade 0013_admin_foundation
```

Ne rétrogradez jamais `0014` seul : le nouveau code lirait ensuite des rôles en majuscules
et échouerait avec `LookupError`. Détail : [`POSTGRESQL.md`](POSTGRESQL.md).

### Restauration de données

Si des données ont été corrompues (migration destructive, erreur d'exploitation), le
rollback applicatif ne suffit pas : restaurez la dernière sauvegarde valide dans une base
neuve, vérifiez, puis basculez `DATABASE_URL`. Les données postérieures à la sauvegarde
sont perdues : c'est le RPO réel.

## Checklist de mise en production

Configuration :

- [ ] `APP_ENV=production`, `DEBUG=false` ;
- [ ] `DATABASE_URL` vers une base PostgreSQL 16 dédiée, **non publique** ;
- [ ] `AUTH_SECRET_KEY` aléatoire ≥ 32 caractères, conservé dans le coffre-fort ;
- [ ] `CORS_ORIGINS` limité aux origines réellement utilisées ;
- [ ] `FRONTEND_APP_URL` et `PRIVACY_CONTACT_EMAIL` renseignés ;
- [ ] `EMAIL_PROVIDER=smtp` avec un expéditeur réel (vérifié SPF/DKIM) ;
- [ ] WhatsApp Cloud complet (`WHATSAPP_PROVIDER=cloud`, jetons, secret, numéro) ;
- [ ] fournisseur IA choisi et clé valide, ou `none` assumé ;
- [ ] `VITE_API_URL` injecté au build frontend.

Base et schéma :

- [ ] `alembic current` = `alembic heads` (`0014_normalize_user_role_values`) ;
- [ ] inventaire des rôles relevé avant migration ;
- [ ] `alembic_version` présent, tables et contraintes créées ;
- [ ] première sauvegarde effectuée **et** restauration testée ;
- [ ] premier `SUPER_ADMIN` créé par le script serveur.

Service :

- [ ] `/health` et `/health/ready` répondent 200 ;
- [ ] TLS actif, redirection HTTP → HTTPS ;
- [ ] `POST /api/auth/register` puis `login` vérifiés avec un compte de test ;
- [ ] `/espace-pilotage/dashboard` répond avec un compte Admin ;
- [ ] webhook Meta vérifié (`GET /webhooks/whatsapp`) et signature validée ;
- [ ] journaux collectés, alerte sur erreurs 5xx et sur absence de sauvegarde ;
- [ ] procédure de rollback relue et testée au moins une fois.

Après la mise en production :

- [ ] surveiller les erreurs 5xx et les connexions base pendant 24 h ;
- [ ] confirmer la première sauvegarde automatique ;
- [ ] consigner la version déployée (commit et image) dans le journal d'exploitation.
