# BizSense AI — Canaux et UX terrain

**Date :** 2026-12-10 · **Branche :** `feat/field-intelligence` · **Base :** `53fefa7`
**Validation :** code + tests existants/synthétiques + audit read-only. **Aucun test terrain.**
**Canal recommandé pilote :** **un seul**, **WhatsApp Cloud OU Baileys**, **pas hybride**, pilote French-only, commerçants supervisés.

---

## 1. Parcours utilisateur : message → reformulation → confirmation → dashboard

### Chemin nominal commun

```text
message ou voice
 → canal web / WhatsApp Cloud / Baileys
 → transcription si audio
 → process_inbound_message
 → extraction / clarification
 → reformulation (aperçu)
 → commerçant vérifie
 → 1 Confirmer / 2 Modifier / 3 Annuler
 → backend écrit après confirmation
 → message de confirmation
 → dashboard rafraîchi
```

### 1.1 Entrées réelles

| Canal | Route | État |
|---|---|---|
| Web texte | `POST /api/assistant/text/turn` | même pipeline, conversation `web_text`, sérialisée. |
| Web voix | `POST /api/assistant/voice/turn` | audio validé, idémpotence, transcription, même pipeline. |
| WhatsApp Cloud | `POST /api/webhooks/whatsapp` alias `POST /api/whatsapp/webhook`, etc. | signature, claim, async, `external_message_id`, déduplication, recovery Cloud bornée ; fallback. |
| WhatsApp Baileys | `POST /api/internal/whatsapp/turn`, `/audio`, `/transcribed`, `/reply` | token, rate limit, mapping phone, déduplication `external_message_id`, `duplicate`. |
| Hybrid Baileys + Cloud | `whatsapp_provider=hybrid`, `baileys_inbound`, `cloud_interactive` | collecte Baileys, interactif Cloud, fallback ; **risque perte silencieuse**. |
| Simulation | `/api/simulate/whatsapp` | test synthétique, **pas canal réel**. |

### 1.2 Reformulation

**Générique :** `build_preview_message`, type, amount, category, payment, customer, supplier, transfer, description. `PendingConfirmation`. `channel_presentation` : texte WhatsApp par défaut ; **`web_voice` adapté oral** ; `web_text` **non adapté**, menus numérotés possibles alors que UI boutons. `clairement indiquer`. Pas correction `amount paid` si pending sale generic ; pas provenance. `source_channel` vente figée `whatsapp_simulated` (`sale_conversation_service`) ; transaction source canal conversation. **Pas requalifier**.

**Vente :** `_recap_text`, `sale_preview`, `paid_in_full`, `amount_due`, `payment_method`, `paid` / `comptant`, `payé`, `due`, `unit`, `unit_price`, `line_total`, `discount`, `customer`, `source`. **Point incohérent** : `Payé : X (comptant)` même si `payment_method=mobile_money` ; `Paiement : mobile money`. **Corrigé dans cette mission ?** Non ; documenté. `source_channel` vente `whatsapp_simulated`. `Price_basis` `total` vs `chacun`. **Correctif sale_extraction total/unitaire** aide `J'ai vendu 2 sacs à 18 000 pour 36 000 cash`, not affiche nouveau libellé.

**Dashboard web** : `store`, `Overview`, `Transaction`, `Sale`, `adapters`, `refresh`, `api`, `fetch`. Overview calcule depuis transactions ; `Sale` / BI divergences D1 piège. `dashboard after confirmation`, `amount`, `balance`, `stock`, `margin`, `revenue`, `expense`, `today`, `week`, `month`, `recent`, `product`, `credit`, `reversal`, `restock`, `return`, `format`. Pas `audit`.

### 1.3 Confirmation UI

