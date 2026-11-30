# Audit de sécurité M4 — BizSense AI

**Date :** 30 novembre 2026  
**Périmètre :** dépôt local, branche `dev`, HEAD `cbfe887`  
**Référentiels :** OWASP ASVS (authentification, sessions, contrôle d'accès, validation), OWASP API Security Top 10.  
**Statut :** `Testé localement` — aucune vérification sur la production réelle.

Aucun secret n'est reproduit dans ce document. Aucun commit, push, merge ni
déploiement n'a été effectué.

---

## 1. Synthèse

L'audit initial avait relevé **12 constats** : aucun critique confirmé, quatre
élevés, quatre moyens et quatre faibles. Après correction :

| ID | Sévérité initiale | Constat | État M4 |
|---|---|---|---|
| A01 | Élevée | Réinitialisation MFA sans réauthentification | **Corrigé et testé** |
| A02 | Élevée | MFA admin non obligatoire en production | **Corrigé et testé** |
| A03 | Élevée | Dump PostgreSQL de production en clair, permissions laxistes | **Corrigé localement ; archive historique en quarantaine** |
| A04 | Élevée | Backend public + confiance à tout proxy | **Corrigé et testé ; secret à déployer sur Render/Pages** |
| A05 | Moyenne | Jetons en `localStorage`, session admin 24 h | **Corrigé pour le navigateur ; API Bearer conservée** |
| A06 | Moyenne | Dépendances Python/JS obsolètes | **Python corrigé ; npm production à zéro** |
| A07 | Moyenne | TLS PostgreSQL non imposé | **Corrigé et testé** |
| A08 | Moyenne | E-mail console autorisé en production | **Corrigé et testé** |
| A09 | Faible | Numéro complet renvoyé par `/access/exchange` | **Corrigé et testé** |
| A10 | Faible | Swagger/ReDoc/OpenAPI publics | **Corrigé et testé** |
| A11 | Faible | Origines CORS codées en dur | **Corrigé et testé** |
| A12 | Faible | Permissions locales laxistes | **Corrigé localement** |

**Aucune vulnérabilité critique n'est connue à ce stade.** Les risques
résiduels sont listés en section 5.

---

## 2. Constats élevés

### A01 — Réinitialisation MFA sans réauthentification

**Constat initial.** `POST /api/admin/auth/mfa/setup` acceptait un simple jeton
admin et remplaçait `mfa_secret` sans mot de passe, sans code TOTP courant et
sans révoquer les sessions. Un jeton volé suffisait pour casser la MFA du
titulaire ; avec le mot de passe, il permettait une reprise durable du compte.

**Correction.**

- `MfaSetupRequest` exige le mot de passe pour une session admin complète.
- Si la MFA est déjà active, un code TOTP ou de récupération courant est exigé.
- Le nouveau secret est stocké dans `users.mfa_pending_secret` ; le secret actif
  reste valide jusqu'à la preuve du nouveau code.
- La rotation révoque immédiatement `admin_token_version` ; l'activation délivre
  un nouveau jeton après preuve du code.
- Un jeton d'activation court (`admin_mfa_activation`, 10 min) permet de finir
  l'opération sans réutiliser une session révoquée.
- L'enrôlement initial en production utilise un jeton restreint
  (`admin_mfa_enrollment`, 10 min), délivré seulement après mot de passe valide.

**Fichiers :** `backend/app/api/routes/admin_auth.py`,
`backend/app/core/security.py`, `backend/app/core/session_cookies.py`,
`backend/app/models/merchant.py`, `backend/alembic/versions/0027_admin_mfa_pending.py`,
`src/admin/pages/AdminLogin.jsx`, `src/admin/pages/AdminSettings.jsx`.

**Preuves :**

- `test_mfa_rotation_requires_password_and_current_factor` : setup sans mot de
  passe → `401` ; mot de passe sans code courant → `401` ; rotation complète →
  sessions révoquées, ancien secret refusé, nouveau accepté.
- `test_production_requires_mfa_and_only_issues_a_restricted_enrollment_token` :
  le jeton d'enrôlement ne peut pas appeler `/api/admin/auth/me`.

### A02 — MFA admin non obligatoire en production

**Constat initial.** La vérification MFA était conditionnée par
`user.mfa_enabled`. Un administrateur sans MFA se connectait avec le seul mot de
passe, et le jeton admin durait jusqu'à 24 h. La preuve locale donnait
`ADMIN_LOGIN_WITHOUT_MFA_STATUS: 200`.

**Correction.**

- `ADMIN_MFA_REQUIRED_IN_PRODUCTION=true` par défaut ; le démarrage refuse la
  valeur `false` en production.
- Un compte sans MFA ne reçoit qu'un jeton d'enrôlement restreint, jamais une
  session administrative.
- Une session admin existante sans MFA est refusée par `get_current_admin_user`
  dès que la politique production est active.
- Durée de session admin réduite à 8 h par défaut
  (`ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES=480`).

**Preuves :** test d'enrôlement production, test de refus d'une session
antérieure sans MFA, validation `ADMIN_MFA_REQUIRED_IN_PRODUCTION` au démarrage.

### A03 — Sauvegarde de production en clair et permissions laxistes

**Constat initial.** Un dump PostgreSQL de production non chiffré subsistait
dans `backups/` (mode 664), le répertoire était en 775 et la phrase de passe
était stockée dans le même dossier que les archives.

**Correction.**

- Le script utilise `umask 077`, crée un répertoire de travail privé et garde le
  dump en clair uniquement dans ce répertoire temporaire.
- Le dump est chiffré, **déchiffré et vérifié avec `pg_restore --list`** avant
  publication de l'archive et suppression du clair.
- Le `trap` supprime le répertoire temporaire même en cas d'échec.
- L'archive publiée et son empreinte sont en mode 600 ; le dossier est en 700.
- La phrase de passe est déplacée hors de `backups/` vers
  `$HOME/.config/bizsense/backup-passphrase` (surchargeable par
  `BACKUP_PASSPHRASE_FILE`). Le script refuse une phrase de passe située dans
  le dossier des archives.
- Le dump clair historique a été déplacé dans `backups/quarantine/` (700/600),
  **sans suppression** ; sa suppression exige une autorisation et une
  restauration vérifiée.

**Fichiers :** `backups/backup_prod.sh`, `backups/README.md`.

**Preuve :** `test_backup_script_keeps_plaintext_in_private_workdir_and_verifies_archive`
exécute le script avec de faux `pg_dump`/`pg_restore`, vérifie l'absence de dump
clair publié, la présence d'une archive `.gpg` en 600 et le dossier en 700.

**Limite :** le cron réel et la restauration vers une base cible de production
n'ont pas été exécutés. Le dump clair en quarantaine reste présent localement.

### A04 — Backend public et confiance à tout proxy

**Constat initial.** `render.yaml` déclare un service web public sans allowlist ;
`FORWARDED_ALLOW_IPS="*"` ; `login`, `forgot-password` et `admin/login`
utilisaient l'IP du pair brut. Avec uvicorn configuré ainsi, une preuve locale a
montré que 31 échecs avec des `X-Forwarded-For` différents restaient en 401,
alors que 31 échecs avec la même valeur finissaient en 429.

**Correction.**

- `PROXY_SHARED_SECRET` (32 caractères minimum) obligatoire en production.
- La Function Cloudflare Pages supprime tout en-tête client
  `X-BizSense-Proxy-Secret` et ajoute le secret côté serveur.
- Un middleware refuse en production tout appel API direct sans secret
  (`403 Forbidden`), sauf `/health`, `/health/ready`, `/privacy`, les préflights
  CORS et le webhook Meta (protégé par HMAC).
- `login`, `forgot-password` et `admin/login` utilisent désormais
  `resolve_client_ip`, comme l'OTP et l'inscription.
- `render.yaml` déclare `PROXY_SHARED_SECRET` en `generateValue`.

**Fichiers :** `backend/app/main.py`, `backend/app/api/deps.py`,
`backend/app/api/routes/auth.py`, `backend/app/api/routes/admin_auth.py`,
`functions/_lib/apiProxy.js`, `render.yaml`.

**Preuves :** `test_production_proxy_secret_blocks_direct_backend_calls` (403
sans secret, 401 avec secret, health et webhook non bloqués) ; parcours E2E
complet via proxy et cookies.

**Action de déploiement requise :** recopier la valeur générée par Render dans
`PROXY_SHARED_SECRET` du projet Cloudflare Pages **avant** la bascule. Sans
cela, le backend refuse toutes les routes API (fail closed).

---

## 3. Constats moyens

### A05 — Jetons en `localStorage` → cookies HttpOnly + CSRF

**Correction navigateur.**

- Cookies `bizsense_session` / `bizsense_admin_session` : `HttpOnly`,
  `SameSite=Lax`, `Secure` hors développement, `Path=/`, durée alignée sur le
  jeton.
- Cookies de présence non sensibles pour l'initialisation de l'interface.
- Cookies CSRF séparés (`bizsense_csrf`, `bizsense_admin_csrf`), recopiés dans
  `X-CSRF-Token` pour toute requête mutante authentifiée par cookie.
- Le client frontend n'écrit plus de jeton dans `localStorage` ; il envoie
  `X-BizSense-Session-Mode: cookie` et `credentials: include`.
- Les réponses de connexion en mode cookie ne contiennent pas de jeton.
- Les clients API hors navigateur conservent `Authorization: Bearer` pour
  compatibilité ; le CSRF n'est alors pas requis.
- Les cookies marchand et admin sont distincts ; un cookie marchand n'ouvre
  jamais une route admin.

**Preuves :** `test_merchant_cookie_session_is_httponly_and_csrf_protected`,
`test_admin_cookie_session_and_csrf`, `test_bearer_clients_do_not_need_csrf`,
E2E 20/20 (connexion, déconnexion, back-office).

**Résidu documenté :** les réponses API hors mode cookie contiennent encore
`access_token` pour les intégrations existantes. Le navigateur ne le reçoit pas
et ne le stocke pas ; une suppression totale du champ exigerait une version
majeure de l'API. Un XSS peut toujours agir avec le cookie de la victime, mais
ne peut plus lire le jeton.

### A06 — Dépendances

**Python.** `pip-audit -r requirements.txt` : **aucune vulnérabilité connue**
après montée vers FastAPI 0.165.0, Starlette 1.10.0, PyJWT 2.15.1,
python-multipart 0.0.34, pydantic-settings 2.16.3, python-dotenv 1.2.4,
pytest 9.2.0 et pytest-asyncio 1.5.0.

**npm.** `npm audit --omit=dev --audit-level=high` : **0 vulnérabilité**. Les
deux avis restants (`vite` élevé, `esbuild` modéré) sont **dev uniquement** et
leur correction impose Vite 8, une montée majeure. Le bundle de production ne
contient que React. Ce résidu est assumé et vérifié en CI séparément.

**CI :** `pip-audit` et `npm audit --omit=dev` ajoutés aux workflows.

### A07 — TLS PostgreSQL

Le démarrage en production refuse désormais une URL PostgreSQL sans
`sslmode=require`, `verify-ca` ou `verify-full` (ou paramètre `ssl`). Testé par
`test_production_postgres_requires_tls`.

### A08 — E-mail console

Le mode `EMAIL_PROVIDER=console` journalise le corps complet, y compris les
liens de réinitialisation. En production, le démarrage **échoue** désormais au
lieu d'avertir. `render.yaml` utilise `smtp`.

**Preuve :** `test_production_requires_console_email_to_be_refused`.

---

## 4. Constats faibles

| ID | Correction | Preuve |
|---|---|---|
| A09 | `/access/exchange` ne renvoie plus `phone_number`, seulement `phone_masked` et un message invitant à saisir son numéro | `test_access_link...` mis à jour ; assertion `wa not in payload` |
| A10 | `/docs`, `/redoc`, `/openapi.json` renvoient 404 en production | `test_production_hides_api_docs` |
| A11 | CORS uniquement via `CORS_ORIGINS` ; liste Render codée en dur supprimée | `test_cors_allows_only_the_configured_origins` |
| A12 | `backend/.env` en 600, `backups/` en 700, logs/archives en 600 | vérification locale `stat` |

---

## 5. Risques résiduels et limites

1. **Vérification production non réalisée** : aucun accès Render, Neon,
   Cloudflare Pages ou CI distante. Le secret de proxy doit être configuré des
   deux côtés avant déploiement.
2. **Jetons antérieurs au déploiement** : les jetons admin existants sans MFA
   sont refusés dès que la politique est active, mais les anciens jetons
   marchands restent valides jusqu'à expiration. Une révocation globale
   (`auth_token_version`) au déploiement est recommandée.
3. **Sauvegardes** : le cron réel, l'envoi R2 et une restauration complète vers
   une base cible n'ont pas été rejoués. Le dump clair historique est en
   quarantaine, pas supprimé.
4. **Intégrations** : Meta WhatsApp, RodiumAI, SMTP et R2 réels non testés.
5. **npm dev** : Vite/esbuild restent vulnérables en développement ; montée
   majeure à planifier.
6. **XSS** : les cookies HttpOnly empêchent l'exfiltration du jeton, pas les
   actions malveillantes pendant une session active. La CSP et l'absence de
   contenu tiers restent la première défense.
7. **Audit externe** : aucun test d'intrusion ni test de charge.
8. **Verrous de compte** : le limiteur de connexion reste un mécanisme de
   disponibilité ; une attaque distribuée peut verrouiller un compte ciblé.
   Les journaux d'audit sont désormais correctement attribués à l'IP résolue.

---

## 6. Contrôles vérifiés comme solides

- Isolation multi-tenant : 404 indistinguable, scope systématique, tests SQLite
  et PostgreSQL, relations indirectes et frontière admin/marchand.
- RBAC serveur, permissions administratives non délégables.
- Webhook WhatsApp : HMAC en temps constant, fail-closed, limite de taille,
  idempotence et reprises.
- Liens d'accès : aléatoires, hachés, TTL, usage unique, jamais de session par
  le lien seul.
- Données personnelles : téléphone masqué par défaut, permission dédiée,
  motif et audit.
- Rédaction des journaux, erreurs 500 génériques avec request ID.
- CSP/HSTS statiques, `X-Frame-Options: DENY`, `no-store` sur l'API et le
  back-office.
- Aucun upload ni injection SQL identifiée ; conteneur non-root ; secrets non
  versionnés.

---

## 7. Preuves d'exécution

| Vérification | Résultat |
|---|---|
| Suite backend SQLite | **772 passed, 17 skipped** |
| Tests PostgreSQL locaux (concurrence + isolation + M4) | **25 passed** |
| Tests frontend | **176 passed** |
| Build frontend | réussi |
| E2E navigateur | **20/20** |
| `pip-audit -r backend/requirements.txt` | **No known vulnerabilities** |
| `npm audit --omit=dev --audit-level=high` | **0 vulnérabilité** |
| `npm audit` complet | 2 avis dev (Vite/esbuild), documentés |
| `alembic heads` | `0027_admin_mfa_pending` (tête unique) |
| Test du script de sauvegarde | **1 passed** |
