# BizSense AI — Architecture AI Input / Output M5

**Date :** 30 novembre 2026  
**Statut :** conception proposée, en attente de validation  
**Principe directeur :** l’IA comprend et explique ; le backend valide et exécute.

> **Mise à jour M5-0.8.** Le Team Lead a validé RodiumAI comme fournisseur d'accès IA principal (décision M5-0.7). Les appels IA de l'architecture cible passent par son API. La distinction suivante s'applique partout : fournisseur d'accès = RodiumAI ; éditeur du modèle = Google, OpenAI, Anthropic, Mistral, etc. ; identifiant exact du modèle = valeur du catalogue RodiumAI, par exemple `google/gemini-3.8-flash` ; fonctionnalité = capability. Aucun fournisseur direct externe n'est activable sans décision explicite du Team Lead. Les paragraphes ci-dessous qui présentent d'autres fournisseurs comme « recommandés » sont des orientations historiques antérieures à cette décision.

## 1. Architecture cible

```text
Web / WhatsApp
    |
    v
Channel Adapter
    |
    v
NormalizedInboundMessage
    |
    +--> AudioInputNormalizer -> SpeechToTextProvider -> Transcript
    |
    v
LanguagePolicy + IntentRouter
    |
    +--> deterministic handlers
    +--> AI Gateway (structured understanding)
    +--> out-of-scope refusal
    |
    v
Validated Intent / Operation Draft / Question
    |
    v
Conversation Manager
    |
    +--> clarification
    +--> proposal
    +--> explicit confirmation
    +--> cancellation / expiration
    |
    v
Financial Domain Services
    |
    +--> validate rules
    +--> write atomically
    +--> audit
    +--> idempotency
    |
    v
Deterministic Output Composer
    |
    +--> text
    +--> optional TTS
    +--> channel adapter
```

Le flux respecte une séparation stricte **réception / normalisation / traitement / envoi** (D9) : l’adaptateur de canal reçoit l’événement brut, le normaliseur le convertit en un contrat interne indépendant de Meta, le moteur conversationnel traite ce contrat sans connaître le format propriétaire, puis l’adaptateur de sortie se charge de l’envoi. Le **texte canonique** reste la réponse de référence (D2) : la synthèse vocale est facultative et s’ajoute au texte, jamais à sa place.

Contrat d’événements normalisé (D9) — principe conceptuel, pas un modèle de données définitif :

```text
événement brut (format du canal)
   -> adaptateur Meta : conversion vers événement normalisé
   -> événement normalisé (contrat interne, indépendant de Meta)
        type, expéditeur_canal, conversation_id, contenu texte/audio,
        horodatage, correlation_id
   -> moteur conversationnel (jamais dépendant du format Meta)
   -> réponse canonique texte -> adaptateur de sortie -> canal
```

## 2. Frontières de confiance

| Zone | Autorité | Règles |
|---|---|---|
| Canal | Meta/Web/adapter | authentifier, normaliser, dédupliquer |
| Input AI | provider IA | produire une compréhension bornée, jamais une écriture |
| Validation | Pydantic + règles backend | rejeter champs inconnus, montants incohérents, champs manquants |
| Conversation | backend | décider de l’état, de la question et de la confirmation |
| Finance | services métier | seule zone autorisée à modifier les données financières |
| Output | backend | rendre uniquement des données vérifiées et des hypothèses étiquetées |

Un provider ne reçoit :

- aucun accès SQL ;
- aucun token utilisateur ;
- aucune fonction d’écriture ;
- aucun outil d’appel métier ;
- aucun secret autre que sa propre clé injectée côté serveur ;
- aucune donnée d’un autre commerce.

## 3. Contrats internes proposés

Les noms sont proposés pour la conception ; ils ne doivent pas être implémentés avant validation.

### 3.1 Message entrant normalisé

```python
class NormalizedInboundMessage(StrictSchema):
    schema_version: Literal["m5-input-1"]
    channel: Literal["web", "whatsapp"]
    external_message_id: str | None
    conversation_id: str
    business_id: str
    user_id: str
    message_type: Literal["text", "audio", "interactive"]
    text: str | None
    audio: AudioInput | None
    received_at: datetime
    locale_hint: str | None
    correlation_id: str
```

