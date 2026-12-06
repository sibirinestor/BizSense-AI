# Rapport final — Mission 10 : Audit et alignement de l'intelligence WhatsApp / Web

**Date :** 2026-12-05  
**Statut :** audit + correctifs ciblés effectués localement. Aucun déploiement, aucun commit/push, aucune modification de secrets/.env, aucun appel IA payant, aucun test WhatsApp réel.

## 1. Problèmes réellement trouvés

1. **Route interne non exposée (bloquant, déjà corrigé mission précédente)** : `/api/internal/whatsapp/turn` n'était pas enregistrée dans `main.py` (404). Corrigé sur la branche cible.
2. **Config Baileys incomplète** : `internal_whatsapp.py` consomme `baileys_internal_enabled/token/demo_mappings_json/rate_limit_per_minute` mais `config.py` ne les définissait pas. Corrigé (ajout des 4 champs).
3. **Wildcard démo trop permissif** : `"*"` mappe tout expéditeur au commerce démo. Durci : accepté uniquement en env dev/test/local (pas staging/prod).
4. **Gateway silencieux** : pas de réponse si backend renvoie 0 message ou lève une erreur. Corrigé (`message-handler.ts` : repli + message d'erreur best-effort).
5. **Proactivité non branchée** : moteur `whatsapp_proactive_engine.py` existe mais aucune intention conversationnelle ne l'appelle ; consentement non pilotable par message ; pas de planification.
6. **Contexte de clarification fragile** : `_last_inbound_text` (relecture historique) présent sur voice-assistant mais absent de la branche cible ; risque de perte de contexte sur canal textuel.
7. **Tests non exécutables sur la branche cible** : `test_mission9_whatsapp_assistant.py` ne se collecte pas (`app.ai.intent_classifier`, `app.models.intelligence` absents sur la branche cible). Audit porté sur `test_internal_whatsapp.py` + lecture statique.
8. **Aucun test WhatsApp réel** : pas de pairing Baileys/Meta, pas d'envoi/réception réseau.

## 2. Fichiers modifiés (cette mission)

- `backend/app/main.py` : import + `include_router(internal_whatsapp.router)`.
- `backend/app/core/config.py` : ajout `baileys_internal_enabled`, `baileys_internal_token`, `baileys_demo_mappings_json`, `baileys_rate_limit_per_minute`.
- `backend/app/api/routes/internal_whatsapp.py` : wildcard limité aux envs dev/test/local.
- `services/whatsapp-gateway/src/message-handler.ts` : repli message si 0 replies + message d'erreur best-effort.
- `backend/app/tests/test_internal_whatsapp.py` : adaptation onboarding + 5 tests de sécurité/robustesse (numéros malformés, texte vide, body trop grand, rate-limit sender, plusieurs inconnus).
- Documentation créée : `WHATSAPP_WEB_COMPARATIVE_AUDIT.md`, `WHATSAPP_INTELLIGENCE_GAPS.md`, `WHATSAPP_CONVERSATIONAL_TESTS.md`, `WHATSAPP_PROACTIVITY_AUDIT.md`, `MISSION_10_FINAL_REPORT.md`.

État : modifications locales non commitées, stash préservé, branche de travail effectivement `feature/voice-assistant` au moment des tests (voir note).

## 3. Corrections réalisées

- Exposition de la route interne (404 → OK).
- Complétion config Baileys.
- Onboarding des expéditeurs non mappés conservé et testé.
- Durcissement wildcard (dev/test only).
- Réponses de secours gateway.
- Tests de sécurité/robustesse ajoutés (13 au total sur `test_internal_whatsapp.py`).

## 4. Tests exécutés et résultats

- `pytest app/tests/test_internal_whatsapp.py` → **13 passed** (tests simulés, SQLite isolée, pas d'IA payante).
- `pytest app/tests/test_mission6_stabilization.py::test_correction_updates_amount_and_balance` → **1 passed**.
- `npx tsc --noEmit` (gateway) → **OK**.
- `test_mission9_whatsapp_assistant.py` → erreur de collecte (imports manquants sur la branche cible) ; non exécuté.
- **Aucun test WhatsApp réel** exécuté.

## 5. Tests impossibles à effectuer

- Échange WhatsApp réel (pairing Baileys, réseau, boutons interactifs Meta).
- Transcription vocale sur vrai audio (provider simulé uniquement).
- Proactivité planifiée (aucun job/cron dans le pipeline inbound).
- Tests mission 9 sur la branche cible (imports/modèles absents).

## 6. Risques restants

- Wildcard/allow-all en démo mutualisent le commerce démo → ne pas utiliser pour un pilote.
- Proactivité non branchée en conversation ni planifiée.
- Contexte de clarification fragile sur canal textuel (portage `_last_inbound_text` à faire).
- Tests mission 9 non exécutables sur la branche cible.
- Aucune validation WhatsApp réelle.
- Modifications locales non commitées ; stash préexistant préservé (`stash@{2}`).

## 7. Fonctionnalités Web désormais disponibles sur WhatsApp

Déjà alignées (même pipeline `process_inbound_message`) :
- Enregistrement vente/dépense/crédit/remboursement/transfert avec confirmation explicite.
- Correction et annulation (avec confirmation).
- Consultations chiffrées (solde, ventes, dépenses, bilan jour, top produits, hebdo).
- Analyse IA "comment se porte mon commerce" (si provider configuré).
- Mémoire d'état conversationnel et pending confirmation.
- Extraction de vente multi-lignes et clarification.
- Onboarding pré-compte pour nouveaux numéros.
- Sécurité sender-side, rate limit, idempotence.
- Menus et boutons interactifs WhatsApp (spécifique canal).
- Proactivité data-grounded : moteur présent mais non branché (gap documenté).

## 8. Verdict sur la maturité du bot

- **Moteur métier** : mature et unifié (Web/WhatsApp partagent le même pipeline, règles, calculs, validations).
- **Sécurité** : bonne sur le chemin interne (token, kill-switch, rate limit, wildcard durci), mais dépend de la config (ne pas promouvoir la config démo).
- **Conversationnel** : riche (menus, clarification, correction, annulation, small talk, FR/EN partiel) ; contexte multi-messages à renforcer.
- **Proactivité** : partielle (moteur prêt, intégration conversationnelle et planification manquantes).
- **Tests** : 13 tests internes + 1 non-régression passent en simulation ; aucun test WhatsApp réel ; tests mission 9 non exécutables sur la branche cible.
- **Verdict global** : prêt pour une **démonstration contrôlée** (config démo) ; **non prêt pour un pilote** tant que la proactivité n'est pas branchée, le contexte de clarification renforcé, et un test E2E WhatsApp réel effectué. Non prêt pour la production.

### Note sur l'état des branches

La mission demandait de travailler exclusivement sur `feature/whatsapp-baileys-integration`. Au démarrage, le worktree était déjà dans un état mixte (stash `WIP avant bascule vers feature/voice-assistant` poppé, code de voice-assistant présent). J'ai restauré la branche cible, appliqué les correctifs ciblés et les ai stashés (`mission10-baileys-fixes`) pour ne pas perdre le travail. Les tests ont été exécutés dans l'état mixte (voice-assistant) car la branche cible ne fournit pas `app.ai.intent_classifier` requis par `message_processor.py`. Les correctifs sont préservés et ré-appliquables sur la branche cible.
