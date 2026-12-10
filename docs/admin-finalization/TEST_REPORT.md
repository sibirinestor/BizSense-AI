# BizSense AI — Rapport de tests (Admin & Super Admin)

Date : 2026-12-10 (mise à jour preuve PostgreSQL jetable ci-dessous)
Branche : `fix/backup-script-versioning` (HEAD `43f535e`)
Bases de test : SQLite jetables sous `/tmp` (`BIZ_TEST_DB_PATH`), supprimées
après chaque run ; et — campagne séparée documentée dans `INITIAL_AUDIT.md`
« Validation PostgreSQL jetable » — une instance PostgreSQL jetable locale
(`/tmp/biz_pg_val`, port 54329, base `bizsense_val`), arrêtée et supprimée
après validation. `backend/data/bizsense.db` jamais pointée. Aucune
migration appliquée sur base persistante ou distante.
Commandes backend depuis `backend/` : SQLite via
`BIZ_TEST_DB_PATH=/tmp/<db>.db .venv/bin/python -m pytest <fichiers> -q` ;
PostgreSQL via `BIZ_TEST_USE_POSTGRES=1 BIZSENSE_TEST_POSTGRES_URL=<jetable>
.venv/bin/python -m pytest <fichiers> -v` (mode prévu par `conftest.py`).
> Distinction obligatoire : un résultat SQLite ne prouve pas le comportement
> PostgreSQL de `pg_advisory_xact_lock`. Les deux moteurs sont listés
> séparément ci-dessous ; aucun résultat PostgreSQL n’est extrapolé aux lots
> qui n’ont pas été rejoués sur PostgreSQL.

## Runs frais de ce tour (exit codes réels)

| Run | Fichiers | Résultat |
|---|---|---|
| Reprise finale — Lot A + rôles/settings (SQLite) | `test_admin_lot_a_security.py`, `test_admin_roles_settings.py` (`/tmp/biz_fin_a.db`) | 14 pass, EXIT:0 |
| Reprise finale — Lot E annonces + F annonces/exports (SQLite) | `test_admin_lot_e_announcements.py`, `test_admin_lotf_support_announcements_exports.py` (`/tmp/biz_fin_e.db`) | 6 pass, EXIT:0 |
| Reprise finale — Lot I seul (SQLite) | `test_admin_lot_i_notif_prices.py` (`/tmp/biz_fin_i.db`) | 2 pass, EXIT:0 |
| Reprise finale — Frontend | `npm test` / `npm run build` / `git diff --check` | 277/277 EXIT:0 / EXIT:0 / EXIT:0 |
| Lot A + rôles/settings (SQLite, run antérieur) | `test_admin_lot_a_security.py`, `test_admin_roles_settings.py` | 14 pass, EXIT:0 |
| Lot B + C + D (SQLite) | `test_business_team.py`, `test_admin_lotc_organisations.py`, `test_admin_lotd_subscriptions.py` | 20 pass, EXIT:0 |
| Lot E (ancien) + F + support (SQLite) | `test_admin_lote_ai_whatsapp.py`, `test_admin_lotf_support_announcements_exports.py`, `test_admin_lotf_comment_audit.py`, `test_admin_support.py` | 12 pass, EXIT:0 |
| Super Admin + hardening + redaction + annonces E + Lot I (SQLite) | `test_admin_superadmin.py`, `test_admin_superadmin_hardening.py`, `test_admin_b3_audit_redaction.py`, `test_admin_lot_e_announcements.py`, `test_admin_lot_i_notif_prices.py` | 40 pass, EXIT:0 |
| Lot I seul (SQLite, run antérieur) | `test_admin_lot_i_notif_prices.py` | 2 pass, EXIT:0 |
| Frontend | `npm test` | 277/277 pass, EXIT:0 |
| Frontend build | `npm run build` | EXIT:0 |
| Hygiène diff | `git diff --check` | EXIT:0 |

## Runs PostgreSQL jetable (campagne distincte, moteur PostgreSQL réel)

Instance locale jetable détruite après campagne (détail intégral dans
`INITIAL_AUDIT.md`, section « Validation PostgreSQL jetable ») :
PostgreSQL 18.7, `initdb` sous `/tmp/biz_pg_val/data`, `127.0.0.1:54329`,
base `bizsense_val` vide avant migration (0 table). Aucune base distante.

