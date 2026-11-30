# M5-0.1 — Étude des fournisseurs IA

**Date :** 30 novembre 2026  
**Statut :** phase d’audit, de recherche documentaire et de conception. Aucune implémentation.  
**Périmètre :** RodiumAI, OpenAI, Google Gemini, Mistral AI, Anthropic (Claude Haiku 5.5). Évaluation séparée LLM, STT et TTS.  
**Référence de décision :** arbitrages M5-0 `D1` à `D12` (voir `docs/REVUE_ET_VALIDATION_M5.md` §15).

> **Mise à jour M5-0.8.** Le Team Lead a validé RodiumAI comme fournisseur d'accès IA principal (M5-0.7). Les scénarios de fournisseurs directs décrits dans ce document sont des **références historiques d'étude** : ils ne constituent pas des alternatives activables sans décision explicite. Anthropic conserve son rôle spécialisé confirmé. La distinction s'applique : fournisseur d'accès = RodiumAI ; éditeur du modèle = Google/OpenAI/Anthropic/Mistral ; identifiant exact = valeur du catalogue RodiumAI ; fonctionnalité = capability.

## 0. Méthode et règles de preuve

- Sources **officielles et publiques** uniquement : documentation, pages de tarifs, conditions, politiques de confidentialité, pages de statut, catalogue public `GET /v1/models`.
- Date d’accès unique pour toutes les pages : **2026-11-30**. Les tarifs et catalogues étant volatils, toute valeur ci-dessous est datée.
- L’outil de recherche web a renvoyé une erreur HTTP 402 pendant cette passe ; les sources ont donc été consultées par accès direct aux URL officielles connues. Aucune source tierce n’est utilisée comme fait.
- Un seul appel API a été effectué : `GET https://api.rodiumai.io/v1/models`, endpoint **explicitement documenté comme public et sans clé**. Aucun autre appel externe, aucune clé, aucun secret.
- Ce qui n’est pas publiquement documenté est marqué **« non documenté / non vérifié »**. Aucune capacité, aucun prix, aucune limite, aucune performance ni latence n’est déduit ou inventé.
- Aucun test de qualité française, aucun test terrain Éwé/Mina et aucune mesure de latence n’ont été réalisés ici, conformément à `D8` et `D11`.

Références : `[Rxx]` RodiumAI, `[Oxx]` OpenAI, `[Gxx]` Gemini, `[Mxx]` Mistral, `[Hxx]` Anthropic / Claude Haiku 5.5. Liste complète en fin de document. Claude Haiku 5.5 est un **candidat** et non un fournisseur sélectionné en production.

## 1. Synthèse comparative des capacités documentées

| Fournisseur | LLM structuré | STT avec indice lexical | TTS | Français documenté | Tarif public | SLA public |
|---|---|---|---|---|---|---|
| RodiumAI | `response_format` `json_object`/`json_schema` si `supports_json_mode` | `prompt` (indice souple), `language=fr` | Oui, plusieurs modèles | `fr` comme indice de langue ; pas de benchmark | RODI, dynamique via `GET /v1/models` | Non |
| OpenAI | Structured Outputs strict, schéma JSON contraignant | `prompt` + `keywords`, `fr` explicite | Oui, modèles dédiés | `fr` explicite pour STT/TTS ; pas de benchmark LLM | USD, page pricing | Non (statut agrégé seul) |
| Gemini | `response_format` JSON Schema via Interactions API | `custom_vocabulary` jusqu’à 1 000 termes, `fr-FR` | Oui, `gemini-3.8-flash-tts` | `fr-FR` et `fr-CA` documentés pour STT/TTS ; pas de liste LLM | USD, grille avec changements annoncés | Non pour Developer API |
| Mistral | Custom structured outputs Pydantic/Zod/JSON Schema | `context_bias` keyphrases + texte libre, `fr` | Oui, Voxtral TTS 3 | `fr` en performance « strong expected » ; pas de score | USD, contradiction FAQ/doc | Non |
| Anthropic Haiku 5.5 | `output_config.format` JSON Schema, décodage contraint, limites explicites | **Aucune capacité STT documentée pour ce modèle** | **Aucune capacité TTS documentée pour ce modèle** | Multilinguisme générique ; aucun benchmark français publié | USD, seuil de longueur de prompt 100 K | Statut public, pas de SLA chiffré |

**Lecture :** aucun fournisseur ne publie de benchmark de compréhension financière en français, ni de mesure de latence chiffrée, ni de taux de réussite sur montants et vocabulaire commercial. Ces points restent à mesurer en condition réelle (`D8`, `D11`). Claude Haiku 5.5 est le seul candidat à ne documenter **aucune** capacité audio : il ne doit pas être présenté comme un fournisseur STT ou TTS.

## 2. RodiumAI

### 2.1 Nature du service

RodiumAI est officiellement une plateforme d’infrastructure et de facturation, **pas un nom de modèle** : « Africa’s AI Infrastructure Platform », « One API. Multiple models », API compatible OpenAI sur `https://api.rodiumai.io/v1` `[R1][R5][R23]`. Les requêtes sont routées vers un « healthy upstream » configuré pour le modèle choisi : intégrations directes (OpenAI, Anthropic, Google, DeepSeek, Groq), Microsoft Azure AI Foundry ou Amazon Bedrock `[R22][R24]`. Le caractère d’agrégateur est donc confirmé par des sources officielles.

### 2.2 API de génération textuelle

- Endpoints : `POST /v1/chat/completions` (compatible OpenAI), `POST /v1/messages` (base Anthropic), `POST /v1/responses` `[R3][R4][R6][R7]`.
- Authentification `Authorization: Bearer rd_sk_…` ; `x-api-key` uniquement sur `/v1/messages` et `/v1/audio/*` `[R18][R21]`.
- Paramètres : `model`, `messages`, `max_tokens`, `max_completion_tokens`, `temperature`, `top_p`, `stream`, `tools`, `tool_choice`, `response_format`, `n`, `session_id` `[R6][R7]`.
- `response_format` accepte `json_object` ou `json_schema` **quand le modèle déclare `supports_json_mode`** dans `GET /v1/models` `[R6][R19][R27]`.
- Limite de corps : **10 MiB**, au-delà `413 payload_too_large`. En-tête `X-Request-Id` sur chaque réponse `[R4][R17]`.
- `usage` expose les tokens mais **aucun montant RODI** ; le coût est consultable dans le dashboard ou par différence de `GET /v1/wallet` `[R13]`.
- **Non documenté / non vérifié :** sémantique stricte de `json_schema` (`strict`, `additionalProperties`, garantie de conformité).

