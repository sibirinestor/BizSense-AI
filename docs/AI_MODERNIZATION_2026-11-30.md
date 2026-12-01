# Modernisation de l'intelligence BizSense AI

**Date :** 2026-11-30  
**Périmètre :** backend FastAPI, pipeline WhatsApp, providers IA, préférences, tests et documentation.  
**Interdits respectés :** aucun commit, push, déploiement, appel API payant, benchmark payant, modification Render/Meta, modification du corpus M5, exposition de secret.  
**Route officielle :** `https://bizsense-backend.onrender.com/webhooks/whatsapp` — chemin inchangé.

---

## 1. État initial de l'architecture

```text
WhatsApp Meta
  → webhook HMAC + idempotence + reprise
  → normalisation message (texte / audio / interactif)
  → onboarding ou conversation liée au commerce
  → machine à états (idle, clarification, confirmation, correction)
  → extracteur déterministe français
      ├─ opérations simples → aperçu → confirmation → transaction_service
      ├─ vente détaillée → provider simulé ou Rodium → sale_service
      └─ questions → assistant_insights (chiffres backend)
  → providers IA optionnels (Rodium / OpenAI-compatible)
  → réponse texte ou interactive WhatsApp
```

Constats vérifiés :

- Le moteur financier déterministe est la source de vérité ; les providers IA ne reçoivent pas d'accès base.
- Aucun tool calling générique n'est exposé à un modèle. Les actions sont routées par des règles et des services.
- La mémoire conversationnelle repose sur `Conversation.state` et `PendingConfirmation`, pas sur un historique envoyé au LLM.
- Le français est la langue réellement traitée. `users.preferred_locale` existait mais n'était utilisé que par l'administration/analytics.
- Aucun moteur proactif, scheduler, file de notifications ou historique de notifications n'existait.
- La transcription existe mais reste désactivée par défaut (`TRANSCRIPTION_PROVIDER=none`).
- Aucun TTS n'est câblé.
- Le webhook est robuste : HMAC, idempotence `WebhookEvent`, reprise après redémarrage, verrou par expéditeur, limite de corps, protection SSRF des médias, fenêtre de service 24 h.
- Un défaut de production a été confirmé dans le working tree : le middleware proxy n'exemptait que `/api/whatsapp/webhook`, pas les deux chemins Meta. Un déploiement tel quel aurait renvoyé `403 Forbidden` avant la route.

### Neuf écarts confirmés (A–I)

Le dépôt ne contient pas de liste A–I unique et à jour. Les neuf écarts confirmés dans le code actuel sont donc numérotés ici pour cette revue :

| Réf. | Écart confirmé | État |
|---|---|---|
| A | Pas de tool calling générique ni de catalogue d'outils transmis au modèle | Ouvert, assumé par conception |
| B | Pas d'historique conversationnel envoyé au LLM | Ouvert ; l'état déterministe reste la référence |
| C | Anglais non opérationnel pour les écritures financières | Fondation ajoutée ; lectures seules et confirmations `yes`/`no` ; écritures non validées |
| D | Éwé et Mina non validés, et parfois confondus | Séparés dans les préférences/statistiques ; bloqués par corpus natifs |
| E | Aucun moteur proactif | Bloqué par scheduler, consentement et templates |
| F | Aucun TTS | Absent, aucun provider câblé |
| G | Quota IA par commerce non atomique | Ouvert ; seul le webhook est limité par IP |
| H | Exemption proxy incomplète pour Meta | **Corrigé localement** |
| I | Documentation d'actions et statuts multilingues incomplète | **Complétée** |

---

## 2. État final de l'architecture

```text
WhatsApp Meta
  → webhook HMAC + idempotence + reprise
  → middleware proxy : health, privacy et chemins Meta exemptés
  → normalisation message
  → commande de langue explicite ? → préférence utilisateur + réponse honnête
  → onboarding / conversation
  → machine à états
  → extracteur déterministe / vente / questions chiffrées
  → providers IA optionnels, sorties validées
  → réponse WhatsApp
```

Changements structurants :

- L'exemption proxy est centralisée dans `_is_proxy_exempt_path()` et couvre exactement `/webhooks/whatsapp`, `/api/webhooks/whatsapp`, `/health`, `/health/ready` et `/privacy`. L'ancien alias `/api/whatsapp/webhook` n'existe pas dans le routeur et n'est plus exempté.
- Les commandes de langue sont traitées avant toute écriture et ne cassent pas un aperçu en attente.
- La préférence de langue est persistée dans `users.preferred_locale` et peut être modifiée par WhatsApp ou par `PATCH /api/auth/me/preferences`.
- L'anglais dispose d'une aide, d'un menu, de petites réponses traduites, de consultations en lecture seule et des confirmations `yes`/`no`. Les écritures, aperçus et confirmations financières restent français.
- L'Éwé et le Mina sont deux langues distinctes, reconnues et enregistrées séparément, mais jamais présentées comme opérationnelles.
- Aucun modèle, provider ou secret n'a été activé.

