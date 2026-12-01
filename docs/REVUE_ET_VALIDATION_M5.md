# BizSense AI — Revue technique et validation de M5

**Date :** 30 novembre 2026  
**Type :** revue documentaire et technique uniquement  
**Périmètre :** comparaison intégrale des trois documents M5 existants et relecture intégrale de la présente revue  
**Verdict :** **À REVOIR AVANT IMPLÉMENTATION**

## Note de correction M5 (ajoutée après la revue initiale)

**Décision du Team Lead :** aucun Mock ni aucune simulation dans BizSense AI.

**Décisions du Team Lead :** en plus de l’interdiction des mocks, les **12 arbitrages M5-0 (D1 à D12)** sont désormais **validés et intégrés** dans les documents M5. Le registre de traçabilité en §15 de la présente revue en conserve la référence unique.

À la suite de ces décisions, les trois documents M5 ont été corrigés :

- `docs/AUDIT_TECHNIQUE_M5.md`
- `docs/AI_IO_ARCHITECTURE.md`
- `docs/PLAN_MISSION_M5.md`

Toutes les références à `MockProvider`, aux fournisseurs IA simulés, aux fausses réponses IA, aux STT/TTS mock et aux intégrations Meta ou WhatsApp simulées ont été remplacées par :

- de véritables adaptateurs de fournisseurs, avec erreur explicite si le fournisseur est indisponible ;
- des tests unitaires et de validation sans appel externe ;
- des tests d’intégration réels uniquement lorsque les accès nécessaires sont disponibles ;
- le statut « non exécuté » lorsque les tests externes n’ont pas pu être réalisés.

Le principe hybride et le cœur financier déterministe sont conservés. Les points de la revue ci-dessous ont été alignés sur cette décision et sur les 12 arbitrages M5-0 validés. La formalisation documentaire de M5-0 ne signifie pas que l’implémentation M5 a commencé : aucune implémentation M5 n’a été commencée.

## 1. Résumé exécutif

La conception M5 est saine sur le principe : le LLM comprend ou explique, tandis que le backend valide et exécute. Les trois documents protègent correctement le cœur financier sur les points essentiels :

- pas d’accès SQL ni d’outil d’écriture pour un provider ;
- confirmation explicite avant une opération ;
- validation Pydantic et règles métier backend ;
- snapshot financier déterministe ;
- isolation par `business_id` ;
- adaptateurs de providers réels et tests sans réseau ;
- refus d’annoncer Éwé/Mina avant validation.

La conception n’est toutefois pas encore suffisamment précise pour commencer M5-B. Les contrats proposés sont encore conceptuels et présentent plusieurs incompatibilités avec le dépôt actuel :

1. `IntentResult` ne peut représenter qu’une seule opération alors que le pipeline et les tests prévoient plusieurs opérations.
2. `AIRequest`, `AIResponse`, `OperationDraft` et `AudioOutput` sont utilisés sans contrat défini.
3. L’interface `AIProvider.execute()` ne décrit pas les capacités réelles d’un modèle, son format de sortie, son usage, son coût, sa limite de taille ou son état d’appel.
4. L’idempotence des appels IA, STT et TTS est demandée mais aucune clé, table ou règle atomique n’est définie.
5. Le suivi des quotas et coûts est mentionné mais n’est affecté à aucun lot concret et ne possède ni schéma de persistance ni unité de calcul.
6. Le TTS est prévu dans M5-B mais le canal `MessagingProvider` actuel ne possède pas d’envoi audio.
7. L’ordre M5-B → M5-H est trop linéaire : les contrats, les tests de sécurité et les limites de coûts doivent être validés avant l’intégration de providers et non uniquement à la fin.
8. Les critères d’acceptation contiennent des formulations non mesurables comme « rapidement », « utile », « représentatif » ou « validé ».

Le bon choix est donc de **corriger les documents et de faire valider un contrat M5-B gelé avant tout développement**.

## 2. Documents consultés

Lecture et comparaison intégrale de :

1. `docs/AUDIT_TECHNIQUE_M5.md`
2. `docs/AI_IO_ARCHITECTURE.md`
3. `docs/PLAN_MISSION_M5.md`
4. `docs/REVUE_ET_VALIDATION_M5.md` (présente revue, relue intégralement lors de cette passe documentaire)

Les documents ont été comparés sur :

- responsabilités des composants ;
- contrats de données ;
- parcours Web/WhatsApp ;
- opérations financières et confirmation ;
- fournisseurs et fallback ;
- STT/TTS ;
- langues ;
- coûts et quotas ;
- idempotence ;
- tests ;
- dépendances et critères d’acceptation des lots.

## 3. État général de l’architecture

### Appréciation

La séparation conceptuelle est correcte :

```text
Canal
  -> normalisation
  -> compréhension
  -> clarification/proposition
  -> confirmation
  -> services financiers déterministes
  -> sortie texte
  -> TTS facultatif
```

Le dépôt actuel fournit déjà une grande partie des barrières nécessaires : `PendingConfirmation`, `financial_rules.py`, `financial_analysis_service.py`, idempotence des webhooks/messages/transactions, et minimisation du snapshot financier.

### Ce qui n’est pas encore suffisamment défini

- la frontière exacte entre `AI Gateway`, `AI Input`, `Conversation Manager` et `AI Output` ;
- la représentation d’une requête multi-opérations ;
- la provenance de chaque champ extrait ;
- la distinction entre une réponse provider reçue, validée, facturable et rejouable ;
- le contrat audio de sortie ;
- la politique de langue effective ;
- la persistance des quotas et appels ;
- les mesures qui autorisent la promotion d’un provider ou d’une langue.

## 4. Points solides à conserver

### S1 — Source financière déterministe

