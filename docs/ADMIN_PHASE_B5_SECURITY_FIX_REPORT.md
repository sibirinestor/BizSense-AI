# Phase B5 — Rapport de correction des failles.post-audit B4

**Date :** 2026-11-25  
**Périmètre :** backend administration et services directement concernés. Aucun frontend, aucun déploiement, aucune base de production.

## 1. Scénarios d’exploitation initiaux (audit B4)

1. `GET /api/admin/merchants?search=228%2090%2012` avec SUPPORT → `pagination.total = 1` malgré le numéro masqué : oracle de reconstruction.
2. `?reason=` composé uniquement d’espaces → `200` et numéro complet sur `/api/admin/merchants/{id}/phone`.
3. Délégation de `admin:conversation:read` à SUPPORT puis lecture d’un message contenant `+22890123456` avec `reason=aaaaa`.
4. `/api/audit` marchand renvoyait `wa_id` et `phone_number_id` complets.
5. `/api/admin/audit-logs` renvoyait un numéro complet dans une valeur libre et dans une clé dynamique.
6. Champs libres `description` / `reference` des transactions admin non rédigés.
7. Identifiants SUPER_ADMIN acceptés par `POST /api/auth/login` → token `bearer`.

## 2. Corrections effectuées

### Oracle de recherche

- `admin_merchants.py:list_merchants` : `User.phone_number.ilike()` supprimé du filtre `search`. La recherche reste disponible par e-mail, nom affiché et nom du commerce.
- Aucun filtre téléphonique dans `admin_businesses.py` ni dans les routes WhatsApp.
- Le compteur `pagination.total` ne dépend plus d’un.fragment de numéro.

### Motifs d’accès PII

- `admin_pii.py` : nouvelle fonction `clean_reason()` avec :
  - `strip()` ;
  - minimum 15 caractères utiles ;
  - refus des placeholders (`test`, `aaaaa`, `raison`, `ok`, `n/a`, `123456`, etc.) ;
  - refus des chaînes sans texte alpha, à répétition dominante ou à jeu de caractères trop réduit.
- Appliquée à `/merchants/{id}/phone`, `/businesses/{id}/phone` et `/whatsapp/conversations/{id}`.
- Les motifs sont nettoyés avant stockage dans l’audit.

### Conversations WhatsApp

- `admin:conversation:read` ajouté à `NON_DELEGABLE_PERMISSIONS` (`rbac.py`) : les overrides ne peuvent plus le déléguer à ADMIN/SUPPORT.
- `redact_sensitive_text()` masque les numéros togolais/internationaux et les OTP dans `body_text`, sans toucher aux montants (`12 500 FCFA` reste lisible).
- Contrôle de motif strict appliqué à la lecture du contenu.

### Journaux d’audit centralisés

- Nouveau service `app/services/audit_redaction.py` : `sanitize_audit_metadata()`.
- Utilisé par **les deux** routes :
  - `/api/admin/audit-logs` (`admin_audit_logs.py`) ;
  - `/api/audit` (`audit.py`).
- Couvre : clés connues et variantes, clés dynamiques contenant un numéro, objets imbriqués, listes, tuples, valeurs libres.
- Les montants, dates et identifiants non personnels restent lisibles ; `link_code_id` n’est plus masqué par le terme générique `code`.

### Champs libres transactionnels

- `admin_transactions.py` : `description` et `reference` passent par `redact_sensitive_text()`.
- Montants, devises, dates et statuts inchangés.

### Séparation des logins (P2-8)

- `auth.py:login` refuse désormais tout compte dont le rôle n’est pas `MERCHANT_OWNER`, avec audit `auth.login` / `status="denied"` / motif `platform_account_on_merchant_login`.
- Le login admin reste `/api/admin/auth/login`.
- Un token `admin_access` reste rejeté sur les routes marchandes.

## 3. Fichiers modifiés

### Modifiés

- `backend/app/core/rbac.py`
- `backend/app/api/routes/admin_merchants.py`
- `backend/app/api/routes/admin_businesses.py`
- `backend/app/api/routes/admin_whatsapp.py`
- `backend/app/api/routes/admin_transactions.py`
- `backend/app/api/routes/admin_audit_logs.py`
- `backend/app/api/routes/audit.py`
- `backend/app/api/routes/auth.py`
- `backend/app/services/admin_pii.py`
- `backend/app/tests/test_admin_b3_pii.py` (le test « recherche par téléphone » assert désormais l’absence d’oracle)
- `backend/app/tests/test_admin_roles_settings.py` (le test de délégation de `admin:conversation:read` assert désormais le refus)

### Créés

- `backend/app/services/audit_redaction.py`
- `backend/app/tests/test_admin_b5_fixes.py`
- `docs/ADMIN_PHASE_B5_SECURITY_FIX_REPORT.md`

Aucune migration n’a été créée ou modifiée.

## 4. Tests de régression

### Nouveaux tests B5 (`test_admin_b5_fixes.py`, 6 tests)

- recherche par numéro complet / préfixe / suffixe / espaces : `total = 0`, recherche par nom toujours fonctionnelle ;
- motifs invalides (espaces, `aaaaaaaaaaaa`, `123456`, `test`, `raison`, `ok`, `n/a`) refusés sur les 3 endpoints sensibles ;
- conversation : délégation refusée, SUPPORT/ADMIN refusés, SUPER_ADMIN autorisé avec corps rédigé (numéro et OTP masqués, montant conservé) ;
- rédaction centrale vérifiée sur `/api/admin/audit-logs` **et** `/api/audit` ;
- champs libres transactionnels rédigés ;
- compte plateforme refusé sur le login marchand, commerçant toujours accepté.