### 2.3 API de transcription

- `POST /v1/audio/transcriptions`, `multipart/form-data`, champs `file` et `model` obligatoires `[R9][R10]`.
- `language` en code ISO-639-1, exemples officiels `en` et `fr` : le français est documenté comme **indice**, pas comme garantie de reconnaissance `[R9][R30][R31]`.
- `prompt` décrit comme « soft hint, not a hard constraint » pour stabiliser noms et jargon `[R9][R10]`.
- Limite de taille contradictoire dans les sources officielles : **10 MiB** pour la requête entière dans les guides, **25 MB** sur certaines fiches modèles `[R9][R30][R31]`. Retenir la limite la plus stricte (10 MiB) tant que la contradiction n’est pas tranchée par le fournisseur.
- **Non documenté / non vérifié :** durée maximale audio, liste exhaustive des langues réellement supportées, performances par langue.

### 2.4 API de synthèse vocale

- `POST /v1/audio/speech` existe, entrée JSON, sortie octets audio `[R11][R12]`.
- Modèles documentés : `openai/gpt-4o-mini-tts`, `google/gemini-2.5-flash-tts` et `google/gemini-2.5-pro-tts` (marqués `unavailable` dans le catalogue du 30/11/2026), `xai/tts`, `qwen/qwen3-tts-1-7b-*`, `minimax/speech-2-8` `[R11][R27][R32]`.
- Formats : `mp3` par défaut, WAV pour Gemini (PCM enveloppé), `pcm` sur demande ; les modèles xAI acceptent `mp3`, `wav`, `flac`, `opus`, `pcm` « là où le modèle le prend en charge » `[R11][R32]`.
- **Désactivation :** aucun interrupteur TTS global documenté. Le mécanisme existant est la liste `allowed_models` de la clé (un modèle exclu donne `403 model_not_allowed`) `[R18][R22]`. Côté contrat applicatif, ne pas appeler l’endpoint garantit l’absence de coût et de voix (`D2`).
- **Non documenté / non vérifié :** liste exhaustive des voix et identifiants exacts par modèle.

### 2.5 Catalogue, tarification, quotas, erreurs, disponibilité

- `GET /v1/models` est public et a renvoyé **218 entrées** le 2026-11-30 : 6 alias RodiumAI et 212 modèles réels. Identifiants de la forme `<provider>/<model>`, sensibles à la casse `[R19][R27]`.
- Répartition observée : OpenAI 59, Google 37, Anthropic 15, xAI 13, Qwen 20, BytePlus 20, MiniMax 17, Meta 7, Mistral 8, DeepSeek 6, Z.ai 6, Moonshot 4, RodiumAI 6 `[R27]`.
- Unités : **RODI**, « 1 RODI = 1 XOF au rechargement », portefeuille prépayé, recharge minimale 500 RODI `[R13][R14][R23]`.
- Frais de plateforme :

| Source officielle | Formulation |
|---|---|
| Page tarifs `[R14]` | « 5,5 % sur chaque requête réussie, déjà inclus dans les prix des modèles » |
| Guide tarification `[R13]` | « prix incluant un buffer FX de 3 % et la marge plateforme, sans frais supplémentaires par requête » |

Ces deux formulations ne sont pas réconciliées dans les sources publiques. Aucun pourcentage maison ne doit être documenté dans M5 sans clarification écrite du fournisseur.

- Tarifs live observés le 2026-11-30, en RODI par million de tokens (entrée / sortie / cache) `[R27]` :

| Modèle | Entrée | Sortie | Cache |
|---|---:|---:|---:|
| `openai/gpt-4o` | 1 928,5 | 7 713,8 | 964,3 |
| `anthropic/claude-sonnet-4-6` | 2 314,2 | 11 570,7 | 231,5 |
| `google/gemini-3.8-flash` | 578,6 | 2 892,7 | 57,9 |
| `deepseek/deepseek-v3.2` | 478,3 | 1 427,1 | non documenté |

- Audio : `openai/gpt-transcribe` **3,5 RODI/minute**, `openai/gpt-4o-transcribe-diarize` **4,7 RODI/minute** ; `xai/tts` et `qwen/qwen3-tts-1-7b-*` **11,6 RODI / 1 000 caractères**, `minimax/speech-2-8` **77,2 RODI / 1 000 caractères**, `openai/gpt-4o-mini-tts` **9 256,5 RODI / M tokens audio** + 462,9 RODI / M tokens texte `[R27][R30][R31][R32]`.
- Le guide demande explicitement de **lire les prix depuis `GET /v1/models` plutôt que de les figer** `[R13]`. Les montants USD affichés sur les fiches modèles sont des taux de référence « wholesale », pas le prix facturé `[R29][R32]`.
- Mécanique : estimation avant appel, `hold`, `402 insufficient_balance` si solde insuffisant, règlement sur l’usage réel non plafonné par le `hold`, arrondi au 0,1 RODI supérieur par compartiment `[R13]`.
- Quotas : par clé **et** par modèle, fenêtres UTC fixes, RPM/TPM/RPD. Défaut **60 requêtes et 60 000 tokens/minute** si le modèle ne définit rien. `429` avec en-tête `Retry-After`. **Aucun en-tête `X-RateLimit-*`** `[R15]`. Quota mensuel de clé : `403 api_key_quota_exceeded`, avec avertissement officiel de léger dépassement sous concurrence `[R18]`.
- Erreurs notables : `400 invalid_model_format`, `402 insufficient_balance`, `403 model_not_allowed`, `403 api_key_quota_exceeded`, `413 payload_too_large`, `429 rate_limit_exceeded`, `502 provider_unavailable`, `503 model_unavailable`, `504 timeout` `[R16][R17]`. En streaming, le statut reste `200` et l’objet `error` arrive dans un chunk `data:` ; il faut inspecter chaque chunk `[R16]`.
- Retry officiel : uniquement `429` et `5xx`, en respectant `Retry-After` ; les SDK OpenAI retryent **deux fois par défaut**, donc `max_retries=0` est nécessaire si la boucle applicative est propre `[R16]`.
- Disponibilité : sondes publiques `/v1/healthz` et `/v1/readyz` `[R4]`. **Aucune page de statut publique accessible, aucun SLA chiffré**, services fournis « as is / as available » `[R23][R36][R37]`. Plateforme hébergée sur AWS Irlande ; les upstreams peuvent traiter ailleurs `[R22][R24]`.