Le principe « backend source of truth » est cohérent entre les trois documents. Les montants, soldes, créances, écarts, totaux et écritures restent dans les services financiers.

### S2 — Confirmation explicite

Le flux `draft -> validation -> aperçu -> confirmation -> écriture atomique` est correct. Il réutilise les mécanismes existants au lieu d’ajouter une exécution autonome par agent.

### S3 — Minimisation des données

Le snapshot financier est déjà conçu pour retirer les identités et textes inutiles avant envoi externe. La règle doit être conservée pour les nouvelles capabilities.

### S4 — Architecture provider-interchangeable

La présence d’un registre, d’adaptateurs réels, d’erreurs normalisées et de capacités déclarées constitue la bonne direction. Elle doit cependant être rendue concrète par des contrats typés.

### S5 — Fallback déterministe

Le système prévoit que le cœur financier continue à fonctionner sans provider IA. C’est indispensable pour les ventes simples, les soldes, les confirmations et les opérations courantes.

### S6 — Prudence linguistique

Les documents ne déclarent pas Éwé/Mina opérationnels sans corpus, tests et validation native. Cette position est correcte et doit être conservée.

## 5. Problèmes et incohérences identifiés

### P1 — Le contrat de compréhension ne supporte pas les multi-opérations

- **Gravité : critique**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, section 3.4-3.5 ; `docs/PLAN_MISSION_M5.md`, M5-C.
- **Problème constaté :** `IntentResult` contient `operation: "OperationDraft | None"` au singulier, alors que le dépôt utilise `ExtractionResult.operations`, que le plan exige des tests multi-opérations et que l’exemple combine une vente et une créance.
- **Conséquence possible :** perte d’une opération, fusion ambiguë ou confirmation partielle d’un message contenant plusieurs opérations.
- **Correction recommandée :** remplacer par `operations: list[OperationCandidate]`, ajouter `requires_clarification: bool`, et interdire toute proposition si une opération obligatoire est ambiguë.

### P2 — Plusieurs contrats référencés n’existent pas

- **Gravité : critique**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, sections 3 et 4 ; `docs/PLAN_MISSION_M5.md`, M5-B/M5-F.
- **Problème constaté :** `AIRequest`, `AIResponse`, `OperationDraft`, `AudioOutput`, `StrictSchema` et les formes d’erreur sont utilisés sans définition complète.
- **Conséquence possible :** deux implémentations différentes peuvent passer les mêmes critères tout en étant incompatibles.
- **Correction recommandée :** définir avant M5-B les champs obligatoires, les types, les limites, la version, la provenance, l’usage et les erreurs de chaque contrat.

### P3 — L’abstraction provider ne décrit pas les capacités réelles

- **Gravité : critique**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, sections 4 et 5.
- **Problème constaté :** `AIProvider.execute(capability, request)` est générique, mais rien ne décrit si un modèle accepte JSON strict, outil, texte, audio, streaming, langue, taille, durée, tokens ou TTS.
- **Conséquence possible :** un provider est sélectionné pour une capability qu’il ne sait pas réellement exécuter.
- **Correction recommandée :** ajouter un `ProviderCapabilityDescriptor` avec `capability`, langues, formats, limites, structured-output support, streaming, coût, timeout maximal et statut d’activation. Le registre doit refuser une résolution incompatible avant l’appel.

### P4 — L’idempotence IA est demandée mais non spécifiée

- **Gravité : critique**
- **Document concerné :** `docs/AUDIT_TECHNIQUE_M5.md`, section 7 ; `docs/AI_IO_ARCHITECTURE.md`, sections 7 et 9 ; `docs/PLAN_MISSION_M5.md`, M5-D.
- **Problème constaté :** les documents demandent une déduplication STT/TTS et une clé de tour, mais ne définissent ni formule de clé, ni stockage, ni états atomiques.
- **Conséquence possible :** un retry webhook peut facturer deux transcriptions ou deux synthèses, même si aucune transaction n’est dupliquée.
- **Correction recommandée :** définir une clé du type `(business_id, conversation_id, source_message_id, capability, input_hash, voice_profile)` et les états `reserved`, `completed`, `failed_before_call`, `unknown_after_call`. Une issue `unknown_after_call` ne doit pas être relancée automatiquement.

### P5 — Le coût et les quotas n’ont pas de propriétaire dans le plan

- **Gravité : élevée**
- **Document concerné :** `docs/AUDIT_TECHNIQUE_M5.md`, sections 7-10 ; `docs/AI_IO_ARCHITECTURE.md`, section 9 ; `docs/PLAN_MISSION_M5.md`, carte des fichiers et M5-H.
- **Problème constaté :** `ai_usage_service.py` est listé mais aucun lot ne le crée. Aucune table, migration, transaction de réservation, devise, catalogue de prix ou règle de dépassement n’est définie.
- **Conséquence possible :** les quotas existent seulement dans la documentation et ne protègent pas la facture fournisseur.
- **Correction recommandée :** ajouter un sous-lot M5-B0 « Budget/usage contract » ou M5-B, avec schéma de persistance, compteur atomique par commerce/capability/période, réservation avant appel et libération/consommation après résultat.

### P6 — Le TTS n’est pas raccordable au canal actuel

- **Gravité : élevée**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, section 8.3 ; `docs/PLAN_MISSION_M5.md`, M5-F/M5-G.
- **Problème constaté :** `TextToSpeechProvider` retourne `AudioOutput`, mais `AudioOutput` n’est pas défini et `MessagingProvider` actuel ne possède pas de `send_audio`.
- **Conséquence possible :** le TTS est testé isolément mais impossible à livrer sur Web ou WhatsApp.
- **Correction recommandée :** définir `AudioOutput` (bytes ou media reference, MIME, taille, durée, expiration, checksum), puis le contrat de livraison audio par canal. Ajouter un fallback texte obligatoire.

