# SUPERADMIN — Audit abonnements, plans et double source de vérité

**Date :** 2026-12-10 · **Verdict : PASS WITH LIMITATIONS** (pas de perte de données ; décisions produit requises sur deux points).

## 1. Modèles audités

`backend/app/models/admin_extra.py` + migration 0038 (validée PostgreSQL réel, voir `SUPERADMIN_POSTGRES_VALIDATION.md`).

- `SubscriptionPlan` : `code` unique (parsé/normalisé minuscules, espaces → tirets), `price_xof`, `period` ∈ {monthly, quarterly, yearly, one_time}, `is_active`, `limits_json`, `features_json`, `trial_days`, `version` incrémentée à chaque PATCH.
- `BusinessSubscription` : `business_id`, `plan_id` nullable (chaîne), `plan_code`, `status` ∈ {trial, active, past_due, expired, cancelled, suspended}, `source` ∈ {manual, trial, comp}, **`plan_snapshot_json`** (copie figée du plan à l'assignation), `amount_xof` figé = prix du plan au moment de l'acte, `current_period_end`, `assigned_by_user_id`, `notes`.
- `PlatformAnnouncement` (table) : stockage local, aucun fan-out.

## 2. Cas testés (backend, preuves exécutables)

Suite : `backend/app/tests/test_admin_superadmin_hardening.py` (21 tests verts) + `test_admin_superadmin.py`.

| Cas | Résultat | Preuve |
|---|---|---|
| Création de plan, code dupliqué (casse différente) | **Refusé 400** (unicité + normalisation) | `test_plan_code_uniqueness_…` |
| Assignation sans motif | **Refusée 400**, auditée | `admin.subscription.assigned_denied` |
| `source="paid"` | **Refusé 400** — aucun paiement simulé n'est accepté | `test_subscription_invalid_source_status_and_reason_denied` |
| Statut invalide | **Refusé 400** | idem |
| Entreprise inexistante | **404** | idem |
| Plan inexistant | **Refusé 400** | `create_subscription` |
| Changement de prix du plan après assignation | **L'abonnement existant conserve 5 000 XOF** (snapshot), le nouveau prix ne s'applique qu'aux futures assignations | `test_subscription_policy_snapshot_not_affected_by_plan_price_change` |
| Plan désactivé (`is_active=false`) | Reste lisible (historique), pas de suppression physique | `public()` + PATCH |
| **Deux abonnements actifs simultanés pour la même entreprise** | **Refusés 409** (correctif post-audit, commit `d2188fd`) : un seul trial/active/past_due par entreprise — index partiel unique (migration 0039, PostgreSQL + SQLite) + contrôle API avant insertion. Un statut terminal (cancelled) reste assignable. | `test_subscription_single_active_per_business_enforced` |
| Essai gratuit (`status=trial`, `trial_days`) | Fin de période calculée depuis `plan.trial_days` ou la durée de période | `create_subscription` |
| Assignation répétée (même plan, même entreprise) | **Refusée 409** : un seul abonnement actif (trial/active/past_due) par entreprise — contrôle API + index partiel unique (migration 0039) ; un statut terminal (cancelled) reste assignable. Test : `test_subscription_single_active_per_business_enforced` |
| Fuseaux | Timestamps timezone-aware UTC (`datetime.now(timezone.utc)`), `started_at`/`current_period_end` en `timestamptz` | modèles + migration |

### Politique prix/limites (constat, pas modification)

Un changement de prix/limites d'un plan **n'affecte que les futurs abonnements** : chaque abonnement porte son snapshot et son `amount_xof`. Cette politique est saine et inchangée ; elle n'est **pas** modifiée par l'audit. La limite actuelle : les écrans « marchands » ne consomment pas encore la table (voir §3), donc « l'effet futur » est aujourd'hui purement comptable côté console.

### Points à décision produit (ne pas trancher en silence)

1. **Unicité de l'abonnement actif** : **décidé et appliqué** (post-audit) — un seul trial/active/past_due par entreprise, index partiel unique (0039) + refus API 409 audité. Les statuts terminaux (expired/cancelled/suspended) restent assignables pour l'historique.
2. **Renouvellement/expiration automatiques** : aucun job ne passe `active → expired` à `current_period_end`, ni ne renouvelle. Les statuts sont déclaratifs (assignés par l'admin). À brancher sur le job scheduler existant (`job_runs`) si le produit l'exige — hors périmètre V1.

## 3. Double source de vérité (Phase 6) — cartographie

Deux mécanismes coexistent **dans le même commit** :

| | Ancienne (JSON settings) | Nouvelle (tables SQL) |
|---|---|---|
| Plans | `PlatformSetting["billing.plans"]` via `admin_platform_service.get/save_subscription_plans` | `subscription_plans` via `admin_superadmin.py` |
| Annonces | `PlatformSetting["content.announcements"]` | `platform_announcements` |
| Endpoints | `GET/PUT /api/admin/subscriptions/plans`, `GET/PUT /api/admin/content/announcements`, lus aussi par `get_overview` (`subscription_plans_total`) et `GET /billing/status` | `GET/POST/PATCH /api/admin/superadmin/plans`, `.../subscriptions`, `.../announcements`, `.../billing` |
| Écran qui les utilise | `AdminSettings`/`AdminDashboard` (anciens fallbacks du socle) | `AdminSubscriptions`, `AdminBilling`, `AdminContent` (nouvelle console) |
| Consommateurs marchands | **Aucun** dans le code : ni les limites, ni les écrans marchands, ni le routage IA ne lisent `billing.plans` (recherche confirmée : seuls `admin_platform(_service)` et `platform_settings_service` référencent la clé) | **Aucun** non plus : la table alimente la console admin et les exports, pas encore l'entitlement marchand |
| Permissions d'écriture | `admin:settings:write` (non délégable) | `admin:subscription:write` / `admin:content:write` (non délégables) |

### Conséquence concrète

Un super admin peut, de bonne foi, modifier « les plans » dans les Paramètres (JSON) et assigner des abonnements depuis Abonnements (table) : **les deux écrans afficheront des vérités différentes**. Aucune donnée n'est perdue, aucune fuite n'en résulte, mais la confusion opérationnelle est réelle — d'où le plan de bascule.

### Stratégie de transition (sans supprimer l'ancien sans preuve)

1. **Source de vérité cible : les tables SQL** (0038). L'UI marchande et les calculs de limites les consommeront quand l'entitlement sera branché.
2. **Compatibilité temporaire** : garder les endpoints JSON en lecture, mais les aligner en affichage sur la table (ou afficher un bandeau « source historique » dans Paramètres) — aucune écriture nouvelle côté JSON après bascule UI.
3. **Migration de données** : script idempotent JSON→table (code normalisé, conflits journalisés), exécuté d'abord en staging, avec comptage avant/après.
4. **Vérification** : comparer les réponses `GET /subscriptions/plans` vs `GET /superadmin/plans` jusqu'à parité, puis activer l'entitlement.
5. **Retrait progressif** : passer les PUT JSON en 410/lecture seule, observer une période, puis retirer le code `billing.plans`/`content.announcements` (settings migration) — seulement après preuve que plus aucun consommateur ne lit la clé.
6. **Tests à ajouter au moment de la bascule** : parité des deux lectures, rejeu de la migration de données sur base de test PostgreSQL, non-régression de l'overview.