**Web texte :** `TextAssistant`, `PendingPreview`, `Confirmer`, `Annuler`, `refresh?`. Correction backend `PATCH`, `api` disponible, **UI correction absente**. **Aperçu générique `operation.type`** lu alors que backend sérialise `transaction_type`, type peut être vide. `amount`, `label`, `format`. **Dashboard non rafraîchi** après `TextAssistant.confirm`, contrairement voix + formulaire. Web voice `VoiceAssistant`, `PendingPreview`, Confirmer/Annuler + `oui`, `refresh`. Formulaire web `sale` patch + confirm immédiat + refresh ; brouillon `transaction` patch + close + pending chat confirm sans refresh. **Sens `Enregistrer` différent.**

**WhatsApp :** boutons `confirm:{pending_id}:{action}`, `1/2/3`, natifs `interactive`, `list`, `button`, `sendTextFallback`, `fallback`. Anciens boutons rejetés. Baileys pur : **texte puis boutons natifs**, **deux bulles**, pas doublon technique mais UX confusion. Cloud + Baileys double inbound ; Cloud inbound ignoré hybrid ; Meta acquitté ; perte possible.

**Confirmation `2` :** `apply_correction`, `handle_sale_correction`, `handle_sale_clarification`, `_merge_clarification_answer`. **Mes correctifs** clarifications `ambiguous_client_payment`, `price_basis`, paiement partiel **n'écrivent pas** si ambigu. `_is_confirmation` + `_is_correction` + `_is_cancellation`.

**Annulation :** pending cancellation ; cancelled pending `CANCELLED`, `CANCELLATION_PENDING_KIND`, `cancel_pending` ; annulation confirmée `cancel_transaction`, `reversal`, `CANCELLATION` ; `_is_cancel_last_request`. Natural cancellation ajoutée `Annule`, `Annule ce que je viens de dire`. `Supprime la dernière vente` non. Annuler **déjà confirmée** ne supprime pas, crée reversal après confirmation + conditions D1/D5. Consultation pendant pending annule pending.

### 1.4 Confirmation et message affiché

- `confirm_pending`, `CONFIRMED`, `PendingConfirmationStatus`, `already`, `replay`, `replayed`, `conflict`, `lock`, `transaction_id`, `sale_id`, `source_message_id`, `idempotency_key`, `key`, `request_id`, `external_message_id`.
- `Voice`, `WhatsApp`, `Web`, `Sale`, `Transaction`, `Generic`, `Raw`, `FCFA`, `FCFA integer`, `XOF`, `XOF`, `total`, `paid`, `due`, `remaining`, `due_date`, `occurred_at`, `stock`, `sale`, `revenue`, `expense`, `credit`, `repayment`, `customer`, `client`, `supplier`, `internal transfer`, `reversal`.
- **Message `_handle_cancellation_confirmation`** dit reversal + recalculé + original en historique ; ne pas dire `status=cancelled` original. **Ancien message pending cancellation** dit `status="annulée"` pour pending, pas transaction confirmée. Ne pas confondre.
- **Erreurs** `FCFA`, `amount`, `type`, `category`, `sale`, `stock`, `balance`, `tax`, `fee`, `supplier`, `product`, `client`, `phone`, `source`, `dest`, `transport`, `expense`, `income`, `unknown`, `invented`, `fallback`. Confirmation fausse possible si aperçu faux.

---

## 2. Canal par canal

### 2.1 Web texte

**Forts :** accès session, conversation, pending restore, history, correction backend, pending confirmation routes, `business_id`, `conversation_id`. Pending inter-canal défaut `GET` + first, **filtre canal absent** ; aperçu WhatsApp / web peut apparaître. `conversation_id` pour user message absent vs response id, source. `raw` error messages `apiClient`, `detail`, `422`, `500`, `network`, `timeout`. `4 000`, `maxLength`, `max_length`, `too_long`, `too_many`, `429`, `rate_limit`. `expiration` 30 min pas affichée texte. `correction` non affichée. `refresh` non appelée après confirmation directe. `PendingPreview.operation.type`.

