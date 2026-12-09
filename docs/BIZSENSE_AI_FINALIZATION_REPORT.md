# Rapport final — BizSense AI Finalization

**Date :** 2026-12-09
**Branche isolée :** `feat/ai-finalization`
**Base mission :** `origin/dev` `cb57aa2`
**Commits mission :** `260d9d8`, `9913df8`, `d2ca463`, `9866f3d` + corrections / rapport final présent
**Statut final honnête : `NOT READY FOR CLOSED PILOT`**
**Condition de statut mission :** ne jamais déclarer `READY FOR CLOSED PILOT` si anomalie financière critique, fuite, écriture non confirmée ou sauvegarde faible. Aucune anomalie critique *non résolue* n'a été reproduite dans les tests locaux listés ; **en revanche, conditions pilote réelles + arbitrages + sauvegarde opérationnelle + PR #36 + résultats pilote restent non satisfaits.** Ce n'est pas `READY FOR CLOSED PILOT`.

> Tous les tests, corpus et démonstrations de ce rapport utilisent des **données synthétiques**. Aucun commerçant ni client réel, aucune donnée personnelle, aucun secret, aucun appel provider payant, aucun déploiement, aucune fusion `main` / `dev`, aucune fusion PR #36, aucune migration production n'a été effectué.

---

## 1. Objectif, périmètre et garanties conservées

Mission exécutée sur worktree isolé `/home/nestor/Documents/Bizsense ai/tmp/worktrees/intelligence-audit`, pas sur `main`, `dev` ni production. Worktree `fix/bot-health-polish` non modifié. Worktree `fix/backup-script-versioning` non reset / clean / touché. Worktree temporaire PR #36 séparé `/tmp/opencode/pr36-audit`, détaché, read-only côté branche mission. Temp PostgreSQL créé dans `/tmp/opencode`, arrêté ; backup temp synthétique. Aucun service payant. Aucun changement de modèle.

### Garde-fous financiers non négociables

1. **Aucune écriture sans confirmation explicite valide.** Vente, dépense, remboursement, crédit, stock, fournisseur, transfert, retrait, apport, correction, annulation ne sont pas créés par le LLM.
2. **Le LLM ne calcule pas et ne choisit pas les chiffres.** Il peut reformuler, planifier, transcrire ou rédiger sous contraintes ; **backend valide, calcule, applique règles et écrit**. Nombres de réponse doivent être ancrés dans résultats outils / règles ; retentative stricte puis repli déterministe.
3. **Aucun chiffre inventé.** Donnée manquante, donnée incohérente, ambiguïté, prix unitaire ambigu (`price_ambiguous`), source absente -> clarification / exclusion / `non mesuré`, jamais zéro ou estimation silencieuse. Un chiffre explicitement présent reste une donnée à vérifier, pas une garantie.
4. **Montants exacts, FCFA/XOF, positifs.** Montants invalides rejetés, négatifs rejetés, `0`, incohérences signalées. Pas de conversion inventée. `MAX_MONEY_AMOUNT`, validation pydantic, opérations integer FCFA.
5. **Isolation `business_id`.** `business_id` injecté serveur, jamais fourni au modèle. Requêtes transactions, ventes, créances, produits, notifications, mémoire proposée, contexte, outils filtrées. Context Engine ne fournit pas de données d'un autre commerce. Tests créent un second commerce. Aucun log secret.
6. **Historique préservé.** Correction d'aperçu ne crée rien avant confirmation ; correction ne touche que l'opération visée ; correction incomprise laisse le draft intact. Opération confirmée non réécrite silencieusement. Annulation supportée crée **reversal lié** inversant exactement les effets ; originale `confirmed` reste historisée. Unicité reversal, idempotence confirmation / voix, verrous confirmation existants.
7. **Proactivité et voix séparées / opt-in.** Aucune proactivité implicite, aucun appel réel, aucune écriture via alerte. Consentement `whatsapp_consent`, catégories, canal, quiet hours, pause, dédup, bornes. Voix suit même pipeline + confirmation + idempotence + clarifications ; pas de rejeu automatique qui risque double écriture.
8. **D1, D4, D5 non arbitrés.** Aucune convention comptable, nomenclature ou sémantique de dates inventée. Conflit isolé + documenté + bloqué pour arbitrage humain. P0-1 / P0-2 corrigés sans renommer silencieusement une convention. Autres ambiguïtés (ex. `price_ambiguous`, D1/D4/D5) restent ouverts.
9. **Modèles conservés.** Principal `anthropic/claude-haiku-5-5` ; secondaire `google/gemini-3.8-flash`. Pas de modèle Claude/Gemini/STT/TTS ajouté ni modèle production changé. `AI_GATEWAY_ALLOWED_MODELS` vide par défaut ; provider `none` local ; `resolve_model` renvoie `None` sans autorisation ; appels hors liste refusés. Pas d'entraînement.
10. **Données.** Minimisation, données synthétiques, pas données personnelles sans consentement. `_sanitize_description`, contexte restreint. Context Engine exclut clients, contacts, secrets, montants financiers ; profil minimal + produits. Pas de secrets dans messages, logs, commits, docs, tests, publication. Politique pilote à valider, retention juridique / backup non inventés.

---

## 2. Correctifs financiers et compréhension

### P0-1 — Créances canoniques (`bf4f12c` base `dev` + vérification branche)

- Helper central `app/services/receivable_rules.py`, `is_open_receivable`.
- Source de vérité reste `CustomerReceivable.outstanding_amount`, jamais `Sale.amount_due`.
- Statuts canoniques `open`, `partially_paid`, `settled` ; `partial` alias lecture legacy seulement. `settled` + outstanding >0, `open` + 0, `partially_paid` + 0, `unknown`, montant invalide / incohérent **exclus ou signalés**, jamais totalisés.
- Total `sum_open_receivables`, reste `receivable_remaining`, `assess_receivable`, `has_inconsistent_receivable_state`. Filtres `business_id`, date / `is_overdue` existants non sémantique D5 arbitrée.
- Aligné `business_advisor`, `conversation_tools`, `business_intelligence_service`, `financial_snapshot_service`, `weekly_summary_service`, `receivable_service`. `Sale.amount_due` non utilisé comme reste.
- Tests `test_p0_1_receivables_consistency.py`, `test_advisor_structured_diagnostics.py`, `test_ai_finalization_corpus_data_quality.py`, plus scan. Ce chantier P0-1 est considéré livré sur `dev` `bf4f12c`, vérifié en lecture + tests sur branche finale ; **pas déployé production**.

### P0-2 — Signes des reversals et nets (commit `9913df8`)

Règle `sign = -1 if reversal_of_id else 1`. Une annulation conserve type d'origine et inverse effets, sans double compter.

