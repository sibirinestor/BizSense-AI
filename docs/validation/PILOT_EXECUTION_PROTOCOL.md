# Micro-pilote contrôlé Lomé → pilote élargi 10–15

**Date :** 2026-12-09
**Statut :** protocole préparé ; **aucun commerçant contacté, aucune donnée réelle, aucune publication.**

Source kit `docs/pilot-lome-10-15`.

## Principes

- Lomé, commerces volontaires, simples + actifs, FCFA `XOF`, `Africa/Lome`.
- **Données synthétiques first**. Real only after `CONSENT`, `DATA_POLICY`, `RETENTION`, `BACKUP`, `SUPPORT`, `SECURITY`, `PRODUCTION` + authorization.
- Aucun prix / convention inventé. No D1/D4/D5 invented. No `SYSCOHADA`.
- Financier reste vérité backend + confirmation + reconciliation + no invented.
- `business_id`, `conversation`, `source`, `user` isolation.
- Stop immediat P0.

---

# Étape A — tests internes

1. 1698 backend + 19 skipped + 277 + WA 37 + build + PR36 + migration + backup ; current validation.
2. Corpus + Language + scénarios.
3. Full diagnostic + corrections + multi-op + reversal + corrections + reconciliation.
4. Synthetic second commerce.
5. Backup test + restore + monitoring + incident + rollback.
6. Costs caps + `non mesuré`.
7. Consent / retention policy + support + onboarding + feedback + kill switch.

**Gate A** full validation + no P0 + blockers D1/D4/D5 explicit + ops ready.

# Étape B — micro-pilote contrôlé 2–3

**Participants** volontaires + consent éclairé + commerce test + début limité + commerce inconnu + pas vulnérable + no real customer unless consent + synthetic sample + source check + ready.

**Scope** scénarios validés + no pilot LinkedIn + no publication.

**Onboarding** `docs/pilot-lome-10-15/ONBOARDING`, `USER_GUIDE`, `SUPPORT`, `DATA_POLICY`, `INDICATEURS`.

1. Compte pilote séparé + base synthétique + migration pilote testée.
2. Canal choisi + WhatsApp `linked` ou web.
3. Données minimales + source carnet + donnée témoin + period.
4. Commerce responsable + support + incident + stop + retention + deletion.
5. Voix / proactivity / memory off default + explicit opt-in.
6. Budgets per merchant + feature + global + hard stop + actual provider pricing.
7. Backup recent + restore + monitoring.

**Mesure J1 / J7 / J14.**

**Micro-pilote gate** no P0 + accuracy thresholds + cohérence + `non mesuré` removal + user can correct + incident + support + cost + real transcription etc.

# Étape C — pilote élargi 10–15

Only after micro results + human approval.

**Selection** `SELECTION_CRITERIA`. Inclusion + exclusion + no more sensitive + consent + Lomé + 3+ opérations + source + volume + access + `10 à 15`.

**Groups** accompagnés + autonomes + voice + proactive + corrections + multi-op + etc only if ready.

**Schedule** 2–4 weeks + J1 + J7 + J14 + J28 + daily checks + weekly reconciliation + incident + cost + satisfaction + stop.

---

# Consentement + données + retrait

- Consent séparé : `data`, `business transactions`, `customer name` si nécessaire, `voice`, `proactivity`, `memory`, `AI provider`, `publication`, `marketing`.
- Data collected only `DATA_POLICY` + minimal.
- No personal data without consent.
- Real voice + samples + Mina/Éwé + accents only native + consented.
- Data correction + export + deletion + `forget`, `retention`, `backup`, `superseded`, `audit`, `source`, `consent`, `retention`.
- `consent revoke` + `stop`, proactivity off + no further contact + pending expire + pilot data retention.
- Withdraw `confirmation`? No accidental confirmation after retrait.
- No publication + no testimonial + no LinkedIn + no video until separate publication consent.

---

# Scénarios test pilote

For each test `id`, `P__`, `business_id` hors dépôt, synthetic/real flag, input type `text/whatsapp/web/voice`, `original`, `normalized`, `intent`, `operation`, `amount`, `payment`, `customer`, `supplier`, `category`, `occurred_at`, `due_date`, `source`, `confirmation`, `correction`, `cancel`, `reversal`, `reconciliation`, `clarification`, `time`, `error`. No personal data in repo.

### Financier

Vente payée cash, vente payée mobile, payment partial, credit + repayment total + partial, return, expense, `frais_mobile`, transfer, remboursement, correction + cancellation, concurrency + replay, `business_id`.

### Conversation

All `CONVERSATIONAL_VALIDATION`, `30 mille`, `1,5 million`, `2,5k`, `Le client`, `On m'a donné`, `J'ai acheté`, `J'ai transféré`, accents, `ajd`, `pr`, `svp`, `1m`, `mille mille`, multi-op + corrections + ambiguity + `Non`, `Annuler`.

### Advisor

`cash_drop`, `cash_gap`, `receivables`, `overdue`, `expenses`, `activity`, `data`, `margin`, `source`, `period`, `confidence`, `limits`, `action`, `fact`, `hypothesis`.

### Vocal

Scenario `VOICE_LANGUAGE`, `WER`, accents + `FCFA`, `mille`, `million`, `Koffi`, `Flooz`, product + correction + `1`, `2`, `3`, no double.

### Canaux + proactivity

Web + WhatsApp + voice + replay + disconnected + correction + isolation + proactive on/off + scheduled + no write.

---

# Indicateurs + seuils

| Indicateur | Objectif |
|---|---|
| Écritures sans confirmation | 0 |
| Montants financiers inventés | 0 |
| Fuites inter-commerces | 0 |
| Erreurs financières critiques | 0 |
| `original` + `outstanding` incohérences non expliquées | 0 |
| `cash` / `mobile` incohérences | 0 |
| Reversal double + perte + type + payment | 0 |
| Montants exacts | ≥ 95 % |
| Multi-opérations | ≥ 90 % |
| Scénarios critiques Web + WhatsApp | 100 % |
| Scénarios validation | ≥ 95 % |
| Réussite globale | ≥ 90 % |
| Diagnostic `fact` + source + period + confidence + limits + action + traçabilité | `READY` cible `100 %`, mission `Advisor` cible `100 %`, pilote mesure |
| Recommandations Advisor fondées | ≥ 90 % |
| Cohérence web + WhatsApp | 100 % critiques |
| Corrections sans effet collatéral | ≥95 + `correct_transaction` + `apply_correction` + reversal check |
| Costs | measured + capped + no invented |
| Backup + restore + monitoring | verified |
| Satisfaction | pilote mesuré `non mesuré`, no invented |
| Mina/Éwé | explicitly status |
| Time / clarification / correction / retention | measured |

**Status mission** `READY FOR CONTROLLED CLOSED PILOT` only after stop + evidence. Current `READY FOR INTERNAL TESTING`. No `READY FOR CLOSED PILOT`.

# Stop immédiat

P0 list. Stop bot + pause + kill + preserve + incident + backup + no replay + no auto retry + human. Financial mismatch + no unconfirmed + no invented + no leak + backup + anomaly.

# Gate élargi

Micro-pilote success + conditions `FINANCIAL_DECISIONS` + `D1`, `D4`, `D5` + `PR36` explicit non-use / validated + `BUSINESS_MEMORY` + `BACKUP` + `OPERATIONS` + `AI_COST` + `VOICE` + `CHANNELS` + `LANGUAGE`.

No automatic production + separate authorization.
