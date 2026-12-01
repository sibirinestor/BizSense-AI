# Phase B7 — Audit final de sécurité — Admin Backend

**Date :** 2026-11-26  
**Mode :** READ-ONLY strict. Aucune correction n’a été appliquée.

## A. Résumé exécutif

| Domaine | Verdict |
|---|---|
| V-01 — refus RBAC 403 non journalisés | **CLOSED** |
| V-02 — filtres `type`/`status` ignorés | **CLOSED** |
| V-03 — oracle login administrateur | **CLOSED** |
| P0 / P1 ouverts | **0** |
| P2 / P3 résiduels | Oui, documentés ci-dessous |
| Verdict final | **VALIDABLE SOUS RÉSERVE** |

Les trois findings bloquants sont fermés et vérifiés par un probe adversarial indépendant (50/50 contrôles réussis) et par les suites complètes exécutées sur bases jetables. Les réserves restantes concernent surtout la production multi-processus, la configuration de déploiement et la fidélité des tests, et ne compromettent pas la réalisation de la Phase C (interface admin côté frontend).

## B. Périmètre exact

- Backend admin : routes `/api/admin/*`, `/api/audit`, dépendances d’auth/RBAC, modèle `AuditLog`, services d’audit/PII/rédaction, login admin et login marchand, migration `0013`, configuration `render.yaml`.
- Hors périmètre : frontend, Phase C, déploiement, production, fournisseurs externes.

## C. Méthodologie

1. `git status --short`, `git diff`, `git diff --cached` avant et après.
2. Lecture des rapports B3, B4, B5, B6 et `ADMIN_PHASE_B_SECURITY_AUDIT.md`.
3. Lecture du code réel (pas uniquement des tests développeur).
4. Probe adversarial indépendant `/tmp/opencode/b7_probe.py` avec base SQLite jetable `sqlite:////tmp/b7-probe.sqlite`, comptes synthétiques et `TestClient`.
5. Suites existantes exécutées sans modification.
6. PostgreSQL 16 jetable via Docker, base temporaire supprimée.

## D. Environnement

- Python 3.14.4, pytest 8.3.4, Docker 29.1.3, PostgreSQL 16.16.
- Base SQLite temporaire : `/tmp/b7-probe.sqlite`, `/tmp/b7-full.db`, `/tmp/b7-full-pg.db`.
- Conteneur PostgreSQL jetable : `bizsense-b7-pg` sur `127.0.0.1:55439`, supprimé après exécution.
- Aucune base du projet, aucune base de production, aucun service externe.

## E. Vérification V-01 — refus RBAC 403

**Verdict : CLOSED.**

Preuves du probe (12 contrôles) :

- SUPPORT `GET /api/admin/transactions` → 403 + exactement **1** événement `admin.rbac.denied`, `status=denied`, `actor_user_id` = SUPPORT.
- ADMIN `GET /api/admin/roles` → 403 + 1 événement, `permission=admin:role:manage`.
- Métadonnées : `permission`, `method=GET`, `path=/api/admin/transactions` ; aucun `token`, `password`, `otp`, `secret`, `authorization`, `conversation`.
- ADMIN autorisé sur `/api/admin/transactions` → 200 et **aucun** événement de refus créé.
- Une requête = un événement (pas de duplication).
- En simulant une panne de `record_audit` (`RuntimeError`), la requête reste **403** : la journalisation ne peut jamais autoriser l’accès.

Fichier : `backend/app/api/deps.py:require_admin_permission`.

## F. Vérification V-02 — filtres transactions

**Verdict : CLOSED.**

17 scénarios exécutés :

- `type_filter=cash_sale` → 200, total 1 ; `type=cash_sale` → 200, total 1.
- `type_filter=not-a-type`, `type=not-a-type`, `type=`, `type=%20cash_sale`, `type=CASH_SALE`, `status=`, `status=nope`, `status_filter=nope` → **400**.
- `status_filter=confirmed`, `status=confirmed` → 200, total 1.
- Combinaisons valides → 200 ; combinaison avec `status=nope` → 400.
- Pagination `page=1&page_size=1` → 200, total 2, 1 item.
- Absence de filtre → 200, total 2.
- Paramètres répétés `type=cash_sale&type=expense` → 200 avec le dernier paramètre retenu (comportement FastAPI documenté). Une valeur invalide en dernier position est validée → 400. Ce comportement n’est pas un contournement.

Fichier : `backend/app/api/routes/admin_transactions.py:list_transactions`.

## G. Vérification V-03 — login administrateur

**Verdict : CLOSED.**

