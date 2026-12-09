# Validation conversationnelle

**Date :** 2026-12-09
**Statut :** local synthetic validation ; **pas pilote réel ni Mina/Éwé natif.**

## Baseline repo

Source `transaction_extraction`, `french_numbers`, `message_processor`, `confirmation_service`, `conversation_orchestrator`, `conversation_planner`, `answer_composer`, `business_advisor`, `sale_extraction`, `sale_conversation_service`, `voice_turn_service`, `app/api/routes/assistant_voice`.

**Canal commun `_handle_turn`, web + WhatsApp + voice**, `_handle_extraction_result`, `_handle_awaiting_confirmation`, `_handle_correction`, `_handle_clarification`, `_handle_new_sale_attempt`, `_handle_cancellation_confirmation`, `_handle_repeat_last_operation`, `_consultation_answer`, `answer_business_intelligence`, `answer_business_question`, `answer_general_question_with_ai`.

No rewrite provider bypass sans **mêmes règles + confirmation**. No LLM writes. `business_id`, conversation scope.

## Tests run

- `test_prepilot_language_intelligence` **135 passed**.
- `test_internal_validation_regressions` **5 passed** currently + reproductions.
- Conversation battery **271 passed**.
- Finalization corpus **190 + extras**.
- `test_voice*`, web voice + WA + proactive.
- Full baseline `3280e13` **1693 passed** ; current full backend **1698 passed + 19 skipped**.

---

# Scénarios utilisateur exacts

## 1. `J'ai vendu pour 30 mille aujourd'hui.`

- `30 mille = 30 000`. `aujourd'hui`, `occurred_at`. Type `CASH_SALE` ou `MOBILE_MONEY_SALE` selon explicit payment. Sans paiement `cash` / `momo`, clarification `Cette vente a été encaissée en cash ou en mobile money ?`.
- Pas `30k` inventé vs `30 mille` confusion. `J'ai vendu pour` accepté.
- Rien écrit avant `1`.

## 2. `On m'a donné 15 000 sur les 25 000.`

- Seul `On m'a donné X sur les Y` insuffisant. `_extract_amounts` renvoie plusieurs montants ambiguës, pas vente partielle.
- Le pipeline conversationnel vendu produit testé : `J'ai vendu 1 sac de riz à 25 000. On m'a donné 15 000 sur les 25 000.` + paiement + client + confirmation → total `25 000`, paid `15 000`, `Reste à payer` `10 000`, client `Koffi`, payment `cash`.
- `On m'a donné X sur les Y` dans une **vente en attente** testé ; sinon clarification.

## 3. `Le client me doit encore 10 mille.`

- Type `CREDIT_SALE`, montant `10 000`.
- **Bug reproduit** faux nom `Encore`. **Corrigé** `_NAME_FILLER_WORDS` + `_detect_customer_name`.
- Sans nom réel, `customer_name=None`, clarification `Quel est le nom du client pour cette vente à crédit ?`. `Le client`, `encore`, `m'a`, `me`, `doit`, `de`, `du`, `un`, `une`, `client`, `Remis`, `M'a`, `Il`, `Elle`, `Lui`, `A`, `Le`, `La`, `Les` etc ne deviennent pas nom.

## 4. `Ajoute 2,5k de dépenses.`

- `2,5k = 2 500`. Type `EXPENSE`. `_extract_amounts`, `_SCALE_AFTER_NUMBER_RE`, `find_word_amounts`.
- Payment unknown → `Cette dépense a été payée en cash ou en mobile money ?`. Pas 2 500 vs 2 500 000 vs 2,5k confusion.
- Context scenario `Ajoute ça à la dépense précédente.` sans montant / type / pending matching -> clarification, pas nouvelle dépense inventée.

## 5. `Non, c'était 35 mille.`

- Pending expense test `Dépense 5 000 transport cash`, correction `Non, c'était 25 mille`, then this form `35 mille`.
- `_extract_correction_amount`, `_first_amount_in_correction`, `find_word_amounts`, `montant 35000`, `Pas 25000 mais 35000`.
- Correction change only `amount`, not accidentally add op. Unknown correction unchanged. `Non`, `c'était`, `non,`, `non `, `en fait`, `je voulais dire`, `je me suis trompé`, `rectifie`, `corrige`, `montant`, `prix`, `catégorie`, `type`, `moyen`, `client`, `operation`, `opération`.
- Sale pending separate `handle_sale_correction`, `_looks_like_correction_command`, `_NATURAL_AMOUNT_RE`, `_PAID_RE`.

