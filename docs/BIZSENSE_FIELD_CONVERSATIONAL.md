# BizSense AI — Constats conversationnels terrain

**Date :** 2026-12-10 · **Branche :** `feat/field-intelligence` · **Base :** `53fefa7`
**Périmètre :** audit conversationnel read-only + sondes synthétiques + correctifs minimaux testés.
**Résultat honnête :** cœur confirmation-first solide ; langage naturel encore fragile sur plusieurs classes ambiguës et financières. **Pas de validation terrain.**

---

## 1. Pipeline réel

### Entrées

Toutes les entrées convergent vers `process_inbound_message` :

- Web texte `POST /api/assistant/text/turn` ;
- Web voix `POST /api/assistant/voice/turn` ;
- WhatsApp Cloud webhook + interne Baileys + simulateur ;
- pipeline partagé `message_processor.process_inbound_message`.

### Aiguillage

1. **Vente produit** `_handle_new_sale_attempt` (si vente + pas multi-opération bloquante).
2. **Extraction déterministe** `DeterministicTransactionExtractor`.
3. **Consultation** `_answer...`, `_answer_stock_quantity`, `_answer_balance`, diagnostics ; une consultation **annule** un pending pour éviter confirmation différée.
4. **Planner LLM optionnel** lecture seule ; intentions d'écriture renvoyées au flux déterministe ; provider `none` par défaut en test ; aucun appel payant réel dans cette mission.
5. **Rewriter LLM optionnel** seulement si aucune opération + montant possible + provider configuré ; les règles déterministes sont réappliquées ; jamais source de vérité financière.

### Reformulation & confirmation

**Opération générique :**

```text
Aperçu
1. Confirmer
2. Modifier
3. Annuler
```

- type, montant, catégorie, moyen, client, fournisseur, transfert, description ;
- `PendingConfirmation`, expiration 30 min ;
- `apply_correction`, `cancel_pending`, `confirm_pending` ;
- confirmation explicite `1`, `confirmer`, `confirm`, `oui`, `ok`, `yes` ;
- correction `2`, `modifier`, `modifie`, `modify` ;
- annulation `3`, `annuler`, `annule`, `cancel`, `non`, `no`, `_is_cancel_last_request`.

**Vente produit :**

- `sale_preview`, lignes, quantités, prix unitaire, total, payé, dû, client, moyen ;
- confirmation sale `1/oui/ok/valide/valider`, correction `2`, annulation `3`, plus formulations propres au flux vente ;
- prix total vs unitaire question `price_basis` ;
- formulaire web vente + chat vente générique différents (voir canaux).

**Ce qui n'existe pas :** LLM générant librement la reformulation ; affichage de score de confiance ; alerte visible d'ambiguïté ; séparation visible « inféré vs vérifié » dans l'aperçu standard ; correction web proposée pour tous types.

---

## 2. Phrases clés : reproduction sur HEAD puis état actuel

### Le mot exact de la mission

| Phrase / contexte | Comportement HEAD reproduit | Comportement après correctifs locaux | Garantie |
|---|---|---|---|
| Pending vente 25 000 + `En fait, le client n'a payé que 15 000.` | Total remplacé par 15 000 ; vente enregistrée pour 15 000 ; faux client possible selon variante. | `_is_cancellation`/correction guard `looks_like_client_partial_payment` ; clarification ; total pending conservé ; test `test_partial_payment_phrase_does_not_rewrite_pending_sale_total`. | **Corrigé scénario reproduit** ; paiement partiel auto-enregistrement non arbitré. |
| `Le client n'a payé que 15 000.` | `EXPENSE` 15 000 + `customer="N'a"` possible. | `ambiguous_client_payment`, aucune opération, pas de faux client ; test. | **Corrigé**. |
| `En fait, le client n'a payé que 15 000.` | `EXPENSE` 15 000 / correction fausse selon contexte. | clarification ; pending sale non détruit sauf choix annulation ; test. | **Corrigé scénario reproduit**. |
| `Il me reste combien réellement ?` | `_answer_stock_quantity` pouvait répondre « Riz 12 sacs ». | `_EXPECTED_BALANCE` `il me reste combien`, `_answer_stock_quantity` rend la branche stock, `_answer_balance`. | **Corrigé**. |
| `Annule ce que je viens de dire.` | redemande `1/2/3`. | `_is_cancellation`, `_CANCEL_LAST_RE`, `cancel_pending` ; test. | **Corrigé pending** ; opération confirmée séparée. |
| `En fait, le client n'a payé que 15 000.` + total connu 25 000 | total → 15 000. | `ambiguous_client_payment` ou correction guard ; pas de choix total/paid. | **Corrigé non-écrasement** ; paiement partiel non implémenté. |

