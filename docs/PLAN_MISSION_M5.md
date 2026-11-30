# Mission M5 — Plan d’implémentation AI Input / Output

> **Pour les agents d’implémentation :** lire d’abord `docs/AUDIT_TECHNIQUE_M5.md` et `docs/AI_IO_ARCHITECTURE.md`. Ne commencer l’implémentation qu’après validation des décisions produit listées dans l’audit.

**Objectif :** étendre l’assistant BizSense AI avec une gateway IA interchangeable, des entrées structurées, un manager conversationnel multicanal et des sorties texte, avec une voix facultative (D2), sans donner à l’IA de pouvoir financier.

**Architecture :** conserver le monolithe FastAPI et les services financiers existants. Ajouter une couche AI Gateway et des contrats Pydantic stricts, puis migrer progressivement les appels IA actuels derrière cette couche. Le backend reste la source de vérité et le seul exécuteur.

**Stack :** FastAPI, SQLAlchemy, Alembic, Pydantic v2, httpx, pytest, React/Vite, Playwright, providers HTTP compatibles OpenAI, Meta WhatsApp Cloud API.

**Spécification :** `docs/AI_IO_ARCHITECTURE.md`

## Arbitrages M5-0 intégrés

Les douze arbitrages suivants sont validés par le Team Lead. Les libellés `D1` à `D12` sont repris à l’identique dans les lots et dans les documents M5.

| Réf. | Décision | Statut | Lot concerné |
| --- | --- | --- | --- |
| D1 | Français prioritaire ; anglais en deuxième étape ; Éwé/Mina après validation linguistique et technique. Aucune langue annoncée opérationnelle avant validation réelle. | Validé | M5-C, M5-E, M5-F, M5-H |
| D2 | Synthèse vocale facultative ; réponse textuelle toujours disponible ; indisponibilité TTS non bloquante ; jamais de réponse vocale simulée. | Validé | M5-E, M5-F, M5-H |
| D3 | Quota ou limite atteint → blocage du nouvel appel IA ; fonctions financières déterministes maintenues ; pas de bascule automatique contournant une limite ; toute bascule future conforme aux autorisations, quotas, budgets et confidentialité. | Validé | M5-B, M5-H |
| D4 | Traçabilité des coûts par commerçant, fournisseur IA et fonctionnalité (génération, transcription, synthèse vocale, etc.) ; aucun tarif inventé ; coûts réels calculés à partir des données disponibles auprès des fournisseurs. | Validé | M5-B, M5-H |
| D5 | Suppression du fichier audio après transcription réussie ; conservation prolongée uniquement avec consentement explicite ; ne pas conserver inutilement ; rétention des transcriptions textuelles distincte et à préciser. | Validé | M5-C, M5-F, M5-H |
| D6 | Chaque conversation rattachée à un commerce explicitement sélectionné ou confirmé, jamais deviné ; ambiguïté → confirmation avant poursuite ; isolation stricte entre commerces. | Validé | M5-C, M5-D, M5-E |
| D7 | Toute opération IA validée par le backend ; ambigu ou insuffisant → clarification ou confirmation ; aucune écriture sans confirmation explicite ; l’IA n’invente jamais montant, solde ou transaction ; moteur financier déterministe = seule source de vérité. | Validé | M5-C, M5-D, M5-E, M5-H |
| D8 | Corpus Éwé/Mina validé par locuteurs natifs ; vocabulaire commercial et financier local vérifié ; tests terrain avec commerçants ; évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale ; limites et variantes linguistiques documentées. | Validé | M5-C, M5-F, M5-H |
| D9 | Contrat d’événements normalisés indépendant de Meta ; moteur conversationnel non dépendant du format propriétaire ; adaptateur Meta convertissant les événements entrants vers le contrat interne ; séparation claire réception / normalisation / traitement / envoi. | Validé | M5-G |
| D10 | Analyses conservées sous forme structurée avec résultats, période analysée, données ou références ayant servi, statut de complétude et traçabilité de l’origine ; elles ne remplacent jamais les données financières originales. | Validé | M5-E |
| D11 | Délais maximums configurables ; timeouts par opération ou fournisseur ; gestion explicite des erreurs ; information claire si le traitement échoue ; aucun seuil chiffré inventé, valeurs techniques à valider avant implémentation. | Validé | M5-B, M5-F, M5-H |
| D12 | Vérifier l’état avant nouvelle tentative ; ne pas supposer l’échec ; identifiants d’idempotence pour éviter les doublons ; jamais de répétition aveugle d’une opération financière ; distinguer incertitude d’un appel IA de celle d’une opération financière exécutée par le backend. | Validé | M5-B, M5-D, M5-H |

