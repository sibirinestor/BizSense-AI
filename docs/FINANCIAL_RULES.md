# BizSense AI — Règles financières

Ce document est la référence métier du backend. Les calculs sont déterministes et
réalisés côté serveur : l’IA ne crée ni ne modifie un montant financier.

## Argent attendu

Pour chaque compte de trésorerie (caisse espèces, Mobile Money) :

```text
argent attendu =
    solde de départ
  + ventes encaissées (cash + Mobile Money)
  + remboursements reçus
  - dépenses (y compris achats de stock et paiements fournisseurs)
  - frais Mobile Money
  - retraits personnels
```

Le solde de départ est le solde du compte au début de la période. Les ventes à
crédit n’ajoutent pas de liquidités : elles créent une créance suivie séparément.
Les transferts internes sont neutres pour le total des liquidités.

```text
solde réel déclaré - argent attendu = écart
```

Un écart positif signifie que le solde réel est supérieur à l’attendu ; un écart
négatif signifie qu’il manque de l’argent par rapport aux opérations enregistrées.
L’écart n’est jamais corrigé automatiquement.

Implémentation : `backend/app/services/expected_balance_service.py` et
`backend/app/services/financial_integrity.py`.

### Date d’effet du solde initial

Chaque compte de trésorerie dispose d’une date d’effet
(`opening_balance_effective_at`) :

- la date d’effet peut être fournie explicitement lors de la création d’un
  compte ;
- lorsqu’elle est omise (ou pour les comptes créés avant ce champ), elle reste
  `NULL` : le solde initial est valable sur tout l’historique, sans backfill ni
  réinterprétation ;
- avec une date d’effet explicite, le solde initial n’est compté qu’à partir de
  cette date (incluse) ;
- les opérations antérieures à cette date sont alors ignorées pour ce compte,
  car elles sont déjà reflétées dans le solde initial déclaré à cette date.

Migration : `0016_opening_balance_effective_at` (colonne nullable, aucun backfill).

## Frais Mobile Money

Les frais d’opérateur sont des dépenses, mais ils sont suivis dans une catégorie
distincte (`frais mobile money`, `frais momo`, etc.) afin d’être affichés
séparément dans le bilan. Ils restent déduits de l’argent attendu.

Implémentation : `backend/app/services/activity_aggregator.py`.

## Statut de complétude

Le statut est calculé par `backend/app/services/completeness_rules.py` et exposé
en français dans le résumé hebdomadaire (`COMPLET`, `PARTIEL`, `INSUFFISANT`).

- **INSUFFISANT** : aucune opération confirmée, tous les soldes attendus sont
  nuls, ou aucun solde réel n’a été déclaré.
- **PARTIEL** : au moins un jour sans opération confirmée, des opérations sans
  compte associé, ou un compte sans solde réel déclaré.
- **COMPLET** : opérations confirmées, tous les jours couverts, toutes les
  opérations rattachées à un compte et chaque compte dispose d’un solde réel
  déclaré sur la période.

Le rapport de rapprochement (`GET /api/reconciliations/report`) expose les mêmes
règles via `completeness_status` (`complete`, `partial`, `insufficient`).

## Bilan hebdomadaire

`GET /api/reports/weekly-summary` renvoie :

- le solde de départ de la semaine ;
- les ventes encaissées, les ventes à crédit et les remboursements reçus ;
- les dépenses, les frais Mobile Money et les retraits personnels ;
- l’argent attendu, le solde réel déclaré et l’écart total ;
- le détail par compte ;
- les créances clients restantes ;
- le statut de complétude, les causes possibles et les questions de contrôle.

Les causes et questions sont déterministes : elles ne sont pas des conclusions
comptables et ne remplacent pas une vérification du commerçant. Les causes sont
toujours formulées comme des hypothèses (« peut », « pourrait »). Un écart nul
signifie seulement que les soldes déclarés correspondent aux mouvements
enregistrés : cela ne garantit pas que toutes les opérations ont été saisies.

## Correction et annulation

Une opération confirmée n’est jamais supprimée.

- **Correction** : montant, catégorie ou description ; le solde est ajusté de
  l’écart et l’avant/après est audité.
- **Annulation** : aucune suppression ; une **contre-écriture confirmée** inverse
  exactement les effets sur les comptes ; le motif est audité. L'opération
  d'origine reste **`confirmed`** dans le comportement actuel, et la
  contre-écriture porte `reversal_of_id`. `TransactionStatus.CANCELLED`
  (`cancelled`) existe dans l'enum, mais `cancel_transaction()` ne change pas le
  statut de l'opération d'origine ; `CANCELLED` ne doit pas être présenté comme
  le résultat observé du flux d'annulation actuel. L'annulation d'un
  `PendingConfirmation` (`cancel_pending`, statut `cancelled`) est distincte :
  elle n'a aucun effet financier.
- Les opérations liées à une vente, une créance ou un remboursement doivent être
  traitées dans leur flux métier afin de préserver la cohérence de la dette.
  `cancel_transaction` refuse l'annulation isolée et impose le flux dédié.

