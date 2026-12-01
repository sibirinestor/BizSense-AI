# BizSense AI — Audit technique M5

**Date de l’audit :** 30 novembre 2026  
**Périmètre :** dépôt local, branche `dev`, inspection statique  
**Phase :** audit et conception uniquement  
**Statut :** aucun fichier applicatif modifié par M5

## 1. Conclusion exécutive

Le dépôt possède déjà une base solide pour M5 :

- backend FastAPI/SQLAlchemy fonctionnel ;
- source financière déterministe ;
- confirmation explicite avant écriture ;
- idempotence sur messages, webhooks, transactions et analyses ;
- abstraction partielle des providers ;
- ingestion WhatsApp via Cloud API et canal Web authentifié ;
- transcription audio abstraite avec adaptateurs de providers réels compatibles OpenAI ;
- analyses financières structurées, minimisées et validées côté backend.

M5 ne doit donc pas repartir d’un agent généraliste. La trajectoire recommandée est une **AI Gateway bornée**, placée entre les canaux et les services métier, qui ne produit que des contrats structurés validés. Le backend conserve l’autorité sur les montants, les comptes, les créances, les soldes et toute écriture.

Les **12 arbitrages M5-0 (D1 à D12) ont été validés par le Team Lead** et guident l’ensemble de cet audit. Ils sont détaillés en §12 et déclinés dans les sections concernées.

Les principaux manques sont :

1. pas de gateway transverse pour tous les usages IA ;
2. sélection provider/modèle éclatée dans `deps.py`, `config.py` et plusieurs modules ;
3. absence de registre commun, budgets, quotas et métriques de coût ;
4. absence de détection linguistique et d’implémentation de la politique multilingue validée en D1 ;
5. absence de Text-to-Speech ;
6. `message_processor.py` concentre trop de responsabilités ;
7. état conversationnel persistant mais pas encore conçu comme un manager de session multicanal générique ;
8. tests de provider sans appel externe, aucun parcours réel Meta/STT généralisé, statut non exécuté pour les validations externes ;
9. aucun fournisseur réel ne doit être considéré comme opérationnel uniquement parce que le code existe.

## 2. État du dépôt audité

### 2.1 Structure

| Zone | Constat |
|---|---|
| Frontend | React + Vite dans `src/`, mode réel API et mode démo séparés |
| Backend | FastAPI dans `backend/app/` |
| Persistance | SQLAlchemy, SQLite local, PostgreSQL cible |
| Migrations | Alembic linéaire observé jusqu’à `0027_admin_mfa_pending` |
| Canaux | Web et WhatsApp Cloud |
| IA | analyse financière, extraction de ventes, reformulation de messages |
| Voix | STT abstrait ; pas de TTS |
| Tests | suite backend importante, tests frontend `node:test`, harnais E2E Playwright |
| Déploiement | frontend Cloudflare Pages, backend Render, PostgreSQL managé documenté |

### 2.2 Arbre fonctionnel existant

```text
Canal Web authentifié
  -> session et commerce résolus côté serveur
  -> process_inbound_message()

WhatsApp Cloud
  -> GET/POST /webhooks/whatsapp
  -> signature Meta
  -> WebhookEvent idempotent
  -> traitement background
  -> process_inbound_message()

process_inbound_message()
  -> identité / commerce / conversation
  -> déduplication Message.external_message_id
  -> STT audio éventuel
  -> questions déterministes
  -> AI sale extraction éventuelle
  -> extraction transaction déterministe
  -> PendingConfirmation
  -> confirmation explicite
  -> services financiers
  -> réponse canal
```

## 3. Architecture FastAPI et services

### Réutilisable

- `backend/app/main.py` : montage des routeurs, CORS, limites de corps, headers et observabilité.
- `backend/app/api/deps.py` : injection DB, utilisateur, messaging, extraction de vente et transcription.
- `backend/app/api/routes/whatsapp_webhook.py` : vérification de signature, filtrage `phone_number_id`, déduplication, reprise après redémarrage.
- `backend/app/services/message_processor.py` : pipeline actuel de bout en bout.
- `backend/app/services/conversation_service.py` : résolution commerce/identité/conversation et persistance des messages.
- `backend/app/services/confirmation_service.py` : aperçu, expiration, correction, annulation, confirmation et idempotence.
- `backend/app/services/financial_rules.py` : calcul déterministe des impacts.
- `backend/app/services/transaction_service.py`, `sale_service.py`, `receivable_service.py` : exécution métier.
- `backend/app/services/financial_snapshot_service.py` : snapshot financier de référence.
- `backend/app/services/financial_analysis_service.py` : validation métier, persistance, idempotence et audit des analyses.