---

## 3. Fonctionnalités réellement améliorées

1. **Webhook officiel protégé contre le middleware proxy** : l'URL Meta reste accessible en production sans secret Cloudflare, tout en gardant le HMAC.
2. **Préférence de langue persistante** : commandes françaises et anglaises, audit, aucune écriture financière.
3. **Aide/menu anglais** : réponse honnête sur la limite des confirmations financières.
4. **API de préférences marchand** : `PATCH /api/auth/me/preferences`, avec validation et audit.
5. **Tests de non-régression** sur langue, absence d'écriture, préférence et exemption proxy.

## 4. Fonctionnalités nouvellement implémentées

- `detect_language_command()` et `handle_language_command()`.
- `PATCH /api/auth/me/preferences`.
- `preferred_locale` exposé dans `UserRead`.
- Aide, menu, salutation et remerciement en anglais.
- Exemption proxy testable et documentée.
- Catalogue d'actions et statut multilingue.

## 5. Fichiers créés et modifiés

### Créés

- `backend/app/ai/assistant_language.py`
- `backend/app/tests/test_ai_language_and_proxy.py`
- `docs/ASSISTANT_ACTION_CATALOG.md`
- `docs/ASSISTANT_MULTILINGUAL_STATUS.md`
- `docs/AI_MODERNIZATION_2026-11-30.md`

### Modifiés

- `backend/app/main.py` — exemption proxy centralisée.
- `backend/app/services/message_processor.py` — routage langue, aide/menu anglais.
- `backend/app/api/routes/auth.py` — endpoint préférences.
- `backend/app/schemas/auth.py` — schéma de préférences et `preferred_locale`.

Aucun fichier du corpus M5 n'a été modifié.

## 6. Modèles et providers réellement configurés

Aucun nouveau modèle n'a été sélectionné ou activé. État du code :

| Capacité | Provider | Modèle | Statut réel |
|---|---|---|---|
| Extraction de vente | `simulated` par défaut | déterministe | Opérationnel sans réseau |
| Extraction de vente | Rodium conditionnel | `RODIUM_FAST_MODEL` | Non testé sans clé |
| Reformulation | Rodium conditionnel | `RODIUM_FAST_MODEL` | Non testé sans clé |
| Analyse financière | Rodium conditionnel | `RODIUM_MODEL` | Non testé sans clé ; provider simulé testé |
| Transcription | aucun par défaut | — | Non opérationnel par défaut |
| Transcription Rodium | conditionnel | `RODIUM_STT_MODEL` | Non testé sans clé |
| Transcription OpenAI | conditionnel | `TRANSCRIPTION_MODEL` | Non testé sans clé |
| TTS | aucun | — | Absent |

Le modèle par défaut `google/gemini-3.8-flash` est un identifiant présent dans la configuration existante ; il n'a pas été validé par un appel réel dans cette mission.

## 7. État du français, de l'anglais, de l'Éwé et du Mina

- **Français : validé localement.** Parcours d'écriture, clarification, confirmation, consultation et bilan couverts par les tests existants.
- **Anglais : fondation partielle.** Commandes, aide, menu, préférence, confirmations `yes`/`no` et consultations en lecture seule (soldes, ventes, dépenses). Les écritures et aperçus en anglais ne sont pas validés.
- **Éwé : indisponible.** Préférence `ewe` enregistrable séparément, réponse explicite, aucun corpus natif validé.
- **Mina : indisponible.** Préférence `mina` enregistrable séparément, réponse explicite, aucun corpus natif validé.

Voir `docs/ASSISTANT_MULTILINGUAL_STATUS.md`.

## 8. État des actions WhatsApp

| Action | Statut |
|---|---|
| Texte entrant, texte sortant | Opérationnel |
| Notes vocales | Conditionnel à `TRANSCRIPTION_PROVIDER` |
| Téléchargement média sécurisé | Opérationnel, protection SSRF testée |
| Boutons/listes interactifs | Opérationnel, limites Meta respectées |
| Vente / dépense / crédit / remboursement / transfert | Opérationnel avec confirmation |
| Vente détaillée | Opérationnel avec provider simulé |
| Consultation soldes/ventes/dépenses | Opérationnel |
| Bilan hebdomadaire | Opérationnel |
| Doublons et reprises | Opérationnel |
| Fenêtre 24 h | Vérifiée par module ; les envois proactifs ne sont pas implémentés |
| TTS | Absent |
| Pièces jointes hors audio | Réponse explicite, pas d'interprétation |

Voir `docs/ASSISTANT_ACTION_CATALOG.md`.

