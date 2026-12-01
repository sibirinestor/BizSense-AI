# BizSense AI — Rapport final de stabilisation et de préparation au pilote

Date : 2026-11-29 · Branche : `dev` · HEAD : `cbfe8874` (inchangé, aucun commit)

Ce rapport ne rapporte que des vérifications réellement exécutées dans cet
environnement. Ce qui n'a pas pu être testé est explicitement listé comme non
vérifié. Un test ignoré n'est jamais compté comme réussi.

---

## A. Résumé exécutif

**État initial.** Le cœur financier avait déjà été durci (verrouillage PostgreSQL,
ordre canonique, idempotence, unicité des comptes) et couvert par 11 scénarios de
concurrence. En revanche, trois migrations ajoutées en parallèle cassaient la chaîne
Alembic dès qu'on partait d'une base neuve, la fiche commerçant du back-office
plantait en page blanche, et aucun parcours navigateur n'existait.

**Travaux effectués.**

1. Correction de trois migrations non idempotentes (`0023`, `0024`, `0025`) qui
   empêchaient `alembic upgrade head` sur une base neuve ou partielle.
2. Correction d'un plantage React (`canWrite is not defined`) qui vidait toute la
   page de détail d'un commerçant.
3. Mise en place d'une campagne navigateur Playwright (12 parcours réels,
   3 largeurs d'écran) avec pile isolée reproductible.
4. Mesure de performance réelle sur PostgreSQL (lectures, 10 et 25 clients
   simultanés, écritures concurrentes avec contrôle de solde).
5. Exercice de sauvegarde/restauration vérifiée en base isolée.
6. Vérification de la chaîne de migrations complète sur PostgreSQL 16 vierge.

**État final vérifié.** 700 tests backend réussis (1 ignoré assumé, code de sortie 0),
173 tests frontend réussis, build de production réussi, 12/12 parcours navigateur
réussis, 11/11 scénarios PostgreSQL réussis, sauvegarde/restauration identique sur
30 tables. p95 des lectures sous 27 ms ; 25 clients simultanés à p95 285 ms ;
50 écritures concurrentes sans perte ni doublon.

**Principaux risques.** WhatsApp/Meta, fournisseur IA et audio réels non validés ;
multilingue non implémenté dans l'interface ; pas de gestion de stock ni de dettes
fournisseurs ; jeton en `localStorage` ; aucun test de charge au-delà de 25 clients.

---

## B. État des modules

| Module | État | Preuve / limite |
| --- | --- | --- |
| Authentification e-mail + mot de passe | **Opérationnel** | sert de base aux tests API et au parcours navigateur |
| Connexion téléphone + code (OTP) | **Opérationnel (simulé côté envoi)** | tests unitaires ; aucun SMS/WhatsApp réel |
| Inscription / onboarding commerçant | **Opérationnel** | tests dédiés ; parcours non rejoué au navigateur |
| **Opérations manuelles (vente, dépense, apport, retrait)** | **Opérationnel** | E2E : création, solde recalculé exactement |
| Ventes comptant / Mobile Money | **Opérationnel** | E2E vente 1 000 FCFA → solde +1 000 |
| Ventes à crédit | **Opérationnel** | seed réel + crédits affichés |
| Créances clients + remboursements | **Opérationnel** | E2E : remboursement 1 000, reste dû recalculé |
| Comptes financiers (caisse / Mobile Money) | **Opérationnel** | API + écran d'ensemble |
| Annulation par écriture de reversal | **Opérationnel** | 11 scénarios PostgreSQL |
| Correction tracée (avant/après + motif) | **Opérationnel** | tests dédiés + concurrence |
| Déclarations de solde / clôture journalière | **Opérationnel** | écran de clôture + tests |
| Rapports hebdomadaires | **Opérationnel** | API `weekly-summary`, écran Rapports |
| Transferts internes | **Partiel** | pris en charge par l'API et l'assistant ; **absents de l'interface commerçant** |
| Catalogue produits (nom, catégorie, prix) | **Opérationnel** | écran Produits |
| Gestion de stock (quantités, mouvements, alertes) | **Non implémenté** | aucun modèle de mouvement de stock |
| Dettes fournisseurs structurées | **Non implémenté** | seul le type d'opération `supplier_payment` existe |
| Assistant IA (analyses financières) | **Partiel / simulé** | fournisseur `none` par défaut, tests avec doubles |
| WhatsApp Business | **Simulé** | webhook signé + déduplication testés ; aucun compte Meta |
| Multilingue de l'interface | **Non implémenté** | interface en français ; seul un champ `preferred_locale` existe |
| Voix (transcription) | **Simulé / architecture prête** | providers `simulated`, `openai`, `rodium` ; aucun appel réel |
| Back-office Super Admin | **Opérationnel** | E2E : connexion, liste, fiche, journaux d'audit |
| Observabilité | **Partiel** | `/health`, `/health/ready` ; pas de correlation ID |

