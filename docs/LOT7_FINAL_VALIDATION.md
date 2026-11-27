# LOT7 — Audit final de consolidation et validation du MVP BizSense AI

- **Date de l'audit** : 2026-11-26
- **Base d'audit** : `docs/lot6-production@28c7225` (contient LOT5 → LOT5.1 → LOT5.2 → LOT6)
- **Worktree isolé** : `/tmp/bizsense-lot7-audit`, branche `audit/lot7-final-validation`
- **Périmètre** : Git, fonctionnel, cohérence production, tests, limites métier
- **Hors périmètre exécuté** : merge, push, déploiement, modification de base réelle

## Notation des niveaux de preuve

| Marque | Signification |
| --- | --- |
| **[T]** | Vérifié par un test exécuté pendant cet audit (commande et résultat reportés §5) |
| **[I]** | Vérifié par inspection du code ou de la configuration |
| **[R]** | Rapporté par un travail précédent, non revérifié ici |
| **[N]** | Non vérifié / hors de portée de l'environnement d'audit |
| **[INF]** | À tester sur une infrastructure réelle (WhatsApp Cloud, SMTP, hébergeur) |

---

## 1. Résumé exécutif

L'audit a été conduit dans un worktree neuf créé depuis `28c7225`. Aucun des éléments protégés (dépôt principal, 98 entrées locales, six branches existantes) n'a été modifié, fusionné, supprimé ou poussé.

**Les résultats majeurs rapportés par les LOT précédents sont reproductibles sur cette base** :

- suite backend complète sur PostgreSQL 16 jetable : **577 réussis, 0 ignoré** `[T]` ;
- même suite sans PostgreSQL : **572 réussis, 5 ignorés** (les 5 tests conditionnés à une base réelle) `[T]` ;
- tests frontend : **119 réussis** `[T]` ;
- build frontend Vite : **succès**, `VITE_API_URL` injectée dans le bundle `[T]` ;
- image Docker backend : **build réussi**, `docker compose config` valide, conteneur démarré contre PostgreSQL 16 avec `/health` et `/health/ready` conformes `[T]` ;
- migrations Alembic `0001 → 0014` : montée, `downgrade 0013`, remontée sur base vierge, défaut serveur `users.role = 'merchant_owner'` `[T]` ;
- parcours HTTP sur PostgreSQL réel (inscription, vérification, connexion, vente, dépense, créance, remboursement, rapport hebdomadaire, refus admin, isolation entre commerces) `[T]` ;
- parcours WhatsApp en mode simulé (menu, vente cash, vente produit, vente à crédit, remboursement partiel, rejeu de message) `[T]`.

**Un blocage de consolidation sérieux subsiste** : `integration/admin-ui-lot5` (`9bd99ea`) et la lignée LOT5.1/LOT5.2 créent **le même fichier de migration** `backend/alembic/versions/0014_normalize_user_role_values.py` avec **le même revision id**, mais des contenus différents. La version de `9bd99ea` est l'**ancienne** version, celle qui provoquait l'échec PostgreSQL (`operator does not exist: date >= character varying` de la même famille de correctifs, via `existing_server_default`). Fusionner cette branche après la lignée validée réintroduirait la panne ou produirait un conflit add/add dont la mauvaise résolution casse PostgreSQL. `integration/admin-ui-lot5` est **superseded** par la lignée A, à deux fichiers près, et ces deux fichiers sont précisément le conflit.

**Décision : GO sous conditions** (§11). Les conditions portent sur l'ordre de consolidation, l'absence de CI, l'absence de sauvegarde automatisée, le SMTP réel, le WhatsApp Cloud réel et la limitation COGS.

---

## 2. État Git initial et final

### 2.1 Branches et commits (état initial, identique à l'état final)