Corrigé / testé :

- `activity_aggregator` : ventes, ventes cash/mobile, ventes à crédit, remboursements, dépenses, frais, stock, fournisseur, retrait, apport, activité, inflow / outflow, `sales_total`, `collected_sales`, `net`.
- `financial_snapshot_service` : `_transaction_impact`, `signed_amount`, montants type, ventes, dépenses catégorisées, `_expense_categories`, stock, supplier, expense, sales, repayments, inflow/outflow, `cash_gap`, `receivables`. `repayments_total`, `repayments_count`, `unlinked_repayment_count`, reconstruction historique `repayments_after`, `receivable_history_inconsistent`. Les reversals annulés `settled` etc. exclus proprement. Pas de faux `unlinked_repayment_count`.
- `business_advisor._expense_categories`, `_receivables`, `open_receivables`, `_answer_receivables`, `_answer_top_expenses`, `_answer_cash_drop`, `_answer_health`, `_answer_trend`, `period_activity`, `expense_breakdown` harmonisés. Catégories nulles / `non catégorisé`, entrées à montant net nul exclues. Tri net. `format_fcfa` uniquement sur nombres backend.
- `assistant_insights._period_totals`, `_answer_day_summary`, `_answer_month_summary`, `_top_expense_categories`, `answer_business_intelligence`, `_answer_why`, proactive sources net.
- `business_intelligence_service` daily + period + expense categories + receivables + `build_daily_report`, `build_period_report`. Reversal sales/expenses/stock/supplier/repayment + clôtures. Pas de reversal compté comme nouvelle activité commerciale.
- `conversation_tools._receivables`, `get_receivables`, `get_cash_flow`, `get_expenses_summary`, `get_data_quality`, `get_business_health`, `get_cash_gap`, `get_top_expenses`, `get_account_balances`, `_receivables_summary` reads harmonisés.
- Snapshot convention conservée : `gross_amount` brut positif + `inflow_total` / `outflow_total` signés, `net_treasury_delta = inflow - outflow`. `CASH` source + `reversal` balance `_transaction_impact`. Reversal `amount` normal **service `cancel_transaction` garantit égalité avec originale**. Cas incohérents (reversal amount mismatch externe) signalés pour revue, pas silencieusement « réparés » par invention.
- **Nouvelle détection qualité** `data_quality` : créances incohérentes comptées avec `reason`, aucun leak de noms/montants ; `settled_with_positive_outstanding`, `open_status_with_zero_outstanding`, `unknown_status`, `missing_or_invalid_outstanding_amount`, `negative_outstanding_amount`, etc.
- **Fix technique SQLite/Postgres** `_receivables_summary` normalise due dates `as_utc` pour éviter `TypeError` naive / aware ; comparaison `receivable_remaining > 0`. Sémantique temporelle D5 **non modifiée**.
- Tests `test_p0_2_reversal_signs.py`, `test_phase5_p0_financial_snapshot.py`, `test_phase6_weekly_and_assistant.py`, `test_lot2_financial_corrections.py`, `test_lot3_financial_integrity_invariants.py`, `test_phase3_financial_audit.py`, `test_phase3_task*`, etc. Full suite passe.

### Montants et formulations (commit `9913df8`, extensions `d2ca463`)

- `french_numbers.find_word_amounts`, `parse_french_number`, `first_amount`. Accepte French numeric tokens + scale ; **nombre numérique pur laissé à `AMOUNT_TOKEN_RE`, pas dupliqué**.
- `30 mille` = `30 000`, `50 mille`, `100 mille`, `trente mille`, `cinquante mille`, `cent mille`, `quinze mille`, `douze mille cinq cents`, `deux mille cinq cents`, `quatre-vingt mille`, `soixante-quinze mille`, `cent cinquante mille`, etc.
- `1,5 million`, `1.5 million`, `1 250 000`, `2 millions`, `un million cinq cent mille`, `deux millions cinq cent mille`, `0,5 million`, `1,25 million`, `trois millions`, `dix millions`. Decimal `0.5 million`, `0,5 million`, `1.25 million`, `1,25 million`. `1,5k`, `2,5k`, `5k`, `2.5k`. Le suffixe `k` doit être **collé** au nombre ; `5 k` / `2,5 k` avec espace n'est pas accepté. Suffixe `k` multiplie 1 000. **Pas `m` générique sans test.**
- `mille`, `millier`, `milliers`, `million`, `millions`, `milliard`, `milliards`, `cent`, `cents`. `mille` / `million` / `milliard` bare = 1× échelle. `million` scale base `current if current > 0 else 1`, corrige `0,5 million`. `mille` + current `0.5` scale base corrige.
- Numeric `AMOUNT_TOKEN_RE` accepte milliers + décimale ; petit numérique <50 seulement si devise explicite ou cas k / échelle. `_mask_dates`, `_detect_occurred_at`, `_NUMERIC_DATE_RE`, `_MONTH_DATE_RE`, date réelle non confondue montant. `_mask_dates` protège dates.
- `_split_operations` **protège virgule numérique** avant séparation clauses ; `1,5 million`, `2,5k`, `30,000`, `12.500`, `30 mille` ne sont pas cassés ; rejoin sans insérer espace dans nombre. `_is_payment_precision_only`, `_estimated_total_for_fragment`.
- Numérique + lettres mixtes `1 250 000`, `30 mille 500` (si testé projet `find_word_amounts`, corpus 50 mille etc.). `1,5 million`, `2,5k`. Quantité + prix : `2 sacs à 750 chacun`, `4 sacs de riz à 5 000 chacun`, `3 cartons à 12 000 chacun`, `10 sacs à 4 000`, total explicite si `au total`. Quantité × prix **seulement si explicite non ambigu** ; sinon clarification, jamais inventer.
- `_detect_transaction_type`, `_looks_like_owner_contribution`, `_looks_like_stock_purchase`, `_looks_like_supplier_payment`, `_looks_like_repayment`, `_looks_like_credit_sale`, `_looks_like_repayment`. **Correction `_build_operation` : ne pas requalifier OWNER_CONTRIBUTION, EXPENSE, STOCK_PURCHASE, SUPPLIER_PAYMENT, REPAYMENT, TRANSFER etc. en vente juste parce que « reçu »** ; raffinement vente seulement si déjà `CASH_SALE` / `MOBILE_MONEY_SALE`.
- **Négatif rejeté** au niveau `DeterministicTransactionExtractor`, `has_negative_amount`, message_processor, `_handle_new_sale_attempt`. Négatif jamais rendu positif. `invalid_amount`, `missing_amount`, `ambiguous_amounts`, `missing_operation_type`, `operation_type_required`, `invalid_amount`, `montant positif`, clarification précise.
- `_detect_customer_name`, `_detect_supplier_name`, customer extraction. `Koffi m'a remis`, `m'a rendu`, `m'a remis ... sur sa dette`, `m'a remis ... devait`, `Koffi m'a remboursé`, `Koffi a remboursé`, `Koffi a payé sa dette`, `Kossi a payé`, `client`, `fournisseur`. Nom jamais inventé ; `_leading_person_name`, `_NAME_FILLER_WORDS`, `_LEADING_PRONOUN_TOKENS`, stopwords.
- `_detect_payment_method` : `cash`, `espèces`, `momo`, `mobile money`, `flooz`, `tmoney`, `t-money`, `wave`, `orange money`, `mix by yas`, `om`, etc. `PaymentMethod.UNKNOWN`, clarification si vente / dépense / stock / fournisseur / retrait / remboursement context requires. Payment not inferred from `mobile money` **in `Frais mobile money` sans moyen `cash`** scenario ; explicit cash needed.
- Catégories `transport`, `taxi`, `carburant`, `loyer`, `electricite`, `eau`, `salaire`, `frais_mobile_money`, `communication`, `remboursement_client`, etc. Pas nomenclature D1 inventée.
- `_detect_occurred_at`, `_has_explicit_date`. `aujourd'hui`, `hier`, `avant-hier`, `demain` rejeté / clarification selon `_detect_occurred_at`, dates `5 décembre`, `4 décembre`, `5/12`, `4/12`, date invalide -> `date_error`, `_date_question`, clarification. Date en tête **message entier** `shared_occurred_at` propagée aux fragments sans date propre ; date propre prioritaire. NOW test `Africa/Lome` 2026-12-09.
- `_split_operations` reconnaît `;`, `\n`, `et`, `puis`, `ensuite`, virgules conditionnelles. Sépare vente + expense + transport + stock + remboursement + transfert + apport + retrait + fournisseur + autres opérations. Précision `payé N`, `payé N en cash`, `acheté N sacs` ne crée pas faux fragment quand complément. `_merge` achat + paiement matching total (`_estimated_total_for_fragment`, `_stock_purchase_total`, `_generic_sale_total`) retire `payé total`, **si total ne correspond pas renvoie clarification plutôt que second frais**. `_is_payment_precision_only`.
- `_handle_new_sale_attempt` **sort immédiatement si `_deterministic_preview.operations > 1`** ; pipeline déterministe multi-op. `_handle_extraction_result`, `_handle_clarification`, `_handle_correction`, pending confirmations. `operation_index`, `needs_clarification`, `clarification_question`, `confidence`, `source_text`, `source_message_id`, `created_from`.
- Mission exemple `Hier j'ai vendu 30 mille, payé 2 mille de transport et Koffi m'a remis 5 mille sur sa dette.` : 3 opérations `30 000`, `2 000`, `5 000`, type vente / dépense transport / remboursement Koffi, date hier ; clarification paiement si absent. Avec `cash`, rien clarification. Ne pas transformer « payé N » en dépense excessive.
- Confirmation `_is_confirmation`, `_is_correction`, `_is_cancellation`, `_short_answer_token` ; `1`/`oui`/`ok`/`confirm`, `2`/`modifier`, `3`/`annuler`, invalides non confirmations.