### P7 — Incohérence de canal dans les contrats

- **Gravité : élevée**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, `NormalizedInboundMessage.channel` ; `docs/PLAN_MISSION_M5.md`, M5-G.
- **Problème constaté :** le contrat autorise `web` et `whatsapp` sans distinguer explicitement les modes de transport.
- **Conséquence possible :** confusion entre canal de test et canal réel, ou erreur de routage/fallback.
- **Correction recommandée :** déclarer explicitement `web` et `whatsapp_cloud`, avec un statut « non exécuté » pour les tests Meta qui ne peuvent pas être réalisés.

### P8 — Statut de langue entre décision, architecture et plan (résolu en M5-0)

- **Gravité : élevée**
- **Document concerné :** les trois documents, sections langues.
- **Problème constaté initialement :** l’architecture listait `fr`, `en`, `ewe`, `mina` dans les enums, l’audit indiquait anglais possible après tests et le plan déclarait le français comme seule langue supportée au MVP.
- **Conséquence possible :** l’interface ou le produit peut afficher une langue comme disponible alors qu’elle est seulement expérimentale.
- **Correction recommandée :** définir un statut distinct par langue : `disabled`, `experimental`, `validated`, `production`. Le contrat doit retourner `language_status`, pas seulement `language`.
- **Statut M5-0 :** résolu par D1 et D8. Français prioritaire, anglais en deuxième étape, Éwé/Mina après validation linguistique et technique ; aucune langue n’est annoncée opérationnelle avant validation réelle. Le contrat `language_status` reste à définir comme point technique (§15).

### P9 — Le mélange de langues n’a pas de stratégie financière

- **Gravité : élevée**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, section 6.3 ; `docs/PLAN_MISSION_M5.md`, M5-C/M5-F.
- **Problème constaté :** la détection linguistique est prévue, mais pas le traitement d’un message mixte français/Éwé/Mina, des noms de produits ou des termes locaux Mobile Money.
- **Conséquence possible :** mauvaise traduction d’un moyen de paiement, d’un montant en toutes lettres ou d’un type d’opération.
- **Correction recommandée :** conserver le texte original, le segment par span avec langue/confiance, maintenir un lexique métier versionné et demander une clarification lorsqu’un terme financier local n’est pas reconnu.

### P10 — Les critères d’acceptation ne sont pas mesurables

- **Gravité : élevée**
- **Document concerné :** `docs/PLAN_MISSION_M5.md`, tous les lots.
- **Problème constaté :** « acquitte rapidement », « réponse utile », « corpus représentatif », « français validé » et « aucun accès inter-tenant » ne définissent pas de seuil ou de méthode.
- **Conséquence possible :** le lot peut être déclaré terminé selon une interprétation subjective.
- **Correction recommandée :** ajouter des seuils : timeout Web/WhatsApp, nombre de replays, zéro transaction parasite, zéro secret détecté, taux minimal de parsing sur corpus, latence P95, plafond coût par tour et résultat attendu après chaque panne.

### P11 — La politique de retry n’exprime pas l’issue réelle de l’appel

- **Gravité : élevée**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, section 4.3 ; `docs/AUDIT_TECHNIQUE_M5.md`, section 7.
- **Problème constaté :** « pas de retry après timeout » est prudent, mais le contrat ne dit pas si le provider a reçu la requête, commencé le traitement ou produit une réponse perdue.
- **Conséquence possible :** soit des appels payants sont répétés, soit une panne récupérable est refusée sans stratégie.
- **Correction recommandée :** imposer un résultat d’appel avec `call_started`, `provider_request_id` optionnel, `billing_uncertain` et `retry_class`. Le fallback doit respecter cette classification.

### P12 — Les prompts sont protégés mais la provenance des champs ne l’est pas

- **Gravité : élevée**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, sections 3, 5 et 10.
- **Problème constaté :** les montants doivent être validés, mais les contrats ne conservent pas la preuve textuelle du champ, sa source ou la portion du message qui l’a produit.
- **Conséquence possible :** une sortie plausible mais mal extraite est présentée dans l’aperçu sans explication suffisante.
- **Correction recommandée :** ajouter `source_span` ou `raw_excerpt` borné, `extraction_method`, `field_confidence` et `needs_confirmation`. Ces données servent à la clarification et à l’audit, jamais à contourner les règles.

### P13 — Le contexte conversationnel est décrit mais pas son périmètre de rétention

- **Gravité : moyenne**
- **Document concerné :** `docs/AUDIT_TECHNIQUE_M5.md`, sections 6-8 ; `docs/AI_IO_ARCHITECTURE.md`, sections 7 et 10.
- **Problème constaté :** les documents demandent de conserver messages et transcriptions selon une politique future, mais aucune durée, suppression, chiffrement ou droit de consultation n’est fixé.
- **Conséquence possible :** conservation excessive de voix, noms clients et messages financiers.
- **Correction recommandée :** faire valider une politique de rétention par type de donnée avant M5-C : payload brut, transcription, proposition, résultat provider, métriques et audit.

### P14 — Les limites audio restent trop générales

- **Gravité : moyenne**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, sections 3.2 et 6.2 ; `docs/PLAN_MISSION_M5.md`, M5-F.
- **Problème constaté :** MIME, taille et durée sont mentionnés, mais aucun plafond M5, format de sortie, codec, fréquence, durée maximale TTS ou limite de téléchargement n’est fixé dans les documents.
- **Conséquence possible :** divergence entre Web, Meta, STT et TTS ; coûts ou latence non bornés.
- **Correction recommandée :** établir une matrice par canal/provider : MIME accepté, octets max, secondes max, format de sortie, taille max, timeout et comportement de secours.

