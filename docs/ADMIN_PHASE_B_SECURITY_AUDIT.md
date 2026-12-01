# ADMIN PHASE B — Audit indépendant de sécurité (READ-ONLY)

- **Date d'audit :** 2026-11-25
- **Périmètre :** backend BizSense, Phase B Admin (routes `/api/admin/*`, auth admin, RBAC, bootstrap, PII, journaux, isolation, migrations, config)
- **Mode :** READ-ONLY. Aucun fichier applicatif/config/migration/test modifié. Aucun bootstrap exécuté. Aucune donnée métier modifiée. Aucune base de production touchée. Aucun service externe contacté. Aucun déploiement. Aucune Phase C démarrée.
- **État du dépôt observé :** l'arbre de travail contenait déjà des modifications et fichiers non suivis avant et pendant l'audit (constaté par `git status --short`). L'audit a été mené sur l'état courant. Les fichiers admin audités ont été modifiés par un autre intervenant pendant la session (observé par horodatage mtimes 22:48–22:53 UTC sur `admin_audit_logs.py`, `admin_businesses.py`, `admin_merchants.py`, `admin_pii.py`, `test_admin_b3_pii.py`) ; les preuves empiriques ont été rejouées sur l'état stabilisé final.
- **Preuve READ-ONLY :** seules créations hors dépôt par l'auditeur : scripts jetables `/tmp/audit_probe.py` (sonde adversariale), bases SQLite temporaires `/tmp/audit_*.db`, conteneur PostgreSQL 16 jetable `bizsense-pg-audit` sur `127.0.0.1:55441`, et le présent rapport `docs/ADMIN_PHASE_B_SECURITY_AUDIT.md`. `git status --short` final ne montre aucun fichier applicatif modifié par l'audit en dehors de ce rapport.

## A. Résumé exécutif

L'audit confirme que les contrôles de base Phase B sont globalement présents et effectifs : séparation des tokens admin/marchand (`type=admin_access` vs `access`), dépendance centrale `get_current_admin_user` avec vérification de type, rôle non-marchand, statut actif, `admin_token_version` (révocation), empreinte mot de passe, et RBAC central `require_admin_permission`. Les bornes SUPPORT/ADMIN/SUPER, la protection du dernier SUPER_ADMIN, l'interdiction de création/promotion SUPER_ADMIN via API, l'interdiction de délégation des permissions non délégables, le masquage PII par défaut avec accès complet journalisé/motivé, l'immutabilité des routes audit, et l'absence d'exposition de secrets/tokens dans les réponses admin vérifiées sont confirmés par lecture de code et preuves empiriques.

Trois écarts ont été identifiés. **P1 (bloquant avant Phase C)** : les refus 403 produits par la dépendance RBAC centrale `require_admin_permission` ne sont pas journalisés dans `audit_logs`, créant un angle mort de détection. **P2** : l'endpoint `GET /api/admin/transactions` accepte silencieusement les noms de paramètres `type` et `status` (non câblés) en retournant 200 sans filtre, alors que `type_filter`/`status_filter` invalide retourne 400 ; risque d'erreur de supervision. **P2** : les messages de login admin distinguent "Merchant accounts cannot access administration" et "Inactive user" après vérification du mot de passe, exposant un oracle d'état de compte. Des risques résiduels P3 (rate limit en mémoire mono-processus, motif conversation court, exposition `admin_token_version`, endpoint `admin-actions` sans 404 utilisateur inexistant, `APP_ENV=staging` dans `render.yaml`) doivent être traités avant production.

**Décision : VALIDABLE SOUS RÉSERVE.**

## B. Tableau des vulnérabilités / écarts

