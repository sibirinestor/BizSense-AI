# BizSense AI - Architecture de reference

> **Note de lecture (décembre 2026)** : ce document décrit l'architecture au 30 novembre 2026.
> Depuis, le mode vocal web, le TTS optionnel (OpenAI/Rodium/ElevenLabs) et la page WhatsApp
> classique branchée sur l'assistant réel ont été ajoutés. Pour l'état courant, voir
> [ARCHITECTURE.md](ARCHITECTURE.md), [WEB_MODES.md](WEB_MODES.md) et [TTS.md](TTS.md).

**Date :** 30 novembre 2026  
**Mission :** Mission 1 - architecture de reference et consolidation documentaire  
**Statut :** reference technique ; production externe **non verifiee** dans cette mission  
**Regle :** faits verifies dans le code separes des hypotheses et des elements non verifies. Aucun secret.

---

## 1. Resume

BizSense AI est un monorepo React/Vite + FastAPI. Le frontend marchand et l'administration sont serves par **Cloudflare Pages**. Les appels API navigateur sont **same-origin `/api/*`** relayes par **Cloudflare Pages Functions** vers le backend **FastAPI sur Render**. Le backend est la seule autorite d'authentification, d'autorisation, de validation, de calcul financier et d'ecriture. **PostgreSQL** (Neon en cible documentee ; PostgreSQL 16 valide localement) est la source de verite. Les fournisseurs externes sont minimises : **WhatsApp Cloud API**, **RodiumAI**, **SMTP**, **STT**, et un **TTS serveur optionnel** (OpenAI/Rodium/ElevenLabs, desactive par defaut). L'IA passe par **AI Gateway**, sans ecriture directe ni appel reel dans cette mission.

**Cible** `dev` preview/staging, `main` production, bases separees. **Etat actuel verifie :** branche `dev`, `render.yaml branch: dev`, `APP_ENV=production` dans `render.yaml`, `autoDeployTrigger: off`, pas de branche locale `main`, pas de merge, pas de preuve Render staging/production. Voir `docs/ENVIRONMENT_MATRIX.md`.

## 2. Diagramme Mermaid

```mermaid
flowchart LR
  subgraph Clients
    M["Commercant"]
    A["Admin / Super Admin"]
    WA["WhatsApp Meta"]
  end

  M --> PAGES["Cloudflare Pages React/Vite"]
  A --> PAGES
  PAGES --> FUN["Cloudflare Pages Functions /api + /privacy"]
  FUN -->|"X-BizSense-Proxy-Secret"| API["FastAPI backend Render"]
  WA -->|"webhook HMAC + dedup"| API

  subgraph Backend["FastAPI"]
    MW["CORS / body limit / trusted proxy / no-store / observability"]
    AUTH["JWT + Cookies + CSRF + MFA"]
    RBAC["RBAC permissions"]
    TENANT["business_id server isolation"]
    SERVICES["Services metier"]
    FIN["Financial Rules + Financial Integrity"]
    CONF["Confirmation Service"]
    AIGW["AI Gateway"]
    REG["Model Registry allowlist"]
    ADM["Admin services"]
    OBS["Logging + Audit + Health"]
  end

  API --> MW --> AUTH --> RBAC --> TENANT --> SERVICES
  SERVICES --> FIN
  SERVICES --> CONF
  SERVICES --> AIGW
  AIGW --> REG
  ADM --> SERVICES
  SERVICES --> OBS
  FIN --> DB[("PostgreSQL / Neon + Alembic")]
  CONF --> DB
  AIGW --> USAGE[("ai_usage_records / ai_quotas / ai_prices")]
  USAGE --> DB
  OBS --> DB

  AIGW --> ROD["RodiumAI"]
  AIGW --> STT["STT provider"]
  SERVICES --> META["WhatsApp Cloud API"]
  SERVICES --> SMTP["SMTP email"]
  PAGES --> CF["Cloudflare edge"]
```

## 3. Responsabilites

### Frontend React/Vite

`src/App.jsx`, `src/lib/router.jsx`, `src/lib/apiClient.js`, `src/lib/api.js`, `src/lib/store.jsx`, `src/pages/*`, `src/components/*`, `src/data/demo.js`. Arbre marchand hash router + admin `/espace-pilotage`. `VITE_API_BASE_URL` vide prod, `VITE_API_URL` fallback, `VITE_ADMIN_BASE_PATH`, no secret. Live API + demo isolation. French UI; no i18n complet. UI feedback/errors; **non autorite securite**. 

### Cloudflare Pages

Projet `bizsense-ai`, output `dist`, `npm ci && npm run build`, `wrangler.toml`, `public/_headers`, SPA fallback, production `main`, preview `dev`, no production deploy here. `CORS_ORIGINS`, `FRONTEND_APP_URL`, `PROXY_SHARED_SECRET`, no `/api` cache. 

### Cloudflare Functions

