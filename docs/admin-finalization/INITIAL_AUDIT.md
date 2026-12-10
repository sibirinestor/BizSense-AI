# BizSense AI — Audit initial Admin & Super Admin (Phase 0)

Date d’audit : 2026-12-10  
Branche auditée : `fix/backup-script-versioning`  
HEAD : `43f535e` (`docs(superadmin): preuves post-audit (0039, passe PostgreSQL, lots séparés)`)  
Verdict Phase 0 : **IN PROGRESS** — audit livré, finalisation non terminée.

> Sources : dépôt et sorties Git/Alembic de cette session. Les résultats historiques
> (32/32 Super Admin, 274 tests frontend) sont des pistes, non des preuves rejouées ici.

## 1. État Git vérifié

- Branche courante : `fix/backup-script-versioning`, en avance de 7 commits sur son suivi distant.
- Commits historiques toujours présents localement : `6023631` (console Super Admin),
  `c3daa88` (documentation), `d2188fd` (unicité abonnement actif), `06dd09b` (IA/gateway/landing),
  `43f535e` (documentation de validation), `0a61c83` (extraction 0037, branche
  `chore/alembic-0037-prerequisite`), `ea61d20` (base), `53fefa7` (`origin/dev`).
- Fichiers non suivis préexistants protégés (non touchés, non inclus) : tests
  `test_audit_whatsapp_20261206.py` / `test_mission13_*.py`, `craft.json`,
  médias `public/media/Image collée*.png`, `src/pages/landing/`, rapports des missions
  précédentes (`docs/SUPERADMIN_*`, `docs/ALEMBIC_0037_*`).
- Interdictions respectées en Phase 0 : aucun reset/clean, aucun push/PR/merge/déploiement,
  aucune migration sur base réelle, aucun secret affiché, routage IA inchangé.

## 2. Architecture réelle

### Backend (FastAPI, `backend/app`)
- 41 fichiers de routes dans `backend/app/api/routes/`, 22 modèles dans `backend/app/models/`.
- Espace plateforme monté sous `/api/admin/*` (voir §3) avec garde
  `require_admin_permission(Permission.…)` dans `app/api/deps.py`
  (`get_current_admin_user`, `require_admin_permission`, `require_permission`).
- Espace marchand : routes `/api/auth`, `/api/transactions`, `/api/sales`, `/api/products`,
  `/api/customers`, `/api/receivables`, etc., scopées par `business_id` côté serveur.

### Frontend (React/Vite, `src/admin/`)
- Console plateforme **séparée** du routeur marchand : `AdminApp.jsx` + routeur pathname
  propre (`src/admin/router/adminRouter.jsx`), base configurable `VITE_ADMIN_BASE_PATH`,
  défaut `/espace-pilotage` (volontairement non `/admin`, commenté dans `adminRoutes.js`).
- 18 pages de données branchées dans `AdminApp.jsx` (dashboard, merchants, businesses,
  transactions, whatsapp, integrations, audit-logs, roles, settings, financial, ai,
  languages, incidents, monitoring, support, reports, subscriptions, billing, content,
  security) + login/forbidden/not-found. `ADMIN_PLACEHOLDER_ROUTES = []` : aucune page
  placeholder déclarée dans le routeur.
- Client API unique `src/admin/api/adminApi.js` ; les appels Super Admin
  (`/api/admin/superadmin/*`) y sont centralisés (plans, subscriptions, announcements,
  billing, business detail, overview, export CSV).

### Distinction Admin commerce / Super Admin (constat)
- **Super Admin plateforme** : console complète décrite ci-dessus, rôles plateforme
  `super_admin`, `admin`, `support` (cf. §4). C’est l’essentiel du travail existant.
- **Admin du commerce** : il n’existe **pas** d’espace dédié équivalent dans `src/admin/`
  ni de routes membres/invitations dans `backend/app/api/routes/` (recherche
  `members|invitation|invite|team` : aucun endpoint). Le marchand gère son commerce via
  l’application principale (`src/pages/Settings.jsx` mentionne membres/équipe côté UI
  marchande) et les routes `/api/auth/me/preferences`, produits, catégories, etc.
  **Lacune majeure du chantier** : membres/invitations/rôles internes du commerce,
  historique d’actions sensibles du commerce, consultation abonnement/quotas par
  l’Admin du commerce restent à construire ou à brancher (Lot B), sur le RBAC existant.

## 3. Routes backend réelles (périmètre admin)

Préfixe général plateformes dans les routeurs : `/api/admin`.

| Fichier | Routes principales | Garde |
|---|---|---|
| `admin_superadmin.py` | `GET /superadmin/overview`, `GET|POST|PATCH /superadmin/plans`, `GET|POST /superadmin/subscriptions`, `GET|POST /superadmin/announcements`, `GET /superadmin/businesses/{id}`, `POST /superadmin/merchants/{id}/revoke-sessions`, `GET /superadmin/billing`, `GET /superadmin/exports/report.csv` | `ADMIN_DASHBOARD_READ`, `ADMIN_SUBSCRIPTION_READ/WRITE`, `ADMIN_CONTENT_WRITE`, `ADMIN_BUSINESS_READ`, `ADMIN_USER_WRITE`, `ADMIN_BILLING_READ`, `ADMIN_REPORT_READ` |
| `admin_platform.py` (legacy JSON) | `GET /overview`, `GET /search`, `GET /billing/status`, `GET|PUT /subscriptions/plans`, `GET|PUT /content/announcements`, `GET /security/summary`, `GET /exports/report.csv` | idem, côté serveur |
| `admin_merchants.py` | liste/détail commerçants, `PATCH /{id}/status`, `PATCH /{id}`, `security-events`, `phone` (PII gardée), `admin-actions` | permissions user/business |
| `admin_businesses.py`, `admin_transactions.py` | commerces, transactions (lecture) | `ADMIN_BUSINESS_READ`, `ADMIN_TRANSACTION_READ` |
| `admin_roles.py` | rôles admin plateforme, admins, `revoke-sessions`, permissions, reset MFA | `ADMIN_ROLE_MANAGE` |
| `admin_settings.py` | paramètres plateforme | `ADMIN_SETTINGS_READ/WRITE` |
| `admin_support.py` | tickets, commentaires | lecture `ADMIN_USER_READ`, écriture `ADMIN_USER_WRITE` (à aligner sur `ADMIN_SUPPORT_MANAGE`, voir §8) |
| `admin_whatsapp.py` | `status`, conversations (+détail gardé `ADMIN_CONVERSATION_READ`) | `ADMIN_WHATSAPP_READ` |
| `admin_ai_usage.py`, `admin_ai_analyses.py`, dashboard/analytics | supervision IA, quotas, budgets, coûts réels | `ADMIN_DASHBOARD_READ`, écritures `ADMIN_SETTINGS_WRITE` |
| `admin_audit_logs.py`, `admin_integrations.py`, `admin_auth.py` | journaux, intégrations, auth/MFA plateforme | `ADMIN_AUDIT_READ`, `ADMIN_INTEGRATION_READ`, session admin |

Routage IA inchangé (vérifié missions précédentes, `core/config.py`) : principal
`anthropic/claude-haiku-5-5`, secondaire `google/gemini-3.8-flash`. Aucune modification
en Phase 0.

## 4. RBAC réel (`backend/app/core/rbac.py`, `models/enums.py`)

- Rôles plateforme : `SUPER_ADMIN`, `ADMIN`, `SUPPORT` (enum `UserRole`) ; rôle marchand :
  `MERCHANT_OWNER` uniquement dans l’enum actuel — **pas** de rôles internes
  Manager/Collaborateur/Lecture seule au niveau `UserRole`. Les rôles internes du commerce
  devront être modélisés sans renommer les rôles plateforme (Lot B, décision à confirmer).
- 19 permissions plateforme `admin:*` (dashboard, user read/write, business, transaction,
  whatsapp, conversation, integration, audit, role manage, settings read/write, pii phone,
  subscription read/write, billing, content write, report, support manage).
- Permissions **non délégables** (Super Admin seul) : `ADMIN_ROLE_MANAGE`,
  `ADMIN_SETTINGS_WRITE`, `ADMIN_PII_PHONE_READ`, `ADMIN_CONVERSATION_READ`,
  `ADMIN_SUBSCRIPTION_WRITE`, `ADMIN_CONTENT_WRITE` — cohérent avec les écritures
  Super Admin auditées. Surcharge délégable via `RolePermissionOverride`
  (`models/admin.py`), jamais pour `MERCHANT_OWNER`.