### P15 — Le plan risque de modifier trop tôt `message_processor.py`

- **Gravité : moyenne**
- **Document concerné :** `docs/AUDIT_TECHNIQUE_M5.md`, section 3 ; `docs/PLAN_MISSION_M5.md`, M5-C à M5-G.
- **Problème constaté :** plusieurs lots modifient le même orchestrateur monolithique avant que le contrat de tour soit gelé.
- **Conséquence possible :** conflits entre M5, régression des flux de confirmation et difficulté à attribuer une panne à un lot.
- **Correction recommandée :** geler d’abord les contrats et créer un adaptateur unique appelé par `message_processor.py`. Limiter chaque lot à un point d’intégration stable.

### P16 — Le plan ne prévoit pas explicitement la coordination avec la mission Meta WhatsApp

- **Gravité : élevée**
- **Document concerné :** `docs/PLAN_MISSION_M5.md`, M5-G.
- **Problème constaté :** M5-G modifie `whatsapp_webhook.py` et `whatsapp_cloud.py`, alors que le canal Meta possède déjà des mécanismes sensibles : signature, claim, reprise, médias et `phone_number_id`.
- **Conséquence possible :** conflit de branches ou régression de déduplication/réponse après acquittement.
- **Correction recommandée :** définir une interface de canal gelée avec la mission Meta. M5 ne doit modifier le protocole Meta que via tests de non-régression dédiés et revue conjointe.

### P17 — Le fallback de provider n’est pas défini par capability

- **Gravité : moyenne**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, sections 4.3 et 5 ; `docs/PLAN_MISSION_M5.md`, M5-B.
- **Problème constaté :** le document recommande Rodium puis OpenAI, mais ne définit pas quoi faire si OpenAI sait transcrire mais ne sait pas fournir la même sortie structurée, ou si un provider n’a pas TTS.
- **Conséquence possible :** fallback vers un provider incompatible ou perte silencieuse d’une fonctionnalité.
- **Correction recommandée :** définir une matrice `capability -> provider/model -> fallback -> réponse utilisateur`, avec fallback uniquement vers une capability équivalente.

### P18 — La sortie multilingue n’a pas de contrat de fidélité financière

- **Gravité : élevée**
- **Document concerné :** `docs/AI_IO_ARCHITECTURE.md`, sections 6.3 et 8 ; `docs/PLAN_MISSION_M5.md`, M5-E.
- **Problème constaté :** `response_language_service.py` est prévu, mais aucune règle ne garantit qu’une traduction ne change ni montant, ni devise, ni statut, ni distinction fait/hypothèse.
- **Conséquence possible :** une explication correcte en français devient financièrement différente dans une autre langue.
- **Correction recommandée :** générer un message structuré avec tokens protégés (`amount`, `currency`, `status`, `fact/hypothesis`) puis localiser uniquement les libellés. Tester l’invariance sémantique.

## 6. Risques de sécurité

### 6.1 Isolation multi-commerçants

La conception est correcte en principe, mais l’exigence doit devenir un test de non-régression :

- deux commerces ;
- même utilisateur ou utilisateurs différents ;
- mêmes `channel_user_id` sur canaux différents ;
- pending d’un autre commerce ;
- snapshot et payload provider vérifiés ;
- aucune réponse indiquant l’existence de la ressource étrangère.

Le `business_id` doit être injecté par le contexte authentifié et ne doit jamais être accepté depuis le texte ou une sortie LLM.

### 6.2 Secrets

Les documents interdisent les secrets dans logs et frontend. Il manque toutefois :

- test d’inspection des headers et payloads ;
- règle de rotation ;
- séparation des clés par environnement ;
- interdiction explicite de stocker la clé dans `AIResponse`, `AIRequest` ou les erreurs ;
- masquage des identifiants provider dans les logs lorsque leur combinaison permet d’identifier un compte fournisseur.

### 6.3 Prompt injection

La séparation system/data est bonne, mais elle ne suffit pas. L’architecture doit également :

- limiter les champs de sortie ;
- refuser les champs inconnus ;
- ne jamais réinjecter directement une réponse LLM dans un prompt privilégié ;
- contrôler les URLs, noms, descriptions et textes libres ;
- ne jamais utiliser la sortie comme commande ;
- isoler les prompts par capability.

### 6.4 Abus de consommation

Les quotas doivent être appliqués avant l’appel, atomiquement, avec une limite par :

- commerce ;
- utilisateur ;
- IP lorsque le canal le permet ;
- capability ;
- provider ;
- période ;
- concurrence.

Un quota ou une limite atteint bloque le nouvel appel IA (D3) et laisse disponibles les fonctionnalités financières déterministes. Aucune bascule automatique ne contourne une limite atteinte ; toute bascule future respecte les autorisations, les quotas, les budgets et la confidentialité.

## 7. Risques financiers et opérationnels

### Risques correctement couverts

- écriture sans confirmation ;
- montant inventé dans l’analyse financière ;
- compte ou commerce incorrect ;
- doublon de confirmation ;
- provider indisponible ;
- hypothèse affichée comme fait ;
- audio non transcrit ;
- réutilisation d’un bouton ancien.

### Risques à traiter avant implémentation

1. **Multi-opérations perdues** : P1.
2. **Double facturation STT/TTS** : P4.
3. **Coût non borné** : P5.
4. **Traduction qui change un montant ou un statut** : P18.
5. **Réponse d’analyse non reproductible** : il manque version de prompt, modèle, configuration de schéma et hash du snapshot dans le contrat commun.
6. **Timeout de tour** : aucun budget global n’est fixé entre réception WhatsApp, STT, compréhension, confirmation de réponse et envoi.
7. **Reprise après crash** : le webhook est repris, mais la reprise des appels IA en cours n’est pas définie par capability.