| ID | Sévérité | Fichier / endpoint | Fonction / composant | Scénario reproductible | Impact | Recommandation |
|---|---|---|---|---|---|---|
| V-01 | **P1** | `backend/app/api/deps.py` — dépendance utilisée par tous les `/api/admin/*` protégés par permission | `require_admin_permission._check` (lève `HTTPException 403 "Permission denied"` sans `record_audit`) | Sonde : SUPPORT authentifié appelle `GET /api/admin/transactions` puis `GET /api/admin/settings` → 403/403 ; `GET /api/admin/audit-logs?page_size=100` avant=26, après=26. Aucun événement d'accès refusé créé. | Angle mort de détection/supervision : tentatives d'accès non autorisé, sondage de privilèges et compromission de compte admin non tracés par le journal central. | Journaliser les refus RBAC centraux (action dédiée ex. `admin.access.denied`, actor, permission/resource, IP, status=denied, métadonnées non sensibles). Conserver le comportement 403. |
| V-02 | **P2** | `backend/app/api/routes/admin_transactions.py` — `GET /api/admin/transactions` | `list_transactions` accepte `type_filter`/`status_filter` mais pas `type`/`status` | Sonde : `?type=not-a-type` → 200 items=[] (filtre ignoré) ; `?type_filter=not-a-type` → 400 "Unknown transaction type". `?status=not-a-status` → 200 ; `?status_filter=not-a-status` → 400. | Un client/UI utilisant `type` ou `status` obtient une réponse 200 non filtrée ou incorrectement interprétée, avec faux sentiment de supervision/conformité. | Rejeter explicitement les alias non supportés ou les accepter avec validation identique ; idéalement schéma strict (`extra=forbid`) ou validation manuelle des query params connus. |
| V-03 | **P2** | `backend/app/api/routes/admin_auth.py` — `POST /api/admin/auth/login` | `admin_login` | Après mot de passe correct : compte marchand admin-inéligible → 403 "Merchant accounts cannot access administration" ; compte admin inactif → 403 "Inactive user". (Lecture code : lignes ~login, vérifications post-auth). | Oracle d'état de compte/rôle. Facilite l'énumération ciblée si un attaquant possède/guess des credentials ou observe les réponses. | Uniformiser les réponses post-auth sensibles (message générique) ou accepter le risque documenté ; journaliser les cas. Ne pas affaiblir les contrôles. |
| V-04 | **P3** | `backend/app/api/routes/admin_merchants.py` — `GET /{user_id}/admin-actions` | `merchant_admin_actions` | Lecture code : la requête sélectionne `AuditLog` par `resource_id=user_id` sans vérifier l'existence/rôle du user ciblé. Un ID inconnu retourne 200 avec liste vide (comportement cohérent avec le pattern SQL, mais pas de 404 métier). | Validation faible/forme incohérente avec les autres endpoints marchands qui renvoient 404. Pas d'IDOR prouvé, mais signal de qualité et de surface d'énumération de forme. | Vérifier l'existence du marchand cible (404) avant pagination, comme `security-events`/`phone`. |
| V-05 | **P3** | `backend/app/core/rate_limit.py` — login admin | `LoginRateLimiter` en mémoire, commentaire "Redis requis multi-workers" | Lecture code : stockage en mémoire process-local. | En déploiement multi-workers, la limite de tentatives est divisée par worker ; protection brute-force affaiblie. | Avant production multi-workers : rate limit distribué (Redis) ou équivalent infrastructure, avec tests adaptés. |
| V-06 | **P3** | `backend/app/api/routes/admin_whatsapp.py` — `GET /conversations/{id}` | `read_conversation` `reason` Query `min_length=5` | Lecture code : motif 5 caractères accepté (vs 10 pour PII phone). | Justification d'accès au contenu de conversation potentiellement trop faible pour auditabilité. | Aligner à min 10 (ou plus) et message descriptif ; ne pas modifier sans décision produit/sécurité. |
| V-07 | **P3** | `backend/app/api/routes/admin_roles.py` / sérialisation admin | `list_admins` expose `admin_token_version` | Lecture code/historique : champ interne de révocation exposé. | Métadonnée interne inutilement exposée ; valeur faible, mais principe du moindre détail. | Masquer sauf besoin opérationnel explicite. |
| V-08 | **P3** | `render.yaml` | config déploiement | `APP_ENV=staging` ; `validate_runtime_security` est bloquant principalement en production (`main.py`). | Risque de dérive config si staging/promu prod sans bascule stricte des garde-fous. | Avant production : `APP_ENV=production`, secrets réels, vérification `validate_runtime_security` bloquante, revue CORS/secrets/provider. |

## C. Contrôles validés

