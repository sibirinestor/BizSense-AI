# Rapport de réalignement — MVP BizSense AI

**Date :** 29 novembre 2026
**Branche :** `dev` (HEAD `cbfe887`, aucun commit créé par cette mission)
**Référence :** décision de périmètre du Product Lead (24 novembre 2026), voir
`docs/DECISION_PERIMETRE_MVP.md`.

---

## 1. Résumé exécutif

Le développement a été arrêté sur les modules **Stocks** et **Fournisseurs**.
Le lot technique déjà écrit (migration `0026`, modèles, schémas, services) est
**conservé intact mais isolé** : aucune route API, aucun écran, aucune intention
de l'assistant, aucune démonstration ne l'expose. Le travail n'a été ni supprimé,
ni écrasé, ni annulé.

Le MVP est réaligné sur « comprendre mon argent en une semaine » : huit
opérations financières, deux comptes, rapprochement hebdomadaire, trois statuts
de complétude, assistant conversationnel avec confirmation obligatoire.

Des corrections ciblées ont été apportées à l'assistant pour que les phrases du
périmètre officiel soient réellement comprises, et une campagne de tests de bout
en bout couvre une semaine fictive complète puis partielle.

---

## 2. Audit de l'état réel du dépôt

### 2.1 Modules déjà conformes au MVP

| Domaine | Implémentation | Statut |
|---|---|---|
| Transactions financières | `transaction_service`, `confirmation_service` | conforme, non réécrit |
| Comptes caisse / Mobile Money | `financial_account_service` | conforme |
| Déclarations de solde réel | `POST /api/financial-accounts/{id}/declarations` | conforme |
| Clôtures et rapprochement | `reconciliation_service`, `reconciliation_report_service` | conforme |
| Bilan hebdomadaire + statuts | `weekly_summary_service`, `GET /api/reports/weekly-summary` | conforme |
| Créances et remboursements | `receivable_service`, `/api/receivables` | conforme |
| Corrections et annulations | `correction`, `reversal` | conforme |
| Assistant WhatsApp | `message_processor`, `transaction_extraction`, `assistant_insights` | conforme après corrections |
| Web | pages Vue d'ensemble, Opérations, Crédits, Clôture, Rapports | conforme |

### 2.2 Fonctionnalités hors périmètre identifiées

- Lot Stocks & Fournisseurs (voir section 3).
- Catalogue produits : conservé car nécessaire aux ventes ; la gestion de stock
  n'y est pas exposée.
- Types de transaction historiques `stock_purchase` et `supplier_payment`,
  antérieurs à cette mission et utilisés par le moteur financier, les métriques
  et le bilan. **Ils ne sont pas supprimés** pour ne pas casser les invariants
  ni l'historique.

### 2.3 Travaux parallèles

Aucun agent concurrent actif détecté au démarrage (aucune modification dans les
30 minutes précédentes). Les modifications locales préexistantes (plus de 150
entrées dans `git status --short`) ont été préservées ; aucun `reset`, `clean`,
`rebase` ni `merge` n'a été exécuté.

---

## 3. Statut du lot 0026 (Stocks & Fournisseurs)

### 3.1 Fichiers conservés