### Fragilité structurante

`message_processor.py` mélange :

- protocole de canal ;
- onboarding ;
- STT ;
- détection d’intention ;
- extraction ;
- routage conversationnel ;
- confirmations ;
- réponses utilisateur ;
- appels IA.

Ce fichier doit rester le point d’orchestration pendant M5 pour limiter le risque, mais les nouveaux composants doivent être introduits derrière des interfaces et appelés par lui. Une réécriture complète du pipeline n’est pas justifiée.

## 4. Services IA actuels

### 4.1 Analyse financière

Présent :

- `FinancialAnalysisProvider` dans `financial_analysis_provider.py` ;
- exceptions normalisées : indisponibilité, configuration, authentification, rate limit, timeout, réponse invalide ;
- `RodiumFinancialAnalysisProvider` ;
- factory `build_financial_analysis_provider()` ;
- fallback de modèles Rodium limité ;
- snapshot minimisé sans identité client ni détail de transaction transmis au provider ;
- sortie Pydantic stricte ;
- références financières vérifiées par le backend ;
- montants inventés dans les textes rejetés ;
- score de confiance recalculé côté backend ;
- persistance `AIFinancialAnalysis` et clé d’idempotence.

Limites :

- interface spécifique à l’analyse financière ;
- absence de budget/compteur par commerce ;
- absence de circuit breaker global ;
- absence de TTS et de contrat d’adaptateur générique pour les providers réels ;
- fallback configuré uniquement pour la famille Rodium ;
- pas de catalogue de capacités provider/modèle.

### 4.2 Compréhension de vente

Présent :

- `SaleExtractionProvider` ;
- adaptateur de provider derrière un contrat strict, calculs déterministes côté backend ;
- provider HTTP compatible OpenAI ;
- `SaleExtractionDraft` strict ;
- interdiction de calculer un total définitif par l’IA ;
- résolution catalogue et calculs dans `sale_conversation_service.py`.

Limite importante : cette interface n’est pas encore alignée avec l’analyse financière. Elle doit devenir un adaptateur de la future gateway, pas être supprimée brutalement.

### 4.3 Reformulation de message

Présent :

- `RodiumMessageRewriter` ;
- prompt qui traite le message commerçant comme une donnée ;
- limite de taille ;
- contrôle des montants présents dans la source ;
- retour `None` en cas d’indisponibilité.

Limite : le composant est spécifique à Rodium, n’a pas de budget ni de trace d’usage et n’offre pas de contrat d’intention.

### 4.4 Speech-to-Text

Présent :

- `AudioTranscriptionProvider` ;
- adaptateur STT réel avec erreur explicite si le service est indisponible ;
- `OpenAITranscriptionProvider` compatible multipart ;
- limites MIME/taille/durée ;
- contrôle SSRF pour les URLs de médias ;
- réponses utilisateur de secours ;
- aucune écriture financière avant confirmation.

Limites :

- langue forcée à `fr` dans le pipeline ;
- aucun score de confiance exploité ;
- aucune détection linguistique ;
- pas de politique de rejet ou de reprise par langue ;
- aucun provider STT abstrait sélectionné par registre commun.

### 4.5 Text-to-Speech

Absent. Il faut le concevoir comme un provider séparé de STT. Conformément à **D2**, la synthèse vocale est **facultative** : la réponse textuelle reste toujours disponible et constitue la représentation canonique ; l’audio n’est qu’une représentation de sortie facultative. L’indisponibilité du TTS ne bloque pas le traitement textuel, et aucune réponse vocale simulée ne doit être produite.

## 5. WhatsApp et canaux

### Existant

