# Phase B4 — Audit indépendant post-corrections P1

**Date :** 2026-11-25  
**Type :** audit READ-READONLY indépendant. Aucun fichier source, test, configuration ou migration n’a été modifié.

## A. Résumé exécutif

| Élément | Verdict |
|---|---|
| **P1-1 — Escalade de privilèges** | **Fermé et vérifié** |
| **P1-2 — Exposition des données personnelles** | **Non fermé — contourné** |
| **P1-3 — Fuite dans les journaux d’audit** | **Non fermé — contourné** |
| Non-régression globale | Aucune régression critique détectée |
| Décision finale | **NON VALIDABLE** |

Deux vulnérabilités P1 restent exploitables :

1. Le masquage des numéros est contournable par un **oracle de recherche** (`pagination.total`) et par la **lecture du corps des conversations** après délégation de `admin:conversation:read`.
2. La rédaction des journaux ne s’applique qu’à `/api/admin/audit-logs`. La route marchande `/api/audit` renvoie les métadonnées brutes, et les valeurs libres ou les clés dynamiques contenant un numéro ne sont pas rédigées.

Les tests ajoutés en B3 passent, mais ils ne couvrent pas ces scénarios. Le rapport B3 annonce donc une fermeture partiellement inexacte.

---

## B. Vérification P1-1

### Scénarios testés

1. Délégation de `admin:role:manage` par un SUPER_ADMIN.
2. Délégation de `admin:settings:write`.
3. Délégation de `admin:pii:phone:read`.
4. Auto-promotion d’un ADMIN.
5. Promotion d’un autre ADMIN en SUPER_ADMIN.
6. Création d’un SUPER_ADMIN via `POST /api/admin/roles/admins`.
7. Modification de rôle par un SUPPORT.
8. Contournement via les paramètres, les overrides, les merchants ou les autres routes admin.
9. Injected DB row `('admin','admin:role:manage',true)` (analyse statique).
10. Variantes de noms / permissions inconnues.

### Résultats

Tous les scénarios d’élévation sont bloqués :

- `rbac.py:104-110` définit `NON_DELEGABLE_PERMISSIONS` avec exactement `admin:role:manage`, `admin:settings:write`, `admin:pii:phone:read`.
- `admin_permission_service.py:48-51` ignore ces permissions dans `effective_permissions()` même si une ligne existe déjà en base.
- `admin_roles.py` refuse avant mutation :
  - création/promotion SUPER_ADMIN (`admin.role.super_admin_creation_denied`, `admin.role.super_admin_promotion_denied`) ;
  - auto-changement de rôle (`admin.role.self_change_denied`) ;
  - délégation non autorisée (`admin.role.permission_delegation_denied`).
- Les permissions inconnues sont rejetées par `Permission(payload.permission)` ; les variantes de casse/séparateurs ne sont pas acceptées.
- Les refus explicites sont journalisés avec `status="denied"` et ne modifient pas les rôles.

### Preuves techniques

- Code : `rbac.py`, `admin_permission_service.py`, `admin_roles.py`, `deps.py`.
- Tests exécutés : `test_admin_b3_escalation.py` : **9 passed**.
- Tests existants : `test_admin_roles_settings.py`, `test_admin_auth.py` : verts.

### Éventuelles voies de contournement

Aucune voie d’élévation de privilèges trouvée. Deux points non bloquants sont documentés :

- **P2** : pas de contrainte DB `CHECK`/trigger interdisant l’insertion d’une ligne override non délégable ; l’effet autorisation est neutralisé en code, mais la défense en profondeur est incomplète.
- **P2** : les refus levés par `require_admin_permission` (403 générique) ne sont pas journalisés ; seuls les refus explicites `_deny` et PII le sont. Le rapport B3 dit « les opérations refusées sont journalisées », ce qui est donc partiellement inexact.

**Conclusion P1-1 : Fermé.**

---

## C. Vérification P1-2

### Endpoints examinés

`/api/admin/merchants` (liste, détail, `/phone`), `/api/admin/businesses` (liste, détail, `/phone`), `/api/admin/whatsapp`, `/api/admin/transactions`, `/api/admin/dashboard`, `/api/admin/audit-logs`, `/api/admin/settings`, `/api/admin/integrations`, `/api/admin/roles`.

### Rôles testés