| Opération (PostgreSQL) | Cible | Résultat |
|---|---|---|
| Migrations 0001→0040 (upgrade head) | base jetable migrée | EXIT:0 |
| Downgrade 0040→0039 puis re-upgrade head | base jetable migrée | EXIT:0 (tables présentes/absentes vérifiées) |
| Concurrence A1 au niveau **service** (2 threads + barrière, 2 `Session` indépendantes, script temporaire hors dépôt supprimé) | `lock_super_admin_guard` + comptage | 1 ALLOWED, 1 REFUSED_409_LAST, 1 Super Admin actif restant — `CONCURRENCY_VERDICT: PASS`, EXIT:0 |
| Rollback / erreurs / permissions (script temporaire hors dépôt supprimé) | transactions PG | rollback restaure `is_active=True` ; violation unique e-mail → `IntegrityError` + rollback (4→4) ; SUPER_ADMIN a `admin:role:manage`+`admin:settings:write`, ADMIN ni l’un ni l’autre — PASS |
| pytest lots A/E/I sur PostgreSQL (`BIZ_TEST_USE_POSTGRES=1`) | `test_admin_lot_a_security.py`, `test_admin_roles_settings.py`, `test_admin_lot_e_announcements.py`, `test_admin_lot_i_notif_prices.py` | **19 passed, EXIT:0** (94,71 s) |

> Aucune ligne ci-dessus n’affirme un passage PostgreSQL pour les lots
> B, C, D ou F : seul le périmètre A/E/I (19 tests) a été rejoué sur
> PostgreSQL. Voir « Limites » pour la proposition de campagne séparée.

## Couverture prouvée par ces runs

- **Lot A1 (SQLite)** : verrou dernier Super Admin (`WITH FOR UPDATE`),
  deux sessions séquentielles + rollback, dernier Super Admin seul protégé.
  Le test pytest `test_last_super_admin_serialized_lock_and_rollback`
  appelle directement le service (`lock_super_admin_guard` + comptage) sur
  deux sessions séquentielles — pas de threads/barrière, pas d’endpoint HTTP.
- **Lot A1 (PostgreSQL, niveau service)** : contention réelle prouvée par
  script temporaire hors dépôt (détruit) — 2 threads barrière, 2 sessions,
  verrou tenu 1,2 s, second refusé 409, 1 actif restant. C’est le service
  `lock_super_admin_guard` qui est exercé, pas un test concurrent HTTP
  end-to-end versionné (voir limites).
- **Lot A2** : audits `create_admin` et bootstrap sans e-mail en clair ;
  sanitiseur masquant les e-mails imbriqués à la lecture.
- **§10** : ticket support — commerce inexistant refusé, assigné marchand
  ou inactif refusé.
- **§11** : `reason` transmis, nettoyé et journalisé pour create/update
  rôle **et** override de permission
  (`test_permission_override_reason_is_audited`).
- **Lot B** : équipe commerce — invitations (usage unique, hachage,
  expiration), VIEWER lecture seule, isolation inter-commerce, dernier
  owner protégé, suspension/révocation révoquant les sessions.
- **Lot C** : détail commerce Super Admin lecture seule, révocation de
  sessions marchand auditée et motivée, refus SUPPORT sans
  `admin:user:write`.
- **Lot D** : lifecycle abonnements dérivé (aucune écriture par lecture),
  close/renew motivés et audités, prix snapshoté non rétroactif,
  billing « non configuré » honnête.
- **Lot E (ancien)** : alertes budgets, `unlimited_global_quota` aligné,
  libellés WhatsApp honnêtes (total vs erreurs 24 h).
- **Lot E (mission maître)** : PATCH annonces SQL partiel, whitelist
  kind/status, `published_at` selon statut, audit sans corps, garde
  `admin:content:write`.
- **Lot F** : support OR additif (`admin:support:manage` ou
  `admin:user:write`), audit commentaire sans corps, étiquettes annonces
  `sql`/`legacy_json`, export aligné `ADMIN_REPORT_READ`.