## 8. Recommandations fournisseurs

### 8.1 Principe

Ne pas modéliser un provider comme « LLM complet ». Un provider doit déclarer des capabilities indépendantes :

```text
UNDERSTAND_MESSAGE
EXTRACT_SALE
ANALYZE_FINANCIAL_SNAPSHOT
TRANSCRIBE_AUDIO
SYNTHESIZE_SPEECH
```

Une capability est activable seulement si le provider fournit :

- contrat de requête accepté ;
- contrat de réponse compatible ;
- langues validées ;
- limites de taille/durée/tokens ;
- timeout ;
- politique de coût ;
- stratégie d’erreur ;
- test contractuel.

### 8.2 RodiumAI

À conserver comme adaptateur initial pour les usages déjà intégrés :

- faible migration ;
- compatibilité HTTP existante ;
- tests de contrat sans appel réseau externe disponibles.

Ne pas considérer la compatibilité OpenAI comme preuve que toutes les capabilities sont identiques. Le profil Rodium doit déclarer séparément analyse, compréhension, STT et TTS.

### 8.3 OpenAI

À garder comme deuxième adaptateur possible, surtout pour STT/TTS ou comparaison contrôlée. Il ne doit être activé qu’avec des tests de contrat par modèle, sans supposer que le modèle de texte, de transcription et de voix est le même.

### 8.4 Gemini, Mistral et autres

Les décisions produit les citent comme options, mais le plan ne prévoit ni adaptateur ni critères de sélection. Il faut les traiter comme providers futurs, pas comme capacités disponibles. Une entrée de registre inactive peut documenter l’option sans promettre son fonctionnement.

## 9. Recommandations voix et multilingue

### Flux recommandé

```text
audio entrant
  -> contrôle canal/MIME/taille/durée
  -> téléchargement autorisé
  -> STT
  -> suppression du fichier audio après transcription réussie, sauf consentement explicite (D5)
  -> Transcript avec langue/confiance
  -> normalisation texte
  -> pipeline Input
  -> réponse texte déterministe/validée
  -> TTS facultatif
  -> livraison audio ou texte
```

STT et TTS doivent rester deux capabilities et deux contrats séparés.

### Français

Le français est le périmètre prioritaire (D1). Le corpus de validation doit comprendre :

- accents et débit ;
- français oral de commerçants ;
- montants en chiffres et en toutes lettres ;
- « cash », « caisse », « momo », « Flooz », « TMoney », « transfert » ;
- noms de produits, clients et fournisseurs ;
- bruit de marché ;
- messages courts et multi-opérations.

### Anglais

L’anglais vient en deuxième étape (D1) : il n’est pas annoncé opérationnel avant une validation réelle. Son activation doit être précédée d’un jeu de tests dédié et d’une validation explicite du statut de langue. Le statut ne doit pas être déduit de la présence de `"en"` dans un enum.

### Éwé/Mina

Ne pas annoncer le support avant validation réelle (D1, D8). Avant activation :

- corpus collecté avec consentement et validé par des locuteurs natifs ;
- vocabulaire commercial et financier local vérifié ;
- tests terrain avec commerçants ;
- évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale ;
- tests de mélange avec français, de montants et de noms propres ;
- limites et variantes linguistiques documentées ;
- seuil de rejet lorsque la confiance est insuffisante (valeur à valider, D7/D8).

## 10. Recommandations coûts et évolutivité

### Mécanisme minimal

Avant tout appel non déterministe :

1. calculer l’unité attendue ;
2. vérifier le quota du commerce ;
3. réserver le budget ;
4. exécuter l’appel ;
5. enregistrer usage réel ou inconnu ;
6. libérer ou corriger la réservation selon le résultat ;
7. vérifier l’état avant toute nouvelle tentative et bloquer les retries si la facturation est incertaine (D12), sans supposer l’échec ni répéter aveuglément une opération financière.

### Unités à suivre séparément

- tokens texte entrant ;
- tokens texte sortant ;
- secondes audio STT ;
- caractères ou secondes TTS ;
- nombre d’appels ;
- fallback ;
- erreurs ;
- latence ;
- estimation monétaire.

### Mode dégradé obligatoire

Même avec tous les providers désactivés, doivent rester disponibles :

- opérations Web manuelles ;
- règles déterministes ;
- confirmations ;
- annulations ;
- soldes ;
- créances ;
- rapprochement ;
- rapport hebdomadaire déterministe ;
- réponses texte de secours.

## 11. Évaluation du plan M5-B à M5-H

### M5-B — AI Gateway

**Évaluation :** nécessaire, mais trop large dans sa première étape.

Dépendances manquantes :

- contrats typés par capability ;
- profil de capability provider ;
- politique d’appel ;
- résultat de facturation/incertitude ;
- quota et usage ;
- adaptateur réel par capability, avec erreur explicite si indisponible.

**Correction :** ajouter M5-B0 « contrats et invariants » avant M5-B1 « registre et adaptateurs ». Ne pas brancher tous les providers réels tant que les contrats ne sont pas gelés.

### M5-C — AI Input

**Évaluation :** bon emplacement après les contrats, mais doit dépendre d’un contrat multi-opérations et d’une politique de langue.

**Risque :** adapter simultanément `transaction_extraction.py`, `sale_extraction.py` et `message_processor.py` peut modifier plusieurs chemins critiques.

**Correction :** introduire d’abord un adaptateur sans changer les services financiers, puis migrer un capability à la fois.

### M5-D — Conversation Manager

**Évaluation :** doit arriver avant AI Output et Voice, mais sa frontière doit être gelée avant de modifier l’orchestrateur.

**Risque :** les états proposés diffèrent des enums actuels (`AWAITING_TRANSACTION_CONFIRMATION`, états de vente spécifiques).

