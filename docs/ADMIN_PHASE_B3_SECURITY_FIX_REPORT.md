# Phase B3 — Rapport de correction des P1 admin

**Date :** 2026-11-25  
**Périmètre :** backend administration uniquement. Aucun frontend, aucun déploiement, aucune base de production.

## 1. Vulnérabilités initiales

- **P1-1 — Escalade de privilèges** : un ADMIN pouvait recevoir `admin:role:manage` par override, puis créer un SUPER_ADMIN ou se promouvoir lui-même.
- **P1-2 — Exposition PII** : SUPPORT et ADMIN recevaient les numéros de téléphone et identifiants WhatsApp complets via `/admin/merchants` et `/admin/businesses`.
- **P1-3 — Fuite dans les journaux** : `_safe_metadata` ne masquait pas `wa_id`, `wa_id_e164`, `phone_number_id`, `phone_e164`.

Le fichier `docs/ADMIN_PHASE_B_SECURITY_AUDIT.md` demandé dans la consigne **n’existe pas** dans le dépôt. La source utilisée est l’audit indépendant livré en conversation, complété par `docs/ADMIN_PHASE_B_REPORT.md` et `docs/superpowers/plans/2026-11-25-admin-backend.md`.

## 2. Fichiers modifiés

### Modifiés

- `backend/app/core/rbac.py`
- `backend/app/services/admin_permission_service.py`
- `backend/app/api/routes/admin_roles.py`
- `backend/app/api/routes/admin_merchants.py`
- `backend/app/api/routes/admin_businesses.py`
- `backend/app/api/routes/admin_whatsapp.py`
- `backend/app/api/routes/admin_audit_logs.py`

### Créés

- `backend/app/services/admin_pii.py`
- `backend/app/tests/test_admin_b3_escalation.py`
- `backend/app/tests/test_admin_b3_pii.py`
- `backend/app/tests/test_admin_b3_audit_redaction.py`
- `docs/ADMIN_PHASE_B3_SECURITY_FIX_REPORT.md`

Aucune migration n’a été créée ou modifiée. Les migrations 0011, 0012 et 0013 sont intactes.

## 3. Corrections précises

### P1-1

- Ajout de `NON_DELEGABLE_PERMISSIONS` dans `rbac.py` : `admin:role:manage`, `admin:settings:write`, `admin:pii:phone:read`.
- Ajout de `is_delegable_admin_permission()`.
- `set_role_permission()` refuse désormais toute permission non délégable, et `effective_permissions()` ignore aussi les lignes de base déjà présentes pour ces permissions (défense en profondeur).
- `PUT /api/admin/roles/permissions` refuse et journalise toute tentative de délégation non autorisée (`admin.role.permission_delegation_denied`, statut `denied`).
- `POST /api/admin/roles/admins` refuse la création d’un SUPER_ADMIN via l’API (`admin.role.super_admin_creation_denied`).
- `PATCH /api/admin/roles/admins/{id}` refuse :
  - toute promotion vers `super_admin` (`admin.role.super_admin_promotion_denied`) ;
  - tout changement du rôle de son propre compte (`admin.role.self_change_denied`).
- Les opérations refusées sont journalisées sans mot de passe, token ni numéro, puis renvoient une erreur avant toute mutation.
- La réponse de `GET /api/admin/roles` expose désormais `delegable_admin_permissions` et `non_delegable_admin_permissions` au lieu d’une liste unique.

### P1-2

- Ajout de la permission `admin:pii:phone:read`, attribuée uniquement à `SUPER_ADMIN` via `ADMIN_PERMISSIONS`, et non délégable.
- Nouveau service central `admin_pii.py` :
  - `mask_phone()` : ne laisse voir que les 4 derniers chiffres ;
  - `mask_last()` : masquage générique pour identifiants techniques.