SUPPORT, ADMIN, SUPER_ADMIN, MERCHANT_OWNER, plus les appels non authentifiés.

### Contrôles correctement appliqués

- `phone_number`, `phone_e164`, `wa_id_e164`, `display_phone_number` sont masqués par `admin_pii.mask_phone()` dans les listes et détails merchants/businesses.
- `/admin/whatsapp/status` masque `display_phone_number` et le `phone_number_id` partiellement.
- Les deux endpoints `/phone` exigent `get_current_admin_user` + `admin:pii:phone:read`, permission SUPER_ADMIN uniquement et non délégable.
- Aucun `POST/PATCH/PUT /phone` alternatif ; `extra="forbid"` sur les payloads.

### Contournements reproduits

1. **Oracle de recherche (P1 résiduel)**  
   Commande : script `/tmp/opencode/b4-repro.py` sur SQLite temporaire.  
   - Appel SUPPORT : `GET /api/admin/merchants?search=228%2090%2012`  
   - Résultat : `status 200`, `pagination.total = 1`, numéro affiché `+•••••••3456`.  
   Le nombre de correspondances confirme le préfixe ; avec les 4 derniers chiffres déjà visibles, un attaquant peut reconstruire le numéro complet sans permission PII, sans motif et sans audit. Fichier : `admin_merchants.py:list_merchants:89-99,108-112`.

2. **Motif « substantiel » non appliqué (P1 résiduel)**  
   - `GET /api/admin/merchants/{id}/phone?reason=          ` avec SUPER_ADMIN.  
   - Résultat : `status 200`, numéro complet renvoyé. `min_length=10` accepte 10 espaces.  
   Fichiers : `admin_merchants.py:248`, `admin_businesses.py:109`.

3. **Corps de conversation lisible par SUPPORT après délégation (P1 résiduel)**  
   - SUPER_ADMIN délègue `admin:conversation:read` à SUPPORT : `200`.  
   - SUPPORT lit `GET /api/admin/whatsapp/conversations/{id}?reason=aaaaa` : `200`, et le corps contenant `+22890123456` est renvoyé.  
   `ADMIN_CONVERSATION_READ` est délégable (`rbac.py:104-110` ne contient pas cette permission) et le motif n’exige que 5 caractères (`admin_whatsapp.py:141`). Fichiers : `admin_whatsapp.py:141-183`, `rbac.py:104-110`.

4. **Champs libres transactionnels (P2/P1 selon contenu)**  
   `admin_transactions.py:_transaction_dict` renvoie `description` et `reference` sans rédaction ; un numéro saisi dans une description est lisible par ADMIN sans PII permission.

5. **Oracle d’existence (P3)**  
   Les endpoints `/phone` cherchent la cible avant de vérifier la permission : 404 si inexistant, 403 si existant. Aucun chiffre n’est renvoyé, mais l’existence est révélée et les refus sur ID invalide ne sont pas audités.

### Écarts d’erreur

Aucun message d’erreur ne contient de numéro. Les différences 404/403/422 constituent un oracle d’existence uniquement.

**Conclusion P1-2 : Non fermé.**

---

## D. Vérification P1-3

### Clés et structures testées

`wa_id`, `wa_id_e164`, `phone_number_id`, `display_phone_number`, `phone_number`, `phone_e164`, variantes CamelCase/majuscules/tirets/underscores, objets imbriqués, listes d’objets, clés dynamiques, valeurs libres.

### Contrôles correctement appliqués

- `admin_audit_logs._safe_metadata()` normalise les clés et couvre bien les six noms demandés et leurs variantes.
- Les containers dict/list/tuple sont parcourus récursivement.
- `whatsapp.identity.linked`, `proof_revoked` et `reassignment_blocked` sont rédigés sur `/api/admin/audit-logs`.
- Les métadonnées ordinaires (`reason`, `status`, `fields`) restent lisibles.

### Contournements reproduits

1. **Route `/api/audit` non rédigée (P1 résiduel)**  
   - Création d’un `AuditLog` `whatsapp.identity.linked` avec `wa_id`, `wa_id_e164`, `phone_number_id` complets, `business_id` renseigné.  
   - Appel marchand : `GET /api/audit?business_id=...`.  
   - Résultat : `status 200`, `raw wa_id leaked: True`, `raw phone_number_id leaked: True`.  
   Fichier : `backend/app/api/routes/audit.py:_to_read:17-35` utilise `json.loads` brut, pas `_safe_metadata`.

