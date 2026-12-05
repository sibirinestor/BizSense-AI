# Gaps d'intelligence — Assistant WhatsApp vs Web (Mission 10)

## A. Gaps confirmés par lecture de code

1. **Proactivité non accessible en conversation WhatsApp**
   - `answer_whatsapp_proactive()` et `collect_proactive_suggestions()` existent (`whatsapp_proactive_engine.py`) et sont data-grounded (stock faible, créances, baisse ventes, dépenses inhabituelles, top produit, écart caisse, données manquantes, résumé).
   - Aucune intention dans `_handle_turn` n'appelle `answer_whatsapp_proactive`. L'utilisateur WhatsApp ne peut donc pas déclencher les suggestions via un message naturel ("suggestions", "alertes", "que dois-je vérifier ?") ; seul un bilan factuel (`_answer_day_summary`, `_answer_why`) est disponible.
   - Aucun envoi planifié/proactif automatique visible dans le pipeline inbound (les notifications passent par `notify_whatsapp_proactive` + consentement, mais sans déclenchement dans le flux message).

2. **Consentement proactif WhatsApp non pilotable par message**
   - `set_whatsapp_proactive_consent()` existe mais n'est exposé par aucune commande conversationnelle ("activer les alertes WhatsApp", "désactiver").
   - Par défaut `whatsapp_consent=False` → aucune notification WhatsApp proactive n'est jamais créée sans action externe.

3. **Menus/aide : plusieurs chemins, risque de redondance**
   - Menus numérotés (1-7) + guide par chiffre + menu interactif WhatsApp + `HELP_MESSAGE` + `FALLBACK_MESSAGE`. L'expérience est riche mais la duplication de libellés (FR/EN partiel) peut désorienter ; l'anglais ne couvre que l'aide et les consultations en lecture seule.

4. **Contexte de vente multi-messages : dépend de l'historique**
   - `_merge_clarification_answer` et `_handle_clarification` fusionnent la réponse à une question dans le message source. Si l'opération n'a pas créé de pending (aucune opération extraite), le texte source doit être relu depuis l'historique (`_last_inbound_text` présent dans la branche voice-assistant mais **absent** de la branche whatsapp-baileys). Risque : perte de contexte sur un canal purement textuel.

5. **Dépendance config démo pour l'onboarding**
   - L'onboarding pré-compte fonctionne pour un numéro inconnu, mais en démo le wildcard/allow-all mutualise le commerce démo. Pas de scénario "plusieurs commerçants isolés" sans mappings explicites.

6. **Tests non exécutables sur la branche cible**
   - `test_mission9_whatsapp_assistant.py` ne se collecte pas sur `feature/whatsapp-baileys-integration` (imports `app.models.intelligence` résolus côté branche plus récente ; `app.ai.intent_classifier` manquant sur la branche cible). L'audit a donc porté sur `test_internal_whatsapp.py` (13 tests) + lecture statique.

7. **Pas de test WhatsApp réel**
   - Aucun échange Baileys/Meta réel n'a été effectué. Les tests simulent le pipeline via `/api/simulate/whatsapp`.

## B. Gaps de présentation (non bloquants)

- Les réponses de secours gateway (`message-handler.ts`) sont génériques ("Je n'ai pas pu traiter ce message") et ne distinguent pas les erreurs backend.
- Le menu interactif WhatsApp peut rester cliquable dans l'historique et renvoyer `OBSOLETE_MENU_MESSAGE` ; comportement voulu mais peut surprendre.
- Les boutons de confirmation sont liés au pending (bon), mais un ancien bouton donne `OBSOLETE_MENU_MESSAGE` sans rappeler l'action attendue.

## C. Ce qui n'est PAS un gap (déjà aligné)

- Règles financières, calculs, validations, confirmations, annulation, correction : identiques (même pipeline).
- Consultations chiffrées (solde, ventes, dépenses, bilan jour, top produits, hebdo) : identiques.
- Analyse IA "comment se porte mon commerce" : identique (provider commun).
- Mémoire d'état conversationnel et pending confirmation : identiques.
- Extraction de vente multi-lignes et clarification : identiques.
- Sécurité sender-side et rate limit : présents sur WhatsApp (interne).

## D. Priorités recommandées

1. **P1** — Brancher `answer_whatsapp_proactive` dans `_handle_turn` sur des intentions naturelles ("suggestions", "alertes", "que dois-je vérifier", "bilan complet") + commande consentement.
2. **P1** — Ajouter `_last_inbound_text` au pipeline clarification pour préserver le contexte sur canal textuel (portage depuis voice-assistant).
3. **P2** — Exposer un déclenchement planifié (cron/job) pour `notify_whatsapp_proactive` avec consentement, throttling et fenêtre de service.
4. **P2** — Clarifier les messages d'erreur gateway par catégorie (timeout vs 4xx vs 5xx) sans fuite.
5. **P3** — Compléter la couverture anglaise ou documenter explicitement la limitation FR.
6. **P3** — Rendre les tests mission 9 exécutables sur la branche cible (aligner les imports/modèles).