- Frontend : `src/admin/lib/adminPermissions.js` affiche les rôles plateforme et adapte
  l’UI ; la protection réelle reste backend (`AdminProtectedRoute` + API).

## 5. Modèles et schémas réels

- Super Admin SQL : `SubscriptionPlan`, `BusinessSubscription`, `PlatformAnnouncement`
  (`admin_extra.py`, tables `subscription_plans`, `business_subscriptions`,
  `platform_announcements`) ; `PlatformSetting`, `RolePermissionOverride` (`admin.py`) ;
  `SupportTicket`, `SupportTicketComment` (`support.py`) ; `AuditLog` append-only
  (`audit.py`). Consommation IA : `ai_usage.py` (+ budgets 0031/0032, pricing 0037).
- Legacy JSON encore présent : clés `billing.plans` et `content.announcements` dans
  les réglages plateforme (`admin_platform_service.py`, `platform_settings_service.py`) —
  **double source** plans/annonces avec les tables SQL (voir §8).
- Marchand : `User`, `Business` (`merchant.py`), catalogue, finance, stock, conversations.

## 6. Migrations Alembic (vérifié en session)

- Sur HEAD (`fix/backup-script-versioning`) : `alembic heads` =
  `0039_subscription_active_uniqueness (head)` (scripts seuls, sans base) ; chaîne linéaire
  `0036 → 0037_ai_pricing_units → 0038_superadmin → 0039`.
- Sur `origin/dev` (`53fefa7`) : `0037_product_image_url` (enfant de `0036`, 2026-12-08),
  aucun 0038/0039. Sur `audit/business-memory` : `0037_business_memory_facts`
  (troisième enfant de `0036`).
- Inventaire lecture seule précédent (inchangé) : dev locale `0036`, démo `0030`,
  ad hoc vierges ; **aucune base distante inventoriée**.
- Conséquence : intégrer HEAD sur `origin/dev` sans rechaînage crée 2 heads.
  Options connues : **A1** rechaîner `0037_ai_pricing_units` après `0037_product_image_url`
  (prérequis recréé sur `origin/dev`, sortie de `0037_business_memory_facts` à décider) ;
  **B** migration de fusion (repointage `0038` = modification d’une migration du lot, à
  autoriser). **Décision humaine bloquante** — rien appliqué en Phase 0.

## 7. Tests présents (inventaire, non rejoués en Phase 0)

- Backend admin/superadmin : `test_admin_superadmin.py`, `test_admin_superadmin_hardening.py`,
  `test_admin_merchants*` (via supervision), `test_admin_support.py`, `test_admin_roles_settings.py`,
  `test_admin_dashboard.py`, `test_admin_whatsapp.py`, `test_admin_ai_usage.py`,
  `test_admin_b3_*` (audit/redaction, escalation, pii), `test_admin_b5/b6_*`, `test_admin_mfa.py`,
  `test_admin_auth.py`, `test_admin_migration.py`, `test_admin_bootstrap.py`,
  `test_audit_immutability.py`, `test_migrations_chain.py`, `test_admin_analytics.py`.
- IA/migrations : `test_ai_usage_service.py`, `test_ai_gateway.py`, `test_ai_budgets.py`,
  `test_otp_migration_0030.py`, `test_migration_0013/0014_*`.
- Frontend admin : 8 fichiers sous `src/admin/__tests__/` (api, baseUrl, dashboard,
  merchants, navigation, permissions, routes, session).
- Non suivis et donc hors périmètre commit : `test_audit_whatsapp_20261206.py`,
  `test_mission13_assistant_intelligence_recaps.py` (échecs LLM non configuré signalés avant).
- Suite complète et passe PostgreSQL jetable : **Lot I/G**, non rejouées en Phase 0.

## 8. Fonctionnalités : réel / incomplet / simulé / externe

| Zone | État réel vérifié |
|---|---|
| Console Super Admin (pages, API, RBAC, audit, MFA, révocation sessions) | **Réel** — implémenté et testé historiquement ; à revalider en Lot I |
| Plans/abonnements SQL | **Réel** — CRUD plans (PATCH partiel réel), abonnements `manual/trial/comp`, unicité actif (0039) ; **renouvellement/expiration automatiques non finalisés** (aucun job prouvé en audit) |
| Facturation / paiements | **Honnête, non configuré** — `provider_configured: False` partout (`admin_platform.py`, service, exports `not_configured`). Aucun PSP, aucun webhook paiement, **aucun paiement simulé présenté comme réussi**. Pages billing à aligner sur cet état (Lot D) |
| Annonces | **Double source** — legacy `content.announcements` (JSON réglages) + `PlatformAnnouncement` SQL ; frontend n’appelle que `/superadmin/*`. Source unique à choisir + migration données (décision humaine, Lot F) |
| Coûts IA | **Réel** — usage/tokens/coûts via `ai_usage` (0037 pricing), budgets/quotas, distinction coût estimé vs réel à documenter (Lot E) ; routage inchangé |
| WhatsApp monitoring | **Réel partiel** — statut/conversations gardés (`ADMIN_CONVERSATION_READ` pour le détail) ; latences/erreurs à compléter si sources disponibles (Lot E) |
| Support | **Réel** — tickets/commentaires SQL ; permissions d’écriture à aligner sur `ADMIN_SUPPORT_MANAGE` au lieu de `ADMIN_USER_WRITE` (écart relevé, Lot F) |
| Admin du commerce (membres, invitations, rôles internes, abonnement/quotas, historique) | **Absent/incomplet** — aucun endpoint membres/invitations ; rôles internes non modélisés. Cœur du Lot B |
| PostgreSQL `FOR UPDATE` créances | **Bug réel** — `get_receivable(..., for_update=True)` pose `with_for_update()` sur un `select` avec `joinedload` (jointure externe) : PostgreSQL refuse `FOR UPDATE` sur le côté nullable joint. Correction sûre indépendante des migrations : verrouiller uniquement la table cible (`with_for_update(of=...)`), sans supprimer la garantie. À appliquer en Lot G (lot indépendant) |
| Exports/rapports | **Réel** — CSV superadmin + exports plateforme, agrégats sans PII ; à sécuriser/aligner (Lot F) |
| Recherche globale | **Réel** — `GET /search` legacy + écrans ; périmètre permissions à revalider (Lot C) |

## 9. Risques

1. **Migrations** : 2 heads si intégration sans rechaînage ; bases distantes inconnues
   (A1 sûre seulement si aucune base persistante n’est déjà à `0037_ai_pricing_units`).
2. **Double source** plans/annonces : bascule incomplète = divergence silencieuse.
3. **PostgreSQL** : bug `FOR UPDATE` bloque les remboursements concurrents en production PG.
4. **Admin commerce absent** : risque de contournement par l’app marchande si les gardes
   membres ne sont pas centralisées backend.
5. **Facturation** : aucun PSP — ne jamais promettre de paiement réel tant qu’il n’est pas configuré.
6. **Régression** : ne pas commencer de lot dépendant de 0038/0039 sur `origin/dev` avant
   décision A1/B ; ne jamais supprimer de test pour verdir.

## 10. Plan de finalisation par lots

| Lot | Contenu | Dépendances / décisions |
|---|---|---|
| A | Audit + architecture (ce document, `ADMIN_ARCHITECTURE`, `SUPERADMIN_ARCHITECTURE`, `RBAC_MATRIX`, schémas) | En cours — livrable Phase 0 |
| B | Admin du commerce : dashboard commerce, membres/invitations, rôles internes, paramètres, abonnement/quotas, historique, dernier propriétaire protégé | Modèle rôles internes à confirmer (humain) ; réutiliser RBAC existant |
| C | Super Admin utilisateurs/organisations : recherche, suspension motivée, révocation sessions, détail commerce | Indépendant des migrations pour le code ; validation sur chaînes existantes |
| D | Plans/abonnements/facturation : cycle de vie (renouvellement/expiration observables), prix non rétroactifs, billing honnête « non configuré », architecture PSP future (pas d’intégration sans PSP) | PSP = décision/externes ; unicité 0039 déjà en place |
| E | IA & WhatsApp : coûts/alertes réels, monitoring | Routage figé ; pricing 0037 |
| F | Sécurité/audit/support/annonces : source unique annonces, alignement `ADMIN_SUPPORT_MANAGE`, exports | **Décision humaine** source unique + migration données legacy |
| G | Migrations & PostgreSQL : décision **A1/B**, rechaînage éventuel, `FOR UPDATE`, tests jetables upgrade/downgrade | **Décision humaine bloquante** (A1 vs B, sort `0037_business_memory_facts`, bases distantes) |
| H | Frontend/UX/responsive des pages complétées | Après B–F (pas de cosmétique avant fonctionnel) |
| I | Tests complets SQLite+PG jetable, revue indépendante, documentation finale (17 documents), verdict | Dernier ; verdict `READY FOR REVIEW` avant toute demande `READY FOR MERGE` |