| Contrôle | Preuve (code) | Preuve (comportement) | Statut |
|---|---|---|---|
| Auth admin obligatoire sur routes `/api/admin/*` auditées | Tous les routeurs utilisent `require_admin_permission(...)` ou `get_current_admin_user` ; `deps.py` | Sonde A : 19 routes admin → 401/403 sans token. | **Validé** |
| Token marchand refusé sur routes admin | `get_current_admin_user` rejette `MERCHANT_OWNER` (403) ; décode `admin_access` | Sonde B : 19 routes admin avec token marchand `access` → 401/403. | **Validé** |
| Token admin refusé sur routes marchand | `get_current_user` exige `type == access` (`deps.py`) | Sonde C : `/api/auth/me`, `/api/transactions`, `/api/sales`, `/api/audit` avec token admin → 401/403. | **Validé** |
| Séparation type token / claims admin | `security.create_admin_access_token` inclut `type=admin_access, ver, jti, pwd` ; `decode_admin_access_token` requiert `sub,exp,iat,type,ver,jti` | Sonde Q : mauvaise signature 401, `ver` périmé 401, sub marchand avec token admin forgé/signé correctement côté structure → 403 "Merchant account cannot access administration". | **Validé** |
| RBAC SUPPORT/ADMIN/SUPER | `rbac.py` ROLE_PERMISSIONS ; `require_admin_permission` ; `admin_permission_service.has_admin_permission` | Sonde D/E/F : SUPPORT bloqué sur transactions/audit/roles/settings/conversation/suspension/phone ; ADMIN bloqué sur roles/settings/phone/conversation ; SUPER accès roles/settings/audit/phone. | **Validé** |
| Escalade via rôles/overrides bloquée | `admin_roles.py` refuse création/promotion `super_admin`, auto-changement rôle, délégation non délégable, override rôle marchand, strip permissions SUPER_ADMIN ; `rbac.NON_DELEGABLE_PERMISSIONS` inclut `admin:role:manage, admin:settings:write, admin:pii:phone:read` | Sonde G : tous refusés (400/403/422 selon cas) ; délégation légitime `admin:transaction:read` effective live puis révocation effective live. | **Validé** |
| Révocation sessions / logout | `admin_auth.logout` incrémente `admin_token_version` ; `revoke-sessions` ; `get_current_admin_user` compare `payload["ver"]` | Sonde H : logout 200 puis ancien token 401 "Administrative session revoked" ; revoke-sessions idem ; admin désactivé → 401/403. | **Validé** |
| Protection dernier SUPER_ADMIN | `admin_roles.py` vérifie `count_active_super_admins` avant désactivation/démotion | Sonde I : désactivation dernier SUPER_ADMIN 409 ; démotion 400/409. | **Validé** |
| PII masqué par défaut | `admin_pii.mask_phone` (4 derniers chiffres) ; `admin_merchants`/`admin_businesses` utilisent masquage | Sonde J : liste marchands `phone_e164` masqué (`+•••••••3456`). `test_admin_b3_pii.py` passe. | **Validé** |
| PII complet : permission dédiée + motif + audit | `admin_merchants.read_merchant_phone` / `admin_businesses` équivalent : `reason` min 10, contrôle `ADMIN_PII_PHONE_READ`, `record_audit` success/denied | Sonde J : SUPER accès complet 200 avec numéro complet ; audit contient success+denied. | **Validé** |
| Sanitization journaux audit | `admin_audit_logs._SENSITIVE_KEY`, `_SENSITIVE_NAMES` (phone/waid/e164...), `_sanitize` masque via `mask_last` | Lecture code ; `test_admin_b3_pii.py` vérifie métadonnées sans numéro complet. | **Validé** |
| Immuabilité journaux admin | `admin_audit_logs.py` expose seulement GET | Sonde L : PUT/DELETE/PATCH `/api/admin/audit-logs` → 404/405. | **Validé** |
| Pas de secrets exposés par routes admin vérifiées | `admin_integrations` retourne booléens/statuts ; `admin_settings` allowlist et refuse clés secrètes | Sonde K : aucun `hashed_password/raw_payload/access_token/app_secret/code_hash/refresh_token/AUTH_SECRET_KEY/password_hash/show_code` détecté dans réponses admin échantillonnées. `secret` présent seulement comme texte d'avertissement settings / note whatsapp status (non sensible). | **Validé** |
| IDOR basique | Endpoints détail vérifient existence + rôle/ownership approprié | Sonde M : IDs inconnus/ID admin sur endpoint marchand → 404. | **Validé** |
| Validation entrées | Pydantic/FastAPI Query/Body, enums, `ALLOWED_KEYS`, reason min length | Sonde N : statut invalide 422, reason manquant 422, setting secret 400, `page_size` plafonné à 100. | **Validé** |
| Bootstrap CLI SUPER_ADMIN | `scripts/create_super_admin.py` : getpass, mot de passe ≥12, refus faible/2e SUPER_ADMIN/email existant, bcrypt, audit `admin.bootstrap_super_admin` | Lecture code. **Non exécuté** (interdit par consigne). | **Validé par lecture** |

## D. Tests exécutés

### D.1 Sonde adversariale READ-ONLY (base SQLite temporaire jetable)

- **Commande :** `cd backend && .venv/bin/python /tmp/audit_probe.py`
- **Environnement :** SQLite temp `/tmp/audit_phaseb_*/audit.db`, `WHATSAPP_PROVIDER=simulated`, `EMAIL_PROVIDER=console`, `TestClient`, aucun service externe.
- **Résultat exact :**

