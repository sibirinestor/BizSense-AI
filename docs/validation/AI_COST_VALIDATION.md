# Validation coûts IA + quotas + budgets

**Date :** 2026-12-09
**Statut :** synthetic budget test **73 passed + 2 skipped** ; **aucun coût réel, prix, appel provider, pilote mesuré.**

**Modèles conservés inchangés :** principal + secondaire configurés ; no `rodium_model`, `conversation_planner_model`, `rodium_fast_model`, `rodium_fallback_models`, `AI_GATEWAY_ALLOWED_MODELS` modification.

## Source

`app/models/ai_usage.py`, `app/services/ai_usage_service.py`, `app/services/ai_budget_service.py`, `app/services/admin_ai_usage_service.py`, `app/services/ai_gateway/*`, `app/services/conversation_planner.py`, `app/services/answer_composer.py`, `app/services/message_processor.py`, `app/services/assistant_insights.py`, `app/services/financial_analysis_provider*`.

---

# Données mesurables réellement présentes

## `AIUsageRecord`

- `id`, `provider`, `access_provider`, `model_provider`, `model`.
- `merchant_id`, `user_id`, `business_id` scope.
- `feature`, `call_type`, `correlation_id`, `provider_request_id`, `source_message_id`.
- `input_tokens`, `output_tokens`, `total_tokens`, `cached_tokens`.
- `estimated_cost`, `actual_cost`, `currency`.
- `cost_kind` : `unavailable`, `estimated`, `actual`.
- `token_measurement` : `unavailable`, `reported`, `estimated`.
- `measurement`, `status`, `latency_ms`.
- `created_at`, `period_start`, `period_end`, `period_timezone`.
- **No prompt / response / secret / audio / conversation content** per model doc. `_sanitize`.

## `AIPrice`

- `provider`, `model`, `input_price_per_million`, `output_price_per_million`, `cached_price_per_million`.
- `currency`, `effective_from`, `effective_to`, `is_active`, version.
- Source tarifs réels non inventés. `estimate_cost`.
- `None` / `non mesuré`, pas zéro.

## `AIQuota`

- `merchant_id`, `feature`, `period_start`, `period_end`, `period_timezone`, `limit`, `used`, `__all__`, `merchant_id=""`, `feature="__all__"`.
- Monthly calendar `quota_period_bounds`, `quota_timezone`.
- `limit=None` unlimited only if explicitly configured, not default claimed cap.

## `AIBudget`

- `scope_type`, `merchant_id`, `feature`, `period_start`, `period_end`, `period_timezone`, `currency`.
- `limit_amount`, `consumed_amount`, `reserved_amount`, `warning_threshold_percent`, `critical_threshold_percent`, `block_on_exceed`.
- `limit_amount=None` disables check only if explicitly, not proof of budget.
- `set_budget`, `reserve_budget`, `regularize_budget`, `release_budget`, `consume_budget`. `AIBudgetExceeded`, `AIBudgetCurrencyMismatch`.
- **Pilote** budget global + merchant + feature + hard stop à choisir. No conversion devise.

## `AIBudgetReservation`

- `id`, `budget_id`, `scope_type`, `merchant_id`, `feature`, `period_start`, `period_end`, `amount_reserved`, `currency`, `status`.
- `reserved`, `regularized`, `released`, `expired`. `consumed_amount`. `created_at`, `updated_at`, `regularized_at`, `released_at`, `expired_at`.
- Atomic `UPDATE ... WHERE status='reserved'`, `IntegrityError`, `db.begin_nested`.
- **73 tests** include idempotence + rollback + no double `regularize` / `release` / `consume`.

---

# Features / appels mesurables

`FEATURE_CONVERSATION_PLAN`, `conversation_plan`, `answer_compose`, `understand_message`, `extract_sale`, `transcribe_audio`, `financial_analysis`, `general`, `recap`, `proactive`. Vérifier `contracts.py` before naming.

Scénarios mesurer, sans appel payant :