### 2.6 Routage interne et compatibilité avec `D3`

Alias virtuels officiels : `rodiumai/smart`, `rodium/auto`, `rodium/basic`, `rodium/fast`, `rodium/pro`, `rodium/max` `[R8][R27]`.

- `rodiumai/smart` : un routeur reçoit **jusqu’aux 4 000 premiers caractères du prompt**, dispose de **12 secondes**, et renvoie un modèle, des alternates, une intention et une confiance `[R8][R22]`.
- Si le routeur échoue ou choisit un modèle hors pool, la passerelle utilise un alternate ou le premier membre du profil `pro`, pose `fallback_used: true` et **ne fait pas échouer la requête** `[R8]`.
- La passerelle peut **changer de fournisseur pour le même modèle** ; le client ne paie alors pas plus cher que le prix du fournisseur principal pour ces tokens `[R13]`.
- Les candidats sont filtrés par `allowed_models` `[R8][R18]`.

**Analyse critique au regard de `D3` :** ces mécanismes ne sont pas documentés comme contournant un quota, mais ils **ne garantissent pas le respect d’une règle métier interne**. Un quota applicatif défini « par modèle » peut être contourné si l’application réessaie avec un alias `rodium/*` après épuisement sur `RODIUM_MODEL`. La bascule de fournisseur pour un même modèle est invisible dans le champ `model` de la réponse. Le quota de clé RodiumAI peut être légèrement dépassé sous concurrence et ne peut donc pas servir de garde-fou strict. Une allocation de facturation `provided` insuffisante retombe sur le portefeuille principal sans erreur explicite.

Le contrat interne doit donc imposer, indépendamment du fournisseur : identifiants concrets épinglés, interdiction des alias intelligents, allowlist `allowed_models`, quota applicatif atomique avant appel, traitement terminal de `402`/`403`/`429`, désactivation des retries SDK, et journalisation de `X-Request-Id`, `error.code`, `usage`, `rodiumai_routing` et de l’écart de wallet. Détail dans `M5_01_DECISIONS_TECHNIQUES.md`.

### 2.7 Confidentialité

- Responsable : RodiumAI, Inc. (Delaware), politique effective le 2026-10-24 `[R22][R23][R24]`.
- **Textes des prompts et réponses conservés 90 jours par défaut**, désactivable dans le dashboard ; audio, images, vidéos et embeddings **jamais conservés** par la passerelle `[R22][R24]`.
- RodiumAI déclare ne pas utiliser le contenu stocké pour entraîner et ne pas le vendre `[R22][R23]`.
- **L’upstream applique sa propre rétention et ses propres règles d’entraînement, que RodiumAI ne contrôle pas** `[R22][R24]`. Désactiver le stockage chez RodiumAI ne modifie pas la rétention chez OpenAI, Google, Anthropic, etc.
- Aucun certificat SOC 2 propre à RodiumAI n’est annoncé sur la page Trust `[R24]`.

## 3. OpenAI

### 3.1 LLM

- Catalogue documenté le 2026-11-30 : `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`, ainsi que des modèles spécialisés `[O1][O5]`. Déclaration générale : « all latest OpenAI models support text and image input, text output, multilingual capabilities, and vision » `[O1]`.
- **Structured Outputs** : « constrains completed, non-refusal model output to your supplied JSON Schema ». JSON mode garantit du JSON valide, pas l’adhésion à un schéma `[O4]`. Contraintes documentées : racine objet, **tous les champs requis**, `additionalProperties: false`, jusqu’à 5 000 propriétés et 10 niveaux, types supportés limités, `allOf`/`not`/`if` non supportés `[O4]`.
- Refus détectable programmatiquement via une pièce de type `refusal` ; réponses incomplètes via `status: "incomplete"` `[O4]`. Recommandation officielle : demander le fait manquant plutôt que de deviner `[O12]`.
- Tarifs USD par million de tokens, contexte court (≤ 272 K) `[O3]` : `gpt-6.2-astra` 8 / 40 ; `gpt-6.2-sol` 2 / 10 ; `gpt-6.1-terra` 1 / 5 ; `gpt-6-luna` 0,10 / 0,50. Contexte long : entrée et cache ×2, sortie ×1,5. Batch −50 %, Fast ×2, Ultrafast ×3 puis ×6 à partir du 2027-03-01.
- Rate limits par organisation et projet, en-têtes `Retry-After` et `x-ratelimit-*`, erreurs `429 rate_limit_error` et `503 service_unavailable_error`. **Ne pas retry les erreurs de quota ou de facturation** `[O9][O11]`. Hard spend limit → `429` `[O11]`.
- Uptime agrégé publié sur `status.openai.com` (APIs 99,97 % sur la fenêtre Sep–Nov 2026) ; **aucun SLA contractuel public chiffré trouvé** `[O10]`.

### 3.2 STT

- Modèles : `gpt-transcribe` (haute précision, recommandé), `gpt-live-transcribe` (basse latence), `gpt-realtime-whisper` (streaming) `[O6][O7]`.
- `whisper-1`, `gpt-4o-transcribe`, `gpt-4o-mini-transcribe` et `/v1/audio/translations` sont **dépréciés, arrêt le 2027-02-26** `[O6]`.
- Français explicitement documenté : code `fr`, exemple officiel `{"text": "Bonjour, pouvez-vous m'entendre ?", "languages": [{"code": "fr"}]}` `[O6]`.
- Indices : `prompt` (contexte libre) et `keywords` (termes littéraux attendus, un par ligne, sans `<`/`>` ni retour ligne) `[O6]`. Avertissement officiel : les keywords sont des indices, pas des sorties obligatoires ; évaluer s’ils améliorent la précision sans faire apparaître des termes non prononcés.
- Limite : **25 MB maximum**, formats `flac`, `mp3`, `mp4`, `mpeg`, `mpga`, `m4a`, `ogg`, `wav`, `webm` `[O6]`.
- Tarif : `gpt-transcribe` **0,0045 USD/minute** ; `gpt-live-transcribe` et `gpt-realtime-whisper` 0,017 USD/min `[O7][O3]`.
- **Non documenté / non vérifié :** performances chiffrées sur montants, nombres, vocabulaire commercial, accents et bruit ; durée maximale ; latence en ms.