```text
SUMMARY 102 checks, 1 failed
  FAILED: denied permission audited (F2: expect False = gap) 26->26
```

- **Contrôles couverts :** anonyme, token marchand sur admin, token admin sur routes marchand, bornes SUPPORT/ADMIN/SUPER, escalade API/overrides, délégation live, logout/révocation/désactivation, dernier SUPER_ADMIN, masquage PII + audit PII, fuite champs sensibles, corps conversation absent des listes, immutabilité audit, IDOR 404, validation, câblage filtres transactions, audit refus 403 central, tokens forgés/signature/ver/sub marchand.

### D.2 Suite complète SQLite (base temporaire)

- **Commande :** `cd backend && BIZ_TEST_DB_PATH=/tmp/audit_sqlite.db PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings --junitxml=/tmp/junit_sqlite.xml app/tests`
- **Résultat exact :**

```text
531 passed, 4 skipped, 0 failed, 0 errors
```

- **Junit :** `tests=531 failures=0 errors=0 skipped=4`.

### D.3 Les 4 tests ignorés sur SQLite — identification et résultat PostgreSQL 16

Source : `/tmp/junit_sqlite.xml` de l'exécution D.2.

| # | Nom exact | Raison du skip (SQLite) | Résultat PostgreSQL 16 | Zone non couverte sur SQLite |
|---|---|---|---|---|
| 1 | `app.tests.test_migration_0013_admin_foundation::test_postgres_upgrade_downgrade_roundtrip_and_constraints` | `BIZSENSE_TEST_POSTGRES_URL not set` | **PASS** | Upgrade/downgrade Alembic 0013, contraintes/index/checks réels PostgreSQL, roundtrip. |
| 2 | `app.tests.test_phase11_identity_phase1::test_alembic_migration_postgres` | `BIZSENSE_TEST_POSTGRES_URL not set` | **PASS** | Migration Alembic identité phase 1 sur moteur PostgreSQL réel. |
| 3 | `app.tests.test_phase12_phone_verification::test_migration_postgres` | `BIZSENSE_TEST_POSTGRES_URL not set` | **PASS** | Migration Alembic phone verification sur PostgreSQL réel. |
| 4 | `app.tests.test_phase12b_security_hardening::test_web_whatsapp_collision_on_postgres_migrated_to_head` | `BIZSENSE_TEST_POSTGRES_URL not set` | **PASS** | Collision web/WhatsApp et comportement sur schéma PostgreSQL migré à head. |

- **Commande PG16 (4 tests) :**

```bash
DOCKER_CONFIG=/tmp/dockercfg docker run -d --name bizsense-pg-audit \
  -e POSTGRES_DB=bizsense_audit -e POSTGRES_USER=bizsense -e POSTGRES_PASSWORD=bizsense \
  -p 55441:5432 postgres:16
# pg_isready: accepting connections
cd backend && BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://bizsense:bizsense@127.0.0.1:55441/bizsense_audit" \
  PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings \
  app/tests/test_migration_0013_admin_foundation.py::test_postgres_upgrade_downgrade_roundtrip_and_constraints \
  app/tests/test_phase11_identity_phase1.py::test_alembic_migration_postgres \
  app/tests/test_phase12_phone_verification.py::test_migration_postgres \
  app/tests/test_phase12b_security_hardening.py::test_web_whatsapp_collision_on_postgres_migrated_to_head
```

- **Résultat exact :** `4 passed`.

### D.4 Suite complète PostgreSQL 16 (tentative)

- **Commande :** `BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://bizsense:bizsense@127.0.0.1:55441/bizsense_audit" PYTHONPATH=. .venv/bin/python -m pytest -q -p no:warnings --junitxml=/tmp/junit_pg.xml app/tests`
- **Résultat exact :** **non concluant**. La commande a dépassé le timeout outil de 600s ; aucun `/tmp/junit_pg.xml` produit. Je ne revendique pas un run complet PG vert. Les 4 tests PG-ciblés sont verts (D.3) et la suite complète SQLite est verte (D.2).

### D.5 Contrôle READ-ONLY

- **git status initial/final :** l'arbre de travail était déjà sale avant l'audit (modifications et fichiers non suivis hors périmètre audit). Le rapport présent est la seule création dans le dépôt par l'auditeur. Aucun test/fichier applicatif/config/migration modifié.
- **Fichiers modifiés par l'audit :** aucun fichier existant du dépôt. Créations hors dépôt : `/tmp/audit_probe.py`, `/tmp/audit_*.db`, artefacts junit dans `/tmp`, conteneur docker jetable `bizsense-pg-audit`.

