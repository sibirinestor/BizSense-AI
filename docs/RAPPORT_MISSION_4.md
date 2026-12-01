# Rapport de mission M4 — Sécurité et qualité

**Date :** 30 novembre 2026  
**Branche :** `dev` — HEAD `cbfe887`  
**Statut :** `Testé localement`  
**Référence de départ :** M1–M3 terminées ; suite backend 720 passed / 17 skipped ;
E2E 20/20.  
**Périmètre :** correction des constats A01 à A12 de l'audit M4, sans commit,
push, merge ni déploiement.

---

## 1. Résultat

Les 12 constats sont corrigés ou explicitement documentés comme résiduels :

- **A01/A02** : MFA admin réauthentifiée, obligatoire en production, sessions
  révoquées après rotation, jeton d'enrôlement restreint.
- **A03** : sauvegarde chiffrée vérifiée avant publication, dump clair en
  répertoire temporaire privé, passphrase hors des archives, permissions
  resserrées.
- **A04** : secret de proxy partagé, appels directs refusés en production,
  résolution d'IP cohérente.
- **A05** : cookies `HttpOnly`/`SameSite`/`Secure`, CSRF double soumission,
  suppression de l'usage navigateur de `localStorage` ; Bearer conservé pour
  les clients API.
- **A06** : dépendances Python sans vulnérabilité connue, npm production à zéro,
  audits ajoutés à la CI.
- **A07 à A12** : TLS PostgreSQL obligatoire, e-mail console interdit en
  production, téléphone masqué, docs API cachées, CORS configuré uniquement,
  permissions locales corrigées.

Détail complet : `docs/AUDIT_SECURITE_M4.md`.

---

## 2. Modifications par lot

### 2.1 Authentification et sessions

| Fichier | Modification |
|---|---|
| `backend/app/api/routes/admin_auth.py` | Setup MFA avec réauthentification, secret en attente, activation par jeton court, enrôlement restreint, login via `resolve_client_ip`, cookie admin, révocation |
| `backend/app/core/security.py` | Jetons `admin_mfa_enrollment` et `admin_mfa_activation`, TTL admin configurable |
| `backend/app/core/session_cookies.py` | **Nouveau** : cookies de session, cookies de présence, CSRF double soumission |
| `backend/app/api/deps.py` | Authentification par cookie en plus de Bearer, contrôle CSRF, refus des sessions admin sans MFA en production |
| `backend/app/api/routes/auth.py` | Cookies marchands, CSRF, IP résolue pour login/reset, suppression du jeton dans les réponses cookie |
| `backend/app/schemas/auth.py` | `access_token` optionnel en mode cookie |
| `backend/app/models/merchant.py` | Colonne `mfa_pending_secret` |
| `backend/alembic/versions/0027_admin_mfa_pending.py` | **Nouveau** : migration additive et tolérante aux bases historiques |
| `src/lib/apiClient.js`, `src/lib/api.js`, `src/lib/store.jsx` | Mode cookie, `credentials: include`, CSRF, nettoyage des sessions non vérifiées |
| `src/admin/api/adminApi.js`, `src/admin/auth/adminSession.js` | Login/enrôlement/activation admin, cookie, CSRF, présence de session |
| `src/admin/pages/AdminLogin.jsx`, `src/admin/pages/AdminSettings.jsx` | Parcours d'enrôlement MFA et setup avec mot de passe |
| `src/pages/Auth.jsx` | Plus de préremplissage avec le numéro complet |

### 2.2 Proxy et surface API

| Fichier | Modification |
|---|---|
| `backend/app/main.py` | Secret de proxy obligatoire en production, docs API cachées, CORS uniquement configurables, validation TLS/mail/MFA |
| `backend/app/api/routes/onboarding.py` | `phone_number` retiré de la réponse |
| `functions/_lib/apiProxy.js` | Suppression du secret entrant, ajout du secret serveur |
| `render.yaml` | `PROXY_SHARED_SECRET` généré ; commentaire TLS |
| `backend/.env.example` | Nouvelles variables et obligations production |
| `backend/app/tests/test_production_readiness.py` | CORS testé uniquement via configuration |

### 2.3 Sauvegardes et permissions

| Fichier | Modification |
|---|---|
| `backups/backup_prod.sh` | `umask 077`, répertoire temporaire privé, passphrase hors dossier, vérification de restauration, nettoyage garanti, publication en 600 |
| `backups/README.md` | Nouvelle procédure, quarantaine du dump clair, empreinte chiffrée |
| `backups/` | Dossier 700, logs/archives 600, dump clair historique déplacé dans `quarantine/` sans suppression |
| `backend/.env` | Mode 600 |