---

## C. Corrections réalisées

### C.1 Migration `0023_rate_limit_counters` — P1 (base neuve bloquée)

- **Problème.** `alembic upgrade head` échouait : `table rate_limit_counters already exists`.
- **Cause.** La révision `0001` crée toutes les tables depuis `Base.metadata` courant ;
  la table existait donc déjà, et `0023` la recréait sans vérification.
- **Fichier.** `backend/alembic/versions/0023_rate_limit_counters.py`.
- **Solution.** Garde `inspect(bind).has_table(...)` en upgrade, garde équivalent en
  downgrade. Aucune donnée touchée.
- **Tests.** 9 tests de migration précédemment en échec repassent
  (`test_phase15_schema_compatibility`, `test_migration_0013*`, `0024*`,
  `test_phase11_identity_phase1`, `test_phase12*`).

### C.2 Migration `0024_audit_log_immutability` — P1 (base partielle bloquée)

- **Problème.** Sur une base historique sans table `audit_logs`, l'upgrade échouait
  (`no such table: main.audit_logs`) — le test
  `test_opening_balance_migration_preserves_legacy_rows` échouait.
- **Cause.** Création de déclencheurs SQLite/PostgreSQL sans vérifier l'existence de la table.
- **Fichier.** `backend/alembic/versions/0024_audit_log_immutability.py`.
- **Solution.** Retour immédiat si `audit_logs` est absente (upgrade et downgrade).
  La protection reste active dès que la table existe.
- **Tests.** `test_financial_mvp_finalization.py` repasse.

### C.3 Migration `0025_admin_mfa` — P1 (base neuve bloquée)

- **Problème.** `duplicate column name: mfa_enabled` à l'installation neuve.
- **Cause.** Même mécanisme que C.1 : les colonnes existaient déjà via les modèles.
- **Fichier.** `backend/alembic/versions/0025_admin_mfa.py`.
- **Solution.** Ajout colonne par colonne uniquement si absente, aucune action si la
  table `users` n'existe pas, downgrade symétrique.
- **Tests.** Installation neuve et base partielle vérifiées ; la fixture E2E
  (`e2e/prepare-fixture.sh`) échouait avant correctif et réussit maintenant.

### C.4 Page blanche de la fiche commerçant (Super Admin) — P1

- **Problème.** `ReferenceError: canWrite is not defined`, puis
  `phoneResult is not defined` : toute l'application React se démontait
  (`<div id="root"></div>` vide) sur `/espace-pilotage/merchants/<id>`.
- **Cause.** Le contenu a été extrait dans un sous-composant `DetailContent` sans lui
  transmettre les variables et gestionnaires du parent (refactorisation en cours).
- **Fichier.** `src/admin/pages/AdminMerchantDetail.jsx`.
- **Solution.** Passage explicite d'un objet `actionsContext` contenant les valeurs et
  rappels nécessaires ; aucune logique modifiée, aucune protection désactivée.
- **Tests.** Parcours E2E A2 : la fiche s'ouvre, affiche « Fiche commerçant » et le
  commerce « Boutique Démo » ; `npm test` 173/173 ; build de production réussi.

