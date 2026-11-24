# Carte MVP du code — BizSense AI

**Date :** 2026-11-23  
**But :** permettre à un nouveau développeur de comprendre rapidement le projet, ses flux principaux, et ce qui relève du MVP, du support, du post-MVP ou du code incertain.  
**Sources :** inspection du code réel. Les anciens docs (`README.md`, `docs/MVP_AUDIT.md`) contiennent des écarts avec l'état actuel ; cette carte sert de référence de navigation.

---

## 1. Vue d'ensemble

| Couche | Technologie | Rôle | Volume mesuré |
|---|---|---|---:|
| Backend | FastAPI + SQLAlchemy + Pydantic + Alembic | API, logique métier, persistance, sécurité | 10 893 lignes app + 6 304 tests |
| Frontend | React 18 + Vite + CSS | UI commerçant, mode live, mode démo | 8 650 JS/JSX + 3 984 CSS |
| DB | PostgreSQL (prod) / SQLite (tests/dev) | persistance transactionnelle | 8 migrations |
| Auth | JWT HS256 + bcrypt | authentification | routes auth + core security |
| Assistant | Simulateur WhatsApp HTTP | saisie conversationnelle | `/api/simulate/whatsapp` |

## 2. Carte par module

| Module | Rôle | Fonctionnalités associées | Dépendances principales | Statut MVP | Importance |
|---|---|---|---|---|---|
| `backend/app/main.py` | Bootstrap API, CORS, montage routers | exposition de toutes les routes | core.config, db.session, routers | SUPPORTING | Haute |
| `backend/app/core/` | config, sécurité, RBAC | env, JWT, hash, permissions | pydantic-settings, PyJWT, bcrypt | SECURITY/RELIABILITY | Haute |
| `backend/app/db/session.py` | engine/session/init DB | connexion DB, Alembic upgrade au startup | SQLAlchemy, Alembic | SUPPORTING | Haute |
| `backend/app/models/merchant.py` | User, Business, WhatsAppIdentity, FinancialAccount | identité, commerce, comptes | SQLAlchemy | CORE MVP | Haute |
| `backend/app/models/finance.py` | Transaction, PendingConfirmation, Customer, Receivable | opérations financières, confirmations | enums, merchant | CORE MVP | Haute |
| `backend/app/models/sales.py` | Sale, SaleLine | ventes structurées | catalog, finance | CORE MVP | Haute |
| `backend/app/models/catalog.py` | Category, Product | catalogue produits | merchant | CORE MVP | Moyenne |
| `backend/app/models/accounting.py` | AccountBalanceDeclaration, DailyAccountClose | soldes déclarés, clôtures | merchant, finance | SUPPORTING | Haute |
| `backend/app/models/audit.py` | AuditLog | traçabilité | merchant | SECURITY/RELIABILITY | Haute |
| `backend/app/models/conversation.py` | Conversation, Message, WebhookEvent | assistant, historique | merchant | SUPPORTING / partiel POST-MVP | Moyenne |
| `backend/app/models/ai_analysis.py` | AIFinancialAnalysis | persistance analyses IA | accounting, merchant | POST-MVP | Basse (MVP) |
| `backend/app/services/financial_rules.py` | règles financières déterministes | validation, calculs, sens des flux | enums | CORE MVP | Critique |
| `backend/app/services/confirmation_service.py` | confirmation atomique générique | pending confirmations, transactions, deltas comptes | finance, financial_accounts, audit | CORE MVP | Critique |
| `backend/app/services/sale_service.py` | CRUD/confirmation ventes | ventes, lignes, totaux | sales, catalog, confirmation | CORE MVP | Critique |
| `backend/app/services/sale_conversation_service.py` | brouillon vente conversationnel | extraction, clarification, correction, confirmation | sale_service, message_processor, AI | SUPPORTING | Haute |
| `backend/app/services/message_processor.py` | pipeline assistant entrant | transcription, extraction, routage confirmation | conversations, transactions, sales | SUPPORTING | Haute |
| `backend/app/services/financial_account_service.py` | comptes et déclarations | caisse/mobile money, soldes déclarés | accounting, finance | SUPPORTING | Haute |
| `backend/app/services/reconciliation_service.py` | rapprochement/clôtures | preview, clôture, historique | accounting, financial_rules | SUPPORTING | Haute |
| `backend/app/services/receivable_service.py` | créances/remboursements | crédit client, paiements | finance, sales | CORE MVP | Haute |
| `backend/app/services/financial_integrity.py` | audit d'intégrité des soldes | détection incohérences | models finance/accounting | SECURITY/RELIABILITY | Haute |
| `backend/app/services/audit_service.py` | écriture audit log | traçabilité actions | audit model | SECURITY/RELIABILITY | Moyenne |
| `backend/app/services/authorization_service.py` | isolation tenant | contrôle business/resource | merchant models | SECURITY/RELIABILITY | Critique |
| `backend/app/services/financial_analysis_*` | snapshot/analyse/validation IA | explication écarts par IA | reconciliation, AI provider | POST-MVP | Basse |
| `backend/app/api/routes/auth.py` | register/login/verify/me | onboarding/auth | security, models merchant | CORE MVP | Critique |
| `backend/app/api/routes/catalog/*` | categories/products | gestion catalogue | catalog services | CORE MVP | Moyenne |
| `backend/app/api/routes/sales.py` | ventes | créer/lister/confirmer/annuler | sale_service | CORE MVP | Critique |
| `backend/app/api/routes/transactions.py` | consultation transactions | historique opérations | finance models | CORE MVP | Haute |
| `backend/app/api/routes/financial_accounts.py` | comptes/déclarations | soldes caisse/mobile money | financial_account_service | SUPPORTING | Haute |
| `backend/app/api/routes/receivables.py` | créances/remboursements | suivi crédit | receivable_service | CORE MVP | Haute |
| `backend/app/api/routes/reconciliations.py` | rapprochement | preview/clôture/historique | reconciliation_service | SUPPORTING | Haute |
| `backend/app/api/routes/simulate.py` | assistant simulé | canal WhatsApp simulé | message_processor | SUPPORTING | Haute |
| `backend/app/api/routes/ai_analyses.py` | endpoints IA | analyse/recommandation/explain gap | financial_analysis_service | POST-MVP | Basse |
| `backend/app/api/routes/whatsapp_webhook.py` | webhook Cloud stub | futur canal réel | config | POST-MVP | Basse |
| `backend/app/api/routes/audit.py` | lecture audit | consultation logs | audit model/rbac | SUPPORTING | Moyenne |
| `src/App.jsx` | shell applicatif | lazy pages, auth gate | router, store, AppShell | CORE MVP | Haute |
| `src/lib/router.jsx` | hash routing | navigation pages | window.location.hash | SUPPORTING | Moyenne |
| `src/lib/store.jsx` | état global | auth, live data, démo, UI | api, adapters, demo | CORE MVP / complexe | Critique |
| `src/lib/api.js` | client API | appels backend par domaine | apiClient | CORE MVP | Haute |
| `src/lib/adapters.js` | mapping backend->UI | normalisation transactions/soldes | metrics/format | CORE MVP | Haute |
| `src/lib/metrics.js` | agrégations UI | KPI, séries, totaux | transactions normalisées | SUPPORTING | Moyenne |
| `src/data/demo.js` | dataset démo | mode démonstration | store/pages | UNCERTAIN | Moyenne |
| `src/pages/Overview.jsx` | dashboard | KPI, soldes, activité | store, metrics, ui | CORE MVP | Haute |
| `src/pages/Transactions.jsx` | historique opérations | consultation/filtre | store, adapters | CORE MVP | Haute |
| `src/pages/Credits.jsx` | crédits/remboursements | suivi créances | store/api | CORE MVP | Haute |
| `src/pages/Reconciliation.jsx` | rapprochement | écarts, clôture | financialAccounts/reconciliation API | SUPPORTING | Haute |
| `src/pages/WhatsApp.jsx` | assistant simulé | conversation/confirmation | simulate API, store | SUPPORTING | Haute |
| `src/pages/Catalogue.jsx` | catalogue | catégories/produits | catalog API | CORE MVP | Moyenne |
| `src/pages/Insights.jsx` | insights | analyses factuelles, texte IA absent | store, metrics | UNCERTAIN | Moyenne |
| `src/pages/Reports.jsx` | rapports | synthèse imprimable/exportable | store, metrics | SUPPORTING | Moyenne |
| `src/pages/Settings.jsx` | paramètres | profil, comptes, préférences | auth/accounts API | SUPPORTING | Moyenne |
| `src/pages/Auth.jsx` | login/register/verify | accès utilisateur | auth API | CORE MVP | Critique |
| `src/components/*` | UI partagée | shell, modals, icônes, chart | pages/store | SUPPORTING | Moyenne |
| `backend/app/tests/*` | tests backend | invariants financiers/sécurité | pytest | SECURITY/RELIABILITY | Critique |

