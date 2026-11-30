# BizSense AI - Architecture technique

**Date :** 30 novembre 2026
**Référence produit :** `docs/CAHIER_DES_CHARGES_BIZSENSE_AI.md`
**Principe :** l'IA comprend et explique ; le backend valide et exécute.

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
  U["Commerçant"] --> W["Frontend React / Vite"]
  U --> WA["WhatsApp"]
  WA --> H["Webhook signé Meta"]
  W --> CF["Cloudflare Pages + Function /api"]
  CF --> API["Backend FastAPI - Render"]
  H --> API
  API --> C["Conversation / Message Processor"]
  C --> G["AI Gateway"]
  G --> R["RodiumAI"]
  C --> F["Moteur financier déterministe"]
  F --> DB[("PostgreSQL")]
  G --> DB
  API --> ADM["Espace administrateur"]
  ADM --> DB
```

Séparation stricte : réception → normalisation → traitement → envoi. Le moteur conversationnel ne
connaît pas le format propriétaire Meta ; la réponse textuelle est canonique.

## 2. Backend

- FastAPI, Pydantic (`extra="forbid"`), SQLAlchemy 2, Alembic, httpx, PyJWT, bcrypt.
- Entrée `backend/app/main.py` : middlewares (corps 10 Mo, proxy de production, CORS, maintenance),
  `X-Request-ID`, validation de sécurité au démarrage, `recover_pending_events`, 33 modules de routes.
- Couches : `core/`, `api/`, `models/`, `schemas/`, `services/`, `integrations/`, `messaging/`,
  `transcription/`, `ai/`.
- Routes majoritairement synchrones (threadpool FastAPI) ; les appels externes (WhatsApp, IA) sont
  asynchrones. Aucun changement async global n'a été appliqué.

### 2.1 Cycle d'une requête financière

1. Authentification par cookie `HttpOnly` + CSRF (ou jeton pour les clients non navigateur).
2. Résolution serveur du commerce autorisé.
3. Validation Pydantic stricte.
4. Service métier : verrouillage `SELECT … FOR UPDATE` (PostgreSQL) des comptes dans l'ordre
   `cash` → `mobile_money`, idempotence, écriture, audit.
5. `commit()` unique ; erreur métier → `rollback()` et 4xx explicite.

### 2.2 Cycle d'un message WhatsApp

1. `GET /webhooks/whatsapp` vérifie le jeton Meta.
2. `POST /webhooks/whatsapp` vérifie la signature HMAC, filtre `phone_number_id`, revendique le
   message en base (déduplication atomique), répond 200 puis traite en tâche de fond.
3. Un verrou `asyncio` par expéditeur sérialise les messages **dans le processus**.
4. Le message normalisé entre dans le même pipeline que le web (`message_processor.py`).
5. Réponse textuelle canonique renvoyée via l'adaptateur Cloud API.

**Limite multi-instance :** la revendication en base empêche le double traitement d'un même
message, pas l'entrelacement de deux messages distincts traités par deux instances. Un verrou
partagé (Redis ou en base) serait nécessaire ; il n'a pas été introduit.

## 3. Chaîne conversationnelle

`backend/app/services/message_processor.py` : normalisation, langue, menu/aide, extraction
déterministe, vente détaillée, aperçu → confirmation → écriture, correction/annulation,
consultation chiffrée, audio, liaison WhatsApp, onboarding, doublons.

États : `IDLE`, `PROCESSING`, `AWAITING_CLARIFICATION`, `AWAITING_PROPOSAL_CONFIRMATION`,
`AWAITING_CANCELLATION_CONFIRMATION`, `EXPIRED`. Aucun tool calling générique.
Canaux : `/api/simulate/whatsapp` (web simulé authentifié, hors production) et webhook Meta.

## 4. Moteur financier déterministe

- Une vente à crédit non payée crée une créance, pas une entrée de liquidité.
- Un transfert interne est neutre sur le total des liquidités.
- Une correction ou une annulation est une écriture traçée et auditée, jamais une suppression.
- Toute opération issue de l'IA passe par un aperçu et une confirmation liée à un
  `PendingConfirmation` actif.
- Montants entiers en XOF ; aucun montant, moyen de paiement ou client inventé.

## 5. AI Gateway

`backend/app/services/ai_gateway/` : `gateway.py`, `registry.py`, `contracts.py`, `context.py`,
`errors.py`.

1. **Politique (C1)** : modèle vérifié **et** paire `(provider_access, model)` présente dans
   `AI_GATEWAY_ALLOWED_MODELS` ; sinon refus avant réseau. Liste vide = tout refusé.
2. Borne d'entrée `AI_GATEWAY_MAX_INPUT_CHARS` (0 = aucune).
3. **Comptabilité (C4)** : `_accounting_scope` ouvre des sessions courtes dédiées.
4. Réservations atomiques : quota marchand + fonctionnalité, puis quota global `__all__`.
5. Un seul appel httpx, **sans retry**. Timeouts par capacité (90 / 25 / 60 s par défaut).
   Erreur réseau → `failed` + libération ; timeout → `unknown_after_call`.
6. **C2** : extraction `usage` aux formats OpenAI et Anthropic, tokens d'entrée/sortie/cache,
   `x-request-id` ; estimation heuristique (~4 caractères/token) marquée `estimated`.
7. **C3** : `cost_kind` = `actual` | `estimated` | `unavailable` ; `estimated_cost`, `actual_cost`,
   devise, `billing_reference`, `token_measurement`. Aucun tarif inventé.
8. **C6** : l'usage est écrit dans une transaction courte indépendante ; un rollback métier ne
   l'efface pas. Aucun prompt, audio ni secret persisté.
9. Erreurs contrôlées : vente → `SaleExtractionUnavailable` (repli déterministe), reformulation →
   `None`, transcription → `TranscriptionError`, analyse financière → `FinancialAnalysisUnavailable`.

**Providers :** `RodiumFinancialAnalysisProvider`, `OpenAISaleExtractionProvider`,
`SimulatedSaleExtractionProvider`, `RodiumMessageRewriter`, `OpenAITranscriptionProvider`,
`SimulatedTranscriptionProvider`. Voir `AI_IO_ARCHITECTURE.md`, `M5_07_ARCHITECTURE_RODIUMAI.md`.

## 6. Sécurité et RBAC

`core/security.py`, `core/rbac.py`, `core/mfa.py`, `core/session_cookies.py`, `core/rate_limit.py`.

- JWT HS256 avec version et révocation, mots de passe hachés.
- Rôles marchand `merchant_owner` ; administration `admin`, `support`, `super_admin`.
- Permissions `ADMIN_*` ; certaines non délégables (`ADMIN_ROLE_MANAGE`, `ADMIN_SETTINGS_WRITE`,
  `ADMIN_PII_PHONE_READ`, `ADMIN_CONVERSATION_READ`).
- MFA TOTP avec codes de récupération, obligatoire en production.
- Limitation de débit partagée via `rate_limit_counters`, avec repli local.
- Audit append-only (`audit_logs`, triggers de la migration 0024).
- Secrets uniquement côté serveur ; le frontend ne contient aucune clé.
- Cookie marchand : le client navigateur actuel utilise une session `HttpOnly` + CSRF. La
  documentation historique mentionne encore `localStorage` ; le code fait foi.

## 7. Base de données

PostgreSQL 16 en production, SQLite isolé en développement/test. Montants entiers XOF, identifiants
`String(36)`. Tête Alembic `0028_ai_usage_costs`, chaîne linéaire, migrations additives.

Tables clés : `users`, `businesses`, `financial_accounts`, `transactions`, `sales`, `sale_lines`,
`customer_receivables`, `transaction_corrections`, `pending_confirmations`,
`account_balance_declarations`, `daily_account_closes`, `conversations`, `messages`,
`webhook_events`, `audit_logs`, `ai_financial_analyses`, `ai_usage_records`, `ai_quotas`,
`ai_prices`, plus fournisseurs/stock (hors périmètre public).

Isolation par `business_id` résolu côté serveur. Les références IA `merchant_id`/`user_id` sont
volontairement souples (pas de clé étrangère) pour tracer un appel système. Voir `DATAMODEL.md`.

### 7.1 Migrations et CI

- La révision `0001` crée le schéma applicatif complet via `Base.metadata.create_all` : snapshot
  historique conservé, non réécrit.
- En production, `DB_AUTO_MIGRATE=false` et `preDeployCommand: python -m scripts.migrate` : une
  seule migration avant bascule. `/health/ready` compare la révision appliquée à la tête du code.
- La CI lit la tête dynamiquement (`alembic heads`), migre une base PostgreSQL isolée, vérifie les
  tables puis exécute les tests.
- `test_migrations_chain.py` : linéarité, installation neuve, upgrade `0027 → 0028` avec
  conservation des données, downgrade/re-upgrade.

## 8. Frontend

React 18 + Vite. Deux arbres séparés : marchand (routes) et administration
`/espace-pilotage`. Mode réel API et mode démonstration fictif ; l'interface est en français.

`src/lib/store.jsx` porte la session, le chargement des listes, les mutations et les notifications.
Il ne contient aucune règle financière : les soldes affichés viennent de l'API.
`src/lib/apiClient.js` normalise toutes les erreurs en `ApiError` ; `src/lib/api.js` expose les
clients par domaine. Les listes chargent la première page (200 par défaut, 500 maximum) ; la
pagination visible reste à faire.

## 9. API

Familles : `/api/auth`, `/api/onboarding`, `/api/transactions`, `/api/sales`,
`/api/financial-accounts`, `/api/receivables`, `/api/customers`, `/api/reconciliations`,
`/api/reports`, `/api/ai/analyses`, `/api/conversations`, `/api/pending-confirmations`,
`/api/simulate/whatsapp`, `/webhooks/whatsapp`, `/api/whatsapp/*`, `/api/admin/*`.

Depuis la consolidation :

- `limit` (1-500, défaut 200) et `offset` sur transactions, ventes, conversations, clients,
  produits ; réponses toujours en listes JSON ;
- `search` sur `GET /api/customers` (nom, insensible à la casse) ;
- `GET /api/admin/ai-models`, `GET /api/admin/ai-prices`, `PUT /api/admin/ai-prices`.

Contrats détaillés : `ENDPOINTS.md`.

## 10. Infrastructure et observabilité

- `render.yaml` : Render Docker `bizsense-backend`, starter, Francfort, `/health/ready`,
  `preDeployCommand`, `DB_AUTO_MIGRATE=false`, secrets `sync:false`, configuration IA alignée sur le
  registre.
- Cloudflare Pages + `functions/api/[[path]].js` (`API_ORIGIN`, `PROXY_SHARED_SECRET`, no-store).
- PostgreSQL managé (Neon recommandé), TLS obligatoire en production.
- Sauvegardes : `scripts/backup_database.py`, `scripts/verify_backup.py`, workflow dédié.
- Logs JSON avec redaction, `X-Request-ID`, `/health`, `/health/ready`,
  `/api/admin/monitoring`, audit. Pas d'APM externe.

**À confirmer avant production :** domaine/DNS, secrets réels, CORS, commit déployé, restauration
réelle et validation des modèles IA.

## 11. Ce que l'architecture ne couvre pas

- Haute disponibilité multi-instances avec état partagé.
- Facturation réelle et ingestion de coûts fournisseur.
- TTS et réponses vocales.
- Pagination d'interface et recherche globale web.
- Tests de charge et mesures de latence sur données réelles.