### Corrections (20 + régressions)

- `apply_correction`, `save_payload`, `load_payload`, `build_preview_message`, `op_index`, clamping `operation 1..N`.
- Montant corrigé robuste `_extract_correction_amount`, `_first_amount_in_correction` : `montant 3000`, `3000`, `montant 3000`, `montant 1 250 000`, `montant 1,5 million`, `montant 2,5k`, `montant vingt mille`, `En fait, c'était 20 000 FCFA`, `Pas 25 000 mais 30 000`, `Je voulais dire vingt mille`, `Non...trente-cinq mille`, `montant 30 000`, `montant 15 000...`.
- `_parse_amount` duplicate removed confirmation service; utilise `_extract_amounts`. `_parse_amount` name conflict removed.
- `montant` vs `catégorie`, `type`, `moyen`, `client`, `paiement`, `prix`, `category` markers. Categories `_CATEGORY_HINTS`, transport, loyer, électricité, carburant, téléphone, nourriture, stock. Type `_parse_tx_type` cash_sale/mobile_money_sale, expense, stock, supplier, transfer, withdrawal, credit, repayment. Payment `_parse_payment_method`, cash<->momo conversions, cash_sale<->mobile_money_sale. Client `_detect` replacement `client`, `counterparty`, customer.
- `montant 15 000 et catégorie électricité`, `opération 2 montant 5000`, `opération 2 catégorie stock`, `opération 2` targeting. Non-op instruction `ok=False`, draft unchanged. `needs_clarification`, `clarification_question`, `operation_needs_clarification`, `cleared`, `previous_type`, credit/repayment customer cleared on type conversion.
- `cancel_pending`, `_start_cancellation_confirmation`, `_handle_cancellation_confirmation`, `transaction_cancellation`, `_is_cancel_last_request`, `cancel_transaction`, `TransactionCancellation`, `reason`, reversal id, amount source, `_CANCELLABLE_TYPES`, `_CANCEL_LAST_RE`. Financial corrections `correct_transaction`, `TransactionCorrection`, `TransactionCorrectionRecord`, history `transaction_corrections`, audit logs. **Correction simple confirmée** : montant / catégorie / description de l'original modifiés explicitement, raison obligatoire, ajustement de solde du delta, avant/après + audit ; type, compte, vente/créance liée, opération reversal + opération déjà annulée refusés. Pas de `reversal + remplacement`. **Annulation `cancel_transaction`** : reversal lié + effets inversés + originale conservée. Credit/repayment / sale séparés.
- Tests `test_ai_finalization_corpus_corrections.py`, `test_phase3_task3_conversation_pipeline`, `test_phase6_transaction_correction`, `test_lot3_voice_corrections`, `test_lot2_financial_corrections`, `test_lot8_repayment_preview`.

### Opérations supportées

`CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `CUSTOMER_REPAYMENT`, `PERSONAL_WITHDRAWAL`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`, `CASH_BALANCE_DECLARATION`, `MOBILE_MONEY_BALANCE_DECLARATION`. `MANUAL_TRANSACTION_TYPES`, `_CANCELLABLE_TYPES`. Conversation simple expense, sale conversation, receivables, stock, transfer, sale correction, sale reversal. Type non supporté routé clarification / flow séparé, pas inventé.

---

## 3. Advisor 1.0 — diagnostic structuré

### `BusinessReasoningService`