2. **Valeurs libres non inspectées (P1 résiduel)**  
   - Métadonnées `{"note":"appelez +22890123456", "sender":"+22890123456", "22890123456":"client"}`.  
   - `GET /api/admin/audit-logs?action=admin.test.freetext` → `200`.  
   - Résultat : `free text phone leaked: True`, `dynamic key phone leaked: True`.  
   Fichier : `admin_audit_logs.py:_sanitize:53-63` (les valeurs scalaires sont renvoyées telles quelles ; les clés ne sont pas rédigées).

3. **Faux positifs / faux négatifs (P3)**  
   - `link_code_id`, `country_code`, `reason_code`, `phonebook` sont masqués par le terme « code » ou « phone », ce qui réduit la valeur forensic.  
   - `msisdn`, `contact`, `participant`, `sender`, `channel_user_id` ne sont pas dans la liste et ne sont pas détectés par valeur.

4. **Stockage en clair ( limitation déjà documentée)**  
   `record_audit()` écrit toujours les métadonnées brutes ; seuls les chemins de lecture sont durcis. Les lignes historiques ne sont pas modifiées (conforme à la consigne).

**Conclusion P1-3 : Non fermé.**

---

## E. Non-régression

### Commandes réellement exécutées

```bash
cd "/home/nestor/Documents/Bizsense ai/backend"

BIZ_TEST_DB_PATH=/tmp/b4-sqlite.db .venv/bin/pytest -o addopts= --disable-warnings -q \
  app/tests/test_admin_b3_escalation.py app/tests/test_admin_b3_pii.py \
  app/tests/test_admin_b3_audit_redaction.py app/tests/test_admin_auth.py \
  app/tests/test_admin_bootstrap.py app/tests/test_admin_dashboard.py \
  app/tests/test_admin_roles_settings.py app/tests/test_admin_supervision.py \
  app/tests/test_admin_whatsapp.py app/tests/test_admin_migration.py

BIZ_TEST_DB_PATH=/tmp/b4-sqlite-full.db .venv/bin/pytest -o addopts= --disable-warnings -q

docker run -d --name bizsense-b4-pg2 -e POSTGRES_PASSWORD=bizsense_test \
  -e POSTGRES_DB=bizsense_test -p 55434:5432 postgres:16
BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://postgres:bizsense_test@127.0.0.1:55434/bizsense_test' \
  .venv/bin/pytest -o addopts= --disable-warnings -q \
  app/tests/test_migration_0013_admin_foundation.py::test_postgres_upgrade_downgrade_roundtrip_and_constraints \
  app/tests/test_phase11_identity_phase1.py::test_alembic_migration_postgres \
  app/tests/test_phase12_phone_verification.py::test_migration_postgres \
  app/tests/test_phase12b_security_hardening.py::test_web_whatsapp_collision_on_postgres_migrated_to_head
docker rm -f bizsense-b4-pg2
```

Une première tentative PostgreSQL sur un conteneur à peine démarré a produit 4 erreurs de connexion ; après stabilisation du conteneur, les 4 tests ont été réexécutés et sont passés. Seul le résultat stable est retenu.

### Résultats exacts

- Tests ciblés Admin + B3 : **43 passed**.
- Suite SQLite complète : **527 passed, 4 skipped**.
- PostgreSQL 16 jetable : **4 passed** (les 4 tests normalement ignorés).
- Conteneurs jetables supprimés.
- Reproductions manuelles : 7 scénarios exécutés sur `/tmp/b4-repro.sqlite`, tous sans toucher aux bases du projet.

Versions : Python 3.14.4, pytest 8.3.4, Docker 29.1.3, PostgreSQL 16.16.

### Non-régression confirmée

- Séparation des tokens admin/marchand : intacte (`test_admin_auth.py`).
- Bootstrap CLI : intact (`test_admin_bootstrap.py`, test B3).
- Journaux, WhatsApp, commerçants, businesses, intégrations, dashboard : tests verts.
- Protections téléphoniques P1–P4 de la Phase 2 : aucun changement B3 détecté, tests dédiés verts dans la suite complète.

---

## F. Risques résiduels P2/P3

### Confirmés