- `MessagingProvider` est déjà une abstraction de canal.
- les tests unitaires du canal WhatsApp ne font aucun appel réseau et n’inventent aucune réponse Meta.
- `WhatsAppCloudProvider` utilise l’API Graph officielle.
- réponses interactives avec repli texte ;
- confirmation par identifiant de `PendingConfirmation` ;
- webhook signé HMAC ;
- déduplication `WebhookEvent(provider, idempotency_key)` ;
- verrou par expéditeur dans le processus ;
- récupération des événements non terminés sur 24 h ;
- téléchargements audio bornés ;
- liaison WhatsApp ↔ commerce par code à usage unique.

### Non validé

- aucun compte Meta réel dans le dépôt ;
- aucun test réel de livraison, fenêtre de conversation, quota ou template ;
- aucun test audio réel représentatif ;
- le canal est donc **implémenté mais non validé en production**.

### Contrat d’événements normalisés (D9)

Le canal doit reposer sur un **format d’événements normalisés indépendant de Meta** (D9). Le moteur conversationnel ne dépend pas du format propriétaire : un **adaptateur Meta** convertit les événements entrants vers le contrat interne. La séparation est claire entre **réception, normalisation, traitement et envoi**, afin que le reste du pipeline reste indépendant de WhatsApp Cloud.

### Web

Le Web expose :

- lecture des conversations ;
- consultation des pending confirmations ;
- ingestion Web authentifiée ;
- analyses financières ;
- interfaces d’opérations financières.

Le Web ne doit pas appeler directement un provider IA. Il doit appeler le backend, qui applique le même Conversation Manager et les mêmes règles.

## 6. Données, utilisateurs, sessions et isolation

### Réutilisable

- toutes les tables métier portent `business_id` ;
- `get_current_verified_user()` ;
- RBAC et permissions ;
- `resolve_business_id()` / `get_user_business_ids()` ;
- vérification d’accès ressource ;
- JWT avec version de session et empreinte de mot de passe ;
- identités WhatsApp séparées des comptes Web non liés ;
- audit append-only ;
- corrections et annulations par contre-écriture ;
- `source_message_id` sur les transactions ;
- `PendingConfirmation` lié à `business_id` et `conversation_id`.

### Risque M5

Le contexte envoyé à l’IA doit toujours être construit à partir du `business_id` déjà résolu et contrôlé. Aucun appel provider ne doit accepter un `business_id` fourni uniquement par le texte entrant. Le commerce, l’utilisateur, le canal et la conversation doivent être des paramètres d’exécution internes, jamais des faits déduits par l’IA.

Conformément à **D6**, chaque conversation est rattachée à un commerce **explicitement sélectionné ou confirmé** : le commerce n’est jamais deviné, toute ambiguïté déclenche une confirmation avant poursuite, et l’isolation entre commerces est stricte.

## 7. Idempotence et traitements concurrents

### Déjà protégé

- message externe WhatsApp ;
- événement webhook ;
- transaction par commerce + clé ;
- confirmation par `pending_id` ;
- analyse IA par commerce + clé ;
- unicité des comptes financiers ;
- verrous PostgreSQL pour soldes et créances ;
- reprise prudente après crash.

### À compléter pour M5

- clé d’idempotence d’exécution IA distincte de la clé d’écriture financière ;
- identifiant de corrélation commun `conversation_turn_id` ;
- déduplication STT/TTS pour éviter les appels payants en double ;
- budget consommé enregistré par provider, usage, commerce et période ;
- distinction entre « appel non commencé », « appel incertain » et « réponse validée » ;
- circuit breaker pour panne répétée ;
- timeout total de tour conversationnel.

**D12** complète ce dispositif : avant toute nouvelle tentative, l’état de l’appel précédent est vérifié sans supposer l’échec ; des identifiants d’idempotence évitent les doublons et aucune opération financière n’est répétée aveuglément. L’incertitude d’un appel IA est distincte de celle d’une opération financière déjà exécutée par le backend.

## 8. Erreurs, logs et observabilité

Présent :

- logs JSON ;
- `request_id` ;
- redaction de secrets et contenus sensibles ;
- audit métier séparé des logs techniques ;
- erreurs provider sans corps brut ni clé ;
- `/health` et `/health/ready`.

À ajouter pour M5 :

