# Architecture de production

Ce document décrit l'architecture de référence et ce qui change selon l'hébergeur. Aucun
composant n'est propriétaire d'un fournisseur : la même image backend et la même base
PostgreSQL fonctionnent sur Render, sur un PostgreSQL managé (Supabase) avec l'API sur
Render, ou sur un serveur Linux.

## Vue d'ensemble

```
                 HTTPS                        HTTPS (JSON)
 Commerçant ────────────► Frontend statique ──────────────► Backend FastAPI
 (navigateur)             (Cloudflare Pages,                (Docker, uvicorn)
                           Render static, S3+CDN)                  │
                                                                   │ SQLAlchemy (psycopg 3)
 WhatsApp ──── webhook signé ──► /webhooks/whatsapp                ▼
   Meta                            (même backend)          PostgreSQL 16
                                                                   ▲
                                                Alembic ──────────┘ (migrations)
```

Composants :

| Composant | Rôle | Dépendance |
| --- | --- | --- |
| Frontend React/Vite | Interface commerçant, landing, espace Admin | Uniquement l'API HTTP |
| Backend FastAPI | Règles métier, calculs financiers, authentification, webhook WhatsApp | PostgreSQL, secrets |
| PostgreSQL 16 | Persistance unique des données métier | Disque persistant |
| SQLAlchemy 2 + psycopg 3 | Accès aux données, pool de connexions | `DATABASE_URL` |
| Alembic | Évolution du schéma, ordre imposé | `DATABASE_URL` |
| WhatsApp Cloud API | Canal de saisie et d'alertes | Compte Meta, webhook public |
| SMTP | Vérification d'e-mail, réinitialisation | Fournisseur e-mail |
| Fournisseur IA (optionnel) | Texte explicatif uniquement | Clé API |

**Frontière de confiance.** Le navigateur ne détient qu'un jeton de session et l'URL de
l'API. Tous les secrets (base, Meta, SMTP, IA) restent côté serveur. Aucun montant, solde
ou statut n'est calculé par le frontend : le backend reste seul responsable des règles
métier et des calculs financiers, y compris quand un fournisseur IA est activé.

**Base privée.** PostgreSQL n'est jamais exposé sur Internet : réseau interne de
l'hébergeur, VPC, tunnel SSH ou liste d'adresses autorisées. Le port public 5432 est une
erreur de configuration, pas une option.

## Flux réseau

| Flux | Source → destination | Exposition |
| --- | --- | --- |
| Application | Navigateur → frontend statique | public (HTTPS) |
| API | Navigateur → backend | public (HTTPS, CORS explicite) |
| Webhook | Meta → `POST /webhooks/whatsapp` | public (signature vérifiée) |
| Base | Backend → PostgreSQL | privé |
| Migrations | Release/CI → PostgreSQL | privé (réseau interne ou tunnel) |
| E-mail | Backend → SMTP | sortant |
| IA | Backend → fournisseur | sortant |