### C.5 Outillage de vérification ajouté

- `e2e/prepare-fixture.sh` : base SQLite jetable, migrations à head, jeu de démo,
  administrateur fictif.
- `e2e/run.sh` : prépare la fixture, démarre API (8011) et Vite (5180), exécute les
  parcours, arrête tout (libère uniquement ces deux ports).
- `e2e/pilot-e2e.mjs` : 12 parcours (commerçant + admin) avec captures d'écran.
- `backend/scripts/bench_api.py` : latences p50/p95/p99, lectures concurrentes,
  écritures concurrentes avec contrôle du delta de solde.

---

## D. Résultats des tests

### D.1 Backend (SQLite + PostgreSQL 16 réel)

```
cd backend
BIZ_TEST_DB_PATH=/dev/shm/biz_final.db \
BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://…@127.0.0.1:5436/bizsense_test' \
python -m pytest -p no:warnings --tb=line -rf
```
**700 réussis, 1 ignoré — 290,79 s — code de sortie 0.**

Le test ignoré est `test_phase14b_onboarding_hardening.py` : il vérifie une course
d'écriture que SQLite ne peut pas reproduire ; la course correspondante est couverte
côté PostgreSQL. Il n'est pas compté comme réussi.

### D.2 PostgreSQL — concurrence financière

`app/tests/test_pg_financial_concurrency.py` : **11/11 réussis** dans la suite
ci-dessus (conteneur `postgres:16-alpine`, schéma créé et supprimé par la campagne).

### D.3 Frontend

```
npm test        → 173 tests, 173 réussis, 0 échec (0,55 s)
npm run build   → ✓ built in 2,43 s
```

Les 3 échecs de navigation Super Admin signalés précédemment ne se reproduisent
plus : ils ont été corrigés par le chantier parallèle entre-temps.

### D.4 Navigateur (Playwright / Chromium)

```
./e2e/run.sh
```
**12/12 parcours réussis**, sur une base isolée et des comptes fictifs :

| # | Parcours | Résultat |
| --- | --- | --- |
| M1 | Connexion e-mail → tableau de bord avec soldes de démo | ok |
| M2 | Navigation Opérations → historique réel | ok |
| M3 | Vente 1 000 FCFA → solde +1 000 exact | ok |
| M4 | Dépense 500 FCFA → solde −500 exact | ok |
| M5 | Aucune réponse 5xx pendant les parcours | ok |
| M8 | Remboursement 1 000 → solde +1 000, reste dû −1 000 | ok |
| M6 | Déconnexion → retour à la landing | ok |
| M7 | Aucun débordement horizontal en 390 / 768 / 1440 px | ok |
| A1 | Connexion Super Admin | ok |
| A2 | Liste des commerçants → fiche détaillée | ok |
| A3 | Journaux d'audit consultables | ok |
| A4 | Déconnexion Super Admin | ok |

### D.5 Migrations

- PostgreSQL 16 vierge : `0001 → 0025` OK, head unique `0025_admin_mfa`.
- `downgrade 0022` puis `upgrade head` : OK (0023, 0024, 0025 réversibles).
- Base partielle historique : upgrade à head OK après correctifs C.1–C.3.

### D.6 Sauvegarde / restauration

```
scripts/backup_database.py  → dump custom 124 617 octets + SHA-256
scripts/verify_backup.py    → sha256 ok, alembic_version 0025_admin_mfa,
                              30 tables comparées, 100 % identiques
```

### D.7 Performance (PostgreSQL local, mesures réelles)

Lectures séquentielles (120–200 requêtes par endpoint, 0 erreur) :

| Endpoint | p50 | p95 | p99 |
| --- | --- | --- | --- |
| GET /api/transactions | 9,2 ms | 10,6 ms | 11,5 ms |
| GET /api/reports/weekly-summary | 19,4 ms | 26,9 ms | 34,6 ms |
| GET /api/receivables | 9,6 ms | 12,6 ms | 14,5 ms |
| GET /api/financial-accounts | 10,6 ms | 12,6 ms | 14,8 ms |