Nouveau `backend/app/services/business_reasoning_service.py`, read-only, déterministe, backend-grounded, `business_id`. Pas de LLM nécessaire ; pas d'écriture.

**Kinds :**

- `cash_drop`
- `cash_gap`
- `overdue_receivables`
- `receivables_accumulation`
- `expense_rise`
- `activity_drop`
- `data_quality`

**Détection naturelle** pour caisse/trésorerie/argent baisse / diminue / chuté / manque, pourquoi caisse/trésorerie, écart caisse, incohérence caisse/comptes, solde négatif, manque caisse, anomalie ; créances/clients/dettes + retard / impayé / échéance, créances + augmente / accumule / montent / grimpe, impayés + accumulent, clients doivent + plus/beaucoup/trop ; dépenses + augmente / hausse / grimpe / explose / montent, pourquoi dépenses ; vente(s) + baisse / baissent / diminue / chute / ralentit, activité + baisse ; données + manque / incohérent / qualité / fiabilité / incomplet, informations + manque, incomplète, incohérent, reverse `information -> data` matching, `qualité -> données`. Patterns check `data_quality` before `cash_gap` pour incohérence données vs caisse.

**Structure `BusinessDiagnostic` / `as_message`:**

- `kind`, `title`
- `observation`
- `evidence` numérique / factuelle
- `period_start`, `period_end`, période imprimée ; current + previous periods calculés `_period`, `comparison_pair("week", today)`, `current`, `previous`
- `possible_causes`, intro `Causes possibles (à vérifier)`, **jamais cause prouvée** ; formulations `peut`, `vérifier`, `hypothèse`, `démontrée`, `mécaniquement`, `fait`, `estimation`, `inventé`
- `confidence`, `confidence_reason`, `_confidence`, niveau `élevée` / `moyenne` / `faible`, limites explicites `_confidence` ; `missing_data`, current/previous transaction counts
- `limits`, `base_limits`, données `confirmed`, pas bénéfice net, pas charges fixes, impôts, coûts complets, transferts internes, caisse théorique pas comptage physique, etc.
- `action`, `Action recommandée`, action concrète + prudente ; pas automatique + pas écriture + pas invention
- `format_fcfa`, `_money`, FCFA. **Tous les nombres des preuves sont calculés backend.**

Cas `cash_drop` / `cash_gap`: entrées, sorties, net, période précédente, `_cash_movement`, soldes négatifs `_negative_accounts`, `inflow`, `outflow`, `previous_inflow`, `previous_outflow`, `current.credit_sales`, `current.withdrawals`, sorties hausse, ventes à crédit, retraits, stock, fournisseurs, dépenses exceptionnelles, comptage réel. Solde théorique n'est pas comptage physique. Cash_gap ne suppose pas `declared - theoretical` si `cash_gap` absent ; `all_declared` vérifié.

Cas `expense_rise`: current vs previous `_expense_total`, `expenses`, `stock`, `supplier`, `_expense_categories`, top catégories, `previous_label`, exploitation vs stock vs fournisseur, achat stock pas perte en soi, paiement fournisseur timing, facture exceptionnelle, dates/pièces, reversal exclus.

Cas créances : `_open_receivable_rows`, `is_open_receivable`, `receivable_remaining`, `_overdue_rows`, `due_date`, `customer_name`, total open, overdue, `current.credit_sales`, `current.repayments`, relance top `_money`. Les inconsistent rows sont exclues du total + listés `data_quality` ; pas montant inventé. `overdue_receivables`, `receivables_accumulation`.

Cas activité : sales current vs previous, transactions count, `collected_sales`, `credit_sales`, ventes non enregistrées, période plus courte, jour férié, fermeture, demande, prévision non calculée.

Cas `data_quality`: `report.data_quality.missing`, `report.stock`, `margin`, `margin_note`, `margin_note`-related `missing_cost`, `margin_not_calculable`, `margin_available`, créances incohérentes, reasons, `format`. Suggestions `category`, `occurred_at`, `customer`, `due_date`, `payment`, cost, `purchase_price`, `price`, `source`, stock, confirmation source. Ne pas mettre placeholders zéro.

### Intégration `answer_business_intelligence`

- Fonction `answer_business_intelligence(db, business_id, text, today)` : diagnostic check `detect_diagnostic_kind(cleaned)` avant `detect_business_topic`.
- **Routage end-to-end** `_handle_turn` : diagnostic check avant `run_conversation_planner` ; réponse `answer_business_intelligence` si kind matché, commun web + WhatsApp ; non-diagnostic reste planificateur puis repli. Test `test_diagnostic_bypasses_llm_planner`.
- `detect_business_topic` existing `health`, `top_products`, `top_expenses`, `sales_trend`, `expenses_trend`, `receivables`, `stock`, `weekly_changes`, `cash_drop`, `data_quality`.
- `render` uses `BusinessDiagnostic.as_message`. Fallback descriptive `_answer_health`, `_answer_cash_drop`, `_answer_trend`, `_answer_top_expenses`, `_answer_top_products`, `_answer_receivables`, `_answer_stock`, `_answer_weekly_changes`, `_answer_data_quality`.
- Conversation tools read-only (`TOOL_SPECS`, 12 outils) : `get_sales_summary`, `get_expenses_summary`, `get_cash_flow`, `get_account_balances`, `get_receivables`, `get_top_products`, `get_top_expenses`, `compare_periods`, `get_stock_alerts`, `get_data_quality`, `get_cash_gap`, `get_business_health`. Pas outil inventé. `ConversationPlanner` max 4, confidence `conversation_planner_min_confidence` .55, read-only.
- Structured diagnostic check dans full tests, corpus 20.

### Context Engine + mémoire

Nouveau `business_context_service.py`, intégré `conversation_orchestrator.run_conversation_planner`, `ConversationPlanner._user_payload`, système.

**Bounded `business_context`:** `profile.name`, `profile.city`, `profile.sector`, `profile.currency`, `profile.timezone`, `products[].name`, `products[].unit`, max 5 produits actifs, `max_chars` total 1200, field limits name 120 / city 80 / sector 80 / currency 8 / timezone 60 / product 80 / unit 32, ordered products, shrink removing products then optional profile fields, no mid-string injection. `business_id` non inclus. Pas montant. Pas customer / supplier / phone / email / secrets / instructions exécutées. `_clean`, `_sanitize`. Context failure non bloquante.

**Payload planner** `locale`, `conversation_context`, `user_message`, `business_context`, contexte `_recent_context` ; conversation current `business_id`, channel, web/WhatsApp shared ; 8 messages ; 500 chars per message ; payload total max input 6000 ; `_catalog_json`, `TOOL_SPECS`, `catalog_for_prompt`. Budget partagé avec historique + `source_chars + 600`. Business id serveur `merchant_id`, not model.