### Points techniques restant à définir

- Seuils de latence et timeouts (D11) : valeurs techniques à proposer puis valider avant implémentation.
- Coûts et tarifs réels (D4) : données à obtenir auprès des fournisseurs, sans tarif inventé.
- Consentement et rétention des transcriptions textuelles (D5) : politique distincte de celle des fichiers audio, à préciser.
- Politique de bascule fournisseur (D3) : conditions, autorisations, quotas, budgets et confidentialité à cadrer avant tout basculement.
- Corpus et seuils Éwé/Mina (D8) : jeu de données, locuteurs natifs, vocabulaire vérifié et seuils d’évaluation à définir.
- Seuils de confiance (D7) : niveaux déclenchant clarification ou confirmation, à valider avant implémentation.
- Providers et modèles exacts : à valider avant implémentation et avant tout appel réel.

### Non implémenté / Non exécuté

- TTS : non implémenté.
- Intégration Meta réelle : non implémentée ; aucun appel réel dans cette passe documentaire.
- Appels fournisseurs réels : non exécutés.
- Persistance structurée des analyses (D10) : non implémentée.
- Contrat d’événements normalisés (D9) : non implémenté.
- Validations externes (recette Meta, STT/TTS réels, coûts réels, mesure de latence réelle, validation native des langues) : **non exécuté**.

## Contraintes globales

- Aucun provider IA ne reçoit d’accès SQL ou de capacité d’écriture.
- Aucun montant financier n’est calculé ou confirmé par l’IA.
- Toute écriture exige une confirmation explicite et repasse par les règles backend.
- **D7** : l’IA n’invente jamais montant, solde ou transaction ; le moteur financier déterministe est la seule source de vérité ; ambigu ou insuffisant → clarification ou confirmation ; toute opération IA est validée par le backend.
- **D1** : français prioritaire ; anglais en deuxième étape ; Éwé/Mina après validation linguistique et technique. Aucune langue n’est annoncée opérationnelle avant validation réelle. Éwé et Mina restent non validées tant que des tests représentatifs et une validation native ne sont pas réalisés.
- **D2** : la synthèse vocale est facultative ; la réponse textuelle reste toujours disponible ; une indisponibilité TTS ne bloque pas le traitement textuel ; jamais de réponse vocale simulée.
- **D3** : quota ou limite atteint → blocage du nouvel appel IA, sans bascule automatique contournant la limite ; les fonctions financières déterministes continuent ; toute bascule future respecte autorisations, quotas, budgets et confidentialité.
- **D5** : fichier audio supprimé après transcription réussie ; conservation prolongée uniquement avec consentement explicite ; ne pas conserver inutilement ; la rétention des transcriptions textuelles est distincte et reste à préciser.
- **D6** : chaque conversation est rattachée à un commerce explicitement sélectionné ou confirmé, jamais deviné ; ambiguïté → confirmation avant poursuite ; isolation stricte entre commerces.
- **D11** : délais maximums configurables, timeouts par opération ou fournisseur, gestion explicite des erreurs et information claire si le traitement échoue ; aucun seuil chiffré inventé, valeurs techniques à valider avant implémentation.
- **D12** : vérifier l’état avant nouvelle tentative, ne pas supposer l’échec, utiliser des identifiants d’idempotence, jamais de répétition aveugle d’une opération financière ; distinguer l’incertitude d’un appel IA de celle d’une opération financière exécutée par le backend.
- Aucun secret ne doit apparaître dans le frontend, les logs, les réponses HTTP ou les prompts externes.
- Aucun appel réel de provider ne doit être utilisé dans les tests unitaires.
- Aucune intégration réelle (Meta, STT/TTS, providers, coûts) ne doit être simulée : ce qui n’est pas réellement appelé est rapporté « non exécuté », sans résultat fabriqué.
- Tout test d’intégration externe non réalisé faute d’accès est rapporté avec le statut « non exécuté » ; aucune réponse IA n’est fabriquée.
- Aucun retry automatique après timeout ou réponse dont la facturation est incertaine (D12) : vérification d’état et identifiants d’idempotence requis avant toute nouvelle tentative.
- Aucune modification destructive des migrations ou données existantes.