### Terminable immédiatement (indépendant, sans décision métier)
- Correction `FOR UPDATE OF` (Lot G technique, sans migration).
- Documentation d’architecture réelle (Lot A, suite).
- Revue d’alignement des permissions support (Lot F technique) si confirmée par tests existants.

### Bloqué par décision humaine (arrêt du lot concerné uniquement)
- A1 vs B + sort de `0037_business_memory_facts` + inventaire distant (Lot G).
- PSP réel (Lot D) — rester « non configuré » d’ici là.
- Source unique des annonces (Lot F).
- Modèle des rôles internes du commerce (Lot B) : proposition recommandée = rôles
  d’**adhésion** par commerce (owner/admin/manager/collaborateur/lecture seule) portés par
  une table d’adhésion, sans toucher aux rôles plateforme — à valider.

## 11. Verdict Phase 0

**IN PROGRESS.** L’audit réel est établi : Super Admin plateforme largement implémenté et
sécurisé, Admin du commerce à construire, facturation honnêtement non configurée, bug
PostgreSQL `FOR UPDATE` à corriger, divergence Alembic 0037 en attente de décision A1/B.
Aucun verdict `READY FOR MERGE` n’est prononcé à ce stade.

## Lot B — exécuté (non commité, en attente de revue)

**Modèle** : adhésion par commerce (`business_memberships`) + invitations
(`business_invitations`). Rôles internes `owner/admin/manager/collaborator/
viewer` portés par l’adhésion, jamais par `User.role` global. Fondateur
(`Business.owner_user_id`) implicitement `owner`, backfill en migration 0040.
Migration `0040_business_memberships_invitations` chaînée après `0039` (tête
unique vérifiée par `test_migrations_chain`) — **à rechaîner si la décision
A1/B du Lot G modifie le graphe** ; aucune base persistante migrée.

**Permissions** (RBAC existant étendu) : `business:member:read` (tous rôles
actifs), `business:member:write` (owner/admin). Vérifiées côté backend sur
chaque endpoint ; isolation inter-commerce via `authorization_service`
(fondateur + adhésions actives).

**Endpoints** (`/api/business-team`, business résolu par `?business_id=`,
restriction au commerce demandé) : `GET /members`, `GET|POST /invitations`,
`POST /invitations/{id}/revoke`, `POST /invitations/accept|decline`,
`POST /members/{user_id}/role|suspend|reactivate|revoke|revoke-sessions`.

**Règles** : dernier `owner` actif protégé (409) sur rôle/suspension/
révocation ; auto-suspension/révocation interdites ; invitation jeton
`secrets.token_urlsafe(32)` stocké haché SHA-256, usage unique, expiration
7 jours, acceptation seulement si l’e-mail authentifié correspond ; doublon
pending vivant → 409 ; suspension/révocation révoquent les sessions du
membre (`auth_token_version++`) ; historique `AuditLog` réutilisé
(`action=business.member.*`, `resource_type=business_membership|business_invitation`).

**UI** : onglet « Équipe et accès » de `Settings.jsx` branché (liste
membres/rôles/statuts, invitation par lien `link_only` — **aucun e-mail
envoyé**, texte honnête, acceptation/refus par lien ou code collé, actions
avec confirmations, états chargement/vide/erreur). Client `businessTeamApi`
dans `src/lib/api.js`.

**Tests** (exit 0) : `test_business_team.py` (10) + `test_migrations_chain.py`
+ `test_phase4_p0_receivables.py` (correctif `FOR UPDATE` Phase 0) sur base
SQLite temporaire jetable ; `npm run build` exit 0.
**Migration 0040 prouvée en cycle complet** sur SQLite jetable : upgrade
`0039→0040` avec commerce semé → backfill fondateur `owner/active` vérifié
(`BACKFILL OK`) → downgrade `0040→0039` tables supprimées → re-upgrade
backfill à nouveau vérifié (`RE-UPGRADE BACKFILL OK`) ; base jetable
supprimée, aucune base persistante touchée. Limite restante : décision
A1/B Lot G toujours en attente et **rechaînage 0040 requis** si le graphe
change. Aucun commit, push, PR, merge ni déploiement.

## Lot C — exécuté (non commité, en attente de revue)

**Constat d’inventaire** : le backend Super Admin utilisateurs/organisations
était déjà largement réel et gardé ; le Lot C le prouve, le complète côté UI
et ne crée **aucun endpoint financier mutable**. Aucune vente, dépense ou
solde n’est modifiable par le Super Admin, en frontend comme en backend.

**Endpoints réutilisés tels quels** (vérifiés en tests, gardes existantes) :

| Endpoint | Garde | Preuve |
|---|---|---|
| `GET /api/admin/merchants?search=&status=&date_from=&date_to=&page=` | `ADMIN_USER_READ` | `test_admin_supervision`, `test_admin_lotc_organisations` (recherche filtrée, aucun champ secret) |
| `GET /api/admin/merchants/{id}`, `/security-events`, `/admin-actions` | `ADMIN_USER_READ` | fiche commerçant existante |
| `PATCH /api/admin/merchants/{id}/status` (motif ≥ 15 car. côté client, ≥ 3 backend) | `ADMIN_USER_WRITE` | suspension/réactivation auditées (`admin.merchant.status_changed`) |
| `POST /api/admin/superadmin/merchants/{id}/revoke-sessions` (motif requis) | `ADMIN_USER_WRITE` | jeton marchand invalidé (401 après), audit `admin.merchant.sessions_revoked` — **nouveau test Lot C** |
| `GET /api/admin/businesses`, `/{id}`, `/{id}/phone` (motif + `ADMIN_PII_PHONE_READ`) | `ADMIN_BUSINESS_READ` / PII dédiée | lectures inter-marchands prouvées |
| `GET /api/admin/superadmin/businesses/{id}` (détail onglets, téléphone masqué) | `ADMIN_BUSINESS_READ` | **fiche commerce Super Admin créée en Lot C** |
| `GET /api/admin/search?q=` (permission-aware) | collections selon permissions effectives | `test_global_search_permission_aware` |

Refus prouvés : marchand sur endpoints admin (401/403) ; rôle `support`
sans `admin:user:write` → 403 sur suspension et révocation, lecture commerce
conservée ; motif trop court → 422 (statut) / 400 (révocation).

**Frontend Lot C** (aucun nouvel endpoint backend) :
- `api.revokeMerchantSessions(userId, reason)` : motif strict
  `cleanMerchantReason` (≥ 15 caractères), `POST /superadmin/merchants/{id}/revoke-sessions`.
- Fiche commerçant (`AdminMerchantDetail.jsx`) : bouton « Révoquer les
  sessions » (garde `admin:user:write`) via `AdminReasonDialog` existant
  (motif + case de confirmation), conséquences explicitées, confirmation
  serveur affichée, historique rechargé. Aucun effet sur statut/mot de passe/données.
- Nouvelle page `AdminBusinessDetail.jsx` + route `businesses/:business_id`
  (permission `admin:business:read`, identifiant validé comme les autres
  fiches) : informations générales, propriétaire masqué, activité en compteurs,
  abonnements (montant du plan = assignation manuelle, jamais un encaissement),
  historique récent. **Strictement lecture seule**, note backend reprise
  (« Aucune transaction financière ne peut être modifiée »).
- Liste entreprises : nom et bouton « Détail » liés vers la fiche commerce.

**Tests** (exit 0, base SQLite jetable `/tmp`, aucune base persistante) :
backend `test_admin_lotc_organisations.py` (5 nouveaux) +
`test_admin_supervision.py` + `test_admin_superadmin.py` +
`test_business_team.py` (Lot B préservé, aucune régression) ; frontend
276/276 (2 nouveaux : client révocation, routage fiche commerce) ;
`npm run build` exit 0.

**Limites** : la fiche commerce ne montre que le propriétaire fondateur dans
`users` (réponse backend existante) — les membres Lot B d’un commerce ne sont
pas exposés au Super Admin à ce stade ; aucun envoi de notification au
marchand lors d’une suspension/révocation (effet = refus d’accès) ; décision
A1/B Lot G et rechaînage 0040 toujours en attente. Aucun commit, push, PR,
merge, déploiement ni migration persistante. Routage IA inchangé.

## Lot D — exécuté (non commité, en attente de revue)

