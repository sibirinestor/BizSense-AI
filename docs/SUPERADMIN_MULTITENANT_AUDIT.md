# SUPERADMIN — Audit multi-tenant et IDOR

**Date :** 2026-12-10 · **Verdict : PASS WITH LIMITATIONS**.

## 1. Périmètre réel

La console Super Admin est **explicitement globale** (lecture/gestion cross-tenant) : c'est son rôle. Le risque n'est donc pas « un super admin voit d'autres entreprises » (c'est attendu), mais :
1. qu'un **marchand** accède à un endpoint `/api/admin/*` ;
2. qu'un admin **sans permission** accède à une donnée par IDOR ;
3. qu'une action globale ne soit **ni auditée ni limitée** à son périmètre.

## 2. Vérifications effectuées

| Surface | Constat | Preuve |
|---|---|---|
| Détail entreprise `GET /superadmin/businesses/{id}` | Exige `ADMIN_BUSINESS_READ` (backend). Un marchand reçoit 401/403. Un support qui a `business:read` par socle y accède (comportement de rôle, non IDOR). | `test_merchant_cannot_read_another_tenant_via_superadmin_detail` |
| Recherche globale | Filtrage **avant exécution des requêtes** par permission (`if "admin:user:read" in permissions` etc.). Aucun bloc ne s'exécute sans la permission correspondante. | `admin_platform_service.global_search` + `test_global_search_filters_by_permission_and_no_leak` |
| Abonnements / plans | `subscription:read/write` backend. Marchand/support refusés. | tests RBAC |
| Historique (onglet détail) | Journal d'audit limité au `business_id` ciblé, borné à 15 entrées, lecture seule. | `admin_superadmin.py:business_detail` |
| Export | Agrégats globaux uniquement (aucune ligne par entreprise, aucun identifiant marchand). | `export_report_csv` + test export |
| Sessions | Révocation marchand exige `ADMIN_USER_WRITE`, refuse les non-`merchant_owner` (donc impossible de viser un admin/super admin) et la **raison**. Ne touche que l'utilisateur ciblé. | `test_revoke_merchant_sessions_targets_only_that_merchant` |
| Statistiques / notifications | L'overview est un agrégat global, sans PII. Les notifications/whatsapp restent côté modules dédiés (pas de détail conversation exposé par ces endpoints). | revue de code |
| Support / tickets en recherche | Gâtés par `admin:user:read` (cohérent avec le socle existant) ; pas d'exposition de contenu financier. | `global_search` |

## 3. PII et données sensibles

- **Téléphone** : jamais en clair dans le détail entreprise (`mask_phone()` appliqué) ni dans l'export/la recherche. Testé : `"+22890000000" not in body`.
- **Email marchand** : présent dans le détail entreprise et dans la recherche (champ `meta` des résultats `merchant`) **uniquement pour les rôles ayant `admin:user:read`**. C'est une donnée personnelle exposée au périmètre admin autorisé — limitation assumée du socle existant, pas une régression Super Admin. Aucun endpoint Super Admin ne l'expose au marchand.
- **Mots de passe / secrets / tokens** : absents de toutes les réponses testées (`hashed_password` absent). L'audit log redige ses métadonnées à l'écriture (note du service existant).
- **Transactions financières** : aucune mutation possible via la console (aucun endpoint d'écriture de transaction). Le détail entreprise n'expose que des compteurs.

## 4. IDOR par identifiant

- Changer l'`id` dans l'URL d'un endpoint admin ne contourne pas la permission : la garde `require_admin_permission` s'exécute **avant** le handler. Un marchand reçoit 401/403 quel que soit l'id.
- Les endpoints marchands (`/api/*`) restent filtrés par `business_id` de l'utilisateur courant (socle inchangé, hors périmètre de ce diff).
- `business_detail` retourne 404 si l'entreprise n'existe pas (pas de fuite d'existence différenciée au-delà du 404 standard, derrière une permission admin).

## 5. Limites résiduelles

1. **Email en recherche pour `admin:user:read`** : acceptable par matrice, mais à considérer comme PII visible. Si un jour un rôle « lecture métier » sans PII est créé, il faudra masquer `meta`.
2. **Aucune contrainte FK** sur `business_subscriptions.business_id` : une subscription peut pointer un id inexistant si la base est manipulée hors API (le handler API, lui, refuse 404). Impact faible (donnée orpheline), pas une fuite cross-tenant.
3. **Recherche** : pas de rate limiting dédié (cf. audit CSV/recherche) — risque d'énumération borné par l'authentification admin + MFA existante, mais à durcir si la surface grandit.
4. **Concurrence** sur les assignations d'abonnement : pas de verrou applicatif « un seul actif par entreprise » (voir `SUPERADMIN_SUBSCRIPTION_AUDIT.md`).