- `ai_provider`, `ai_capability`, `model`, `latency_ms`, `retry_count`, `fallback_used`, `outcome`, coût (`estimated_cost`) calculé à partir des données réelles du fournisseur, sans tarif inventé (D4) ;
- traçabilité des coûts selon trois dimensions (D4) : **commerçant**, **fournisseur IA** et **fonctionnalité** (génération, transcription, synthèse vocale, etc.) ; aucun tarif n’est inventé, les coûts réels sont calculés à partir des données disponibles auprès des fournisseurs ;
- aucun prompt, audio, transcription complète ou réponse brute dans les logs par défaut ;
- métriques de taux d’échec, latence, volume, coût et fallback ;
- événement d’audit pour extraction ayant conduit à une proposition, sans stocker plus de contenu que nécessaire ;
- seuils d’alerte provider et quotas ;
- traces de décision : déterministe, IA structurée, clarification, refus ou hors périmètre.

## 9. Tests existants

### Backend

La suite couvre notamment :

- confirmation ;
- extraction déterministe ;
- ventes ;
- WhatsApp et webhooks ;
- pipeline audio testé sans appel réseau ;
- contrats Rodium validés par tests de contrat sur transport HTTP local, sans appel externe ;
- idempotence ;
- snapshots financiers ;
- isolation multi-tenant ;
- concurrence PostgreSQL ;
- audit, rate limiting et observabilité.

### Frontend

- tests `node:test` pour adapters, métriques, navigation admin et configuration ;
- build Vite dans CI.

### E2E

- `e2e/run.sh` ;
- `e2e/prepare-fixture.sh` ;
- `e2e/pilot-e2e.mjs` ;
- Playwright et captures locales ;
- parcours métier Web, mais pas de boucle IA/voix réelle.

### Gaps de test M5

- contrat commun de gateway ;
- adaptateur provider injectable à tous les usages ;
- timeouts/retries/fallback selon capacité ;
- quotas par commerce ;
- injection de prompt dans texte, audio transcrit et champs libres ;
- langue inconnue et mélange français/anglais ;
- refus Éwé/Mina sans validation ;
- confirmation périmée ou rejouée via canal différent ;
- double traitement entre Web et WhatsApp ;
- TTS indisponible avec repli texte ;
- absence de fuite inter-commerce dans le payload provider ;
- vérification des traces sans secrets ni contenu brut.

Les tests existants sont **exclusivement locaux** : aucun ne simule une intégration réelle (Meta, STT/TTS, fournisseurs IA). Les validations externes sont rapportées avec le statut **« non exécuté »** (voir §13) et ne doivent pas être présentées comme réussies.

Conformément à **D7**, les tests vérifient qu’aucune écriture n’a lieu sans confirmation explicite, que l’IA n’invente jamais montant, solde ou transaction et que le moteur financier déterministe reste la seule source de vérité ; l’ambiguïté ou une confiance insuffisante doit conduire à une clarification. Conformément à **D8**, les tests Éwé/Mina s’appuient sur un corpus validé par des locuteurs natifs, un vocabulaire commercial et financier local vérifié, des tests terrain avec commerçants, et une évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale, avec documentation des limites et variantes linguistiques ; sans validation, la langue reste refusée (D1).

## 10. Configuration actuelle et dette

Les variables IA sont dispersées :

- analyse : `FINANCIAL_ANALYSIS_PROVIDER`, `RODIUM_*` ;
- vente : `SALE_EXTRACTION_*` ;
- transcription : `TRANSCRIPTION_*`, anciens alias `STT_*` ;
- reformulation : `MESSAGE_UNDERSTANDING_PROVIDER`.

Les alias historiques doivent rester compatibles pendant M5, mais la nouvelle configuration doit introduire une section conceptuelle unique :

```text
AI_GATEWAY_ENABLED
AI_DEFAULT_PROVIDER
AI_DEFAULT_MODEL
AI_TIMEOUT_SECONDS
AI_MAX_RETRIES
AI_FALLBACK_POLICY
AI_MONTHLY_QUOTA_*
AI_COST_GUARDRAIL_*
AI_TTS_*
AI_LANGUAGE_POLICY
```

