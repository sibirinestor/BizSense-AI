# Validation vocale + langue

**Date :** 2026-12-09
**Statut :** synthetic automated ; **natif accents Lomé + Mina/Éwé + vocal réel `non mesuré`.**

## Pipeline

`audio` → `transcription` → `language` → `intent` → `amount` → `operation` → `validation` → `confirmation` → `backend`.

Source `app/api/routes/assistant_voice`, `app/messaging`, `_transcribe_audio_message`, `_get_audio_bytes`, `_validate_media_url`, `transcription_provider`, `AudioTranscriptionProvider`, `_collapse_repeated_words`, `_normalize`, `transaction_extraction`, `sale_extraction`, `voice_turn_service`, `Speech`, `MediaRecorder`, `WAV`.

## Validation automatisée déjà présente + replay cette session

- Backend `test_voice_channel`, `test_voice_pending_decisions`, `test_voice_sale_decisions`, `test_lot3_voice_corrections`, `test_voice_intelligence_integration`, `test_phase3_task4_voice_transcription`, `test_phase_h`, `test_prepilot`, `test_internal`.
- Frontend `Speech`, `MediaRecorder`, WAV + permissions + payload + `VoiceAssistant`.
- WA gateway `sendAudioTurn`, `_audio`.
- Voice `_CONFIRMATION_STATES`, `_CLARIFICATION_STATES`. `1`, `2`, `3`. Correction + annulation + clarification.
- `claim_turn`, `complete_turn`, `reject_turn`, `mark_outcome_unknown`, `scoped_key`, `IDEMPOTENCY_KEY_PATTERN`, `retention`, `in_progress`, `outcome_unknown`, `rejected`, `replay`, `conflict`.
- Confirmation `1`, `2`, `3`, `montant`, `catégorie`, `moyen`, `client`, `opération`.
- No auto retry when `outcome_unknown`, no auto retry that could double write.
- No financial write until `_is_confirmation`. `_handle_extraction_result`.
- No real provider called.

## À valider avec locuteurs + commerçants consentis

### Français courant + accents + fautes + abréviations

- `dépense`, `depense`, `dépensé`, `payé`, `paye`, `acheté`, `achete`, `trésorerie`, `tresorerie`, `crédit`, `credit`, `remboursement`, `remboursment`, `échéance`, `echeance`, `bénéfice`, `benefice`, `aujourd'hui`, `aujourdhui`.
- `30 mille`, `50 mille`, `1,5 million`, `1 million`, `2,5k`, `30k`, `F`, `FCFA`, `Franc`, `Francs`.
- `Flooz`, `TMoney`, `MoMo`, `Mobile Money`, `cash`, `espèces`, `espèces`, `liquide`, `caisse`.
- `J'ai j'ai`, `mille`, `mille mille`, `million`, `million million`, `mille mille`.
- Noms propres `Koffi`, `Kossi`, `Ama`, `Awa`, `Adjo`, `Riz`, `Sac`, produit + commerce.
- `ajd`, `pr`, `svp`, `stp`, `bjr`, `slt`.

### Phrases métier

`J'ai vendu pour 30 mille aujourd'hui.`
`J'ai vendu 1 sac de riz à 25 000. On m'a donné 15 000 sur les 25 000.`
`Le client me doit encore 10 mille.`
`Ajoute 2,5k de dépenses.`
`Non, c'était 35 mille.`
`Annuler la dernière opération.`
`J'ai reçu une partie de l'argent hier.`
`J'ai acheté des marchandises à crédit.`
`J'ai transféré 50 000 de la caisse vers Flooz.`
`J'ai payé 2 mille de transport cash.`
`Koffi m'a remis 5 mille sur sa dette.`

### Français oral avec expressions locales

Expressions collectées **avec consentement**, sans invention. Code P__ + transcription + accented / unaccented + traduction + intent + entities + `operation` + `payment` + `amount` + `ambiguous` + `correct` + `corrected` + `native_reviewer`.

### Mina / Gen de Lomé

Statut `MINA`, `UNAVAILABLE`, `UNAVAILABLE_LOCALES`, `RECOGNIZED_LOCALES`, `VALIDATED_LOCALES`. `handle_language_command`, `_parse_language_selection`, `menu`. Préférence reconnue, réponse français pour l'instant si non activé.

**Requis :** locuteurs natifs + commerçants + vocabulaire commerce + montants + noms produit + accents + prononciation + transcription + traduction + clarification + réponse vocale + provider STT + TTS + `WER` + scoring + contenu mixte + consent + retention. **Aucune phrase Mina inventée.**

### Éwé

Statut `EWE`, `UNAVAILABLE`, corpus volontaire natif + commerce + transcription + compréhension + réponse + relecture. **Aucune phrase Éwé inventée.** `_LANGUAGE_NAME_ONLY_RE`, `detect_language_command`, `_LANGUAGE_DISPLAY`.

### Anglais

`ENGLISH`, `FOUNDATION`, `VALIDATED_LOCALES`, tests. Fondation partielle ; pas prétendre complet. Conversation `Language English`.

## Vocal + sécurité + accuracy

### Métriques

`WER`, amount accuracy, intent accuracy, operation accuracy, multi-op accuracy, proper noun accuracy, `category`, `payment`, `customer`, `amount`, `occurred_at`, clarification accuracy, correction accuracy, confirmation, latence, `transcription_max`, `duration`, `audio`, `error`.

Cibles `Montants ≥95`, `multi ≥90`, `global ≥90`, `diagnostic 100`, scénario `≥95`. **Condition pilote** micro-pilote réel + native + consented.

### Confirmation + replay + double-write

Vocal confirmation `1`, `2`, `3`, `oui`, `ok`. `_voice_turn`, `_key`, `_external`, `_claim`, `_replay`, `_in_progress`, `_unknown`. Pas confirmation accidentelle. `test_voice_multi_turn...`, repeated.

### Audio + privacy + consent

- `audio` no default retention ; provider + retention `docs/AI_IO_ARCHITECTURE`, `docs/M5_04`, `docs/M5_09`.
- `transcription_max_bytes`, `transcription_max_duration_seconds`.
- `_validate_media_url`, disallowed IP / host, private network protections in `_get_audio_bytes`, content-length, chunks.
- no real `.env`, no secrets.
- Consent separate `DATA_POLICY`.

# État livraison

Synthetic French validated + language hardening ; **real pilot + native + Lomé + accents régionaux + Mina + Éwé + production accuracy `non validé`.**