| Branche | Commit | Date | État working tree | Apports spécifiques | Dépendances | Risques de consolidation |
| --- | --- | --- | --- | --- | --- | --- |
| `dev` | `0b26374` | 2026-11-25 | **sale : 98 entrées** (64 non suivies + 34 modifiées) | Base de tous les travaux | — | Aucun commit ne doit être créé sur `dev` depuis ce worktree |
| `integration/mvp-frontend-lot5` | `6bf9574` | 2026-11-26 | propre | LOT5 : 5 commits, 149 fichiers (landing, SPA, admin réelle) | `dev` | Aucun : contient déjà LOT5.1/LOT5.2 ? **Non** (0014 absent à ce commit) |
| `integration/admin-ui-lot5` | `9bd99ea` | 2026-11-26 | propre | 6 commits, 134 fichiers ; 2 commits (`00ad86c`, `9bd99ea`) au-delà de `dev` | `dev` seul, **sans** `6bf9574` | **Élevé** : 2 fichiers en conflit add/add avec la lignée A (voir 2.3) |
| `release/mvp-pilot-2026-11-26` | `42fd142` | 2026-11-26 | propre | Release MVP pilote (ancêtre de A) | `dev` | Aucun (contenu dans A) |
| `fix/lot51-role-invariant` | `6aa0cb3` | 2026-11-26 | propre | LOT5.1 + LOT5.2 (0014 corrigée, filtres de date PG) | A | Aucun (contenu dans 28c7225) |
| `docs/lot6-production` | `28c7225` | 2026-11-26 | propre | LOT6 : 3 commits, 16 fichiers depuis `6bf9574` (5 documents + README + `.env.example`, plus le code LOT5.1/LOT5.2 déjà compté ci-dessus) | `6aa0cb3` | Aucun (docs uniquement) |
| `audit/lot7-final-validation` | *(ce rapport)* | 2026-11-26 | propre | LOT7 : ce fichier uniquement | `28c7225` | — |

`merge-base(dev, X) = 0b26374` pour toutes les branches candidates : aucune n'a rebasé `dev`.

### 2.2 Lignée réelle

```
dev 0b26374
 └─ f9afdfd … 4bbf69a … fd01b97 … 42fd142 (release/mvp-pilot-2026-11-26)
     └─ 6bf9574 (integration/mvp-frontend-lot5)
         └─ f55804d (LOT5.1)
             └─ 6aa0cb3 (LOT5.2 fix/lot51-role-invariant)
                 └─ 28c7225 (docs/lot6-production, base de cet audit)

dev 0b26374
 └─ 00ad86c … 9bd99ea (integration/admin-ui-lot5)   [lignée parallèle, sans 6bf9574]
```

### 2.3 Conflit de consolidation identifié `[I]`

| Fait vérifié | Détail |
| --- | --- |
| Même chemin, même revision id | `backend/alembic/versions/0014_normalize_user_role_values.py`, revision `0014_normalize_user_role_values`, `down_revision = 0013_admin_foundation`, présent dans `9bd99ea` **et** dans `f55804d`/`6aa0cb3`/`28c7225` |
| Contenus différents | `git diff 9bd99ea 28c7225` sur ce fichier : 12 lignes modifiées |
| Différence fonctionnelle | version `9bd99ea` : `batch_op.alter_column(..., nullable=False, existing_server_default=sa.text(f"'{current}'"))` — l'inspecteur PostgreSQL renvoie `'merchant_owner'::character varying`, ce qui casse le quoting ; version `28c7225` : `existing_nullable=False`, **`existing_server_default` volontairement omis**, `server_default=sa.text(f"'{default}'")` |
| Conséquence si fusion naïve | conflit add/add (fichier absent de la base `dev`) ; une résolution qui retient `9bd99ea` réintroduit l'échec PostgreSQL corrigé en LOT5.2 |
| Recouvrement des branches | `dev..6bf9574` = 149 fichiers ; `dev..9bd99ea` = 134 fichiers ; **132 des 134 fichiers de B existent dans A** ; les 2 seuls fichiers propres à B sont `0014_normalize_user_role_values.py` et `test_migration_0014_user_role_values.py` — précisément le conflit |
| Apport propre réel de B | `00ad86c` (polish UI admin) et `9bd99ea` (adaptation admin + normalisation rôles) ; le test de migration de B est une version **moins complète** (95 insertions de moins dans la version A) |

