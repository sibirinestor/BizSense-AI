# Super Admin BizSense AI — API (additifs)

Préfixe : `/api/admin` (cookie admin + CSRF, jeton admin distinct). Toutes les routes exigent un admin authentifié et la permission indiquée ; 401/403 sinon.

## Overview / recherche / export
- `GET /superadmin/overview?days=30` — `admin:dashboard:read` — KPIs période + comparaisons + alertes + activité récente (agrégats réels).
- `GET /search?q=` — admin authentifié + permission-aware (user/business/transaction/audit/dashboard). Résultats limités, sans PII sensible.
- `GET /superadmin/exports/report.csv?days=30` — `admin:report:read` — CSV agrégats (aucune PII), audit `admin.exports.report_downloaded`.
- `GET /exports/report.csv?days=30` — `admin:dashboard:read` (legacy additif) — même export.

## Plans & abonnements
- `GET /superadmin/plans` — `admin:subscription:read`.
- `POST /superadmin/plans` — `admin:subscription:write` (non délégable). Corps : `{code,name,price_xof,period,is_active,limits,features,description,trial_days}`. Audit.
- `PATCH /superadmin/plans/{code}` — `admin:subscription:write`. Audit.
- `GET /superadmin/subscriptions?status=&q=&page=&page_size=` — `admin:subscription:read` (paginé).
- `POST /superadmin/subscriptions` — `admin:subscription:write`. Corps : `{business_id,plan_code,status,source,current_period_end?,notes?,reason}`. `reason` obligatoire (>=3). `source` ∈ `manual|trial|comp`. Audit.

## Facturation
- `GET /superadmin/billing` — `admin:billing:read`. Retourne `provider_configured=false` + compteurs (aucun encaissement simulé).

## Contenu
- `GET /superadmin/announcements` — `admin:subscription:read`.
- `POST /superadmin/announcements` — `admin:content:write` (non délégable). Corps : `{title,body,kind,target,status}`. Stockage local, aucun envoi externe. Audit.

## Entreprises / utilisateurs
- `GET /superadmin/businesses/{business_id}` — `admin:business:read` — détail consolidé (général, owner masqué, activité, abonnements, historique audit). Aucune donnée financière modifiable.
- `POST /superadmin/merchants/{user_id}/revoke-sessions` — `admin:user:write`. Corps : `{reason}` obligatoire. Révoque sessions marchand (versions jeton). Audit.

## Sécurité
- `GET /security/summary` — `admin:audit:read` — refus totaux + refus/échecs récents + logins admin récents (issus de l’audit).

## Endpoints existants réutilisés (non modifiés)
- Auth admin : `/auth/login|me|logout|mfa/*`
- Supervision : `/dashboard`, `/merchants*`, `/businesses*`, `/transactions*`, `/audit-logs*`, `/integrations`, `/monitoring`, `/whatsapp/*`, `/support/*`, `/analytics/*`
- IA (conservé) : `/ai-usage`, `/ai-budgets`, `/ai-quotas*`, `/ai-models*`, `/ai-prices*`, `/ai-readiness`, `/ai-billing/actual-costs`, `/ai-maintenance/reconcile`
- Paramètres/rôles : `/settings*`, `/roles*`

## Erreurs / conventions
- 401 non authentifié, 403 permission refusée (audité), 404 ressource absente, 400 validation/motif manquant, 422 schéma invalide.
- Pagination : `page`, `page_size` (bornes serveur), réponse `{items, pagination:{page,page_size,total}}`.
- Aucun secret/jeton/mot de passe dans les réponses.
