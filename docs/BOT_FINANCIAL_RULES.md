# Règles métier financières du moteur conversationnel

Source de vérité : FastAPI + PostgreSQL. Le LLM interprète et propose ; il ne calcule ni n’écrit.
Cycle obligatoire : message → compréhension → proposition → clarification éventuelle → aperçu → **confirmation explicite** → validation backend → écriture atomique → annonce du résultat réellement enregistré.

## 1. Opérations et effets

Deltas calculés par `financial_rules.evaluate_operation`, appliqués par le primitive unique `apply_operation_to_accounts` (`confirmation_service.py`) — sauf remboursement direct (`receivable_service.repay_receivable`, mêmes mutations verrouillées).

| Opération | Effet caisse / Mobile Money | Effet créance/stock | À ne pas confondre avec |
|---|---|---|---|
| Vente cash / mobile money | + montant sur le compte de paiement | — | une vente à crédit (aucun encaissement) |
| Vente à crédit | 0 encaissement | `CustomerReceivable.outstanding_amount = amount`, statut `open` | un revenu encaissé |
| Remboursement client | + montant sur le compte reçu | `outstanding_amount -= amount` → `partially_paid`/`settled` ; sur-paiement et créance absente **rejetés** | une nouvelle vente |
| Dépense | − montant | — | un retrait personnel, un transfert |
| Achat fournisseur / paiement fournisseur | − montant | — | une dépense de consommation (le stock suit son propre modèle) |
| Achat de stock (transaction) | − montant | **Borné FIN-2** : `StockMovement` IN + `Product.quantity` uniquement si produit unique suivi, quantité explicite et montant cohérent ; sinon aucun mouvement (l’argent reste enregistré) | un mouvement de stock inventé |
| Transfert interne caisse ↔ Mobile Money | − source, + destination | — | un revenu ou une dépense (**neutre** sur le total) |
| Retrait personnel | − compte source | — | une dépense d’exploitation |
| Apport propriétaire | + compte destination | — | une vente |
| Remboursement marchand (retour) | − montant, en dépense catégorisée | — | un encaissement |

Vente (chemin B) : `create_sale` recalcule les totaux côté backend (`amount_due = total_amount − amount_paid`), `confirm_sale` écrit la jambe payée et la jambe crédit séparément, puis déduit le stock (`StockMovement` OUT, idempotent par vente/produit).

## 1bis. Définitions D4 des dépenses (postes séparés, jamais mélangés en silence)

Source unique : `aggregate_activity` (`activity_aggregator.py`). Chaque surface expose les postes séparés ; seul le libellé « dépenses » varie selon la surface (définitions ci-dessous, à ne pas confondre) :

| Surface | Champ | Définition exacte |
|---|---|---|
| Agrégateur | `expense_total` | `EXPENSE` hors frais Mobile Money et hors `retour_vente` |
| Agrégateur | `mobile_money_fee_total` | `EXPENSE` de catégorie frais Mobile Money, séparés |
| Agrégateur | `operating_expense_total` | `expense_total + mobile_money_fee_total` (fonctionnement) |
| Agrégateur | `stock_purchase_total`, `supplier_payment_total` | Postes séparés, jamais dans le fonctionnement |
| Insights / Advisor | `expenses` | = `operating_expense_total` (alignés D4) ; `stock` et `supplier_payments` séparés |
| BI | `total` / `operating` | total = fonctionnement + stock + fournisseurs, **avec ventilation affichée** ; operating = fonctionnement |
| Weekly | `expenses_total` / `mobile_money_fees_total` | dépenses + stock + fournisseurs / frais séparés |
| Frontend métriques | `expenses` | `EXPENSE` hors `retour_vente` (frais inclus), `stockPurchases`/`supplierPayments` séparés |

Le remboursement sortant (`EXPENSE remboursement_sortant`) est une dépense ordinaire pour ces KPI ; seul `retour_vente` réduit le CA net (D1). Aucune commission n’est inférée d’un montant (pas de regex implicite) : un frais n’existe que s’il est enregistré comme `EXPENSE` de catégorie frais.

## 2. Déclaration de solde ≠ transaction

« Il me reste réellement X dans la caisse » est une **déclaration** : elle ne crée ni recette ni dépense. Le rapprochement compare solde théorique (recalculé par `compute_account_balances` depuis les flux confirmés signés) et solde déclaré, et affiche l’écart. Les soldes lus (`get_account_balances`) passent par ce recalcul.

## 3. Confirmations, corrections, annulations