- `GET /api/admin/merchants`, `/merchants/{id}`, `/businesses`, `/businesses/{id}` masquent désormais :
  - `phone_number`, `phone_e164`, `wa_id_e164`, `display_phone_number`.
- `/api/admin/whatsapp/status` masque aussi `display_phone_number`, et les conversations utilisent le masquage centralisé.
- Nouveaux endpoints dédiés aux numéros complets :
  - `GET /api/admin/merchants/{id}/phone?reason=…`
  - `GET /api/admin/businesses/{id}/phone?reason=…`
  - permission `admin:pii:phone:read` obligatoire, motif d’au moins 10 caractères, audit `admin.pii.phone.read` avec auteur, cible, motif et statut. Les numéros complets ne sont jamais recopiés dans les métadonnées d’audit.
- La recherche par téléphone reste fonctionnelle côté base (le filtrage porte sur la valeur réelle, la réponse est masquée).

### P1-3

- `admin_audit_logs._safe_metadata()` remplace le filtre de sous-chaînes par :
  - normalisation des clés (casse, `_`, `-`, espaces ignorés) ;
  - liste de noms sensibles normalisés : `waid`, `waide164`, `whatsappid`, `phonenumberid`, `displayphonenumber`, `phonenumber`, `phonee164`, `phone`, `e164` ;
  - correspondance exacte, préfixe ou suffixe, en plus de l’ancien denylist `token|secret|password|code|hash|payload|authorization` ;
  - parcours récursif des dictionnaires, listes et tuples ;
  - masquage de la valeur sensible via `mask_last()` au lieu de suppression pure.
- Les journaux historiques ne sont pas modifiés en base ; la rédaction est appliquée à la lecture par l’endpoint Admin.

## 4. Permissions ajoutées ou modifiées

| Permission | Ajout | Attribution | Délégable |
|---|---|---|---|
| `admin:pii:phone:read` | Oui | SUPER_ADMIN uniquement | Non |
| `admin:role:manage` | Existante | SUPER_ADMIN | **Non** (désormais) |
| `admin:settings:write` | Existante | SUPER_ADMIN | **Non** (désormais) |
| Permissions finance / commerçant | Inchangées | MERCHANT_OWNER | Jamais délégables à un admin |

## 5. Nouveaux tests

- `test_admin_b3_escalation.py` : 9 tests
  - délégation de `admin:role:manage` refusée ;
  - délégation de `admin:settings:write` refusée ;
  - délégation de `admin:pii:phone:read` refusée ;
  - ADMIN ne peut pas s’auto-promouvoir ;
  - création d’un SUPER_ADMIN via API refusée ;
  - ADMIN ne peut pas créer de SUPER_ADMIN ni modifier les paramètres ;
  - SUPPORT ne peut pas changer son rôle ;
  - permission inconnue refusée ;
  - bootstrap CLI toujours conforme.
- `test_admin_b3_pii.py` : 5 tests
  - SUPPORT et ADMIN ne reçoivent que des numéros masqués (listes et détails) ;
  - recherche par téléphone toujours fonctionnelle ;
  - contournement par ID refusé avec audit `denied` ;
  - accès complet autorisé uniquement avec motif valide et audit sans numéro ;
  - données métier inchangées.
- `test_admin_b3_audit_redaction.py` : 3 tests
  - rédaction des clés connues ;
  - variantes de casse, tirets, camelCase, objets imbriqués et listes ;
  - endpoint `/api/admin/audit-logs` sans identifiants complets, événements WhatsApp toujours exploitables.

## 6. Commandes réellement exécutées