Depuis WhatsApp, « annuler la dernière opération » crée un aperçu de confirmation.
Rien n’est annulé avant une réponse `1`.

### Modèle documentaire d'annulation et de contrepassation

- **Opération originale** : conservée dans l'historique, `confirmed`, montant
  strictement positif, non supprimée. En période, son agrégat net est ensuite
  compensé par la contrepassation ; elle n'est pas effacée.
- **Annulation** : commande avec motif, revalidée côté backend, confirmée par
  l'utilisateur côté conversation, exécutée atomiquement sous verrou.
- **Contrepassation** : nouvelle opération `confirmed`, même type, même montant,
  sens inverse exact (`reversal_of_id`, clé `reversal:<id>`, contrainte d'unicité
  `uq_transactions_reversal_of_id`, `_existing_reversal_for`, anti-rejeu). Une
  opération d'annulation ne peut pas elle-même être annulée. Les comptes sont
  recalculés/ajustés sous verrou `FOR UPDATE`.
- **Correction** : distincte de l'annulation. `correct_transaction()` ajuste le
  solde de l'écart, ne change ni montant global ni statut `confirmed`, exige une
  opération `confirmed` non reversal, interdit vente/créance liée sans flux
  dédié, enregistre `transaction_corrections` `before_json`/`after_json`, audit
  `transaction.correct`. `TransactionStatus.CORRECTED` existe mais n'est pas
  utilisé pour ce flux.
- **Historique d'audit** : `transaction.cancel`, `transaction.correct`,
  `reversal_id`, `original_status`, motif, avant/après, acteur, horodatage ;
  journal append-only. L'annulation et la correction ne réécrivent pas la
  provenance (`source_message_id`, `idempotency_key`, `reversal_of_id`) ni les
  enregistrements d'audit.
- **Effet sur les soldes et périodes** : une contrepassation inverse exactement
  les deltas. Sur une période, les agrégats sont **nets signés** ; une annulation
  d'opération née avant la période peut rendre des totaux nets négatifs. Si la
  contrepassation est hors période, la période d'origine reste inchangée. Soldes
  déclarés, `opening_balance`, `opening_balance_effective_at`, et calcul
  d'écart suivent `financial_integrity` ; un écart nul ne prouve pas que toutes
  les opérations ont été saisies. Rien n'est corrigé automatiquement.

**Décision** : conserver le comportement financier existant ; la documentation
annule l'ancienne formulation `cancelled`. Aucune formule financière n'est
modifiée par cette reconciliation.

Implémentation : `backend/app/services/transaction_service.py`.

### Agrégats nets signés dans le snapshot

Le snapshot de rapprochement agrège les montants signés de la période : une
contre-écriture compte négativement. Lorsqu’une opération née **avant** la
période est annulée **pendant** la période, les agrégats monétaires nets peuvent
donc être négatifs (`cash_sales_total = -2000` pour une vente de 2 000 FCFA
annulée, par exemple).

Ce n’est pas une donnée corrompue : c’est le résultat correct de la période
examinée, et cela signifie que la période a remboursé plus qu’elle n’a encaissé
sur cette catégorie.

Règles de validation associées (`backend/app/schemas/financial_analysis.py`) :

- les agrégats monétaires nets sont signés : totaux de ventes, remboursements,
  dépenses, achats, paiements fournisseurs, retraits, apports, transferts
  internes, entrées/sorties et delta net de trésorerie, y compris par type et par
  jour ;
- restent strictement positifs ou nuls : compteurs, `gross_amount`, soldes
  d’ouverture/théoriques/déclarés, écarts de solde et agrégats de créances ;
- le détail d’une transaction expose toujours un `amount` positif ; seul le sens
  du flux est porté par `reversal_of_id`.

Tests de référence :
`backend/app/tests/test_phase5_p0_financial_snapshot.py`
(`test_reversal_of_prior_period_sale_yields_signed_negative_aggregates`,
`test_reversal_of_prior_period_expense_yields_signed_negative_outflow`).

## Liaison WhatsApp ↔ compte Web

Aucun numéro n’est associé automatiquement à un compte existant sur simple
message.

1. Le commerçant connecté génère un code depuis `POST /api/whatsapp/link-code`.
2. Le code est valable 10 minutes, à usage unique, et seule son empreinte SHA-256
   est stockée.
3. Le commerçant envoie `lier CODE` depuis le numéro WhatsApp à associer.
4. Le backend vérifie le code, le consomme et rattache l’identité WhatsApp au
   commerce, avec une entrée d’audit.

Un code inconnu, expiré ou déjà utilisé est refusé sans révéler lequel des trois
cas s’applique.

Implémentation : `backend/app/services/whatsapp_link_service.py`.

## Hors périmètre du calcul

Le chiffre d’affaires (ventes, y compris à crédit) n’est ni la trésorerie
encaissée ni le bénéfice. Le résultat comptable, la TVA, les amortissements et la
paie ne sont pas calculés par le MVP.