**Constat d’inventaire** : backend plans/abonnements déjà réel (CRUD plans,
PATCH partiel versionné, assignation motif + audit `admin.subscription.assigned`,
`amount_xof` snapshoté à l’assignation, unicité actif 0039) et billing honnête
(`provider_configured: False`, `payments: []`). Écart confirmé : **aucun
cycle de vie observable** — un abonnement `active` dont `current_period_end`
est dépassée restait indéfiniment actif, sans renouvellement ni clôture.

**Ajouté (backend, `admin_superadmin.py`, gardes
`ADMIN_SUBSCRIPTION_WRITE` non délégable)** :
- État dérivé exposé dans `lifecycle` (liste, assignation, détail commerce) :
  `in_period | expired_pending | expired | closed | open_ended` +
  `expired` booléen + `ends_in_seconds`. **Aucune écriture paresseuse** : une
  lecture ne modifie jamais le statut stocké (prouvé par test).
- `POST /superadmin/subscriptions/{id}/close` : motif (≥3 backend, refus
  audité), `target_status ∈ {expired, cancelled, suspended}` (défaut
  `expired`), uniquement sur statut actif, audit `admin.subscription.closed`.
- `POST /superadmin/subscriptions/{id}/renew` : motif requis, uniquement sur
  statut actif, prolonge `current_period_end` (depuis la fin courante si
  future, sinon depuis maintenant ; durée selon la période du plan ou 30 j),
  **montant snapshoté inchangé**, audit `admin.subscription.renewed`
  (`price_source: subscription_snapshot`). Aucun paiement n’est impliqué.
- Billing : compteur dérivé `expired_pending` ajouté ; statut/message PSP
  inchangés (`not_configured`, montants assignés jamais encaissés).

**Prix non rétroactifs** : déjà vrai par construction (`amount_xof` +
`plan_snapshot_json` figés à l’assignation) ; désormais prouvé par test
(changement de prix du plan → abonnement existant inchangé).

**Frontend** : client `closeSuperadminSubscription` /
`renewSuperadminSubscription` (motif strict `cleanMerchantReason`) ;
`AdminSubscriptions.jsx` colonne Cycle + boutons Renouveler/Clôturer (garde
`admin:subscription:write`, dialogues `AdminReasonDialog`) ;
`AdminBilling.jsx` ligne « Périodes terminées à clôturer ». Aucune
présentation de paiement réussi ; « non configuré » conservé.

**Tests** (exit 0, SQLite jetable `/tmp`, aucune base persistante) :
backend `test_admin_lotd_subscriptions.py` (5 nouveaux) + superadmin +
Lot C + supervision + Lot B = 33 pass (0 F/E), sans régression ;
frontend 277/277 (1 nouveau client Lot D) ; `npm run build` exit 0.

**Limites** : aucun job d’expiration automatique (choix explicite : pas
d’effet de bord par lecture) — la clôture reste une action Super Admin
motivée ; aucun PSP (facturation toujours « non configurée ») ; renouvellement
manuel uniquement (pas de reconduction tacite) ; décision A1/B Lot G et
rechaînage 0040 toujours en attente. Aucun commit/push/PR/merge/déploiement/
migration persistante. Routage IA inchangé.

## Lot E — exécuté (non commité, en attente de revue)

**Constat d’inventaire** : backend IA admin déjà réel et honnête (usage tracé,
coûts estimé/réel distincts, aucun tarif inventé, aucun secret exposé, quotas
et budgets audités, routage figé Haiku principal / Gemini secondaire) et
monitoring WhatsApp réel (statut masqué, conversations gardées, lecture des
messages réservée à `ADMIN_CONVERSATION_READ` avec motif audité). Écarts
confirmés et comblés :

- **Alertes budgets absentes** : `budget_status` calculait warning/critical/
  exceeded mais `GET /ai-budgets` ne les exposait pas en alertes. Ajouté :
  tableau `alerts` dérivé du statut réel de chaque budget (aucune alerte
  inventée), affiché dans `AdminAI.jsx`.
- **Alerte plafond global illimité incohérente** : présente dans
  `GET /ai-quotas` (`unlimited_global_quota`) mais absente du résumé
  `GET /analytics/ai-usage`. Aligné : le résumé inclut désormais la même
  alerte dérivée des quotas courants.
- **WhatsApp trompeur** : le panneau affichait « Échecs récents » pour le
  **total** des messages en échec, alors que `webhook.recent_errors`
  (erreurs 24 h) n’était pas affiché. Corrigé : libellé « Échecs (total) » +
  ligne dédiée « Erreurs webhook (24 h) » dans `AdminWhatsAppStatus.jsx`.
  Aucun identifiant complet ni corps de message exposé par la route de statut.

**Aucun changement** : routage/modèles IA, secrets, transactions ou données
marchandes ; aucun coût estimé présenté comme réel, aucun montant inventé.

**Tests** (exit 0, SQLite jetable `/tmp`, aucune base persistante) :
backend `test_admin_lote_ai_whatsapp.py` (5 nouveaux) + `test_admin_ai_usage.py`
+ `test_admin_whatsapp.py` = 30 pass ; non-régression Lot E + Lot D + Lot C +
Lot B = 50 pass (0 F/E) ; frontend 277/277 ; `npm run build` exit 0.

**Limites** : alertes dérivées à la lecture (aucun job/notification ajouté) ;
le statut WhatsApp reste « configuré (non vérifié) » tant qu’aucun appel réel
n’est autorisé ; décision A1/B Lot G et rechaînage 0040 toujours en attente.
Aucun commit/push/PR/merge/déploiement/migration persistante.

## Lot F — inventaire : preuves brutes avant tout code

Greps exhaustifs resserrés (`src/`, `backend/app/`) + lecture ligne par ligne
+ baseline exécutée. Baseline (avant tout code Lot F, SQLite jetable
`/tmp/lotf_base.db`, `BIZ_TEST_DB_PATH`) :
`test_admin_support.py + test_admin_superadmin_hardening.py +
test_admin_superadmin.py` → **34 passés, exit 0** (`..........` 34 points).
HEAD confirmé `43f535e`, 22 fichiers modifiés Lots B–E préservés, aucun
fichier Lot F avant cette section.

### Axe annonces : double source confirmée, source legacy sans consommateur vivant prouvé ici

Preuve grep (sortie brute) :

- Legacy JSON : seuls `backend/app/services/admin_platform_service.py`
  (`ANNOUNCEMENTS_KEY = "content.announcements"`, `get_announcements`,
  `save_announcements`) et `backend/app/api/routes/admin_platform.py:117,125`
  (`GET|PUT /content/announcements`) apparaissent. **Zéro occurrence** de
  `content/announcements` côté `src/` (aucun client frontend).
- SQL : `src/admin/api/adminApi.js:568,570`
  (`superadminAnnouncements` + POST), `backend/app/api/routes/admin_superadmin.py:426,435`
  (`GET|POST /superadmin/announcements`, modèle `PlatformAnnouncement`).
  Tests actifs : `test_admin_superadmin.py:170,177`,
  `test_admin_superadmin_hardening.py:134,167,468,474`.
- Gardes lues ligne par ligne : SQL lecture `ADMIN_SUBSCRIPTION_READ`,
  création `ADMIN_CONTENT_WRITE` (non délégable), audit
  `admin.content.announcement_created` ; legacy lecture
  `ADMIN_SETTINGS_READ`, écriture `ADMIN_SETTINGS_WRITE` (non délégable),
  audit `admin.content.announcements_updated`. Aucun envoi externe (note des
  deux services).
- Égalité de payload : aucun test lu ne compare le payload legacy exact
  (`ADMIN_SETTINGS_READ/WRITE` requis ; un étiquetage additif
  `source: "legacy_json"` ne casse aucun consommateur prouvé ici).

**Décision Lot F (annonces)** : aucune bascule de source, aucune migration de
données legacy, aucune suppression de route — ces gestes exigent une décision
humaine explicite (Lot G). Seul geste sûr effectué : étiquetage additif
honnête `source` sur les deux lectures (`legacy_json` côté
`admin_platform_service.get_announcements`, `sql` côté
`GET /superadmin/announcements`) + note de dépréciation dans la note legacy.
**Limite explicite** : les bases distantes et d’éventuels consommateurs
externes (scripts, clients tiers) sont inconnus ; le grep prouve l’usage
zéro dans ce dépôt, pas l’absence de données legacy en production.

### Axe support : écart prouvé frontend + backend

Preuve grep (sortie brute) :

- Backend `backend/app/api/routes/admin_support.py` : lecture `ADMIN_USER_READ` ;
  `POST /tickets`, `PATCH /tickets/{id}`, `POST /tickets/{id}/comments`
  gardés `ADMIN_USER_WRITE`.