Concurrence et écritures :

| Scénario | Résultat |
| --- | --- |
| 10 clients simultanés sur /api/transactions | p95 103,9 ms, 0 erreur |
| 25 clients simultanés sur /api/transactions | p95 285,0 ms, 0 erreur |
| 20 ventes concurrentes (10 threads) | 20 créées, 64,9 écritures/s, delta solde exact |
| 50 ventes concurrentes (25 threads) | 50 créées, 64,6 écritures/s, delta exact (5 000 FCFA) |

Cible indicative p95 < 500 ms : tenue jusqu'à 25 clients simultanés. Au-delà, non
mesuré (machine locale, un seul worker Uvicorn).

---

## E. Sécurité

| Élément | Constat | Criticité | État |
| --- | --- | --- | --- |
| `business_id` contrôlé côté serveur | tests d'accès croisé entre commerces | — | vérifié |
| Jetons dans `localStorage` | accessible au JavaScript en cas de XSS | P2 | **ouvert** |
| Absence de correlation ID / logs structurés | diagnostic d'incident plus lent | P3 | **ouvert** |
| Migration MFA inapplicable | colonnes MFA du back-office impossibles à créer | P1 | corrigé (C.3) |
| Journal d'audit modifiable | déclencheurs créés par `0024` | P1 | corrigé/vérifié |
| Fiche commerçant en page blanche | fuite d'information nulle mais service inutilisable | P1 | corrigé (C.4) |
| Signature webhook WhatsApp | HMAC `X-Hub-Signature-256`, comparaison à temps constant | — | vérifié par tests |
| Mots de passe | hachage applicatif, jamais journalisés | — | vérifié par lecture |
| Accès Super Admin | permissions vérifiées côté serveur, non déléguées au frontend | — | vérifié par tests |

Les tests d'isolation existants (`test_security_audit_regression.py`) couvrent : accès
non authentifié, lecture/modification d'une ressource d'un autre commerce, produit
d'un autre commerce, tentative de forcer `business_id` par la requête, appel d'une API
admin par un commerçant, OTP expiré/consommé, limitation de débit, injection HTML,
404 sans fuite, absence de secret dans les réponses.

**Non testé** : tests d'intrusion externes, analyse de dépendances, CSP navigateur.

---

## F. Intégrations

| Intégration | Nature réelle | Vérifié ici | À faire |
| --- | --- | --- | --- |
| WhatsApp Cloud API | code + signature + déduplication présents | tests avec transports simulés | compte Meta, webhook public, aller-retour réel |
| Envoi WhatsApp | provider `simulated` par défaut | tests | identifiants Meta |
| Assistant IA | provider `none` par défaut ; sortie contrainte | tests unitaires, données de démo | clé réelle + vérification de véracité |
| Transcription audio | providers `simulated`/`openai`/`rodium` | tests | clé réelle, voix Mina/Éwé |
| E-mail | provider `console` en développement | `/health/ready` l'expose | fournisseur réel |
| Sauvegarde chiffrée | dumps `.gpg` présents pour la production | non manipulés | rotation et restauration réelles |

Aucun message WhatsApp réel, aucun appel IA facturé, aucun paiement n'a été émis.

---

## G. Préproduction

Checklist complète : `docs/PREPRODUCTION_CHECKLIST.md`. Synthèse :

**Validé ici.** Migrations sur PostgreSQL 16, contraintes d'intégrité, isolation
multi-tenant, sauvegarde + restauration vérifiée, `/health` et `/health/ready`,
suite backend, suite frontend, build, parcours navigateur, mesures de performance.

**Reste à faire.** URL et secrets de préproduction, déploiement réel, rollback
applicatif, correlation ID, alerting, runbook d'incident, WhatsApp et IA réels,
cookies `httpOnly`, revue de rétention des données.

---

## H. Pilote

Protocole complet : `docs/PILOTE_COMMERCIAL_PROTOCOLE.md`. Conditions minimales :