`functions/api/[[path]].js` -> `/api/*`; `functions/privacy.js` -> `/privacy`; `_lib/apiProxy.js`. `API_ORIGIN`, `PROXY_SHARED_SECRET`, `CF-Connecting-IP`, strip spoofable headers, no-store. `FALLBACK_API_ORIGIN=https://bizsense-backend.onrender.com` **code fallback**; target `API_ORIGIN` explicit; production must also restrict origin. 

### FastAPI

`backend/app/main.py`, `app.api.deps`, `app.core`, `app.api.routes`. Strict config, `X-Request-ID`, body cap, production proxy, `APP_ENV`, no docs prod, CORS, `CORS_ORIGINS`, no production external verification. 

### Authentification et RBAC

JWT HS256 + `AUTH_SECRET_KEY`, bcrypt, version/fingerprint, `merchant_owner`, `admin`, `support`, `super_admin`, `MERCHANT_MEMBER` future. `get_current_*`, `require_permission`, `require_admin_permission`, `NON_DELEGABLE`, admin MFA. Cookie `HttpOnly` + `Secure` + `SameSite=lax` + CSRF + `X-BizSense-Session-Mode`; Bearer non-browser; no JS token browser; no localStorage browser; `createTokenStore` non-navigateur. no production proof. 

### Services metier

`conversation_service`, `message_processor`, `sale_conversation_service`, `confirmation_service`, `transaction_service`, `sale_service`, `receivable_service`, `financial_account_service`, `reconciliation_service`, `weekly_summary_service`, `activity_aggregator`, `audit_service`, `email_service`, `phone_verification_service`, `login_otp_service`, `whatsapp_*`, `ai_usage_service`, `platform_settings_service`. Stock/fournisseurs `0026` isolated. 

### Moteur financier

`financial_rules.py`, `financial_integrity.py`, `transaction_service.py`, `confirmation_service.py`. **Deterministic XOF integer**, no AI amount, no auto gap correction, no net profit, no TVA/amortissement/paie. 

### AI Gateway

`backend/app/services/ai_gateway/`, `models.ai_usage`, `ai_usage_service`, `admin_ai_usage`, `platform_settings`. Unified `execute_http_call`, no direct AI provider outside gateway, no generic tool calling, strict output, provider no secret/PII, no SQL. `registry`, allowlist C1. 

### PostgreSQL

SQLAlchemy + Alembic, `DATABASE_URL`, `alembic_version`, head `0028_ai_usage_costs`, additive migrations, no rewrite, `schema_compat`, `DB_AUTO_MIGRATE`, `scripts.migrate`, `preDeployCommand`, `scripts.create_super_admin`. **No migration run.** Neon recommended; actual prod DB not verified. 

### WhatsApp

`whatsapp_webhook`, `whatsapp_cloud`, `whatsapp_events`, `messaging`, `message_processor`, `whatsapp_link_service`, `whatsapp_onboarding_service`, `whatsapp_status_handler`, `whatsapp_window`. `/webhooks/whatsapp`, `/api/webhooks/whatsapp`, `/api/whatsapp/*`, `/api/simulate/whatsapp`, `/api/onboarding/*`. HMAC `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_API_VERSION`, `WHATSAPP_PROVIDER`. **Meta reel non verifie.** 

### Services externes

RodiumAI `https://api.rodiumai.io/v1`, `RODIUM_API_KEY`, model allowlist, no fallback bypass. STT `none|simulated|rodium|openai`, no TTS. SMTP `EMAIL_PROVIDER=smtp`, `SMTP_*`. Meta `WHATSAPP_*`. PostgreSQL/Neon. Cloudflare proxy. **Aucun appel payant.** 

### Administration

`src/admin/*`, `/espace-pilotage`, admin auth/MFA, `/api/admin/*`, permissions, no secrets, no production proof. `AdminSubscriptions` hors abonnements. 

### Observabilite

`logging_setup`, `observability`, `request_context`, `audit_service`, `/health`, `/health/ready`, `/api/admin/monitoring`, `X-Request-ID`, JSON redaction, `X-BizSense-Proxy-Secret`, no secret/prompt. No external APM. `docs/OBSERVABILITE.md`. 

### Sauvegardes

`scripts/backup_database.py`, `verify_backup.py`, `backups/`, `.github/workflows/backup.yml`, `docs/BACKUP_AND_RESTORE.md`. PostgreSQL `pg_dump`, SHA-256, encrypted backups, verify, no real restore test, offsite not verified, no prod migration. 

## 4. Flux financier et annulation

### Calcul

- `TransactionType`: `cash_sale`, `mobile_money_sale`, `credit_sale`, `customer_repayment`, `expense`, `supplier_payment`, `stock_purchase`, `personal_withdrawal`, `owner_contribution`, `internal_transfer`.
- `evaluate_operation` -> `OperationImpact`; `validate_operations`.
- `argent attendu = solde depart + ventes encaissees + remboursements - depenses - frais - retraits`, transferts internes neutres.
- Credit sale no treasury, creates receivable; customer repayment +treasury -receivable; expense -treasury; owner contribution +treasury not sale; internal transfer direction explicit, total 0. 
- `opening_balance_effective_at`, `account_balance_declarations`, `daily_account_closes`, `financial_integrity`, `expected_balance_service`, `reconciliation_report_service`, `completeness_rules`, `COMPLET/PARTIEL/INSUFFISANT`, `COMPLETE/PARTIAL/INSUFFICIENT`. 
- **No double count**, no hidden correction, no gap certainty, no `cancelled` original claim in current cancel flow, no `CORRECTED` original. 