### Phrases du mission probes

| Phrase | État réel | Analyse terrain |
|---|---|---|
| `J'ai fait 30 000 aujourd'hui.` | **HEAD extrait `cash_sale` 30 000** + clarification paiement ; tests `test_prepilot_language_intelligence` acceptent `J'ai fait 30k...`. | Risque P1 confirmé par audit ; **reproduit HEAD**, non re-testé contre vérité terrain. Ne pas conclure `cash_sale` si « faire » peut être bénéfice / autre. Cas explicite `J'ai fait 30k aujourd'hui pour une vente` sûr. |
| `J'ai pris 5 000 dans la caisse.` | `missing_operation_type`, pas d'opération. | Sûr mais friction ; variante `... pour mes besoins personnels` → `personal_withdrawal`. |
| `J'ai envoyé 20 mille sur Flooz.` | `missing_operation_type`. | Sûr ; source/déstination à préciser. `J'ai envoyé ... du mobile money vers le cash` → transfert. `J'ai envoyé ... sur Flooz` seul pourrait être vente / transfert / dépense. |
| `Le client me doit encore 10 000.` | `credit_sale` + demande nom. | OK vente à crédit, pas remboursement ; si la créance existe déjà, clarifier. |
| `J'ai vendu pour 25 mille.` | `cash_sale` type + paiement, mais `cash_sale` initial n'implique pas paiement confirmé ; paiement demandé. | OK ; vérifier paiement. |
| `Aujourd'hui ça n'a pas trop marché.` | aucune opération, `unable_to_extract`, pas de reformulation naturelle. | Ne pas inventer baisse/vente ; **amélioration possible** réponse conversationnelle + point de synthèse, sans écriture. |
| `J'ai vendu 25 000 cash.` + `En fait...` | voir corrigés. | Preserve no auto-write. |
| `J'ai vendu 2 sacs à 18 000 pour 36 000 cash.` | HEAD `price_basis`, réponse `total` → 18 000. | **Corrigé** total explicite + unitaire ; total 36 000 + test. |
| `J'ai vendu 3 pagnes à 8 000 chacun cash.` | `cash_sale` 24 000. | OK. |
| `J'ai vendu 14 sacs de riz à 4 800 FCFA l'unité, payé cash.` | `cash_sale` 67 200. | OK synthétique. |

---

## 3. Réproductions confirmées restantes

### P0 critiques reproduits HEAD, toujours ouverts

| Scénario | Constat HEAD + statut actuel | Risque | Condition |
|---|---|---|---|
| `Kossi a payé 5 000.` | `expense` 5 000 ; paiement demandé. Pas corrigé. | Si confirmé, **dépense fausse** ; perte remboursement / vente / fournisseur. | Demander nature + client + contexte + moyen ; test négatif. |
| `J'ai reçu 5 000 du client.` | `cash_sale` 5 000 ; paiement demandé. Pas corrigé. | Si confirmé, **vente fausse** vs remboursement. | Demander vente ou remboursement ; test. |
| `Le client n'a payé que 15 000.` sans dire `sur sa dette` / vente totale | clarification après correctif. | Historiquement dépense / total réduit. | Résoudre par convention, pas silence. |
| `Le client a payé 4 000 sur sa dette.` + nom / moyen manquant | `customer_repayment` + clarification, pas d'invention. | Paiement partiel peut être correct mais client / moyen manquant. | Confirmer client + moyen ; `outstanding` backend. |
| `La cliente Awa a payé 3 000 sur les 10 000.` | pas auto-opération, clarification. | Friction terrain ; paiement partiel réel non couvert. | Schéma paiement partiel + arbitrage. |
| `En fait le client a payé 15 000, pas 20 000.` | avant correctif total→15 000 ; après `ambiguous_client_payment` + clarification. | Paid vs total confusion. | Demander ce que `15 000` corrige et `20 000` remplace ; convention paiement partiel. |
| `J'ai vendu 20 000 cash.` + correction `payé X pas Y` | guard ajouté. | Historiquement total écrasé. | Conserver test. |
| `Kossi a payé 5 000.` correction d'une créance existante | dépend contexte ; pas contexte créance. | Si pending sale / expense en attente, nature fausse. | Contexte + nom + montant restant + moyen. |

### P1 / friction