- RBAC `backend/app/core/rbac.py:69-94` : rôle `SUPPORT` = {`SUPPORT_CONTEXT_READ`,
  `ADMIN_DASHBOARD_READ`, `ADMIN_USER_READ`, `ADMIN_BUSINESS_READ`,
  `ADMIN_WHATSAPP_READ`, `ADMIN_INTEGRATION_READ`, `ADMIN_SUPPORT_MANAGE`} —
  **sans** `ADMIN_USER_WRITE`. Rôle `ADMIN` = {…, `ADMIN_USER_WRITE`,
  `ADMIN_REPORT_READ`, …} — **sans** `ADMIN_SUPPORT_MANAGE`.
  `ADMIN_SUPPORT_MANAGE` n’est porté que par `SUPPORT` et `SUPER_ADMIN`
  (= `ADMIN_PERMISSIONS`).
- Frontend `src/admin/pages/AdminSupport.jsx:20` :
  `canWrite = hasPermission('admin:user:write')` — les boutons créer/commenter/
  modifier sont masqués pour un agent `support` qui a pourtant la navigation
  (`adminNavigation.test.js:31`, `adminPermissions.js:28` :
  `admin:support:manage` = « Gestion du support »).
- Tests existants : `test_admin_support.py` prouve le cycle complet en Super
  Admin seul ; aucun test par rôle `SUPPORT`/`ADMIN` (angle mort).
- Mécanisme : `require_admin_permission` (`deps.py:277`) + `has_admin_permission`
  (`admin_permission_service.py:59-67`) consultent **une seule** permission via
  `effective_permissions` (base rôle + overrides délégables). `ADMIN_SUPPORT_MANAGE`
  est délégable (absente de `NON_DELEGABLE_PERMISSIONS`).

**Décision Lot F (support)** : intention prouvée par le code — la permission
`ADMIN_SUPPORT_MANAGE` existe, est libellée « Gestion du support » côté UI,
portée par le rôle `SUPPORT`, et absente d’`ADMIN` ; mais retirer le droit
tickets à `ADMIN` serait un retrait non prouvé comme voulu (aucun commentaire
métier tranchant). **Alignement sûr retenu (additif, aucun retrait)** :
les écritures tickets acceptent `ADMIN_SUPPORT_MANAGE` **ou**
`ADMIN_USER_WRITE` — `SUPER_ADMIN` inchangé (toutes permissions), `ADMIN`
conserve ses droits actuels, `SUPPORT` gagne enfin les écritures que sa
permission annonce, `MERCHANT_OWNER` reste refusé (401/403, aucune permission
admin dans `effective_permissions`). UI alignée : `canWrite` devient
`hasPermission('admin:support:manage') || hasPermission('admin:user:write')`.
Implémenté uniquement après matrice rouge prouvée (voir § Lot F — exécuté).
Aucun changement à `rbac.py` (matrice rôle inchangée).

### Axe exports : deux routes auditées, gardes différentes prouvées

Preuve grep + lecture ligne par ligne :

- `GET /api/admin/exports/report.csv` (`admin_platform.py:168`) : garde
  `ADMIN_DASHBOARD_READ`, même service `export_report_csv` (agrégats + sanitisation
  CSV `sanitize_csv_cell`), audit `admin.exports.report_downloaded`
  (`resource_id="overview_csv"`). **Aucun consommateur frontend** trouvé.
- `GET /api/admin/superadmin/exports/report.csv` (`admin_superadmin.py:556`) :
  garde `ADMIN_REPORT_READ`, même service, même audit. Consommateurs prouvés :
  `src/admin/api/adminApi.js:577 downloadSuperadminReport`, boutons dans
  `AdminReports.jsx:83` et `AdminDashboard.jsx:224`.
- RBAC : `ADMIN_REPORT_READ` porté par `ADMIN` et `SUPER_ADMIN` ; `SUPPORT`
  refusé (test hardening `test_support_cannot_read_subscriptions_or_billing`).
  `ADMIN_DASHBOARD_READ` est porté aussi par `SUPPORT` : la route plateforme
  donne donc l’export agrégé à `SUPPORT` alors que la route Super Admin le refuse.

**Décision Lot F (exports)** : incohérence prouvée sans justification dans le
code. La route sans consommateur (`/api/admin/exports/report.csv`, garde
`ADMIN_DASHBOARD_READ`) est alignée sur la garde de la route consommée
(`ADMIN_REPORT_READ`) — alignement additif de sécurité (aucun consommateur à
casser prouvé par grep ; `SUPPORT` perd l’accès à un export qu’il n’a pas via
la route principale). Aucune nouvelle route. Même contenu, même audit.

### Preuves manquantes restantes (explicites, non comblées en Lot F)

- Bases distantes / consommateurs externes annonces legacy : inconnus →
  bascule source unique = décision humaine Lot G (NO-GO Lot F).
- Intention métier de retirer `admin:user:write` tickets à `ADMIN` : non
  prouvée → retrait non appliqué en Lot F (question Lot G).
- Décision migrations A1/B et sort de `0037_business_memory_facts` : toujours
  en attente Lot G ; rechaînage éventuel de la 0040 Lot B selon le graphe retenu.

## Lot F — exécuté (non commité, en attente de revue)

**Ordre respecté** : preuves brutes ci-dessus → baseline verte (34 pass) →
matrice Lot F rouge prouvée avant changement
(`/tmp/lotf_red.db`, exit 1 : SUPPORT `POST /tickets` → 403 « Permission
 denied » ; annonces SQL sans clé `source` → `KeyError` ; export plateforme
SUPPORT → 200 au lieu de 403) → code additif → matrice verte →
non-régression → relecture du diff Lot F ligne par ligne.

**Support** : nouveau `require_admin_any_permission` dans `deps.py`
(refus toujours audité `admin.rbac.denied`) ; les trois écritures tickets
(`POST`, `PATCH`, `POST .../comments` dans `admin_support.py`) acceptent
désormais `admin:support:manage` **ou** `admin:user:write` ; UI
`AdminSupport.jsx` alignée (`canWrite` sur les deux permissions).
Matrice prouvée par `test_admin_lotf_...` : SUPER_ADMIN/ADMIN inchangés
(cycle complet), SUPPORT crée/commente/met à jour (avant : 403),
marchand/anonyme refusés (401/403) en lecture comme en écriture.
`rbac.py` non modifié (aucun rôle ne perd ni ne gagne de permission globale).

**Audit commentaire (ajout repris, même lot)** : `POST .../comments` était
la seule écriture ticket sans `record_audit` (création/mise à jour déjà
auditées) ; elle journalise désormais `admin.support.comment_added`
(`resource_type=support_ticket`, `resource_id=<ticket>`, métadonnées
`{ticket_id}` uniquement — jamais le corps du commentaire), dans la même
transaction. Prouvé par `test_admin_lotf_comment_audit.py` (2 tests) :
commentaire SUPPORT et ADMIN audité sans le corps dans `metadata_json`,
tentative marchand refusée (401/403) sans écriture auditable.

**Annonces** : étiquetage additif seulement — `source: "sql"` sur
`GET /superadmin/announcements`, `source: "legacy_json"` + note de
 dépréciation sur la lecture legacy (`admin_platform_service.get_announcements`).
Aucune bascule, aucune migration de données, aucune suppression de route :
la source unique reste une décision humaine Lot G (bases distantes inconnues).
Gardes prouvées inchangées (SUPPORT/marchand refusés des deux côtés).

**Exports** : `GET /api/admin/exports/report.csv` aligné sur
`ADMIN_REPORT_READ` (garde de la route consommée
`/superadmin/exports/report.csv`) ; SUPPORT désormais refusé des deux côtés,
ADMIN/SUPER_ADMIN conservent l’accès, contenu agrégé sans PII (BOM + aucun
`@example.com`/`hashed_password`), audit `admin.exports.report_downloaded`
inchangé.

**Tests** (exit 0, SQLite jetable `/tmp`, aucune base persistante) :
matrice Lot F `test_admin_lotf_support_announcements_exports.py` (3 nouveaux)
verte après rouge prouvé ; non-régression backend (Lot F + support +
hardening + superadmin + Lots C/D/E + Lot B) = 62 pass (0 F/E) ;
frontend 277/277 ; `npm run build` exit 0.

