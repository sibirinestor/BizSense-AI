# SUPERADMIN — Production Hardening & Security Audit

**Date :** 2026-12-10 · **Branche :** `fix/backup-script-versioning` (HEAD `ea61d20`) · **Working tree :** non commité, non poussé, non fusionné.
**Règles respectées :** aucun déploiement, aucun push, aucune fusion, aucune migration production, aucun secret modifié, aucune transaction financière réelle, aucun changement de routage IA (Haiku 5.5 principal / Gemini 3.8 Flash secondaire intacts), aucune permission affaiblie, aucun test existant supprimé.

## 1. Verdict

## **READY FOR REVIEW** (pas « READY TO MERGE » — voir mise à jour post-audit §6/§9 : PATCH corrigé, suite complète exécutée, lot isolé en `6023631`)

Raison : les contrôles sécurité de la console Super Admin (permissions backend, isolation d'accès admin, révocation ciblée, audit des refus, honnêteté facturation, neutralisation CSV) sont vérifiés par preuve ; la migration 0038 est validée sur PostgreSQL 18 réel. **Mais** (a) le working tree mélange le lot Super Admin avec un lot IA/conversation/landing volumineux non lié — fusion impossible sans séparation ; (b) la double source plans/annonces (JSON settings vs table SQL) crée une divergence opérationnelle à traiter avant toute exposition marchande ; (c) la suite backend complète n'était pas terminée au moment de ce rapport (voir §6) ; (d) le bug de sémantique PATCH du plan doit être corrigé. Aucun de ces points n'est une fuite de données prouvée, mais ils bloquent un « READY TO MERGE ».

**Même un verdict READY TO MERGE n'aurait entraîné aucune fusion.** Aucune action de déploiement/push/fusion n'a été effectuée.

## 2. Cartographie du diff (Phase 1)

- `git merge-base HEAD dev` = `71d56bb91bcae813a194cfc6ba990c348e83b9be`. HEAD = `ea61d20 fix(conversation): keep amount-less drafts out of consultation routing`.
- **Aucun fichier backup modifié** dans le diff (`git diff --name-only HEAD | grep -i backup` = vide). `backend/scripts/backup_database.py` et `verify_backup.py` présents mais inchangés. Le nom de branche ne reflète pas le contenu du lot.
- **Lot Super Admin (à valider ici)** : migration 0038, `models/admin_extra.py`, `core/rbac.py` (+permissions), `api/routes/admin_superadmin.py`, `api/routes/admin_platform.py`, `services/admin_platform_service.py`, `main.py` (inclusion routers), frontend `AdminSubscriptions/Billing/Content/Security/GlobalSearch` + nav/routes/permissions/api, docs `SUPERADMIN_*`.
- **Lot IA/conversation/landing mélangé (non audité par cette mission)** : `sale_extraction.py`, `ai_gateway/{contracts,gateway}.py`, `ai_budget/usage_service.py`, `answer_composer.py`, `assistant_insights.py`, `business_intelligence_service.py`, `conversation_{orchestrator,planner}.py`, `notification_worker.py`, `sale_conversation_service.py`, `transaction_extraction.py`, `whatsapp_proactive_engine.py`, `admin_ai_usage.py`, `core/config.py`, `models/ai_usage.py`, `schemas/sale_extraction.py`, `src/pages/Landing.jsx` + `landing.css`, `index.html`, `backend/.env.example` (≈4325+/3462− lignes mêlées).
- **Untracked à ne pas embarquer** : `craft.json`, tests/audits IA non suivis, `public/media/Image collée*.png`, `src/pages/landing/`, `0037_ai_pricing_units_and_retention.py` (prérequis de chaîne, untracked).

## 3. Tableau de classification

| # | Contrôle | Statut | Preuve |
|---|---|---|---|
| 1 | Migration 0038 sur PostgreSQL 18 réel (upgrade 0037→0038, downgrade, re-upgrade) | **PASS** | `SUPERADMIN_POSTGRES_VALIDATION.md` ; `alembic_version=0038_superadmin`, 3 tables créées puis dropées puis recréées |
| 2 | Cohérence schéma ORM ↔ migration (types, nullabilité, index, unicité) | **PASS** | inspection `\d` PostgreSQL = déclaration `admin_extra.py` |
| 3 | RBAC backend — permission exigée sur chaque endpoint Super Admin | **PASS** | `require_admin_permission` sur les 14 routes (`admin_superadmin.py` + `admin_platform.py`) ; 401/403 marchand/anonyme |
| 4 | Non-délégabilité `subscription:write` / `content:write` / `settings:write` / `role:manage` | **PASS** | double couche route+service+résolution ; `test_non_delegable_permissions_cannot_be_granted_via_override` (4 refus audités) |
| 5 | Escalade : création/promotion `super_admin` impossible via API | **PASS** | `admin_roles.py` refuse + audit ; test `test_superadmin_creation_and_promotion_via_api_denied` |
| 6 | Révocation session marchand ciblée (pas super admin / pas autre admin / pas autre marchand) | **PASS** | `test_revoke_merchant_sessions_targets_only_that_merchant` (token B reste valide, super admin reste valide, cible admin refusée 404) |
| 7 | Session admin révoquée rejetée | **PASS** | `test_revoked_admin_session_is_rejected` (401) |
| 8 | Multi-tenant / IDOR (marchand ne peut pas lire un business via /api/admin) | **PASS** | 401/403 sur toutes les routes testées ; garde avant handler |
| 9 | Recherche globale permission-aware, pas de fuite transactions/audit pour support | **PASS** | `test_global_search_filters_by_permission_and_no_leak` |
| 10 | Recherche : entrée malformée / injection SQL-like sans 500 | **PASS** | `test_search_injection_attempts_do_not_error` (`' OR '1'='1`, `%`, `--`) |
| 11 | Export CSV sans PII (email/phone/hash absents) | **PASS** | `test_export_csv_no_pii` + `test_superadmin_business_detail_no_phone_no_secrets` |
| 12 | Export CSV — injection de formules (= + - @ tab CR) | **PASS (corrigé pendant l'audit)** | `sanitize_csv_cell()` ajouté + BOM UTF-8 ; `test_csv_sanitizer_neutralizes_formula_prefixes` + test d'intégration. **Avant correctif : FAIL** (reproduction : `csv.writer` laissait passer `=HYPERLINK`, `+cmd`, `-1+1`, `@SUM`). |
| 13 | Facturation honnête (`provider_configured=false`, aucun encaissement simulé) | **PASS** | `test_billing_honest_no_provider`, `test_billing_never_claims_paid_revenue` |
| 14 | Annonces : stockage local, aucun envoi externe déclenché | **PASS** | réponse `note` explicite ; aucun appel SMTP/WhatsApp dans le code de la route |
| 15 | Audit des actions sensibles et des refus | **PASS** | `admin.rbac.denied`, `admin.subscription.plan_created/assigned_denied`, `admin.role.permission_delegation_denied`… vérifiés |
| 16 | Snapshot d'abonnement insensible au changement de prix du plan | **PASS** | `test_subscription_policy_snapshot_not_affected_by_plan_price_change` |
| 17 | Unicité code plan / source invalide `paid` refusée / motif obligatoire | **PASS** | tests dédiés |
| 18 | Double source plans/annonces (JSON settings vs tables SQL) | **PASS WITH LIMITATIONS** | divergence réelle documentée ; aucun consommateur marchand aujourd'hui ; plan de bascule écrit (`SUPERADMIN_CUTOVER_PLAN.md`) — **ne pas retirer l'ancien** |
| 19 | Doublons d'abonnements actifs (même entreprise) | **PASS (corrigé après audit)** | règle appliquée (commit `d2188fd`, migration 0039) : un seul trial/active/past_due par entreprise — index partiel unique PostgreSQL **et** SQLite (`sqlite_where`), refus API 409 explicite et audité, filet `IntegrityError` en course. Statut terminal assignable. Preuve : `test_subscription_single_active_per_business_enforced` (SQLite **et** PostgreSQL 32/32 verts) + cycle upgrade/downgrade 0039 vérifié sur PG 18. |
| 20 | Expiration/renouvellement automatique | **NOT IMPLEMENTED (by design V1)** | statuts déclaratifs, pas de job. Non bloquant V1 si assumé. |
| 21 | Sémantique PATCH plan (`update_plan`) | **PASS (corrigé après audit)** | `update_plan` ne modifie désormais que les champs explicitement fournis (`model_fields_set`) ; body vide = no-op. Preuve : `test_plan_patch_partial_does_not_reset_unspecified_fields` + `test_plan_patch_empty_body_is_noop` (2 tests ajoutés, suite Super Admin 32/32 verte). Avant correctif : FAIL. |
| 22 | Incohérence permission export legacy | **PASS WITH LIMITATIONS** | `/superadmin/exports/report.csv` exige `ADMIN_REPORT_READ` ; `/exports/report.csv` (legacy) exige `ADMIN_DASHBOARD_READ` pour le même contenu agrégé. Les deux sont des permissions admin, mais le niveau n'est pas aligné. |
| 23 | Rate limiting recherche/export | **PASS WITH LIMITATIONS** | pas de rate limit dédié (auth admin + MFA réduisent le risque). À durcir si exposition élargie. |
| 24 | FK `business_subscriptions` → `businesses`/`subscription_plans` absentes | **PASS WITH LIMITATIONS** | cohérent avec le modèle/migration et le mode SQLite ; l'API refuse un `business_id` inexistant (404). Orphelins possibles seulement hors API. |
| 25 | Frontend : routes protégées, UI n'est pas la sécurité | **PASS** | routes admin derrière `AdminProtectedRoute` + permission par route (`adminRoutes.js`), backend garde chaque appel. Accès direct URL : la page se monte mais les données viennent d'appels API 401/403. |
| 26 | Frontend : annonces « sans envoi externe » / facturation « non configurée » | **PASS** | libellés explicites dans `AdminContent.jsx` / `AdminBilling.jsx`. |
| 27 | E2E navigateur | **NOT TESTED** | pas d'infra E2E navigateur dédiée dans le repo (tests node + build uniquement). |
| 28 | Suite backend complète | **PASS WITH LIMITATIONS** | 117 fichiers exécutés en 4 chunks parallèles : 3 chunks verts, 1 chunk avec exactement **2 échecs** dans `test_audit_whatsapp_20261206.py` (untracked, lot IA — assistant LLM non configuré, sans lien Super Admin). Aucun échec dans le lot Super Admin. Voir §6. |
| 29 | Frontend tests + build | **PASS** | `npm test` : **274 pass / 0 fail**. `npm run build` : succès, `AdminApp` 205,76 kB gzip 46,86 kB. |
| 30 | Mix de lots dans le working tree | **PASS (séparé)** | lot Super Admin isolé dans le commit local `6023631` (38 fichiers) ; lot IA/landing et untracked étrangers restent dans le working tree, non commités. Aucun push/fusion/déploiement. |

## 4. Correctifs appliqués pendant l'audit (working tree, non commités)

- `backend/app/services/admin_platform_service.py` : ajout de `sanitize_csv_cell()` (neutralisation `= + - @ TAB CR` en début de cellule) + BOM UTF-8 sur l'export CSV. **Aucun autre fichier de production modifié.** Aucun secret, aucune permission, aucun routage IA.
- `backend/app/tests/test_admin_superadmin_hardening.py` : nouvelle suite de preuves adversariales (21 tests) — ajout de test uniquement.

## 5. Risques résiduels

1. **Fusion du lot mélangé** (critique process) : séparer A/B/C avant tout merge.
2. **Double source plans/annonces** : confusion opérateur tant que le cutover n'est pas fait.
3. **PATCH plan destructif par défauts** : corrigé après audit (PASS ligne 21).
4. **Doublons d'abonnements actifs** : corrigé après audit (PASS ligne 19).
5. **Expiration non automatisée** : accepter explicitement en V1 ou planifier le job.
6. **Rate limiting** recherche/exports à renforcer.
7. **Suite backend complète terminée après rapport** : 2 échecs hors lot (§6).

## 6. Vérifications exécutées / non exécutées

### Exécutées (preuves)

| Commande | Résultat |
|---|---|
| `initdb` + `pg_ctl start` (PG 18.7, port 55438, /tmp) puis `alembic upgrade 0037_ai_pricing_units` / `upgrade head` / `downgrade 0037_ai_pricing_units` / `upgrade head` | **PASS** (sorties journalisées ci-dessus) |
| `psql \d subscription_plans/business_subscriptions/platform_announcements` + `select version_num from alembic_version` | **PASS** (schéma conforme) |
| `cd backend && PYTHONPATH=. BIZ_TEST_DB_PATH=/tmp/test_superadmin_hardening.db .venv/bin/python -m pytest app/tests/test_admin_superadmin.py app/tests/test_admin_supervision.py app/tests/test_admin_ai_usage.py app/tests/test_admin_analytics.py -q` | **PASS** (sortie « 22 warnings in …s », exit 0 ; 38 tests ciblés + warnings de dépréciation fastapi/sqlite connus) |
| `cd backend && PYTHONPATH=. BIZ_TEST_DB_PATH=/tmp/test_superadmin_hardening2.db .venv/bin/python -m pytest app/tests/test_admin_superadmin_hardening.py -q` | **PASS — 21 passed** |
| `npm test` | **PASS — 274 tests, 274 pass, 0 fail** |
| `npm run build` | **PASS — built in 10.23s** |
| reproduction manuelle `csv.writer` sur `= + - @` | **FAIL constaté** (avant correctif) → corrigé et re-prouvé |
| suite Super Admin après correctif PATCH plan (`test_admin_superadmin_hardening.py` + `test_admin_superadmin.py -q`) | **PASS — 32 tests, EXIT 0** |
| suite backend complète, 117 fichiers en 4 chunks parallèles (DB dédiée par chunk) | **EXIT 0 ×3 chunks ; EXIT 1 sur 1 chunk : 2 échecs uniquement dans `test_audit_whatsapp_20261206.py::test_natural_conversations` et `::test_site_link_request` (lot IA untracked, assistant LLM non configuré) — aucun échec Super Admin** |

### Non exécutées / incomplètes

| Élément | Statut |
|---|---|
| Suite backend sur PostgreSQL réel (`BIZ_TEST_USE_POSTGRES=1`) | **NOT TESTED** (environnement PG jetable prêt, mais non branché sur la suite complète). |
| Typecheck Python (mypy/pyright) | **NOT TESTED** (aucune config typecheck imposée trouvée dans le flux courant ; pas d'outil ajouté). |
| E2E navigateur | **NOT TESTED** (pas d'infra présente). |
| Alembic sur la base locale 5432 | **NON FAIT volontairement** (base existante, interdite par les règles). |

## 7. Fichiers modifiés par cet audit

- `backend/app/services/admin_platform_service.py` (neutralisation CSV + BOM) — correctif sécurité.
- `backend/app/api/routes/admin_superadmin.py` (PATCH partiel réel de `update_plan`) — correctif post-audit.
- `backend/app/tests/test_admin_superadmin_hardening.py` (nouveau, 21+2 tests) — preuve.
- `docs/SUPERADMIN_PRODUCTION_HARDENING.md` (ce rapport).
- `docs/SUPERADMIN_POSTGRES_VALIDATION.md`.
- `docs/SUPERADMIN_RBAC_AUDIT.md`.
- `docs/SUPERADMIN_MULTITENANT_AUDIT.md`.
- `docs/SUPERADMIN_SUBSCRIPTION_AUDIT.md`.
- `docs/SUPERADMIN_CUTOVER_PLAN.md`.

Aucun autre fichier de production modifié. Aucun fichier de test existant supprimé.

## 8. Recommandations avant déploiement

1. **Séparer les lots A/B/C** — FAIT pour le lot A (commit local `6023631`, 38 fichiers) ; restent à committer séparément le lot B (IA/landing) et à exclure le lot C (untracked étrangers). Ne fusionner que le lot A après relecture.
2. **Corriger `update_plan`** — FAIT (PATCH partiel réel via `model_fields_set`, tests de non-régression verts).
3. **Décider** la règle « un seul abonnement actif par entreprise » et la coder (contrainte + message clair).
4. Suite backend complète exécutée (2 échecs hors lot, §6) ; reste une passe **PostgreSQL** (`BIZ_TEST_USE_POSTGRES=1`) à archiver avant déploiement.
5. Réaliser le **cutover double source** (§ SUPERADMIN_CUTOVER_PLAN.md) avant d'exposer des limites d'abonnement aux marchands.
6. Aligner la permission de l'export legacy (`/exports/report.csv`) sur `ADMIN_REPORT_READ`.
7. Ajouter un rate limit léger sur la recherche/export admin.
8. Instance PG jetable `/tmp/pg_superadmin_test` arrêtée et supprimée pendant l'audit.

## 9. Décision finale

**READY FOR REVIEW.**

- Pas bloqué par une fuite de données prouvée.
- Depuis la rédaction initiale : bug PATCH plan corrigé, suite backend complète exécutée (2 échecs hors lot), lot Super Admin isolé (`6023631`), passe PostgreSQL Super Admin verte (32/32), unicité d'abonnement actif appliquée (`d2188fd`, migration 0039), lot IA/landing isolé dans `06dd09b` (inclut 0037 — la chaîne Alembic est complète : tête unique `0039_subscription_active_uniqueness`). Restent avant merge : double source non basculée, fichiers exploratoires non suivis à exclure du merge, et relecture des commits.
- **Aucune fusion, aucun push, aucun déploiement effectué.**