**Mémoire** : PR #36 non intégrée. Ce n'est pas prétendre Business Memory active. Section commentaire prête pour `BusinessMemory` provisional/confirmed scoped + bornes après revue. Pilote kit l'indique.

---

## 4. Proactivité et voix

### Proactivité — déjà existante + tests finalisation

Source `app/services/whatsapp_proactive_engine.py`, `notification_service`, `notification_orchestrator`, `notification_worker`, `message_processor`.

- `collect_proactive_suggestions`, `format_proactive_suggestions`, `answer_whatsapp_proactive`, `notify_whatsapp_proactive`, `post_confirmation_suggestion`, `generate_scheduled_recaps`, `build_daily_recap`, `build_weekly_recap`, `build_daily_report`, `build_period_report`.
- Suggestions `low_stock`, `receivables`, `sales_drop`, `sales_trend`, `unusual_expenses`, `top_product`, `cash_gap`, `data_quality`, `daily_summary`, bilan jour / semaine / mensuel projet.
- `kind`, `title`, `body`, `category`, `priority`, `basis`, `facts`, `action_hint`. `fact`, `estimate`, `hypothesis`. Seuils `_UNUSUAL_EXPENSE_RATIO=1.3`, `_SALES_DROP_RATIO=.7` internes, pas inventés en réponse.
- **Consentement** `set_whatsapp_proactive_consent`, `get_whatsapp_proactive_consent`, `whatsapp_consent`, `whatsapp_consent_at`, canaux, `paused_until`, `quiet_hours`, `daily_report`, `weekly_report`, `monthly_report`, `in_app`, `voice`, `whatsapp`. Opt-in false default.
- **Notification** `create_notification`, `enqueue_deliveries`, `dedup_key`, `m9:kind:date`, `dedup`, replay returns existing id **sans créer de doublon** ; `notification` itself not financial write. `scheduled_for`, `priority`, `category`, `data`, `trace`, `facts`.
- **No-write + isolation + data grounding tests** `test_proactive_reliability_finalization`, `test_mission11`, `test_mission13`, `test_internal_whatsapp`, `test_business_intelligence`, `test_proactive`. No invented number.
- **État pilote** : infrastructure prête + simulated tests ; **WhatsApp réel `linked:false`, aucun envoi production, aucun consentement réel, aucune proactivité pilote mesurée**.

### Voix

Source `app/api/routes/assistant_voice.py`, `app/services/voice_turn_service.py`, `app/services/message_processor.py`, `LocalVoiceProvider`, transcription provider, web voice UI.

- Voice **même pipeline** `process_inbound_message`, `VOICE_CHANNEL`, `get_or_create_voice_conversation`, `resolve_business_id`, `require_business_access`. Pas de règle financière dupliquée.
- `VoiceTurnResponse`, `_CONFIRMATION_STATES`, `_CLARIFICATION_STATES`, `pending`, `confirmation`, `correction`, `cancellation`, `sale`, `transaction`, `reply`, `transcription`. Confirmation **voix non contournée**.
- `_transcribe_audio_message`, `TranscriptionProvider`, `transcription_max_bytes`, `transcription_max_duration_seconds`, `audio.read(max_bytes + 1)`, `_get_audio_bytes`, `_validate_media_url`, streaming checks, `audio_too_large`, `audio_empty`, `audio_invalid`, `transcription_unavailable`, `transcription_invalid`, `transcription_error`.
- **Idempotence** `claim_turn`, `complete_turn`, `reject_turn`, `mark_outcome_unknown`, `scoped_key(business_id,key)`, key pattern 8-100 safe chars, `IDEMPOTENCY_KEY_PATTERN`, `external_message_id`, `IDEMPOTENCY...`; states `claimed`, `replay`, `in_progress`, `outcome_unknown`, `rejected`, `processing`, `completed`, `outcome_unknown`; response memorized replay no re-execution ; conflict audio returns first ; same key other business doesn't collide ; retention 24h configurable `voice_turn_idempotency_retention_hours`, lock seconds ; no automatic retry after outcome unknown ; no auto retry which might double-write ; rejected before processing safe reuse.
- **Conversation locks**, `conversation_serialized`, `lock_instance`, transaction idempotency, confirmation `lock`, `accept`, `processing`, `confirm`, `cancel`, `correct`.
- `_CONFIRMED_CANCELLABLE_TYPES`, cancel sale etc. no-write test. `_transcribe_audio_message`, `_handle_turn`, `process_inbound_message`, `_handle_extraction_result`, `_handle_awaiting_confirmation`.
- **Tests** `test_voice_channel`, `test_voice_pending_decisions`, `test_voice_sale_decisions`, `test_lot3_voice_corrections`, `test_voice_intelligence_integration`, `test_phase3_task4_voice_transcription`, `test_phase_h_voice_assistant_finalization`, `test_voice_multi_turn_sale_draft_is_written_once`, voice multi-op, voice repeated operations, voice pending, voice correction. Subset **106 passed** + full **1558 passed**.
- **No real** audio provider / real merchant voice / real Lomé French accent / production STT/TTS tested. Which real transcription provider used in pilot remains a condition.

---

## 5. Corpus d'évaluation gelé et résultats mesurés

Corpus versionné `backend/app/tests/corpus/ai_finalization/`. Harnais `test_ai_finalization_corpus.py`, `test_ai_finalization_corpus_corrections.py`, `test_ai_finalization_corpus_diagnostics.py`, `test_ai_finalization_corpus_data_quality.py`, `test_advisor_structured_diagnostics.py`.

### 190 scénarios + tests unitaires

| Corpus | Nombre | Résultat local mesuré | Notes |
|---|---:|---:|---|
| Montants exacts | 50 | **50/50 = 100 %** | `_extract_amounts`, exact liste, French + numeric + scale + k + letters + mixed |
| Scénarios financiers | 50 | **50/50 = 100 %** | type + amount + optional payment/category/customer/supplier/transfer/date/clarification ; single op |
| Multi-opérations | 30 | **30/30 = 100 %** | N ops, order, type, amount, payment, category, customer, date, `needs_clarification`, no drop/no duplicate |
| Corrections | 20 | **20/20 = 100 %** | montant, catégorie, type, paiement, client, opération N, forms, invalid unchanged ; no `Transaction` ; only target changed |
| Diagnostic | 20 | **20/20 = 100 %** | kind + `Période`, `Observation`, `Preuves`, `Causes possibles`, `Confiance`, `Limites`, `Action`, `à vérifier`, no `bénéfice certain` |
| Données manquantes / incohérentes | 20 | **20/20 = 100 %** | 12 extraction + 8 DB ; missing, invalid, negative, ambiguous, `settled`, `open`, `partial`, `unknown`, reversals, reconciliation isolation |
| **Total listés** | **190** | **190/190 = 100 % synthetic** | **Pas résultat pilote réel.** |