- Identifiants incorrects, compte inexistant, compte marchand avec bon mot de passe, compte admin inactif → **401** avec `{"detail":"Invalid email or password"}` identique.
- Compte admin actif → **200**, `token_type=admin_access`, claims `type`, `ver`, `jti`, `pwd`, `sub`, `exp`, `iat`.
- Compte admin sur le login marchand → **403**, aucun `access_token`.
- Token admin sur `/api/auth/me` → 401/403 ; token marchand sur `/api/admin/transactions` → 401/403 + audit de refus.

Réserve mineure (voir B7-01) : le login marchand répond « Platform accounts must use the administrative login » pour un compte admin avec mot de passe correct. Cela révèle la catégorie du compte **après authentification réussie**, sur une route distincte du login admin. Impact limité, non bloquant.

Fichier : `backend/app/api/routes/admin_auth.py:admin_login`, `backend/app/api/routes/auth.py:login`.

## H. Résiduels V-04 à V-08

| ID (phase B7) | Risque | Exploitable | Sévérité | Bloque Phase C ? | Recommandation |
|---|---|---|---|---|---|
| **V-04** | `LoginRateLimiter` en mémoire, par processus | Oui en multi-workers : deux instances isolées ne partagent pas l’état (probe : `limiter_a_blocked=True`, `limiter_b_blocked=False`) | **P2** (production) | Non | Redis/compteur partagé avant production multi-workers |
| **V-05** | `/api/admin/merchants/{id}/admin-actions` renvoie 200 vide pour un ID inexistant | Reproduit : 200, `items=[]` | **P3** | Non | Ajouter une validation 404 comme `security-events`/`phone` |
| **V-06** | `admin_token_version` exposé dans `GET /api/admin/roles/admins` et réponses de mutation | Reproduit : champ présent | **P3** | Non | Retirer des lectures, conserver uniquement si besoin opérationnel justifié |
| **V-07** | `APP_ENV=staging` dans `render.yaml:24` | Confirmé par lecture ; les garde-fous stricts de `validate_runtime_security` ne sont pleinement actifs qu’en production | **P2** (production) | Non | Passer en production après secrets/checks validés |
| **V-08** | Autres réserves P2/P3 | Voir tableau consolidé | P2/P3 | Non, sauf production | Prioriser avant mise en production |

## I. Audit global de sécurité admin

### A. Authentification

- Tokens admin (`admin_access`) et marchands (`access`) strictement séparés ; refus croisés vérifiés (probe).
- `ver`, `jti`, `pwd`, `exp` vérifiés ; logout/revoke/désactivation incrémentent `admin_token_version`.
- Force brute : limiteur présent mais **en mémoire** (V-04).
- Comptes inactifs refusés ; login admin uniformisé.

### B. Autorisations

- RBAC central avec audit des refus (V-01 CLOSED).
- Permissions non délégables : `admin:role:manage`, `admin:settings:write`, `admin:pii:phone:read`, `admin:conversation:read`.
- Escalade ADMIN→SUPER_ADMIN, auto-promotion, création SUPER_ADMIN par API : fermées (tests B3 + probe antérieur B4).
- Dernier SUPER_ADMIN protégé en logique séquentielle ; **P2** concurrence non traitée.

### C. Données personnelles

- Masquage par défaut des numéros et WA IDs vérifié (SUPPORT list/detail).
- Accès complet : `admin:pii:phone:read` + `clean_reason()` + audit ; motif espaces refusé (422).
- Recherche téléphonique retirée : aucun oracle `pagination.total`.
- Champs libres transactionnels rédigés ; montants conservés.
- Journaux rédigés sur `/api/admin/audit-logs` et `/api/audit`.

### D. Conversations

- `admin:conversation:read` non délégable (probe : 400 sur tentative SUPPORT).
- SUPPORT/ADMIN sans permission refusés ; SUPER_ADMIN autorisé avec motif valide.
- Corps du message : numéro et OTP masqués, montant `12 500` conservé.
- Isolation inter-commerces conservée (aucune régression détectée).

### E. Journaux d’audit

- Immutabilité : routes GET uniquement sur `/api/admin/audit-logs`.
- Refus RBAC journalisés (V-01).
- Rédaction centralisée (`audit_redaction.py`) couvrant clés, valeurs, imbrication, listes et clés dynamiques.
- Aucun token, mot de passe, code OTP ou contenu de conversation détecté dans les métadonnées testées.
- Limite : stockage en base des métadonnées brutes par `record_audit` ; rédaction uniquement à la lecture (documenté, non corrigé par périmètre).

### F. API et données

- Validation stricte des filtres transactions (V-02).
- Pagination plafonnée ; IDs objets vérifiés sur les détails sensibles (hors V-05).
- Aucune écriture financière depuis l’admin ; corrections métier inchangées.
- Erreurs uniformisées au login admin (V-03).

## J. Tableau consolidé des findings