Conclusion Git : la consolidation correcte est **A puis documents**, sans `admin-ui-lot5`. Si un apport visuel de `00ad86c` est souhaité, il doit être extrait par chemin, jamais par fusion de branche.

### 2.4 Références supplémentaires présentes sur la machine (hors périmètre demandé)

Cinq références supplémentaires existent en worktree, toutes basées sur `dev@0b26374` et **aucune n'est un ancêtre de `28c7225`**. Elles correspondent aux itérations antérieures du menu WhatsApp B3 et de l'UI admin, dont le contenu fonctionnel est repris et étendu dans la lignée A.

| Réf | Commit | Constat `[I]` |
| --- | --- | --- |
| `feat/admin-ui-polish` | `ecd5417` | Même message de commit que `00ad86c` (itération antérieure). Tous ses fichiers `src/admin` existent dans `28c7225`, avec le contenu étendu de la consolidation |
| `fix/b3-whatsapp-button-ids` | `3b04d87` | Ids namespacés (`confirm:<pending_id>:…`) et repli texte : présents dans `28c7225` et couverts par les tests `test_namespaced_confirm_button_*`, `test_legacy_interactive_confirm_id_*`, `test_menu_is_sent_as_interactive_list_*` `[T]` |
| `dev-whatsapp-menu-b3` | `fe26bcf` | Même famille, itération antérieure du menu |
| `integration/whatsapp-menu-b3` | `fe26bcf` | Même commit que la précédente |
| `backport/whatsapp-menu-interactive` | `3b04d87` | Même commit que `fix/b3-whatsapp-button-ids` ; worktree `/tmp/backport-wa-menu` déjà marqué `prunable` (laissé en place, aucun `prune` exécuté) |

Ces références ne doivent être **ni fusionnées ni supprimées** : elles sont historiques et superseded. Comme pour `admin-ui-lot5`, un apport éventuel doit être extrait par chemin et revérifié, jamais par fusion de branche.

### 2.5 État final

| Élément | État final |
| --- | --- |
| Dépôt principal `/home/nestor/Documents/Bizsense ai` | `dev@0b26374`, **98 entrées locales inchangées**, aucun fichier touché |
| Branches protégées | SHAs **identiques** à l'état initial |
| Worktree d'audit | `/tmp/bizsense-lot7-audit`, working tree **propre** (symlinks d'outillage et `dist/` retirés, conteneurs et fichiers temporaires supprimés) |
| Opérations interdites | Aucun merge, cherry-pick, rebase, push, déploiement, `git add .`, `reset --hard`, `clean`, `worktree prune`, suppression de branche/worktree |
| Commit créé | **un seul**, ce rapport |

---

## 3. Architecture réellement vérifiée

`[I]` sauf mention contraire.