**Re-vérification à la reprise** (avant verdict) : cible Lot F + audit
commentaire = 5/5 pass exit 0 (`/tmp/biz_lotf.db`) ; non-régression par
tranches avec résumé propre exit 0 — Lot F/support/hardening 30 pass,
C/D 10 pass, E + AI usage/WhatsApp + Lot B 40 pass, superadmin 9 pass
(bases jetables `/tmp/biz_lotf_*.db`, supprimées) ; frontend 277/277 ;
`npm run build` exit 0. Un run combiné large a atteint 100 % d'affichage
sans résumé (timeout outil) : aucun échec affiché, mais seul le résumé
propre fait foi — d'où les tranches ci-dessus.

**Limites** : retrait éventuel des écritures tickets au rôle `ADMIN` non
tranché (décision Lot G) ; source unique annonces/plans SQL vs JSON non
tranchée (décision Lot G, ne pas migrer sans inventaire distant) ; décision
A1/B Lot G et rechaînage 0040 toujours en attente. Aucun commit/push/PR/
merge/déploiement/migration persistante. Routage IA, secrets, transactions
et données marchandes inchangés.

**Verdict Lot F** : `READY FOR REVIEW` — pas `READY FOR MERGE` (décisions
humaines Lot G et bases distantes toujours en suspens).
---

## Lot G — Décision annonces : source unique (recommandation à confirmer par humain)

*Date : 2026-12-10. Périmètre de cette section : décision + plan seulement.
Aucune donnée, aucun code, aucune route n'a été modifié pour cette décision
(inventaire par lecture de code uniquement ; bases distantes non lues).*

### Décision recommandée

**Source unique des annonces = SQL `PlatformAnnouncement`**
(table `platform_announcements`, `GET|POST /superadmin/announcements`).
La source legacy JSON (`PlatformSetting["content.announcements"]`,
`GET|PUT /content/announcements`) est dépréciée, puis retirée (code) après
migration des données et observation — en commits séparés des autres lots.

### Pourquoi SQL

- **L'UI admin est déjà dessus** : `src/admin/api/adminApi.js`
  (`superadminAnnouncements`, GET+POST `/api/admin/superadmin/announcements`)
  et `src/admin/pages/AdminContent.jsx`. Grep `src/` : **zéro** appel à
  `/content/announcements`.