## 3. Flux principaux

### 3.1 Authentification

`Auth.jsx` → `src/lib/api.js#authApi` → `POST /api/auth/*` → `backend/app/api/routes/auth.py` → `core/security.py` + modèles `User/Business` → token JWT → `store.enterLive()`.

### 3.2 Vente / transaction

UI ou assistant → `sales`/`simulate` route → `sale_service` / `message_processor` / `sale_conversation_service` → `confirmation_service.confirm_pending` ou confirmation vente → écrit `Transaction`/`Sale`/`AccountBalance` deltas → `transactions` API → `adapters.js` → pages.

### 3.3 Crédit / remboursement

`Credits.jsx` → `receivablesApi` → `receivables.py` → `receivable_service.py` → `CustomerReceivable` + `Transaction`/comptes selon flux → UI.

### 3.4 Rapprochement

`Reconciliation.jsx` → `financialAccountsApi` + `reconciliationApi` → `financial_accounts.py` / `reconciliations.py` → `financial_account_service` / `reconciliation_service` → `AccountBalanceDeclaration` / `DailyAccountClose`.

### 3.5 Assistant WhatsApp simulé

`WhatsApp.jsx` → `assistantApi.simulateWhatsApp` → `simulate.py` → `message_processor.py` → extraction/conversation/confirmation → réponse + état pending.