### Reproductions B4 rejouées après correction

Le script `/tmp/opencode/b4-repro.py` (hors dépôt) donne désormais :

- recherche : `total 0`, « aucun résultat » ;
- motif espaces : `422` ;
- délégation conversation : `400`, lecture SUPPORT : `403` ;
- `/api/audit` : `raw wa_id leaked: False`, `raw phone_number_id leaked: False` ;
- audit admin : `free text phone leaked: False`, `dynamic key phone leaked: False` ;
- login marchand admin : `403`, `token_type None`.

## 5. Commandes réellement exécutées

```bash
cd "/home/nestor/Documents/Bizsense ai/backend"
BIZ_TEST_DB_PATH=/tmp/b5-tests.db .venv/bin/pytest -o addopts= --disable-warnings -q app/tests/test_admin_b5_fixes.py
BIZ_TEST_DB_PATH=/tmp/b5-check.db .venv/bin/pytest -o addopts= --disable-warnings -q \
  app/tests/test_admin_b3_escalation.py app/tests/test_admin_b3_pii.py \
  app/tests/test_admin_b3_audit_redaction.py app/tests/test_admin_auth.py \
  app/tests/test_admin_roles_settings.py app/tests/test_admin_supervision.py \
  app/tests/test_admin_whatsapp.py
BIZ_TEST_DB_PATH=/tmp/b5-full.db .venv/bin/pytest -o addopts= --disable-warnings -q

docker run -d --name bizsense-b5-pg -e POSTGRES_PASSWORD=bizsense_test \
  -e POSTGRES_DB=bizsense_test -p 55435:5432 postgres:16
BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://postgres:bizsense_test@127.0.0.1:55435/bizsense_test' \
  .venv/bin/pytest -o addopts= --disable-warnings -q \
  app/tests/test_migration_0013_admin_foundation.py::test_postgres_upgrade_downgrade_roundtrip_and_constraints \
  app/tests/test_phase11_identity_phase1.py::test_alembic_migration_postgres \
  app/tests/test_phase12_phone_verification.py::test_migration_postgres \
  app/tests/test_phase12b_security_hardening.py::test_web_whatsapp_collision_on_postgres_migrated_to_head
docker rm -f bizsense-b5-pg

cd ".." && npm test && npm run build
PYTHONPATH="$PWD" .venv/bin/python /tmp/opencode/b4-repro.py
```

## 6. Résultats exacts

- Tests B5 : **6 passed**.
- Tests ciblés Admin/B3 après modification : **38 passed**.
- Suite backend SQLite complète : **544 passed, 4 skipped**.
- PostgreSQL 16 jetable : **4 passed** (conteneur supprimé).
- Frontend (inchangé) : `npm test` **fail 0**, `npm run build` ✅.
- Reproductions B4 : **7 scénarios refermés sur 7**.

Versions : Python 3.14.4, pytest 8.3.4, Docker 29.1.3, PostgreSQL 16.16.

## 7. Risques résiduels

Non traités conformément à la consigne :

- **P2-1** concurrence sur le dernier SUPER_ADMIN.
- **P2-2** incrément non atomique de `admin_token_version`.
- **P2-3** limiteur de connexion en mémoire.
- **P2-5** absence de motif obligatoire sur certaines mutations réussies.
- **P2-6** statuts d’intégrations non vérifiés.
- **P2-7** schéma de test construit via `create_all` plutôt qu’Alembic.
- **P3** tokens legacy sans `pwd`, `jti` inutilisé, TTL admin 24 h, `admin_token_version` exposé, `merchant_admin_actions` sans validation de cible, heuristiques dashboard, dérive `server_default`, `main()` du CLI non testé.

Traitements Additionnels : P2-4 (motif conversation + non-délégation) et P2-8 (login marchand) sont corrigés dans cette phase.

## 8. Points à vérifier lors du prochain audit

1. Aucun filtre de recherche ne réintroduit un oracle numérique, y compris pour SUPER_ADMIN.
2. Tous les endpoints PII/conversation appliquent `clean_reason()` et auditent le motif nettoyé.
3. Toute nouvelle route lisant `AuditLog` utilise `sanitize_audit_metadata()`.
4. `redact_sensitive_text()` conserve les montants et masque OTP/numéros dans les corps de messages et champs libres.
5. Aucun compte non marchand ne reçoit de token via `/api/auth/login`.
6. `admin:conversation:read` reste non délégable, y compris avec une ligne insérée directement en base.

## 9. État Git

- `git status` avant/après : les modifications attendues de la Phase B5 sont présentes.
- Deux éléments **non créés par cette phase** sont apparus dans l’arbre de travail pendant les opérations : `backend/app/tests/test_admin_b6_security_fixes.py` et `docs/ADMIN_PHASE_B_SECURITY_AUDIT.md`. Ils n’ont été ni modifiés ni supprimés.
- Aucune base de production, aucun déploiement, aucune migration du projet n’a été touché. Les bases utilisées étaient temporaires et les conteneurs supprimés.

## Conclusion

Les failles reproduites en B4 sont corrigées et rejouées avec succès. Je ne déclare pas la Phase B validée : les P2/P3 résiduels restent ouverts et un nouvel audit indépendant est nécessaire avant d’envisager la Phase C.