- `J'ai vendu X et Y` / `J'ai vendu A et B` / multi-lignes avec `et`, `tout cash`, `chacun`, `pour X`, `montant payé`, `reste dû` ; safe clarification ou ambigu, mais non auto-extraction.
- `J'ai vendu 2 sacs à 5 000, le client a payé 8 000 cash.` `ambiguous_amounts`, no wrong write ; total / paid split non arbitré.
- `J'ai vendu 25 000 mais le client n'a payé que 15 000.` clarification ; total + paid split non implémenté.
- `J'ai vendu 10 000 à crédit à Koffi et reçu 5 000 de Awa.` seconde origine ambiguë.
- `J'ai vendu 25 000 cash et remboursé 5 000 à un client.` **sortie remboursement désormais correcte** ; client non nommé ; remboursement sortant pas même convention retour D1.
- `J'ai remboursé 5 000 à un client.` remboursement sortant vs retour de marchandise non clarifié.
- `Frais de transfert 300 cash.` `internal_transfer` au lieu de `expense` frais ; **D4 bloquée**.
- `Rappelle-moi de payer le loyer demain.` pas de calendrier + pas de dépense ; montant / canal rappel à préciser.
- `C'est combien le transport pour Abidjan ?` prix externe inconnu ; ne pas inventer ; correction benchmark `known_gap`.
- `Supprime la dernière vente.` non reconnu par `_is_cancel_last_request`.
- `Annule la dernière opération.` flow annulation confirmée si pending sale ? `_is_cancel_last_request` ; si déjà confirmée, chemin `_handle_cancellation_confirmation`, sinon `cancel_pending`.
- **Annulation après écriture confirmée** `cancel_transaction` reversal ; test `test_confirmed_natural_cancellation_uses_reversal_not_delete`. Conventions période D5 restantes.
- **Correction description** après correction montant peut rester obsolète ; renvoyer aperçu + test.

### Conversations interrompues / renvois

- Pending expiré : `1` rejeté ; rien écrit ; reformuler.
- Pending déjà confirmé : idempotence ; pas deuxième écriture.
- Double confirmation : second message `CONFIRMED`, pas réécriture.
- `_merge_clarification_answer`, contexte `conversation_context`, renvois `expand_followup_query`, corrections ambiguës ; pas validation terrain.
- Ancien bouton WhatsApp / pending id : rejeté ; pas confirmation du pending courant.
- Nouvelle opération pendant pending : blocked ou pending annulé seulement pour consultation / correction explicite ; pas création silencieuse.
- Consultation pendant pending : pending annulé pour sécurité ; peut frustrer ; conserver aperçu si pilote.

---

## 4. Corrections appliquées

### 4.1 `transaction_extraction.py`

- `_contains_word`, frontières `[a-z0-9]`, `re.escape` ; `_detect_payment_method` utilise `_contains_word`.
- `_CLIENT_PARTIAL_PAYMENT_RE` ; `_CLIENT_PAID_CORRECTION_RE` ; `_DEBT_REFERENCE_TOKENS`.
- `looks_like_client_partial_payment(text, allow_debt_reference=...)`.
- `extract()` early `ambiguous_client_payment` **avant** `_looks_like_expense` / `_detect_transaction_type`.
- Pas de faux customer `N'a`, `N'a Payé`, `N'a Payé Que`.
- `_looks_like_merchant_refund` multi-op outgoing.
- **Non touché** D1/D4/D5, calculs, montants, dates.

### 4.2 `confirmation_service.py`

`apply_correction` `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `looks_like_client_partial_payment`, clarification + `AWAITING_TRANSACTION_CORRECTION`, pending non effacé. Le montant payé n'est pas injecté comme total. Hints explicites `montant X`, corrections classiques `Non, ce n'était pas X, mais Y`, `montant`, etc.

### 4.3 `message_processor.py`

`_is_cancellation`, `_is_pending_cancellation_rejection`, `_CANCEL_LAST_RE`, `annule`, `_is_cancel_last_request`. Dans `_handle_cancellation_confirmation`, distinguer confirmation d'annulation (`1`, `_is_cancel_last_request`) vs renonciation (`3`, `non`, `annule`, etc.). Flux confirmé `cancel_transaction` reversal testé ; conventions D5 restantes.

### 4.4 `assistant_insights.py`

`_EXPECTED_BALANCE`, `_answer_stock_quantity`, `_answer_balance`, `stock` / `restant`, no-match conservatif. Stock nommé (`Combien de riz me reste-t-il ?`) préservé. Stock global seulement si `stock` / `restant`. Solde questions préservées. `_MARGIN`, `_RECEIVABLES`, `_LOW_STOCK` etc. non renommés. **Pas de hijack solde.**

### 4.5 `sale_extraction.py`

`_TOTAL_SUFFIX_RE`, `_TOTAL_AFTER_RE`, `_PAYMENT_SUFFIX`, `_PRICE_SUFFIX_RE`, `_resolve_line_total_hint`. Explicit `pour X`, `au total`, `total`, `X au total`, `X en tout`, paiement `cash` / `momo` / `flooz` / `tmoney` / `espèces`, ponctuation. `documented_price` + `documented_total`, `line_total`, `unit_price`, `price_ambiguous`. `_resolve_line_total_hint` divise total par quantité ; rejette non entier ; ne crée pas un prix. Contrôle si total == quantité * unitaire déjà présent via `_clear_price_ambiguity_from_payment` non désarmé.