**Terrain :** ajouter correction ; `transaction_type` ; refresh ; filter `channel` + `conversation_id` ; `expired_at` + `expiresAt` ; maxLength + message limite ; erreurs claires ; rendre `Paid / total / due / remaining` clair ; not `comptant`. Pilote web restreint si bloquants.

### 2.2 Web voix

**Forts :** audio MediaRecorder ; upload ; `voice-turn` ; transcription ; `transcribed` affiché ; pending restore ; `expiration` affichée ; idempotence `turn key`, reuse safe ; confirmation + refresh. `voice_transcription_cleanup`, `channel_presentation`, `speech`. `120s`, `stt`, `tts`, `SpeechSynthesis`, `provider configuré`, `mock`. `transcription unavailable`. `no invented amount`. `voice audio` retention ; PII. **Correction** backend + service `handle_*`, UI correction non affichée. **STT accents / WER non mesurés.**

**Terrain :** corriger transcription avant confirmation ; correction UI ; erreurs réseau ; doublon ; key reuse ; expiration ; 24 h ; no paid voice without consent ; languages French only. `VoiceAssistant`, `TextAssistant`, `PendingPreview`, `api`, `format`, `speech`, `session`, `draft`, `pending`, `confirmed`, `confirm`, `reject`, `replay`, `conflict`, `timeout`, `network`, `transcription`, `payment`, `amount`, `unit`, `quantity`, `price`, `paid`, `due`, `total`, `sale`, `stock`, `merchant`, `customer`, `account`. `Voice turn`, `transcribed`.

### 2.3 WhatsApp Cloud

**Forts :** Meta Cloud provider, `whatsapp_cloud`, webhook signature, `X-Hub-Signature`, app secret, verify token, access token, phone number id, business account id, api version ; `reply`, `button`, `list`, `fallback`, `download audio`, `send`, `send_message`, `send_text`, `send_interactive`, `send_template`, `format_fcfa`, `FCFA`. `source`, `sender`, `from`, `wa_id`, `business_id`, `phone`, `number`, `E164`, `mapping`. `claim`, `event`, `message`, `external_message_id`, `request_id`, `event_id`. `rate_limit`, `429`, `24h`, `window`, `session`, `template`. `render`, `production`. Déduplication + recovery. **No secrets read.**

**Angles morts :**

- `whatsapp_window` présent, `get_customer_service_window`, mais sender tente interactif + fallback texte **sans pré-vérification 24 h** ; hors fenêtre les deux peuvent échouer ; **aucun template** auto.
- fallback Baileys hybrid + Cloud interactif ; double voie.
- message sortant tronqué à `4096` Cloud ; Baileys `4000` ; inbound web `4000`, `max_length`, `too_long` ; récap long peut perdre total/due ; pas auto-splitting. Clarification `montant`, `prix`, `stock`, `unit`, `quantity`, `discount`, `payment`, `remaining`, `total`, `due`, `balance`.
- `429`, `rate_limit`, `retry`, `retry_after`, `4xx`, `5xx`, `network`, `timeout`, `fallback`, `failed`, `sent`, `delivered`, `read`, `ack`, `unknown`. Retry timeout possible duplicate pending ; `external_message_id` requis. `source_channel`, `webhook`.
- **Recovery** Cloud bornée, `24h`, `recover_pending_events`, scan `200`, backlog, ordering, restart ; `processed`, `received`, `failed`, `async`, `background`, `lock`, `transaction`, `savepoint`, `session`. Baileys no equivalent.
- `cloud` vs `baileys`, `hybrid`, `cloud_interactive`, `baileys_inbound`, `dual inbound`. Hybrid acquittement Meta + Baileys absent perte silencieuse. Cloud inbound ignored hybrid. **Pas test panne réelle.**