**Seuils mission comparés :** montants exacts `≥95%` : atteint 100% **synthetic** ; multi-op `≥90%` : atteint 100% **synthetic** ; réussite globale `≥90%` : atteint 100% **synthetic** ; diagnostic traçabilité `100%` : atteint 100% **synthetic**. **Pilote réel `non mesuré`.**

**Commande corpus** `cd backend && python -m pytest -o addopts='' -q app/tests/test_ai_finalization_corpus.py ...` ; full test `app/tests`.

**Full backend suite finalisation : `1558 passed`, `19 skipped`, `0 failed`, `2870 warnings`, durée `493.97s`.** Warnings principalement deprecations FastAPI/Starlette/SQLAlchemy + logs tests ; aucun échec. Run final exécuté après les modifications ; `git diff --check`. No claim `ruff` (non installé). No claim frontend tests (aucun changement frontend). Note de verification intermédiaire : un run précédent avait mis en évidence `test_assistant_answers_balance_and_why_questions` ; cause corrigée par ajout des `Décaissements`, puis run complet rejoué vert.

Tests P0 spécifiques + PR36 + proactive + voice + AI budgets + diagnostic inclus.

---

## 6. Coûts IA, budgets et observabilité

### Ce qui est implémenté

- `AIUsageRecord`, `AIBudget`, `AIBudgetReservation`, `AIPrice`, `AIQuota`.
- `app/services/ai_budget_service.py`, `ai_usage_service`, `admin_ai_usage_service`, `ai_budget` reservations ; `app/services/ai_gateway`.
- `set_budget`, `reserve_budget`, `regularize_budget`, `release_budget`, `consume_budget`, `_carried_budget`, `_attach_reservation`, `_period`.
- Budgets **monthly**, period `quota_period_bounds`, `merchant_id`, `business_id`, `feature`, `scope_type`, `limit_amount`, `used_amount`, `reserved_amount`, `remaining`, `currency`, reservation `reserved` / `regularized` / `released` / `expired`, `amount_reserved`, `amount`, `idempotency`.
- `AIBudgetExceeded`, `AIBudgetCurrencyMismatch`. `AI_GATEWAY_ALLOWED_MODELS`, `resolve_model`, `execute_http_call`, `provider`, `model`, `feature`, `call_type`, `correlation_id`, `source_message_id`, `merge`, `quotas`, `usage`.
- Feature `conversation_plan`, `answer_compose`, `understand_message`, `extract_sale`, `transcribe_audio`, `financial_analysis`, etc. **Référencer seulement contracts réels.**
- Calls bounded context Engine ; conversation history bounded ; output tokens `conversation_planner_max_output_tokens`; retry answer composer **une retentative** (donc coût possible mesuré si provider actif) ; short responses template fallback.
- `docs/AI_BUDGETS_VALIDATION.md`, `docs/M5_01_COMPARATIF_COUTS_IA.md`, `docs/M5_01_DECISIONS_TECHNIQUES.md`, `docs/AI_IO_ARCHITECTURE.md`.

### Preuves tests

- `test_ai_budgets`, `test_ai_usage_service`, `test_admin_ai_usage` : **73 passed + 2 skipped** locaux ciblés ; inclus full suite.
- Reservation idempotente ; no double `regularize` / `release` / `consume` ; rollback retry ; budgets scope ; period ; cap ; currency ; not zero implicit.
- **Aucun appel provider payant.**

### État de coûts pilote réel : **non mesuré / non disponible**

- `AI_GATEWAY_ALLOWED_MODELS` vide ; provider `none` ; `AI_PRICES` / `ai_prices` **aucune ligne configurée** localement.
- `estimate_cost` renvoie `(None, None)` ; `cost_estimate=None` / `unavailable` / `non mesuré`, **pas zéro**.
- Aucun prix officiel par token/STT/TTS ajouté ; aucun facture consultée ; aucun coût réel provider ; aucun tarif inventé.
- **Caps pilote à fixer** : budget global + par commerce + feature + hard stop + currency + period + model allowlist + prix réels ; vérifier `AIBudgetExceeded`, restitution reservation, `budget_exceeded`, coût `unavailable`, retries, coût par opération / question / voix / diagnostic / merchant.
- **Modèle verification** principal + secondaire conservés ; évaluation comparative Claude Haiku 5.5 vs Gemini 3.8 Flash **non réalisée** faute provider autorisé / prix / consentement / pilote ; pas conclusion qualité réelle.

---

## 7. Sauvegarde / restauration / opération

### Vérification technique exécutée

- Scripts `backend/scripts/backup_database.py`, `verify_backup.py`.
- `pg_dump`, custom dump, SHA256, `.sha256`, `pg_restore`, `_normalize`, `_tables`, `_fingerprint`, `alembic_version`.
- Environnement test isolé `/tmp/opencode` **PostgreSQL 18.7 temporaire**, cluster trust local, source + target vides `bizsense`, `bizsense_restore` ; **pas production**.
- `alembic upgrade head` base test : revision `0037_product_image_url`. Migrations `0001`...`0037`, PR36 `0037_business_memory_facts` **non incluse**.
- Insertion test synthétique `users` + `businesses` (`P__` sémantique, non pilote réel) ; backup `status=ok`, `bytes`, `sha256`, timestamp.
- Verify output **`"status": "ok"`**, `sha256: ok`, `alembic_version`, **`tables_compared`: 45**, tables all `match:true` ; `businesses` 1 ; `users` 1 ; rest 0 ; total source content = restauré. `tables_compared` exclut `alembic_version`.
- Cluster arrêté. Temporary backup not encrypted production artifact.

### Ce qui **reste faible / non vérifié** (bloque readiness pilote)

1. **Destination chiffrée hors site** non choisie ; backup local / GitHub artifact non suffisant.
2. **Retention / RPO / RTO / monitoring sauvegarde absente** non mesurés.
3. **Restauration base réellement utilisée** non testée ; test PG18 isolated + pg_dump 18 + synthetic DB, **pas PostgreSQL 16 production**, pas PostgreSQL production, pas tables réelles. Docs projet mentionnent PG16 ; test actuel PG18 ne remplace pas.
4. Roles/globals, secrets coffre, code/image, frontend backup, WhatsApp templates ; audit logs ; backup full restore + migration production **non exécutés**.
5. **Anomalie sauvegarde = blocage** ; aucun `READY`.