- **P2-1** concurrence sur le dernier SUPER_ADMIN (`admin_roles.py:223-239`, `admin_permission_service.py:131-138`).
- **P2-2** `admin_token_version += 1` non atomique (`admin_permission_service.py:117`, `admin_roles.py:245`).
- **P2-3** limiteur en mémoire par `(IP,email)` (`core/rate_limit.py:8-47`).
- **P2-4** motif conversation 5 caractères + permission délégable.
- **P2-5** absence de motif sur les mutations réussies de rôles/permissions/paramètres (le motif n’a été ajouté qu’aux refus).
- **P2-6** `backend_api` déclaré `available` sans probe réel (`admin_integrations.py:74`).
- **P2-7** `conftest.py` construit le schéma avec `create_all`, pas Alembic.
- **P2-8** identifiants SUPER_ADMIN acceptés par `POST /api/auth/login` → token `type=access` (`auth.py:219-272`) ; reproduit : `status 200 token_type bearer`.
- **P3** tokens legacy sans `pwd`, `jti` inutilisé, TTL admin 24 h, `admin_token_version` exposé, `merchant_admin_actions` sans validation de cible, heuristiques dashboard, dérive `server_default`, plan non coché, `main()` du CLI non testé.

### Partiellement corrigés

- `display_phone_number` est masqué dans les surfaces admin mais reste complet dans `whatsapp_status.py` marchand (numéro public de la plateforme, intentionnel).
- Statut WhatsApp toujours sans libellé « non vérifié » explicite.

### Non vérifiables pendant cet audit

- Déploiement Render, contenu réel des variables d’environnement de production, absence de comptes réels créés hors temporaire.

### Incohérences documentaires

- `docs/ADMIN_PHASE_B3_SECURITY_FIX_REPORT.md` affirme « les opérations refusées sont journalisées » : vrai uniquement pour les refus explicites, pas pour les 403 de `require_admin_permission`.
- La section risques B3 omet l’oracle de recherche, `/api/audit`, les valeurs libres, la dérive `create_all` et plusieurs P3 listés ci-dessus.
- `docs/ADMIN_PHASE_B_SECURITY_AUDIT.md` reste absent, comme constaté en B3.

---

## G. Recommandations

### Indispensables avant la Phase C

1. Supprimer `User.phone_number` du filtre de recherche admin, ou exiger `admin:pii:phone:read` + motif audité pour toute recherche par téléphone, et neutraliser l’oracle `pagination.total`.
2. Renforcer les motifs : `.strip()`, longueur minimale supérieure, rejet des chaînes de repetition/espaces, sur les endpoints `/phone` et conversation.
3. Rendre `ADMIN_CONVERSATION_READ` non délégable, ou exiger `admin:pii:phone:read` pour lire `body_text` ; rédiger les motifs téléphoniques dans le corps des messages.
4. Centraliser la rédaction des métadonnées dans une couche de sérialisation `AuditLog` utilisée par `/api/admin/audit-logs` **et** `/api/audit` ; ajouter la rédaction par valeur et par clé dynamique.
5. Rédiger ou masquer les motifs téléphoniques dans `description`/`reference` des transactions admin.

### Indispensables avant production

- Traiter tous les P2 ci-dessus, en priorité P2-1, P2-2, P2-3 et P2-8.
- Exécuter la suite complète sur PostgreSQL, pas seulement les 4 tests ciblés.
- Mettre à jour les documents de statut pour refléter l’état réel des P1 et des P2.

---

## H. État Git

- `git status --short --untracked-files=all` exécuté avant et après l’audit : **75 lignes avant, 75 lignes après, diff vide**.
- Aucun fichier source, test, configuration ou migration n’a été modifié.
- Seul ce rapport `docs/ADMIN_PHASE_B4_SECURITY_AUDIT.md` est ajouté, conformément à la consigne.
- Les fichiers temporaires sont hors dépôt (`/tmp/opencode/...`), et les bases SQLite/PostgreSQL utilisées étaient jetables et supprimées.

---

## Décision finale

**NON VALIDABLE**

P1-1 est fermé, mais P1-2 et P1-3 restent exploitables par des voies non couvertes par les tests B3. La Phase C ne doit pas commencer sur la base de ce rapport. La validation de la production reste conditionnée au traitement des P2/P3.