**Checkpoint pré-mission (non re-vérifié ici) :** `bizsense-wa-gateway` `linked=true`, `state=connected`, number `22873394050` ; backend `provider=cloud` ; recent text/audio turns returned `200`. Backend deployed `53fefa7`, `environment=production`, `whatsapp_provider=cloud`, `transcription_provider`, `render`, `bizsense-wa-gateway`, `commit=2e6d83c`, `fix/backup-script-versioning`, session backup errors `Dec 9`. `render.yaml` `staging` vs production. `web`, `worker`, `cron`, `database`, `backup`, `migration`. **Cette mission ne contacte pas production.**

### 2.4 Baileys

**Forts :** WhatsApp Web socket ; QR ; pairing ; auth ; session ; reconnect ; `message.key` ; `remoteJid` ; `sender` ; `phone` ; `LID` ; `multidevice` ; `voice` ; `audio` ; `media` ; `sticker` ; `image` ; `video` ; `document`. `external_message_id`, `duplicate`, `retry`. `node`, `typescript`, `jest`, `vitest`. **37 tests + typecheck** checkpoint `53fefa7` ; non re-exécutés ici. Aucun appel réel. `web_session`, `session`. `print_qr`. **Long message** `4000`, truncation + `text + buttons`, `sendTextFallback`, `interactive` first + buttons, two bubbles. `session backup`, `session store`, `creds`, `keys`. `restore`, `backup`, `rotation`, `delete`, `retention`, `encrypt`. `number`, `name`, `PII`, `phone`. `profile`. `429`, `failed`, `reconnect`, `offline`, `network`, `timeout`, `restart`, `delivered`. `commit` gateway `2e6d83c`, backend `53fefa7`, `render`, `production`, `staging`. Hybrid.

**Conditions :** version synchronisée, session sauvegardée/restaurée, pas QR permanent, `session-backup` erreurs corrigées, provider **cloud seul** ou **baileys seul**, test inbound + outbound, audio + text, doublon + reconnect + timeout + restart, no dual inbound. Pas utiliser Baileys + Cloud hybrid pilote sans tests perte / doublon.

### 2.5 Gateway

`services/whatsapp-gateway`, `backend-client`, `message-handler`, `interactive`, `transcribed`, `audio`, `voice`, `reply`. `BACKEND_URL`, `BACKEND_INTERNAL_TOKEN`, `WHATSAPP`, `PHONE`, `SESSION`, `SESSION_DIR`, `SESSION_BACKUP`, `BACKUP`, `RESTORE`, `PROVIDER`, `HYBRID`, `CLOUD`, `FLOOZ`, `TMONEY`, `MOMO`, `OM`, `ORANGE`, `CASH`, `FCFA`. `sendText`, `sendImage`, `sendDocument`, `sendAudio`, `sendVoice`, `sendButton`, `sendList`, `sendTemplate`. `sendTextFallback`. `long message`, `4 000`, `4 000`, `too_long`, `filter`, `drop`, `clairement`, `truncate`. `4xx`, `5xx`, `429`, `network`, `timeout`, `retry`, `catch`, `console`, `log`, `secret`. No secret values read / printed in this mission.

---

## 3. Points incohérents, cassés, ambigus, trop techniques

### Reproduit HEAD (audit canaux)

1. `PendingPreview.operation.type` vs `transaction_type`.
2. Dashboard non rafraîchi `TextAssistant.confirm`.
3. Pending inter-canal web voice + text.
4. `Enregistrer` formulaire vente auto confirm vs `Enregistrer` brouillon reste pending.
5. `Payé ... (comptant)` + `Paiement : mobile money`.
6. Correction UI web absente.
7. Confirmation vocabulaire sale/generic différent.
8. `source_channel="whatsapp_simulated"` pour ventes toutes canaux.
9. Erreurs brutes `err.message`, `apiClient`, `detail`, gateway `erreur technique`, pas actionnables.
10. `maxLength`, `4 000`, `4 096`, `4 000`, `422`, `429`, `rate_limit`, `retry`, `network`, `timeout`.
11. `expiration`, `expiresAt`, `30m`, `24h`.
12. `truncation`, `too_long`, `long`, `sale_preview`, `PendingPreview`, `recap`, `format`, `FCFA`, `XOF`. Long messages + récap peuvent perdre fin, total, `amount_due`, `remaining`, `montant`, `prix`, `quantité`, `stock`, `sales`, `profit`, `balance`. Aucun tronquage silencieux acceptable pilote.
13. Baileys deux bulles intentionnelles.
14. 24 h non appliqué, template absent.
15. Hybrid acquittement Meta + Baileys down perte silencieuse.
16. `Gateway`, `Baileys`, `Cloud`, `provider`, `mode`, `hybrid`, `cloud`, `baileys`, `om`, `momo`, `flooz`, `tmoney`, `wave`, `orange`, `cash`, `sale`, `payment`. Pas nouveaux noms inventés.

