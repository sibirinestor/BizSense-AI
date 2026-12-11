# Architecture du bot conversationnel BizSense AI

Document de cartographie (Phase 0, lecture seule du code au commit `194f7ca`, mis à jour pour l'état de décembre 2026).
Objectif : permettre à un nouveau développeur de comprendre qui fait quoi, où vivent les états, et où l’argent s’écrit réellement — sans dépendre de l’auteur initial.

## 1. Vue d’ensemble

```
Utilisateur (WhatsApp / Web)
  ├─ Meta Cloud  → POST /webhooks/whatsapp        (whatsapp_webhook.py)
  ├─ Baileys     → POST /api/internal/whatsapp/turn | /audio-turn  (internal_whatsapp.py)
  │                └─ gateway TS : messages.upsert → sendTurn → réponse collectée → envoi socket
  ├─ Web classique (page Assistant WhatsApp) → POST /api/assistant/text/turn (assistant_text.py)
  ├─ Web voix    → POST /api/assistant/voice/turn  (assistant_voice.py)
  └─ Simulation  → POST /api/simulate/whatsapp    (simulate.py, tests/dev uniquement)

                    │
                    ▼
        process_inbound_message()  — services/message_processor.py
                    │
        ┌───────────┼────────────────────┐
        ▼           ▼                    ▼
   Vente (sale_   Extraction        Consultation /
   conversation) déterministe       planner / menus
        │           │
        └─────┬─────┘
              ▼
   PendingConfirmation en DB (pending_confirmations)
              │  confirmation explicite (1 / bouton lié au pending)
              ▼
   confirmation_service.confirm_pending / sale_service.confirm_sale
              │
              ▼
   apply_operation_to_accounts()  ← point UNIQUE de mutation soldes/créances
              │
              ▼
   Transaction / Sale / CustomerReceivable / Stock  (PostgreSQL = source de vérité)
```

Le LLM ne calcule jamais un solde et n’écrit jamais une opération : il propose (extraction/rewriter/planner), le déterministe re-vérifie, l’humain confirme, le backend écrit.

## 1bis. Schéma des flux

```mermaid
flowchart TD
    U[Utilisateur WhatsApp / Web] -->|webhook Meta| W[whatsapp_webhook]
    U -->|gateway Baileys| G[internal_whatsapp /turn]
    U -->|assistant web| A[assistant_text / assistant_voice]
    W --> P[process_inbound_message]
    G --> P
    A --> P
    P -->|vente ?| S[sale_conversation_service]
    P -->|sinon| D[extraction déterministe]
    S -->|brouillon| PC[(pending_confirmations)]
    D -->|proposition| PC
    P -->|clarification nécessaire| C[clarification + question]
    C -->|réponse fusionnée| D
    PC -->|confirmation explicite<br/>1 / bouton lié au pending| CF[confirm_pending / confirm_sale]
    CF -->|verrou ligne + idempotence| AO[apply_operation_to_accounts]
    AO --> DB[(PostgreSQL<br/>Transaction / Sale / CustomerReceivable)]
    DB --> R[réponse : texte complet + boutons si canal interactif]
```

## 2. Entrées HTTP (toutes convergent sur `process_inbound_message`)

Routers enregistrés dans `backend/app/main.py` (chaque router porte son préfixe).

| Entrée | Fichier | Auth | Provider de réponse | Canal |
|---|---|---|---|---|
| `POST /webhooks/whatsapp` (+3 alias) | `api/routes/whatsapp_webhook.py:372` | Signature HMAC Meta ; claim `WebhookEvent` anti-doublon ; rejeté en mode `hybrid` | `WhatsAppCloudProvider` | `whatsapp` |
| `POST /api/internal/whatsapp/turn` | `api/routes/internal_whatsapp.py` (`receive_turn`) | Token interne (`_authorize_internal_request` : IP limiter, ≥32 car., kill-switch) | `CollectorProvider` (collecte) ou hybride Cloud si configuré | `baileys_demo` |
| `POST /api/internal/whatsapp/audio-turn` | idem (`receive_audio_turn`) | idem | idem + transcription | `baileys_demo` |
| `POST /api/simulate/whatsapp` | `api/routes/simulate.py:25` | Utilisateur vérifié + `WHATSAPP_PROVIDER=simulated` obligatoire (404 sinon) | Provider configuré (simulé en test) | `whatsapp_simulated` |
| `POST /api/assistant/text/turn` | `api/routes/assistant_text.py:105` | Utilisateur vérifié ; `Idempotency-Key` optionnelle (générée si absente) | `LocalVoiceProvider` (en mémoire) | `web_text` (page WhatsApp classique) |
| `POST /api/assistant/voice/turn` | `api/routes/assistant_voice.py:158` | Utilisateur vérifié ; `Idempotency-Key` **requise** (`voice_turn_service.claim_turn`) | `LocalVoiceProvider` | web voix |

Routes adjacentes (pas d’ingestion de tour) : `GET /api/conversations`, `GET|POST|PATCH /api/pending-confirmations` (confirm/cancel/edit web via les mêmes services, aucun envoi WhatsApp), `GET /api/whatsapp/status`, `POST|DELETE /api/whatsapp/link*`, supervision admin `GET /api/admin/whatsapp/*` (lecture seule, auditée).

Gateway Baileys (`services/whatsapp-gateway/`) : `GET /health` (état réel lié/connecté), `POST /send` (envois **initiés par le backend** uniquement : OTP, notifications proactives — token interne timing-safe), `GET /pairing-qr?token=…`. Les réponses conversationnelles ne passent **pas** par `/send` : FastAPI les retourne dans la réponse HTTP du `/turn`, la gateway les envoie sur son socket (`sendBaileysReply` : texte complet d’abord, puis interactif).

## 3. État conversationnel : double source de vérité

- `Conversation.state` (`ConversationState`) est réconciliée à chaque tour avec la ligne `PendingConfirmation` active (`_handle_turn`) : état « en attente » sans pending actif → retour `IDLE` (une vente expirée ne peut pas être confirmée par un vieux « 1 »).
- Les handlers retournent `(messages, new_state)` ; seul `process_inbound_message` applique l’état au commit. Le routeur web dispose d’un `_close_conversation` séparé.
- États : `IDLE`, `PROCESSING_MESSAGE` (transitoire), `AWAITING_TRANSACTION_CONFIRMATION/CORRECTION`, `AWAITING_CLARIFICATION`, `AWAITING_SALE_CLARIFICATION/CONFIRMATION/CORRECTION`. (`AWAITING_ACCOUNT_DECLARATION` n’est jamais assigné par le processeur.)

Sérialisation : `conversation_serialized(key)` (verrou `asyncio` en mémoire, **mono-worker**) est prise par l’appelant (routes interne/web), pas par `process_inbound_message` ni le webhook Meta (verrou propre par expéditeur). En multi-worker, la garantie repose sur les verrous DB + l’idempotence.

## 4. Pending confirmations : stockage, expiration, ids d’idempotence

Table unique `pending_confirmations`, 3 `kind` : `transaction_preview`, `sale_preview`, `transaction_cancellation`. Payload JSON (colonne texte) : `PendingConfirmationPayload` (transactions) ou `SaleDraftPayload` (ventes). Pas de contrainte « un seul actif » en DB : le plus récent `PENDING` fait foi ; les anciens sont supersédés par statut. Expiration paresseuse (30 min par défaut, prolongée à chaque correction), vérifiée dans `get_active_pending_confirmation`, `confirm_pending`, `cancel_pending`, `apply_correction`.

Chaîne anti-double-clic (de la plus externe à la plus interne) :

1. Sérialisation par conversation chez l’appelant.
2. Déduplication inbound sur `Message.external_message_id` (unique par conversation) : message déjà `PROCESSED` → `duplicate=True`, rien n’est renvoyé ni réécrit.
3. Boutons interactifs liés au pending : `confirm:{pending_id}:confirm|modify|cancel` acceptés **uniquement** si l’id égale le pending actif ; anciens boutons/menus → refus explicite, état préservé. Les ids legacy nus (`confirm`) sont rejetés.
4. Verrou ligne `FOR UPDATE` sur le pending (`lock_instance`) à la confirmation/annulation.
5. Garde de statut : déjà `CONFIRMED` → retour « déjà confirmée » avec les transactions existantes.
6. Clés d’idempotence par écriture : `pending:{pending_id}:op:{index}` (transactions), `sale:{sale_id}:paid|credit` (vente), `reversal:{tx_id}` (annulation) — chacune revérifiée en pré-insertion + contrainte unique DB `(business_id, idempotency_key)`.

`source_message_id` (PK interne du message entrant) est une **linéage**, copiée sur `Transaction`/`Sale` — ce n’est pas une clé d’idempotence.

Trous connus (audit, non corrigés faute de fichiers propres) : `apply_correction`, la clarification/correction vente et la résolution du pending d’annulation mutent le pending **sans** `lock_instance`, en s’appuyant sur la sérialisation appelant.

## 5. Extraction : déterministe d’abord, LLM borné

- **Déterministe** (`DeterministicTransactionExtractor`, `transaction_extraction.py`) : parsing français par règles, **toujours disponible**, aucune écriture DB. C’est le chemin par défaut et le filet de sécurité (revérification après LLM).
- **Vente LLM** (`sale_extraction.py`) : tentée avant le déterministe, uniquement si le message ressemble à une vente, ≤1 opération détectée déterministe, montant non négatif. Le backend recalcule ensuite la sémantique (prix unitaire, paiement, dates, champs manquants) — la sortie LLM ne fait pas autorité.
- **Rewriter** (`understand_message`) : uniquement si le déterministe trouve 0 opération avec un montant présent ; ancrage montant vérifié.
- **Planner conversationnel** (Haiku) : uniquement si le message n’est pas une nouvelle transaction.

Routage (à ne pas modifier sans autorisation distincte) : `core/config.py` + passerelle `services/ai_gateway/registry.py` (allowlist fermée `provider:model`). Défauts : extraction vente `simulated`, rewriter `none`, planner `none`/`anthropic/claude-haiku-5-5`, modèle rapide Rodium `google/gemini-3.8-flash`, analyse financière `none`. Haiku n’est **pas** enregistré pour `extract_sale`.

## 6. Écritures financières : un seul primitive

Après confirmation explicite uniquement :

- **Chemin A (conversation)** : `confirm_pending` → `apply_operation_to_accounts` (`confirmation_service.py:373`) → deltas via `financial_rules.evaluate_operation`, `FinancialAccount.current_balance += delta` (comptes verrouillés), `CustomerReceivable.outstanding_amount = amount` (vente à crédit) ou `-= amount` avec rejet du sur-paiement (remboursement).
- **Chemin B (vente)** : `create_sale` (totaux recalculés backend, `amount_due = total − paid`) → `confirm_sale` → même primitive pour les jambes payée/crédit + déduction stock (`StockMovement`).
- **Chemin C (API/manuel)** : `create_manual_transaction` → même primitive.
- **Remboursement direct** (`receivable_service.repay_receivable`) contourne la primitive mais applique les mêmes mutations verrouillées.
- **Correction** : delta de solde + ligne `TransactionCorrection` (types liés vente/créance refusés). **Annulation** : transaction inverse `reversal_of_id`, origine conservée `CONFIRMED` dans l’historique.

Soldes : `current_balance` est **stocké et muté incrémentalement** aux sites ci-dessus. La vérité recalculée existe : `compute_account_balances` (`financial_integrity.py`) rejoue les flux confirmés signés (crédit ≠ encaissement, transferts neutres sur le CA) ; `audit_business_balances` compare stocké vs recalculé. `outstanding_amount` est stocké/muté (pas de recalcul depuis les transactions).

## 7. Transcription et voix

Audio (web ou WhatsApp) → octets en mémoire (jamais écrits sur disque côté web) → provider STT via passerelle (`feature="transcribe_audio"`, routage `rodium|openai|groq` + fallbacks ordonnés, config `core/config.py:192+`) → texte brut conservé sur le message entrant → `_normalize_voice_transcript` (anti-répétitions immédiates uniquement, **aucune correction de montant**) → pipeline texte normal. La gateway Baileys exige `ffmpeg` dans son image pour convertir les notes vocales avant envoi au backend.

**Réponses vocales (TTS)** : un service serveur optionnel existe (`services/tts.py`, `tts_provider=none` par défaut = aucun audio généré). Fournisseurs supportés : endpoint compatible OpenAI `/audio/speech` (modèle instructable type `gpt-4o-mini-tts`, les instructions d'accent ne sont envoyées qu'aux modèles `gpt-4o`) et **ElevenLabs** (`POST /v1/text-to-speech/{voice_id}`, sortie `opus_48000_128` par défaut, réglages de voix optionnels). Sur Meta, après un message vocal entrant, le webhook envoie une **note vocale complémentaire** synthétisée depuis la dernière réponse texte (bornée, upload `audio/ogg`, `voice=True`) — échec silencieux vers le texte seul, jamais de double réponse contradictoire. Les instructions par défaut demandent un français clair à accent ouest-africain naturel ; la qualité réelle dépend du fournisseur/voix configurés et doit être auditionnée. Pour ElevenLabs, la voix est désignée par `ELEVENLABS_VOICE_ID` (repli `TTS_VOICE` hors valeur OpenAI `alloy`) — aucune voix n'est présumée : sur le palier gratuit, l'API inclut des crédits (10 000 caractères sur Multilingual v2, 20 000 sur les modèles Turbo au moment de la vérification) mais **les voix de la Voice Library ne sont pas utilisables via l'API en Free** et l'usage commercial relève des offres payantes ; il faut donc choisir une voix du compte accessible via API et l'auditionner avant activation marchande. Côté Baileys, la gateway ne transporte pas encore d’audio de réponse (texte seul, limitation documentée). Indice de langue STT : la locale utilisateur (`fr/en/ewe/mina`, repli `fr`) est transmise au fournisseur (sauf mina→auto-détection pour Groq/Whisper qui ne liste pas cette langue) ; aucune mesure WER sur Mina/Éwé réels n’a encore été faite. Les réponses vocales du Web utilisent la synthèse du navigateur (`src/lib/speech.js`) en privilégiant les voix françaises africaines quand l’appareil les expose (`pickFrenchVoice`).

**Documents (PDF/images)** : la gateway télécharge les photos/PDF privés autorisés (bornés à 10 Mo) et les envoie à `POST /api/internal/whatsapp/document-turn`. Le backend extrait le texte localement — couche texte PDF (`pypdf`, 5 premières pages), sinon OCR `tesseract` (fra+eng) sur l’image ou les pages rendues par `pdftoppm` — puis injecte ce texte dans le pipeline conversationnel normal : proposition → aperçu → confirmation explicite, jamais d’écriture automatique depuis un document. Échec explicite typé si aucun texte lisible (photo à refaire), format inconnu ou OCR indisponible. Les achats de stock explicites extraits d’une facture suivent la règle bornée FIN-2 (mouvement seulement si produit unique suivi, quantité explicite et montant cohérent, total étiqueté reconnu).

**Invariant double-canal (Baileys ↔ Meta Cloud)** : toute fonctionnalité conversationnelle nouvelle doit fonctionner sur les deux canaux sans code spécifique au canal dans le moteur — seul l’adaptateur d’entrée/sortie diffère (gateway Baileys vs webhook Meta + provider Cloud). Le webhook Meta télécharge et extrait les images/PDF via le même service `document_extraction`, les réponses boutons/listes passent par `WhatsAppCloudProvider.send_interactive`, et le mode hybride conserve l’entrée Baileys avec les interactifs sortants par Cloud. Hors fenêtre de 24 h côté Meta, les messages proactifs exigent un template approuvé (`send_template`) : c’est le seul point où la parité dépend de la configuration du compte, pas du code.

## 8. Diagnostic (problèmes connus au moment de l’audit)

| Problème | Fichier | Risque | Traitement |
|---|---|---|---|
| Verrous absents sur correction/clarification vente/résolution d’annulation | `confirmation_service.py` (`apply_correction`), `sale_conversation_service.py` (`handle_sale_clarification`, `handle_sale_correction`), `message_processor.py` (`_handle_cancellation_confirmation`) | Race entre tours concurrents sur le même pending | **Corrigé dans le lot « sécurisation »** : `lock_instance` en tête des 4 fonctions (même patron que `confirm_pending`), hunks séparés des préexistants, tests spy `lock_instance` (phase2/phase1/task8). Validation `FOR UPDATE` réelle : PostgreSQL uniquement |
| `customer_choice` (choix parmi homonymes) | `services/sale_conversation_service.py:1092` | Client deviné sur ambiguïté | **Vérifié sûr au niveau unitaire ce lot** : hors-limites/non-numérique → aucun choix ; choix valide borné au même `business_id` (test `test_customer_choice_invalid_answers_do_not_guess`) ; parcours heureux déjà couvert (`test_duplicate_customer_names_require_selection`) |
| Montants multiples/ambigus → clarification bloquante générique | `services/transaction_extraction.py:1330` | UX : reformulation exigée | Comportement sûr conservé ; amélioration lot séparé |
| Signature webhook ignorée hors production si secret vide | `api/routes/whatsapp_webhook.py:416` | Dev/test uniquement (`APP_ENV` non-prod) | À durcir si `APP_ENV` mal réglé en staging |
| `inboundText` tronque à 4000 car. = limite `TurnRequest` | `services/whatsapp-gateway/src/security.ts:64` | Message vocal long rejeté 422 | Aligner les limites (lot gateway) |
| `ffmpeg` absent de l’image gateway | `services/whatsapp-gateway/Dockerfile` | Notes vocales Baileys non transcrivées | **Corrigé dans ce lot** |
| Pipeline `/turn` et `/audio-turn` dupliqué | `api/routes/internal_whatsapp.py` | Divergence future | **Dédupliqué dans ce lot** (`_execute_turn`), 24 tests verts avant/après |
| Page Web WhatsApp : le chat live est branché sur l’assistant web réel (`assistantApi.textTurn` → `/api/assistant/text/turn`), plus sur `/simulate` | `src/pages/WhatsApp.jsx`, `src/lib/store.jsx` | Confusion démo/produit | **Corrigé** : canal `web_text`, même moteur que WhatsApp ; le mode texte séparé a été retiré de l’UI |
| Appelant externe de `proactive-sweep` absent du dépôt | `api/routes/internal_whatsapp.py:454` |job cron invisible dans le repo | À documenter côté infra (Cloudflare) |
| Rendu boutons Android depuis compte personnel Baileys | gateway/WhatsApp | Boutons invisibles malgré envoi accepté | Test WhatsApp Web / numéro Cloud ; pas de correctif code possible côté émetteur personnel |

## 9. Tests de référence (par responsabilité)

Extraction : `test_phase2_extraction.py`, `test_amount_and_multi_operation_reliability.py`, `test_lot3_voice_corrections.py`.
Vente/LLM : `test_phase3_task8_sale_conversation.py`, `test_conversation_planner.py`, `test_ai_gateway.py`.
Écritures/soldes/créances/stock : `test_phase2_confirmation.py`, `test_p0_1_receivables_consistency.py`, `test_phase6_transaction_correction.py`, `test_p0_2_reversal_signs.py`.
Voix : `test_phase3_task4_voice_transcription.py`, `test_transcription_fallback.py`, `test_voice_pending_decisions.py`.
Canaux : `test_internal_whatsapp.py`, `test_phase6_whatsapp_cloud.py`, `test_phase1_simulation.py`.
Gateway TS : `npm test` + `npm run typecheck` dans `services/whatsapp-gateway/`.

## 10bis. Lots récents, décisions ouvertes et protocoles

**FIN-1 (PostgreSQL réel)** : `test_pg_financial_concurrency.py` exécuté sur PostgreSQL 18 local isolé (`BIZSENSE_TEST_POSTGRES_URL`) — **11 passed** (corrections/annulations simultanées, correction-vs-annulation, transferts opposés, même clé d’idempotence, rollback milieu d’écriture, isolation inter-commerce, remboursements simultanés, création de comptes concurrente, double confirmation). Sans cette variable, les 11 tests sont *skipped* — ne jamais les compter comme réussis.

**WA-1 (limites de messages)** : plafond harmonisé à **4096 caractères** (limite d’un message texte WhatsApp) entre gateway (`MAX_PRIVATE_TEXT_LENGTH`, réponses filtrées à 4096) et backend (`TurnRequest._MESSAGE_LIMIT`). Un texte privé éligible mais trop long n’est **jamais tronqué ni ignoré** : la gateway répond une demande explicite de reformulation sans toucher à FastAPI ; côté backend, >4096 → 422. Les transcriptions audio longues suivent leur propre chemin (pas de `TurnRequest`).

**FIN-2 — `STOCK_PURCHASE` et stock (implémenté borné)** :
`apply_operation_to_accounts` crée un `StockMovement` IN (et incrémente `Product.quantity`) **uniquement si** : le parseur déterministe identifie produit + quantité dans la description, le montant de l’opération est cohérent (total de ligne ou quantité × prix unitaire), et exactement un produit actif suivi en stock du commerce correspond au nom normalisé. Tout autre cas : l’argent est enregistré, le stock ne bouge pas — jamais de quantité inventée, jamais de produit créé silencieusement. L’idempotence repose sur les garde-fous amont (statut du pending, clés d’écriture) ; `reference_type="stock_purchase"`, `reference_id=None`.

**WA-2 — protocole de validation boutons sur Android (aucun message réel sans autorisation)** :
envoi prouvé côté Baileys (logs `[DEBUG-BUTTONS]` : `interactive_send_accepted`, `<biz>` présent) mais rendu non visible depuis un compte personnel sur Android. Protocole : (1) même compte personnel sur WhatsApp Web → `menu` : liste visible ? (2) numéro Cloud officiel → `menu` depuis le même Android : boutons visibles/grisés ? (3) vérifier confirmation, annulation, ancien bouton après expiration, double clic (aucune double écriture, repli texte si client incompatible). Décision canal (Cloud officiel vs Baileys personnel) soumise à validation humaine — aucun changement de provider automatique. `WHATSAPP_GATEWAY_DEBUG=true` sur la gateway `dev` est temporaire (diagnostic) : à repasser à `false` après validation.

**PROD-1 — cron `proactive-sweep`** : workflow planifié créé dans `.github/workflows/proactive-sweep.yml` (quotidien 06:00 UTC, `POST /api/internal/whatsapp/proactive-sweep` avec `{"force": false}`, secret de dépôt `BAILEYS_INTERNAL_TOKEN` posé). Les planifications GitHub Actions ne tournent que depuis la branche par défaut (`main`) : activation effective après promotion `dev → main` ; `workflow_dispatch` manuel possible avant, à n’actionner qu’en connaissance des destinataires consentis. Checklist staging : `WHATSAPP_APP_SECRET` présent (sinon webhook en 503 — fail-closed vérifié dans le code), `WHATSAPP_PROVIDER` cohérent avec le canal testé, `WHATSAPP_GATEWAY_DEBUG=false` hors diagnostic, `/health` gateway `linked=true/state=connected`.

**PROD-2 — `AWAITING_ACCOUNT_DECLARATION`** : défini dans `enums.py`, référencé uniquement en garde dans `assistant_voice.py:68`, **jamais assigné** par le processeur (grep du dépôt). État dormant, pas un flux incomplet avéré : la déclaration de solde passe par le rapprochement existant. Proposition : le retirer dans un lot dédié *après* vérification qu’aucune ligne `conversations.state` en base ne porte cette valeur (sinon la lecture réconcilie déjà vers `IDLE`) — ne pas supprimer à la légère.

## 10. Règles pour contribuer

1. Ne jamais écrire une opération sans confirmation explicite ; ne jamais annoncer un enregistrement avant le succès backend.
2. Toute nouvelle clé d’écriture doit être idempotente (clé + contrainte unique) et liée au `business_id`.
3. Le LLM propose, le déterministe et le backend décident ; aucun montant/calcul officiel ne vient du modèle.
4. Avant de modifier un fichier, vérifier `git status` : ne pas mélanger ses hunks avec des travaux préexistants non commités.
5. Lancer les suites ci-dessus touchant la responsabilité modifiée ; un refactoring doit passer les tests **avant** modification (caractérisation) puis après, sans en supprimer.