| Fichier | Rôle | Exposé dans le MVP ? |
|---|---|---|
| `backend/alembic/versions/0026_suppliers_stock.py` | migration additive fournisseurs + stock | non (schéma seul) |
| `backend/app/models/suppliers.py` | `Supplier`, `SupplierDebt`, `SupplierDebtPayment` | non |
| `backend/app/models/stock.py` | `StockMovement` | non |
| `backend/app/schemas/suppliers.py` | schémas fournisseurs | non |
| `backend/app/schemas/stock.py` | schémas de stock | non |
| `backend/app/services/supplier_service.py` | logique fournisseurs | non (service non branché) |
| `backend/app/services/stock_service.py` | logique de stock | non (service non branché) |
| `backend/app/models/catalog.py` | colonnes `track_stock`, `quantity`, `low_stock_threshold` | non (non exposées par l'API) |
| `backend/app/models/__init__.py` | exports des nouveaux modèles | non |

### 3.2 Ce qui a été volontairement retiré de l'API publique

Les champs de stock un temps ajoutés aux schémas publics `ProductCreate`,
`ProductUpdate` et `ProductRead` ont été retirés : le contrat de l'API produits
reste identique à la version validée. Les colonnes et modèles restent en base et
dans le code, mais aucun client ne peut activer ni lire un stock via l'API.

### 3.3 Dépendances et précautions

- `alembic upgrade head` applique `0026` : les tables et colonnes existent en
  base neuve, sans être utilisées par le produit. La migration est additive,
  idempotente (gardes `has_table` / colonnes existantes) et son `downgrade` a
  été testé (upgrade → downgrade → upgrade).
- La migration a été rendue tolérante aux bases historiques partielles (comme
  les révisions 0023 à 0025) : une table n'est créée que si ses tables parents
  existent. Cette correction a été nécessaire pour un test de migration qui
  part d'une base réduite à `financial_accounts`.
- `0001` crée les tables depuis les métadonnées : la nouvelle migration ne
  casse pas une base neuve, et les gardes protègent les bases historiques.
- Aucun routeur, écran, menu, outil IA ou test de démonstration ne référence
  ces services. Vérifié par test automatisé
  (`test_stock_and_suppliers_lot_is_not_exposed_by_the_mvp_api`).

### 3.4 Décision

Le lot est **gelé**. Toute reprise devra faire l'objet d'une décision produit
explicite et d'un lot dédié (routes, UI, tests, migration déjà prête).

---

## 4. Fonctionnalités IA réellement disponibles

### 4.1 Ce qui fonctionne aujourd'hui

L'assistant est **déterministe** : il extrait l'intention et les paramètres,
présente un aperçu, puis attend une confirmation explicite. Le backend reste
l'unique source de vérité ; aucun solde n'est calculé ni modifié par l'IA.

Intentions reconnues et vérifiées par test :

| Message | Comportement |
|---|---|
| « J'ai vendu 5 000 FCFA en espèces. » | aperçu vente espèces → confirmation |
| « J'ai reçu 20 000 sur TMoney. » | aperçu vente Mobile Money → confirmation |
| « Koffi m'a remboursé 10 000 FCFA. » | demande le client puis le moyen de paiement, puis aperçu |
| « J'ai dépensé 3 000 FCFA pour le transport. » | demande cash/Mobile Money, puis aperçu |
| « J'ai pris 5 000 FCFA dans la caisse pour mes besoins personnels. » | retrait personnel, demande le compte, puis aperçu |
| « J'ai transféré 15 000 de ma caisse vers mon Mobile Money. » | transfert interne avec source et destination → confirmation |
| « Combien devrais-je avoir actuellement ? » | soldes attendus par compte, calculés par le backend |
| « Pourquoi mon argent a diminué cette semaine ? » | mouvements de la semaine et limites explicites, sans cause inventée |
| « Fais-moi le bilan de la semaine. » | bilan hebdomadaire avec statut de complétude |

Toute écriture exige « Confirmer ». Avant confirmation, aucune transaction
n'existe (vérifié par test).

### 4.2 Corrections apportées pendant cette mission

1. « J'ai reçu 20 000 sur TMoney » était classé « montant sans type » : il est
   désormais reconnu comme vente Mobile Money (les remboursements explicites
   restent prioritaires).
2. « J'ai pris 5 000 dans la caisse pour mes besoins personnels » n'était pas
   reconnu comme retrait personnel : les formulations « besoins personnels »,
   « pour mes besoins », « dépenses personnelles » et « j'ai pris … dans la
   caisse » le sont maintenant.
3. « Combien devrais-je avoir actuellement ? » n'était pas reconnu comme
   question de solde : la formulation est désormais traitée.
4. Une question de consultation envoyée pendant une clarification ou une
   confirmation annule proprement l'opération en attente et répond aux chiffres,
   au lieu de fusionner la question dans la description ou de répondre
   « je n'ai pas compris ».

### 4.3 Ce qui n'est pas disponible

- **Aucune IA générative active par défaut** : `FINANCIAL_ANALYSIS_PROVIDER=none`.
  Les réponses sont calculées par le backend ; l'analyse RodiumAI reste
  optionnelle et encadrée.
- **Aucun bot WhatsApp Meta opérationnel** : le lien `wa.me` officiel existe,
  mais `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`,
  `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN` et `WHATSAPP_APP_SECRET` ne
  sont pas configurés/testés en conditions réelles. Le canal automatisé est
  affiché comme « en attente de configuration Meta ».
- **Pas de Mina ni d'Éwé** : aucune traduction fiable n'a été fabriquée. Le
  produit est en français uniquement ; toute ouverture linguistique exige une
  relecture par des locuteurs natifs.

---

## 5. Écarts entre la proposition produit et l'implémentation

| Point | Proposition | Implémentation | Statut |
|---|---|---|---|
| Ventes espèces / Mobile Money | oui | oui | conforme |
| Vente à crédit sans impact trésorerie | oui | oui | conforme |
| Remboursement client | oui | oui, avec clarification client/moyen | conforme |
| Dépense, frais Mobile Money, retrait personnel | oui | oui (frais suivis séparément) | conforme |
| Transfert interne | oui | oui, Web + WhatsApp | conforme |
| Solde de départ daté | oui | oui | conforme |
| Solde attendu / écart | oui | oui, par compte et total | conforme |
| Statuts COMPLET / PARTIEL / INSUFFISANT | oui | oui | conforme |
| Causes possibles et questions de contrôle | oui | oui, sans cause inventée | conforme |
| « argent attendu » par compte | oui | exposé via `theoretical_balance` ; les champs `expected_balance` et `gap` existent mais ne sont pas remplis | **écart de nommage à corriger** |
| Assistant : compréhension de « reçu sur TMoney » | oui | interprété comme vente Mobile Money, remboursement explicite prioritaire | conforme avec règle documentée |
| Assistant : réponse « vente » à une clarification de type | devrait conserver le montant | certains chemins génériques redemandent le montant | **limite connue** |
| WhatsApp Business | oui, sous réserve Meta | lien officiel seulement, bot non configuré | **non opérationnel, annoncé comme tel** |
| Mina / Éwé | souhaité | non réalisé, aucune traduction inventée | **reporté** |

---

## 6. Tests effectués

### 6.1 Nouveaux tests de bout en bout

`backend/app/tests/test_mvp_perimeter_realignment.py` — **8 tests** :

1. `test_official_week_is_balanced_and_complete` : semaine fictive complète
   (7 jours d'activité, 2 comptes, vente espèces, vente Mobile Money, frais,
   vente à crédit, remboursement, retrait personnel, transfert interne,
   dépenses) → argent attendu **99 800 FCFA**, écart **0**, statut **COMPLET**,
   caisse 62 000, Mobile Money 37 800.
2. `test_internal_transfer_never_changes_total_treasury` : total inchangé
   (40 000) et variation de période nulle.
3. `test_incomplete_week_is_reported_as_partial_not_exact` : 1 jour d'activité
   → **PARTIEL**, 6 jours manquants, explication explicite.
4. `test_assistant_requires_confirmation_before_any_write` : aucun enregistrement
   avant « Confirmer ».
5. `test_assistant_understands_official_operations` : quatre formulations
   officielles, clarification ciblée puis confirmation, soldes et question
   « combien devrais-je avoir ».
6. `test_assistant_repayment_phrase_links_the_open_receivable` : remboursement
   rattaché à la créance, solde dû ramené à 0.
7. `test_two_businesses_stay_isolated` : transactions, créances, comptes et
   bilan d'un second commerce restent vides.
8. `test_stock_and_suppliers_lot_is_not_exposed_by_the_mvp_api` : aucune route
   fournisseur/stock, modèles toujours importables (travail préservé).

### 6.2 Non-régression

- Modules assistant / extraction / confirmation / bilan / simulation :
  `test_phase2_extraction`, `test_phase2_confirmation`,
  `test_phase2_integration`, `test_phase8_mvp_conversation`,
  `test_phase6_weekly_and_assistant`, `test_financial_completeness_weekly`,
  `test_phase1_simulation` → **76 passed**.
- Catalogue et ventes + nouveau module → **38 passed**.
- Migration `0026` : upgrade sur base neuve, downgrade vers `0025`, puis upgrade
  à nouveau → succès.
- Frontend : `npm test` → **173 tests passés**.
- Build : `npm run build` → succès (1,84 s).

### 6.3 Suite complète backend

Commande : `BIZ_TEST_DB_PATH=/dev/shm/... python -m pytest app/tests`

**Résultat final : 692 passed, 17 skipped, 0 failed (263,99 s, exit 0).**

Les 17 tests ignorés sont conditionnés à un environnement absent ici
(PostgreSQL de test, identifiants externes) et ne constituent pas des échecs.

Un premier passage complet avait révélé **1 échec** :
`test_opening_balance_migration_preserves_legacy_rows`, parce que la migration
`0026` créait `stock_movements` avec une clé étrangère vers une table
`products` absente d'une base historique partielle. La migration a été rendue
tolérante (création uniquement si les tables parents existent), puis l'échec a
été rejoué avec succès et la suite complète repassée au vert (résultat
ci-dessus). Aucun test n'a été ignoré, affaibli ou supprimé pour obtenir ce
résultat.

### 6.4 Ce qui n'a pas été testé

- Aucun test réel WhatsApp Cloud API / Meta (identifiants absents, aucun message
  réel envoyé).
- Aucune campagne navigateur rejouée pour cette mission ; la campagne E2E
  existante (`e2e/`, 12 parcours) n'a pas été étendue au transfert interne.
- Aucune validation linguistique Mina/Éwé.

---

## 7. Prochaines priorités

1. **Validation du Team Lead** sur ce rapport et la décision de périmètre.
2. **Cohérence du bilan** : remplir (ou renommer/documenter) `expected_balance`
   et `gap` de `WeeklyAccount`, aujourd'hui doublés par `theoretical_balance` et
   `difference`. Correction de contrat à faire avec revue, sans changer les
   montants.
3. **Parcours navigateur d'une semaine** : étendre la campagne E2E au transfert
   interne et à la déclaration de soldes réels, en complément des tests API.
4. **WhatsApp Meta** : configuration des cinq variables, test de webhook et
   d'envoi réel, puis mise à jour du statut affiché.
5. **Assistant** : conserver le montant initial lors d'une clarification de type
   (réponse « vente » seule), et couvrir ce cas par un test.
6. **Langues** : décider du périmètre (français seul au MVP), puis anglais ;
   Mina/Éwé uniquement avec relecture native.
7. **Stocks & Fournisseurs** : ne rien reprendre sans décision produit dédiée ;
   le lot 0026 reste gelé et prêt.

---

## 8. Traçabilité

- Aucun commit, push, déploiement ni migration de production.
- Aucun accès à Neon/Render, aucun secret affiché.
- Aucun fichier supprimé ; les modifications de cette mission sont listées par
  `git status --short` (nouveaux fichiers 0026, tests, documents, ajustements
  ciblés de l'assistant et de la landing).