**Correction :** produire une table de correspondance explicite et ne pas renommer les états persistés pendant le premier incrément.

### M5-E — AI Output

**Évaluation :** doit être rapproché de M5-C et du contrat financier existant.

**Risque :** une couche de traduction libre pourrait réintroduire des montants non vérifiés.

**Correction :** localiser des messages structurés et protéger les tokens financiers.

### M5-F — Voice Engine

**Évaluation :** après stabilisation du texte, mais avant l’intégration canal.

**Risque :** aucun contrat de livraison audio n’existe encore.

**Correction :** définir `AudioOutput`, `send_audio`, expiration media et fallback texte avant d’implémenter un provider réel.

### M5-G — Intégration des canaux

**Évaluation :** dernière étape d’intégration, mais elle dépend directement de la mission Meta WhatsApp.

**Risque :** modification concurrente du webhook, de la reprise et de la déduplication.

**Correction :** revue conjointe avec le propriétaire Meta, interface de canal gelée, tests de non-régression obligatoires.

### M5-H — Tests et validation

**Évaluation :** ne doit pas être seulement final.

**Correction :** appliquer des quality gates à chaque lot et conserver M5-H pour la validation finale, la recette contrôlée et la décision de promotion.

## 12. Ordre d’exécution réaliste proposé

```text
M5-0  Décisions produit validées (D1 à D12) + contrat inter-lots + statut langues
  ->
M5-B0 Contrats AI, capability descriptors, erreurs, usage et adaptateurs
  ->
M5-B1 Registre, politiques, quotas et adaptateurs sans activation production
  ->
M5-C  Input texte/audio, multi-opérations, provenance et clarifications
  ->
M5-D  Conversation Manager, mapping des états et idempotence de tour
  ->
M5-E  Output déterministe, analyse financière et localisation sûre
  ->
M5-F  STT/TTS avec contrat audio et corpus français
  ->
M5-G0 Adaptateur Web et tests sans appel externe
  ->
M5-G1 Adaptateur WhatsApp avec revue Meta et non-régression
  ->
M5-H  Validation finale, mesures, recette et décision d’activation
```

Les tests unitaires, contractuels et de sécurité doivent être écrits dans chaque lot. M5-H ne doit pas être le premier moment où les quotas, l’isolation ou les replays sont testés.

## 13. Corrections documentaires prioritaires

### Priorité 0 — avant M5-B

1. Remplacer l’opération singulière par une liste de candidats.
2. Définir tous les contrats référencés mais absents.
3. Ajouter `requires_clarification`, provenance et confiance par champ.
4. Définir les capability descriptors provider/modèle.
5. Définir les états d’appel et l’idempotence STT/LLM/TTS.
6. Affecter quotas et usage à M5-B0/B1.
7. Définir `AudioOutput` et `send_audio`.
8. Harmoniser `web` et `whatsapp_cloud`.
9. Harmoniser le statut du français, de l’anglais, de l’Éwé et du Mina.

### Priorité 1 — avant M5-C/M5-D

1. Définir la rétention des messages, des transcriptions textuelles et des sorties : la suppression de l’audio après transcription réussie est déjà arbitrée (D5), la rétention des transcriptions textuelles reste à préciser.
2. Définir la table de correspondance des états de conversation.
3. Définir le budget global d’un tour.
4. Ajouter la matrice de fallback par capability.
5. Définir les tests et seuils de qualité.

### Priorité 2 — avant M5-G

1. Geler l’interface de canal.
2. Documenter la coordination avec la mission Meta.
3. Définir les tests de reprise après crash et double livraison.
4. Définir les formats audio et la stratégie de média expirant.

## 14. Critères d’acceptation révisés par lot

### M5-0

- 12 arbitrages M5-0 (D1 à D12) enregistrés et validés par le Team Lead ;
- contrat multi-opérations validé ;
- statut de chaque langue explicite ;
- interface de canal et format audio approuvés ;
- aucune implémentation commencée avant cette validation.

### M5-B0/B1

- chaque capability possède un contrat d’entrée/sortie versionné ;
- chaque provider déclare ses capabilities et limites ;
- un provider non compatible est refusé avant appel ;
- l’adaptateur réel couvre toutes les capabilities déclarées ;
- aucun test réseau réel ;
- quota réservé avant appel et état `unknown_after_call` testé ;
- aucune clé ne figure dans erreur, log ou payload de sortie.

### M5-C

- un message multi-opérations produit une liste ordonnée ;
- une ambiguïté bloque la proposition ;
- chaque montant possède une source et est revalidé par le backend ;
- un champ inconnu provider est rejeté ;
- les opérations financières restent en XOF entier ;
- le taux de sorties incorrectes sur le corpus français est mesuré et approuvé par le Team Lead.

### M5-D

- replay du même message : zéro écriture supplémentaire ;
- double confirmation concurrente : une seule écriture ;
- pending expiré : zéro écriture ;
- pending d’un autre commerce : réponse 404/ignorance sans fuite ;
- Web et WhatsApp aboutissent au même service métier ;
- chaque tour possède un `correlation_id` traçable sans contenu sensible.

### M5-E

- les faits financiers proviennent uniquement de références backend ;
- les textes libres ne contiennent aucun montant non vérifié ;
- faits, hypothèses et données manquantes sont séparés ;
- fallback déterministe disponible provider désactivé ;
- localisation conservant montant, devise, statut et niveau de confiance ;
- résultat reproductible avec version de prompt, modèle et hash snapshot.

### M5-F

- matrice MIME/taille/durée/format documentée et testée ;
- STT et TTS ont des contrats séparés ;
- sortie audio livrable sur chaque canal ou repli texte ;
- audio non validé : aucune écriture ;
- corpus français validé selon seuil documenté ;
- Éwé/Mina refusés ou marqués expérimentaux sans annonce de support.