- **Table typée et indexée** : `backend/app/models/admin_extra.py`
  (`title`, `body`, `kind`, `target`, `status` indexé, `created_by_user_id`,
  `published_at`, `created_at`/`updated_at`) ; table créée par la migration
  `0038` déjà chaînée. Audit **par annonce**
  (`admin.content.announcement_created`, `resource_id` = id de l'annonce).
- **Robustesse d'écriture** : création unitaire (`POST`, 201). La voie legacy
  remplace la **liste entière** à chaque `PUT` (risque d'écrasement entre
  éditeurs, plafond silencieux de 100 items dans `save_announcements`),
  sans identité ni audit par item.
- **Schéma legacy déjà aligné sur SQL** : `get_announcements`/
  `save_announcements` (`admin_platform_service.py`) normalisent vers les
  mêmes champs/valeurs (`kind` ∈ info/warning/maintenance/success,
  `status` ∈ draft/published/archived, `title` ≤ 120, `body` ≤ 2000). La
  migration legacy → SQL est donc un mapping presque 1:1, sans avantage
  fonctionnel à conserver le JSON.

### Pourquoi pas le JSON comme source unique

Aucun consommateur actuel ne lit la voie legacy ; elle sert uniquement des
appels API directs hypothétiques (anciens écrans/scripts, non observables
dans le repo). La garder comme source unique imposerait de reconstruire
identité stable, audit par item et concurrence d'écriture sur une clé de
réglages générique partagée avec d'autres paramètres — travail sans
bénéfice, alors que la table SQL existe déjà et est éprouvée (tests
`test_admin_superadmin.py`, `test_admin_superadmin_hardening.py`, Lot F).

### État des deux sources (vérifié dans le code courant)

| | SQL (retenue) | Legacy JSON (dépréciée) |
|---|---|---|
| Stockage | `platform_announcements` (`admin_extra.py:132`, migration `0038`) | `PlatformSetting` clé `content.announcements` (liste JSON) |
| Lecture | `GET /superadmin/announcements` (`admin_superadmin.py:426`), garde `ADMIN_SUBSCRIPTION_READ` | `GET /content/announcements` (`admin_platform.py:117`), garde `ADMIN_SETTINGS_READ` |
| Écriture | `POST` unitaire 201 (`:435`), garde `ADMIN_CONTENT_WRITE` (non délégable), audit par annonce | `PUT` liste entière (`:125`), garde `ADMIN_SETTINGS_WRITE` (non délégable), audit avec `count` seul |
| Consommateur UI | Oui (`AdminContent.jsx` via `adminApi.js`) | Aucun (grep `src/` vide) |
| Fan-out | **Aucun** (grep `PlatformAnnouncement` dans `backend/app/services` = 0 ; annonce = stockage seul, aucun envoi WhatsApp/SMS/email) | **Aucun** (même constat) |
| Registre réglages | — | `platform_settings_service.py` : clé autorisée `list`, scope `runtime`, défaut `[]`, cache 30 s |

> Point d'attention préexistant, **hors périmètre de cette décision** :
> la lecture SQL des annonces est gardée par `ADMIN_SUBSCRIPTION_READ`
> alors que l'écriture l'est par `ADMIN_CONTENT_WRITE`. Alignement éventuel
> = lot RBAC séparé, à trancher avec le retrait de `admin:user:write` sur
> les tickets (autre question Lot G ouverte).

### Inconnues à lever avant toute exécution (données distantes non lues ici)

1. **Contenu réel** de `content.announcements` sur chaque base persistante
   concernée : vide ou non-empty ? items publiés ? `target` > 40 car.
   (ancienne troncature legacy) ? ids non-uuid/dupliqués ? `created_at`
   invalides/absents ?
2. **Consommateurs externes** éventuels des routes legacy (scripts,
   anciens écrans, intégrateurs) : invisibles depuis le repo ; seuls les
   logs d'accès de la base/du service peuvent les prouver.

Tant que ces deux points ne sont pas inventoriés sur la base concernée,
**aucune bascule ne doit être exécutée**.

### Mapping de migration legacy → SQL (à appliquer par le script, § Phase 3)

- `title` / `body` : tels quels ; si dépassement 120/2000 détecté →
  écart bloquant en dry-run (aucune troncature silencieuse).
- `kind` : whitelist sinon `info` (comportement actuel de `save`).
- `status` : whitelist sinon `draft` ; `published_at` préservé si ISO
  valide, sinon écart bloquant si `status=published`.
- `target` : conservé tel quel (legacy ≤ 40 < limite SQL 64, aucune
  troncature nécessaire).
- `created_at` : **préservé explicitement** (insert avec valeur ; ne pas
  laisser le défaut `utcnow`, sinon le tri UI change). `updated_at`
  = `created_at` à la migration.
- `id` legacy non-uuid : nouvel uuid SQL attribué ; correspondance
  `legacy_id → sql_id` consignée dans le **rapport du run** (export
  horodaté conservé avec le backup). Pas de nouvelle colonne sans
  migration Alembic dédiée — non recommandée ici : la clé JSON reste
  intacte jusqu'au retrait (Phase 5), ce qui conserve la traçabilité.
- `created_by_user_id` : `null` (ne pas inventer d'utilisateur).
- **Idempotence** : rejouable sans doublon si interruption — contrôle
  d'existence avant insert sur `(title, created_at, published_at)`,
  correspondance tracée dans le rapport.

### Plan en phases (chaque phase = autorisation séparée ; rien n'est exécuté par cette décision)

- **Phase 0 — Autorisation + inventaire lecture seule.** Sur base
  concernée, avec autorisation explicite : comptages et exports
  (hashés) des deux sources ; lecture humaine des écarts
  (inconnues ci-dessus). *Aucune écriture.*
- **Phase 1 — Backup vérifié.** Dump de la clé `content.announcements`
  + de la table `platform_announcements` ; restauration testée sur une
  base jetable. Export conservé ≥ 30 jours.
- **Phase 2 — Gel des écritures legacy (code, commit séparé).**
  `PUT /content/announcements` → `410` (ou lecture seule) ; l'UI est
  inchangée (déjà sur SQL). Journaliser le gel (audit).
- **Phase 3 — Dry-run (zéro écriture persistante).** Script de migration
  exécuté sur copie/base jetable : rapport ligne-par-ligne des écarts
  selon le mapping ci-dessus. Critères *go* : 0 écart bloquant, comptes
  concordants, dates valides.
- **Phase 4 — Exécution (autorisation écrite séparée, fenêtre annoncée).**
  Transaction unique (rollback possible), script idempotent ; clé JSON
  **non modifiée/supprimée**. Re-vérification : comptes SQL vs rapport,
  `GET /superadmin/announcements`, UI AdminContent fonctionnelle.
- **Phase 5 — Observation puis retrait du code (commit séparé, ultérieur).**
  Après ≥ 1 cycle d'exploitation sans accès legacy observé (logs) et
  backup toujours conservé : retirer routes legacy, `get/save_announcements`,
  `ANNOUNCEMENTS_KEY` et la clé du registre/défauts
  `platform_settings_service.py` ; tests adaptés (whitelist des réglages,
  étiquettes Lot F remplacées par le comportement choisi 404/410).
  Suppression éventuelle de la ligne `PlatformSetting` seulement après
  preuve — jamais dans le même commit que la migration de données.

**Rollback** : jusqu'à la Phase 5, la clé JSON est intacte (filet de
sécurité) ; rollback = restauration du backup ou suppression des lignes
migrées par ids du rapport, + réouverture des écritures legacy par revert
du commit de gel. Hors rollback : aucun effet externe (aucun fan-out).

**Non-objectifs** : aucun envoi externe créé (les annonces restent du
stockage seul) ; aucun changement d'UI ; aucun changement de permissions ;
les plans legacy (`billing.plans`) relèvent d'une décision distincte —
même pattern, mais **non migrés/supprimés par ricochet** dans ce plan.

**Go/No-Go avant Phase 4** : autorisation explicite d'exécution sur les
données **+** inventaire Phase 0 relu par un humain **+** backup restauré
et testé **+** dry-run à 0 écart bloquant **+** fenêtre annoncée **+**
rollback prêt. Sans ces six éléments : **No-Go**.

**État après cette section** : décision rédigée (documentation seule) ;
aucune bascule exécutée, aucune donnée lue/modifiée, aucun code touché.

---

## Mission maître — lots A, E, I (exécutés, non commités, en attente de revue)

*Ajouté après les lots B–F ci-dessus. Aucun commit, push, merge,
déploiement ni migration sur base persistante. Bases de test
SQLite jetables sous `/tmp` uniquement (`BIZ_TEST_DB_PATH`), supprimées
après chaque run ; `backend/data/bizsense.db` jamais pointée.
Routage IA inchangé (principal Haiku, secondaire Gemini) ; aucun tarif
inventé ; D1/D4/D5, `sales_gross - returns = sales_net` et la correction
PostgreSQL `with_for_update` de `receivable_service.py` intacts.*

### Lot A — sécurité Super Admin

**A1 — Garde « dernier Super Admin » sérialisée.**
`lock_super_admin_guard` dans `admin_permission_service.py` :
`pg_advisory_xact_lock(727272)` transactionnel sur PostgreSQL ;
`SELECT ... WITH FOR UPDATE` explicite sur SQLite. Appelé avant chaque
`count_active_super_admins` dans `update_admin` (rétrogradation sortante
et désactivation) — seul chemin de désactivation/rétrogradation d’un
Super Admin trouvé (`admin_merchants` reste gardé `MERCHANT_OWNER`, le
reset MFA ne désactive pas). Le garde compteur est conservé en défense
en profondeur.

**A2 — E-mails en clair retirés des métadonnées d’audit.** Suppression
dans `create_admin` et `bootstrap_super_admin` (`resource_id` = id du
compte suffit) ; défense en profondeur dans `audit_redaction.py` (clé
`email` sensible ; masquage `local[:1]***@domaine` des e-mails en valeur
libre imbriquée, à la lecture seulement). Historique d’audit jamais
réécrit.

**§10 support** : `_validate_business` / `_validate_assignee` sur les
tickets (commerce inexistant → 400 ; assigné marchand ou inactif → 400).

**§11 motif rôles** : champs `reason` optionnels bornés
(`CreateAdminRequest`, `UpdateAdminRequest`, `PermissionOverrideRequest`)
transmis par `AdminRoles.jsx` et journalisés en métadonnées d’audit —
y compris, depuis ce tour, l’audit d’override `admin.role.permission_changed`
(`reason` passé au service `set_role_permission`, prouvé par test).

**Preuves fraîches ce tour** : `test_admin_lot_a_security.py` (8 tests,
dont `test_permission_override_reason_is_audited`) +
`test_admin_roles_settings.py` = **14 pass, EXIT:0** (`/tmp/biz_lotova.db`,
supprimée). Limite assumée : test de concurrence PostgreSQL réel non
exécutable ici (aucune base PG dans l’environnement) ; chemin advisory
codé et relu, prouvé sur SQLite deux sessions + rollback seulement.

### Lot E (mission maître) — annonces SQL éditables

`PATCH /superadmin/announcements/{id}` ajouté : mise à jour partielle
(`model_fields_set`), `kind`/`status` hors whitelist refusés,
`published_at` posé/retiré selon le statut, audit
`admin.content.announcement_updated` **sans corps d’annonce**. Garde
`admin:content:write` (non délégable). Client
`updateSuperadminAnnouncement` et boutons Publier/Archiver (garde
`canWrite`) dans `AdminContent.jsx`.

**Preuve** : `test_admin_lot_e_announcements.py` (3 tests) EXIT:0
(cycle publier/dépublier/republier, refus invalides, garde RBAC).
Aucune donnée legacy JSON lue, migrée ni supprimée : la décision Lot G
ci-dessus reste la voie d’exécution (Phases 0–5, autorisations séparées).

### Lot I — notifications commerce + prix IA

**Notifications (§7)** : `PUT /notifications/preferences` exige
`FINANCE_WRITE` — garde globale plateforme **et** contrôle d’adhésion
`has_membership_permission(FINANCE_WRITE)` sur le commerce résolu
(paramètre `business_id` ajouté à la route, résolu côté serveur).
La lecture (`GET`) reste en `FINANCE_READ`. Prouvé par le flux réel
Lot B : un membre `viewer` accepté par invitation lit (GET) mais est
refusé 403 en PUT ; le fondateur (owner implicite) passe en PUT.

**Prix IA (§13)** : `GET/PUT /api/admin/ai-prices` bouclés côté backend
et UI (`AdminAI.jsx`, section Tarifs, garde `admin:settings:write`,
formulaire sans aucun prix pré-rempli). Publication versionnée auditée
(`admin.ai_price.published`) ; sans grille publiée, la liste est vide et
la note indique « coût estimé indisponible » — jamais de tarif inventé.
Écriture réservée au SUPER_ADMIN (`admin:settings:write` non délégable),
prouvée par test (rôle `admin` refusé 403).

**Preuve** : `test_admin_lot_i_notif_prices.py` (2 tests) EXIT:0.

### §§12–13 frontend (vérifié ce tour)

- `AdminSettings.jsx` consomme `read_only_keys` du backend
  (`platform_settings_service.READ_ONLY_KEYS = {terms.version}`) : plus
  de bouton Modifier sur `terms.version`, mention « Lecture seule ».
- `AdminRoles.jsx` transmet `reason` (create/update/override).
- `AdminAI.jsx` : section Tarifs ci-dessus.

**Preuves fraîches ce tour** : `npm test` = **277/277 pass EXIT:0**,
`npm run build` EXIT:0. `git diff --check` EXIT:0.

### Lots C/D/J/K/L/M/N (mission maître) — tri par preuves, aucun écart nouveau prouvé

Vérification par grep/read ce tour (édition seulement si preuve) :
- Santé : `GET /health` + `GET /health/ready` présents
  (`backend/app/api/routes/health.py`, readiness base avec
  court-circuit) — pas d’écart prouvé.
- Recherche globale : `AdminGlobalSearch.jsx` + client
  `GET /api/admin/search` permission-aware (Lot C, test existant) —
  pas d’écart prouvé.
- Settings plateforme : `read_only_keys` backend→frontend cohérent
  (§12) — pas d’écart prouvé.
- Navigation/UX admin : aucun `TODO/FIXME/à implémenter` sous
  `src/admin` ; gardes boutons `canWrite` présents — pas d’écart prouvé.

Aucune édition cosmétique ni mapping inventé : seuls les écarts prouvés
(A1/A2/§10/§11, annonces E, notifications I, prix IA) ont été touchés.

### Non-régression complète du périmètre admin (preuves fraîches ce tour)

| Tranche | Résultat |
|---|---|
| Lot A + rôles/settings (`test_admin_lot_a_security`, `test_admin_roles_settings`) | 14 pass, EXIT:0 |
| Lot B + C + D (`test_business_team`, `test_admin_lotc_organisations`, `test_admin_lotd_subscriptions`) | 20 pass, EXIT:0 |
| Lot E + F + support (`test_admin_lote_ai_whatsapp`, `test_admin_lotf_*`, `test_admin_support`) | 12 pass, EXIT:0 |
| Super Admin + hardening + audit redaction + annonces E + Lot I | 40 pass, EXIT:0 |
| Frontend | 277/277 pass + build EXIT:0 |
| `git diff --check` | EXIT:0 |

Bases jetables `/tmp/biz_lotov*.db` supprimées après chaque run.

### Limites externes assumées (inchangées, bloquantes pour merge/production)

1. **Lot G données** : décision humaine migrations (A1 vs B, sort de
   `0037_business_memory_facts`, bases distantes inconnues) ; `0040` à
   rechaîner si le graphe change.
2. **Annonces legacy→SQL** : Phase 0 non autorisée ; plan Phases 0–5
   ci-dessus, exécution interdite sans autorisations séparées.
3. **PSP réel absent** : facturation `provider_configured: False` /
   « Paiement non configuré » ; aucun paiement simulé.
4. **E-mail d’invitation inexistant** : lien seul (Lot B, honnête).
5. **PostgreSQL réel** : concurrence Lot A prouvée sur SQLite seulement
   (advisory codé/relu) ; aucune passe PG jetable rejouée ce tour.
6. Retrait éventuel de `admin:user:write` sur écritures tickets pour
   `ADMIN` : non prouvé voulu (OR additif conservé).

**Verdict mission maître** : `READY FOR REVIEW` — pas `READY FOR MERGE`
ni production tant que Lot G données et PostgreSQL réel restent pendants.
Aucun commit, push, merge, déploiement ni migration persistante.

---

## Reprise finale autorisée (backend A/§7, UI, tests A/E/I, documentation)

Périmètre exécuté sans commit/push/merge/rebase/déploiement, sans suite
PostgreSQL jetable et sans aucune opération Lot G (aucun inventaire de base
persistante, aucune migration d'annonces, aucune modification de
`content.announcements`, aucun gel de route legacy).

### Écart prouvé et corrigé ce tour

`src/admin/pages/AdminRoles.jsx` envoyait déjà
`reason: form.reason?.trim() || null` pour les actions créer un compte et
définir une dérogation, mais les dialogues correspondants n'exposaient aucun
champ motif (seuls modifier/révoquer en avaient un) : le motif create/override
était donc toujours `null` depuis l'UI. Ajout de deux textareas
« Motif (optionnel) » (`maxLength=500`) dans les dialogues créer et
dérogation. Le backend reste l'autorité : `_clean_reason` borne/nettoie à
500 caractères et accepte `None`.

Aucun écart backend prouvé ce tour dans
`admin_permission_service.py`, `admin_roles.py` ou `intelligence.py` (§7) :
aucun fichier backend ni aucun autre fichier UI n'a été modifié pendant cette
reprise.

### Preuves fraîches de cette reprise

| Tranche | Commande/résultat |
|---|---|
| Lot A + rôles/settings | `test_admin_lot_a_security.py` + `test_admin_roles_settings.py` : 14 pass, EXIT:0 (`/tmp/biz_fin_a.db`, supprimée) |
| Lot E annonces + F annonces/exports | `test_admin_lot_e_announcements.py` + `test_admin_lotf_support_announcements_exports.py` : 6 pass, EXIT:0 (`/tmp/biz_fin_e.db`, supprimée) |
| Lot I notifications/prix | `test_admin_lot_i_notif_prices.py` : 2 pass, EXIT:0 (`/tmp/biz_fin_i.db`, supprimée) |
| Frontend | `npm test` : 277/277 EXIT:0 ; `npm run build` EXIT:0 |
| Hygiène | `git diff --check` EXIT:0 |

Limites inchangées : suite PostgreSQL jetable non lancée (interdite ce tour) ;
concurrence Lot A prouvée sur SQLite seulement ; Lot G toujours bloqué par
décision humaine (A1 vs B, sort de `0037_business_memory_facts`, inventaire
annonces Phase 0 non autorisé). Verdict inchangé : `READY FOR REVIEW`, pas
`READY FOR MERGE`.

---

## Validation PostgreSQL jetable — Admin/Super Admin (autorisation distincte)

Instance entierement jetable creee pour cette mission : `initdb` sous
`/tmp/biz_pg_val/data` (superuser `bizval`, locale C), serveur demarre sur
`127.0.0.1:54329` (socket `/tmp/biz_pg_val/run`), base `bizsense_val` creee
vide (0 table publique avant migration). Aucune connexion Neon/Render ni
base reelle ; `backend/data/bizsense.db` jamais pointe. Cluster systeme
5432 intact et non touche. Branche inchangee :
`fix/backup-script-versioning` @ `43f535e`.

### Migrations sur la base jetable

| Operation | Commande | Resultat |
|---|---|---|
| Graphe | `.venv/bin/alembic heads` | `0040_business_memberships_invitations (head)` unique, EXIT:0 |
| Upgrade complet | `DATABASE_URL=postgresql+psycopg://bizval@127.0.0.1:54329/bizsense_val alembic upgrade head` | 0001→0040, EXIT:0 |
| Downgrade 0040 | `alembic downgrade 0039_subscription_active_uniqueness` | EXIT:0 ; `business_memberships` absente, version 0039 |
| Re-upgrade | `alembic upgrade head` | EXIT:0 ; `business_memberships` presente, version 0040 |

Aucun conflit de graphe observe sur ce HEAD (chaine lineaire 0001→0040).
Decision A1/B du Lot G non tranchee ici ; `0040` suppose la chaine HEAD
actuelle (0039 comme parent) et devra etre rechaine si le graphe change.

### Concurrence A1 — deux sessions PostgreSQL independantes

Script temporaire hors depot `/tmp/biz_pg_val/run_pg_concurrency.py`
(supprime avec l'instance) : deux threads avec barriere demarrent
simultanement, chacun sur sa propre `Session` independante, chacun tente
de desactiver un Super Admin different ; le premier tient
`pg_advisory_xact_lock(727272)` 1,2 s (evenement confirme) pendant que le
second attend sur le verrou, puis re-compte dans sa transaction.

Resultat frais : `B -> ALLOWED (others=1)`, `A -> REFUSED_409_LAST
(others=0)` ; 1 Super Admin actif restant ; `CONCURRENCY_VERDICT: PASS`,
EXIT:0. Le verrou advisory transactionnel serialise reellement les deux
comptages sur PostgreSQL 18.7 — preuve distincte des tests SQLite.

### Rollback / erreurs / permissions (PostgreSQL)

Script temporaire `/tmp/biz_pg_val/run_pg_rollback_perm.py` :

- Rollback explicite apres `flush` d'une desactivation : `is_active`
  restaure a `True` apres rollback — PASS.
- Violation d'unicite e-mail : `IntegrityError` levee, rollback, comptage
  `users` inchange (4→4) — PASS.
- Permissions effectives via `effective_permissions(db, role)` /
  `has_admin_permission` : SUPER_ADMIN = `admin:role:manage` +
  `admin:settings:write` ; ADMIN = ni l'un ni l'autre — PASS.

Premier run de ce script : FAIL uniquement en raison d'une signature
supposee incorrecte dans le script (`effective_permissions(user)` au lieu
de `(db, role)`) ; corrige dans le script temporaire, application intacte.

### Lots A/E/I sur PostgreSQL

`BIZ_TEST_USE_POSTGRES=1 BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://bizval@127.0.0.1:54329/bizsense_val .venv/bin/python -m pytest app/tests/test_admin_lot_a_security.py app/tests/test_admin_roles_settings.py app/tests/test_admin_lot_e_announcements.py app/tests/test_admin_lot_i_notif_prices.py -v`

Resultat : **19 passed, EXIT:0** (94,71 s) sur la base jetable migree.
Aucune modification de code applicatif pendant cette validation ; seuls
les scripts temporaires hors depot ont ete crees puis supprimes.

### Statut Lot A1 apres validation PG

**A1 VALIDE sur PostgreSQL reel (instance jetable)** : contention a deux
sessions avec barriere, refus de la seconde operation, rollback et
erreur transactionnelle propres. Limite restante : instance locale mono-
noeuud locale (pas de PgBouncer/multi-instance, pas de Neon) ; la
serialisation advisory est transactionnelle cote serveur et independante
du pool applicatif.

### Destruction

Apres verification (base `bizsense_val`, `data_directory=
/tmp/biz_pg_val/data`, donnees uniquement issues de cette mission :
migrations + lignes de test), instance arretee (`pg_ctl stop`) et
`/tmp/biz_pg_val` supprime. Aucune ressource distante touchee.