## Carte des fichiers

### Fichiers existants à réutiliser

- `backend/app/core/config.py`
- `backend/app/api/deps.py`
- `backend/app/services/message_processor.py`
- `backend/app/services/conversation_service.py`
- `backend/app/services/confirmation_service.py`
- `backend/app/services/financial_rules.py`
- `backend/app/services/financial_analysis_provider.py`
- `backend/app/services/financial_analysis_provider_factory.py`
- `backend/app/services/financial_analysis_service.py`
- `backend/app/services/financial_snapshot_service.py`
- `backend/app/ai/sale_extraction.py`
- `backend/app/ai/message_rewriter.py`
- `backend/app/transcription/base.py`
- `backend/app/transcription/openai_whisper.py`
- `backend/app/integrations/whatsapp_cloud.py`
- `backend/app/messaging/base.py`
- `backend/app/services/audit_service.py`

### Fichiers nouveaux proposés

- `backend/app/ai_gateway/` : contrats, registre, erreurs, politiques et adaptateurs réels.
- `backend/app/schemas/ai_io.py` : contrats M5 versionnés.
- `backend/app/services/ai_usage_service.py` : quotas, compteurs et traçabilité des coûts réels par commerçant/fournisseur/fonctionnalité (D4) ; aucun tarif inventé.
- `backend/app/transcription/` : conserver les providers existants et ajouter les adaptateurs validés ; supprimer le fichier audio après transcription réussie (D5).
- `backend/app/speech/` : TTS facultatif uniquement (D2).
- migrations Alembic pour usage IA seulement après décision de persistance.
- tests dédiés dans `backend/app/tests/test_m5_*.py`.

Les noms sont des points d’insertion proposés ; une revue de structure doit confirmer le découpage avant création.

---

## Lot M5-B — AI Gateway

### Objectif

Créer une abstraction commune pour compréhension, extraction, analyse, STT et TTS facultatif, avec des adaptateurs réels injectables.

### Fichiers concernés

- Créer : `backend/app/ai_gateway/contracts.py`
- Créer : `backend/app/ai_gateway/errors.py`
- Créer : `backend/app/ai_gateway/registry.py`
- Créer : `backend/app/ai_gateway/policy.py`
- Créer : `backend/app/ai_gateway/adapters.py` : adaptateurs réels conformes au contrat `AIProvider`.
- Modifier : `backend/app/core/config.py`
- Modifier : `backend/app/api/deps.py`
- Adapter : `backend/app/services/financial_analysis_provider_factory.py`
- Adapter : `backend/app/ai/sale_extraction.py`
- Adapter : `backend/app/ai/message_rewriter.py`
- Tests : `backend/app/tests/test_m5_ai_gateway.py`

### Dépendances

- aucun nouveau package ;
- réutiliser `httpx`, Pydantic et les providers actuels ;
- conserver les variables historiques pendant la transition.

### Contrats

- `AICapability`
- `AIProvider`
- `AIRequest`
- `AIResponse`
- `AIProviderRegistry`
- `AICallPolicy`

### Tests

- résolution par capability ;
- adaptateur provider réel, erreur explicite si le fournisseur est indisponible ;
- provider désactivé ;
- timeout ;
- erreur HTTP 401/429/5xx ;
- réponse JSON invalide ;
- fallback uniquement selon politique, sans contourner une limite ou un quota (D3) ;
- absence de clé dans exception/log ;
- refus d’une capability non déclarée ;
- quota ou limite fournisseur atteinte → nouvel appel IA bloqué, fonctions financières déterministes maintenues (D3) ;
- aucune bascule automatique contournant une limite ou un quota (D3) ;
- traçabilité des coûts par commerçant, fournisseur IA et fonctionnalité, sans tarif inventé (D4) ;
- timeouts configurables par opération et par fournisseur, erreurs explicitées (D11) ;
- résultat `unknown_after_call` : état vérifié avant nouvelle tentative, identifiant d’idempotence, pas de retry aveugle (D12).