### M5-G0/G1

- parcours Web isolé du canal réel ;
- webhook signé et `phone_number_id` contrôlé ;
- retry Meta sans double réponse ni double écriture ;
- reprise après crash testée ;
- aucun changement du protocole Meta sans test de non-régression ;
- délai d’acquittement et délai de réponse mesurés séparément.

### M5-H

- CI sans provider réel ;
- tests SQLite et PostgreSQL ciblés ;
- sécurité multi-tenant validée ;
- quotas et dépassement testés ;
- coûts STT/LLM/TTS suivis séparément ;
- logs inspectés automatiquement pour secrets et contenu interdit ;
- rapport de corpus linguistique disponible ;
- décision d’activation signée par le Team Lead.

## 15. Registre de traçabilité des décisions M5-0

Les 12 arbitrages suivants ont été validés par le Team Lead. Les libellés `D1` à `D12` sont identiques à ceux utilisés dans les autres documents M5.

| Réf. | Libellé | Décision validée | Statut | Où intégré |
| --- | --- | --- | --- | --- |
| D1 | Langues au lancement | Français prioritaire ; anglais en deuxième étape ; Éwé/Mina après validation linguistique et technique. Aucune langue annoncée opérationnelle avant validation réelle. | Validé par le Team Lead | `AUDIT §1, §12` ; `ARCHI §3.3, §6 Étape 3` ; `PLAN Arbitrages M5-0, M5-C/E/F/H` ; `REVUE §9` |
| D2 | Réponses vocales (TTS) | Synthèse vocale facultative ; réponse textuelle toujours disponible ; indisponibilité TTS non bloquante ; jamais de réponse vocale simulée. | Validé par le Team Lead | `AUDIT §4.5` ; `ARCHI §1, §4.3, §8.3, §12` ; `PLAN M5-E/F/H` ; `REVUE §9` |
| D3 | Quotas fournisseurs | Quota ou limite atteint → blocage du nouvel appel IA ; fonctions financières déterministes maintenues ; pas de bascule automatique pour contourner une limite ; toute bascule future respecte autorisations, quotas, budgets et confidentialité. | Validé par le Team Lead | `AUDIT §7, §10, §11` ; `ARCHI §4.1, §9` ; `PLAN M5-B/H` ; `REVUE §6.4` |
| D4 | Suivi des coûts | Traçabilité par commerçant, fournisseur IA et fonctionnalité (génération, transcription, synthèse vocale, etc.) ; aucun tarif inventé ; coûts réels calculés à partir des données disponibles auprès des fournisseurs. | Validé par le Team Lead | `AUDIT §8, §10` ; `ARCHI §9` ; `PLAN M5-B/H` ; `REVUE §10` |
| D5 | Conservation des fichiers audio | Supprimer le fichier audio après transcription réussie ; conservation prolongée uniquement avec consentement explicite ; ne pas conserver inutilement ; rétention des transcriptions textuelles distincte et à préciser. | Validé par le Team Lead | `AUDIT §12` ; `ARCHI §6 Étape 2, §10` ; `PLAN M5-C/F/H` ; `REVUE §9, §13` |
| D6 | Commerce actif | Chaque conversation rattachée à un commerce explicitement sélectionné ou confirmé, jamais deviné ; ambiguïté → confirmation avant poursuite ; isolation stricte entre commerces. | Validé par le Team Lead | `AUDIT §6` ; `ARCHI §7.2, §10` ; `PLAN M5-C/D/E` ; `REVUE §6.1` |
| D7 | Confiance et ambiguïté | Toute opération IA validée par le backend ; ambigu ou insuffisant → clarification ou confirmation ; aucune écriture sans confirmation explicite ; l’IA n’invente jamais montant, solde ou transaction ; moteur financier déterministe = seule source de vérité. | Validé par le Team Lead | `AUDIT §9, §11` ; `ARCHI §3.5, §7.4, §10` ; `PLAN M5-C/D/E/H` ; `REVUE §5, §8.2` |
| D8 | Éwé/Mina | Corpus validé par locuteurs natifs ; vocabulaire commercial et financier local vérifié ; tests terrain avec commerçants ; évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale ; limites et variantes linguistiques documentées. | Validé par le Team Lead | `AUDIT §9, §11` ; `ARCHI §3.3, §6 Étape 3` ; `PLAN M5-C/F/H` ; `REVUE §9` |
| D9 | Contrat WhatsApp | Format d’événements normalisés indépendant de Meta ; moteur conversationnel non dépendant du format propriétaire ; adaptateur Meta convertissant les événements entrants vers le contrat interne ; séparation claire réception / normalisation / traitement / envoi. | Validé par le Team Lead | `AUDIT §5` ; `ARCHI §1, §4.2` ; `PLAN M5-G` ; `REVUE §3` |
| D10 | Persistance des analyses | Analyses conservées sous forme structurée avec résultats, période analysée, données ou références ayant servi, statut de complétude et traçabilité de l’origine ; elles ne remplacent jamais les données financières originales. | Validé par le Team Lead | `AUDIT §4.1, §12` ; `ARCHI §8.2` ; `PLAN M5-E` ; `REVUE §14 M5-E` |
| D11 | Latence | Délais maximums configurables ; timeouts par opération ou fournisseur ; gestion explicite des erreurs ; information claire si le traitement échoue ; aucun seuil chiffré inventé ; valeurs techniques à valider avant implémentation. | Validé par le Team Lead | `AUDIT §10, §11` ; `ARCHI §4.1` ; `PLAN M5-B/F/H` ; `REVUE §7, §15` |
| D12 | Résultat d’appel inconnu | Vérifier l’état avant nouvelle tentative ; ne pas supposer l’échec ; identifiants d’idempotence pour éviter les doublons ; jamais de répétition aveugle d’une opération financière ; distinguer incertitude d’un appel IA de celle d’une opération financière exécutée par le backend. | Validé par le Team Lead | `AUDIT §7, §11` ; `ARCHI §4.3, §4.4` ; `PLAN M5-B/D/H` ; `REVUE §5 P11, §10` |