### 3.2 Audio

```python
class AudioInput(StrictSchema):
    media_id: str | None
    mime_type: str
    size_bytes: int
    duration_seconds: float | None
    bytes_available: bool
```

### 3.3 Transcription

```python
class Transcript(StrictSchema):
    schema_version: Literal["m5-transcript-1"]
    text: str
    detected_language: Literal["fr", "en", "ewe", "mina", "unknown"]
    provider_language: str | None
    confidence: float | None
    quality: Literal["usable", "uncertain", "empty"]
```

Le score provider n’est jamais traité comme une preuve financière. `uncertain` provoque une clarification ou un aperçu particulièrement explicite.

Statuts de langue (D1, D8) : le français est prioritaire, l’anglais vient en deuxième étape et l’Éwé/Mina uniquement après validation linguistique et technique par des locuteurs natifs. Aucune langue n’est annoncée opérationnelle avant une validation réelle.

### 3.4 Compréhension

```python
class IntentResult(StrictSchema):
    schema_version: Literal["m5-intent-1"]
    intent: Literal[
        "record_operation",
        "consult_finances",
        "explain_finances",
        "confirm",
        "modify",
        "cancel",
        "help",
        "onboarding",
        "language_change",
        "out_of_scope",
        "unknown",
    ]
    confidence: float
    language: Literal["fr", "en", "ewe", "mina", "unknown"]
    missing_fields: list[str]
    ambiguity_codes: list[str]
    operation: "OperationDraft | None"
```

### 3.5 Opération

Le contrat doit réutiliser `TransactionOperationDraft` lorsque l’opération est une transaction financière. L’IA ne doit pas créer une deuxième représentation concurrente.

Pour les ventes détaillées, réutiliser `SaleExtractionDraft` puis `SaleDraftPayload`, avec les calculs dans `sale_conversation_service.py`.

Règles :

- amount en entier XOF ;
- type d’opération enum backend ;
- date explicite conservée ;
- moyen de paiement inconnu = champ inconnu, jamais deviné ;
- client/fournisseur obligatoire quand les règles métier l’exigent ;
- `confidence` aide au routage, mais ne remplace pas la validation ;
- `raw_excerpt` borné et non envoyé à un autre provider sans nécessité.

## 4. AI Gateway

### 4.1 Interface

```python
class AICapability(str, Enum):
    UNDERSTAND_MESSAGE = "understand_message"
    EXTRACT_SALE = "extract_sale"
    ANALYZE_FINANCIAL_SNAPSHOT = "analyze_financial_snapshot"
    TRANSCRIBE_AUDIO = "transcribe_audio"
    SYNTHESIZE_SPEECH = "synthesize_speech"


class AIProvider(Protocol):
    name: str

    async def execute(
        self,
        *,
        capability: AICapability,
        request: AIRequest,
    ) -> AIResponse:
        ...
```

La gateway doit prendre en charge :

- consommation du contrat d’événements normalisé (D9), jamais du format propriétaire de Meta ;
- sélection par capacité ;
- provider et modèle ;
- timeout ;
- retry uniquement avant appel effectif ou selon politique explicitement sûre ;
- fallback ;
- validation de contrat ;
- quota et budget ;
- métriques ;
- erreurs normalisées ;
- injection de l’adaptateur provider validé.

### 4.2 Registre

```text
AIProviderRegistry
  - register(provider_name, capability, provider_factory)
  - resolve(capability, policy, environment)
  - list_capabilities()
  - health_snapshot()
```

Le registre ne doit pas découvrir automatiquement des providers depuis le réseau. Les providers sont déclarés dans le code/configuration backend et doivent être explicitement activés.

### 4.3 Politiques d’appel

```text
deterministic_first:
  règles locales -> IA uniquement si nécessaire

single_call:
  un seul appel, aucun retry après timeout ou réponse ambiguë

fallback_on_rejection:
  fallback uniquement si l’appel n’a pas été accepté / est rejeté avant traitement

text_only_fallback:
  si TTS échoue, renvoyer le texte
```

Une réponse externe dont l’issue est incertaine ne doit pas être relancée automatiquement si elle peut avoir été facturée.