- **Lot I** : PUT préférences notifications refusé 403 pour un VIEWER
  d’adhésion, autorisé au fondateur ; prix IA publiés de façon auditée,
  liste vide honnête sans grille, écriture SUPER_ADMIN seule.
- **Super Admin / hardening** : RBAC, MFA, non-délégables, refus marchand,
  pas de secret exposé.

## Limites et preuves manquantes

- **Preuve A1 — trois niveaux distincts, à ne pas confondre :**
  1. *Service, SQLite* : test pytest versionné (2 sessions séquentielles,
     rollback). Prouve l’appel du vrai mécanisme, pas la contention.
  2. *Service, PostgreSQL* : concurrence réelle (barrière + 2 sessions)
     prouvée par script temporaire **supprimé** — preuve réelle mais non
     reproductible depuis le dépôt ; le script appelait
     `lock_super_admin_guard`/comptage, pas la route HTTP.
  3. *HTTP séquentiel* : `test_only_one_active_super_admin_can_leave`
     exerce la vraie route `PATCH /api/admin/roles/admins/{id}` (qui appelle
     le garde avant comptage) mais de façon séquentielle.
  **Absent** : aucun test concurrent HTTP end-to-end versionné
  (2 requêtes simultanées sur la route avec barrière). Le câblage réel est
  vérifié en lecture : `admin_roles.update_admin` appelle le garde avant
  chaque comptage (rétrogradation + désactivation).
- **PostgreSQL non rejoué pour B/C/D/F** : les fichiers de tests B
  (`test_business_team.py`), C (`test_admin_lotc_organisations.py`), D
  (`test_admin_lotd_subscriptions.py`), E ancien
  (`test_admin_lote_ai_whatsapp.py`) et F
  (`test_admin_lotf_comment_audit.py`,
  `test_admin_lotf_support_announcements_exports.py`) ont des preuves
  **SQLite uniquement** (dans leurs docstrings et les runs ci-dessus).
  Seuls A/E/I ont été rejoués sur PostgreSQL (19 tests). Aucun résultat PG
  n’est revendiqué pour B/C/D/F.
  **Proposition (non lancée, autorisation séparée requise)** : campagne
  PostgreSQL jetable isolée rejouant, sur la même procédure que la campagne
  A/E/I (instance locale jetable, base vide migrée 0001→0040, destruction
  après preuve) : `test_business_team.py`, `test_admin_lotc_organisations.py`,
  `test_admin_lotd_subscriptions.py`, `test_admin_lote_ai_whatsapp.py`,
  `test_admin_lotf_comment_audit.py`,
  `test_admin_lotf_support_announcements_exports.py` (+ `test_admin_support.py`
  si inclus au périmètre). Ne pas lancer sans autorisation distincte.
- Migrations sur la base jetable : upgrade 0001→0040, downgrade
  0040→0039 et re-upgrade prouvés (voir section PG ci-dessus et
  `INITIAL_AUDIT.md`). Aucune migration sur base persistante/distante.
  Le schéma pytest repose sur `create_all` (+ tampon `alembic_version` dans
  `conftest.py`) ; la preuve de migration ci-dessus est distincte.
- Suite backend complète monobloc : non revendiquée. Seules les tranches
  à résumé propre ci-dessus font foi.
- Aucun test navigateur/E2E lancé : vérification frontend = `npm test`
  (277/277) + `npm run build` EXIT:0 uniquement.
- Fichiers exploratoires non suivis exclus : `craft.json`,
  `public/media/Image collée*.png`, `src/pages/landing/`, tests
  exploratoires non suivis.

## Conclusion

Périmètre admin vert sur les tranches ci-dessus : SQLite (tranches
reprise finale 14+6+2 et runs antérieurs B–F/superadmin) **et** PostgreSQL
jetable pour A/E/I uniquement (19 tests + migrations 0001→0040 +
concurrence service PASS). Frontend 277/277 + build OK. Aucun échec
observé sur ces runs. B/C/D/F restent prouvés sur SQLite seulement
(campagne PG proposée, non lancée). Verdict porté par `FINAL_REPORT.md` :
prêt pour autorisation de commit du paquet Option R (voir liste exacte
là-bas) ; pas de production, Lot G données toujours pendant.