## 6. `Annuler la dernière opération.`

- `_CANCEL_LAST_RE`, `_is_cancel_last_request`, `_start_cancellation_confirmation`, `_handle_cancellation_confirmation`, `_CONFIRMED_CANCELLABLE_TYPES`, `cancel_transaction`.
- Finds latest confirmed cancellable op scoped business, no sale_id, no related_receivable. `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`.
- `1` cancels only when pending kind `transaction_cancellation`; `3` leaves op. `1` pending confirmation could not cancel unconfirmed without first cancelling it ; separate `_handle_awaiting_confirmation`.
- `3` cancel pending vs confirmed cancellation requires `_is_cancel_last_request`.
- `_transaction_label`, `_CANCELLABLE_TYPES`. `OWNER_CONTRIBUTION` **gap reproduit + corrigé** + test.
- Reversal linked + original retained. `CREDIT_SALE` / `CUSTOMER_REPAYMENT`, `CASH_BALANCE`, `MOBILE_BALANCE`, sale linked + receivable linked dédié.

## 7. `J'ai reçu une partie de l'argent hier.`

- Sans montant, pas inventer.
- Si `CUSTOMER_REPAYMENT` + `occurred_at=hier` + montant explicit + client + payment + `related_receivable`, partial `outstanding`.
- Si `CASH_SALE` + `hier` + payment partial + total explicit + client etc, sale conversation `payment_received`, `amount_paid`, `amount_due`, `paid_in_full`.
- `On m'a donné X sur les Y`, `Payé X`, `Reste à payer`, `Reste à recouvrer`, `Paiement`, `Koffi`, `received`, `paid`.
- Une partie ne signifie pas total ; `apply_payment_semantics`, `_CREDIT_SIGNAL`, `_SETTLEMENT_SIGNAL`, `_PAID_RE`, `_PLAIN_AMOUNT_RE`, `_NATURAL_AMOUNT_RE`.

## 8. `J'ai acheté des marchandises à crédit.`

- Sans montant / direction / paiement / client ou fournisseur, clarification.
- **Bug reproduit** même avec `pour 10 000`, `cash`, le parser créait `CREDIT_SALE`.
- **Corrigé `_looks_like_ambiguous_credit_direction`.** `J'ai acheté + marchandise + à crédit` = ambiguité entre **crédit fournisseur** vs **vente client à crédit** ; no operation.
- `Le client a pris la marchandise à crédit`, `J'ai vendu des marchandises à crédit`, `Le client a pris...`, `client a pris`, `a pris la marchandise` indique vente client si explicite.
- `J'ai acheté des marchandises à crédit pour 10 000` reste clarification. `J'ai acheté...à crédit cash` ne devient pas `CREDIT_SALE`.
- `J'ai acheté du stock`, `J'ai acheté des marchandises` + payment `cash` / `momo`, **sans `à crédit`**, `STOCK_PURCHASE`.
- **Non arbitré D1/D4** ; `STOCK_PURCHASE` + `SUPPLIER_PAYMENT` vs `CREDIT_SALE` distinct. `CREDIT_SALE`, not `SUPPLIER_CREDIT`.

## 9. `J'ai transféré 50 000 de la caisse vers Flooz.`

- Type `INTERNAL_TRANSFER`, `50 000`. `_detect_transfer_accounts`, `_looks_like_transfer`, `_CASH_ACCOUNT_TOKENS`, `_MOBILE_MONEY_ACCOUNT_TOKENS`, `Flooz`.
- `cash` + `momo`, `source=cash`, `destination=mobile_money`, reverse if order. `J'ai transféré 50 000 de la caisse vers Flooz`.
- Source + destination explicite sinon clarification `source_account`, `destination_account`. No sales/expenses + no `inflow`/`outflow`.

# Accents + fautes + formulations

