# BizSense AI — Pilot Readiness Report

**Date :** 2026-12-09
**Branche :** `feat/ai-finalization`
**Scope :** levée des blocages pré-pilote autorisés, pilote fermé à Lomé 10–15.
**Final status : `READY FOR INTERNAL TESTING`, not `READY FOR CLOSED PILOT`.**

Aucun `READY FOR CLOSED PILOT`. Condition explicite : pas déclarer ready si anomalie financière critique, fuite, écriture non confirmée ou faiblesse sauvegarde. Ces contrôles sont prouvés partiellement localement, mais pas pilote réel / production. Conditions métier D1/D4/D5 + PR36 + opérationnelles restent.

---

# 1. Travaux réalisés

## Fiabilité financière

- P0-1 `CustomerReceivable.outstanding_amount`, `is_open_receivable`, statuses, `partial`, incohérences, `business_id`.
- P0-2 reversal signs + ventilations + remboursements + snapshot + reversal.
- Confirmation + corrections + cancel + reversal + idempotence + `financial_integrity`.
- Corpus financiers + snapshot + reconstruction + no double count + no invented + no unconfirmed + no leak tests.
- Nouveau diagnostic `BusinessReasoningService`, evidence + period + hypothesis + confidence + limits + action.
- `Décaissements`, `get_cash_gap`, `get_business_health`, `get_data_quality`.

## Language Intelligence

- Accents + no accents + matching normalization + conservative typo correction + original preserved.
- Familiar French + explicit operation disambiguation + new verbs + `j'ai fait`, `j'ai pris`, `m'a remis`, `m'a rendu`, `m'a payé`, `m'a réglé`, `a remboursé`, `a payé sa dette`, `a complété`, `a rempli`, `a reçu`, `a encaissé`, `a payé`, `a acheté`, `a transféré`.
- `mille`, `million`, `milliard`, `cent`, `k`, `2,5k`, `30k`, `1,5 million`, `1m`, repeated invalid + numeric comma + preserve `trois`.
- `_detect_occurred_at`, `demain`, `_has_explicit_date`, shared `occurred_at`.
- Context `Et pour hier`, `Et mes dépenses`, `Le même client`, correction `Non`, `Pas...mais`, `Je voulais dire`, `Je me suis trompé`, `C'était`, `En fait`.
- Corpus 100 accents + 100 oral + ambiguous + corrections + voice prep synthetic.
- French `Mina`, `Éwé`, `English`, `UNAVAILABLE`, `VALIDATED`, protocol no invented.

## Context / Advisor / memory

- Business Context Engine `business_context`, max, scoped.
- Conversation `_recent_context` + `conversation_context` + `_conversation...`.
- `ConversationPlanner`, `AnswerComposer`, read-only tools, allowlist, grounding + `render_fallback`, max.
- Advisor diagnostic + financial reports + weekly + monthly + daily + `receivables`.
- Business Memory **not integrated**; PR36 audit + temporary rebase verification.
- Proactive + voice + web + WhatsApp + confirmation + test.

## Pilot kit Lomé

`docs/pilot-lome-10-15` + `docs/BIZSENSE_*` + `docs/audit`. 10–15, selection, onboarding, guide, questionnaire, support, data policy, indicators, LinkedIn, video, final scenarios. Synthetic only.

---

# 2. Fichiers modifiés + branches + commits

**Current branch `feat/ai-finalization`.**

Previous commits :

- `260d9d8` docs intelligence.
- `9913df8` finance correctifs.
- `d2ca463` diagnostic + context + pilote.
- `9866f3d` diagnostic routage + final report.
- `a90ac68` docs.
- Language Intelligence lot **à committer** (voir `git diff`, branch clean requirement final).
- Reports lot prepared for independent commits on `feat/prepilot-internal-validation`.