- **Petit commerçant** volume + questions + voix + corrections + diagnostic + proactive + clarifications + conversations + retries.
- **Commerçant actif** ventes / dépenses / multi-op + diagnostic + voix + reconciliation + `ask_advice` + `response_mode=analysis`.
- **Commerçant très actif** conversations longues + 4 tool calls max + history bounded + `answer_composer_retry` + `fallback` + voice + recaps + scheduled + retries + multi-commerce + context + memory.

### Modèle principal

Appels `conversation_plan`, `answer_compose`, `understand_message`, `extract_sale`, `transcribe_audio`, `financial_analysis`, `model`, `provider`, `rodium`. **Mesure `AIUsageRecord`, not invoice invented.**

### Modèle secondaire

`rodium_fast_model`, `rodium_fallback_models`, `model`, `provider`, `feature`, `model provider`, `access provider`. Fallback allowed only configured + allowlist + budget + `AI_GATEWAY_ALLOWED_MODELS`.

### Transcription + voix

`transcription`, `audio`, `call_type`, `transcribe`, `stt`, `tts`, `voice`, `_transcribe_audio_message`, `_audio`. Source provider contracts + retention + actual provider + cost unit. No TTS claimed.

### Retries + conversations

Conversation history max 8 × 500 + `max_input_chars` 6000 ; output tokens + `max_tool_calls=4`. `AnswerComposer` one retry strict after ungrounded, `render_fallback`. Conversation `_recent`. Retry only count if provider called. `min_confidence`, `fallback`.

---

# Prix + formules

No invented pricing. Conditions précises :

```text
input_cost = input_tokens / 1_000_000 * input_price_per_million
output_cost = output_tokens / 1_000_000 * output_price_per_million
cached_input_cost = cached_tokens / 1_000_000 * cached_price_per_million
cached_price_per_million = input_price_per_million if NULL
uncached_input_tokens = max(0, input_tokens - cached_tokens)
```

Only apply if provider token semantic + verified. Keep `non mesuré` if cached semantic unknown. `estimated_cost`, `actual_cost`, `cost_kind`, `token_measurement`.

Per operation / question / merchant / month formulas only after actual source + `occurred` + `feature`. Never infer `1m` money from `1m` conversation abbreviation.

**Tarifs hypothèses** si utilisées pour projection, clairement séparés `non mesuré`, `estimé`, `facture`, `tarif officiel`, `date`, `source`, `currency`, `conditions`. **Ce mission n'a configuré aucun prix.**

---

# Contrôles hard stop + tests

- `AI_GATEWAY_ALLOWED_MODELS`, `resolve_model`, `_model`, `_feature`, `_call_type`, `_provider`, `_merge`, `_currency`, `_budget`.
- `AIBudgetExceeded`, `AIBudgetCurrencyMismatch`, `budget_exceeded`.
- `block_on_exceed`, `warning_threshold_percent`, `critical_threshold_percent`.
- `limit_amount`, `consumed_amount`, `reserved_amount`.
- `reserve`, `regularize`, `release`, `consume`.
- No `provider` call if not allowlisted.

**Tests** `test_ai_budgets`, `test_ai_usage_service`, `test_admin_ai_usage`, `test_mission13`, `test_ai`, `test_conversation`.

# Conditions pilote

1. `AIPrice` verified active rows for both models + STT + TTS if active.
2. `AI_GATEWAY_ALLOWED_MODELS` only required pairs + provider access.
3. Budget global + per merchant + per feature + per month + hard stop + currency + thresholds + alerts.
4. Caps per merchant `set_budget`, per `feature`, period + global.
5. Real usage exported `AIUsageRecord`, `admin_ai_usage`, `cost_kind`, `actual_cost`, `estimated`, `token`.
6. Real measurements for scenarios + latency + retries + corrections + voice + Lomé + Mina/Ewé if active.
7. **Real `non mesuré` until facture + usage + pilote.**
8. No new payments + no provider config + no secrets without explicit human authorization.