Quotas et limites (D3) : un quota ou une limite atteint bloque le nouvel appel IA ; les fonctions financières déterministes continuent ; aucune bascule automatique n’est autorisée pour contourner une limite. Toute bascule future respecte les autorisations, les quotas, les budgets et la confidentialité.

Issue inconnue après appel (D12) : vérifier l’état avant toute nouvelle tentative et ne jamais supposer l’échec. Des identifiants d’idempotence empêchent les doublons ; aucune opération financière n’est répétée aveuglément. L’incertitude d’un appel IA est distincte de celle d’une opération financière exécutée par le backend : la première peut être réévaluée selon la politique, la seconde exige une vérification d’état avant toute action.

### 4.4 Erreurs

```text
provider_disabled
configuration_error
authentication_error
rate_limited
timeout
network_error
invalid_response
schema_rejected
budget_exceeded
unsupported_language
content_policy_rejected
unknown_after_call
unknown
```

Le client reçoit un message simple. Les détails techniques restent dans les logs redigés et l’audit opérationnel. `unknown_after_call` (D12) signale une issue non déterminée : aucune écriture et aucun retry aveugle tant que l’état n’a pas été vérifié.

## 5. Fournisseurs potentiels

> **Historique d’étude (antérieur à M5-0.7).** Les trois options ci-dessous ont été évaluées avant la décision M5-0.7. RodiumAI n’est pas un fournisseur « potentiel » ni un simple « adaptateur optionnel » : il est le fournisseur d’accès principal validé (voir la note M5-0.8 en tête de document et l’orientation validée ci-dessous). Les options B et C ne sont pas activées sans décision explicite du Team Lead.

### Provider A — RodiumAI compatible OpenAI

**Réutilisation immédiate :** déjà utilisé dans le dépôt pour analyse financière, reformulation et extraction de vente.

Avantages :

- faible changement d’intégration pour le MVP ;
- endpoint compatible avec les clients HTTP existants ;
- possibilité de choisir des modèles rapides et des modèles d’analyse ;
- tests de contrat sans appel réseau externe.

Risques :

- disponibilité et capacités réellement dépendantes du modèle sélectionné ;
- JSON mode, paramètres de tokens et audio à vérifier par modèle ;
- aucune hypothèse de qualité ou de coût ne doit être codée sans test réel ;
- fallback multi-modèle doit rester borné.

### Provider B — OpenAI

**Réutilisation immédiate :** client STT compatible déjà présent ; extraction de vente déjà compatible avec un endpoint OpenAI.

Avantages :

- adapter distinct pour compréhension structurée, STT et TTS ;
- écosystème documenté, testable par contrats HTTP sans appel externe ;
- possibilité d’utiliser un provider différent de l’analyse Rodium.

Risques :

- modèle et API exacte à figer au moment de l’implémentation ;
- paramètres de sortie structurée et audio à tester par capability ;
- coût et limites de débit variables ;
- ne pas réutiliser une clé destinée à un autre environnement.

### Option C — Anthropic ou autre provider compatible

À garder comme troisième adaptateur potentiel, pas comme dépendance M5 initiale. L’architecture ne doit pas dépendre des noms de champs d’un provider. L’implémentation doit viser le contrat `AIProvider`.

### Orientation validée (M5-0.7)

1. RodiumAI est le fournisseur d'accès principal : tous les appels LLM et STT de l'architecture cible passent par `https://api.rodiumai.io/v1`.
2. Les modèles sont désignés par leur identifiant exact du catalogue RodiumAI ; aucun identifiant n'est inventé, aucun modèle n'est supposé accessible sans vérification.
3. Chaque modèle fait l'objet d'une liste d'autorisation explicite ; les alias `rodiumai/smart` et `rodium/*` sont interdits car ils peuvent contourner un quota interne.
4. Anthropic `claude-haiku-5-5` conserve un rôle spécialisé (classification, routage, extraction structurée), accessible via RodiumAI ; aucun accès direct Anthropic n'est ajouté sans décision explicite.
5. Aucun fournisseur direct Gemini, OpenAI ou Mistral n'est configuré comme alternative automatique sans autorisation du Team Lead.
6. Aucun fallback automatique ne contourne un quota, une restriction, un refus ou une erreur de paiement (`D3`).
7. Le cœur financier déterministe ne dépend jamais de RodiumAI pour ses calculs (`D7`).