| ID | Sévérité | Fichier / fonction | État | Bloquant Phase C |
|---|---|---|---|---|
| V-01 | P1 | `deps.py::require_admin_permission` | CLOSED | Non |
| V-02 | P2 | `admin_transactions.py::list_transactions` | CLOSED | Non |
| V-03 | P2 | `admin_auth.py::admin_login` | CLOSED | Non |
| B7-01 | P3 | `auth.py::login` (message rôle sur login marchand) | Open | Non |
| V-04 | P2 | `core/rate_limit.py` | Open | Non (production) |
| V-05 | P3 | `admin_merchants.py::merchant_admin_actions` | Open | Non |
| V-06 | P3 | `admin_roles.py::list_admins` | Open | Non |
| V-07 | P2 | `render.yaml` APP_ENV staging | Open | Non (production) |
| B7-02 | P2 | `admin_roles.py::update_admin` + `count_active_super_admins` (TOCTOU) | Open | Non (production) |
| B7-03 | P2 | `admin_token_version += 1` non atomique | Open | Non (production) |
| B7-04 | P2 | `conftest.py` `create_all` vs Alembic | Open | Non (fidélité tests) |
| B7-05 | P3 | `jti` non utilisé, TTL admin 24 h, tokens legacy sans `pwd` | Open | Non |
| B7-06 | P3 | heuristiques dashboard, `server_default` drift, `main()` CLI non testé | Open | Non |

Aucun P0. Aucun P1 ouvert.

## K. Résultats des tests

| Exécution | Résultat |
|---|---|
| Probe adversarial indépendant `/tmp/opencode/b7_probe.py` | **50 checks, 50 passed, 0 failed** |
| Suite backend SQLite complète (`BIZ_TEST_DB_PATH=/tmp/b7-full.db`) | **544 passed, 4 skipped** |
| Suite complète avec `BIZSENSE_TEST_POSTGRES_URL`（`/tmp/b7-full-pg.db`, PG16 `bizsense-b7-pg`） | **548 passed, 0 skipped** |
| Tests échoués | **0** |
| Tests interrompus | **0** |
| Tests non exécutés | **0** pour le périmètre demandé |

Les 4 tests ignorés sur SQLite sont exactement les tests conditionnés à `BIZSENSE_TEST_POSTGRES_URL` ; ils ont été exécutés et réussis lors du run avec l’URL PostgreSQL.

Limite méthodologique : `conftest.py:9-14` force `DATABASE_URL` vers SQLite pour la majorité des tests ; le run « complet avec PG » ajoute les 4 tests PG dédiés mais ne transforme pas chaque test en test PostgreSQL. Un run réellement tout-PG nécessiterait une modification de `conftest`, interdite pendant cet audit.

## L. Limites de l’audit

- Audit statique + probes sur données synthétiques ; aucun test de charge ni pentest humain.
- Multi-processus non reproduit en condition Render réelle ; inféré par l’isolement des instances de `LoginRateLimiter`.
- Secrets et variables Render non inspectables depuis le dépôt.
- Frontend/Phase C non audité.
- Aucune correction appliquée : les verdicts reposent sur l’état courant du code.

## M. État Git avant/après

- `git status --short --untracked-files=all` : **83 lignes avant, 83 lignes après**, diff vide.
- `git diff` : identique octet pour octet avant/après.
- `git diff --cached` : vide avant et après.
- Seule création autorisée : ce rapport `docs/ADMIN_PHASE_B7_FINAL_SECURITY_AUDIT.md`.
- Aucun fichier source, test, configuration ou migration modifié. Aucun fichier préexistant supprimé.

## N. Confirmation

Aucune correction n’a été appliquée. Aucune base de production touchée. Aucun déploiement. Aucun fournisseur externe contacté. Aucune Phase C démarrée. Conteneur PostgreSQL jetable supprimé.

## O. Recommandations et priorité

1. **Avant production** : traiter V-04 (rate limit distribué), V-07 (`APP_ENV=production`), B7-02 (verrouillage dernier SUPER_ADMIN), B7-03 (incrément atomique), B7-04 (CI PostgreSQL réelle).
2. **Après** : B7-01 (uniformiser message login marchand), V-05, V-06, B7-05, B7-06.
3. **Phase C** : peut démarrer sur la base des contrôles admin vérifiés, sans déploiement, dès autorisation explicite.

## Verdict final

# VALIDABLE SOUS RÉSERVE

Les findings V-01, V-02 et V-03 sont fermés avec preuves indépendantes (50/50 contrôles, suites complètes vertes). Aucun P0/P1 n’est ouvert. Les réserves P2/P3 sont documentées et concernent principalement la production multi-processus, la configuration de déploiement et la fidélité des tests ; elles ne compromettent pas les fonctions essentielles de la Phase C. Ce verdict ne signifie **pas** que la production est validée.