## 9. État du Proactive AI Engine

**Non implémenté.** Aucun scheduler, event detector, queue, historique ou envoi proactif n'existe.

Blocages réels :

- aucun consentement dédié aux notifications proactives ;
- aucun horaire préféré ni catégorie activable ;
- aucun template Meta approuvé pour un envoi hors fenêtre de 24 h ;
- aucun scheduler durable dans l'architecture actuelle ;
- aucun historique de notification pour la déduplication.

Une implémentation partielle qui enverrait des messages sans ces prérequis serait dangereuse et contraire à la mission. La prochaine étape est un modèle de préférences/consentement, un event detector déterministe, une file idempotente et une livraison uniquement dans la fenêtre ou via template approuvé.

## 10. Résultats détaillés des tests

Exécutés localement avec `backend/.venv` :

| Suite | Résultat |
|---|---|
| `test_ai_language_and_proxy.py` | **10 passed** |
| `test_phase8_mvp_conversation.py` | **11 passed** |
| `test_phase6_whatsapp_webhook.py` + `test_meta_whatsapp_integration.py` | **46 passed** |
| `test_phase3_task4_voice_transcription.py` + `test_phase5_p0_media_ssrf.py` | **35 passed** |
| `test_phase16_multi_tenant_isolation.py` | **9 passed** |
| `test_phase7_auth_email_reset.py` + `test_phase13_phone_auth.py` | **21 passed** |

Total ciblé : **132 tests passés**.  
La suite complète lancée avec un timeout de 540 s n'a pas terminé (environ 31 % affiché, aucun échec visible avant l'interruption) ; elle n'est donc **pas déclarée verte**. Les tests ciblés ci-dessus couvrent les fichiers modifiés et les parcours critiques.

Aucun test n'a contacté Meta, Rodium ou un autre fournisseur payant.

## 11. Fonctionnalités encore bloquées

1. Compréhension et génération des écritures financières en anglais.
2. Éwé et Mina complets, séparés et validés par des locuteurs natifs.
3. Moteur proactif avec consentement, scheduler et templates.
4. TTS.
5. Quota IA atomique par commerce.
6. Validation de production des providers Rodium/STT avec de vraies clés.
7. Confirmation du commit réellement déployé sur Render (accès au tableau de bord nécessaire).
8. Suite de tests complète sans timeout.

## 12. Variables d'environnement nécessaires

Noms uniquement, sans valeurs :

- `APP_ENV`
- `DATABASE_URL`
- `AUTH_SECRET_KEY`
- `PROXY_SHARED_SECRET`
- `WHATSAPP_PROVIDER`
- `WHATSAPP_VERIFY_TOKEN`
- `WHATSAPP_APP_SECRET`
- `WHATSAPP_ACCESS_TOKEN`
- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_BUSINESS_ACCOUNT_ID`
- `FINANCIAL_ANALYSIS_PROVIDER`
- `RODIUM_API_KEY`
- `RODIUM_API_URL`
- `RODIUM_MODEL`
- `RODIUM_FALLBACK_MODELS`
- `RODIUM_FAST_MODEL`
- `RODIUM_STT_MODEL`
- `MESSAGE_UNDERSTANDING_PROVIDER`
- `SALE_EXTRACTION_PROVIDER`
- `TRANSCRIPTION_PROVIDER`
- `TRANSCRIPTION_MODEL`

Ne jamais coller ces valeurs dans un ticket, un log ou une conversation.

## 13. Étapes restantes avant une mise en production

1. Revoir et valider le correctif proxy sur un environnement de préproduction.
2. Vérifier que `PROXY_SHARED_SECRET` est configuré et que l'URL Meta officielle répond sans secret Cloudflare.
3. Faire valider le parcours français complet avec des données de test, puis un pilote contrôlé.
4. Construire et valider le corpus anglais avant d'annoncer l'anglais financier.
5. Construire des corpus Éwé et Mina distincts avec des locuteurs natifs avant toute activation.
6. Décider du consentement, des horaires, des catégories et des templates avant le proactif.
7. Ajouter un quota IA atomique par commerce et une trace d'usage.
8. Configurer un provider de transcription et tester un vocal réel de bout en bout.
9. Exécuter la suite complète avec un timeout adapté et corriger les tests lents.
10. Ne déployer qu'après validation explicite ; aucun déploiement n'a été effectué dans cette mission.

---

## Conclusion

La modernisation livrée est volontairement ciblée : elle corrige un risque de production réel, ajoute une fondation de langue et de préférences persistantes, et documente sans faux-semblant les capacités absentes. Le moteur financier, le corpus M5, la route officielle et les secrets n'ont pas été modifiés. Les fonctions proactives, le TTS, l'anglais financier et le Mina restent bloqués par des prérequis qui ne peuvent pas être simulés honnêtement.