| Couche | Réalité du code | Preuve |
| --- | --- | --- |
| API | FastAPI, `app/main.py`, routers montés : health, privacy, auth, 11 routers admin, ai_analyses, audit, financial_accounts, customers, receivables, reconciliations, reports, categories, products, sales, simulate, conversations, pending_confirmations, transactions, whatsapp_webhook, whatsapp_status | `main.py:171-199` |
| Base | SQLAlchemy 2 + Alembic ; `create_engine(url, connect_args=…, hide_parameters=True)` ; SQLite par défaut en local, PostgreSQL via `DATABASE_URL` | `app/db/session.py:19` |
| Migrations | Chaîne `0001 → 0014`, tête unique `0014_normalize_user_role_values`, `down_revision = 0013_admin_foundation` | `alembic current`/`heads` sur PG `[T]` |
| Pool | valeurs par défaut SQLAlchemy (`pool_size=5`, `max_overflow=10`, `pool_pre_ping` désactivé) — conforme à `docs/POSTGRESQL.md` | `session.py` + doc |
| Frontend | SPA React/Vite, deux entrées (`src/main.jsx`, `src/admin/AdminApp.jsx`), `VITE_API_URL` lue au build, repli Render uniquement si servie depuis `*.onrender.com` | build `[T]`, `src/lib/apiClient.js` |
| Temps réel / files | Aucun broker : traitement synchrone dans la requête webhook ; limiteur de connexions de login **en mémoire du processus** | `app/core/rate_limit.py:9-13` |
| WhatsApp | Provider `simulated` (défaut) ou Cloud (`cloud`/`meta`) ; webhook GET `hub.mode`/`hub.verify_token`/`hub.challenge` ; POST avec vérification de signature | `whatsapp_webhook.py:70-72`, tests `[T]` |
| Conteneur | `python:3.11-slim`, uvicorn `--proxy-headers`, **pas de `USER` non-root**, pas de `HEALTHCHECK` dans l'image (celui de Compose interroge `/health`) | `backend/Dockerfile` |
| Compose | `db` (postgres:16, `127.0.0.1:5432`), `backend` (build local, `8000:8000`, volume `./backend`, healthcheck, `depends_on: service_healthy`) | `docker-compose.yml`, `docker compose config` `[T]` |
| CI/CD | **Aucun workflow** (`.github/workflows` absent) ; `render.yaml` déploie `dev` en `autoDeployTrigger: commit` | inspection |
| Sauvegarde | **Aucun script** `pg_dump`/`pg_restore` dans le dépôt hors documentation | inspection |

---

## 4. État de chaque LOT