## 6. AI Input

### Étape 1 — Normalisation

- trim et normalisation Unicode ;
- conservation du texte source dans la table `Message` selon la politique de rétention ;
- suppression des caractères de contrôle ;
- bornes de taille ;
- distinction entre texte utilisateur, titre de bouton, metadata canal et payload technique ;
- aucun champ technique ne doit être interprété comme instruction métier.

### Étape 2 — Audio

- vérifier MIME, taille, durée annoncée et taille réelle ;
- télécharger uniquement via provider de canal autorisé ;
- ne pas accepter d’URL arbitraire en production ;
- STT sans effet de bord ;
- stocker seulement la transcription nécessaire ;
- envoyer la transcription dans le même pipeline texte.

Conservation (D5) : le fichier audio est supprimé après une transcription réussie ; il n’est conservé plus longtemps qu’avec un consentement explicite et n’est jamais gardé inutilement. La politique de rétention des transcriptions textuelles est distincte et reste à préciser : elle ne se déduit pas automatiquement de celle de l’audio.

### Étape 3 — Langue

Langues au lancement (D1) :

- français prioritaire, langue de référence au lancement ;
- anglais en deuxième étape, non annoncé opérationnel avant validation ;
- Éwé/Mina uniquement après validation linguistique et technique (D8) : corpus validé par des locuteurs natifs, vocabulaire commercial et financier local vérifié, tests terrain avec commerçants, évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale, limites et variantes documentées.

Aucune langue n’est annoncée opérationnelle avant une validation réelle (D1).

La langue détectée sert à choisir la langue de réponse et le prompt, jamais à changer une règle financière.

### Étape 4 — Intentions

Ordre recommandé :

1. bouton de confirmation lié au pending courant ;
2. commande d’annulation/correction ;
3. small talk/help ;
4. consultations déterministes ;
5. déclaration de solde ;
6. extraction déterministe ;
7. AI Gateway pour reformulation/compréhension bornée ;
8. réponse hors périmètre.

### Étape 5 — Extraction et validation

```text
message
  -> intention
  -> opération candidate
  -> Pydantic extra=forbid
  -> règles financières
  -> champs manquants
  -> question ou aperçu
```

Le provider ne peut jamais :

- calculer le total financier final ;
- inventer un prix, client ou moyen de paiement ;
- choisir un compte par défaut lorsque le texte est ambigu ;
- écrire une transaction ;
- confirmer à la place du commerçant.

## 7. Conversation Manager

### 7.1 États

Conserver les états existants et les regrouper conceptuellement :

```text
IDLE
PROCESSING
AWAITING_CLARIFICATION
AWAITING_PROPOSAL_CONFIRMATION
AWAITING_CORRECTION
AWAITING_CANCELLATION_CONFIRMATION
EXPIRED
```

Les états spécifiques aux ventes peuvent rester des sous-états tant que la migration n’est pas nécessaire.

### 7.2 Session

Clé logique :

```text
(business_id, channel, channel_user_id)
```

Un utilisateur ne doit jamais obtenir le contexte d’une autre clé. Chaque conversation est rattachée à un commerce explicitement sélectionné ou confirmé (D6) : le commerce actif est résolu côté serveur avant chargement du contexte et n’est jamais deviné. Toute ambiguïté sur le commerce déclenche une confirmation avant poursuite. L’isolation entre commerces est stricte.

### 7.3 Turn

Chaque tour doit avoir :

- `conversation_id` ;
- `source_message_id` ;
- `correlation_id` ;
- état avant/après ;
- pending courant éventuel ;
- résultat de routage ;
- issue de confirmation ;
- provider/capability si appelé ;
- durée ;
- erreur normalisée.

### 7.4 Confirmation

Flux obligatoire pour une opération :

```text
message
  -> draft
  -> validation
  -> aperçu lisible
  -> confirmation explicite
  -> transaction atomique
```

Le bouton doit embarquer le `pending_id`. Les réponses `1/2/3` ne sont interprétées comme confirmation que dans l’état correct et avec un pending actif.

Expiration :