### 3.3 TTS

- Modèles : `gpt-4o-mini-tts`, `tts-1`, `tts-1-hd`. **Dépréciés, arrêt le 2027-01-06**, migration vers `gpt-realtime-2.1-mini` via Realtime API (ce modèle n’est pas supporté par `/v1/audio/speech`) `[O8]`.
- Français dans la liste des langues, mais mention officielle : « voices are currently optimized for English » `[O8]`.
- Formats : `mp3`, `opus`, `aac`, `flac`, `wav`, `pcm` ; streaming par chunk transfer encoding `[O8]`.
- Tarifs : `gpt-4o-mini-tts` 12 USD / M tokens audio en sortie + 0,60 USD / M tokens texte en entrée ; `tts-1` 15 USD / M caractères ; `tts-1-hd` 30 USD / M caractères `[O3]`.
- La politique d’usage exige une divulgation claire à l’utilisateur final que la voix est générée par IA `[O8]`.
- **Non documenté / non vérifié :** interrupteur côté fournisseur désactivant spécifiquement le TTS. Côté contrat applicatif, ne pas appeler l’endpoint suffit (`D2`).

### 3.4 Confidentialité

- « As of March 1, 2023, data sent to the OpenAI API is not used to train or improve OpenAI models (unless you explicitly opt in) » `[O14]`.
- Abuse monitoring jusqu’à 30 jours ; ZDR sur approbation. `/v1/audio/transcriptions` : abuse monitoring nul, ZDR éligible ; `/v1/audio/speech` : 30 jours d’abuse monitoring, ZDR éligible mais non éligible à la rétention privée `[O14]`.
- Résidence régionale disponible, avec **+10 %** sur les modèles sortis après le 2026-03-05 `[O15]`.
- Conformité : SOC 2 Type 2, ISO 27001/27701/27017/27018/42001, GDPR/CCPA/HIPAA/FERPA, DPA et BAA `[O16]`.

## 4. Google Gemini

### 4.1 Périmètre produit

Quatre produits distincts ne doivent pas être confondus : Gemini Developer API (AI Studio), Gemini platform API / Vertex AI, Cloud Speech-to-Text et Cloud Text-to-Speech `[G4][G30][G31]`. Les prix ci-dessous sont ceux du **Gemini Developer API**.

### 4.2 LLM

- Famille Gemini 4 : `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gemini-4-argon`, contexte 1 048 576 tokens, sortie 65 536 en synchrone `[G1][G32]`. Variantes `gemini-3.8-flash`, `gemini-3.5-flash-lite` etc. `gemini-2.5-flash`/`pro` dépréciés avec routage automatique à partir du 2026-12-01 `[G1]`.
- Sortie structurée : `response_format` JSON Schema via Interactions API, SDK Python Pydantic, SDK JS Zod ; `object`, `array`, `enum`, `anyOf`, `$ref`, streaming de fragments JSON valides `[G3]`. Contrainte documentée : **tous les champs obligatoires**, ne pas imposer l’ordre des champs. Combinaison avec outils en preview, réservée à Gemini 4 et Gemini 3 `[G3][G17]`.
- Filtres de sécurité ajustables, blocage HTTP `400` avec codes `safety`, `jailbreak`, `language`, `content_blocked` etc. `[G19][G16]`. **Aucun seuil de refus paramétrable documenté.**
- Tarifs USD / M tokens, palier payant `[G2]` :

| Modèle | Entrée | Sortie | Changement annoncé |
|---|---:|---:|---|
| `gemini-4-carbon` | 2,00 | 10,00 | 4,00 / 20,00 dès 2026-12-01 |
| `gemini-4-argon` | 2,00 | 10,00 | 4,00 / 20,00 dès 2026-12-01 |
| `gemini-4-neon` | 3,00 | 15,00 | inchangé |
| `gemini-4-hydrogen` | 1,50 | 7,50 | inchangé, palier gratuit |
| `gemini-3.8-flash` | 0,75 | 3,75 | 1,50 / 7,50 dès 2027-01-01 |
| `gemini-3.5-flash-lite` | 0,30 | 2,50 | inchangé |

Batch et Flex −50 %, Priority +80 à 100 %, cache implicite −90 % `[G2][G18]`.
- Rate limits en RPM/TPM/RPD **par projet**, reset RPD à minuit heure du Pacifique ; plafonds de dépense sur fenêtre glissante de 10 min, dépassement `429 RESOURCE_EXHAUSTED` `[G5]`. Retry avec jitter sur `429`, `408`, `5xx` uniquement ; SDK Python jusqu’à 4 tentatives `[G16][G17]`. Aucun en-tête `Retry-After` documenté dans les pages consultées.
- SLA chiffré : seul le Vertex AI Platform SLA est public ; **aucun SLA chiffré pour Developer API** `[G27]`.

### 4.3 STT

- Modèles dédiés de l’API Gemini : `gemini-3.5-transcribe` (unary) et `gemini-3.5-transcribe-live` (Live API) `[G6][G7][G8]`. Le modèle multimodal `gemini-4-hydrogen` peut aussi transcrire sur prompt, mais **n’est pas un modèle STT dédié** `[G4]`.
- **Français `fr-FR` explicitement supporté**, avec détection automatique et code-switching `[G6][G7]`.
- Normalisation inverse documentée en mode `smart` : « twenty six million dollars » devient `$26M`, mise en forme des dates, devises et nombres `[G7]`.
- `custom_vocabulary` jusqu’à **1 000 termes** (meilleurs résultats jusqu’à 100), pour jargon, marques et noms propres ; **incompatible avec diarisation et timestamps word-level** `[G7][G6]`.
- Limites : 1 h par requête unary, 30 min avec diarisation ou timestamps, **troncation silencieuse au-delà** ; session Live 10 min maximum `[G6][G7][G8]`.
- Tarifs `[G2][G6]` : `gemini-3.5-transcribe` 2 USD / M tokens audio entrée (~0,003 USD/min) + 12 USD / M tokens texte sortie (~0,002 USD/min), blendé ~**0,005 USD/min** ; version live ~0,009 USD/min. Ni Batch, ni Flex, ni Priority pour ces modèles.
- **Non documenté / non vérifié :** WER, précision par accent ou bruit, latence en ms.

