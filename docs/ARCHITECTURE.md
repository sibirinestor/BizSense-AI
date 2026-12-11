# Architecture BizSense AI

État : **décembre 2026**. Ce document décrit l'architecture réellement présente
dans le dépôt. Les documents datés (audits, rapports de mission) restent utiles
comme historique, mais ne remplacent pas celui-ci.

## 1. Vue d'ensemble

BizSense AI est un monorepo :

- **Frontend** : React 18 + Vite 5, routes par hash, pages chargées à la demande.
- **Backend** : FastAPI + SQLAlchemy 2 + Pydantic 2, migrations Alembic.
- **Base de données** : PostgreSQL en staging/production, SQLite en local et
  dans la majorité des tests.
- **Hébergement** : frontend statique (Cloudflare Pages en cible ; le site
  Render `bizsense-web` reste actif en staging), API et workers sur Render,
  PostgreSQL managé (Neon ou Render Postgres selon l'environnement).
- **Canaux conversationnels** : web (classique et vocal), WhatsApp Cloud API
  (Meta) et gateway Baileys optionnelle pour un numéro personnel.

```mermaid
flowchart LR
    U[Commerçant] -->|HTTPS| CF[Frontend statique\nReact + Vite]
    CF -->|/api/*| FN[Pages Function\nproxy + secret]
    FN -->|HTTPS| API[Render\nFastAPI]
    API -->|SQL| DB[(PostgreSQL\nmanagé)]
    API -->|webhook / envoi| META[Meta WhatsApp Cloud]
    API -->|HTTPS| AI[AI Gateway\nRodium / OpenAI]
    API -->|SMTP / Resend| MAIL[E-mail]
    API -->|HTTP interne| GW[Gateway Baileys\noptionnelle]
    GW -->|WhatsApp Web| WA[Numéro personnel]
    WKR[Render worker\nnotifications] --> DB
    SCH[Render scheduler\nintelligence] --> DB
```

Le backend est la **seule autorité** pour l'authentification, l'autorisation,
la validation, les calculs financiers et les écritures. Le navigateur ne calcule
jamais un solde officiel.

## 2. Frontend

### 2.1 Entrée et routage

- Point d'entrée : `src/main.jsx`, qui monte `src/App.jsx`.
- Routage : `src/lib/router.jsx`, basé sur le hash (`#/transactions`).
- Routes principales (`src/App.jsx`) :
  - `/` vue d'ensemble ;
  - `/transactions`, `/catalogue`, `/credits` ;
  - `/rapprochement`, `/analyses`, `/rapports` ;
  - `/whatsapp` (assistant WhatsApp classique) ;
  - `/parametres` ;
  - `/assistant` (mode vocal).
- Back-office : `src/admin/`, monté sur `/espace-pilotage` (base configurable
  par `VITE_ADMIN_BASE_PATH`).

Le mode d'interface (`Classique` / `Vocal`) est décrit dans
[WEB_MODES.md](WEB_MODES.md). Il ne change que l'écran affiché, jamais les
données ni les permissions.

### 2.2 État et appels API

- `src/lib/store.jsx` : état applicatif, mode réel/démo, chargement des données.
- `src/lib/apiClient.js` : client HTTP centralisé. En production, il utilise
  l'origine courante (`/api/*`) ; en local, `http://127.0.0.1:8000` par défaut.
- `src/lib/api.js` : contrats d'appels par domaine (transactions, ventes,
  assistant, administration, etc.).
- `src/lib/adapters.js` : normalisation des réponses backend vers les objets
  d'affichage.
- `src/data/demo.js` : données fictives du mode démonstration. Le mode démo ne
  touche jamais la base réelle.

### 2.3 Découpage des pages

Les pages restent des conteneurs d'état ; les sous-composants d'affichage sont
extraits dans `src/components/`. Exemple récent : le mode vocal
(`src/pages/VoiceAssistant.jsx`) délègue l'affichage à
`src/components/voice/`, les helpers purs à `src/lib/voiceFormat.js` et la
lecture TTS navigateur à `src/lib/useSpeechPlayback.js`.

## 3. Backend

### 3.1 Couches