**Condition d'ouverture pilote** : backup chiffré offsite + restauration testée base réellement utilisée + monitoring + runbook + retention + responsable + incident, sans secrets ni données pilote dans dépôt.

---

## 8. PR #36 Business Memory — revue read-only

Rapport détaillé `docs/audit/BUSINESS_MEMORY_PR36_AUDIT.md`.

- PR #36 `audit/business-memory`, commit `ab28573`, ouverte, **non fusionnée**.
- Base PR `2e6d83c`, current `origin/dev` `cb57aa2`, branche `feat/ai-finalization`.
- 13 fichiers, +2660 / -9 sur base PR. `BusinessMemoryFact`, `business_memory_service`, migration `0037_business_memory_facts`, planner + `memory_block`, message processor `capture_stated_facts`, `assistant_insights`, `sale_conversation_service`, tests + docs.
- **Tests isolés PR36 `16 passed`.** Pas full regression rebase.
- **Non active** sur branche mission. Context Engine local ne dépend pas PR36.
- **Safe found** : `business_id`, scoped reads/writes, `_check_subject_owner`, source discipline, no financial writes, `provisional` / `confirmed` / `superseded` / `expired`, `active_key`, `supersedes_id`, `record_fact`, `confirm_fact`, `verify_fact`, `forget`, `retention`, `expires_at`, corrections, idempotence, concurrency, bounded memory, no secrets filters, no instructions authority.
- **F1 migration conflict** : current `0037_product_image_url` + PR `0037_business_memory_facts`. Renumber `0038_business_memory_facts`, `down_revision="0037_product_image_url"`, rebase + `alembic heads`.
- **F2 old base** : raw `origin/dev..PR` contient reverts unrelated ; ne pas appliquer ; diff scope 13 ; full tests.
- **F3 unverified refs** : `source_message_id`, `source_transaction_id`, `created_by_user_id`, `product.preferred_supplier.value.supplier_id` appartenance `business_id` à prouver.
- **F4 sensitive data** : `_SENSITIVE_SUBSTRINGS` incomplet phone/email/address/identity/contact etc. ; no policy explicit.
- **F5 injection formatting** : newline/label/value/source injection ; sanitize / JSON / test.
- **F6 numeric grounding** : `memory_text` extends `_reply_numbers_are_grounded` ; provisional vs confirmed + backend calc + labels.
- **F7 D1/D4/D5 + retention** ; **F8 Context Engine duplication / budget** ; **F9 confirmation semantic for non-financial memory capture**.
- **Conditions d'intégration** listées ; **pas fusion automatique** ; human review + backup + policy + security + test.

---

## 9. Pilote fermé Lomé — kit préparé, pilote non lancé

Dossier `docs/pilot-lome-10-15/`.

1. `PILOT_DESCRIPTION.md` — pilote **10 à 15 commerçants volontaires à Lomé**, 2-4 semaines, fermé, périmètre / hors périmètre, conditions d'arrêt, no production, no contact, no payment, no real data.
2. `SELECTION_CRITERIA.md` — inclusion / exclusion, 3+ ops/jour, WhatsApp/web, carnet comparaison, consentement, commerce simple, disponible ; exclusions complexité, sensible, absence source. Codes P01-P15 hors dépôt.
3. `ONBOARDING.md` — session J1 accompagnée 45-60min, compte séparé, synthétiques, vente, dépense, crédit, remboursement, montants, multi-op, confirmation `1` / `2` / `3`, correction `montant`, `catégorie`, `moyen`, `opération N`, diagnostic, voix/proactivité opt-in, source.
4. `USER_GUIDE.md` — sales / expenses / stock / supplier / credit / repayment ; `30 mille`, `30 000`, `1,5 million`, `2,5k`, `trente mille` ; multi-op mission ; clarification ; correction ; reversal ; consultation ; diagnostic ; proactivité ; voix ; troubleshooting.
5. `QUESTIONNAIRE.md` — pré-pilote, J1, J7, J14/J28, exactness, corrections, diagnostic, données, voice/proactivity, coûts, backup, satisfaction ; numérateur / dénominateur ; `NR` ; no private data.
6. `SUPPORT.md` — rôles, sécurisé, P0/P1/P2, critère d'arrêt, reproduction, `linked`, voix `outcome_unknown`, confidentialité, incident.
7. `DATA_POLICY.md` — données, finalités, minimisation, consentement, destinataires, source, Context Engine exact fields, LLM, budgets, voice, proactivity, `business_id`, retention, droits, sécurité, backup, DPA, Lomé/Togo ; **to validate, no invented retention**.
8. `INDICATEURS.md` — measurable targets + automated results + pilot measurement + source + cadence + costs + readiness ; no inflated claims.
9. `LINKEDIN_POST.md` — **brouillon non publié**, variante principale / courte / post-pilote ; recruit 10-15 Lomé ; confirmation ; no invented ; no real testimonial ; no pressure.
10. `VIDEO_SCRIPT.md` — **90s + 45s**, scenes, voiceover, screen text, synthetic, confirmation `1`, multi-op correction, diagnostic, voice/proactivity, no claims.

**Pilote conditions additionnelles :** revue humaine, branch commit review, staging, pilot environnement, consent, data policy, support owner, retention, backups, AI model allowlist + real pricing + caps + actual usage, Bot `linked`, real transcription, WhatsApp permissions, D1/D4/D5 arbitrage, D4 cost policy, D1 nomenclature, D5 date semantics, PR36 decision, verify no unresolved anomaly.

---

## 10. Ambiguïtés métier et limites honnêtes

### Non arbitré

- **D1, D4, D5** explicitement **non tranchés** ; aucune convention comptable / nomenclature / sémantique date inventée. Requiert humain.
- **Conventions `SYSCOHADA`, écritures comptables, fiscal, juridique** non ajoutées. Pas conseil normatif.
- `price_ambiguous` reste clarification ; no guess unit vs total.
- Détection `find_word_amounts`, parsing French robuste mais pas reconnaissance STT réelle / accents Lomé prouvée.
- Types non supportés / langues Mina / Éwé non validées. Français principal ; anglais pas garanti.
- `margin` / bénéfice net non présenté si coûts absents ; no invented `sales_drop` cause.
- `Cash_gap`, `declared`, `theoretical`, `opening_balance`, `current_balance`, `reversal`, `correction`, `outstanding_amount`, `original_amount`, `settled`, `partially_paid`, `partial`, `settled_with_positive_outstanding` convention snapshots testée mais convention comptable D1/D4/D5 non arbitrée.
- **Pas claim écart source réel sans réconciliation commerce.**
- Pilot real **non commencé**, pas données Lomé réelles, pas mesure satisfaction / adoption / erreurs réelles / renouvellement.
- **Production non redeployed**, `origin/dev` production base not deployed from previous missions ; no production migration ; no secrets ; no production testing.
- Backend Render production non redéployé ; frontend production non vérifié ; no staging proof beyond tests.
- Bot WhatsApp **`linked:false`** ; no WhatsApp field test ; no Meta / Baileys reconfiguration.
- Real LLM **non appelé** ; `AI_GATEWAY_ALLOWED_MODELS` empty ; no model eval ; no real cost ; no real transcription.
- Business Memory **PR36 open** ; not merged.
- Backup **operational** weakness remains.
- No anomaly claim `none` beyond tested scope. **Final `NOT READY`.**

