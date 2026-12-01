# Phase B6 — Rapport de correction ciblée V-01, V-02, V-03

- **Date :** 2026-11-26
- **Périmètre :** backend uniquement, strictement limité aux trois findings de l'audit B5.
- **Hors périmètre respecté :** aucune Phase C, aucun frontend, aucun déploiement, aucun changement Render/Cloudflare, aucune base de production, aucune migration modifiée, aucun refactor hors sujet, aucun historique d'audit supprimé ou réécrit, aucune règle RBAC validée modifiée.
- **Fichiers modifiés :**
  - `backend/app/api/deps.py` (V-01)
  - `backend/app/api/routes/admin_transactions.py` (V-02)
  - `backend/app/api/routes/admin_auth.py` (V-03)
  - `backend/app/tests/test_admin_auth.py` (attente mise à jour pour V-03)
  - `backend/app/tests/test_admin_b6_security_fixes.py` (nouveaux tests V-01/V-02/V-03)
  - `docs/ADMIN_PHASE_B6_SECURITY_FIX_REPORT.md` (ce rapport)

## 1. Résumé des trois corrections

| Finding | Correction | Résultat |
|---|---|---|
| **V-01 (P1)** — refus RBAC 403 non journalisés | `require_admin_permission` journalise désormais chaque refus dans `audit_logs` (action `admin.rbac.denied`, statut `denied`) avant de lever le 403, avec acteur, rôle, permission, méthode, chemin et IP/user-agent. L'échec de journalisation est isolé (`rollback`) et ne peut jamais transformer le refus en autorisation. | Corrigé et testé |
| **V-02 (P2)** — filtres `type`/`status` ignorés silencieusement | `GET /api/admin/transactions` accepte désormais les alias `type` et `status` en plus de `type_filter`/`status_filter`, et valide toutes les valeurs via les enums. Toute valeur inconnue (ou alias contradictoires) renvoie **400**, jamais 200 silencieux. | Corrigé et testé |
| **V-03 (P2)** — oracle d'état/rôle au login admin | Compte marchand et compte inactif renvoient désormais la **même réponse générique 401** « Invalid email or password » que des identifiants invalides. L'audit interne conserve la raison (`not_eligible`), le rate limit continue de compter l'échec, et les tokens ne sont jamais délivrés. | Corrigé et testé |

## 2. Cause technique de chaque finding

