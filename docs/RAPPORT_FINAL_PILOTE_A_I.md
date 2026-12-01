# BizSense AI — Rapport final de préparation au pilote (sections A à I)

**Date :** 2026-11-29
**Portée :** cœur financier, concurrence, tests, sécurité, intégrations, préparation pilote.
**Hors périmètre :** Super Admin (chantier parallèle distinct).

> Aucun commit, push, déploiement, migration appliquée sur une base réelle ni accès à
> Neon/Render/Meta n'a eu lieu pendant cette session. Toutes les vérifications ont été
> faites sur des bases jetables locales. Aucun fichier de travail existant n'a été supprimé
> ni réinitialisé.

---

## A. Résumé exécutif

Le cœur financier a été renforcé là où il restait vulnérable : les opérations concurrentes.
Six corrections structurelles ont été livrées (verrouillage de lignes, ordre canonique,
garde-fous d'annulation/correction, rejeu idempotent sous course, unicité des comptes,
sérialisation de la double confirmation WhatsApp), accompagnées d'une migration non
destructive et de deux nouvelles campagnes de tests.

**Preuves d'exécution de cette session :**

| Vérification | Résultat |
| --- | --- |
| Suite backend complète (SQLite + PostgreSQL 16 réel) | **694 réussis, 1 ignoré, code de sortie 0** (246 s) |
| Scénarios de concurrence PostgreSQL 16 | **11/11 réussis**, sessions indépendantes + `ThreadPoolExecutor` + `Barrier` |
| Nouveaux tests déterministes d'intégrité | **4/4 réussis** |
| Migrations Alembic sur PostgreSQL 16 | `0001 → 0022` OK, `0021` downgrade puis upgrade OK |
| Tests frontend (`node --test`) | 170 réussis, 3 échecs (navigation Super Admin — hors périmètre) |
| Build Vite | réussi (2,07 s) |

Le seul test ignoré est explicite et volontaire : `test_phase14b_onboarding_hardening.py`
vérifie une course qui n'a de sens que sur PostgreSQL ; elle est couverte par la campagne
PostgreSQL et le restera en CI.

---

## B. Périmètre et méthode

- **Lecture d'abord** : cartographie du dépôt (`docs/MVP_CODE_MAP.md`, routes, services,
  modèles, migrations) avant toute modification.
- **Modifications minimales** : chaque correction est localisée au service concerné, sans
  refonte ni renommage.
- **Deux niveaux de preuve** :
  - SQLite pour le comportement fonctionnel (rapide, déterministe) ;
  - PostgreSQL 16 réel, en conteneur isolé `127.0.0.1:5436`, schéma créé et supprimé par la
    campagne, pour les garanties de verrouillage.
- **Aucune donnée réelle** : les seules bases touchées sont `bizsense_test` et
  `bizsense_migrate`, créées pour l'occasion.
- **Aucun test présenté comme réussi sans exécution observée** : les résultats ci-dessous
  proviennent des sorties de `pytest` et de `node --test` de cette session.

---

## C. Corrections du cœur financier

### C.1 Verrouillage de lignes explicite

Nouveau module `backend/app/services/db_locking.py` :

- `supports_row_locks()` : `SELECT … FOR UPDATE` uniquement sur PostgreSQL ;
- `lock_instance()` : `refresh(with_for_update=True)` sur PostgreSQL, simple rafraîchissement
  sur SQLite (sans prétendre reproduire la concurrence) ;
- `lock_accounts()` : verrouille plusieurs comptes dans un **ordre canonique**
  `cash → mobile_money`, aligné sur `confirmation_service._account_deltas`.

Cet ordre unique supprime les interblocages entre annulation, correction, remboursement et
confirmation WhatsApp.

### C.2 Annulation et correction (`transaction_service.py`)

- Verrou de la transaction concernée **avant** tout contrôle, puis verrou des comptes.
- Une annulation concurrente ne crée plus deux écritures de reversal : la seconde retrouve
  l'écriture existante et la renvoie (200), au lieu d'échouer ou de doubler le solde.