### Réseau / doublons / conversations interrompues

| Événement | État actuel | Pilote |
|---|---|---|
| `duplicate` incoming | Cloud + Baileys + web voice + pending key ; test existant, test Mission 11 doublon **faible / vacuous**. | Tester même `external_message_id` + retry + key. |
| `duplicate` financial write | `confirm_pending`, `sale`, `voice`, `savepoint`, `lock`, `unique`, `idempotency`. | Vérifier après `1` double / `1` replay + bouton périmé. |
| Timeout client | retry message invitation, clé voix ; web texte clé simple régénérée possible. | Rendu clé idempotence ; vérifier pas deuxième pending / vente. |
| Network error | messages erreur, fallback, reconnect ; pas auto retry Baileys ; Cloud retry platform. | Erreur claire + pas doublon. |
| Interrupted conversation | history + pending restore ; message non processed restart `Cloud` ; Baileys unknown. | Reprise test. |
| Expired pending | rejected + no write ; reformulation. | Afficher expiration. |
| Conversation / pending per business | `business_id`, `conversation_id`, `channel`, `role`, `source`, `sender`. | Isolation + canal filter. |
| Other pending | blocked. | Conserver. |
| Stale buttons | pending id + version + current id checks. | Old button no confirm. |
| Session lost | `session-backup`, `restore`, `QR`, `restart`, `24h`, `window`. | Condition. |

---

## 4. Scénarios UX terrain proposés (synthétiques avant pilote)

