# Rapport de validation finale du MVP — BizSense AI

**Date :** 29 novembre 2026
**Périmètre :** « Comprendre mon argent en une semaine » (MVP recentré)
**Environnement :** pile locale isolée (SQLite jetable, API FastAPI, Vite, Chromium/Playwright, PostgreSQL 16 jetable pour l'audit des tests ignorés)
**État du dépôt :** branche `dev`, aucun commit, aucun push, aucun déploiement. Les modifications locales préexistantes et le lot 0026 ont été préservés.

Aucun accès à Neon, Render ou à la production n'a été effectué. Aucun secret n'est reproduit dans ce rapport.

---

## 1. Synthèse

| Campagne | Résultat |
|---|---|
| Contrat `WeeklyAccount` | Corrigé, cohérent ; 3 assertions de non-régression ajoutées |
| Suite backend complète | **693 réussis, 17 ignorés**, exit 0 (265,15 s) |
| Audit des 17 tests ignorés | **16 exécutés et réussis sur PostgreSQL 16** ; 1 bloqué par le harnais SQLite |
| Tests frontend | **173/173** |
| Build frontend | **Réussi** (1,75 s) |
| Campagne E2E navigateur | **20/20 parcours réussis** |
| Assistant IA (API, fournisseur simulé) | **56 tests réussis** |
| Statuts COMPLET / PARTIEL / INSUFFISANT | Vérifiés en E2E et en tests backend |
| Responsive 390 / 768 / 1440 px | Aucun débordement horizontal sur 6 écrans |

**Décision proposée : prêt pour un pilote sous conditions** (voir section 10).

---

## 2. Contrat `WeeklyAccount`

### 2.1 Champs canoniques retenus

| Champ | Rôle | Statut |
|---|---|---|
| `expected_balance` | Argent attendu calculé par le backend (solde théorique du compte) | **Canonique** |
| `gap` | Écart = solde réel déclaré − argent attendu ; `null` si aucun solde déclaré | **Canonique** |
| `theoretical_balance` | Alias historique de `expected_balance` | Compatibilité |
| `difference` | Alias historique de `gap` | Compatibilité |

Avant correction, `expected_balance` valait `0` et `gap` restait `null` alors que `theoretical_balance` et `difference` portaient les vraies valeurs : deux lectures contradictoires du même bilan selon l'écran.

### 2.2 Correction appliquée

Dans `backend/app/services/weekly_summary_service.py` :

- docstring explicite du contrat dans `WeeklyAccount` ;
- construction du bilan : `theoretical_balance=expected_balance`, `expected_balance=expected_balance`, `difference=gap`, `gap=gap` ;
- aucune valeur recalculée deux fois : `expected_balance` vient de `compute_expected_balances` et `gap` de `declared_balance - expected_balance`.

Les usages existants restent valides : `Reports.jsx` et `Reconciliation.jsx` utilisent la paire canonique, `Insights.jsx` la paire historique ; les deux paires sont désormais toujours égales.

### 2.3 Tests de non-régression

Ajoutés dans `backend/app/tests/test_mvp_perimeter_realignment.py` :

1. sur une semaine complète : `expected_balance == theoretical_balance`, `gap == difference`, `gap == declared_balance - expected_balance` pour chaque compte et chaque ligne de `account_gaps` ;
2. nouveau test sans déclaration : `expected_balance == theoretical_balance == 9 000`, `gap is None`, `difference is None`, `gap_total is None`, statut différent de `COMPLET`.

Résultat ciblé : **12 réussis** (`test_mvp_perimeter_realignment.py` + `test_financial_completeness_weekly.py`, 5,25 s).

---

## 3. Audit des 17 tests ignorés

### 3.1 Raison exacte

Les 17 tests sont ignorés par `pytest.mark.skipif` lorsque `BIZSENSE_TEST_POSTGRES_URL` n'est pas défini. Aucun n'échoue : ils ne sont simplement pas exécutés en l'absence de PostgreSQL.

| Fichier | Lignes | Nombre | Dépendance absente | Pertinence MVP |
|---|---|---|---|---|
| `test_pg_financial_concurrency.py` | 248, 275, 303, 328, 375, 405, 431, 468, 515, 563, 598 | 11 | PostgreSQL 16 réel (`SELECT … FOR UPDATE`, transactions concurrentes) | **Critique** : concurrence des remboursements, corrections et soldes |
| `test_migration_0013_admin_foundation.py` | 224 | 1 | PostgreSQL | Moyenne : fondation admin du pilote |
| `test_migration_0014_user_role_values.py` | 102 | 1 | PostgreSQL | Moyenne : normalisation des rôles |
| `test_phase11_identity_phase1.py` | 331 | 1 | PostgreSQL | Moyenne : identité/sécurité |
| `test_phase12b_security_hardening.py` | 225 | 1 | PostgreSQL | Moyenne : durcissement sécurité |
| `test_phase12_phone_verification.py` | 399 | 1 | PostgreSQL | Moyenne : vérification téléphonique |
| `test_phase14b_onboarding_hardening.py` | 398 | 1 | PostgreSQL + moteur de test PostgreSQL | Moyenne : course d'inscription WhatsApp |

### 3.2 Exécution réelle

Une instance **PostgreSQL 16 jetable** (`postgres:16-alpine`, base locale isolée, supprimée après usage) a été démarrée. Commande utilisée :

```bash
BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://…@127.0.0.1:55432/…" \
  python -m pytest <les 9 fichiers> -rs
```

Résultat : **132 réussis, 1 ignoré** (402,58 s).

- 16 des 17 tests initialement ignorés ont réellement été exécutés et réussis, y compris les 11 tests de concurrence financière.
- Le 17e (`test_phase14b_onboarding_hardening.py:398`) reste ignoré car son garde `_is_sqlite()` lit le moteur global, et `app/tests/conftest.py` force `DATABASE_URL` en SQLite pour toute la suite. Il ne s'agit pas d'un échec produit.

### 3.3 Moyen d'exécuter le dernier test

Faire honorer par `conftest.py` une variable dédiée (par exemple `BIZ_TEST_DATABASE_URL`) pour ouvrir une session PostgreSQL, puis lancer ce module dans un job CI PostgreSQL. Cette modification du harnais n'a pas été appliquée : elle toucherait les 693 tests actuels et n'est pas nécessaire au pilote local. Elle est recommandée avant industrialisation.

**Aucun test ignoré n'a été transformé artificiellement en test réussi.**

---

## 4. Campagne E2E navigateur

### 4.1 Pile utilisée

`./e2e/run.sh` : base SQLite jetable (`/dev/shm/e2e_biz.db`), migrations Alembic jusqu'à `0026`, jeu de démonstration, API `127.0.0.1:8011`, Vite `127.0.0.1:5180`, Chromium Playwright. Aucune donnée réelle.

La fixture E2E a été complétée avec un compte **Mobile Money (20 000 FCFA)** en plus de la caisse (50 000 FCFA), car le script de démonstration ne créait que la caisse. Il s'agit d'un correctif de harnais, pas d'un changement produit.

### 4.2 Parcours exécutés — 20/20

| Parcours | Vérification |
|---|---|
| M1 | Connexion e-mail, tableau de bord, soldes de démonstration |
| M2 | Navigation Opérations, historique réel, libellé « Retrait personnel » |
| M3 | Vente encaissée : solde +1 000 |
| M4 | Dépense : solde −500 |
| M5 | Aucune erreur HTTP 5xx pendant les opérations |
| M8 | Remboursement client : solde +1 000, reste dû −1 000 |
| P1 | Bilan initial « À compléter » (INSUFFISANT) avant déclaration |
| P2 | Vente à crédit : créance +2 000, solde disponible inchangé |
| P3 | Retrait personnel : solde −700, libellé distinct des dépenses |
| P4 | Transfert interne : caisse −1 500, Mobile Money +1 500, total inchangé |
| P5 | Correction d’une dépense 500 → 300 : solde +200 |
| P6 | Couverture des 7 jours de la semaine |
| P7 | Déclaration d’un seul compte : statut **PARTIEL** |
| P8 | Déclaration des deux comptes : statut **COMPLET**, écart **0 FCFA**, solde de départ 70 000 FCFA |
| M6 | Déconnexion et retour à la landing |
| M7 | Aucun débordement horizontal en 390 / 768 / 1440 px |
| A1–A4 | Connexion Super Admin, liste et fiche commerçant, journal d’audit, déconnexion |

**Statuts :** INSUFFISANT (P1), PARTIEL (P7), COMPLET (P8) ont tous été observés dans l’interface réelle. INSUFFISANT apparaît aussi lorsque tous les soldes attendus sont nuls ou qu’aucune donnée n’est déclarée.

### 4.3 Calculs vérifiés indépendamment

- Scénario de référence backend (semaine complète) : ouverture 50 000 + 20 000, ventes 15 000 + 8 000 + 4 000, frais Mobile Money 200, crédit 12 000 remboursé, dépenses 3 000 + 1 000, retrait 5 000, transfert 10 000 → **attendu 99 800** (caisse 62 000, Mobile Money 37 800), **écart 0**, statut **COMPLET**.
- Vente à crédit : n’augmente jamais la trésorerie disponible ; seule la créance augmente.
- Remboursement : augmente la trésorerie du montant encaissé et réduit la créance du même montant.
- Transfert interne : modification de la répartition par compte, total inchangé (vérifié en E2E et par test dédié).
- Dépense oubliée / solde manquant : `gap` et `gap_total` restent `null` ; le statut n’est jamais `COMPLET`.
- Semaine partielle : statut `PARTIEL`, jours manquants listés, écart présenté comme non fiable.

### 4.4 Absence de résultat estimé présenté comme certain

- `COMPLET` n’est affiché que si toutes les opérations sont confirmées, chaque compte déclaré et aucun jour manquant.
- `PARTIEL` et `INSUFFISANT` affichent explicitement que l’écart peut ne pas refléter la réalité / que le rapprochement n’est pas fiable (`format.js`, `weekly_summary_service.py`).
- Sans solde déclaré, l’écart affiche « À compter » / « Incomplet », jamais `0`.
- L’analyse IA reste marquée « Analyse indisponible » lorsque le fournisseur n’est pas configuré.

---

## 5. Assistant IA

Campagne API avec fournisseur simulé (`WHATSAPP_PROVIDER=simulated`) : **56 tests réussis** (`test_mvp_perimeter_realignment.py`, `test_phase1_simulation.py`, `test_phase2_integration.py`, `test_phase2_product_lead.py`, 22,14 s).

Couverture vérifiée :

- intentions officielles : vente espèces, vente Mobile Money (« reçu … sur TMoney »), dépense, retrait personnel (« besoins personnels »), transfert interne, remboursement ;
- clarification : moyen de paiement ou client manquant, sans jamais demander un montant déjà fourni ;
- confirmation obligatoire : aucune écriture avant « Confirmer » (transaction count = 0) ;
- annulation d’une opération en attente : couverte par les parcours de conversation (annulation avant confirmation) ;
- exactitude des montants : types et montants enregistrés comparés un à un ;
- restitution des résultats backend : question « Combien devrais-je avoir actuellement ? » répond avec un montant en FCFA issu du backend ;
- isolation entre commerces : deux commerces ne partagent ni transactions ni soldes.

---

## 6. Anomalies corrigées pendant la validation

1. **Contrat `WeeklyAccount` contradictoire** : `expected_balance`/`gap` à 0/`null` alors que les alias portaient les valeurs. Corrigé à la source, avec tests de non-régression.
2. **Retrait personnel absent de l’interface d’ajout** : opération officielle du périmètre impossible à saisir depuis le web. Ajout de l’option « Retrait personnel » (mappée sur `personal_withdrawal`), du libellé, du reducer de démonstration et de l’affichage négatif. Tests frontend et build verts.
3. **Fixture E2E sans compte Mobile Money** : le scénario ne pouvait pas vérifier le transfert ni la double déclaration. Fixture complétée (harnais uniquement).
4. **Couverture E2E incomplète** : ajout du crédit, du retrait, du transfert, de la correction, des clôtures, des trois statuts et des écrans Clôture/Rapports aux trois résolutions.

---

## 7. Anomalies et limites restantes

| # | Point | Impact pilote | Recommandation |
|---|---|---|---|
| 1 | Identifiants Meta/WhatsApp Cloud absents (`WHATSAPP_*`) | Canal WhatsApp réel non testable ; seul le simulateur est validé | Configurer Meta et rejouer un parcours réel avant ouverture |
| 2 | Clés du fournisseur d’analyse IA absentes | Écran Analyses affiche « Analyse indisponible » ; pas d’analyse IA réelle | Configurer un fournisseur ou annoncer le périmètre sans analyse IA |
| 3 | Aucun écran web de création de compte / saisie du solde d’ouverture | Les comptes viennent de l’inscription ou de la fixture ; le solde d’ouverture n’est pas modifiable dans l’UI | Documenter la procédure d’inscription ou ajouter la configuration des comptes avant pilote |
| 4 | `conftest.py` force SQLite | 1 test de course PostgreSQL non exécutable dans la suite standard | Ajouter un job CI PostgreSQL (section 3.3) |
| 5 | Langues locales non couvertes | Compréhension limitée au français et au vocabulaire Mobile Money testé | Cadrer le pilote sur des utilisateurs francophones |
| 6 | E2E sur données de démonstration locales | Pas de test multi-appareils, réseau dégradé ou charge réelle | Prévoir une supervision du pilote |
| 7 | Lot 0026 appliqué mais non exposé | Aucun impact MVP ; migrations et API vérifiées | Conserver gelé jusqu’à décision produit |

Aucune anomalie bloquante n’a été détectée sur le périmètre financier déterministe.

---

## 8. Fonctionnalités réellement opérationnelles

- Connexion commerçant par e-mail, tableau de bord, navigation mobile/tablette/desktop.
- Opérations : vente espèces, vente Mobile Money, vente à crédit, remboursement client, dépense, frais Mobile Money, retrait personnel, apport propriétaire, transfert interne.
- Correction et annulation tracées, avec recalcul des soldes et historique conservé.
- Crédits clients : solde dû, échéances, remboursements.
- Clôture : soldes attendus par compte, déclaration des soldes réels, écart, historique.
- Bilan hebdomadaire : argent attendu, montant compté, écart, statuts COMPLET/PARTIEL/INSUFFISANT, causes possibles, questions de contrôle.
- Rapports : synthèse hebdomadaire, export/impression, partage.
- Assistant : intentions du périmètre, clarifications, confirmation obligatoire, réponses issues du backend, isolation entre commerces.
- Espace Super Admin : connexion, commerçants, fiches, journal d’audit.

Non opérationnel sans configuration externe : canal WhatsApp réel, analyse IA par fournisseur externe.

---

## 9. Limites WhatsApp et linguistiques

- Le numéro officiel `22873394050` est renseigné, mais la landing indique que les réponses automatiques attendent la configuration Meta. Les variables `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN` et `WHATSAPP_APP_SECRET` ne sont pas configurées dans l’environnement de validation.
- Les parcours assistant ont été validés via l’endpoint de simulation, avec les mêmes services métier, mais sans passage par l’API Cloud Meta (webhook, signature, livraison).
- Le français est la langue de référence. Les formulations testées couvrent le vocabulaire courant (espèces, TMoney, Flooz, caisse, crédit, remboursement, besoins personnels). Aucune validation en éwé, mina ou kabyè.
- Les montants sont en FCFA/XOF, avec des entiers ; aucun test multi-devises.

---

## 10. Décision proposée

**Prêt pour un pilote sous conditions.**

Le cœur du MVP — saisie des opérations, calcul de l’argent attendu, déclaration des soldes réels, écart, bilan hebdomadaire et statuts de fiabilité — est validé de bout en bout, y compris en navigateur aux trois résolutions et sur PostgreSQL réel pour la concurrence financière.

Conditions à lever avant l’ouverture du pilote :

1. configurer WhatsApp Cloud (Meta) et exécuter un parcours réel d’envoi/réception ;
2. décider du périmètre IA : configurer un fournisseur ou assumer un pilote sans analyse IA ;
3. documenter la création des comptes et la saisie du solde d’ouverture (ou ajouter l’écran correspondant) ;
4. ajouter le job CI PostgreSQL pour le test de course restant ;
5. limiter le pilote à des commerçants francophones et à un volume modéré, avec supervision.

**Non prêt pour une mise en production générale** tant que les points 1 à 4 ne sont pas traités.

---

## Annexe — Commandes exécutées

```bash
# Backend complet
BIZ_TEST_DB_PATH=/dev/shm/final_validation_full.db \
  python -m pytest app/tests
# → 693 passed, 17 skipped

# Audit PostgreSQL des tests ignorés
BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://…@127.0.0.1:55432/…" \
  python -m pytest app/tests/test_audit_immutability.py … -rs
# → 132 passed, 1 skipped

# Frontend
npm test        # → 173/173
npm run build   # → réussi

# E2E navigateur
./e2e/run.sh    # → 20/20 parcours réussis
```

Captures disponibles dans `e2e/artifacts/` (390, 768, 1440 px, admin).

Aucun commit, push ou déploiement n’a été effectué. Le lot 0026 est conservé. Les modifications locales existantes n’ont pas été supprimées.

**En attente de la validation du Team Lead.**