### 4.4 TTS

- Modèles documentés : `gemini-3.8-flash-tts` (130 langues dont French) et `gemini-3.8-flash-lite-tts` (101 langues dont French) `[G9][G11]`. API **`v1beta` requise** `[G9][G10]`.
- 30 voix studio prédéfinies, Extended Voice Library, voice design, replication avec consentement (phrases `fr-FR` et `fr-CA` documentées) `[G10][G12]`.
- Formats : WAV 24 kHz mono en unary, PCM brut `audio/l16` en streaming ; surcharges `audio/mulaw`, `audio/alaw`, sample rates 24/16/8 kHz `[G9][G10]`.
- Tarifs USD / M tokens `[G9][G11]` : Flash TTS entrée 0,50 puis 1,00 dès 2027-01-01, sortie audio 9,00 puis 18,00 ; Flash-Lite 0,50 puis 1,00 / 6,00 puis 12,00.
- **Filigrane SynthID appliqué à tout audio synthétisé**, sans option de désactivation documentée `[G12]`.
- Aucun interrupteur API de désactivation TTS documenté. Côté contrat applicatif, ne pas appeler l’endpoint suffit (`D2`).

### 4.5 Confidentialité

- Palier **gratuit** : prompts, fichiers et réponses **utilisés pour améliorer les produits**, avec relecteurs humains possibles après dissociation du compte `[G13]`. Palier **payant** : pas d’utilisation pour amélioration, traitement selon DPA `[G13][G26]`.
- Abuse monitoring : prompts, contexte et sorties conservés **55 jours**, usage limité à l’application des politiques `[G14]`. Logs développeurs rétention configurable 7/14/28/55 jours `[G15]`.
- EEA, Suisse et Royaume-Uni : **palier payant obligatoire** pour les API clients `[G13][G21]`.

## 5. Mistral AI

### 5.1 LLM

- Catégories documentées : Generalist, OCR, Audio (Voxtral), Code, Embedding, Moderation, Time series `[M1][M2]`. Mistral Large 4 (`mistral-large-4-0`) contexte 1 M tokens, Small 4 256 K `[M8][M27]`.
- Français explicitement listé parmi les langues à « strong expected performance » ; Large 4 annoncé « natively fluent in 160+ languages » `[M21][M27]`. **Aucun score par langue publié.**
- Sortie structurée : JSON mode `response_format={"type":"json_object"}` et custom structured outputs via schéma Pydantic/Zod/JSON Schema, `strict: true`, `additionalProperties: false`, `required` `[M4][M5][M36]`. JSON mode **ne garantit pas** l’adhésion à un schéma précis `[M36]`.
- `safe_prompt` documenté comme première niveau de modération `[M6][M22]`. **Non documenté / non vérifié :** champ `refusal`, score d’ambiguïté, politique de refus formalisée.
- Tarifs USD / M tokens, doc technique `[M11]` :

| Modèle | Entrée | Sortie |
|---|---:|---:|
| Mistral Large 4 | 0,70 | 2,10 |
| Mistral Small 4 | 0,15 | 0,60 |
| Ministral 3 14B / 8B / 3B | 0,20 / 0,15 / 0,10 | 0,20 / 0,15 / 0,10 |

Batch −50 %, tokens cachés jusqu’à −90 %, régional +10 %, Priority Tier ×1,75 `[M11][M18]`.
- **Contradiction officielle :** la FAQ de `mistral.ai/pricing` affiche 0,50 / 1,50 USD pour « Mistral Large », alors que `docs.mistral.ai/inference/pricing` indique 0,70 / 2,10 pour Large 4 `[M3][M11]`. À trancher avant tout chiffrage définitif.
- Rate limits par Workspace, partagés entre clés, avec `Retry-After` et en-têtes `x-ratelimit-*`. Free mode à 0 requête pour les principaux modèles de chat (code 1300) `[M13][M20]`. Plafond de dépense mensuel par organisation et workspace ; dépassement → suspension `[M25]`.
- Statut `status.mistral.ai` non accessible (HTTP 403) ; aucun SLA chiffré public, sauf SLA custom Enterprise `[M20][M37]`.

### 5.2 STT

- **Une API STT officielle existe** : `POST /v1/audio/transcriptions`, streaming SSE, sessions realtime WebSocket `[M7][M10][M30]`.
- Modèles : `voxtral-mini-transcribe-3-0`, `voxtral-small-transcribe-3-0`, `voxtral-mini-transcribe-realtime-3-0` `[M29][M30]`.
- **53 langues dont French (`fr`)** pour la transcription de fichiers, 45 pour le realtime `[M16]`.
- `context_bias` documenté : keyphrases (noms, acronymes, codes produits) et texte libre ; **favorise les termes sans les imposer**, partage la fenêtre de contexte avec l’audio, non modifiable après le début `[M17]`.
- Documentation officielle : « transcription is optimized for clear speech ; heavy background noise reduces accuracy ». **Aucune métrique chiffrée** par accent ou bruit `[M22]`.
- Formats WAV, MP3, FLAC, OGG, WEBM ; durée max 60 min, taille max 500 Mo `[M22][M34][M35]`.
- Tarifs `[M11]` : Mini Transcribe 3 **0,0035 USD/min**, Small Transcribe 3 0,004 USD/min, Mini Transcribe Realtime 3 0,008 USD/min.
- **Statut Public Preview** des modèles Voxtral 3 : mises à jour silencieuses, **pas d’opt-out d’entraînement, pas de ZDR** `[M19][M14]`. Divergence de contexte documentée : fiche modèle « 32 K » vs page des limites « 65 536 tokens partagés » `[M29][M16]`.

### 5.3 TTS

- **Voxtral TTS 3** (`voxtral-mini-tts-3-0`) documenté, statut **Public Preview**, 35+ langues, 50+ dialectes `[M12][M10]`.
- **4 voix françaises preset** : Marie, Manon, Lea, Camille `[M32]`. Voice cloning zero-shot, voix enregistrées avec rétention par défaut 30 jours `[M16]`.
- Formats : `mp3` par défaut, `opus`, `wav`, `flac`, `pcm`, mono 24 kHz `[M16][M35]`.
- Tarif : **13 USD / million de caractères** `[M11]`.
- **Non documenté / non vérifié :** interrupteur global TTS côté fournisseur. Côté contrat applicatif, ne pas appeler l’endpoint suffit (`D2`).