### 3.6 Analyse IA (post-MVP, non câblée UI)

`/api/ai/*` → `ai_analyses.py` → `financial_analysis_service.py` → snapshot + provider + validation → `AIFinancialAnalysis`. **Aucun appel frontend actuel.**

## 4. Classification MVP

| Statut | Modules |
|---|---|
| CORE MVP | auth, users/business, catalogue, ventes/lignes, transactions, confirmations, créances/remboursements, règles financières, pages Auth/Overview/Transactions/Credits/Catalogue |
| SECURITY/RELIABILITY | authorization tenant, JWT/bcrypt, audit log, financial integrity, idempotence, clôtures immuables, tests financiers |
| SUPPORTING | comptes financiers, rapprochement, assistant simulé, conversations, settings/reports/insights factuels, adaptateurs/métriques |
| POST-MVP | analyse IA Rodium, snapshot IA, webhook WhatsApp Cloud, transcription réelle non validée produit |
| UNCERTAIN | mode démo complet, sélection période démo/archive, transcription vocale, Insights comme futur hub IA |
| UNUSED/REDUNDANT (à confirmer) | `FormScreen.jsx`, `forms/TransactionForm.jsx`, `PeriodSelect.jsx`, `WebhookEvent` model non migré |

## 5. Zones sensibles à ne pas simplifier brutalement

- `backend/app/services/financial_rules.py` — source de vérité des règles métier.
- `backend/app/services/confirmation_service.py` — atomicité, idempotence, écritures financières.
- `backend/app/services/authorization_service.py` — isolation tenant.
- `backend/app/services/financial_integrity.py` et tests associés — garde-fou de cohérence.
- `backend/alembic/versions/*` — historique de schéma ; jamais réécrire l'existant.
- `backend/app/tests/*` financiers/sécurité — ne pas supprimer pour "faire propre".

## 6. Points d'entrée pour un nouveau développeur

1. Lire `README.md` puis cette carte (le README peut être stale sur certains statuts).
2. Comprendre le cœur métier : `financial_rules.py`, `confirmation_service.py`, `sale_service.py`, `receivable_service.py`.
3. Comprendre l'exposition API : `backend/app/main.py`, `backend/app/api/routes/`.
4. Comprendre le frontend : `src/App.jsx`, `src/lib/store.jsx`, `src/lib/api.js`, `src/lib/adapters.js`.
5. Avant toute simplification, lancer les tests existants ciblés et ajouter des tests de tenant-scope si la route est touchée.

## 7. Carte de risque de changement

| Zone | Risque de changement | Pourquoi | Précaution |
|---|---|---|---|
| Routes backend | Moyen/Élevé | duplication tenant + sécurité | tests inter-tenant avant refactor |
| Store frontend | Élevé | couplage global, modes multiples | extractions petites, tests ciblés |
| Services financiers | Élevé | impact argent/invariants | conserver tests, pas de refactor cosmétique |
| Pile IA | Moyen | orpheline mais testée | geler avant supprimer |
| CSS/pages | Moyen | régressions visuelles | vérifier manuellement les pages clés |
| Docs | Faible | pas d'impact runtime | aligner avec code réel |