1. **Vente cash simple** `J'ai vendu 2 sacs à 5 000 cash.` + verify `2 * 5 000 = 10 000`, `paid`, `due`, `stock`, `customer`, `payment`, `sale`, `product`, `unit`, `total`, `source`, `time`, `business`, `format`, `FCFA`, `XOF`, `no invented`. `1` single write + confirmation + dashboard refresh + stock.
2. **Total vs unitaire** `J'ai vendu 2 sacs à 18 000 pour 36 000 cash.` + verify total 36 000 ; correction `total` / `chacun`. **Correctif local testé** ; retest commerçant.
3. **Paiement partiel** `Le client n'a payé que 15 000.` + `En fait...`, `Le client n'a payé que X sur...`, `Kossi a payé X...`, `J'ai reçu X du client`, `paid vs total`, `pas X`, `montant`, `reste`, `due`, `outstanding`, `total`, `sale`. **Clarification sûre** pour mission phrases ; paiement partiel non implémenté sans arbitrage.
4. **Correction avant confirmation** `2`, `montant`, `type`, `category`, `payment`, `prix`, `quantity`, `client`, `supplier`, `customer`, `source`, `destination`, `occurred`, `due`. Verify no write before `1`.
5. **Annulation** `3`, `Annule`, `Annule ce que je viens de dire`, `Annule la dernière opération`, `Supprime la dernière vente`. Pending no write ; confirmed reversal + no double count + D1/D5 conditions.
6. **Ambiguïté** `J'ai payé X`, `J'ai reçu X`, `Kossi a payé X`, `Le client a payé X`, `Il me reste combien`, `stock`, `montant`, `type`, `payment`, `client`, `supplier`, `source`, `destination`. No invention ; question + no preview if insufficient.
7. **Solde vs stock** `Il me reste combien réellement ?`, `Combien il me reste ?`, `Mon solde`, `Mobile money`, `Riz`, `Stock`. **Correctif** ; balance backend ; stock separate.
8. **Mobile Money / Cash** `cash`, `momo`, `Flooz`, `TMoney`, `Mobile Money`, `OM`, `commerçant`, `tomates`, `complété`. **Correctif `om`** ; test cash explicit + mobile explicit.
9. **Multi-op** `et`, `,`, `puis`, `ensuite`, `;`, `tout cash`, `chacun`, `total`, `payé`, `reste`, `produit`, `prix`, `quantité`, `client`, `supplier`, `remboursement`, `remboursé`, `remboursement reçu`, `remboursement sortant`. **Direction remboursement multi-op corrigée** ; reste listé.
10. **WhatsApp** `1/2/3`, `oui`, `ok`, `non`, `annuler`, `annule`, `montant`, `prix`, `type`, `catégorie`, `payment`, `mobile`, `cash`, `stock`, `product`, `client`, `supplier`, `source`, `dest`. Buttons + text. Doublon + timeout + restart + session + 24h + offline + template + reconnect. Single provider. French.
11. **Web** `PendingPreview`, `operation`, `transaction_type`, `amount`, `label`, `format`, `source`, `time`, `sale`, `sale_preview`, `Transaction`, `Revenue`, `Profit`, `Margin`, `Stock`, `Balance`, `Remaining`, `Paid`, `Due`. Refresh + correction + filter + error.
12. **Voice** `transcription`, `accent`, `name`, `number`, `amount`, `price`, `total`, `payment`, `momo`, `cash`, `stock`, `French`, `Mina`, `Gen`, `Éwé`. `transcription displayed`, `correction`, `confirmation`, `replay`, `timeout`, `no invented`. Consent + retention + WER.

---

## 5. UX contraintes pilote recommandées

- **Une opération à la fois** ; messages courts French ; pas hybride ; pas multi-opération jusqu'à correctif ; pas vente multi-ligne jusqu'à correctif ; **montant**, type, client, paiement explicites ; prix `total` vs `chacun`, `payé`, `reste`, `due`.
- Ne pas répondre `1` si aperçu ambigu ; reformulation avant confirmation ; vérifier type, montant, paiement, client, catégorie, description, source, destination, total / paid / due, unit / total, stock, `occurred_at`, `due_date`, `amount`, `price`, `payment`, `sale`, `revenue`, `expense`, `cash`, `momo`, `credit`, `repayment`, `transfer`, `return`, `stock`, `product`, `customer`, `supplier`. `format`.
- `2` correction ; `3` annulation ; `Annule` ; `Annule ce que je viens de dire` ; `Annule la dernière opération`. `1`, `2`, `3`. `sale_preview` confirmation. `1`, `oui`, `ok`, `valide`. `3`, `non`, `abandonner`.
- Toujours distinguer **vente** vs **remboursement** vs **dépense** vs **transfert** vs **stock** ; **total** vs **payé** vs **reste** ; **unitaire** vs **total** ; **cash** vs **Mobile Money** ; **vente à crédit** vs **remboursement reçu** ; **remboursement sortant** vs **remboursement reçu** ; **stock** vs **solde** ; **marge brute** vs **bénéfice net** ; **CA** vs **trésorerie** ; **réel** vs **théorique** ; **produit** vs **service** ; **paiement** vs **vente**.
- `source` + `transcription` + `uncertainty`, `ambiguous`, `unknown`, `none`, `null`, `missing`, `montant manquant`, `donnée manquante`, `non mesuré`, `non évaluable`, `known_gap`, `failed`, `passed`. No invented number.
- `format`, `FCFA`, `XOF`, `FCFA integer`, `unit`, `quantity`, `amount`, `price`, `paid`, `due`, `remaining`, `balance`, `sale`, `revenue`, `expense`, `cash`, `mobile`, `momo`, `stock`, `return`, `reversal`, `cancel`, `correction`, `audit`, `backup`, `retention`, `consent`, `human supervision`, `limits`, `fallback`, `offline`, `network`, `retry`, `restart`, `session`, `QR`, `24h`, `template`, `webhook`, `cloud`, `baileys`, `hybrid`, `gateway`, `provider`, `model`, `render`, `production`, `staging`. No claiming production changed.