### 5.4 Confidentialité

- Politique de confidentialité effective le 2026-09-03 `[M23]`.
- Input/Output utilisés pour entraîner **sous réserve d’opt-out** ; opt-out distinct du ZDR `[M14][M23]`.
- Rétention API : durée nécessaire + 30 jours glissants pour abus, sauf ZDR `[M14]`.
- ZDR disponible sur demande avec approbation, **uniquement pour les appels stateless**, et **exclut Labs et Public Preview** `[M14][M19]`. Donc les modèles audio Voxtral 3 ne sont pas couverts par ZDR.
- Endpoints `api.mistral.ai` (global), `api.eu.mistral.ai`, `api.us.mistral.ai`, avec surcoût +10 % ; **control plane non régional** `[M15]`.
- Self-hosting possible pour les modèles open-weight sous licence Apache 2.0 ou licence Mistral `[M15][M37]`.

## 6. Anthropic — Claude Haiku 5.5

**Statut :** candidat ajouté par décision du Team Lead. Aucune sélection en production, aucun appel API réel.

### 6.1 Identité et périmètre

- Identifiant API officiel : `claude-haiku-5-5`. Équivalents sur Amazon Bedrock, Google Cloud et Microsoft Foundry `[H1][H10]`.
- Statut `Active (latest)`, sortie le 7 octobre 2026, retrait annoncé pas avant le 7 octobre 2027. Structured outputs, prompt caching, tool use et refusals sont marqués `stable` `[H1][H3][H8]`.
- Contexte **1 000 000 tokens**, sortie max 128 K en Messages API synchrone et 300 K sur Batch avec l’en-tête beta `output-300k-2026-03-24` `[H1][H10]`.
- Modalités documentées : **texte et images en entrée, texte en sortie**, avec PDF, outils et blocs de pensée. **Aucune modalité audio documentée pour ce modèle** `[H1][H9]`.
- Usages candidats officiellement cités : classification, routage, extraction, tâches de sous-agent, résumés, requêtes sur base de données `[H1][H4]`.
- Le tokenizer consomme environ **30 % de tokens de plus** que Haiku 4.5 pour un même texte ; les estimations faites avec d’autres modèles ne sont donc pas transposables `[H1][H4]`.

### 6.2 Structured Outputs et limites JSON Schema

Mécanisme officiel `[H3]` : `output_config.format` avec `{"type":"json_schema","schema":{...}}` (décodage contraint) et/ou strict tool use (`strict: true`). SDK : `client.messages.parse()` avec Pydantic, `zodOutputFormat()` en TypeScript, ou schéma JSON brut. L’ancien paramètre `output_format` est déprécié.

- Champs à lister dans `required` ; `additionalProperties` **doit être `false`** pour les objets. Un objet sans `properties` ne peut renvoyer que `{}`.
- Supportés : types de base, `enum`/`const`, `anyOf`/`allOf` (avec réserves), `$ref`/`$defs`, `default`, formats chaîne, `minItems` limité à 0 ou 1.
- **Non supportés (400) :** schémas récursifs, `oneOf`, `not`, `anyOf` mélangé à `type`/`properties`, types complexes dans enum, `$ref` externe, `minimum`/`maximum`/`multipleOf`, `minLength`/`maxLength`, contraintes de tableau au-delà de `minItems` 0/1, `additionalProperties` différent de `false`.
- Regex : motifs simples supportés ; références arrière, lookahead/lookbehind et `\b` non supportés.
- Limites de compilation : 20 outils stricts, 24 paramètres optionnels, 16 paramètres union, timeout de **180 s**, avec des limites internes non chiffrées.
- Effets de bord : un system prompt supplémentaire est injecté et **facturé** ; changer `output_config.format` invalide le cache du fil. Les helpers SDK transforment souvent le schéma avant envoi. Les valeurs `enum`/`const` ne sont pas garanties en casse identique. Les citations sont incompatibles avec `output_config.format`.
- Aucune PHI ne doit figurer dans la définition du schéma (grammaires mises en cache séparément) `[H3][H6]`.

### 6.3 Refus et ambiguïté

`claude-haiku-5-5` dispose de classificateurs de sécurité. Le refus est une **réponse HTTP 200** avec `stop_reason: "refusal"`, `content: []` et `stop_details` (catégorie, explication, modèle recommandé) `[H8][H9]`.

- Catégories documentées : `cyber`, `bio`, `frontier_llm`, `reasoning_extraction`, `general_harms`.
- Facturation avant sortie selon catégorie (oui pour `bio`, `frontier_llm`, `reasoning_extraction`) ; le refus **compte contre les rate limits** `[H8]`.
- **Aucun fallback côté serveur ni fallback credit pour Haiku 5.5** : le recours est un middleware client ou un retry manuel, avec réécriture du cache prompt du modèle de repli `[H8]`.
- Recommandation officielle : jeter toute sortie partielle sur refus ; pour `reasoning_extraction`, reformuler plutôt que demander une pensée étape par étape.

### 6.4 Latence

Catégorie officielle comparative « Fastest », avec dépendance explicite à la longueur du prompt, de la sortie et à l’effort de pensée `[H1][H10]`. Anthropic publie un témoignage client (Asana) faisant état d’une réduction de latence supérieure à 30 % `[H4]`. **Il s’agit d’un témoignage client, ni d’une mesure Anthropic ni d’une mesure BizSense AI.** Aucun TTFT, token/s, p50 ou p95 chiffré n’est publié : **non documenté / non vérifié** (`D11`).

### 6.5 Tarification

Source `[H2][H1]`, USD par million de tokens, au 2026-11-30. Les quatre valeurs fournies par le Team Lead **correspondent exactement** à la source officielle, sans écart.

| Catégorie | Prompt ≤ 100 000 tokens | Prompt > 100 000 tokens |
|---|---:|---:|
| Entrée | 0,10 | 0,50 |
| Sortie | 0,50 | 2,50 |
| Cache write 5 min | 0,125 | 0,625 |
| Cache write 1 h | 0,20 | 1,00 |
| Cache read | 0,01 | 0,05 |
| Batch entrée / sortie | 0,05 / 0,25 | 0,25 / 1,25 |