- Unicode `_normalize`, `_normalize_for_match`, `_fold`, NFKD accents. Accented / unaccented tests `dépense/depense`, `dépensé`, `trésorerie/tresorerie`, `crédit/credit`, `échéance/echeance`, `bénéfice/benefice`, `remboursement`, `remboursment`, `rembourssement`, `aujourd'hui/aujourdhui`, `récupéré/recupere`, `acheté/achete`, `encaissé/encaisse`, `payé/paye`.
- Conservative corrections `jai`, `j'ai`, `vandu`, `remboursm*`, `ajd`, `aujourdhui`, `bjr`, `slt`, `pr`, `stp`, `svp`. **No destructive accents removing original.** Names products persons businesses not renamed.
- `mille`, `millier`, `milliers`, `million`, `millions`, `milliard`, `milliards`, `cent`, `cents`, `un`, `une`, `deux`, `trois`, `trente`, `cinquante`, `cent`, `mille`, `quinze`, `douze`, `dix`, `onze`, `seize`, `vingt`, `soixante`, `quatre-vingt`, `vingt-et-un`.
- `30 mille`, `50 mille`, `100 mille`, `1,5 million`, `1.5 million`, `2 millions`, `1 million`, `1 000`, `1 250 000`, `2,5k`, `1,5k`, `30k`, `5k`, `2.5k`, `12.500`, `30.000`, `30,000`, `FCFA`, `F`, `XOF`.
- `1m` no auto million / thousand. `mille mille`, `million million`, `milliard milliard`, `cent cent`, repeated invalid. `mille mille` no collapse + no silent `2000`.
- `demain`, invalid `32/13`, invalid `29/02`, invalid `1er`, invalid `le 5`, future `5/12` if future, invalid date. Future `demain`, negative `montant -5000`, `montant 0`, `invalid_amount`, `missing_amount`, `ambiguous_amounts`, `missing_operation_type`, `ambiguous_credit_direction`.
- `price_ambiguous`, `chacun`, `à`, `au total`, `en tout`, quantité vs prix. `On m'a donné`, `sur les`, `paiement`, `reste`.
- Operations multi-op, `_split_operations`, `_merge`, `_is_payment_precision_only`, `_estimated_total_for_fragment`.
- `_handle_clarification`, `_last_inbound_text`, `_recent_context`, `expand_followup_query`, `_FOLLOWUP_PERIOD_RE`, `_FOLLOWUP_METRIC_RE`, `_metric_from_followup`, `_period_from_followup`, `_PERIOD_PHRASES`, `_METRIC_PHRASES`.
- Conversation `Et pour hier`, `Et mes dépenses`, `Et mes depenses`, `Et mes ventes`, `Et ma trésorerie`, `Le même client`, `La même`, `Ce produit`, `Ajoute`, `Annuler`, `Correction`, `Non`, `C'était`, `Je voulais dire`, `En fait`.
- Conversations longues, changement sujet, contradictory amounts, invalid instruction, hors périmètre. `_looks_like_consultation`, `_small_talk`, `_is_cancellation`, `_is_confirmation`, `_is_correction`.
- Locale `FRENCH`, `ENGLISH`, `MINA`, `EWE`, `VALIDATED_LOCALES`, `UNAVAILABLE_LOCALES`, `RECOGNIZED_LOCALES`, `handle_language_command`, `_LANGUAGE`.

# Confirmation + corrections + erreur sans confirmation

- `_handle_extraction_result`, `create_pending_confirmation`, `PendingConfirmationPayload`, `TransactionOperationDraft`, `source_message_id`, `source_text`.
- Operation preview `build_preview_message`, `_missing_information_question`, `_validate`, `_recalc`, `needs_clarification`. `operation_index`.
- Pending `AWAITING_TRANSACTION_CONFIRMATION`, `AWAITING_TRANSACTION_CORRECTION`, `AWAITING_CLARIFICATION`, `AWAITING_SALE_CONFIRMATION`, `AWAITING_SALE_CORRECTION`, `AWAITING_SALE_CLARIFICATION`.
- `confirm`, `cancel`, `correct`, `apply_correction`, `save_payload`, `build_preview`. `_is_confirmation`, `_is_correction`, `_is_cancellation`.
- **Zero writes test** applies pending + correction + cancel + no unknown creation + financial transaction counts. `_corpus_corrections`, `_proactive`, `_voice`.
- Sale `format_amount`, `_recap`, `payment`, `customer`, `sale`.

# AI / modèle / coûts

- `ConversationPlanner` principal + `AnswerComposer` secondaire configuration inchangée ; pas modèle appelé réel. `AI_GATEWAY_ALLOWED_MODELS`, `resolve_model`, `_model`, `budget`, `reservation`, `fallback`, `answer_is_grounded`, `render_fallback`.
- Fallback `_consultation`, `_handle_extraction`.
- No LLM writes + backend confirmation + validation. No invented number / name / type / payment / date / source.
- Real Lomé / accents + Mina/Éwé conditional.