---

## 5. Frontière D1/D4/D5 et ce qui ne peut pas être corrigé en local

**D1 non arbitré :** quelle source CA (`Sale` vs `Transaction`) ; `sales_total` brut/net ; retours `EXPENSE remboursement` vs reversal vs type ; `cancel_transaction` reversal période courante vs originale ; `Sale.amount_due` vs `CustomerReceivable.outstanding_amount` ; correction `occurred_at`. **Mes correctifs n'alignent pas les surfaces.**

**D4 non arbitré :** `expense_total`, `mobile_money_fee_total`, `stock`, `supplier`, `personal_withdrawal`, `remboursement_sortant`, `retour_vente`, `frais_mobile_money`, `commission momo`, `frais_retrait`, `frais_transfert`, `frais déduits`, `frais payés en plus`, classification `SUPPLIER_PAYMENT`, `INTERNAL_TRANSFER`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `EXPENSE`. **La correction `internal_transfer` `om` ne tranche pas.** La correction `Frais de transfert` reste connue, pas implémentée. La direction remboursement sortant corrigée n'arbitre pas retour de marchandise vs remboursement simple.

**D5 non arbitré :** `occurred_at`, `due_date`, `sale_date`, `reversal_at`, `corrected_at`, `closed_at`, `partial`, `overdue`, `due_today`, `without_due_date`, `Africa/Lome`, `UTC`, `hier`, `demain`, `le 5 décembre`, `5/12`, `4/12`, `5/12/2026`, `le 5`, `ce jour`, `cette semaine`, `la semaine passée`, `le mois dernier`, `ce mois`, `aujourdhui`, `aujourd’hui`, `ajd`, `pr`. `Kossi paiera demain` **rejeté**, pas crédit avec échéance. `Kossi me doit X` + due date non fourni ; pas inféré. `French number` `mille`, `m`, `k`, `1,5 million`, `1m` ambiguïté sûre.

---

## 6. Langue, accents, oralité, voix

### French validated synthetic, not field

- Validé : French synthetic ; accents / accents retirés ; formes orales synthétiques ; `k`, `mille`, `million`, `1,5`, `1.5`, `3k`, `5k`, `1m` safe refusal ; `mille mille` refusal ; apostrophes `’` / `'` ; noms non détruits.
- Accents Lomé : **non mesurés** sur voice/STT ; pas de présomption ; `_strip_accents`, `_normalize`, `_simple_normalize` travaillent matching layer, jamais renommage destructif source.
- **Mina / Gen** : indisponible / non validé ; aucune expression inventée. **Éwé** : indisponible / non validé ; aucune expression inventée. Code-switching **non mesuré**.
- `docs/BIZSENSE_LANGUAGE_INTELLIGENCE_REPORT.md`, `docs/ASSISTANT_MULTILINGUAL_STATUS.md`, `docs/validation/VOICE_LANGUAGE_VALIDATION.md`.
- **Memory/language audit** du mission : **non rendu** (free usage limit), non compté comme validation. L'audit conversationnel contient les points langage vérifiés.

### Voix

- `transcription_provider`, `stt`, `mock`, `transcribe_web_voice`, `voice_turn_service`, `channel_presentation`, `voice_transcription_cleanup`.
- Texte transcrit même pipeline ; pas d'invention financière ; voice-only message non-video ; turn key ; outcome unknown ; pas de rejeu auto.
- **Non testé :** vrais accents Lomé, WER, noms, nombres, bruit, débit, formats, TTS, session, accents Mina/Éwé, consentement.
- Afficher transcription à l'aperçu ; demander correction si incertitude ; conservation / retention audio à vérifier pilote.

---

## 7. Scénarios benchmark associés

Voir `BIZSENSE_FIELD_BENCHMARK.md`. Catégories `ventes_encaissements`, `depenses_frais`, `credits_remboursements`, `transferts_soldes`, `corrections_annulations`, `operations_multiples`, `diagnostics_financiers`, `conversations_ambigues`. Scénario `cor-01` etc. `known_gap_failed`, `partial_evaluation`, `not_evaluable`. Scénarios régressions séparés pour `En fait...`, `payé X pas Y`, `total`, `unitaire`, `remboursé`, `reste`, `stock`, `cash`, `mobile`, `tomates`, `commerçant`, `Koffi`, `Awa`, `1m`, `mille mille`, `salut`, etc. Aucune donnée réelle.