Conditions `[H2][H7]` : le seuil de 100 K porte sur la **longueur du prompt**, cache reads et writes inclus ; chaque requête est tarifée séparément ; aucun tarif dégressif sur le contexte 1 M. Cache : minimum 512 tokens, 4 breakpoints, TTL 5 min ou 1 h. Résidence `inference_geo: "us"` : multiplicateur **×1,1** sur toutes les catégories. Tool use injecte un system prompt automatique de 286 ou 406 tokens selon le mode. Batch = −50 %. Web search à 10 USD / 1 000 recherches ; citations incompatibles avec `output_config.format`. Fast mode non listé pour ce modèle.

### 6.6 Quotas et erreurs

Limites **par organisation**, avec paliers Start 4 000 RPM / 2 M ITPM / 400 K OTPM, Build 10 000 / 5 M / 1 M, Scale 13 000 / 10 M / 2 M, et plafonds de dépense mensuels de 500 / 1 000 / 200 000 USD `[H5]`. `cache_read_input_tokens` ne comptent pas dans l’ITPM. En-têtes `anthropic-ratelimit-*`, `retry-after`. Erreur `429 rate_limit_error`, ramp limits, et plafond de dépense atteint en 429 **sans `retry-after`** (retries inutiles jusqu’au 1er du mois UTC). Limites partagées entre `inference_geo: "us"` et `"global"`.

### 6.7 Confidentialité

- Rétention standard API commerciale : entrées et sorties supprimées sous **30 jours**, sauf accord ZDR, application de l’Usage Policy ou obligation légale `[H12]`. Contenus signalés conservés jusqu’à 2 ans, scores trust & safety jusqu’à 7 ans.
- **Aucune utilisation des entrées/sorties commerciales pour entraîner par défaut** ; opt-in ou feedback explicite seulement, avec conservation du feedback jusqu’à 5 ans `[H13][H6]`.
- ZDR sur demande, **par organisation**, pour Messages API et Token Counting. Structured outputs est « Yes (qualified) » : prompts et sorties non stockés, mais **schéma JSON mis en cache jusqu’à 24 heures**. Batch API non éligible (rétention 29 jours) `[H6][H12]`.
- BAA HIPAA disponible sur organisation dédiée, non sur Bedrock ni Google managed. Routage global par défaut, `inference_geo: "us"` en ×1,1.
- Page de statut publique `status.claude.com`, avec incidents documentés les 23, 24 et 25 novembre 2026 sur Haiku 5.5, tous résolus `[H11]`. **Aucun SLA chiffré ni pourcentage d’uptime récupéré : non documenté / non vérifié.**

### 6.8 Ce qui n’est pas documenté

Aucune capacité STT ou TTS pour ce modèle, aucun benchmark français, aucune mesure de latence chiffrée, aucun SLA public chiffré, aucune certification détaillée consultée, aucune limite numérique de profondeur ou de nombre de propriétés dans le schéma au-delà des limites de compilation citées. Conformément à `D1`, `D8`, `D11` et `D12`, ces zones ne doivent pas être présentées comme validées.

## 7. Faits vérifiés contre performances non mesurées

| Domaine | Documenté officiellement | Non mesuré ici |
|---|---|---|
| Français LLM | Mentions génériques (« multilingual », « strong expected performance ») | Compréhension de demandes commerciales, qualité d’explication financière |
| Français STT | Codes `fr`, `fr-FR`, listes de langues, indices lexicaux | Précision sur montants, accents, bruit, vocabulaire marchand |
| Français TTS | Listes de langues, voix françaises preset | Qualité perçue, intelligibilité naturelle |
| Latence | Catégories qualitatives et définitions TTFT/p50/p95 | Valeurs chiffrées, comparaison entre fournisseurs |
| Fiabilité | Statut agrégé, sondes, engagements contractuels | Uptime réel par modèle, SLA Developer API |
| Coût | Tarifs officiels datés | Coût réel facturé, conversion RODI/XOF vers devise, FX |
| Haiku 5.5 | Catégorie de latence « Fastest », seuil tarifaire 100 K, limites de schéma | TTFT, p50/p95, français, précision, taux de refus, audio |

Conformément à `D1`, `D8`, `D11` et `D12`, aucune de ces zones non mesurées ne doit être présentée comme validée. Les tests locaux porteront sur les contrats, la validation et les comportements d’erreur, sans simuler une intégration réelle.

## 8. Références officielles

### RodiumAI (accès 2026-11-30)
`[R1]` https://rodiumai.io · `[R3]` https://rodiumai.io/docs/quickstart · `[R4]` https://rodiumai.io/docs/api/overview · `[R5]` https://rodiumai.io/docs/models · `[R6]` https://rodiumai.io/docs/guides/chat-completions · `[R7]` https://rodiumai.io/docs/api/chat-completions · `[R8]` https://rodiumai.io/docs/guides/smart · `[R9]` https://rodiumai.io/docs/guides/audio-transcription · `[R10]` https://rodiumai.io/docs/api/transcriptions · `[R11]` https://rodiumai.io/docs/guides/audio-speech · `[R12]` https://rodiumai.io/docs/api/speech · `[R13]` https://rodiumai.io/docs/guides/pricing · `[R14]` https://rodiumai.io/pricing · `[R15]` https://rodiumai.io/docs/guides/rate-limits · `[R16]` https://rodiumai.io/docs/guides/errors · `[R17]` https://rodiumai.io/docs/api/errors · `[R18]` https://rodiumai.io/docs/guides/authentication · `[R19]` https://rodiumai.io/docs/api/models · `[R21]` https://rodiumai.io/docs/faq · `[R22]` https://rodiumai.io/privacy · `[R23]` https://rodiumai.io/terms · `[R24]` https://rodiumai.io/trust · `[R27]` https://api.rodiumai.io/v1/models (appel public sans clé) · `[R29]` https://rodiumai.io/models/google/gemini-3.8-flash · `[R30]` https://rodiumai.io/models/openai/gpt-4o-transcribe · `[R31]` https://rodiumai.io/models/openai/gpt-transcribe · `[R32]` https://rodiumai.io/models/xai/tts · `[R36]` https://status.rodiumai.io/ (inaccessible) · `[R37]` https://www.rodiumai.io/help/status (404)

