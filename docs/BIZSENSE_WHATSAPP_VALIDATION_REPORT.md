# BizSense AI — Validation WhatsApp + web + voix

**Date :** 2026-12-09
**Statut :** tests automatisés + local `READY FOR INTERNAL TESTING` ; **WhatsApp réel `linked:false`, aucun test terrain.**
**Production :** non testée, non redéployée.

## Point de départ réel

- Bot WhatsApp non appairé `linked:false`.
- Local `GET http://127.0.0.1:3000/health` indisponible (`gateway-unreachable`) ; pas serveur lancé ; pas QR ; pas appairage.
- `.env`, secrets, session Baileys, Meta secrets non lus / non modifiés.
- Numéro pilote, destinataire réel, liste allowlist, accès web + WhatsApp réel + mobile money + comptes commerçants non disponibles.
- Gateway `services/whatsapp-gateway`, backend `app/messaging`, `app/api/routes`, `app/services/message_processor`, `app/services/whatsapp_proactive_engine`, `app/services/voice_turn_service`, `app/api/routes/assistant_voice`.
- Source `services/whatsapp-gateway/src/index.ts`, `baileys-client`, `interactive`, `session-manager`, `config`. `/health`, `/send`, `/pairing-qr`, internal token, `SEND_PHONE_RE`, `SEND_BODY_LIMIT_BYTES`, `sessionBackup`, `sessionDatabaseUrl`.

## Vérification automatisée exécutée

### Backend

Commande conceptuelle `cd backend && python -m pytest -o addopts='' -q app/tests`.

Résultat principal final : **1693 passed, 19 skipped, 0 failed**. Cela inclut :

- `test_phase3`, `test_phase8`, `test_mission11`, `test_mission13`, `test_internal_whatsapp`, `test_phase10_whatsapp_rodium`, `test_phase6_whatsapp_webhook`, `test_whatsapp*`, `test_voice*`, `test_lot*`, `test_conversational_intelligence`.
- Scénarios WhatsApp + web `test_mission13_assistant_intelligence_recaps` `test_whatsapp_question...`, `test_web_question...`.
- `_handle_turn`, `process_inbound_message`, `_handle_extraction_result`, `_handle_awaiting_confirmation`, `_handle_correction`, `_handle_cancellation_confirmation`, sale confirmation, sale correction.
- Isolation `business_id`, `Conversation`, `PendingConfirmation`, `CANCELLATION_PENDING_KIND`, `_is_confirmation`, `_is_correction`, `_is_cancellation`, `_REPEAT_RE`, `_is_cancel_last_request`, `_handle_repeat_last_operation`.
- Confirmation obligatoire, `1`, `2`, `3`, `oui`, `ok`, `confirmer`, `annuler`, `modifier`, `montant`, `catégorie`, `type`, `moyen`, `client`, `opération N`.
- Multi-op `190` + `language_intelligence` + `test_ai_finalization_corpus`.
- Proactivité consent + dedup + no-write + isolation.

### WhatsApp gateway

Après `npm ci`, `npm test`, `npm run typecheck`. Résultat **37 passed, 0 failed** + typecheck.

Couvre backend forwarding, internal token, text, audio, duplicate, interactive, buttons/lists, polls/events, sender identity, LID/JID, allowlist, private only, no groups, session security, session backup, reconnection, `/send`, output fallback. Pas envoi externe réel.

### Frontend + voice

- Root `npm test`, `npm run build`. Résultat **277 tests passed** + production build.
- `TextAssistant`, `VoiceAssistant`, voice `Speech`, microphone, `MediaRecorder`, WAV, transcription frontend payload, confirmation `don't re-listen`, voice safety, `test_voice*`.
- Browser speech TTS tests = synthèse navigateur testée mock / capability, **pas validation vocale réelle**.

### Voice backend