### Points techniques restant à définir

- Seuils de latence et timeouts (D11) : valeurs techniques à proposer puis à valider avant implémentation ; aucun seuil chiffré n’est arrêté dans cette revue.
- Coûts et tarifs réels des fournisseurs (D4) : données à obtenir auprès des fournisseurs, sans tarif inventé.
- Modalités de consentement et rétention des transcriptions textuelles (D5) : politique distincte de celle des fichiers audio, à préciser.
- Politique détaillée de bascule fournisseur (D3) : conditions, autorisations, quotas, budgets et confidentialité à cadrer avant tout basculement.
- Corpus et seuils Éwé/Mina (D8) : jeu de données, locuteurs natifs, vocabulaire vérifié et seuils d’évaluation à définir.
- Seuils de confiance de clarification (D7) : niveaux déclenchant clarification ou confirmation, à valider avant implémentation.
- Providers et modèles exacts retenus : à valider avant implémentation et avant tout appel réel.

### Fonctionnalités non implémentées

- TTS : non implémenté ; seul le contrat est proposé (D2).
- Intégration Meta réelle : non implémentée ; aucun appel réel lors de cette passe documentaire (D9).
- Appels fournisseurs réels : non exécutés.
- Persistance structurée des analyses (D10) : non implémentée.
- Contrat d’événements normalisés (D9) : non implémenté.

### Validations externes non exécutées

- Recette Meta : **non exécuté**.
- STT/TTS réels : **non exécuté**.
- Coûts et latence réels : **non exécuté**.
- Validation native Éwé/Mina : **non exécuté**.

Aucun résultat n’est fabriqué pour masquer ces absences.

### Ambiguïtés nécessitant encore une décision du Team Lead

Les 12 arbitrages de principe sont validés. Les points ci-dessous ne sont pas de nouvelles décisions de principe, mais des paramètres ou des précisions à valider avant implémentation :

- providers et modèles exacts retenus ;
- seuils chiffrés de latence, timeouts, confiance et évaluation linguistique ;
- politique de bascule fournisseur détaillée (conditions, autorisations, budgets, confidentialité).

Aucune autre ambiguïté ne nécessite une nouvelle décision du Team Lead à ce stade.

## 16. Verdict final

# M5-0 FORMALISÉ SUR LE PLAN DOCUMENTAIRE — REVUE REQUISE AVANT IMPLÉMENTATION.

Les 12 arbitrages M5-0 (D1 à D12) sont validés par le Team Lead, tracés en §15 et intégrés dans les trois documents M5. M5-0 est donc formalisé sur le plan documentaire ; cela ne signifie pas que l’implémentation M5 a commencé.

La direction architecturale est bonne et les garde-fous financiers essentiels sont présents. La mission ne doit cependant pas commencer par M5-B tant que les contrats multi-opérations, capabilities provider, états d’appel, idempotence IA, coûts/quotas, sortie audio et statuts linguistiques ne sont pas gelés. Les points techniques restant à définir listés en §15 — seuils de latence et timeouts, tarifs réels, consentement et rétention des transcriptions, politique de bascule, corpus Éwé/Mina, providers et modèles exacts — doivent faire l’objet d’une revue avant implémentation. Le plan corrigé ci-dessus permet ensuite une implémentation progressive, avec la mission Meta WhatsApp protégée par une interface de canal et des tests de non-régression.

## 17. Vérifications effectuées et fichiers modifiés

### Vérifications effectuées

- lecture intégrale des quatre documents M5 : `docs/AUDIT_TECHNIQUE_M5.md`, `docs/AI_IO_ARCHITECTURE.md`, `docs/PLAN_MISSION_M5.md` et `docs/REVUE_ET_VALIDATION_M5.md` ;
- intégration des 12 arbitrages M5-0 (D1 à D12) dans le registre de traçabilité du §15, avec, pour chacun, le document et la section d’intégration ;
- vérification de cohérence entre les décisions validées et les sections concernées des documents M5 ;
- suppression des anciennes questions ouvertes désormais arbitrées et des formulations contradictoires (TTS, langues annoncées, bascule sur quota, seuils chiffrés) ;
- comparaison des contrats, responsabilités et dépendances ;
- contrôle de cohérence avec les composants déjà mentionnés dans l’audit ;
- vérification des flux confirmation, idempotence, isolation, fallback, voix, langues, coûts et tests ;
- revue du séquencement M5-B à M5-H ;
- aucune exécution de provider IA, Meta ou opération de production ;
- aucune modification de code, configuration, migration, dépendance ou secret.

### Fichier créé

- `docs/REVUE_ET_VALIDATION_M5.md` (créé puis mis à jour lors de cette passe documentaire)

### Fichiers existants modifiés

Lors de la passe de correction post-revue et de la clôture documentaire M5-0 :

- `docs/AUDIT_TECHNIQUE_M5.md`
- `docs/AI_IO_ARCHITECTURE.md`
- `docs/PLAN_MISSION_M5.md`
- `docs/REVUE_ET_VALIDATION_M5.md`

Les quatre documents M5 ont été modifiés sur le plan documentaire uniquement. Aucune implémentation, aucun appel IA ou Meta réel, aucun commit, push, merge ni déploiement n’a été réalisé. Aucun code applicatif, aucune configuration, aucune dépendance, aucune migration ni secret n’a été modifié. Le reste du working tree préexistant a été laissé intact.