### OpenAI (accès 2026-11-30)
`[O1]` https://platform.openai.com/docs/models · `[O3]` https://platform.openai.com/docs/pricing · `[O4]` https://platform.openai.com/docs/guides/structured-outputs · `[O5]` https://platform.openai.com/docs/models/gpt-6.2-astra · `[O6]` https://platform.openai.com/docs/guides/speech-to-text · `[O7]` https://platform.openai.com/docs/models/gpt-transcribe · `[O8]` https://platform.openai.com/docs/guides/text-to-speech · `[O9]` https://platform.openai.com/docs/guides/rate-limits · `[O10]` https://status.openai.com · `[O11]` https://platform.openai.com/docs/guides/production-best-practices · `[O12]` https://platform.openai.com/docs/guides/latency-optimization · `[O14]` https://platform.openai.com/docs/guides/your-data · `[O15]` https://platform.openai.com/docs/guides/data-residency · `[O16]` https://openai.com/security-and-privacy/

### Google Gemini (accès 2026-11-30)
`[G1]` https://ai.google.dev/gemini-api/docs/models · `[G2]` https://ai.google.dev/gemini-api/docs/pricing · `[G3]` https://ai.google.dev/gemini-api/docs/structured-output · `[G4]` https://ai.google.dev/gemini-api/docs/audio · `[G5]` https://ai.google.dev/gemini-api/docs/rate-limits · `[G6]` https://ai.google.dev/gemini-api/docs/models/gemini-3.5-transcribe · `[G7]` https://ai.google.dev/gemini-api/docs/transcribe · `[G8]` https://ai.google.dev/gemini-api/docs/live-api/live-transcribe · `[G9]` https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash-tts · `[G10]` https://ai.google.dev/gemini-api/docs/speech-generation · `[G11]` https://aistudio.google.com/docs/models/gemini-3.8-flash-lite-tts.md · `[G12]` https://aistudio.google.com/docs/voice-replication.md · `[G13]` https://ai.google.dev/gemini-api/docs/terms · `[G14]` https://aistudio.google.com/docs/usage-policies.md · `[G15]` https://aistudio.google.com/docs/logs-policy.md · `[G16]` https://aistudio.google.com/docs/api-errors.md · `[G17]` https://aistudio.google.com/docs/troubleshooting.md · `[G18]` https://aistudio.google.com/docs/optimization.md · `[G19]` https://aistudio.google.com/docs/safety-settings.md · `[G21]` https://aistudio.google.com/docs/available-regions.md · `[G26]` https://cloud.google.com/vertex-ai/generative-ai/docs/data-governance · `[G27]` https://cloud.google.com/vertex-ai/sla · `[G30]` https://cloud.google.com/speech-to-text · `[G31]` https://cloud.google.com/text-to-speech · `[G32]` https://aistudio.google.com/docs/models/gemini-4-carbon.md

### Mistral AI (accès 2026-11-30)
`[M1]` https://docs.mistral.ai/getting-started/models/models_overview/ · `[M2]` https://docs.mistral.ai/models/ · `[M3]` https://mistral.ai/pricing · `[M4]` https://docs.mistral.ai/inference/conversations/structured-output/ · `[M5]` https://docs.mistral.ai/inference/conversations/structured-output/custom/ · `[M6]` https://docs.mistral.ai/inference/conversations/chat-completion/ · `[M8]` https://docs.mistral.ai/inference/ · `[M10]` https://docs.mistral.ai/studio/audio/ · `[M11]` https://docs.mistral.ai/inference/pricing/ · `[M12]` https://docs.mistral.ai/models/voxtral-mini-tts-3-0/ · `[M13]` https://docs.mistral.ai/admin/workspaces/usage-limits/ · `[M14]` https://docs.mistral.ai/admin/monitor-comply/zero-data-retention/ · `[M15]` https://docs.mistral.ai/inference/regional-inference/ · `[M16]` https://docs.mistral.ai/studio/audio/specs-and-limits/languages/ · `[M17]` https://docs.mistral.ai/studio/audio/concepts/custom-vocabulary/ · `[M18]` https://docs.mistral.ai/inference/priority-tier/ · `[M19]` https://docs.mistral.ai/inference/model-lifecycle/ · `[M20]` https://docs.mistral.ai/resources/error-glossary/ · `[M21]` https://docs.mistral.ai/resources/languages/ · `[M22]` https://docs.mistral.ai/resources/known-limitations/ · `[M23]` https://legal.mistral.ai/terms/privacy-policy?language=en-US · `[M25]` https://docs.mistral.ai/admin/billing-usage/usage-limits/ · `[M27]` https://docs.mistral.ai/models/mistral-large-4-0/ · `[M29]` https://docs.mistral.ai/models/voxtral-mini-transcribe-3-0/ · `[M30]` https://docs.mistral.ai/studio/audio/speech-to-text/ · `[M32]` https://docs.mistral.ai/studio/audio/text-to-speech/voices/ · `[M34]` https://docs.mistral.ai/studio/audio/specs-and-limits/limits/ · `[M35]` https://docs.mistral.ai/studio/audio/specs-and-limits/audio-formats/ · `[M36]` https://docs.mistral.ai/inference/conversations/structured-output/json-mode/ · `[M37]` https://mistral.ai/pricing/enterprise-deployments/

### Anthropic / Claude Haiku 5.5 (accès 2026-11-30)
`[H1]` https://platform.claude.com/docs/en/models/haiku-5-5/overview · `[H2]` https://platform.claude.com/docs/en/about-claude/pricing · `[H3]` https://platform.claude.com/docs/en/build-with-claude/structured-outputs · `[H4]` https://www.anthropic.com/claude-haiku-5-5 · `[H5]` https://platform.claude.com/docs/en/api/rate-limits · `[H6]` https://platform.claude.com/docs/en/manage-claude/api-and-data-retention · `[H7]` https://platform.claude.com/docs/en/build-with-claude/prompt-caching · `[H8]` https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback · `[H9]` https://platform.claude.com/docs/en/api/messages · `[H10]` https://platform.claude.com/docs/en/models/overview · `[H11]` https://status.claude.com (redirection depuis https://status.anthropic.com) · `[H12]` https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data · `[H13]` https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training