```text
app/api/routes/       routes HTTP, validation d'entrée, dépendances FastAPI
app/schemas/          contrats Pydantic (entrée/sortie)
app/services/         logique métier, calculs financiers, orchestration
app/models/           modèles SQLAlchemy
app/db/               session, base déclarative, initialisation
app/core/             configuration, sécurité, RBAC, rate limiting, fuseaux
app/messaging/        providers WhatsApp/Meta/Baileys et providers locaux
app/ai/               classification, extraction, réécriture, contexte
app/integrations/     clients externes (STT, e-mail, etc.)
app/tests/            suite pytest
```

Règle : une route ne contient pas de règle financière. Elle valide, délègue au
service, puis rend la réponse. Les services sont testables sans HTTP.

### 3.2 Routes principales

Les routers sont enregistrés dans `backend/app/main.py`. Préfixes utiles :

| Préfixe | Rôle |
|---|---|
| `/api/auth/*` | inscription, connexion, session, OTP, préférences |
| `/api/auth/verification/*` | vérification unifiée e-mail / WhatsApp |
| `/api/transactions` | opérations, corrections, annulations |
| `/api/sales` | ventes et confirmation |
| `/api/financial-accounts` | comptes, soldes, déclarations |
| `/api/receivables` | créances et remboursements |
| `/api/reconciliations` | clôtures et rapprochement |
| `/api/reports/*` | rapports hebdomadaires |
| `/api/assistant/text/turn` | assistant web classique (texte) |
| `/api/assistant/voice/turn` | assistant web vocal (multipart audio) |
| `/api/conversations` | historique des conversations |
| `/api/pending-confirmations` | confirmation/annulation des aperçus |
| `/api/ai/*` | analyses financières IA |
| `/api/admin/*` | back-office |
| `/webhooks/whatsapp` | webhook Meta |
| `/api/internal/whatsapp/*` | tours internes gateway Baileys |
| `/api/whatsapp/*` | statut et liaison WhatsApp |
| `/health`, `/health/ready` | liveness / readiness |

Le contrat détaillé est dans [ENDPOINTS.md](ENDPOINTS.md).

### 3.3 Pipeline conversationnel

Tous les canaux convergent vers `process_inbound_message()`
(`app/services/message_processor.py`) :

```text
message entrant
  → normalisation / langue
  → vente ?        → sale_conversation_service
  → sinon          → extraction déterministe
  → clarification si nécessaire
  → PendingConfirmation en base
  → confirmation explicite (bouton, « 1 », route web)
  → confirmation_service / sale_service
  → apply_operation_to_accounts()  ← primitive unique de mutation
  → Transaction / Sale / CustomerReceivable / Stock / Audit
```

Le LLM peut proposer une extraction ou une reformulation ; il ne calcule jamais
un montant et n'écrit jamais directement. Voir
[BOT_ARCHITECTURE.md](BOT_ARCHITECTURE.md) pour le détail des canaux, des états
et des clés d'idempotence.

## 4. Données et invariants financiers

### 4.1 Tables structurantes

- `users`, `businesses`, `business_memberships` : identité et multi-tenant.
- `financial_accounts` : caisse et Mobile Money, solde stocké.
- `transactions` : opérations confirmées, corrections et reversals.
- `sales`, `sale_lines` : ventes et lignes produit.
- `customer_receivables` : créances et reste dû.
- `pending_confirmations` : aperçus en attente de décision.
- `account_balance_declarations`, `daily_account_closes` : rapprochement.
- `audit_logs` : traçabilité des actions sensibles.
- `conversations`, `messages` : historique conversationnel.
- `notifications`, `notification_deliveries` : relances et livraison.

### 4.2 Invariants à ne pas casser

1. **Confirmation explicite** : aucune opération financière n'est écrite sans
   confirmation humaine (bouton, « 1 », route de confirmation).
2. **Idempotence** : toute écriture sensible porte une clé d'idempotence et une
   contrainte unique en base. Un rejeu ne crée pas de doublon.
3. **Portée commerce** : `business_id` est résolu côté serveur depuis la session
   (ou un identifiant explicitement autorisé). Un client ne peut pas choisir un
   autre commerce.
4. **Primitive unique** : les soldes et créances sont mutés par
   `apply_operation_to_accounts()` (ou les services de remboursement/vente qui
   appliquent les mêmes règles verrouillées).
5. **Traçabilité** : correction = nouvelle ligne `TransactionCorrection` ;
   annulation = transaction inverse, jamais une suppression.