### Operation originale, annulation, contrepassation, correction

- **Originale:** persisted, `confirmed`, positive `amount`, never deleted. 
- **Annulation:** `cancel_transaction`, motif, `PendingConfirmation`, `_CANCELLABLE_TYPES`, not sale/receivable linked, `FOR UPDATE`, `begin_nested`, existing reversal. 
- **Contrepassation:** new `confirmed`, same type/amount/currency, inverse exact, `reversal_of_id`, `uq_transactions_reversal_of_id`, `reversal:<id>`, `_existing_reversal_for`, original remains `confirmed`, no cancellation of reversal. 
- **Correction:** `correct_transaction`, `transaction_corrections`, before/after, audit, balance delta, `confirmed`, no separate `cancelled`. 
- **Audit:** `transaction.cancel`, `transaction.correct`, append-only. 
- **Soldes/periodes:** inverse exact; signed net aggregates; prior-period reversal in current period can negative; reversal outside period doesn't rewrite origin period; `financial_integrity`; `CANCELLED` enum exists but current cancel doesn't set original; `PendingConfirmation` cancelled separate. 
- **Doc/code:** `docs/FINANCIAL_RULES.md` reconciled; no financial formula changed.

## 5. Securite

**Statut separe** table. See `docs/SECURITY_AND_ACCESS.md`, `docs/ENVIRONMENT_MATRIX.md`, `docs/ARCHITECTURE_DECISIONS.md`. No production claim. 

| Couche | Implemente dans le code | Teste auto | Configure | Valide production | Non verifie |
|---|---|---|---|---|---|
| Auth JWT | oui | oui | secrets/env | non verifie | prod |
| Cookies HttpOnly/CSRF | oui | `test_m4_security` | `SESSION_*`, CSRF | non verifie | prod |
| MFA admin | oui | `test_admin_mfa` | `ADMIN_MFA*` | non verifie | prod |
| RBAC | oui | oui | roles | non verifie | prod |
| Multi-tenant | oui | `test_phase16` | `business_id` | non verifie | prod |
| Secrets | patterns | checks | no repo | non verifie | revocation |
| Audit append-only | oui | `test_audit_immutability` | DB triggers | non verifie | prod |

## 6. Environnements

Target `dev` preview staging / `main` production, no merge. Current `render.yaml branch:dev`, `APP_ENV=production`, `autoDeployTrigger:off`, no local main. `docs/RENDER.md` **absent**. `docs/PRODUCTION_ARCHITECTURE.md`, `docs/CLOUDFLARE_PAGES.md`, `docs/GO_LIVE.md`. **No external changes.** Full matrix in `docs/ENVIRONMENT_MATRIX.md`. 

## 7. Integrations reelles et limites

- **WhatsApp Cloud:** code, HMAC, dedup, recovery, status, templates, interactive, audio; not simulated prod; `WHATSAPP_PROVIDER=cloud`, Meta secrets, URL, no `PHONE_VERIFICATION_PROVIDER`; phone OTP `get_phone_verification_provider`. `/api/simulate/whatsapp` simulation only. 
- **RodiumAI:** code + C1; `rodium` + key + model + allowlist; `claude-haiku-5-5`, `gemini-3.8-flash`, `gemini-3.5-transcribe` verified catalog entries but not production activation; no paid call. 
- **Transcription:** no TTS; `none` default; `fr`/`en`, no ewe/mina; audio suppression. 
- **SMTP:** `EMAIL_PROVIDER=smtp`, `SMTP_HOST`,`SMTP_FROM`,... production; no SPF/DKIM proof. 
- **Backups:** implemented not verified restore. 
- **Multi-instance:** DB idempotency/rate limit but in-process per-sender lock, no durable queue, no shared real-time cancel; Redis not required present. 
- **Langues:** `fr` available; `en` partial; `ewe` unavailable; `mina` unavailable; no aliases; financial rules language-independent; no UI i18n. 
- **Production:** no prod access, no secrets, no deploy, no real migration, no provider, no production validation. 

## 8. Stock/fournisseurs

`0026`, `stock`, `suppliers`, services/routes exist but **off MVP, isolated, not exposed**, no change.

## 9. Documentation source

Mission 1 doesn't duplicate `docs/TECHNICAL_ARCHITECTURE.md`; it reconciles. `FINANCIAL_RULES`, `SECURITY_AND_ACCESS`, `ENVIRONMENT_CONFIGURATION`, `ENVIRONMENT_VARIABLES`, `ENVIRONMENT_MATRIX`, `ARCHITECTURE_DECISIONS`, `PRODUCTION_ARCHITECTURE`, `CLOUDFLARE_PAGES`, `GO_LIVE`, CI. **14 `docs/M5_*` unchanged.**