### Critères d’acceptation

- le service d’analyse financière est validé sans réseau par tests de contrat et renvoie une erreur explicite si le provider est indisponible ;
- l’extraction de vente peut utiliser le même registre sans changer son contrat métier ;
- aucun provider concret n’est importé par le Conversation Manager ;
- une erreur provider est normalisée ;
- les tests vérifient zéro requête réseau réelle ;
- aucune bascule ne contourne une limite, un quota, un budget ou une règle de confidentialité (D3) ;
- les coûts tracés reposent sur des données fournisseur réelles disponibles, sans tarif inventé (D4) ;
- les délais et timeouts sont configurables et les erreurs sont gérées explicitement (D11) ;
- un appel au résultat inconnu est vérifié avant toute nouvelle tentative, avec identifiant d’idempotence (D12).

---

## Lot M5-C — AI Input

### Objectif

Normaliser texte/audio, langue, intention, extraction et champs manquants.

### Fichiers concernés

- Créer : `backend/app/schemas/ai_io.py`
- Créer : `backend/app/services/ai_input_service.py`
- Créer : `backend/app/services/language_policy_service.py`
- Modifier : `backend/app/services/message_processor.py`
- Adapter : `backend/app/services/transaction_extraction.py`
- Adapter : `backend/app/ai/sale_extraction.py`
- Adapter : `backend/app/services/financial_rules.py` uniquement si un contrat manque
- Tests : `backend/app/tests/test_m5_ai_input.py`
- Tests : `backend/app/tests/test_m5_language_policy.py`

### Dépendances

- M5-B ;
- `TransactionOperationDraft` ;
- `SaleExtractionDraft` ;
- `AudioTranscriptionProvider`.

### Schémas

- `NormalizedInboundMessage`
- `AudioInput`
- `Transcript`
- `IntentResult`
- `OutOfScopeReason`

### Tests

- message français simple ;
- message multi-opérations ;
- montant seul refusé ;
- moyen de paiement manquant ;
- client manquant pour crédit/remboursement ;
- date future ;
- texte anglais en deuxième étape, non annoncé comme supporté au lancement (D1) ;
- Éwé/Mina refusé proprement tant que la validation linguistique et technique n’est pas réalisée (D1/D8) ;
- fichier audio supprimé après transcription réussie, conservation prolongée seulement avec consentement explicite (D5) ;
- commerce non sélectionné ou ambigu → confirmation avant poursuite (D6) ;
- montant, solde ou transaction jamais inventé par l’IA ; champs insuffisants → clarification (D7) ;
- vocabulaire commercial et financier Éwé/Mina vérifié par des locuteurs natifs (D8) ;
- prompt injection dans le texte ;
- JSON provider avec champ supplémentaire ;
- montant inventé par le provider ;
- extraction déterministe prioritaire.

### Critères d’acceptation

- aucune sortie AI Input ne peut être écrite directement ;
- toute opération proposée est validée par Pydantic puis `validate_operations()` ;
- les champs manquants produisent une question compréhensible ;
- les demandes hors périmètre ne déclenchent aucun appel financier ;
- les messages non compris retombent sur une réponse sûre ;
- aucune langue n’est annoncée opérationnelle sans validation réelle (D1) ;
- le fichier audio n’est pas conservé inutilement et la rétention des transcriptions textuelles n’est pas déduite automatiquement (D5) ;
- toute conversation est liée à un commerce explicitement sélectionné ou confirmé, avec isolation stricte (D6) ;
- le moteur financier déterministe reste la seule source de vérité (D7) ;
- les limites et variantes Éwé/Mina sont documentées et les évaluations sont séparées (D8).

---

## Lot M5-D — Conversation Manager

### Objectif

Unifier les sessions Web/WhatsApp et sécuriser clarification, proposition, confirmation, annulation et expiration.

