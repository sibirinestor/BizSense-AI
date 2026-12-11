# Contribuer au moteur conversationnel BizSense AI

Complète `BOT_ARCHITECTURE.md` (vue d’ensemble) et `BOT_FINANCIAL_RULES.md` (règles métier).
Objectif : savoir **quel fichier modifier** pour une tâche donnée, sans relire les 3 300 lignes de `message_processor.py`.

## 1. Où modifier quoi

| Tâche | Fichier principal | Tests de référence |
|---|---|---|
| Nouvelle route / nouveau canal d’entrée | `backend/app/api/routes/` (modèle : `internal_whatsapp.py`, `_execute_turn`) | `test_internal_whatsapp.py`, tests du canal |
| Normalisation d’une réponse courte (1/2/3, synonyms) | `message_processor.py` (`_short_answer_token`, `_is_confirmation`, …) | `test_phase2_confirmation.py`, `test_voice_pending_decisions.py` |
| Boutons, ids `menu:*` / `confirm:*` | `backend/app/services/interactive_buttons.py` (contrat) ; dispatch dans `message_processor.py` | `test_phase1_simulation.py` (boutons namespacés, legacy rejeté) |
| Extraction déterministe (montants, types, client) | `backend/app/services/transaction_extraction.py` | `test_lot3_voice_corrections.py`, `test_amount_and_multi_operation_reliability.py` |
| Extraction vente LLM / sémantique prix-paiement | `backend/app/ai/sale_extraction.py` + recalcul backend dans `message_processor.py` (`_handle_new_sale_attempt`) | `test_phase3_task8_sale_conversation.py`, `test_ai_gateway.py` |
| Clarification transaction | `message_processor.py` (`_handle_clarification`, `_merge_clarification_answer`, `_append_precision`) | `test_lot3_voice_corrections.py`, `test_voice_pending_decisions.py` |
| Clarification/correction vente | `backend/app/services/sale_conversation_service.py` | `test_phase3_task8_sale_conversation.py`, `test_phase3_task8b_free_product_clarifications.py` |
| Confirmation, correction, annulation (pending) | `backend/app/services/confirmation_service.py` (`confirm_pending`, `apply_correction`, `cancel_pending`) | `test_phase2_confirmation.py`, `test_lot2_financial_corrections.py` |
| Écriture vente / stock | `sale_service.py`, `stock_service.py` | `test_phase3_task7_sales.py`, `test_phase3_task6_catalog.py` |
| Remboursement direct | `receivable_service.py` (`repay_receivable`) | `test_p0_1_receivables_consistency.py` |
| Correction/annulation d’une transaction confirmée | `transaction_service.py` (`correct_transaction`, `cancel_transaction`) | `test_phase6_transaction_correction.py`, `test_p0_2_reversal_signs.py` |
| Transcription audio | `backend/app/transcription/` + branche audio de `process_inbound_message` | `test_phase3_task4_voice_transcription.py`, `test_transcription_fallback.py` |
| Réponses / menus / aperçus | `message_processor.py` (`_reply`, `_reply_with_buttons`, `_send_menu`, `build_preview_message`) | `test_phase1_simulation.py`, `test_mvp_perimeter_realignment.py` |

Avant de toucher un fichier : `git status -- <fichier>` et `git diff -- <fichier>`.
Si le fichier contient des modifications préexistantes non commitées, **ne pas y mélanger vos hunks** :
travaillez sur une zone distincte et vérifiable par hunk, ou arrêtez-vous et documentez le conflit.

## 2. Ajouter une intention

1. **Déterminisme d’abord** : la plupart des intentions passent par des motifs courts dans `message_processor.py` (menus, small-talk, confirmations) ou par l’extraction déterministe. Vérifier qu’un motif existant ne couvre pas déjà le cas (`_MENU_ONLY_RE`, raccourcis, etc.).
2. **Extraction** : si l’intention produit une opération, elle doit aboutir à une proposition (`TransactionOperationDraft` ou brouillon de vente), jamais à une écriture directe.
3. **Champs manquants** : passer par la clarification (`needs_clarification` + question), pas par une valeur devinée. Une réponse ambiguë (« le même client », pronom sans antécédent résolvable) ne doit pas devenir un nom inventé.
4. **Confirmation** : aperçu + boutons liés au pending (`interactive_buttons.py`) ; le texte complet reste le repli.
5. **Tests** : au minimum un cas heureux, un cas ambigu (clarification), un cas invalide-puis-confirmation, et la preuve qu’aucune écriture n’a lieu avant confirmation.

## 3. Ajouter un canal d’entrée

1. Construire un `SimulatedInboundMessage` (contrat commun : `from_number`, `external_message_id` unique et stable, `text` ou audio).
2. Choisir un provider de réponse : collecteur (canal qui envoie lui-même, modèle `CollectorProvider`/`LocalVoiceProvider`) ou provider réel (`WhatsAppCloudProvider`).
3. Prendre le verrou `conversation_serialized(f"{canal}:{business_id}:{expéditeur}")` **dans la route** : `process_inbound_message` ne sérialise pas lui-même.
4. Fournir un `external_message_id` idempotent : la déduplication inbound (unique par conversation) en dépend.
5. Retourner les messages produits sans les envoyer si le canal les collecte (pattern gateway Baileys), ou les envoyer via le provider (pattern webhook Meta).
6. Tester : message normal, doublon (même `external_message_id`), expéditeur d’un autre commerce.

## 4. Règles non négociables

- Aucune écriture financière sans confirmation explicite ; jamais annoncer « enregistré » avant le succès backend.
- Toute écriture nouvelle = clé d’idempotence + contrainte unique + `business_id`.
- Le LLM propose et explique ; le déterministe et les services backend calculent et écrivent.
- Un refactoring passe les tests de la zone **avant** modification (caractérisation), puis après — sans supprimer de test.
- Pas de changement de modèle/provider/migration dans un lot de refactoring.