- `confirmation_expiry_minutes` conservé à 30 par défaut ;
- expiration atomique avant traitement ;
- aucune opération écrite après expiration ;
- réponse demandant de renvoyer l’opération.

## 8. AI Output

### 8.1 Réponses déterministes

Doivent rester déterministes :

- confirmation d’écriture ;
- annulation ;
- solde ;
- montants ;
- statut d’une créance ;
- erreur de validation ;
- expiration ;
- indisponibilité provider ;
- données manquantes.

### 8.2 Explication financière

Le pipeline existant est la référence :

```text
DB
  -> FinancialSnapshot
  -> snapshot hash
  -> minimisation
  -> provider
  -> FinancialAnalysisResultPayload
  -> vérification des references/amounts
  -> score backend
  -> texte commerçant
```

Une phrase libre ne doit pas contenir de montant non porté par un `fact` vérifié.

Persistance structurée des analyses (D10) : les analyses sont conservées sous forme structurée avec au minimum les résultats, la période analysée, les données ou références ayant servi, le statut de complétude et la traçabilité de l’origine. Elles ne remplacent jamais les données financières originales, qui restent la seule source de vérité.

### 8.3 TTS

Interface proposée :

```python
class TextToSpeechProvider(Protocol):
    name: str

    async def synthesize(
        self,
        *,
        text: str,
        language: str,
        voice: str | None,
        output_format: str,
    ) -> AudioOutput:
        ...
```

Règles :

- la synthèse vocale est facultative (D2) : la réponse textuelle est toujours disponible et reste canonique ;
- une indisponibilité TTS ne bloque jamais le traitement textuel ;
- jamais de réponse vocale simulée : sans provider TTS validé et disponible, seul le texte est renvoyé ;
- synthétiser uniquement une réponse texte déjà validée ;
- ne jamais synthétiser une proposition ambiguë comme si elle était confirmée ;
- repli texte si le provider est lent, indisponible ou non validé pour la langue ;
- ne pas annoncer Éwé/Mina audio avant validation native ;
- formats et taille de sortie bornés ;
- audio de sortie non persistant par défaut.

## 9. Coûts, quotas et fallback

La traçabilité des usages est obligatoire, sans inventer de tarifs (D4) : les coûts réels sont calculés à partir des données disponibles auprès des fournisseurs. Le suivi est effectué selon trois dimensions : commerçant, fournisseur IA et fonctionnalité (génération, transcription, synthèse vocale, etc.). Tant qu’aucune donnée tarifaire réelle n’est disponible, aucun montant n’est présenté comme un coût établi.

À enregistrer :

```text
business_id
provider
model
capability
input_units
output_units
audio_seconds
estimated_cost
status
created_at
```

Le champ `estimated_cost` n’est renseigné qu’à partir de données tarifaires réelles fournies par le provider ; sinon il reste vide et le suivi repose sur les unités enregistrées (D4).

Seuils :

- quota mensuel par commerce ;
- plafond par tour ;
- plafond audio secondes ;
- plafond tokens sortie ;
- limite de concurrence par commerce ;
- blocage des appels non essentiels lorsque le budget est dépassé.

Routage recommandé :

1. règles déterministes gratuites ;
2. provider rapide pour compréhension ;
3. provider plus coûteux seulement pour analyse explicitement demandée ;
4. fallback texte/déterministe ;
5. aucune escalade automatique vers un provider coûteux après timeout.

Blocage et latence (D3, D11) : un quota ou une limite atteinte bloque le nouvel appel IA sans contournement automatique, tandis que les fonctions financières déterministes continuent. Les délais maximums sont configurables, avec des timeouts par opération ou par fournisseur et une gestion explicite des erreurs. En cas d’échec du traitement, l’utilisateur en est informé clairement. Aucun seuil chiffré n’est inventé ici : des valeurs techniques seront proposées puis validées avant implémentation.

## 10. Sécurité IA

### Prompt injection

- considérer tout texte métier comme non fiable ;
- ne jamais concaténer une instruction utilisateur dans le message système ;
- séparer clairement instructions système, schéma et données ;
- ne jamais exécuter une action issue d’un texte provider ;
- ignorer les champs inconnus ;
- réinjecter seulement les données validées dans la réponse.