### Fichiers concernés

- Créer : `backend/app/services/conversation_manager.py`
- Créer : `backend/app/services/conversation_turn_service.py`
- Modifier : `backend/app/services/message_processor.py`
- Modifier : `backend/app/services/conversation_service.py`
- Modifier : `backend/app/services/confirmation_service.py`
- Modifier : `backend/app/models/conversation.py` seulement si un champ de corrélation est nécessaire
- Migrations : nouvelle migration additive si le schéma évolue
- Tests : `backend/app/tests/test_m5_conversation_manager.py`
- Tests : `backend/app/tests/test_m5_conversation_idempotency.py`

### Dépendances

- M5-B et M5-C ;
- modèles `Conversation`, `Message`, `PendingConfirmation` ;
- services financiers existants.

### Schémas / états

- conserver les enums existants ;
- introduire un `correlation_id` de tour si nécessaire ;
- ne pas renommer les états persistés sans migration et compatibilité.

### Tests

- deux messages identiques ;
- même message Web et WhatsApp ;
- pending d’un commerce inaccessible ;
- bouton d’un ancien pending ;
- expiration ;
- correction puis confirmation ;
- annulation sans écriture ;
- double confirmation concurrente ;
- interruption après réservation puis reprise ;
- consultation pendant confirmation ;
- séparation stricte de deux commerces du même utilisateur ;
- commerce ambigu ou non confirmé → clarification avant poursuite, jamais de commerce deviné (D6) ;
- résultat d’opération inconnu → vérification d’état et identifiant d’idempotence avant nouvelle tentative, sans répétition aveugle (D12).

### Critères d’acceptation

- au plus un pending actif pertinent par conversation ;
- un pending expiré ne peut pas écrire ;
- la confirmation répétée ne crée pas de doublon ;
- la réponse est liée au commerce et à l’utilisateur résolus côté serveur ;
- Web et WhatsApp utilisent les mêmes règles métier ;
- aucune conversation n’est rattachée à un commerce deviné ; ambiguïté → confirmation (D6) ;
- l’incertitude sur une opération financière exécutée par le backend est traitée distinctement de celle d’un appel IA (D12).

---

## Lot M5-E — AI Output

### Objectif

Produire des réponses texte vérifiées, des explications financières et des secours déterministes.

### Fichiers concernés

- Créer : `backend/app/services/ai_output_service.py`
- Créer : `backend/app/services/response_language_service.py`
- Modifier : `backend/app/services/assistant_insights.py`
- Adapter : `backend/app/services/financial_analysis_service.py`
- Adapter : `backend/app/services/message_processor.py`
- Modifier : `backend/app/schemas/financial_analysis.py` uniquement pour compatibilité versionnée
- Tests : `backend/app/tests/test_m5_ai_output.py`
- Tests : compléter `test_phase5_p0_ai_analysis.py`

### Dépendances

- M5-B, M5-C, M5-D ;
- snapshot et résultat d’analyse existants.

### Tests

- texte factuel déterministe ;
- hypothèse étiquetée ;
- référence inconnue ;
- montant discordant ;
- montant non vérifié dans un texte ;
- analyse insuffisante ;
- provider indisponible ;
- fallback sans IA ;
- adaptation française (D1) ;
- conservation des caractères accentués ;
- aucune donnée d’un autre commerce ; commerce résolu explicitement, jamais deviné (D6) ;
- texte canonique disponible même si TTS indisponible ; jamais de voix simulée (D2) ;
- opération IA validée par le backend ; aucune écriture sans confirmation explicite (D7) ;
- analyse structurée persistée avec période, références, statut de complétude et origine, sans remplacer les données financières (D10).

### Critères d’acceptation

- les montants affichés sont issus du backend ;
- les hypothèses ne sont jamais présentées comme faits ;
- le fallback est utile et honnête ;
- le résultat d’analyse est validé avant persistance/affichage ;
- la sortie n’expose pas les champs internes ou secrets ;
- la réponse textuelle reste disponible en toute circonstance ; aucune voix simulée (D2) ;
- l’IA n’invente aucun montant, solde ou transaction et le backend valide toute opération (D7) ;
- les analyses persistées ne remplacent jamais les données financières originales (D10).