- **V-01 :** la dépendance `require_admin_permission` levait directement `HTTPException(403)` sans passer par `record_audit`. Contrairement aux endpoints PII/conversation qui journalisent explicitement leurs refus, aucun point central ne traçait les refus RBAC génériques. Conséquence : `audit_logs` inchangé après des tentatives SUPPORT sur `/api/admin/transactions` et `/api/admin/settings` (compteur 26→26 lors de l'audit B5).
- **V-02 :** la signature FastAPI exposait `type_filter` et `status_filter` ; les paramètres `type` et `status` n'étaient liés à rien et donc ignorés par FastAPI. Le contrôle d'énumération ne s'exécutait que sur les noms `*_filter`, d'où un 200 non filtré pour `?type=`/`?status=` invalides.
- **V-03 :** après vérification du mot de passe, `admin_login` distinguait explicitement `MERCHANT_OWNER` (403 « Merchant accounts cannot access administration ») et compte inactif (403 « Inactive user »), permettant à un détenteur de credentials valides de déterminer le rôle et l'état d'un compte.

## 3. Fichiers modifiés

| Fichier | Nature | Détail |
|---|---|---|
| `backend/app/api/deps.py` | modifié | import `Request` + `record_audit` ; `require_admin_permission._check` reçoit `request: Request` et journalise le refus (`admin.rbac.denied`) dans un `try/except` avec `rollback`, puis lève le 403 inchangé. |
| `backend/app/api/routes/admin_transactions.py` | modifié | import `Query` ; ajout de `tx_type_alias`/`tx_status_alias` (`alias="type"`/`"status"`), fusion avec `type_filter`/`status_filter`, rejet 400 des alias contradictoires et des valeurs inconnues. |
| `backend/app/api/routes/admin_auth.py` | modifié | fusion des branches marchand/inactif en une branche unique `not_eligible` : audit `denied`, rate limit, **401 générique**. Suppression des messages distincts. |
| `backend/app/tests/test_admin_auth.py` | modifié | `test_merchant_account_cannot_login_to_admin` attend désormais 401 + message générique + absence de fuite (`merchant`/`inactive`/`role`). |
| `backend/app/tests/test_admin_b6_security_fixes.py` | créé | 11 tests ciblés V-01/V-02/V-03 (voir §5). |

Aucune migration, aucun modèle, aucun schéma, aucune règle `ROLE_PERMISSIONS`/`NON_DELEGABLE_PERMISSIONS` modifié.

## 4. Comportement avant / après

### V-01

| Cas | Avant | Après |
|---|---|---|
| SUPPORT → `GET /api/admin/transactions` | 403, **aucune** ligne d'audit | 403, **une** ligne `admin.rbac.denied` (actor=support, role=`support`, permission=`admin:transaction:read`, method/path, statut `denied`) |
| ADMIN → `GET /api/admin/roles` | 403, aucune ligne | 403, une ligne `admin.rbac.denied` (permission=`admin:role:manage`) |
| Permission accordée | 200 | 200, **aucune** ligne `admin.rbac.denied` |
| Journalisation en échec | n/a | `rollback`, 403 toujours levé (pas d'élévation de privilège) |

Métadonnées enregistrées : `permission`, `method`, `path`. Aucun token, mot de passe, OTP, téléphone complet ni contenu de conversation. Une seule ligne par requête refusée (pas de doublon).

### V-02

| Requête | Avant | Après |
|---|---|---|
| `?type_filter=cash_sale` | 200 filtré | 200 filtré |
| `?type=cash_sale` | 200 **non filtré** (ignoré) | 200 filtré |
| `?type=not-a-type` | 200 non filtré | **400** « Unknown transaction type » |
| `?status_filter=confirmed` | 200 filtré | 200 filtré |
| `?status=confirmed` | 200 non filtré | 200 filtré |
| `?status=not-a-status` | 200 non filtré | **400** « Unknown transaction status » |
| `?type_filter=x&type=y` (contradictoires) | 200 | **400** |
| Pagination `page`/`page_size` | 1..100 | inchangée, 1..100 |

### V-03

| Cas | Avant | Après |
|---|---|---|
| Identifiants invalides | 401 « Invalid email or password » | identique |
| Mot de passe correct + compte marchand | **403** « Merchant accounts cannot access administration » | **401** « Invalid email or password » |
| Mot de passe correct + admin inactif | **403** « Inactive user » | **401** « Invalid email or password » |
| Admin actif | 200 + token `admin_access` | identique |
| Audit interne | `denied` reason `merchant_account` / aucun audit inactif | `denied` reason `not_eligible` dans les deux cas |
| Rate limit login | compté sur échec | toujours compté sur ces deux cas |

Séparation maintenue : aucun token marchand n'est délivré par `/api/admin/auth/login`, aucun token admin par `/api/auth/login` ; révocation (`admin_token_version`) et contrôle `is_active` inchangés dans `get_current_admin_user`.

## 5. Tests ajoutés

`backend/app/tests/test_admin_b6_security_fixes.py` — 11 tests :

**V-01**
1. `test_v01_support_rbac_denial_is_audited` — 403 + exactement 1 ligne `admin.rbac.denied`, métadonnées attendues, aucune chaîne sensible.
2. `test_v01_admin_rbac_denial_is_audited_when_permission_missing` — ADMIN sur `roles` : 403 + audit avec `admin:role:manage`.
3. `test_v01_granted_permission_creates_no_denial_audit` — 200 et zéro événement de refus.
4. `test_v01_no_duplicate_denial_audit_for_single_request` — une requête = une ligne.

**V-02**
5. `test_v02_transaction_filters_valid_and_invalid` — alias et noms canoniques valides (200, total correct) / invalides (400).
6. `test_v02_transaction_filter_combinations_and_pagination` — combinaison valide 200, combinaison invalide 400, pagination `page_size=1` intacte (total=2, 1 item).

**V-03**
7. `test_v03_admin_login_invalid_credentials_generic` — 401 générique.
8. `test_v03_admin_login_merchant_account_is_generic` — 401 générique, aucune fuite `merchant`/`inactive`/`role`.
9. `test_v03_admin_login_inactive_admin_is_generic` — 401 générique, aucune fuite.
10. `test_v03_admin_login_active_admin_still_works` — 200 + `admin_access`.
11. `test_v03_merchant_login_not_regressed` — `/api/auth/login` marchand toujours 200 avec token.

Test existant mis à jour : `test_admin_auth.py::test_merchant_account_cannot_login_to_admin` (403 → 401 générique + assertions anti-fuite).

## 6. Commandes exécutées

```bash
# 1) Tests ciblés B6
cd backend && BIZ_TEST_DB_PATH=/tmp/b6_target.db PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings \
  app/tests/test_admin_b6_security_fixes.py

# 2) Groupe ciblé RBAC/admin/auth/B3/B6
cd backend && BIZ_TEST_DB_PATH=/tmp/b6_targeted.db PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings \
  app/tests/test_admin_auth.py app/tests/test_admin_bootstrap.py app/tests/test_admin_dashboard.py \
  app/tests/test_admin_migration.py app/tests/test_admin_roles_settings.py app/tests/test_admin_supervision.py \
  app/tests/test_admin_whatsapp.py app/tests/test_admin_b3_audit_redaction.py app/tests/test_admin_b3_escalation.py \
  app/tests/test_admin_b3_pii.py app/tests/test_admin_b6_security_fixes.py \
  app/tests/test_phase3_task2_auth_security.py app/tests/test_phase5_p0_auth_verification.py \
  app/tests/test_phase7_auth_email_reset.py

# 3) Suite complète SQLite
cd backend && BIZ_TEST_DB_PATH=/tmp/b6_full2.db PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings \
  --junitxml=/tmp/b6_junit_sqlite.xml app/tests

# 4) PostgreSQL 16 jetable (conteneur bizsense-pg-b6, 127.0.0.1:55442)
DOCKER_CONFIG=/tmp/dockercfg docker run -d --name bizsense-pg-b6 \
  -e POSTGRES_DB=bizsense_b6 -e POSTGRES_USER=bizsense -e POSTGRES_PASSWORD=bizsense \
  -p 55442:5432 postgres:16

# 4a) 4 tests de migration PostgreSQL
BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://bizsense:bizsense@127.0.0.1:55442/bizsense_b6" \
  PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings \
  app/tests/test_migration_0013_admin_foundation.py::test_postgres_upgrade_downgrade_roundtrip_and_constraints \
  app/tests/test_phase11_identity_phase1.py::test_alembic_migration_postgres \
  app/tests/test_phase12_phone_verification.py::test_migration_postgres \
  app/tests/test_phase12b_security_hardening.py::test_web_whatsapp_collision_on_postgres_migrated_to_head

# 4b) Groupe ciblé admin/security PostgreSQL (identique au 2)
# 4c) Suite complète PostgreSQL découpée en 4 groupes alphabétiques + phase9 séparé
#     (DB jetables bizsense_b6_g0..g3)
```

## 7. Résultats exacts — SQLite

| Exécution | Commande | Résultat |
|---|---|---|
| Tests B6 ciblés | `/tmp/b6_target.db` | **11 passed**, 0 failed |
| Groupe ciblé RBAC/admin/auth/B3/B6 | `/tmp/b6_targeted.db` | **79 passed**, 0 failed |
| **Suite complète** | `/tmp/b6_full2.db`, junit `/tmp/b6_junit_sqlite.xml` | **548 tests, 0 failure, 0 error, 4 skipped** |

Les 4 skips SQLite sont ceux déjà connus (migration/PostgreSQL uniquement, `BIZSENSE_TEST_POSTGRES_URL not set`) :
`test_migration_0013_admin_foundation::test_postgres_upgrade_downgrade_roundtrip_and_constraints`,
`test_phase11_identity_phase1::test_alembic_migration_postgres`,
`test_phase12_phone_verification::test_migration_postgres`,
`test_phase12b_security_hardening::test_web_whatsapp_collision_on_postgres_migrated_to_head`.

Note : une exécution complète antérieure a montré un échec isolé `test_admin_b5_fixes::test_conversation_access_is_non_delegable_and_redacted` (`AttributeError` sur `logs[0]`). Le test passe seul (6 passed) et la suite complète rejouée est verte (548/0/0) ; l'échec était transitoire (état de session de test), sans lien avec les trois correctifs.

## 8. Résultats exacts — PostgreSQL 16

Conteneur jetable `bizsense-pg-b6` (postgres:16, port 55442), bases dédiées par groupe, supprimé après usage.

| Groupe | Tests | Échecs | Erreurs | Skips |
|---|---|---|---|---|
| G0 (admin_auth, b5_fixes, migrations, phase2/3/4/5/6/7, production_readiness) | 119 | 0 | 0 | 0 |
| G1 (b3 redaction, b6, roles_settings, phase1/2/3/4/5/6/7) | 151 | 0 | 0 | 0 |
| G2 (b3 escalation, bootstrap, supervision, phase11, phase2/3/4/5/6/8) | 138 | 0 | 0 | 0 |
| G3 (b3 pii, dashboard, whatsapp, phase12, phase2/3/4/5/6/7) | 124 | 0 | 0 | 0 |
| Phase 9 séparé | 16 | 0 | 0 | 0 |
| **TOTAL** | **548** | **0** | **0** | **0** |

- 4 tests de migration PostgreSQL ciblés : **4 passed**.
- Groupe ciblé admin/security PostgreSQL : **identique, 79 passed** (inclus dans les totaux ci-dessus).
- **Incident d'environnement documenté :** un premier run G3 incluant `test_phase9_external_integrations.py` dans le même processus a produit 131 erreurs `sqlite3.OperationalError: disk I/O error` (le fichier phase9 manipule sa propre base SQLite dans un répertoire temporaire partagé). Rejoué seul sur la même base PostgreSQL : **16 passed, 0 erreur**. G3 sans phase9 : **124 passed**. Ce n'est pas une régression produit ; c'est une interaction d'environnement de test. La couverture PG totale reste 548/548 sans échec.

Aucune suite interrompue n'est présentée comme réussie : la suite complète PostgreSQL a été exécutée intégralement, en groupes, avec résultats consignés ci-dessus.

## 9. Problèmes résiduels / points d'attention

1. **Pas de test dédié à l'échec de journalisation V-01** (branche `except` → `rollback` + 403). Le comportement est garanti par le code (le `raise` est hors du `try`), mais non couvert par un test d'injection de panne.
2. **Deux familles d'événements de refus coexistent** : `admin.rbac.denied` (central, via `require_admin_permission`) et `admin.pii.phone.read` (denied, endpoints PII qui vérifient la permission manuellement). Aucun doublon observé, mais la taxonomie mérite d'être documentée côté exploitation.
3. **`admin_roles._deny` renvoie 400, pas 403** : comportement existant, hors périmètre V-01, inchangé.
4. **V-03 ne masque pas le temps de réponse** : un compte inactif/marchand effectue la vérification bcrypt complète, donc pas d'oracle temporel évident, mais aucune mesure de timing n'a été faite.
5. **Rate limit login toujours en mémoire** (finding P3 B5, hors périmètre B6) : à traiter avant production multi-workers.
6. **Aucune mesure de performance** : le coût supplémentaire de l'audit (un INSERT + flush par 403) n'a pas été benchmarké ; volume attendu faible.
7. Les fichiers `docs/ADMIN_PHASE_B_SECURITY_AUDIT.md` et `test_admin_b6_security_fixes.py` étaient déjà présents dans l'arbre de travail non versionné au moment de l'intervention (travail concurrent) ; ils n'ont pas été supprimés.

## 10. Confirmations

- **Aucune base de production touchée.** Toutes les vérifications ont utilisé des bases SQLite temporaires (`/tmp/b6_*.db`) et un conteneur PostgreSQL 16 jetable (`bizsense-pg-b6`), supprimé après les tests.
- **Aucun service déployé touché** : pas de déploiement, pas de modification Render/Cloudflare, pas d'appel externe.
- **Aucune migration modifiée** ni créée.
- **Aucune règle RBAC validée modifiée** (`rbac.py`, `admin_permission_service.py` intacts).
- **Aucun historique d'audit supprimé ou réécrit** : seul un nouvel événement `admin.rbac.denied` est ajouté.
- **Phase C non démarrée.** Aucune intervention hors périmètre V-01/V-02/V-03.

## Critères de sortie

| Critère | Statut |
|---|---|
| V-01 corrigé et testé | ✅ |
| V-02 corrigé et testé | ✅ |
| V-03 corrigé et testé | ✅ |
| Tests de non-régression ciblés verts | ✅ 79/79 SQLite, 79/79 PG |
| Suite complète SQLite | ✅ 548 tests, 0 échec, 4 skips PG-only |
| Suite complète PostgreSQL 16 | ✅ 548 tests, 0 échec, 0 skip |
| Aucun nouveau finding critique | ✅ (réserves P3 ci-dessus, hors périmètre) |

**Les corrections ne sont pas déclarées validées indépendamment : elles attendent votre revue et votre autorisation explicite avant toute nouvelle intervention.**