- `_transcribe_audio_message`, `_get_audio_bytes`, `_validate_media_url`, `transcription_max_bytes`, `transcription_max_duration_seconds`, audio type checks, `audio_too_large`, `audio_empty`, `audio_invalid`, `transcription_unavailable`, `transcription_invalid`, `transcription_error`.
- `claim_turn`, `complete_turn`, `reject_turn`, `mark_outcome_unknown`, `scoped_key`, `IDEMPOTENCY_KEY_PATTERN`, `VOICE_TURN_PROVIDER`, `VOICE_TURN_EVENT_TYPE`, `voice_turn_idempotency_retention_hours`, lock, `OUTCOME_*`.
- Replay, conflict, in_progress, outcome_unknown, rejected, no auto retry which might double-write ; corrections + no-write tests.

## Scénario terrain préparé (non exécuté)

Données synthétiques, numéro pilote consenti séparément, commerce test isolé. Chaque scénario : envoyer, lire aperçu complet, vérifier source `original_text`, type, montant, payment, catégorie, client/fournisseur, source/destination, date, opération N, clarification, `1`, `2`, `3`, correction, `3`, repeat, cancel, confirmation incidente, transaction check.

1. `Bonjour` + `J'ai vendu 30 mille cash`.
2. `J'ai payé 2 000 de transport cash`.
3. `Vente à crédit 5 000 à Koffi`.
4. `Koffi m'a remboursé 5 000 cash`.
5. `J'ai acheté du stock pour 10 000 cash`.
6. `J'ai payé le fournisseur 8 000 cash`.
7. `J'ai transféré 5 000 de cash vers momo`.
8. `Retrait personnel 2 000 cash`.
9. `J'ai reçu un apport 5 000 cash`.
10. Hier multi-op mission + `opération 2 montant 3000`.
11. `30 k`, `30k`, `1,5 million`, `trente mille`, `1m`, fautes accents, invalid `mille mille`, `5 mille ou 6 mille`.
12. incomplet payment, client, amount, type, transfer, invalid date, `demain`, `montant -5000`, `montant 0`.
13. diagnostic `Pourquoi ma caisse baisse`, `Pourquoi mes dépenses augmentent`, `Quelles créances sont en retard`, `Est-ce que mes données sont fiables`.
14. `Et pour hier`, `Et mes dépenses`, `Le même client`, `Non c'était`, `Je voulais dire`, `Ajoute ça à la dépense précédente`.
15. `Annuler la dernière opération`, invalid cancel, replay `1`, second confirmation, `2`, `3`, `annuler`, correction.
16. Voice synthetic French accented/unaccented, `30 mille`, transport, correction, clarification, `1`.
17. Proactivité on/off + no financial write + dedup.
18. WhatsApp / web parity + `business_id` isolation + no other commerce.

## Conditions avant validation réelle

1. Appairage Bot Baileys `linked=true` **ou** alternative WhatsApp Meta approuvée ; `linked:false` documenté, pas contourné.
2. Environnement test backend + web + gateway ; `BAILEYS_*`, `WHATSAPP_*`, internal token, API URL, allowlist, provider, `WHATSAPP_PAIRING...`, session dir, optional session backup **hors dépôt / secrets non exposés**.
3. Numéro pilote + destinataire consentis ; no real customer.
4. Bot receive + send + voice + interactive ; session persistence + reconnection + backup restore.
5. Real transcription provider allowed + tested ; accent Lomé + Mina/Éwé only after consent + validation.
6. Backup + monitoring + incident + stop.
7. Real pilot 2-3 then 10-15, no production.

## Blocages

- Bot `linked:false`, local gateway down, session absente.
- Real WhatsApp + web field test non réalisé.
- Real transcription + voice accents Lomé non mesurés.
- Real proactivity send non testé.
- Production not redeployed + no production migration + no secrets changed.
- PR #36 not merged + migration `0038` temporaire verification not PR actual renumber.

## Statut

**READY FOR INTERNAL TESTING**, pas `READY FOR CLOSED PILOT`. Tout test terrain reste à faire.