| LOT | Commit(s) | Périmètre | Preuves disponibles | Verdict |
| --- | --- | --- | --- | --- |
| LOT5 | `f9afdfd`…`6bf9574` | Consolidation frontend, landing, admin réelle | 119 tests frontend `[T]`, build `[T]`, 577 backend `[T]`, admin refusée aux marchands `[T]` | **Cohérent** |
| LOT5.1 | `f55804d` | Invariant de rôle + migration `0014` | roundtrip 0014 sur PG vierge `[T]`, test de migration exécuté sur PG `[T]` (0 ignoré) | **Cohérent** |
| LOT5.2 | `6aa0cb3` | Filtres de date PostgreSQL (bind d'objets `date`), validation PG 16 | suite complète PG 16 `[T]`, smoke HTTP PG `[T]` | **Cohérent** |
| LOT6 | `28c7225` | 5 documents de production + README + `.env.example` | comparaison doc/code (§6) | **Cohérent sauf écarts mineurs** |
| LOT6 (admin-ui antérieur) | `9bd99ea` | UI admin parallèle | §2.3 | **Superseded**, ne pas fusionner |

---

## 5. Résultats des tests exécutés

Toutes les commandes ont été exécutées dans `/tmp/bizsense-lot7-audit`, avec l'interpréteur du venv du dépôt principal lié par symlink (retiré depuis), sur des bases **jetables**.

| # | Test | Commande | Résultat | Limites |
| --- | --- | --- | --- | --- |
| 1 | Backend, SQLite | `BIZ_TEST_DB_PATH=/tmp/lot7-sqlite.db PYTHONPATH=. python -m pytest -o addopts="" -p no:cacheprovider -p no:warnings -q app/tests` | **572 passed, 5 skipped** (380,59 s) | 5 tests marqués `skipif` sur `BIZSENSE_TEST_POSTGRES_URL` (`test_migration_0013_admin_foundation`, `test_migration_0014_user_role_values`, `test_phase11_identity_phase1`, `test_phase12b_security_hardening`, `test_phase12_phone_verification`) |
| 2 | Backend, PostgreSQL 16.16 jetable | idem + `BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://…@127.0.0.1:55433/bizsense_test` | **577 passed, 0 skipped** (419,73 s) | Postgres local en conteneur, pas un service managé |
| 3 | Tests frontend | `npm test` (`node --test`) | **119 passed, 0 failed** | Tests unitaires JS, pas d'E2E |
| 4 | Build frontend | `VITE_API_URL=https://api.example.com npm run build` | **succès** ; `VITE_API_URL` présent dans `dist/assets/index-*.js` et `AdminApp-*.js` ; aucun secret backend dans le bundle | Bundle non servi par un CDN |
| 5 | Compose | `docker compose config --quiet` | **valide** | Validation statique |
| 6 | Image Docker | `DOCKER_CONFIG=/tmp/<tmp> docker build -t bizsense-backend:lot7-audit backend` | **succès** (`sha256:70cbbf8a…`) | Contexte `credsStore=desktop` contourné par config vide |
| 7 | Démarrage conteneur + PG | image ci-dessus, `DATABASE_URL` vers PG 16, port `127.0.0.1:18000` | `/health` → `{"status":"ok"}` ; `/health/ready` → `ready`, `database: true` ; `missing` liste WhatsApp/frontend/privacy non configurés (attendu) | Pas de trafic réel, pas de charge |
| 8 | Migrations sur base vierge | `alembic upgrade head` → `alembic downgrade 0013_admin_foundation` → `alembic upgrade head` | **0014 (head)** ; `users.role` défaut serveur `'merchant_owner'::character varying` ; downgrade et remontée OK | Base vide, sans données historiques |
| 9 | Smoke HTTP sur PG réel | inscription + vérification + connexion, `POST /api/transactions` ×2, `credit_sale` refusée, `GET /api/reports/weekly-summary`, `GET /api/receivables`, lecture croisée entre commerces, `GET /api/admin/*` | vente **201** (5 000 XOF), dépense **201**, `credit_sale` **422** (refus par conception : flux dédié), lecture croisée **404**, admin **404/401** pour un marchand, rapport cohérent (10 000 ventes − 1 200 dépenses = 8 800 attendu) | Deux comptes de test, montants fictifs |
| 10 | WhatsApp simulé (mode `simulated`) | `POST /api/simulate/whatsapp` | menu d'aide, `vente 2500 cash` → aperçu → confirmation → transaction 2 500 ; vente produit `1 sac de Riz à 3 000, payé 3 000 en cash` → vente 3 000 ; `Kossi me doit 5 000` → créance ; `Kossi a remboursé 2 000` → reste 3 000 (`partially_paid`) ; rejeu du même `external_message_id` → **aucune réponse, aucune écriture** ; message ambigu → question de clarification, **aucune écriture** | Provider `simulated`, pas le Cloud réel |
| 11 | Vérification anti-invention IA | inspection + tests `test_invented_amount_rejected`, `test_amount_mismatch_rejected` | rejet des montants non référencés `[T]` ; `financial_rules.can_compute_net_profit = False` avec `net_profit_reason` `[T]` | Appels réels au fournisseur Rodium non testés |

Non exécutés : Playwright 25/25 `[R]`, tests sur WhatsApp Cloud `[INF]`, SMTP externe `[INF]`, restauration de sauvegarde `[N]`.

---

## 6. Anomalies détectées

### 6.1 Anomalies de consolidation

| # | Gravité | Anomalie | Preuve |
| --- | --- | --- | --- |
| A1 | **Critique** | Double `0014` (même revision id, contenus différents) entre `9bd99ea` et la lignée validée ; la version admin est l'ancienne, non corrigée pour PostgreSQL | §2.3 `[I]` |
| A2 | Élevée | `render.yaml` déploie automatiquement `dev` à chaque commit, sans CI ni revue ; `dev` porte 98 entrées locales dont des copies non commitées de migrations `0011`–`0013` et de modules admin | `render.yaml:14,95` `[I]` |

### 6.2 Anomalies fonctionnelles observées

| # | Gravité | Anomalie | Preuve |
| --- | --- | --- | --- |
| F1 | Moyenne | Un remboursement dicté sans moyen de paiement (`« Kossi a remboursé 2 000 »`) affiche un aperçu confirmable avec « Paiement : non précisé », puis échoue à la confirmation avec le code technique `operation_1:payment_method_required` et bascule en `awaiting_transaction_correction`. La récupération fonctionne (répondre `cash`), mais l'aperçu ne devrait pas proposer une confirmation invalide et le message ne devrait pas exposer un code interne | smoke WhatsApp `[T]` |
| F2 | Moyenne | Compréhension limitée de la forme « payé cash » sans montant : `« J'ai vendu un sac de Riz pour 3 000 FCFA, payé cash »` est interprété comme un reste à payer de 3 000 et demande un client, alors que la forme explicite `« payé 3 000 en cash »` fonctionne. Aucune écriture n'est faite sans confirmation : le comportement est sûr mais bloquant pour le commerçant | smoke WhatsApp `[T]`, `sale_conversation_service.py:411-424` `[I]` |
| F3 | Faible | Refus admin incohérents côté API : `404` sur `/api/admin/dashboard/overview`, `401` sur `/api/admin/merchants` pour un jeton marchand. Les deux refusent l'accès, mais le contrat n'est pas homogène | smoke HTTP `[T]` |
| F4 | Faible | Les endpoints métier exigent un compte vérifié par e-mail **ou** un numéro prouvé via WhatsApp ; sans vérification, toute écriture renvoie `403 Account verification required`. C'est conforme à la conception, mais impose un SMTP opérationnel dès le pilote | smoke HTTP `[T]`, `app/api/deps.py:122-128` `[I]` |

### 6.3 Écarts documentation / code

| # | Gravité | Écart | Détail |
| --- | --- | --- | --- |
| D1 | Faible | `WHATSAPP_PROVIDER` documenté comme `simulated \| cloud`, alors que le code accepte aussi `meta` | `main.py:74,117` ; `ENVIRONMENT_VARIABLES.md:78` |
| D2 | Faible | `TRANSCRIPTION_ALLOWED_MIME_TYPES` utilisé par le code mais absent de `ENVIRONMENT_VARIABLES.md` (seule variable non documentée sur 71 champs `Settings`) | comparaison automatique `[I]` |
| D3 | Faible | `docs/POSTGRESQL.md` explique le pool par worker mais ne rappelle pas que le limiteur de login est en mémoire : passer à plusieurs workers désactive de fait la protection anti-bruteforce (sujet déjà traité dans `docs/TECHNICAL_DEBT.md`) | `rate_limit.py:9-13` `[I]` |
| D4 | Faible | Le conteneur tourne en `root` et l'image n'a pas de `HEALTHCHECK` ; la documentation ne le signale pas | `backend/Dockerfile` `[I]` |

### 6.4 Points vérifiés conformes (pas des anomalies)

- `/health/ready` ne renvoie `503` que si la base échoue ; une configuration WhatsApp/frontend absente reste `ready` avec `missing` explicite `[T]`.
- `CORS_ORIGINS` vide ou `*` refusé en production, origines Render ajoutées uniquement en production `[I]`.
- `AUTH_SECRET_KEY` faible, `DEBUG=true`, `SMTP_FROM` en `@bizsense.local`, `PRIVACY_CONTACT_EMAIL` absent et `WHATSAPP_PROVIDER=simulated` sont refusés en production `[I]`.
- Migration `0014` : correctif PostgreSQL présent, `existing_server_default` omis, roundtrip validé `[T]`.
- Ordre de déploiement documenté (code compatible **avant** `alembic upgrade`) cohérent avec le `downgrade` testé `[T]`/`[I]`.
- Sauvegarde : la documentation décrit une procédure `pg_dump`/`pg_restore` sans prétendre qu'elle est automatisée `[I]`.
- Limite COGS : aucun libellé « bénéfice », « marge » ou « profit » dans `src/` ; le rapport hebdomadaire affiche « Le chiffre d'affaires … n'est pas la trésorerie encaissée, ni le bénéfice » `[T]`/`[I]`.

---

## 7. Risques

### Critiques

1. **Consolidation de `admin-ui-lot5`** : réintroduit une migration `0014` non corrigée (A1). Bloquant pour toute fusion de cette branche.

### Élevés

2. **Absence de CI** : aucun test automatique avant déploiement ; `render.yaml` reconstruit `dev` à chaque commit (A2).
3. **Absence de sauvegarde automatisée** : procédure documentée mais non planifiée ; aucune restauration testée.
4. **WhatsApp Cloud non validé de bout en bout** : signature, média et envoi ne sont prouvés que par tests unitaires et simulation ; aucune preuve avec un compte Meta réel `[INF]`.
5. **SMTP réel non validé** : sans livraison d'e-mail, un nouveau commerçant ne peut pas utiliser l'API métier (F4).

### Moyens

6. **Limiteur de login en mémoire** : inopérant dès deux workers ou deux instances (D3).
7. **Aperçu de remboursement confirmable mais invalide** et message d'erreur technique (F1).
8. **Compréhension des ventes produit** dépendante de formulations explicites (F2).
9. **Conteneur en root** sans healthcheck d'image (D4).
10. **Aucun suivi de stock/COGS** : toute analyse de rentabilité restera limitée au chiffre d'affaires, aux dépenses et à la trésorerie.

### Faibles

11. Refus admin `404`/`401` hétérogènes (F3).
12. Trois écarts documentaires mineurs (D1, D2, D3).
13. Aucun test E2E rejoué pendant cet audit (Playwright `[R]`).

---

## 8. Éléments encore non testés

| Élément | Statut |
| --- | --- |
| WhatsApp Cloud réel (vérification webhook, signature, envoi, médias, modèles de messages) | `[INF]` |
| Livraison SMTP réelle, délivrabilité, SPF/DKIM | `[INF]` |
| Restauration d'une sauvegarde sur une base neuve | `[N]` |
| PostgreSQL managé (Supabase pooler, latence, coupures, `pool_pre_ping` désactivé) | `[INF]` |
| Plusieurs workers uvicorn ou plusieurs instances | `[N]` |
| Tests Playwright 25/25 | `[R]` (non rejoués) |
| Navigateurs mobiles réels et performances sur réseau 3G | `[N]` |
| Charge (nombre de messages WhatsApp simultanés) | `[N]` |
| Fournisseur Rodium (extraction de ventes, transcription, analyse) | `[N]` (clé absente) |
| Accès SUPER_ADMIN de bout en bout via le frontend | partiel `[T]` (refus marchand testé, parcours admin complet non rejoué) |

---

## 9. Conditions indispensables avant pilote

1. **Consolider uniquement la lignée A** (`6bf9574` → `f55804d` → `6aa0cb3` → `28c7225`) et **ne pas fusionner** `integration/admin-ui-lot5`.
2. **Ne jamais committer `dev` en l'état** : 98 entrées locales, dont des copies non commitées de migrations et de modules admin. Toute consolidation doit partir des branches, pas du working tree.
3. **Mettre en place un minimum de CI** (tests backend SQLite + PostgreSQL, tests frontend, build) avant tout déploiement automatique.
4. **Configurer SMTP réel** et vérifier la réception d'un e-mail de vérification depuis un domaine réel.
5. **Configurer WhatsApp Cloud** (secret d'application, verify token, token d'accès, `phone_number_id`) et valider un aller-retour réel avec un numéro de test.
6. **Planifier et tester une sauvegarde/restauration** PostgreSQL sur une base jetable.
7. **Désactiver l'auto-déploiement de `dev`** sur Render ou remplacer le blueprint par un déploiement depuis une branche de release.
8. **Documenter/limiter le nombre de workers** tant que le limiteur de login est en mémoire (un seul worker, ou Redis).
9. **Corriger l'aperçu de remboursement** (F1) : soit demander le moyen de paiement avant l'aperçu, soit afficher un message métier à la place du code `payment_method_required`.
10. **Conserver la limite COGS** : aucune interface ne doit afficher un bénéfice net tant que le coût des marchandises n'est pas implémenté.

---

## 10. Plan de consolidation proposé (non exécuté)

1. Geler les écritures sur `dev` et documenter les 98 entrées locales (archive, pas commit).
2. Créer une branche de consolidation depuis `28c7225`.
3. Vérifier `alembic heads` = une seule tête (`0014_normalize_user_role_values`) et `downgrade`/`upgrade` sur base vierge.
4. Ouvrir une PR de consolidation vers `dev` **sans** `admin-ui-lot5` ; faire relire le diff de `0014` explicitement.
5. Si un apport visuel de `00ad86c` est voulu : l'extraire fichier par fichier (`git checkout 00ad86c -- <chemins>`), jamais par fusion de branche, puis relancer les tests frontend. Traiter de la même façon les cinq références historiques du §2.4.
6. Après merge : créer une branche `release/pilote` figée, y brancher le déploiement, exécuter `alembic upgrade head` sur une base de préproduction, puis déployer.
7. Archiver `integration/admin-ui-lot5` comme référence historique (sans la supprimer) et consigner qu'elle est superseded.
8. Ajouter les écarts documentaires D1–D4 dans `docs/` lors d'un LOT documentaire dédié.

---

## 11. Décision finale

### **GO sous conditions**

Le socle est **techniquement cohérent et reproductible** : suite backend complète verte sur PostgreSQL 16 (577/0), frontend (119) et build verts, image Docker construite et démarrée, migrations `0001→0014` montées/descendues/remontées, parcours HTTP et conversationnels principaux fonctionnels sur PostgreSQL réel, isolation entre commerces et refus admin effectifs, et **aucune prétention de bénéfice net** tant que le COGS est absent.

Le pilote avec de vrais commerçants ne doit cependant pas démarrer avant que les dix conditions du §9 soient satisfaites. Les conditions 1 et 5 sont les plus structurantes : une consolidation qui fusionne `admin-ui-lot5` casse PostgreSQL, et un pilote sans WhatsApp Cloud réel ni SMTP réel ne peut pas fonctionner.

**Ce qui ne doit pas être affirmé au pilote** : bénéfice net, marge, rentabilité, coût des marchandises, synchronisation de stock. Ces notions ne sont pas calculables avec l'implémentation actuelle et le code le dit explicitement.

---

## Annexe A — Commandes clés exécutées

```bash
# Suite backend, SQLite
cd backend && PYTHONDONTWRITEBYTECODE=1 BIZ_TEST_DB_PATH=/tmp/lot7-sqlite.db PYTHONPATH=. \
  python -m pytest -o addopts="" -p no:cacheprovider -p no:warnings -q app/tests
# -> 572 passed, 5 skipped

# Suite backend, PostgreSQL 16 jetable
BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://…@127.0.0.1:55433/bizsense_test" \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -m pytest -o addopts="" -p no:cacheprovider -p no:warnings -q app/tests
# -> 577 passed

# Frontend
npm test                       # -> 119 passed
VITE_API_URL=https://api.example.com npm run build

# Conteneurs
docker compose config --quiet
DOCKER_CONFIG=/tmp/<tmp> docker build -t bizsense-backend:lot7-audit backend

# Migrations (base vierge, PG 16)
DATABASE_URL="postgresql+psycopg://…" python -m alembic upgrade head
DATABASE_URL="postgresql+psycopg://…" python -m alembic downgrade 0013_admin_foundation
DATABASE_URL="postgresql+psycopg://…" python -m alembic upgrade head
```

## Annexe B — Traçabilité des résultats antérieurs

| Résultat rapporté | Statut après audit |
| --- | --- |
| 577 tests backend avec PostgreSQL, 0 ignoré | **Reproduit** `[T]` |
| 119 tests frontend | **Reproduit** `[T]` |
| Build frontend réussi | **Reproduit** `[T]` |
| Playwright 25/25 | **Non revérifié** `[R]` |
| Build Docker et démarrage local | **Reproduit** `[T]` |
| Migrations jusqu'à `0014` sur base jetable | **Reproduit** `[T]` |