**Temporary PR36** `audit/pr36-prepilot-rebase`, commit `4467cc6` temporary, **not merged**. `/tmp/opencode/pr36-audit` read-only original. **No pushes.**

Main modified code : `transaction_extraction`, `french_numbers`, `conversation_context`, `message_processor`, `confirmation_service`, `business_advisor`, `business_intelligence_service`, `business_reasoning_service`, `business_context_service`, `conversation_planner`, `conversation_orchestrator`, `financial_snapshot_service`, `assistant_insights`, `activity_aggregator`, `receivable_rules`, etc.

---

# 3. Tests + résultats chiffrés

## Full

- **Baseline `3280e13` : Backend `1693 passed`, `19 skipped`, `0 failed`, 2872 warnings, `516.42s`.**
- **Current internal validation `feat/prepilot-internal-validation` : backend `1698 passed`, `19 skipped`, `0 failed`, 2876 warnings, `559.28s` ; frontend `277` + build ; WA `37` + typecheck ; required `92 passed + 2 skipped`.** See `BIZSENSE_INTERNAL_VALIDATION_REPORT`.
- Corpus Finalization **190 / 190 synthetic** ; Language Intelligence **135 passed**, which includes **100 accent pairs + 100 oral formulations** + tests.
- Frontend **277 passed** + `vite build`.
- WhatsApp gateway **37 passed** + typecheck, after `npm ci`.
- PR36 original **16 passed**; temporary rebased PR36 + Context + migration + diagnostic **59 passed**.
- Production readiness + security + migrations **18 passed**.
- AI budgets + usage + admin **73 passed + 2 skipped**.
- Voice test subset **106 passed**; full backend includes voice.
- Backup verification `tables_compared=45`, checksum + content + `alembic_version`, PG18 temporary ; PR36 targeted.
- Backup + CI scripts inspected.
- Full runs after changes ; `git diff --check`.

## Evaluation thresholds

- Montants exacts **≥95%** ; current **100% synthetic 50 + expanded**, pilot `non mesuré`.
- Multi-opérations **≥90%** ; current **100% synthetic 30 + expanded**, pilot `non mesuré`.
- Réussite globale **≥90%** ; current **100% synthetic listed**, pilot `non mesuré`.
- Diagnostic traçabilité **100%** ; current **100% synthetic**, pilot `non mesuré`.
- No invented amount, no unconfirmed write, no inter-business leak **0 synthetic failures**, real pilot `non mesuré`.
- Linguistic targets **not real Lomé accuracy claimed**.

---

# 4. Langue et vocal

- French accents + no accents, typos, abbreviations, natural + oral, context, correction, ambiguity.
- 12 user examples evaluated : some produce explicit op, some clarification, some are consultations ; no ungrounded writing. Specifically `J'ai fait`, `Le client m'a remis`, `J'ai pris`, `Il a complété`, `J'ai envoyé`, `Remboursement`, transfers tested.
- `J'ai vendu 30 mille`, `J'ai fait 30k`, `Le client m'a remis`, `Il me doit`, `J'ai sorti`, `J'ai pris`, `Le bénéfice`, `La caisse`, `J'ai encaissé`, `Marchandise à crédit`, `Il a complété`, `J'ai envoyé`.
- Context scenarios, corrections, `Annuler`, `Et pour hier`, `Et mes dépenses`, `Combien`, no other `business_id`.
- **Not validated** : accents togolais réels, expressions Lomé inventées, Mina/Éwé, native speakers, real STT / production accuracy, real voice pilot, transcription retention, audio quality.
- Voice + proactivity opt-in.

---

# 5. Finance / données / source de vérité

- Confirmed source + period + `occurred_at`, no source no invented.
- `price_ambiguous`, `non mesuré`, `donnée manquante`, `non disponible`, `non arbitré`.
- `cash`, `mobile_money`, `credit`, `repayment`, `stock`, `supplier`, `transfert`, `retrait`, `apport`, `expense`, reversal.
- `cash_gap` + `cash_drop`, `expense_rise`, `overdue`, `receivables`, `activity_drop`, `data_quality`.
- **No fiscal / legal / accounting advice invented.**