Health checks : `GET /health` (vivacité, sans base) et `GET /health/ready` (vérifie la
base ; renvoie 200 même si WhatsApp ou l'IA ne sont pas configurés).

## Ce qui reste identique quel que soit l'hébergeur

- la même image Docker (`backend/Dockerfile`) et le même `DATABASE_URL` ;
- les mêmes migrations Alembic, appliquées dans le même ordre ;
- la même validation stricte au démarrage (`APP_ENV=production`) ;
- le même frontend statique, construit avec `VITE_API_URL` / `VITE_API_BASE_URL` ;
- les mêmes procédures de sauvegarde, restauration et rollback.

Les adaptations se limitent à : terminaison TLS, injection des secrets, sauvegardes,
accès réseau à la base et URL publiques.

## Variantes

### A. Render (tout-en-un)

`render.yaml` décrit la base, le backend Docker et le site statique.

- TLS et domaine fournis ; `healthCheckPath: /health/ready` déjà configuré ;
- secrets via `sync: false` ou `generateValue: true` ;
- PostgreSQL sur le réseau interne Render ;
- sauvegardes selon l'offre : vérifier la politique réelle du plan utilisé, puis ajouter
  un export indépendant ([`BACKUP_AND_RESTORE.md`](BACKUP_AND_RESTORE.md)) ;
- le plan gratuit met le service en veille : inadapté à un usage réel.

### B. Supabase PostgreSQL + API sur Render + frontend Cloudflare Pages

- Base : projet Supabase, connexion avec `?sslmode=require`, **pooler** pour les
  connexions applicatives (port 6543) et connexion directe (5432) pour les migrations ;
- API : même image Docker sur Render, `DATABASE_URL` pointant vers le pooler ;
- frontend : build `npm ci && VITE_API_URL=https://api.example.com npm run build`, publié
  sur Cloudflare Pages ; prévoir la réécriture SPA (`/admin/*` → `index.html`) ;
- CORS : `CORS_ORIGINS` = origine Cloudflare ; `FRONTEND_APP_URL` = même origine ;
- sauvegardes : celles de Supabase **plus** un `pg_dump` indépendant.

Avec un pooler en mode transaction, les requêtes préparées et certaines fonctionnalités de
session peuvent être limitées : testez les parcours complets, pas seulement `/health`.

### C. Serveur Linux partenaire (VPS)

- PostgreSQL 16 installé localement, écoute sur `127.0.0.1` uniquement ;
- backend lancé par `docker run` ou `docker compose`, derrière Nginx/Caddy pour TLS ;
- migrations exécutées explicitement avant chaque mise à jour ;
- sauvegardes et surveillance à la charge de l'exploitant ;
- pare-feu : seuls 80/443 ouverts, accès SSH par clé.

## Couplages fournisseur présents dans le dépôt

À connaître avant de changer d'hébergeur :

| Élément | Fichier | Effet |
| --- | --- | --- |
| Blueprint Render | `render.yaml` | Ignoré hors Render ; à remplacer par votre automatisation. |
| Origine Render autorisée en CORS | `backend/app/main.py` `_cors_allowed_origins()` | **Faux dans le code actuel** : CORS est strictement `CORS_ORIGINS`, aucune origine Render ajoutée automatiquement. `PRODUCTION_WEB_ORIGINS` n'existe pas. |
| Repli d'API sur Render | `src/lib/apiClient.js` | Si la page est servie depuis `*.onrender.com` **sans** `VITE_API_URL` / `VITE_API_BASE_URL`, l'API appelée est `https://bizsense-backend.onrender.com`. Ailleurs, le repli est `http://127.0.0.1:8000` : définissez toujours `VITE_API_URL` / `VITE_API_BASE_URL` au build. |

Aucun de ces points ne bloque un autre hébergeur, mais aucun ne doit être oublié lors d'une
migration : un frontend déployé sans `VITE_API_URL` / `VITE_API_BASE_URL` appellerait la mauvaise API.

## Découpage des responsabilités

- **Backend** : authentification, autorisations (RBAC Admin), calculs de soldes, ventes,
  créances, clôtures, rapports, audit, idempotence, validation des entrées.
- **PostgreSQL** : intégrité référentielle, contraintes d'unicité, historique.
- **Frontend** : présentation, saisie, appels API ; aucun calcul financier de référence.
- **Fournisseur IA** : production de texte ; jamais de montant validé sans calcul backend.
- **Meta** : transport des messages ; le contenu métier est interprété et validé côté backend.

## Documentation liée

- Variables : [`ENVIRONMENT_VARIABLES.md`](ENVIRONMENT_VARIABLES.md)
- Base et migrations : [`POSTGRESQL.md`](POSTGRESQL.md)
- Déploiement, rollback, checklist : [`DEPLOYMENT.md`](DEPLOYMENT.md)
- Sauvegardes : [`BACKUP_AND_RESTORE.md`](BACKUP_AND_RESTORE.md)
- WhatsApp et mise en production du canal : [`GO_LIVE.md`](GO_LIVE.md)
