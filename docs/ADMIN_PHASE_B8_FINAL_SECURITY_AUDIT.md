# Phase B8 — Audit indépendant final après corrections V-01, V-02, V-03

- **Date :** 2026-11-26
- **Mode :** READ-ONLY strict. Aucun fichier source, test, configuration, migration ou rapport préexistant n'a été modifié. Aucune correction appliquée. Aucune Phase C démarrée. Aucun déploiement. Aucune base de production touchée. Aucun fournisseur externe contacté.
- **Objet :** vérifier indépendamment les correctifs V-01/V-02/V-03, rejouer les affirmations de tests (548 SQLite / 548 PostgreSQL 16), examiner les risques résiduels et rendre un verdict sur le passage en Phase C.

## 1. Résumé exécutif

| Élément | Verdict |
|---|---|
| **V-01** — journalisation des refus RBAC 403 | **CLOSED** (y compris injection de panne d'audit) |
| **V-02** — validation des alias `type`/`status` | **CLOSED** (24 scénarios) |
| **V-03** — neutralisation du login admin | **CLOSED** (réponses d'échec identiques au byte près) |
| P0 ouverts | **0** |
| P1 ouverts | **0** |
| P2 ouverts | 6 (aucun bloquant Phase C ; production uniquement) |
| P3 ouverts | 9 (améliorations / hygiène) |
| Tests annoncés 548 SQLite / 548 PG16 | **Confirmés exactement** |
| **Décision** | **VALIDABLE SOUS RÉSERVE** |

Les trois findings bloquants sont réellement fermés : preuves par lecture de code, par sonde adversariale indépendante (93 contrôles, base SQLite jetable) et par réexécution complète des suites. Aucune régression critique détectée sur l'authentification, la séparation des tokens, le RBAC, la PII, les conversations ou l'immutabilité des journaux. Les réserves restantes sont des durcissements de production (rate limiting distribué, concurrence, configuration d'environnement) et des points d'hygiène ; elles ne compromettent pas la Phase C, qui est une phase d'interface d'administration.

## 2. Périmètre de l'audit

- Backend admin : `/api/admin/*` (auth, dashboard, merchants, businesses, transactions, WhatsApp, intégrations, audit logs, rôles, settings), `/api/audit`, `/api/auth/login`.
- Dépendances : `deps.py` (`get_current_admin_user`, `require_admin_permission`), `core/security.py`, `core/rbac.py`, `core/rate_limit.py`, `services/admin_permission_service.py`, `services/audit_service.py`, `services/admin_pii.py`, modèles `AuditLog`/overrides.
- Migration `0013_admin_foundation`, `render.yaml`, CLI bootstrap.
- Hors périmètre : frontend, Phase C, déploiement, production, fournisseurs externes.

## 3. Méthodologie

1. `git status --short`, `git diff`, `git diff --cached` avant/après, plus empreintes MD5 des 9 fichiers critiques (preuve de non-modification).
2. Lecture des rapports B3, B4, B5, B6 (B7 absent à l'inventaire initial, apparu pendant l'audit — voir §13), et du rapport B5 d'audit.
3. Lecture du code réel, pas des seules assertions de rapports.
4. Sonde adversariale indépendante `/tmp/b8_probe.py` (jamais dans le dépôt) : SQLite temporaire, comptes synthétiques, `TestClient`, monkeypatch **en mémoire uniquement** pour l'injection de panne.
5. Réexécution des suites existantes sans modification, sur SQLite temporaire et PostgreSQL 16 jetable.
6. Aucune assertion de test affaiblie, aucun test modifié ou créé dans le dépôt.

## 4. Environnement

- Python 3.14.4, pytest 8.3.4, Docker 29.1.3, PostgreSQL 16.16.
- SQLite : `/tmp/b8_full.db`, bases de sonde `/tmp/b8_audit_*/audit.db`.
- PostgreSQL : conteneur jetable `bizsense-pg-b8` sur `127.0.0.1:55443`, bases dédiées `b8_g0..g3`, `b8_tgt`, `b8_mig`, **conteneur supprimé après usage**.
- Aucune base du projet, aucune base de production, aucun service déployé.

## 5. Résultats V-01 — journalisation RBAC

**Verdict : CLOSED.**

### Comportement nominal (preuves sonde)

| Contrôle | Résultat |
|---|---|
| SUPPORT → `GET /api/admin/transactions` | 403 `{"detail":"Permission denied"}` |
| Événement créé | exactement **1** `admin.rbac.denied`, `status=denied` |
| Acteur / rôle | `actor_user_id` = SUPPORT, `actor_role=support` |
| Métadonnées | `permission=admin:transaction:read`, `method=GET`, `path=/api/admin/transactions` |
| Données sensibles | aucun `token/password/otp/secret/authorization/conversation/phone` |
| ADMIN disposant de la permission | 200, **aucun** événement de refus |
| Une requête = un événement | vérifié (pas de duplication) |

### Injection de panne d'audit (exigence obligatoire)

Monkeypatch en mémoire de `app.api.deps.record_audit` levant `RuntimeError`, **sans toucher au dépôt** :

| Contrôle | Résultat |
|---|---|
| Accès toujours refusé | **403** |
| Corps identique | `{"detail":"Permission denied"}` |
| Exception interne propagée | **non** — réponse HTTP normale |
| Ligne d'audit écrite | **aucune** (compteur 1→1) |
| Rollback | session utilisable ensuite (`SUPER` → 200) |
| Reprise après panne | refus suivant audité normalement (2e ligne) |
| Token/secret dans la réponse | aucun |

**Analyse du `try/except`** (`deps.py:184-218`) : `record_audit` + `db.commit()` sont dans le `try`, `db.rollback()` dans le `except`, et le `raise HTTPException(403)` est **hors** du bloc. Un échec d'écriture ne peut donc jamais autoriser l'accès — la sécurité (refus) prime sur la traçabilité (disponibilité). Le seul risque est une **perte silencieuse d'événement** en cas de panne DB : acceptable au regard du modèle (le refus reste effectif), mais il n'existe ni alerte ni métrique sur ce cas. Classé **P3** (voir F-06), non bloquant.

## 6. Résultats V-02 — filtres transactions

**Verdict : CLOSED.** 24 scénarios exécutés (`/api/admin/transactions`), jeu de 2 transactions (1 `cash_sale` confirmée, 1 `expense` en attente).

| Scénario | Attendu | Obtenu |
|---|---|---|
| Aucun filtre | 200, total 2 | ✅ |
| `type_filter=cash_sale` / `type=cash_sale` | 200, total 1 | ✅ |
| `type=nope`, `type=`, `type=%20cash_sale%20`, `type=CASH_SALE` | 400 | ✅ |
| `type_filter=nope` | 400 | ✅ |
| `status=confirmed` / `status_filter=pending_confirmation` | 200, total 1 | ✅ |
| `status=nope`, `status=`, `status=%20confirmed%20` | 400 | ✅ |
| `status_filter=nope` | 400 | ✅ |
| `type=cash_sale&type=cash_sale` (répété) | 200, total 1 | ✅ |
| `type=cash_sale&type=expense` (répété, dernier retenu) | 200, total 1 | ⚠️ 200 (dernier validé) |
| `type=cash_sale&type_filter=expense` (contradictoire) | 400 | ✅ |
| `status=confirmed&status_filter=pending_confirmation` | 400 | ✅ |
| `type=cash_sale&status=confirmed` | 200, total 1 | ✅ |
| `type=cash_sale&status=nope` | 400 | ✅ |
| `business_id`, `channel=web`, `channel=inconnu` | 200 | ✅ |
| `page=1&page_size=1` | 200, total 2, 1 item | ✅ |
| `page_size=100000` | 200, plafonné à 100 | ✅ |

Aucun contournement de validation : une valeur invalide est rejetée qu'elle soit en premier ou en dernière position d'un paramètre répété. Le seul écart est comportemental (FastAPI retient la dernière valeur répétée) — documenté **F-08 (P3)**, sans impact sécurité. Les espaces et la casse ne sont pas normalisés (400) : cohérent avec le comportement antérieur de `type_filter`.

## 7. Résultats V-03 — authentification admin

**Verdict : CLOSED.** Les quatre échecs sont **identiques au byte près** (mêmes statut, corps, en-têtes, pas de cookie) :

| Cas | Statut | Corps |
|---|---|---|
| Mot de passe incorrect | 401 | `{"detail":"Invalid email or password"}` |
| Compte inexistant | 401 | idem |
| Compte marchand, mot de passe correct | 401 | idem |
| Compte admin inactif, mot de passe correct | 401 | idem |

- Aucun token ni cookie délivré dans ces quatre cas.
- Compte admin actif : 200, `token_type=admin_access` (jamais `access`/`bearer`).
- Audit interne : `not_eligible` pour marchand **et** inactif (raison unique, pas de distinction publique) ; `invalid_credentials` pour identifiants faux ; aucun secret dans les métadonnées.
- Rate limit : chaque échec continue d'incrémenter le compteur (pas de régression anti-bruteforce).
- Le durcissement ne modifie ni la révocation (`admin_token_version`), ni l'expiration, ni le contrôle `is_active` dans `get_current_admin_user`.

**Réserve confirmée (P3)** : sur la route **marchande** `/api/auth/login`, un compte plateforme avec mot de passe correct reçoit 403 « Platform accounts must use the administrative login » (`auth.py:274`). Cela révèle la catégorie du compte **après authentification réussie**. Impact limité (exige le mot de passe) ; classé **F-07**, non bloquant.

## 8. Résultats des risques résiduels

| Élément | Constat (preuve) | Sévérité | Bloque Phase C ? |
|---|---|---|---|
| Rate limiter en mémoire | `core/rate_limit.py` : `dict[str, deque]` + verrou thread, aucun store partagé ; docstring l'assume explicitement. En multi-workers, la limite est divisée par worker. | **P2** (production) | **Non** |
| `admin-actions` sur ID inexistant | `GET /api/admin/merchants/inconnu/admin-actions` → **200** liste vide au lieu de 404 (incohérent avec `/phone`, `/security-events`, `GET /{id}`). | P3 | Non |
| `admin_token_version` exposé | `GET /api/admin/roles/admins` (ligne 120), réponses de mutation (260) et `revoke-sessions` (276) renvoient le compteur de sessions. | P3 | Non |
| `APP_ENV=staging` | `render.yaml` fixe `staging` ; `validate_runtime_security` n'est bloquant qu'en production. Risque de dérive si l'environnement n'est pas basculé. | P2 (production) | Non |
| Taxonomies d'audit | Trois familles : `admin.rbac.denied` (403 central), `admin.pii.phone.read`/`admin.conversation.read` `denied` (manuels), `_deny` en 400 (rôles). Aucun doublon observé ; requêtes d'exploitation à écrire sur plusieurs actions. | P3 | Non |
| Coût d'audit des refus | Mesure sonde : 30 refus SUPPORT en 229 ms, soit **~7,6 ms/requête** (SQLite/TestClient, insertion + commit). Pas de rate limit sur les GET admin : un SUPPORT authentifié peut générer un volume illimité de lignes d'audit (bruit + croissance). | P3 | Non |
| Concurrence dernier SUPER_ADMIN | `count_active_super_admins` puis mutation non sérialisés (B5 P2-1) : deux désactivations simultanées théoriquement possibles. Non reproduit. | P2 (production) | Non |
| Incrément `admin_token_version` non atomique | `user.admin_token_version += 1` = lecture-modification-écriture ; deux révocations concurrentes peuvent perdre un incrément (les tokens antérieurs restent rejetés dans les deux cas). | P3 | Non |
| Contrainte DB sur overrides non délégables | `role_permission_overrides` n'a **ni CHECK ni trigger** ; la neutralisation est code-only (`effective_permissions`). Défense en profondeur incomplète. | P2 (production) | Non |
| Schéma de test via `create_all` | `conftest.py:41` construit le schéma avec `Base.metadata.create_all`, pas Alembic. Atténué ici par l'exécution explicite des 4 tests de migration PostgreSQL. | P2 (fidélité des tests) | Non |
| Motifs sur mutations réussies | Certaines mutations (statut marchand, settings) n'exigent pas de motif, contrairement aux accès PII/conversation. | P3 | Non |
| Statuts d'intégrations | `/api/admin/integrations` reflète la configuration, pas un test live (aucun appel externe autorisé). | P3 | Non |

Aucun de ces points n'ouvre d'accès non autorisé, ne franchit une frontière de rôle, ni n'expose de donnée sensible à un acteur qui n'y a pas droit. Ils relèvent du durcissement production.

## 9. Résultats de l'audit global de non-régression

Tous les contrôles suivants ont été rejoués indépendamment (sonde, 93 contrôles) et sont **PASS** :

**Authentification / tokens**
- Token marchand sur route admin → 401/403 ; token admin sur route marchand → 401/403.
- Login admin actif → `admin_access` uniquement ; aucun token marchand délivré par le login admin.
- Révocation : logout → ancien token rejeté (« Administrative session revoked ») ; `revoke-sessions` idem ; admin désactivé → rejet.
- `ver` périmé avec signature valide → 401 ; signature falsifiée → 401.

**RBAC**
- SUPPORT bloqué sur transactions/audit/rôles/settings/conversation/phone/suspension.
- ADMIN bloqué sur rôles/settings/phone/conversation ; autorisé sur dashboard/transactions/audit.
- SUPER autorisé sur rôles/settings/audit/phone.
- Création et promotion SUPER_ADMIN via API → 400 ; auto-changement de rôle → 400 ; dernier SUPER_ADMIN (désactivation 409, démotion 400).
- Délégation refusée pour `admin:role:manage`, `admin:settings:write`, `admin:pii:phone:read`, `admin:conversation:read`, `finance:read` ; délégation légitime effective immédiatement, révocation effective immédiatement.

**PII**
- Listes et détails masqués (`+•••••••3456`) ; identifiants WhatsApp masqués.
- Oracle de recherche téléphonique fermé : `search=<numéro>` → `total=0` (la recherche ne porte plus sur le téléphone).
- `/phone` : SUPPORT/ADMIN 403, SUPER 200 ; motif < 15 caractères utiles ou compose d'espaces → 422 ; accès complet audité (success/denied).

**Conversations**
- `admin:conversation:read` non délégable (400) ; SUPPORT → 403 ; SUPER → 200.
- Numéro WhatsApp rédigé dans le corps renvoyé ; lecture auditée (`admin.conversation.read`, 1 événement).
- `raw_payload` jamais exposé.

**Journaux d'audit**
- GET seulement : PUT/DELETE/PATCH → 405 ; aucune route sans authentification.
- Réponses rédigées : ni E164, ni `wa_id`, ni JWT, ni `raw_payload`, ni `hashed_password`.

**API**
- 404 sur IDs inconnus (marchand, admin sur endpoint marchand, business, transaction).
- `page_size` plafonné à 100 ; clés de settings secrètes refusées ; pagination et filtres valides inchangés.

## 10. Tableau des findings

| ID | Sévérité | Fichier / fonction | Description | Preuve | Impact | Recommandation | Bloquant Phase C |
|---|---|---|---|---|---|---|---|
| F-01 | **P2** | `core/rate_limit.py` | Limiteur de login en mémoire mono-processus | Source : `dict` + `threading.Lock`, aucun Redis | Limite divisée par worker en production ; bruteforce distribué facilité | Store partagé (Redis) + tests multi-processus | Non (production) |
| F-02 | **P2** | `render.yaml` / `main.py` | `APP_ENV=staging`, garde-fous runtime non bloquants hors production | `grep` render.yaml : `value: staging` | Dérive de config si promotion sans bascule explicite | Passer `production` au déploiement final, vérifier les garde-fous | Non (production) |
| F-03 | **P2** | `admin_roles.py` / `admin_permission_service.py` | Aucune contrainte DB empêchant un override non délégable | `0013` : pas de CHECK/trigger sur `role_permission_overrides` | Défense en profondeur incomplète (neutralisée en code) | CHECK/trigger ou vue filtrante | Non |
| F-04 | **P2** | `admin_roles.py` | Course sur le dernier SUPER_ADMIN | `count_active_super_admins` puis update non sérialisés | Deux désactivations simultanées théoriques | Verrou `SELECT ... FOR UPDATE` ou contrainte | Non |
| F-05 | **P2** | `tests/conftest.py` | Schéma de test via `create_all`, pas Alembic | `conftest.py:41` | Fidélité migration non garantie par la suite standard | Migrer les fixtures vers Alembic | Non (atténué par 4 tests PG) |
| F-06 | **P3** | `deps.py:require_admin_permission` | Panne d'écriture d'audit silencieuse (rollback, pas d'alerte) | Injection `RuntimeError` : 403 conservé, 0 ligne, aucune trace | Perte d'événement sans détection | Métrique/alerte sur échec d'audit | Non |
| F-07 | **P3** | `auth.py:274` | Login marchand révèle « Platform accounts… » après mot de passe correct | Code + lecture | Oracle de catégorie de compte (exige le mot de passe) | Message générique ou acceptation documentée | Non |
| F-08 | **P3** | `admin_transactions.py` | Paramètres répétés : dernière valeur retenue silencieusement | `?type=cash_sale&type=expense` → 200/expense | Comportement non documenté, pas un contournement | Documenter ou rejeter les doublons | Non |
| F-09 | **P3** | `admin_merchants.py:merchant_admin_actions` | ID inconnu → 200 au lieu de 404 | Sonde : 200 | Incohérence d'API, surface d'énumération de forme | Vérifier l'existence de la cible | Non |
| F-10 | **P3** | `admin_roles.py:list_admins` (+ mutations) | `admin_token_version` exposé | Champs renvoyés | Métadonnée interne superflue | Masquer sauf besoin opérationnel | Non |
| F-11 | **P3** | Journaux d'audit | Taxonomies multiples de refus | `admin.rbac.denied` / `admin.pii.phone.read` denied / `_deny` 400 | Requêtes d'alerting à multiplier | Documenter/centraliser | Non |
| F-12 | **P3** | `admin_*` GET | Pas de rate limit sur les lectures admin | 30 refus = 30 lignes en 229 ms | Croissance d'audit/bruit par un SUPPORT authentifié | Quota par acteur/IP | Non |
| F-13 | **P3** | `admin_roles.py:245` | Incrément `admin_token_version` non atomique | `+= 1` read-modify-write | Perte d'incrément concurrente (sessions restent révoquées) | `UPDATE ... SET v = v + 1` | Non |
| F-14 | **P3** | Divers | Motif non exigé sur certaines mutations réussies ; statuts d'intégrations déclaratifs | Lecture code | Traçabilité/observabilité perfectibles | Motif optionnel normalisé ; endpoint de test live | Non |
| F-15 | **P3** | Procédure | B7 absent à l'inventaire initial, apparu en cours d'audit (processus concurrent), ainsi que `ADMIN_PHASE_C1_FRONTEND_ARCHITECTURE.md` | §13 | Traçabilité des artefacts | Geler l'arbre pendant les audits | Non |

Aucun finding P0/P1.

## 11. Résultats des tests

### SQLite (base temporaire `/tmp/b8_full.db`)

```text
548 tests, 0 failure, 0 error, 4 skipped
```

Les 4 skips sont les tests PostgreSQL-only déjà connus (`BIZSENSE_TEST_POSTGRES_URL not set`) :
`test_migration_0013_admin_foundation::test_postgres_upgrade_downgrade_roundtrip_and_constraints`,
`test_phase11_identity_phase1::test_alembic_migration_postgres`,
`test_phase12_phone_verification::test_migration_postgres`,
`test_phase12b_security_hardening::test_web_whatsapp_collision_on_postgres_migrated_to_head`.

### PostgreSQL 16 (conteneur jetable `bizsense-pg-b8`, port 55443)

| Exécution | Tests | Échecs | Erreurs | Skips |
|---|---|---|---|---|
| Groupe ciblé admin/security (14 fichiers) | 79 | 0 | 0 | 0 |
| dont tests B6 (`test_admin_b6_security_fixes.py`) | **11** | 0 | 0 | 0 |
| G0 (admin_auth, b5_fixes, migrations, phase2/3/4/5/6/7, production_readiness) | 119 | 0 | 0 | 0 |
| G1 (b3 redaction, b6, roles_settings, phase1/2/3/4/5/6/7) | 151 | 0 | 0 | 0 |
| G2 (b3 escalation, bootstrap, supervision, phase11, phase2/3/4/5/6/8) | 138 | 0 | 0 | 0 |
| G3 (b3 pii, dashboard, whatsapp, phase12, phase2/3/4/5/6/7) | 124 | 0 | 0 | 0 |
| Phase 9 séparé | 16 | 0 | 0 | 0 |
| **Total suite complète** | **548** | **0** | **0** | **0** |
| Migrations PostgreSQL ciblées (4 tests, base vierge `b8_mig`) | **4** | 0 | 0 | 0 |

Les affirmations du rapport B6 (**11**, **79**, **548/0/0/4**, **79 PG**, **4 migrations**, **548/0/0/0 PG**) sont donc **exactes**, reproduites indépendamment.

Aucune suite interrompue n'est présentée comme réussie. La suite complète PostgreSQL a été exécutée intégralement, découpée en groupes sur bases distinctes, avec résultats consignés. Le conteneur a été supprimé après usage.

### Sonde adversariale

`/tmp/b8_probe.py` : **93 contrôles**, 92 PASS et **1 « FAIL » qui est un défaut d'assertion de la sonde** (E1 testait la présence d'une chaîne `redis` dans le source du limiteur pour conclure au stockage partagé). La lecture directe de `core/rate_limit.py` confirme un stockage **en mémoire** (`dict` + verrou), ce qui valide le finding F-01 ; aucun finding produit n'est issu de ce FAIL. Détail des sections : V-01 nominal 8/8, injection de panne 7/7, V-02 24/24, V-03 21/21, résiduels 4/5, non-régression 30/30.

## 12. Limites de l'audit

1. **Pas de test de concurrence réel** (threads/processus) : les courses F-04/F-13 sont établies par lecture de code, non reproduites.
2. **Pas de test multi-workers** : F-01 est démontré par la structure du stockage, pas par un déploiement multi-processus.
3. **Pas de mesure de timing** sur le login (oracle temporel) ; seules les réponses (statut/corps/en-têtes) ont été comparées.
4. **Injection de panne en mémoire uniquement** : pas de panne DB réelle (disque plein, coupure), donc le comportement du rollback sous erreur de connexion n'a pas été observé en conditions réelles.
5. **Aucune vérification frontend** (hors périmètre) ; la Phase C n'est pas auditée.
6. **PostgreSQL 16.16 uniquement**, pas d'autre version ; SQLite en mode fichier local.
7. **B7 absent au démarrage** : il est apparu en cours d'audit (processus concurrent). Le B8 ne s'appuie pas sur B7 pour ses conclusions ; il l'a seulement lu après apparition.
8. **F-05** : la suite standard utilise `create_all` ; la fidélité Alembic n'est couverte que par les 4 tests dédiés.

## 13. État Git avant et après

**Avant** (`/tmp/b8_git_before.txt`, 78 lignes) : arbre de travail déjà modifié/non suivi (travail des phases précédentes), index vide.

**Après** (`/tmp/b8_git_after.txt`) : identique, **à deux fichiers non suivis près apparus pendant l'audit par un processus concurrent** :

```text
?? docs/ADMIN_PHASE_B7_FINAL_SECURITY_AUDIT.md      (apparu à 00:35 UTC)
?? docs/ADMIN_PHASE_C1_FRONTEND_ARCHITECTURE.md     (apparu à 00:46 UTC)
```

- `git diff` (worktree) : **identique** avant/après (1914 lignes, `diff -q` sans écart).
- `git diff --cached` (index) : **identique** (0 ligne).
- MD5 des 9 fichiers critiques (`deps.py`, `admin_auth.py`, `admin_transactions.py`, `audit_service.py`, `models/audit.py`, `rbac.py`, `admin_permission_service.py`, `test_admin_b6_security_fixes.py`, `test_admin_auth.py`) : **tous identiques** (`md5sum -c` sans échec).
- Le seul fichier ajouté par cet audit est **`docs/ADMIN_PHASE_B8_FINAL_SECURITY_AUDIT.md`**, qui n'existait pas avant (vérifié).
- `ADMIN_PHASE_B8_FINAL_SECURITY_AUDIT.md` n'existait pas avant rédaction ; aucun rapport préexistant n'a été modifié.

## 14. Confirmation qu'aucune correction n'a été appliquée

- Aucun fichier source, test, configuration, migration ou rapport existant n'a été créé, modifié ou supprimé, à l'exception du présent rapport.
- Aucun correctif n'a été appliqué pendant l'audit, y compris pour les findings découverts.
- Aucun test du dépôt n'a été modifié, ajouté ou affaibli.
- Aucune base du projet ni de production touchée ; bases SQLite `/tmp` et conteneur PostgreSQL 16 jetable supprimés.
- Aucun déploiement, aucune modification Render/Cloudflare, aucun appel externe.
- Aucune Phase C démarrée.

## 15. Recommandations (non appliquées)

**Avant la production (bloquant production, pas Phase C)**
1. Rate limiting distribué pour les logins (Redis ou équivalent) et quota sur les lectures admin (F-01, F-12).
2. `APP_ENV=production` réel, secrets forts, `validate_runtime_security` bloquant, revue CORS/provider (F-02).
3. Contrainte DB (CHECK/trigger) interdisant les overrides non délégables (F-03).
4. Sérialiser la protection du dernier SUPER_ADMIN et l'incrément de version (F-04, F-13).
5. Migrer les fixtures de tests vers Alembic (F-05).

**Améliorations**
6. Alerter sur les échecs d'écriture d'audit (F-06).
7. Uniformiser le message du login marchand pour les comptes plateforme (F-07).
8. Ajouter un 404 sur `admin-actions` pour un marchand inexistant (F-09) et masquer `admin_token_version` (F-10).
9. Documenter la taxonomie d'audit et normaliser les motifs (F-11, F-14).
10. Documenter ou rejeter les query params répétés (F-08).

## Verdict final obligatoire

# VALIDABLE SOUS RÉSERVE

**Justification :** aucun P0 ni P1 n'est ouvert ; les trois findings bloquants V-01, V-02 et V-03 sont fermés, vérifiés par lecture de code et par des preuves adversariales indépendantes, y compris l'injection de panne d'audit exigée. Les contrôles essentiels (séparation des tokens, RBAC, anti-escalade, PII, conversations, immutabilité et rédaction des journaux) sont confirmés sans régression, et les résultats annoncés (548 SQLite / 548 PostgreSQL 16, 79 ciblés, 11 B6, 4 migrations) sont exacts et reproduits.

Les réserves restantes sont des P2 de durcissement **production** (rate limiting distribué, configuration d'environnement, contraintes DB, concurrence) et des P3 d'hygiène, tous documentés avec preuve, impact et recommandation. Aucun ne compromet directement la sécurité de la Phase C, qui est une phase d'interface d'administration : les API qu'elle consommera sont authentifiées, autorisées et auditées.

Cette validation **ne vaut pas autorisation de déploiement en production** : les conditions du §15 doivent être satisfaites avant une mise en production.

*Aucune correction n'a été appliquée. En attente d'autorisation explicite pour toute intervention ultérieure.*