---

# 6. WhatsApp + Web + voice + proactivity + support

See `docs/BIZSENSE_WHATSAPP_VALIDATION_REPORT.md`. **linked:false**, local down, no real send / receive / voice / pilot. Web + WhatsApp shared `_handle_turn`, no write unconfirmed. Web test. Support `docs/pilot-lome-10-15/SUPPORT`.

---

# 7. Mémoire / PR36

Original PR36 `ab28573`, open. Original audit F1-F9.

Temporary rebase test on `audit/pr36-prepilot-rebase`, not merged.

Resolved in temporary only : migration `0038`, combined context + memory budget, conflicts.

Still required : F3 source `business_id`, F4 sensitive data, F5 injection formatting, F6 numeric grounding + provisional/confirmed + backend + period, F7 retention + D1/D4/D5, F9 confirmation semantic. F1 resolved in temporary + PR actual not renumbered. F2 rebase + full. F8 combined budget not exhaustive. Human approval + backup + policy + security + migration + full.

No separate auto-memory added outside PR36; Context Engine profile + products no memory.

---

# 8. Coûts IA + budgets + staging + backup

- Models unchanged : primary + secondary preserved; no model eval real.
- Usage `AIUsageRecord`, `AIPrice`, `AIBudget`, `AIBudgetReservation`, `AIQuota`, `ai_usage_service`, `admin_ai_usage_service`, `ai_budget_service`.
- Caps `set_budget`, `reserve`, `regularize`, `release`, `consume`, `AIBudgetExceeded`, `AIBudgetCurrencyMismatch`, scope type + merchant + feature + monthly + currency + allowed model + budget.
- Real cost `non mesuré`; `ai_prices` empty; `estimate_cost=None`; no paid calls. Pilot monthly per merchant + feature caps + global + hard stop to choose.
- Bounded context + history + output + calls + retries + fallback.
- `docs/pilot-lome-10-15/DATA_POLICY`, `INDICATEURS`.

**Backup** `docs/BIZSENSE_BACKUP_MONITORING_REPORT`. Blocked : encrypted offsite, retention, monitoring, responsible, test actual base.

**Staging** `docs/DEPLOYMENT`, `docs/PRODUCTION`, `docs/BIZSENSE...`. CI inspected ; no CI run ; no Render ; no production. Pilot environnement + secrets + test + rollback + migration + backup + smoke + data retention + consent + support.

---

# 9. Sauvegardes des rapports requis

- `docs/BIZSENSE_PREPILOT_COMPLETION_REPORT.md`
- `docs/BIZSENSE_LANGUAGE_INTELLIGENCE_REPORT.md`
- `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`
- `docs/BIZSENSE_WHATSAPP_VALIDATION_REPORT.md`
- `docs/BIZSENSE_BACKUP_MONITORING_REPORT.md`
- `docs/BIZSENSE_PILOT_READINESS_REPORT.md`
- Plus original `docs/BIZSENSE_AI_FINALIZATION_REPORT.md`.

---

# 10. Risques restants