### Fuite de données

- snapshot minimisé ;
- aucune identité client pour l’analyse explicative ;
- pas de `raw_payload`, token ou secret au provider ;
- masquage des numéros/e-mails dans les textes ;
- rétention limitée de transcription/audio ;
- logs redigés.

### Inter-tenant

- provider appelé après résolution serveur du commerce ;
- snapshot construit avec `business_id` interne ;
- tests d’accès croisé obligatoires ;
- vérification que le payload externe ne contient aucune donnée d’un autre commerce.

### Écriture non confirmée

- l’IA ne reçoit aucun outil d’écriture ;
- `PendingConfirmation` obligatoire ;
- les services financiers revérifient les règles au moment de la confirmation ;
- idempotence par pending et opération ;
- audit de chaque succès, refus et expiration.

Confiance et ambiguïté (D7) : toute opération IA est validée par le backend ; un résultat ambigu ou insuffisant déclenche une clarification ou une confirmation. Aucune écriture n’est effectuée sans confirmation explicite. L’IA n’invente jamais montant, solde ni transaction : le moteur financier déterministe est la seule source de vérité.

## 11. Exemple d’entrée et sortie

### Message

```text
J'ai vendu 3 sacs de riz à 18 000 en cash, puis Kossi me doit 5 000.
```

### Sortie AI Input proposée

```json
{
  "schema_version": "m5-intent-1",
  "intent": "record_operation",
  "confidence": 0.88,
  "language": "fr",
  "missing_fields": [],
  "ambiguity_codes": ["sale_total_semantics"],
  "operation": null
}
```

La réponse ci-dessus ne doit pas être directement confirmable : le prix « à 18 000 » doit être clarifié comme prix unitaire ou total de ligne selon le flux de vente.

### Exemple non ambigu

```text
J'ai payé 3 000 cash pour le transport.
```

```json
{
  "schema_version": "m5-intent-1",
  "intent": "record_operation",
  "confidence": 0.98,
  "language": "fr",
  "missing_fields": [],
  "ambiguity_codes": [],
  "operation": {
    "operation_index": 1,
    "transaction_type": "expense",
    "amount": 3000,
    "currency": "XOF",
    "category": "transport",
    "payment_method": "cash",
    "description": "J'ai payé 3 000 cash pour le transport.",
    "needs_clarification": false
  }
}
```

Le backend produit ensuite l’aperçu et attend `Confirmer`.

## 12. Réponses de secours

| Situation | Réponse |
|---|---|
| Provider désactivé | expliquer que l’opération n’est pas enregistrée et proposer le format texte |
| Timeout STT | demander de réenvoyer le vocal ou d’écrire |
| langue non validée | répondre en français et demander une reformulation |
| JSON invalide | ne rien enregistrer, message générique |
| budget dépassé / quota atteint | utiliser les règles déterministes ou indiquer l’indisponibilité, sans bascule automatique (D3) |
| délai maximum ou timeout atteint | informer clairement que le traitement a échoué et proposer une alternative texte (D11) |
| issue d’appel inconnue | vérifier l’état avant toute nouvelle tentative ; ne pas supposer l’échec ni répéter une opération financière (D12) |
| TTS indisponible | envoyer le texte canonique, sans synthèse simulée (D2) |
| analyse insuffisante | afficher les données manquantes, sans hypothèse inventée (D7) |

Tout test d’intégration externe qui n’a pas pu être réalisé faute d’accès est rapporté avec le statut « non exécuté ». Aucune réponse IA n’est fabriquée pour masquer une indisponibilité.

## 13. Décisions M5-0, statut et périmètre

Les douze arbitrages ci-dessous sont validés par le Team Lead. Ils font foi pour la conception M5 ; en cas de divergence avec une section précédente, c’est la décision ci-dessous qui prévaut.