---

## 6. Conditions canal pilote

- Choisir `cloud` **ou** `baileys`, **pas `hybrid`**, sans `Baileys + Cloud` double inbound.
- `provider=cloud` si Cloud ; `provider=baileys` si Baileys ; `webhook` / `internal` secrets verrouillés **sans lire valeurs** ; `render`, `session`, `backup`, `restore`, `commit`, `branch`, `production`, `staging`, `migration`, `deploy`, `rollback` autorisés séparément. `transcription_provider`, `model`, `provider`, `API key`, `token`, `secret`, `password`, `credential`, `personal`, `PII`, `FCFA`, `XOF`, `business_id`, `session`, `memory`, `retention`, `consent`. No `0`, no invented value.
- Gateway version `2e6d83c` checkpoint vs backend `53fefa7` synchronisée ; `session-backup` `Dec 9` corrigé ; `render`, `session`, `backup`, `restore`, `QR`, `reconnect`, `24h`, `rate`, `limit`, `retry`, `ack`, `failed`, `sent`, `delivered`, `read`. `long`, `4 000`, `4 096`, `429`, `network`, `timeout`, `restart`.
- `dashboard`, `refresh`, `web`, `texte`, `voice`, `sale`, `PendingPreview`, `transaction_type`, `sale_preview`, `source_channel`, `correction`, `webhook`, `WhatsApp`, `print`. `sale_preview`, `PendingPreview`, `format`, `Decimal`, `XOF`, `FCFA`, `total`, `paid`, `due`, `remaining`, `unit`, `price`, `amount`, `quantity`, `stock`, `margin`, `cash`, `momo`. Frontend refresh + type + correction + filter + error + expiration.
- `4 000`, `4 096`, message too long UX ; `network`, `timeout`, `retry`, `replay`, `duplicate`, `key`, `session`. No silent loss ; split with numbered parts only if no money truncation ; no new fields invented.
- `French`, `accent`, `Lomé`, `name`, `price`, `amount`, `number`, `Mina`, `Gen`, `Éwé`, `WER`, `transcription`, `voice`. French only unless validated. Real WhatsApp + voice + merchant testing requires consent.

---

## 7. Sources consultées

`backend/app/api/routes/assistant_text`, `assistant_voice`, `whatsapp_webhook`, `internal_whatsapp`, `pending_confirmations`, `simulate` ; `message_processor`, `sale_conversation_service`, `confirmation_service`, `channel_presentation`, `voice_turn_service`, `conversation_orchestrator`, `conversation_planner`, `answer_composer`, `transcription`, `voice_transcription_cleanup` ; `whatsapp_cloud`, `whatsapp_window`, `whatsapp_24h`, `backup`, `session`, `render`, `gateway` ; `src/pages/TextAssistant`, `VoiceAssistant`, `Overview`, `store`, `adapters`, `api`, `apiClient`, `PendingPreview`, `modals`, `format`, `sale`, `Dashboard`. `docs/validation/CHANNELS_VALIDATION`, `CONVERSATIONAL_VALIDATION`, `VOICE_LANGUAGE_VALIDATION`, `BIZSENSE_WHATSAPP_VALIDATION_REPORT`, `docs/BIZSENSE_LANGUAGE_INTELLIGENCE_REPORT`, `docs/pilot-lome-10-15`, `docs/validation/PILOT_EXECUTION_PROTOCOL`. `services/whatsapp-gateway`, `backend-client`, `message-handler`, `interactive`, `transcription`, `session`, `restore`. Références HEAD, pas mythiques.