### 2.4 Dépendances et CI

| Fichier | Modification |
|---|---|
| `backend/requirements.txt` | FastAPI 0.165.0, Starlette 1.10.0, PyJWT 2.15.1, multipart 0.0.34, pydantic-settings 2.16.3, dotenv 1.2.4, pytest 9.2.0, pytest-asyncio 1.5.0 |
| `.github/workflows/ci.yml` | Révision 0027, `pip-audit`, `npm audit --omit=dev` |

Aucun fichier préexistant non lié n'a été réinitialisé. Les modifications
antérieures de l'arbre de travail sont conservées.

---

## 3. Tests ajoutés ou renforcés

- `backend/app/tests/test_m4_security.py` (**nouveau**) : cookies HttpOnly,
  CSRF, Bearer sans CSRF, session admin sans MFA refusée en production, proxy
  direct refusé, docs cachées.
- `backend/app/tests/test_admin_mfa.py` : réauthentification, rotation,
  révocation, enrôlement production, jeton restreint.
- `backend/app/tests/test_phase16_multi_tenant_isolation.py` : relations
  indirectes (catégorie, client, créance, clôture) et frontière marchand/admin.
- `backend/app/tests/test_m4_backup_script.py` (**nouveau**) : exécution du
  script avec faux outils PostgreSQL, absence de dump clair publié, permissions.
- `backend/app/tests/test_phase14_whatsapp_signup.py` : téléphone complet absent.
- Tests de production existants adaptés au secret de proxy et au TLS.

---

## 4. Preuves d'exécution

| Commande | Résultat |
|---|---|
| `BIZ_TEST_DB_PATH=/dev/shm/m4_full_final2.db .venv/bin/python -m pytest -o addopts='' -q` | **772 passed, 17 skipped** (référence 720/17) |
| Tests PostgreSQL 16 locaux : concurrence + isolation + M4 | **25 passed** |
| `npm test` | **176 passed, 0 failed** |
| `npm run build` | réussi |
| `PYTHON=backend/.venv/bin/python bash e2e/run.sh` | **20/20 parcours** |
| `pip-audit -r backend/requirements.txt` | **No known vulnerabilities found** |
| `npm audit --omit=dev --audit-level=high` | **0 vulnérabilité** |
| `npm audit` complet | 2 avis **dev** (Vite/esbuild) |
| `alembic heads` | `0027_admin_mfa_pending` |
| `test_m4_backup_script.py` | **1 passed** |

Les **17 tests ignorés** sont les mêmes catégories qu'avant M4 : tests de
concurrence PostgreSQL (11), course d'onboarding multi-connexions (1) et tests
conditionnels de migration/identité (5). Ils ne sont pas des échecs ; ils sont
exécutés séparément sur PostgreSQL lorsque `BIZ_TEST_USE_POSTGRES=1`.

---

## 5. Limites et actions restantes

1. **Déploiement** : recopier `PROXY_SHARED_SECRET` de Render vers Cloudflare
   Pages. Sans ce secret, le backend refuse les routes API en production.
2. **Base Neon** : vérifier que `DATABASE_URL` contient `sslmode=require`.
3. **Sauvegardes** : déplacer la passphrase sur l'hôte réel du cron, exécuter
   une sauvegarde et une restauration vers une base jetable. Ne pas supprimer
   le dump en quarantaine sans autorisation et preuve de restauration.
4. **Sessions existantes** : une révocation globale des sessions marchands au
   déploiement est recommandée ; les sessions admin sans MFA sont déjà refusées.
5. **Intégrations externes** : Meta WhatsApp, RodiumAI, SMTP et R2 réels non
   testés ; la CI distante n'a pas été exécutée.
6. **npm dev** : Vite/esbuild restent vulnérables en développement ; prévoir
   Vite 8 avec le lot frontend.
7. **Audit externe** : pas de test d'intrusion ni de charge.

---

## 6. Clôture

Les critères de clôture M4 sont satisfaits localement :

- A01 à A12 corrigés ou documentés comme dépendant d'une action externe ;
- A05 traité comme sous-lot avec tests backend, frontend et E2E ;
- aucune régression sur la suite backend, les tests PostgreSQL, le frontend ou
  les parcours navigateur ;
- audits de dépendances reproductibles et intégrés à la CI ;
- risques résiduels identifiés dans `docs/AUDIT_SECURITE_M4.md`.

**Aucun commit, push, merge, reset ni déploiement n'a été effectué.**