- Une transaction déjà annulée ne peut plus être corrigée.
- Une écriture de reversal ne peut jamais être corrigée (elle est la trace de l'annulation).
- La correction relit le solde après verrou et conserve l'audit avant/après avec motif.

### C.3 Idempotence sous course (`transaction_service.py`)

- Relecture de la transaction gagnante sur `IntegrityError` après `rollback()`.
- Rejeu renvoyé en 200 si le payload correspond ; conflit 409 sinon.
- Aucun doublon de solde possible même si deux requêtes arrivent au même instant.

### C.4 Remboursements (`receivable_service.py`)

- Verrou du compte financier **puis** de la créance, dans l'ordre déjà utilisé par
  `_apply_operation_to_accounts`.
- Re-contrôle du montant restant après verrou : deux remboursements simultanés ne peuvent
  pas dépasser le reste dû.
- Rejeu idempotent sur collision de clé.

### C.5 Double confirmation WhatsApp (`confirmation_service.py`)

- Verrou de la ligne `pending_confirmations` dans `confirm_pending` / `cancel_pending`.
- La seconde confirmation renvoie « déjà confirmée » sans écrire de seconde opération.
- Création de compte robuste aux courses (`begin_nested` + relecture).

### C.6 Unicité des comptes financiers

- Contrainte `uq_financial_account_business_type` sur `(business_id, account_type)`.
- Migration `0021_financial_account_uniqueness` **conditionnelle et non destructive** : si
  des doublons historiques existent, la contrainte n'est pas créée et un avertissement est
  journalisé ; le contrôle applicatif continue de refuser les doublons.
- `financial_account_service.create_account` renvoie désormais 409 en cas de course.

---

## D. Concurrence PostgreSQL 16

Fichier `backend/app/tests/test_pg_financial_concurrency.py`. Il s'exécute uniquement si
`BIZSENSE_TEST_POSTGRES_URL` est défini ; il crée son propre schéma, le supprime à la fin et
utilise des sessions SQL indépendantes synchronisées par `Barrier` dans un
`ThreadPoolExecutor`.

| # | Scénario | Garantie vérifiée |
| --- | --- | --- |
| 1 | Deux corrections simultanées | Solde final = solde initial − dernier montant, aucune écriture perdue |
| 2 | Deux annulations de la même opération | Une seule écriture de reversal, même identifiant renvoyé aux deux appels |
| 3 | Deux annulations sur le même compte | Les deux reversals s'appliquent, solde exact, pas d'interblocage |
| 4 | Correction et annulation simultanées | Refus contrôlé (409) ou reversal cohérent, jamais de solde partiel |
| 5 | Deux transferts opposés cash ↔ mobile money | Soldes exacts dans les deux comptes, ledger cohérent |
| 6 | Même clé d'idempotence en parallèle | Une seule transaction, une seule écriture de solde, rejeu signalé |
| 7 | Panne au milieu de l'opération | Rollback complet : ni reversal, ni mouvement de solde |
| 8 | Accès à un compte d'un autre commerce | Refus 409, aucun mouvement |
| 9 | Deux remboursements simultanés | Un seul accepté, créance soldée à 0, un seul encaissement |
| 10 | Création simultanée du même compte | Un seul compte créé, même identifiant renvoyé |
| 11 | Double confirmation d'une opération WhatsApp | Une seule opération écrite, statut confirmé |

Chaque scénario se termine par `audit_business_balances(...).consistent is True`.

---

## E. Preuves d'exécution

```bash
# Suite complète (SQLite + PostgreSQL 16 réel)
BIZ_TEST_DB_PATH=/dev/shm/biz_full.db \
BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://…@127.0.0.1:5436/bizsense_test' \
python -m pytest -p no:warnings --tb=line -rs
# → 694 passed, 1 skipped in 246.71s — EXIT=0

# Migrations sur PostgreSQL 16 isolé
python -m alembic upgrade head      # 0001 → 0022 : OK
python -m alembic downgrade 0020    # OK
python -m alembic upgrade head      # OK, contrainte uq_financial_account_business_type présente

# Frontend
npm test        # 173 tests : 170 ok, 3 échecs (navigation Super Admin)
npm run build   # ✓ built in 2.07s
```

Le test ignoré est `test_phase14b_onboarding_hardening.py::…` (course d'écriture impossible à
reproduire sur SQLite). Il n'est pas compté comme réussi.

---

## F. Sécurité et cloisonnement

- **`business_id`** : les accès aux comptes, transactions et créances passent par des
  contrôles d'appartenance ; le scénario 8 ci-dessus prouve le refus côté service.
- **Audit** : annulations et corrections écrivent une entrée d'audit avec motif et
  avant/après dans la même transaction SQL que le mouvement de solde.
- **Secrets** : aucun `.env` lu ni affiché ; aucun secret ajouté au dépôt.
- **Base** : aucune connexion à Neon/Render ; conteneur PostgreSQL jetable uniquement.
- **Réserve connue (P2)** : le jeton JWT reste stocké en `localStorage` côté frontend ;
  un cookie `httpOnly` est recommandé avant exposition publique large.

---

## G. Assistant IA, WhatsApp, multilingue et vocal

État constaté dans le code et les tests, sans surestimation :

- **Calculs** : `financial_rules.py` reste la source unique ; le provider IA ne produit
  jamais de montant. Un provider absent renvoie un 503 explicite (`provider_disabled`), pas
  de chiffre inventé.
- **WhatsApp** : webhook avec vérification HMAC `X-Hub-Signature-256`, filtre
  `phone_number_id`, déduplication atomique et rejeu après redémarrage — testés avec
  transports simulés.
- **Vocal** : transcription derrière une abstraction (`none | simulated | openai | rodium`)
  avec plafonds de format/taille/durée ; validée sur un vocal de synthèse, pas sur des voix
  réelles.
- **Non validé en réel** : compte Meta, numéro WhatsApp Business, clés IA de production et
  voix humaines (français, Mina, Éwé) ne sont pas disponibles dans cet environnement. Ces
  points restent à éprouver avant pilote, et sont documentés comme tels dans
  `docs/INTEGRATIONS_STATUS.md`.

---

## H. Limites et risques restants

1. **Super Admin** : 3 tests de navigation échouent dans `src/admin/__tests__/`, chantier
   parallèle hors périmètre. Non corrigés ici pour ne pas interférer.
2. **Pas de test navigateur de bout en bout** dans cette session : le frontend est vérifié
   par ses tests unitaires et son build, pas par un parcours réel.
3. **Pas de mesure de charge** : la concurrence est vérifiée fonctionnellement (deux
   sessions), pas en régime de charge (centaines d'écritures simultanées).
4. **Intégrations externes** : WhatsApp/Meta, IA de production et voix réelles non testés.
5. **Unicité des comptes** : sur une base historique contenant déjà des doublons, la
   contrainte n'est pas posée automatiquement (par sécurité) ; un nettoyage manuel décidé
   avec l'exploitant est nécessaire avant de l'activer.
6. **Rien n'est commité** : les modifications sont dans l'arbre de travail, à relire avant
   intégration.

---

## I. Conclusion et prochaines étapes vers le pilote

Le cœur financier peut désormais être qualifié de **sûr sous concurrence** : les scénarios
les plus dangereux (double annulation, double remboursement, double confirmation, rejeu
d'idempotence, panne en cours d'écriture) sont couverts et passent sur PostgreSQL 16 réel.

Ordre recommandé avant pilote :

1. Relire et commiter les correctifs du cœur financier avec les nouveaux tests.
2. Exécuter la même campagne PostgreSQL dans la CI (variable `BIZSENSE_TEST_POSTGRES_URL`).
3. Brancher un compte Meta de test et rejouer un parcours WhatsApp réel (texte, vocal,
   confirmation « 1 »).
4. Faire un parcours navigateur complet en mode Live : inscription → opération → solde →
   correction → rapport.
5. Traiter les 3 tests Super Admin avec l'équipe du chantier admin.
6. Décider du nettoyage des éventuels doublons de comptes avant d'activer l'unicité en
   production.