- **Pending** : une proposition vit en DB (`pending_confirmations`, payload JSON, expiration 30 min prolongée à chaque correction). Double source de vérité avec `Conversation.state`, réconciliée à chaque tour ; un pending expiré ne peut plus être confirmé par un vieux « 1 » ou un vieux bouton.
- **Reconnaissance** : texte `1/confirmer/oui/ok/yes`, `2/modifier`, `3/annuler/non/no` (+ synonymes documentés dans le code), ou boutons `confirm:{pending_id}:confirm|modify|cancel` / `cancel:{pending_id}:confirm|cancel` — acceptés **uniquement** si l’id égale le pending actif. Anciens boutons et lignes de menu pendant un aperçu → refus explicite, aucune écriture.
- **Verrouillage** : `lock_instance` (`SELECT … FOR UPDATE` PostgreSQL ; refresh simple SQLite) en tête de `confirm_pending`, `cancel_pending`, `apply_correction`, `handle_sale_clarification`, `handle_sale_correction`, `handle_sale_confirmation`, `cancel_sale_pending` et de la résolution d’annulation conversationnelle — correction et confirmation concurrentes sont sérialisées sur la ligne du pending.
- **Correction avant confirmation** : modifie le brouillon (montant/catégorie/paiement/type/client), reconstruit l’aperçu, prolonge l’expiration. Garde « paiement partiel » : « le client n’a payé que X » ne remplace **jamais** le total d’une vente ; le bot demande une formulation explicite (correction du total, paiement partiel, ou remboursement séparé).
- **Correction après confirmation** (`correct_transaction`) : delta de solde + historique `TransactionCorrection` ; les types liés à une vente/créance sont refusés.
- **Annulation d’une opération confirmée** : jamais de suppression — transaction inverse `reversal_of_id`, origine conservée `CONFIRMED` dans l’historique, soldes inversés. Re-confirmée deux fois = un seul reversal (unicité DB).

## 4. Idempotence et doublons

| Couche | Clé | Garantie |
|---|---|---|
| Webhook Meta | `WebhookEvent.idempotency_key` (unique provider+clé) | Claim avant traitement, reprise des événements en attente au démarrage |
| Message entrant | `Message.external_message_id` (unique par conversation) | Doublon déjà traité → rien à renvoyer ; course d’insertion → relecture du gagnant |
| Confirmation transaction | `pending:{id}:op:{index}` | Pré-vérification + savepoint + unique `(business_id, idempotency_key)` |
| Confirmation vente | `sale:{sale_id}:paid\|credit` + `confirmed_sale_id` dans le payload | Rejeu → transactions existantes retournées |
| Annulation | `reversal:{tx_id}` + unique `reversal_of_id` | Une seule écriture inverse |
| Assistant web voix | `Idempotency-Key` exigée (`claim_turn`) | Rejeu → même réponse, pas de second traitement |

`source_message_id` (PK interne du message source) est une linéage recopiée sur les écritures — pas une clé d’idempotence.

## 5. Ambiguïtés : demander, ne pas deviner

- Montant sans nature (« J’ai sorti 10 000 ») → question vente/dépense/retrait/transfert, aucune écriture.
- « J’ai fait 40 000 aujourd’hui » → vente du jour ou argent encaissé ? (le déterministe tranche par ses règles de phrase ; sinon clarification).
- Paiement partiel d’un client (« il n’a payé que… », « la moitié ») → montant et client explicites exigés ; ne transforme pas le total de la vente.
- Réponse client pronominale sans antécédent (« lui », « le même client ») → résolution contextuelle uniquement (historique de la même conversation), jamais un nom inventé ; à défaut, la question est reposée.
- Plusieurs phrases dictées en une fois → une proposition par opération détectée, chacune relue dans l’aperçu ; en cas de montants ambigus non résolus, clarification plutôt qu’un classement silencieux.

## 6. Soldes : stocké vs recalculé

- `FinancialAccount.current_balance` : **stocké**, muté incrémentalement aux écritures (ouverture = solde d’ouverture).
- `CustomerReceivable.outstanding_amount` : **stocké**, muté à la création du crédit et à chaque remboursement (pas de recalcul depuis les transactions).
- Vérité recalculée : `compute_account_balances` (flux confirmés signés ; vente à crédit ignorée comme encaissement, reversal inversé, transfert = 2 jambes) ; `audit_business_balances` diffère stocké vs recalculé. Toute divergence visible doit être traitée comme un bug, jamais masquée par un ajustement silencieux.