Conformément à **D11**, les délais maximums et timeouts sont **configurables** par opération ou par fournisseur, avec gestion explicite des erreurs et information claire à l’utilisateur si le traitement échoue. Aucun seuil chiffré n’est arrêté dans cet audit : des valeurs techniques seront proposées puis validées avant implémentation (`AI_TIMEOUT_SECONDS`, `AI_MAX_RETRIES`, `AI_MONTHLY_QUOTA_*`, `AI_COST_GUARDRAIL_*`). Toute bascule (`AI_FALLBACK_POLICY`) respecte D3 : elle ne contourne pas une limite atteinte et reste soumise aux autorisations, quotas, budgets et confidentialité. La configuration des coûts suit les trois dimensions de **D4** (commerçant, fournisseur, fonctionnalité), sans tarif inventé.

Les secrets restent exclusivement côté backend. Aucun préfixe `VITE_` ne doit contenir une clé IA.

## 11. Risques

| Risque | Niveau | Réponse |
|---|---:|---|
| Écriture financière déclenchée par une sortie IA | Critique | IA → proposition validée → confirmation → service métier |
| fuite inter-commerce | Critique | contexte résolu côté backend, requêtes toujours scopées |
| hallucination de montant | Critique | montants issus des règles/snapshots, sortie libre sans montants non vérifiés |
| double appel payant | Élevé | idempotence d’appel, pas de retry aveugle après timeout |
| provider indisponible | Élevé | déterministe d’abord, repli borné sans contourner une limite atteinte (D3), réponse de secours |
| prompt injection | Élevé | données non fiables, séparation system/data, schémas stricts, pas d’outils d’écriture |
| coût non maîtrisé | Élevé | quotas commerce, budgets, plafonds tokens, routage gratuit avant IA |
| qualité audio faible | Élevé | score/validation, clarification, jamais d’écriture directe |
| Éwé/Mina non validées | Élevé | statut expérimental, tests natifs avant annonce |
| état conversationnel incohérent | Élevé | machine d’états persistante, expiration et verrou par conversation |
| reprise après crash | Moyen | états `unknown`/`failed`, pas de répétition automatique après appel incertain |
| dépendance API fournisseur | Moyen | adaptateurs réels, contrat interne versionné, erreur explicite si indisponible |
| quota ou limite fournisseur atteinte (D3) | Élevé | blocage du nouvel appel IA, fonctions financières déterministes maintenues, pas de bascule automatique pour contourner la limite ; toute bascule future respecte autorisations, quotas, budgets et confidentialité |
| TTS indisponible (D2) | Moyen | la réponse textuelle conserve le traitement, jamais de réponse vocale simulée |
| conservation audio inutile (D5) | Moyen | suppression du fichier après transcription réussie, conservation prolongée uniquement avec consentement explicite |
| résultat d’appel inconnu (D12) | Élevé | vérification de l’état avant nouvelle tentative, identifiants d’idempotence, jamais de répétition aveugle d’une opération financière ; incertitude IA distincte de l’incertitude financière |

## 12. Décisions validées par le Team Lead (M5-0)

Les 12 arbitrages suivants ont été validés par le Team Lead. Ils constituent la référence commune des quatre documents M5 et guident cet audit.