| ID | Décision | Statut |
|---|---|---|
| D1 | Français prioritaire ; anglais en deuxième étape ; Éwé/Mina après validation linguistique et technique. Aucune langue annoncée opérationnelle avant validation réelle. | Validé |
| D2 | Synthèse vocale facultative ; réponse textuelle toujours disponible ; indisponibilité TTS non bloquante pour le traitement textuel ; jamais de réponse vocale simulée. | Validé |
| D3 | Quota ou limite atteint → blocage du nouvel appel IA ; fonctions financières déterministes maintenues ; pas de bascule automatique pour contourner une limite ; toute bascule future respecte autorisations, quotas, budgets et confidentialité. | Validé |
| D4 | Traçabilité par commerçant, fournisseur IA et fonctionnalité (génération, transcription, synthèse vocale, etc.) ; aucun tarif inventé ; coûts réels calculés à partir des données disponibles auprès des fournisseurs. | Validé |
| D5 | Fichier audio supprimé après transcription réussie ; conservation plus longue uniquement avec consentement explicite ; rétention des transcriptions textuelles distincte et à préciser. | Validé |
| D6 | Chaque conversation rattachée à un commerce explicitement sélectionné ou confirmé, jamais deviné ; ambiguïté → confirmation avant poursuite ; isolation stricte entre commerces. | Validé |
| D7 | Toute opération IA validée par le backend ; ambigu ou insuffisant → clarification ou confirmation ; aucune écriture sans confirmation explicite ; l’IA n’invente jamais montant, solde ou transaction ; moteur financier déterministe = seule source de vérité. | Validé |
| D8 | Éwé/Mina : corpus validé par locuteurs natifs, vocabulaire commercial et financier local vérifié, tests terrain avec commerçants, évaluation séparée de la reconnaissance vocale, de la compréhension et de la synthèse vocale, limites et variantes documentées. | Validé |
| D9 | Contrat d’événements normalisé indépendant de Meta ; moteur conversationnel non dépendant du format propriétaire ; adaptateur Meta convertissant les événements entrants ; séparation réception / normalisation / traitement / envoi. | Validé |
| D10 | Analyses conservées sous forme structurée (résultats, période analysée, références, complétude, origine) ; elles ne remplacent jamais les données financières originales. | Validé |
| D11 | Délais maximums configurables ; timeouts par opération ou fournisseur ; erreurs gérées explicitement ; information claire si le traitement échoue ; aucun seuil chiffré inventé, valeurs techniques à valider avant implémentation. | Validé |
| D12 | Vérifier l’état avant nouvelle tentative ; ne pas supposer l’échec ; identifiants d’idempotence ; jamais de répétition aveugle d’une opération financière ; distinguer l’incertitude d’un appel IA de celle d’une opération financière exécutée par le backend. | Validé |

### Points techniques restant à définir

- Seuils de latence et timeouts (D11) : proposer des valeurs techniques, puis les valider avant implémentation.
- Coûts et tarifs réels des fournisseurs (D4) : aucun tarif ne doit être supposé ou codé sans donnée réelle.
- Modalités de consentement et rétention des transcriptions textuelles (D5) : politique distincte de celle de l’audio, à préciser sans déduction automatique.
- Politique détaillée de bascule fournisseur (D3) : conditions, autorisations et garde-fous à cadrer avant toute activation.
- Corpus et seuils Éwé/Mina (D8) : validation native, vocabulaire local, tests terrain et seuils d’évaluation à établir.
- Seuils de confiance déclenchant la clarification (D7) : à définir et valider sur des cas réels.
- Liste d'autorisation des modèles : le fournisseur d'accès RodiumAI est validé ; les identifiants exacts à autoriser par capability restent à valider (candidats vérifiés en M5-0.7 : `google/gemini-3.8-flash`, `anthropic/claude-haiku-5-5`, `google/gemini-3.5-transcribe`, `openai/gpt-transcribe`, `google/gemini-3.5-flash-lite`).

### Non implémenté / Non exécuté

Non implémenté à ce stade (document de conception uniquement) :

- TTS (synthèse vocale réelle) ;
- intégration Meta réelle ;
- appels fournisseurs réels ;
- persistance structurée des analyses (D10) ;
- contrat d’événements normalisé (D9) sous forme implémentée.

Non exécuté (validations externes à réaliser) :

- validation Meta (format d’événements, livraison, webhook) ;
- tests STT/TTS réels ;
- mesure des coûts et de la latence réels ;
- validation native Éwé/Mina par locuteurs natifs et commerçants.

Aucun de ces éléments n’est présenté comme opérationnel dans ce document.

