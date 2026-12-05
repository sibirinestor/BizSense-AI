# Audit comparatif — Assistant Web vs WhatsApp (Mission 10)

**Date :** 2026-12-05 (audit local, statique + exécution ciblée)  
**Branche demandée :** `feature/whatsapp-baileys-integration`  
**Branche de travail effective au moment de l'audit :** `feature/voice-assistant` (voir rapport final — contrainte d'état worktree/stash).  
**Méthode :** lecture de code (`backend/app/services/message_processor.py`, `assistant_insights.py`, `whatsapp_proactive_engine.py`, `sale_conversation_service.py`, `confirmation_service.py`, `internal_whatsapp.py`, gateway `services/whatsapp-gateway/src/*`, routes `simulate.py` / `assistant_voice.py`), exécution de tests ciblés. Aucune modification de prod, aucun secret, aucun appel IA payant.

## 1. Point central (constat de code)

Le Web et WhatsApp partagent **le même pipeline métier** : `process_inbound_message()` (`backend/app/services/message_processor.py`) est utilisé par :
- `POST /api/internal/whatsapp/turn` (gateway Baileys → FastAPI) via `internal_whatsapp.py` (provider `CollectorProvider`, `channel="baileys"`).
- `POST /api/simulate/whatsapp` (simulateur web, canal `whatsapp_simulated`).
- `POST /api/assistant/voice/turn` (assistant vocal web, canal `web_voice`, audio transcrit puis pipeline texte).

Conséquence : compréhension des intentions, extraction, règles financières, confirmations, annulation, correction, contexte de vente, consultations chiffrées, déclaration de solde et garde-fous métier sont **communs**. Les différences sont surtout de **canal/présentation/entrée**.

## 2. Comparaison par capacité

| Capacité | Web (voice/simulate) | WhatsApp (Baileys/Meta) | Écart |
|---|---|---|---|
| Point d'entrée | `assistant_voice.py` (multipart audio), `simulate.py` (JSON) | `internal_whatsapp.py` (JSON interne), `whatsapp_webhook.py` (Meta) | Canal différent, même cœur |
| Auth/identité | Utilisateur authentifié (session/cookie CSRF). Conversation vocale liée au `business_id` autorisé. | Numéro WhatsApp normalisé (E.164) ; mapping serveur-side (`BAILEYS_DEMO_MAPPINGS_JSON`) ou identité liée ; onboarding pré-compte. | WhatsApp dépend du mapping/liaison ; risque wildcard démo (corrigé: dev/test only) |
| Onboarding nouveau numéro | Non (compte déjà authentifié) | Oui : porte d'entrée pré-compte (`_run_pre_account_entry`), création de compte seulement après consentement/confirmation | Spécifique WhatsApp (attendu) |
| Transcription audio | Oui (`AudioTranscriptionProvider`, bytes en mémoire, idempotency key) | Oui dans le pipeline si `message_type=audio` et provider configuré ; gateway Baileys actuel envoie du texte | WhatsApp réel dépend du gateway/provider STT |
| Compréhension NL (ventes/dépenses/crédits/remboursements/transferts) | Oui, extracteur règles + LLM sale extraction + reformulation IA optionnelle | Identique (même code) | Aucun écart moteur |
| Confirmation explicite avant écriture | Oui (`pending_confirmation`, états AWAITING_*) | Identique | Aucun écart |
| Correction / annulation | Oui (`cancel_last`, correction naturelle, boutons/texte) | Identique + boutons interactifs WhatsApp (IDs liés au pending) | WhatsApp a menus/boutons en plus |
| Questions consultation (solde, ventes, dépenses, bilan, top produits) | Oui (`assistant_insights.answer_business_question`) | Identique | Aucun écart |
| Analyse IA "comment se porte mon commerce" | Oui si provider configuré ; message explicite sinon | Identique (`answer_business_question_with_ai`) | Dépend config provider |
| Mémoire contexte conversationnel | État de conversation (`ConversationState`) + pending confirmation + historique messages | Identique (même `Conversation`/`Message`/`PendingConfirmation`) | Aucun écart moteur ; contexte lié à la conversation |
| Vente multi-lignes / clarification | Oui (`sale_conversation_service`, SALE_PENDING_KIND) | Identique | Aucun écart |
| Proactivité (bilan/alertes) | Moteur `whatsapp_proactive_engine.py` existe (suggestions data-grounded, consentement) | Moteur existe mais **non branché dans `process_inbound_message`** pour réponse automatique ; pas de job d'envoi planifié visible dans le pipeline | Écart d'intégration (voir GAPS) |
| Présentation/menu | Frontend vocal (bulle, confirmations UI) | Texte + menu interactif WhatsApp (list/buttons) + fallback texte | Adaptation canal OK |
| Isolation multi-commerçants | Par session utilisateur/business autorisé | Par mapping serveur-side/identité liée ; refus si compte inactif/autre propriétaire | OK si mapping explicite ; risqué avec wildcard démo |
| Idempotence | `external_message_id` (voice idempotency key) + garde doublon DB | `external_message_id` + garde doublon DB (`get_message_by_external_id` processed) | OK |

## 3. Vérifications sécurité (code)

- Route interne refusée sans token valide, sans kill-switch, ou en prod (`internal_whatsapp.py`).
- `business_id` fourni par le gateway rejeté (`422`).
- Sender revalidé E.164, corps limité, texte non vide, `extra=forbid`.
- Rate limit IP + rate limit par sender (DB atomique, pas fallback mémoire).
- Wildcard `"*"` limité aux envs dev/test/local (correctif mission 10) ; mapping explicite inchangé.
- Confirmation financière : pending verrouillé/idempotent (`confirmation_service.py`), annulation refuse si déjà confirmé, expire.
- Aucune écriture financière avant confirmation.

## 4. Limites observées

- Aucune exécution WhatsApp réelle (Baileys connecté à un vrai téléphone) dans cet audit.
- `whatsapp_proactive_engine` calcule des suggestions mais n'est pas exposé comme intention conversationnelle ni comme planificateur d'envoi automatique dans le pipeline message.
- Les tests `test_mission9_whatsapp_assistant.py` ne se collectent pas sur la branche `feature/whatsapp-baileys-integration` (imports/modèles absents sur cette branche) ; ils dépendent d'un état de code plus récent.
- L'UI web "vocale" est une expérience différente (microphone) mais repose sur le même backend ; l'"assistant texte web" n'a pas de route chat texte dédiée équivalente à WhatsApp hors simulateur.

## 5. Conclusion

L'intelligence métier est déjà **majoritairement unifiée** (un seul pipeline). Les écarts WhatsApp ne sont pas des calculs/règles divergents mais des points d'intégration (proactivité non branchée en conversation, onboarding/mapping spécifique canal, dépendance config démo). Le risque principal restant est de configuration (wildcard/allow-all) si porté hors démo.