| Libellé | Décision validée | Statut |
|---|---|---|
| D1 | Langues au lancement : français prioritaire ; anglais en deuxième étape ; Éwé/Mina après validation linguistique et technique. Aucune langue annoncée opérationnelle avant validation réelle. | Validé |
| D2 | Réponses vocales (TTS) : synthèse vocale facultative ; réponse textuelle toujours disponible ; indisponibilité TTS ne bloque pas le traitement textuel ; jamais de réponse vocale simulée. | Validé |
| D3 | Quotas fournisseurs : quota ou limite atteint → bloquer le nouvel appel IA ; fonctions financières déterministes continuent ; pas de bascule automatique pour contourner une limite ; toute bascule future respecte autorisations, quotas, budgets et confidentialité. | Validé |
| D4 | Suivi des coûts : traçabilité par commerçant, fournisseur IA, fonctionnalité (génération, transcription, synthèse vocale, etc.). Ne pas inventer de tarifs ; coûts réels calculés à partir des données disponibles auprès des fournisseurs. | Validé |
| D5 | Conservation des fichiers audio : supprimer le fichier audio après transcription réussie ; conservation plus longue uniquement avec consentement explicite ; ne pas conserver inutilement ; la politique de rétention des transcriptions textuelles est distincte et reste à préciser (ne pas la déduire automatiquement). | Validé |
| D6 | Commerce actif : chaque conversation rattachée à un commerce explicitement sélectionné ou confirmé ; jamais deviné ; ambiguïté → confirmation avant poursuite ; isolation stricte entre commerces. | Validé |
| D7 | Confiance et ambiguïté : toute opération IA validée par le backend ; ambigu ou insuffisant → clarification ou confirmation ; aucune écriture sans confirmation explicite ; l’IA n’invente jamais montant, solde ou transaction ; moteur financier déterministe = seule source de vérité. | Validé |
| D8 | Éwé/Mina : corpus validé par locuteurs natifs ; vocabulaire commercial et financier local vérifié ; tests terrain avec commerçants ; évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale ; documenter limites et variantes linguistiques. | Validé |
| D9 | Contrat WhatsApp : format d’événements normalisés indépendant de Meta ; moteur conversationnel non dépendant du format propriétaire ; adaptateur Meta convertit les événements entrants vers le contrat interne ; séparation claire réception / normalisation / traitement / envoi. | Validé |
| D10 | Persistance des analyses : analyses conservées sous forme structurée avec résultats, période analysée, données ou références ayant servi, statut de complétude, traçabilité de l’origine ; elles ne remplacent jamais les données financières originales. | Validé |
| D11 | Latence : délais maximums configurables ; timeouts par opération ou fournisseur ; gestion explicite des erreurs ; information claire si le traitement échoue ; ne pas inventer de seuils chiffrés, proposer des valeurs techniques à valider avant implémentation. | Validé |
| D12 | Résultat d’appel inconnu : vérifier l’état avant nouvelle tentative ; ne pas supposer l’échec ; identifiants d’idempotence pour éviter doublons ; jamais de répétition aveugle d’une opération financière ; distinguer incertitude d’un appel IA de celle d’une opération financière exécutée par le backend. | Validé |

### Points techniques restant à définir

- Seuils de latence et timeouts (D11) : valeurs techniques à proposer puis valider avant implémentation.
- Coûts et tarifs réels des fournisseurs (D4) : à obtenir auprès des fournisseurs, sans tarif inventé.
- Modalités de consentement et rétention des transcriptions textuelles (D5) : politique distincte de celle des fichiers audio, à préciser sans déduction automatique.
- Politique détaillée de bascule fournisseur (D3) : conditions, autorisations, quotas, budgets et confidentialité à cadrer.
- Corpus et seuils Éwé/Mina (D8) : validation native, vocabulaire local et seuils d’évaluation à définir.
- Seuils de confiance déclenchant une clarification (D7) : à définir avant implémentation.
- Providers et modèles exacts retenus : à arrêter avant implémentation.

### Non implémenté / Non exécuté

- TTS : **non implémenté** (D2).
- Intégration Meta réelle : **non exécutée**.
- Appels fournisseurs réels : **non exécutés**.
- Persistance structurée des analyses au sens D10 (statut de complétude, traçabilité d’origine) : **non implémentée** ; la persistance partielle existante ne couvre pas ces exigences.
- Contrat d’événements normalisé (D9) : **non implémenté**.
- Validations externes (Meta, STT/TTS réels, coûts/latence réels, validation native Éwé/Mina) : **non exécutées**.

## 13. Limites de cet audit

- aucun fournisseur IA réel n’a été appelé ;
- aucun secret n’a été lu ou affiché ;
- aucun compte Meta réel n’a été utilisé ;
- aucune mesure de coût ou de latence réelle n’a été produite ;
- aucun test applicatif n’a été lancé, afin de respecter la phase d’audit et de préserver l’état préexistant ;
- les validations externes (intégration Meta réelle, STT/TTS réels, providers IA réels, coûts et latence réels, validation native Éwé/Mina) n’ont pas été exécutées et sont confirmées avec le statut **« non exécuté »** ;
- le working tree contenait déjà de nombreuses modifications et fichiers non suivis ; ils ont été conservés.