---

## Lot M5-F — Voice Engine

### Objectif

Compléter STT et ajouter un TTS facultatif (D2), sans modifier le pipeline financier.

### Fichiers concernés

- Créer : `backend/app/speech/base.py`
- Créer : `backend/app/speech/<provider>.py` pour le provider validé
- Modifier : `backend/app/core/config.py`
- Modifier : `backend/app/api/deps.py`
- Modifier : `backend/app/services/message_processor.py`
- Adapter : `backend/app/transcription/base.py`
- Tests : `backend/app/tests/test_m5_voice_engine.py`

### Dépendances

- M5-B, M5-C, M5-E ;
- provider audio retenu après décision produit ;
- tests audio représentatifs.

### Tests

- MIME accepté/refusé ;
- taille et durée ;
- audio vide ;
- timeout ;
- texte transcrit incertain ;
- TTS texte français, facultatif ;
- TTS indisponible → texte, jamais de réponse vocale simulée (D2) ;
- audio supprimé après transcription réussie ; conservation prolongée seulement avec consentement explicite (D5) ;
- audio non validé en Éwé/Mina → texte/refus (D1/D8) ;
- évaluation séparée reconnaissance / compréhension / synthèse pour Éwé/Mina (D8) ;
- timeouts configurables et erreurs explicitées à l’utilisateur (D11) ;
- aucun appel TTS pour une écriture non confirmée ;
- aucun audio ni secret en logs.

### Critères d’acceptation

- STT et TTS sont des interfaces distinctes ; le TTS reste facultatif (D2) ;
- la réponse texte reste canonique et toujours disponible ;
- le français, langue prioritaire, est validé sur un corpus représentatif (D1) ;
- Éwé/Mina ne sont pas annoncés sans validation native, tests terrain et vocabulaire vérifié ; limites et variantes documentées (D1/D8) ;
- le fichier audio n’est pas conservé inutilement ; la rétention des transcriptions textuelles est distincte et à préciser (D5) ;
- aucun seuil chiffré de latence n’est inventé ; les valeurs techniques sont à valider avant implémentation (D11) ;
- le canal reçoit une réponse de secours déterministe.

---

## Lot M5-G — Intégration des canaux

### Objectif

Brancher la gateway et le Conversation Manager au Web et à WhatsApp sans dupliquer les règles.

### Fichiers concernés

- Adapter : le point d’entrée Web authentifié du backend.
- Modifier : `backend/app/api/routes/whatsapp_webhook.py`
- Modifier : `backend/app/messaging/base.py`
- Adapter : `backend/app/integrations/whatsapp_cloud.py`
- Modifier : `backend/app/services/message_processor.py`
- Tests : `backend/app/tests/test_m5_channel_integration.py`
- Tests : compléter les tests WhatsApp existants
- E2E : `e2e/pilot-e2e.mjs` uniquement pour les parcours Web sans provider réel

### Dépendances

- M5-D, M5-E, M5-F ;
- credentials Meta et provider uniquement pour recette externe, jamais CI.

### Tests

- parcours Web authentifié ;
- webhook signé ;
- mauvais `phone_number_id` ;
- retry Meta après vérification d’état, sans répétition aveugle (D12) ;
- statut de livraison ;
- événements Meta convertis vers le contrat interne normalisé, indépendant de Meta (D9) ;
- séparation réception / normalisation / traitement / envoi (D9) ;
- moteur conversationnel testé sans dépendance au format propriétaire Meta (D9) ;
- audio Meta de test sans appel externe ;
- fallback interactif texte ;
- confirmation via bouton lié au pending ;
- reprise après redémarrage ;
- isolation commerce/utilisateur.

### Critères d’acceptation

- le canal Web ne peut pas envoyer via Meta ;
- le webhook acquitte rapidement et traite en arrière-plan ;
- un événement rejoué ne double ni réponse ni écriture ;
- un provider indisponible n’entraîne pas de 500 financier ;
- le texte et la voix suivent le même pipeline métier ;
- le moteur conversationnel ne dépend pas du format d’événements Meta (D9) ;
- réception, normalisation, traitement et envoi sont clairement séparés (D9).