| Risque | Sévérité | Preuve / statut | Condition de levée |
|---|---|---|---|
| Anomalie financière critique réelle | Bloquant | aucune reproduite localement ; pilote non testé | reconciliation + zero unresolved + test production-like |
| Écriture non confirmée | Bloquant | 0 synthetic ; pas audit production | audit + tests + monitor + human review |
| Fuite inter-commerce | Bloquant | 0 synthetic ; pas audit production | tests + production audit + isolation |
| Montant faux confirmé | Bloquant | gaps linguistiques trouvés + corrigés locaux ; pilote non testé | corpus validé + reconciliation pilote + human verification |
| Sauvegarde faible | Bloquant | temp restore only ; offsite/monitoring absent | encrypted offsite + actual restore + retention + monitoring |
| D1 / D4 / D5 | Bloquant métier | explicitly unarbitrated | humain + examples + migration/test |
| PR36 memory | Bloquant intégration | audit + temp rebase ; not merged | F1-F9 + rebase + full + policy + migration + human |
| Bot `linked:false` | Bloquant canal réel | local down ; no pairing | linked + real test + session backup + permissions |
| Real voice / accents Lomé | Bloquant validation | synthetic tests ; no consented audio | field test + native review + STT metrics |
| Real pilot / costs / satisfaction | Bloquant pilote | kit prepared ; `non mesuré` | consented 2-3 then 10-15 + measure + costs + human + stop |
| Production / staging | Bloquant ops | no deployment + production not redeployed | separate authorization + env + backup + monitoring + smoke + rollback |
| Conservation / consent / DPA | Bloquant pilote | policy draft ; not validated | human legal + retention + consent + deletion + DPA |
| Mina / Éwé | Progression future | no invented ; `UNAVAILABLE` | native speakers + consent + corpus + validation |
| Warnings | Non bloquant actuel | deprecation + test logs ; no failures | cleanup separate |

---

# 11. Décisions humaines nécessaires

1. Arbitrer **D1**, **D4**, **D5** + données + exemples + compte + période + reversal + date + scope ; source `SYSCOHADA_PHASE1_FINAL`, etc si nécessaire.
2. Décider PR36 : rejeter / réécrire / adapter / fusionner ; résoudre F1-F9 + migration `0038` + rebase + full + policy ; explicit authorization.
3. Valider politique données + consent + retention + deletion + DPA + publication + source audio + voice/proactivity + `business_memory`.
4. Choisir backup encrypted offsite + retention + monitoring + responsible + test actual DB + restore + secrets recovery + `render`.
5. Autoriser ou refuser staging + `render` backend redeploy + migration + frontend + WA ; production séparée + no secrets overwrite.
6. Valider WhatsApp test pairing `linked=true`, numéro pilote + allowlist + session backup + Meta/Baileys + voice.
7. Valider transcription provider + model allowlist + prices + real budget + hard caps + evaluation + real accents Lomé + Mina/Éwé native speakers.
8. Choisir pilote commerces + consent + schedule + responsable + support + onboarding + data verification + stop + kill switch + feedback + publication results.
9. Review D1/D4/D5, no silent accounting convention ; confirm `D1` revenue, `D4` commission, `D5` date.
10. Valider `docs/BIZSENSE_LANGUAGE...`, `docs/BIZSENSE_FINANCIAL...`, `docs/BIZSENSE...`.

---

# 12. Conditions `READY FOR CLOSED PILOT`

Only if *all* :

**Finance** full suite + corpus + pilote reconciliation + no anomaly + no unconfirmed + no invented + no leak + confirmation + reversal + balances + reconciliation + data quality + source + no unresolved.

**Language / voice** real Lomé sample consented + accents + oral + correction + multi + Mina/Ewé decision + transcription + voice + no real errors.

**Memory** explicitly non-use *or* PR36 validated.

**Context / Advisor** no invented + trace + period + confidence + limits + confirmation + `business_id`.

**Backup** conditions section.

**Ops** staging + production deploy authorization + migration + backup + rollback + monitoring + support + secrets + RPO/RTO + consent + retention.

**Pilot** 2-3 accompanied success then 10-15 closed + indicators + costs + stop + final review + human readiness.

**Final verification** `git diff --check`, `git status`, full tests + build + WA + PR36 tests + no secrets + no uncommitted + branch isolated + reports complete.

---

# Final

**READY FOR INTERNAL TESTING** ; technical local checks green ; real closed pilote remains **NOT READY**.

No `READY FOR CLOSED PILOT`. No production. No merge. No D1/D4/D5 invented.