1. 3 à 5 commerçants volontaires, consentement écrit.
2. Périmètre annoncé honnêtement (pas de stock, pas de dettes fournisseurs,
   interface en français uniquement).
3. Support humain joignable pendant toute la durée.
4. Indicateurs mesurés depuis la base, jamais estimés.
5. Point d'arrêt clair en cas d'écart financier inexpliqué.

---

## I. Risques résiduels

1. **WhatsApp non validé en réel** : le webhook est testé, pas le compte Meta.
2. **IA non validée en réel** : les garde-fous sont testés, la qualité des réponses
   d'un vrai modèle ne l'est pas.
3. **Multilingue absent** : aucune traduction Mina/Éwé exploitable ; ne pas l'annoncer.
4. **Pas de gestion de stock ni de dettes fournisseurs** : à exclure du discours commercial.
5. **Transferts sans interface commerçant** : disponibles par API/assistant seulement.
6. **Charge non testée au-delà de 25 clients** ; un seul worker Uvicorn en local.
7. **Jeton en `localStorage`** : risque XSS non nul.
8. **Observabilité partielle** : pas de correlation ID ni d'alerting.
9. **Un test ignoré** (course SQLite) : couvert côté PostgreSQL, jamais compté comme réussi.
10. **Aucun commit** : toutes les modifications sont dans l'arbre de travail et doivent
    être relues avant intégration.

---

## J. Git et environnement

- **Branche** : `dev` — **HEAD avant et après** : `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852`
  (aucun commit, aucun push, aucun reset, aucun clean).
- **État Git** : 153 entrées (`git status --short`), dont 69 non suivies au début de
  la mission et des modifications de plusieurs chantiers parallèles. Aucun fichier
  supprimé ni réinitialisé.
- **Fichiers ajoutés par cette mission** :
  - `e2e/prepare-fixture.sh`, `e2e/run.sh`, `e2e/pilot-e2e.mjs`, `e2e/artifacts/`
    (captures d'écran des parcours).
  - `backend/scripts/bench_api.py`.
  - `docs/PREPRODUCTION_CHECKLIST.md`, `docs/PILOTE_COMMERCIAL_PROTOCOLE.md`,
    ce rapport.
- **Fichiers modifiés par cette mission** :
  - `backend/alembic/versions/0023_rate_limit_counters.py` (garde d'existence)
  - `backend/alembic/versions/0024_audit_log_immutability.py` (garde d'existence)
  - `backend/alembic/versions/0025_admin_mfa.py` (ajout conditionnel de colonnes)
  - `src/admin/pages/AdminMerchantDetail.jsx` (contexte transmis à `DetailContent`)
  - `package.json`, `package-lock.json` (dépendance de développement `playwright@1.65.1`)
- **Migrations ajoutées** : aucune. `0023`, `0024` et `0025` existaient déjà
  (chantiers parallèles) et ont seulement été rendues non destructives.
- **Services démarrés localement** :
  - `bizsense-pgtest` (Docker, `postgres:16-alpine`, `127.0.0.1:5436`) — **jetable**.
  - Uvicorn `127.0.0.1:8011` (base SQLite `/dev/shm/e2e_biz.db`), E2E.
  - Uvicorn `127.0.0.1:8012` (base PostgreSQL `bizsense_bench`), mesures.
  - Vite `127.0.0.1:5180`, E2E.
  - Les serveurs déjà présents sur `127.0.0.1:8000` et `127.0.0.1:5173`
    (autres sessions) n'ont pas été arrêtés ni reconfigurés.
- **Bases créées** : `bizsense_bench`, `bizsense_restore`, `bizsense_migrate2`
  (PostgreSQL jetable) et `/dev/shm/*.db` (SQLite jetable). Aucune base réelle touchée.
- **Secrets** : aucun `.env` lu ni affiché, aucune clé, aucun mot de passe de
  production divulgué. Les comptes utilisés sont fictifs (`demo@bizsense.example`,
  `pilot-admin@bizsense.example`).
- **Fichiers de sauvegarde existants** dans `backups/` : non lus, non modifiés,
  non supprimés.
