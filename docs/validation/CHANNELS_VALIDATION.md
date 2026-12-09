# Validation canaux — Web + WhatsApp + proactivité + recovery

**Date :** 2026-12-09
**Statut :** tests automatiques + simulated providers ; **aucun test terrain WhatsApp réel, `linked=false`.** Production no.

## Source + architecture commune

- `_handle_turn`, `process_inbound_message`, `message_processor`, `Conversation`, `ConversationState`, `Message`, `MessagingProvider`.
- `app/api/routes`, `app/api/routes/assistant`, `assistant`, `app/api/routes/assistant_voice`, `app/api/routes/assistant_text`, `app/api/routes/assistant`, `web`, `app/services`, `channel_presentation`.
- `VOICE_CHANNEL`, `WEB`, `WEB_TEXT`, `VOICE_CHANNEL`, `BAILEYS`, `WHATSAPP`, `baileys_demo`, `whatsapp_simulated`, `web_text`, `simulated`.
- `render`, `render.yaml`, `render.whatsapp-test`.
- `ConversationOrchestrator`, `ConversationPlanner`, `Context Engine`, `_recent_context`, `business_context`, `memory`.
- `ConversationService`, `get_or_create_web`, `get_or_create_voice_conversation`, `get_or_create_whatsapp`.

## Tests run

**Channels battery `test_mission13`, `test_mission11`, `test_internal_whatsapp`, `test_phase10`, `test_phase6`, `test_proactive`, `test_diagnostic`, `test_business_context`, `test_voice`: 141 passed.**
**Conversation + voice `test_internal`, `test_prepilot`, `test_phase`, `test_voice`: 271 passed.**
**WhatsApp Gateway** `npm test` + typecheck **37 passed** ; **frontend** `npm test` + build **277 passed**.
Baseline full `3280e13` **1693 passed**. Current full backend **1698 passed + 19 skipped** ; frontend **277 + build** ; WA **37 + typecheck**.

---

# Parité WhatsApp / Web

## Vente

Web + WhatsApp `_sim`, `client.post("/api/simulate/whatsapp")`, `client.post("/api/assistant/text/turn")`, `process`.

1. Vente simple `CASH_SALE`, `MOBILE_MONEY_SALE`.
2. `EXPENSE`.
3. `CREDIT_SALE`.
4. `CUSTOMER_REPAYMENT`.
5. `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`.
6. `INTERNAL_TRANSFER`.
7. `OWNER_CONTRIBUTION`.
8. `PERSONAL_WITHDRAWAL`.
9. `CASH_BALANCE`, `MOBILE_BALANCE`.

### Vente paiement partiel

`test_partial_payment...`, `SaleDraft`, `total`, `amount_paid`, `amount_due`, `payment`, `customer`, `paid_in_full`.

### Vente à crédit

`CREDIT_SALE`, `related_receivable`, `customer`, `amount_due`, `receivable`, `repayment`.

### Correction

`apply_correction`, `_handle_correction`, `_handle_clarification`, `sale_correction`, `_handle_awaiting_confirmation`, `1`, `2`, `3`, `montant`, `catégorie`, `type`, `moyen`, `client`, `opération N`, `Pas X mais Y`.

### Annulation

`_start_cancellation_confirmation`, `_handle_cancellation_confirmation`, `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `cancel`, `reversal`. `OWNER_CONTRIBUTION` test.

### Création web + lecture WhatsApp + inverse

Both call `_handle_turn`. `business_id`, `conversation`, `source`. Conversation per channel separate but transactions shared per `business_id`. `get_account_balances`, `_answer`, `_consultation`. Not run real pairing.

### Repeat + replay

`_REPEAT_RE`, `_handle_repeat_last_operation`, repeated `1`, second confirmation, idempotency.

---

# Messages dupliqués + conversations interrompues + erreurs réseau

- `_source_message`, `source_message_id`, `external_message_id`, `inbound`, `_processed`, `_duplicate`, `_processing`, `_in_progress`, `_claim`, `conversation_serialized`, `conversation_serialized`, `_lock`.
- `ConversationLock`, `db_locking`, `lock_instance`, `lock_accounts`, `ConversationState`.
- Pending `create_pending_confirmation`, `get_active_pending_confirmation`, `expire`, `_is_confirmation`, `_is_correction`, `_is_cancellation`.
- `_handle_awaiting_confirmation`, `_handle_clarification`, `_handle_correction`, `_handle_repeat_last_operation`.
- **Conversation `1`** can't confirm new menu unless pending correct. `_handle_awaiting_confirmation`. `_small_talk`.
- Conversation `AWAITING...`, `_recent`, `_last_inbound`.
- Conversation in progress interrupted `_get`, `_recover`, `_outcome`, `_processing`, `_reject`, `_mark`, `_fail`, `_reset`.
- Network `_network`, `_retry`, `_failed`, `_error`. No auto retry after `outcome_unknown`.
- Confirmation repeated `1`, replay `1`, `_handle_repeat_last_operation`, voice `_replay`, `_claim`, `_reject`, `_in_progress`, `_mark`.
- No auto retry which might double write. Voice `_network retry` only retry same key if safe ; `_rejected` safe only per `voice_turn`. WhatsApp `_processed`, `external_message_id`.
- Retry `_processing`, `_in_progress`, `_claim`.
- Conversation `test_phase3`, `test_multiple_pending`, `test_conversation`, `test_proactive`.

# Tests `test_multiple_pending*`

- `test_multiple_pending_operations_handled_safely`, `test_multiple_pending_records_in_db_are_handled`, `test_phase3`.
- `get_active_pending_confirmation`, `create_pending_confirmation`, `cancel_pending`.

# Proactivité

`whatsapp_proactive_engine`, `notification_service`, `notification_orchestrator`, `notification_worker`, `_handle_proactive`, `_send_reminders`, `_scheduled`.

- `_prefs`, `whatsapp_consent`.
- `set_whatsapp_proactive_consent`, `get`.
- `_categories`, `_channels`, `_enabled`, `paused`, `quiet`, `_scheduled`.
- `m9`, `dedup`, `_dedup`.
- `kind`, `basis`, `fact`, `estimate`, `hypothesis`.
- no invented number + no financial write.
- scheduled `_generate`, `_daily`, `_weekly`, `_monthly`.
- `format`.

# WhatsApp gateway

- `services/whatsapp-gateway`. `startBaileys`, `session`. `/health`, `/send`, `/pairing-qr`. `linked`.
- Internal token timing safe, `content-type`, `size`, `to_number`, `phone`, `text`, `external_id`, `event`, `audio`.
- Interactive `_reply`, buttons / list / polls. Voice `sendAudioTurn`, `_audio`.
- interactive sends complete text + native fallback.
- Session `_backup`, `_restore`, reconnection.
- No secrets read. No appairing.

# Blocages terrain

- `linked=false`.
- `GET 127.0.0.1:3000/health` no server.
- No Meta + Baileys session + QR + phone number + allowlist + token + consent + destinataire + real send/receive + real interactive + real voice.
- No production + no deploy + no real pilote.
- Real accents Lomé + Mina/Éwé + transcription separate.
