# Tester le moteur conversationnel

## 1. Commandes

Depuis `backend/` (venv du projet à adapter) :

```bash
PYTHONPATH=. python -m pytest app/tests/test_lot3_voice_corrections.py -o addopts= -q
PYTHONPATH=. python -m pytest app/tests/test_phase2_confirmation.py app/tests/test_phase1_simulation.py -o addopts= -q
PYTHONPATH=. python -m pytest app/tests/test_internal_whatsapp.py -o addopts= -q
```

Gateway TypeScript (depuis `services/whatsapp-gateway/`) :

```bash
npm test
npm run typecheck
```

Frontend seulement si des interfaces sont touchées : `npm test` et `npm run build` à la racine.

Toujours vérifier `git diff --check` sur les fichiers touchés.
Ne jamais présenter un résultat SQLite comme une validation PostgreSQL : les verrous `FOR UPDATE` et la concurrence réelle exigent PostgreSQL. Commande (cluster local isolé, PostgreSQL 16+) :

```bash
BIZSENSE_TEST_POSTGRES_URL="postgresql+psycopg://postgres@localhost:5432/bizsense_test" \
  python -m pytest app/tests/test_pg_financial_concurrency.py -o addopts= -q
```

Sans cette variable, les 11 tests sont *skipped* : les compter comme **non exécutés**, jamais comme réussis. Exécutés sur PostgreSQL 18 local : **11 passed** (lot FIN-1).

## 2. Principes

- **Caractérisation d’abord** : avant un refactoring, lancer les tests de la zone et les garder verts pendant/après. Ne jamais supprimer un test pour faire passer la suite.
- **RED → GREEN** pour les correctifs : le test échoue pour la bonne raison (comportement constaté), puis passe après le correctif minimal.
- **Spy sur les primitives** : les verrous DB sont invisibles sous SQLite (refresh simple) ; on teste leur présence en espionnant `lock_instance` (cf. `test_apply_correction_locks_pending_row`, `test_sale_clarification_answer_locks_pending`, `test_cancellation_confirmation_locks_pending`), et la sémantique `FOR UPDATE` se valide sur PostgreSQL.
- **Aucun appel réseau réel** : providers simulés (`SimulatedSaleExtractionProvider`, `SimulatedTranscriptionProvider`, `LocalVoiceProvider`), pas de LLM ni de STT réels dans les tests.

## 3. Scénarios minimums — couverture actuelle

| # | Scénario | Test(s) de référence | Moteur |
|---|---|---|---|
| 1 | Vente espèces | `test_phase1_simulation` (aperçu + « 1 »), `test_phase2_confirmation` | API simulée + services |
| 2 | Vente Mobile Money | `test_phase3_task8_sale_conversation`, `test_mission12_whatsapp_payment_clarity` | API simulée |
| 3 | Dépense | `test_lot3_voice_corrections::test_fait_une_depense_is_expense_not_sale`, `test_phase2_extraction` | Déterministe |
| 4 | Vente à crédit | `test_full_credit_sale`, `test_credit_sale_asks_customer_then_resolves` (task8) | API simulée |
| 5 | Remboursement client | `test_p0_1_receivables_consistency`, `test_lot8_repayment_preview`, `test_repayment_not_sale` (lot3) | Services + déterministe |
| 6 | Transfert entre comptes | `test_phase2_financial_rules`, `test_phase4_p0_accounts` | Règles + services |
| 7 | Plusieurs phrases / opérations | `test_amount_and_multi_operation_reliability`, `test_contradictory_expense_and_sale_split_into_two_operations` (lot3) | Déterministe |
| 8 | Montant ambigu | `test_transcript_three_sentences_never_misclassifies_silently` (lot3) : clarification, jamais de classement silencieux | Déterministe |
| 9 | Client non identifié / ambigu | `test_customer_sentence_answer_merges_canonically_once`, `test_ambiguous_customer_answers_are_not_invented`, `test_customer_choice_invalid_answers_do_not_guess` | Fusion + vente |
| 10 | Clarification → confirmation | `test_voice_pending_decisions`, `test_corriger…` (phase2), clarifications task8 | API simulée |
| 11 | Confirmation répétée | `test_repeated_confirmation_no_duplicate` (phase2), `test_confirm_button_confirms_once_and_double_click_writes_nothing_more` (phase1) | Services + SQLite |
| 12 | Annulation | `test_cancel_pending_*` (phase2), `test_cancellation_confirmation_locks_pending` (phase1), `test_p0_2_reversal_signs` | Services |
| 13 | Correction d’opération | `test_correction_updates_preview` (phase2), `test_lot2_financial_corrections`, `test_phase6_transaction_correction` | Services |
| 14 | Message vocal transcrit | `test_phase3_task4_voice_transcription`, `test_transcription_fallback`, `test_voice_pending_decisions` | STT simulé |
| 15 | Deux confirmations concurrentes | `test_pg_financial_concurrency` (**PostgreSQL requis** ; sous SQLite le verrou est un refresh simple — ne pas conclure) | PostgreSQL |

## 4. Isolation multi-commerce

Les tests d’isolation (`business_id`) vivent dans les suites de périmètre (`test_mvp_perimeter_realignment.py`, `test_phase16_multi_tenant_isolation.py`, `test_p0_1_receivables_consistency.py`). Tout nouveau parcours doit prouver qu’un identifiant (pending, client, compte) d’un commerce ne peut pas être utilisé par un autre : boutons liés au pending actif, `source_message_id` par conversation, requêtes toujours filtrées `business_id`.