---

## Lot M5-H — Tests et validation

### Objectif

Valider le contrat, la sécurité, la qualité linguistique, les coûts et les limites avant annonce produit.

### Fichiers concernés

- Créer : `backend/app/tests/test_m5_security.py`
- Créer : `backend/app/tests/test_m5_provider_contracts.py`
- Créer : `backend/app/tests/test_m5_multilingual.py`
- Créer : `backend/app/tests/test_m5_cost_limits.py`
- Modifier : `.github/workflows/ci.yml`
- Modifier : `docs/ENVIRONMENT_VARIABLES.md`
- Modifier : `docs/WHATSAPP_SETUP.md`
- Ajouter la documentation de validation externe dans `docs/` après recette

### Validation

1. tests unitaires sans réseau ;
2. tests d’intégration SQLite ;
3. tests PostgreSQL de concurrence ;
4. E2E Web sans provider externe ;
5. webhook avec événement de test signé, sans appel Meta réel ;
6. recette Meta contrôlée ;
7. recette STT/TTS avec audio représentatif ;
8. revue des logs et secrets ;
9. mesure latence/coût ;
10. validation native des langues ;
11. contrôle des timeouts configurables et du traitement `unknown_after_call` sans appel réel (D11/D12) ;
12. vérification de la traçabilité des coûts sur données locales, sans tarif inventé ni appel fournisseur (D4).

Les étapes 6, 7, 9 et 10 sont marquées explicitement « non exécuté » si les accès nécessaires ne sont pas disponibles (Meta, STT/TTS, coûts réels, latence réelle, validation native des langues) ; aucun résultat n’est inventé et aucun fournisseur n’est déclaré validé sans appel réel. Les tests locaux ne simulent aucune intégration réelle : ils vérifient uniquement les contrats, la sécurité, les quotas, les timeouts et l’idempotence (D1/D8, D3, D4, D11, D12).

### Critères d’acceptation finaux

- suite backend et frontend verte ;
- aucune écriture sans confirmation ;
- aucun accès inter-tenant ;
- aucun secret dans logs/réponses ;
- aucun montant halluciné affiché ;
- quota et blocage du nouvel appel IA testés, sans bascule contournant une limite (D3) ;
- français prioritaire validé ; anglais en deuxième étape ; Éwé/Mina uniquement après validation linguistique et technique (D1/D8) ;
- statut explicite pour anglais, Éwé et Mina ; validations externes non réalisées marquées « non exécuté » (D1/D8) ;
- aucun fournisseur réel requis pour CI ; aucun fournisseur déclaré validé sans appel réel ;
- TTS facultatif : texte toujours disponible, jamais de voix simulée ; recette TTS non exécutée sans accès réel (D2) ;
- coûts tracés par commerçant/fournisseur/fonctionnalité à partir de données disponibles, sans tarif inventé ; mesure réelle non exécutée si les accès manquent (D4) ;
- délais maximums et timeouts configurables, sans seuil chiffré inventé (D11) ;
- résultat d’appel inconnu vérifié avant nouvelle tentative, avec identifiants d’idempotence et sans répétition d’opération financière ; incertitude IA distincte de l’incertitude backend (D12) ;
- documentation de production cohérente avec la configuration effective.

## Ordre de livraison recommandé

```text
M5-B Gateway
   -> M5-C Input
   -> M5-D Conversation Manager
   -> M5-E Output
   -> M5-F Voice
   -> M5-G Channels
   -> M5-H Validation
```

Ne pas commencer M5-F avant d’avoir stabilisé le contrat de texte. Ne pas activer un provider réel en production avant M5-H.

## Découpage de commits recommandé après validation

1. `feat(ai): add provider gateway contracts and real adapters`
2. `feat(ai): normalize input and intent contracts`
3. `feat(conversation): centralize multichannel turn state`
4. `feat(ai): harden deterministic output and financial explanations`
5. `feat(voice): add validated speech adapters`
6. `feat(channels): connect gateway to web and whatsapp`
7. `test(ai): validate M5 contracts security and limits`

Un commit ne doit pas mélanger migration financière, refonte frontend et intégration provider réelle.