### Bugs trouvés + corrigés pendant finalisation

1. `30 mille` mal lu `1000` / `30` / `3000` etc. -> tokenizer + scale.
2. `1,5 million`, `2,5k`, `0,5 million`, numeric comma in `_split_operations`.
3. `1,5 million` / `2,5k` corrections `montant...` **partial numeric match -> wrong amount** ; rewrite `_extract_correction_amount`.
4. `1,250,000`, `1 250 000`, `30,000`, `30.000`, `12.500`, `2,500`, `2,5k`, French forms.
5. multi-op perte / double split `payé total`, `acheté N sacs`, transport, dette, stock, apport, etc.
6. `_handle_new_sale_attempt` intercepte multi-op ; bypass.
7. Owner contribution requalified sale ; type refine restricted.
8. Stock purchase detection `acheté N sacs`.
9. `customer_repayment` `m'a remis ... sur sa dette`, customer name.
10. shared date propagation.
11. P0-1 source / settled / legacy / inconsistent.
12. P0-2 reversals undercount / overcount all relevant.
13. `repayments_total`, `repayments_count`, `history`, `unlinked`.
14. `_receivables_summary` naive/aware SQLite.
15. Diagnostic absent ; structured.
16. Context Engine absent ; bounded.
17. Real correction amount bugs incl `montant 1,5 million`, `montant 2,5k`.

No claim no remaining bugs; full suite doesn't replace pilot.

---

## 11. Diff produit + livrables

### Code

- `backend/app/services/french_numbers.py`
- `backend/app/services/transaction_extraction.py`
- `backend/app/services/message_processor.py` (commit `9913df8`)
- `backend/app/services/confirmation_service.py`
- `backend/app/services/activity_aggregator.py` (commit `9913df8`)
- `backend/app/services/financial_snapshot_service.py` (commit `9913df8`)
- `backend/app/services/business_advisor.py`
- `backend/app/services/assistant_insights.py` (commit `9913df8`)
- `backend/app/services/business_intelligence_service.py`
- `backend/app/services/conversation_tools.py` (commit `9913df8`)
- `backend/app/services/business_reasoning_service.py`
- `backend/app/services/business_context_service.py`
- `backend/app/services/conversation_planner.py`
- `backend/app/services/conversation_orchestrator.py`
- `backend/app/services/receivable_rules.py` P0-1 base / verified
- `backend/app/services/receivable_service`, `stock`, sales etc not modified unless noted.

### Tests + corpus

- `backend/app/tests/test_amount_and_multi_operation_reliability.py`
- `test_p0_1_receivables_consistency.py`, `test_p0_2_reversal_signs.py`
- `test_advisor_structured_diagnostics.py`
- `test_ai_finalization_corpus*.py`
- `corpus/ai_finalization/amounts.json`
- `corpus/ai_finalization/financial_scenarios.json`
- `corpus/ai_finalization/multi_operations.json`
- `corpus/ai_finalization/corrections.json`
- `corpus/ai_finalization/diagnostics.json`
- `corpus/ai_finalization/data_quality.json`
- `test_business_context_engine.py`, `test_proactive_reliability_finalization.py`, voice/proactivity/budget tests run.

### Docs

- Original `docs/BIZSENSE_INTELLIGENCE_AUDIT.md`
- `docs/BIZSENSE_INTELLIGENCE_ARCHITECTURE.md`
- `docs/BIZSENSE_INTELLIGENCE_ROADMAP.md`
- `docs/BIZSENSE_INTELLIGENCE_IMPLEMENTATION_PLAN.md`
- `docs/audit/BUSINESS_MEMORY_PR36_AUDIT.md`
- `docs/pilot-lome-10-15/*`
- `docs/BIZSENSE_AI_FINALIZATION_REPORT.md` (ce rapport)
- Reports financiers `BIZSENSE_FINANCIAL_CONSISTENCY_PLAN.md`, `BIZSENSE_FINANCIAL_DECISIONS.md`, `BIZSENSE_ADVISOR_AUDIT.md`, `SYSCOHADA_PHASE1_FINAL.md` **toujours introuvables sur refs consultés**.
- `docs/BACKUP_AND_RESTORE.md`, `docs/AI_BUDGETS_VALIDATION.md`, `docs/BUSINESS_MEMORY*` sur PR36 non fusionnée, pas docs branche.

---

## 12. Recommandation / conditions `READY FOR CLOSED PILOT`

**Ne pas ouvrir.** Pour pouvoir déclarer `READY FOR CLOSED PILOT`, il faut :

1. **Finance** : revue humaine + full tests + pilote échantillon + écart zéro + reconciliation source + no unresolved critical ; seuils pilote mesurés ; montants / multi / corrections / diagnostic rates vérifiés ; no unconfirmed write ; no inter-tenant.
2. **Ambiguïtés** : D1/D4/D5 + liste restante tranchée humain ; no silent convention.
3. **Mémoire** : PR36 findings F1-F9 + rebase + migration + full tests + policy ou explicit non-use ; no automatic merge.
4. **Contexte** : retention + consent + data policy + personnel + DPA + revue injection + minimisation + pilot verification.
5. **Sécurité** : audit externe si disponible + logs + access + secrets + incident + retention + test.
6. **Sauvegarde** : offsite encrypted + restauration base utilisée + monitoring + test + runbook.
7. **IA** : allowlist + modèle + prix + budgets + usage + actual cost + hard caps + no invented + evaluation + fallback + staging ; models unchanged.
8. **Pilot** : responsable + support + onboarding + kit + consent + merchants + réconciliation + critère d'arrêt + rollback.
9. **Canaux** : Bot WhatsApp `linked` ; web + WhatsApp + voice/proactive tests ; no production deploy unless separately authorized ; production smoke.
10. **Production** : environnement + migration runbook + backup + restore + rollback + responsable + **autorisation humaine séparée**.

**Résultat final : `NOT READY FOR CLOSED PILOT`, préparation technique + pilote documenté, human gate + pilote réel + conditions opérationnelles encore requis.**