```bash
cd "/home/nestor/Documents/Bizsense ai/backend"

BIZ_TEST_DB_PATH=/tmp/bizsense-b3.db .venv/bin/pytest \
  app/tests/test_admin_auth.py \
  app/tests/test_admin_roles_settings.py \
  app/tests/test_admin_supervision.py \
  app/tests/test_admin_whatsapp.py -q --disable-warnings

BIZ_TEST_DB_PATH=/tmp/bizsense-b3.db .venv/bin/pytest \
  app/tests/test_admin_b3_escalation.py -q --disable-warnings

BIZ_TEST_DB_PATH=/tmp/bizsense-b3.db .venv/bin/pytest \
  app/tests/test_admin_b3_pii.py -q --disable-warnings

BIZ_TEST_DB_PATH=/tmp/bizsense-b3.db .venv/bin/pytest \
  app/tests/test_admin_b3_audit_redaction.py -q --disable-warnings

BIZ_TEST_DB_PATH=/tmp/bizsense-b3-full.db .venv/bin/pytest --disable-warnings

docker run -d --name bizsense-pg-b3 \
  -e POSTGRES_PASSWORD=bizsense_test -e POSTGRES_DB=bizsense_test \
  -p 55432:5432 postgres:16

BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://postgres:bizsense_test@127.0.0.1:55432/bizsense_test' \
  .venv/bin/pytest --disable-warnings -q \
  app/tests/test_migration_0013_admin_foundation.py::test_postgres_upgrade_downgrade_roundtrip_and_constraints \
  app/tests/test_phase11_identity_phase1.py::test_alembic_migration_postgres \
  app/tests/test_phase12_phone_verification.py::test_migration_postgres \
  app/tests/test_phase12b_security_hardening.py::test_web_whatsapp_collision_on_postgres_migrated_to_head

docker rm -f bizsense-pg-b3
```

## 7. Résultats exacts

- Tests admin existants ciblés : **21 passed**.
- `test_admin_b3_escalation.py` : **9 passed**.
- `test_admin_b3_pii.py` : **5 passed**.
- `test_admin_b3_audit_redaction.py` : **3 passed**.
- Suite backend SQLite complète : **527 passed, 4 skipped**.
- Suite PostgreSQL jetable (4 tests précédemment ignorés) : **4 passed**.
- Conteneur PostgreSQL supprimé après exécution.
- Aucun compte SUPER_ADMIN réel créé : le bootstrap a été exercé uniquement sur des bases SQLite temporaires via les tests.
- Aucune base de production, aucun déploiement, aucune migration du projet n’a été touché.

## 8. Limites restantes

- Le frontend n’a pas été modifié ; les nouveaux endpoints de numéros complets ne seront consommés qu’en Phase C.
- La rédaction P1-3 est appliquée à la lecture ; les lignes d’audit historiques contenant déjà des identifiants complets restent stockées telles quelles en base.
- Les métadonnées d’audit de nouveaux événements WhatsApp continuent d’être écrites telles quelles par les services métier ; seul le chemin de lecture Admin est durci.
- Aucun test de charge ni de concurrence n’a été ajouté (P2 connu).

## 9. Risques P2/P3 non traités

- Protection du dernier SUPER_ADMIN sensible à la concurrence (TOCTOU).
- Incréments de `admin_token_version` non atomiques.
- Limiteur de connexion en mémoire, par `(IP, email)`.
- Motif de lecture des conversations trop court (5 caractères) et permission délégable.
- Changements de rôle / paramètres sans motif obligatoire.
- `backend_api` déclaré `available` sans contrôle réel ; statut WhatsApp non marqué « non vérifié ».
- `jti` non utilisé, token admin TTL 24 h, tokens legacy sans `pwd` acceptés.
- Token admin encore obtainable via `/api/auth/login` (P2-8 de l’audit).
- PostgreSQL validé uniquement pour les 4 tests ciblés, pas pour la suite complète.

## 10. Conclusion

Les trois P1 identifiés sont corrigés et couverts par des tests de régression réellement exécutés. La Phase B3 peut être soumise à un nouvel audit indépendant.

Je **ne déclare pas la Phase B validée** pour autant : les P2/P3 listés ci-dessus restent ouverts, et la validation finale dépendra du nouvel audit et de la décision utilisateur. La Phase C n’a pas été démarrée.