## E. Risques résiduels

- **Journalisation des refus 403 centrale absente (V-01).** Tant que non corrigé, la détection d'abus admin est incomplète.
- **Filtres transactions silencieusement ignorés (V-02).** Risque de mauvaise lecture de supervision.
- **Oracle login admin (V-03).** Faible à modéré selon exposition du endpoint.
- **Rate limiting login en mémoire (V-05).** Insuffisant en multi-workers ; Redis/équivalent requis avant production.
- **Motif conversation court (`min_length=5`, V-06).** Traçabilité plus faible que PII phone.
- **`admin-actions` sans 404 cible (V-04).** Dette de validation mineure.
- **Exposition `admin_token_version` (V-07).** Métadonnée interne non nécessaire.
- **Config déploiement staging (`render.yaml`, V-08).** Les garde-fous runtime stricts ne sont pleinement bloquants qu'en `APP_ENV=production`.
- **Couverture PG complète non obtenue pendant cet audit (timeout outil).** Les 4 tests PG ciblés passent ; un run complet PG doit être rejoué avant décision production.
- **`get_current_admin_user` ne journalise pas les refus 401/403 internes** (token révoqué, inactif, marchand). Certains cas sont sensibles pour détection ; à évaluer.
- **Absence d'audit systématique des lectures sensibles hors PII/conversation** (ex. consultations dashboard/transactions). Choix produit acceptable si documenté, mais réduit la traçabilité.

## F. Conditions avant Phase C

Ces conditions sont **bloquantes** avant d'ouvrir la Phase C :

1. **Corriger V-01 (P1)** : journaliser les refus 403 de `require_admin_permission` (action audit dédiée, actor si disponible, permission/resource/path, status denied, IP/user-agent, sans données sensibles). Ajouter test de non-régression.
2. **Corriger V-02 (P2)** : rendre le filtrage transactions strict/explicite (`type`/`status` refusés ou alias validés identiquement ; pas d'ignorance silencieuse). Ajouter test.
3. **Traiter V-03 (P2)** : décider et implémenter une politique de réponse login admin qui ne crée pas d'oracle d'état compte/rôle exploitable, ou documenter formellement l'acceptation du risque.
4. **Rejouer la suite complète sur PostgreSQL 16** dans un environnement jetable jusqu'à résultat complet consigné (0 échec attendu, 0 skip attendu avec `BIZSENSE_TEST_POSTGRES_URL` défini).
5. **Rejouer la suite SQLite complète** après correctifs et consigner les résultats exacts.
6. **Revue de code des correctifs** limitée au périmètre des findings, sans élargissement fonctionnel Phase C.

## G. Conditions avant production

1. Toutes les conditions F satisfaites.
2. **Rate limiting distribué** pour login admin (V-05), compatible multi-workers ; tests de charge/contournement basique.
3. **`APP_ENV=production`** réel, `validate_runtime_security` actif/bloquant, secrets forts non par défaut, CORS strict, `WHATSAPP_PROVIDER`/secrets conformes, aucun code de vérification exposé.
4. **Politique de journalisation/admin access** validée : rétention, accès aux logs, protection intégrité, alerting sur refus/révocations/anomalies.
5. **Revue PII** : confirmer min_length motif conversation (V-06), masquer `admin_token_version` si inutile (V-07), valider que les métadonnées audit ne contiennent jamais de numéros complets sur tous chemins.
6. **Runbook sécurité** : révocation sessions, rotation secrets, gestion bootstrap SUPER_ADMIN, procédure incident.
7. **Validation migration PG head** sur base staging représentative (upgrade/downgrade testés sur snapshot jetable), sauvegarde/rollback documentés.
8. **Test de pénétration ciblé** sur surface admin (authZ, IDOR, escalade, fuite PII, audit bypass) avant ouverture production.

---

## Décision finale (obligatoire)

# VALIDABLE SOUS RÉSERVE

La Phase B Admin présente des contrôles de sécurité centraux réels et vérifiés (séparation tokens, RBAC, révocation, protection dernier SUPER_ADMIN, PII masquée/auditée, immutabilité audit, refus d'escalade). Elle **n'est pas validable sans réserve** en raison de V-01 (P1, refus RBAC non journalisés) et V-02/V-03 (P2, filtre silencieux/oracle login). **Aucune correction n'a été appliquée pendant cet audit.** La Phase C ne doit pas démarrer avant satisfaction des conditions F et autorisation explicite.