6. **Pas de calcul IA** : les montants officiels viennent du backend
   déterministe, jamais du modèle.
7. **Pas de réécriture d'historique** : les migrations sont additives, les
   opérations passées ne sont pas modifiées silencieusement.

Les formules et décisions ouvertes sont détaillées dans
[FINANCIAL_RULES.md](FINANCIAL_RULES.md) et
[BIZSENSE_FINANCIAL_DECISIONS_PENDING.md](BIZSENSE_FINANCIAL_DECISIONS_PENDING.md).

## 5. Authentification et sécurité

- **Navigateur** : cookie de session `HttpOnly` + jeton CSRF pour les requêtes
  mutantes ; le client envoie aussi `Authorization: Bearer <JWT>` quand un jeton
  local est présent. Le backend accepte les deux modes.
- **Clients non navigateur** : Bearer JWT.
- **Admin** : session séparée, MFA obligatoire en production.
- **Webhook Meta** : signature HMAC vérifiée ; rejet si le secret manque en
  production.
- **Proxy Cloudflare** : en production, la Pages Function ajoute un secret
  partagé (`PROXY_SHARED_SECRET`) ; le backend refuse les appels directs sans ce
  secret.
- **Rate limiting** : connexion, OTP, webhook et routes sensibles.
- **Secrets** : uniquement dans les variables d'environnement de la plateforme,
  jamais dans le dépôt ni dans le bundle frontend.

## 6. Intelligence artificielle

- Tous les appels passent par `app/services/ai_gateway/`.
- Liste blanche fermée `provider:model` (`AI_GATEWAY_ALLOWED_MODELS`). Vide =
  aucun appel LLM autorisé.
- Providers possibles : RodiumAI, OpenAI, Anthropic via Rodium, Groq pour la
  transcription.
- L'IA intervient dans : compréhension de message, extraction de vente,
  transcription audio, analyse financière, planification d'outils en lecture.
- L'IA n'écrit jamais en base et ne produit jamais un montant officiel.

## 7. Déploiement

```text
Cloudflare Pages (cible) ou Render Static (staging)
                  → frontend statique + proxy /api/*
Render            → bizsense-backend-staging (FastAPI, migrations avant trafic)
Render            → bizsense-notification-worker-staging
Render            → bizsense-business-intelligence-scheduler-staging
Render (option)   → gateway Baileys
Neon / Render PG  → PostgreSQL managé
```

- `render.yaml` décrit les trois services principaux et désactive l'auto-deploy.
- Les migrations sont exécutées une seule fois par le service web
  (`preDeployCommand: python -m scripts.migrate`), jamais par les workers.
- `dev` est la branche de staging ; `main` reste la cible de production, avec
  une décision humaine explicite.
- Les détails opérationnels sont dans [DEPLOYMENT.md](DEPLOYMENT.md),
  [PRODUCTION_ARCHITECTURE.md](PRODUCTION_ARCHITECTURE.md) et
  [CLOUDFLARE_PAGES.md](CLOUDFLARE_PAGES.md).

## 8. Observabilité et diagnostic

- `GET /health` : vivacité, sans dépendance externe.
- `GET /health/ready` : base, révision Alembic, configuration critique.
- `audit_logs` : actions admin et opérations sensibles.
- `notification_deliveries`, `job_runs` : suivi des workers.
- Logs applicatifs : jamais de secret, jamais de contenu financier brut inutile.

## 9. Points d'extension

Pour ajouter une fonctionnalité, choisir le bon point d'entrée :

| Besoin | Emplacement |
|---|---|
| Nouvelle route HTTP | `backend/app/api/routes/` + schéma dans `app/schemas/` |
| Nouvelle règle métier | `backend/app/services/` (test unitaire associé) |
| Nouveau modèle | `backend/app/models/` + migration Alembic |
| Nouvelle page marchande | `src/pages/` + route dans `src/App.jsx` et `src/lib/router.jsx` |
| Nouveau composant partagé | `src/components/` |
| Nouvel appel API | `src/lib/api.js` + test dans `src/lib/__tests__/` |
| Nouveau canal conversationnel | adaptateur dans `app/messaging/` + passage par `process_inbound_message` |

Voir [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) pour les procédures et commandes.
