# M5-0.7 — Architecture cible RodiumAI

**Date :** 30 novembre 2026  
**Statut :** architecture proposée, préparatoire. Aucune implémentation, aucun appel API facturé, aucun secret.  
**Décision Team Lead intégrée :** RodiumAI est le **fournisseur d’accès IA principal** de BizSense AI.  
**Décisions préservées :** `D1` à `D12` (`docs/REVUE_ET_VALIDATION_M5.md` §15).

### Application des décisions M5-0

| Décision | Application dans l’architecture |
|---|---|
| `D1` | Français prioritaire ; anglais et Éwé/Mina non annoncés opérationnels ; corpus synthétique uniquement |
| `D2` | TTS désactivé ; texte canonique toujours disponible ; aucun coût TTS |
| `D3` | Quota atteint → blocage ; déterministe maintenu ; `402`/`403`/`429` terminaux ; aucun contournement |
| `D4` | Suivi des coûts en onze dimensions, dont fournisseur d’accès et éditeur du modèle |
| `D5` | Suppression audio après transcription ; consentement pour conservation prolongée ; transcription distincte |
| `D6` | Commerce explicitement sélectionné ; `business_id` résolu côté serveur ; isolation stricte |
| `D7` | Backend valide, utilisateur confirme, moteur financier exécute ; aucune invention de montant |
| `D8` | Éwé/Mina uniquement après corpus natif et validation terrain ; évaluations séparées |
| `D9` | Événements normalisés indépendants de Meta ; Web testable séparément |
| `D10` | Analyses structurées tracées ; elles ne remplacent pas les transactions sources |
| `D11` | Timeouts configurables ; valeurs à valider ; aucun seuil inventé ici |
| `D12` | `unknown_after_call`, idempotence, vérification d’état avant retry |

## 1. Rôle de RodiumAI comme fournisseur d’accès principal

Trois notions sont distinctes et ne doivent jamais être confondues :

| Notion | Définition | Exemple vérifié |
|---|---|---|
| Fournisseur d’accès | Service auquel l’application envoie ses requêtes | **RodiumAI**, base `https://api.rodiumai.io/v1` |
| Modèle appelé | Identifiant exact dans le catalogue RodiumAI | `google/gemini-3.8-flash`, `google/gemini-3.5-transcribe` |
| Éditeur du modèle sous-jacent | Organisme propriétaire du modèle | Google, OpenAI, Anthropic, Mistral |

RodiumAI n’est plus un adaptateur optionnel : c’est le **point d’accès principal**. Les appels LLM de l’architecture cible passent par son API. Les modèles sont identifiés par leur identifiant exact de catalogue ; aucun identifiant n’est inventé et aucun modèle n’est supposé accessible sans vérification du catalogue.

Les modèles autorisés font l’objet d’une **liste d’autorisation explicite** (§3). Le fournisseur principal n’autorise pas automatiquement tous ses modèles. Les alias intelligents `rodiumai/smart` et `rodium/*` sont interdits : ils sélectionnent un modèle pour chaque requête et peuvent contourner une règle de quota interne (`D3`).

Anthropic reste une **capacité spécialisée potentielle** (classification, routage, extraction structurée). Un accès direct à l’API Anthropic n’est pas ajouté sans décision explicite ; si `claude-haiku-5-5` est activé, l’appel passe par RodiumAI avec son identifiant exact. OpenAI, Google Gemini et Mistral ne sont pas configurés comme fournisseurs directs alternatifs sans autorisation du Team Lead.

Le cœur financier ne dépend jamais de RodiumAI pour ses calculs : le backend déterministe reste la seule source de vérité (`D7`).

## 2. Client HTTP et gestion des clés

Le client existant est `backend/app/services/providers/rodium_financial_provider.py:59-219` : une requête `POST {base}/chat/completions`, `Authorization: Bearer`, `temperature=0`, `stream=False`, `response_format={"type":"json_object"}`, plafond de sortie configurable, et lecture de `choices[0].message.content`. Il effectue **un seul appel sans retry** (`:1-7`) et n’a pas de bascule automatique de transport.

Points à reprendre dans l’architecture cible :

- une seule base d’URL configurée : `RODIUM_API_URL = https://api.rodiumai.io/v1` (`config.py:88`, `render.yaml:113-114`) ;
- une clé API strictement côté backend (`RODIUM_API_KEY`, `render.yaml:111-112` en `sync: false`) ; jamais dans le frontend, les logs, le corpus ou les réponses ;
- validation au démarrage existante (`main.py:182-210`) à étendre à la liste d’autorisation des modèles ;
- injection d’un `httpx.AsyncBaseTransport` réservée aux tests, déjà présente dans le client financier (`:74`, `:83`) ;
- aucun SDK à retry automatique : si un SDK est introduit, `max_retries=0` doit être imposé.

Le `X-Request-ID` local (`observability.py:73-90`) n’est pas l’identifiant fournisseur. L’architecture cible doit journaliser séparément l’identifiant local et l’identifiant renvoyé par RodiumAI (`X-Request-Id`).

## 3. Registre des modèles autorisés

### 3.1 Vérification du catalogue public

Catalogue public `GET https://api.rodiumai.io/v1/models`, consulté le **2026-11-30** sans clé ni appel payant : **218 entrées**, dont **184 `available`** et **34 `unavailable`**. Éditeurs : RodiumAI 6, OpenAI 59, Google 37, Anthropic 15, xAI 13, Qwen 20, BytePlus 20, MiniMax 17, Meta 7, Mistral 8, DeepSeek 6, Z.ai 6, Moonshot 4.

### 3.2 Modèles vérifiés (identifiants exacts)

| Identifiant exact | Éditeur | Type | Statut catalogue | Capacités documentées | Tarif RODI au 2026-11-30 | Limites / réserves |
|---|---|---|---|---|---|---|
| `google/gemini-3.8-flash` | Google | LLM | available | JSON mode, outils, vision, reasoning ; contexte 1 048 576 ; sortie 65 536 ; entrée texte/image/document/audio/vidéo | 578,6 entrée / 2 892,7 sortie / 57,9 cache par M tokens | RPM/TPM/RPD `null` dans le catalogue → limites par défaut à confirmer |
| `anthropic/claude-haiku-5-5` | Anthropic | LLM spécialisé | available | JSON mode, outils, vision, reasoning ; contexte 1 000 000 ; sortie 128 000 ;entrée texte/image/document | 77,2 entrée / 385,7 sortie ; cache read 7,8 ; write 5 min 96,5 ; write 1 h 154,3 par M | RPM/TPM/RPD `null` ; seuil tarifaire prompt 100 K ; aucun STT/TTS documenté |
| `google/gemini-3.5-transcribe` | Google | STT | available | entrée audio, sortie texte, JSON mode ; pas de streaming | 1 542,8 / M tokens audio entrée ; 9 256,5 / M tokens texte sortie | Aucune limite RPM/TPM/RPD déclarée ; pas de `per_minute` dans le catalogue |
| `openai/gpt-transcribe` | OpenAI | STT | available | entrée audio + texte, sortie texte, streaming, JSON mode | **3,5 RODI / minute audio** (1157,1 / 0,0 par M) | RPM 30, RPD 2 000 |
| `google/gemini-3.5-flash-lite` | Google | LLM léger | available | JSON mode, outils, vision ; contexte 1 048 576 ; multimodal | 231,5 entrée / 1 928,5 sortie / 23,2 cache par M | Candidat économique, à benchmarker avant activation |
| `mistral/voxtral-mini-3b-2507` | Mistral | audio + texte | available | JSON mode ; contexte 32 000 ; sortie 4 096 | 30,9 / 30,9 par M | RPM 60, TPM 2 M, RPD 5 000 ; **Mistral hors périmètre MVP** |
| `google/gemini-3.5-transcribe-live` | Google | STT temps réel | **unavailable** | streaming audio | 2 634,6 / 15 807,6 par M | Message catalogue : connexion temps réel non offerte par la passerelle → **ne pas sélectionner** |

### 3.3 Règles du registre

- Liste d’autorisation **par capability** : `understand_message`, `extract_sale`, `analyze_financial_snapshot`, `transcribe_audio`. **Décision confirmée en clôture M5 : cette liste reste VIDE** jusqu’à vérification des identifiants exacts, des capacités et autorisation explicite du Team Lead. Aucun modèle n’est actif du seul fait de sa présence dans le catalogue public.
- Identifiants épinglés, jamais `-latest` ni alias `rodium/*`.
- Un modèle `unavailable` ne peut pas être activé.
- Le registre n’est pas rempli automatiquement depuis le réseau en production : la vérification du catalogue est une étape de validation documentaire, puis les identifiants retenus sont déclarés dans la configuration backend.
- L’ajout d’un modèle, d’un éditeur ou d’un accès direct nécessite une décision explicite du Team Lead.

## 4. Paramètres configurables par modèle

| Paramètre | Portée | Valeur proposée (à valider, `D11`) |
|---|---|---|
| `RODIUM_API_URL` | global | `https://api.rodiumai.io/v1` (déjà en place) |
| `RODIUM_MODEL` | LLM principal | `google/gemini-3.8-flash` (candidat, à confirmer) |
| `RODIUM_SPECIALIZED_MODEL` | classification/routage | `anthropic/claude-haiku-5-5` (candidat, activation non autorisée par défaut) |
| `RODIUM_STT_MODEL` | transcription | `google/gemini-3.5-transcribe` (candidat) ou `openai/gpt-transcribe` (secondaire) |
| `RODIUM_TIMEOUT_SECONDS` | connexion / réponse | **Décision confirmée** : timeout de connexion initial 5 s, timeout de réponse initial 30 s, valeurs configurables de développement uniquement, non validées pour la production. Aucun retry automatique après résultat incertain (`D12`). Les valeurs pré-M5 (90 s analyse, 25 s rapide, 20 s vente) restent historiques et ne sont pas des validations M5 |
| `RODIUM_MAX_OUTPUT_TOKENS` | par capability | à valider ; valeurs pré-M5 : 6 000 analyse, 4 000 rapide |
| `RODIUM_JSON_MODE` | LLM | `true` (déjà en place) |
| `RODIUM_ALLOWED_MODELS` | registre | liste explicite d’identifiants exacts, à valider |
| `RODIUM_FALLBACK_MODELS` | registre | **à supprimer ou à borner** : le code actuel réessaie sur 402/429/5xx, contraire à `D3` |
| `QUOTA_*` | par commerce / capability | à définir (`M5_03` §6) |

Les valeurs numériques déjà présentes (90 s, 25 s, 20 s, 10 Mo, 300 s) sont **pré-M5** et non validées au titre de M5 (`D11`).

## 5. Contrat de requête et de réponse

### 5.1 Requête

```text
POST {RODIUM_API_URL}/chat/completions
Authorization: Bearer <clé backend>
Content-Type: application/json

{
  "model": "<identifiant exact de la liste d'autorisation>",
  "messages": [{"role": "system", ...}, {"role": "user", ...}],
  "temperature": 0,
  "stream": false,
  "response_format": {"type": "json_object"},
  "max_tokens": <valeur validée>
}
```

Le snapshot envoyé est minimisé et construit à partir d’un `business_id` résolu côté serveur (`AUDIT` §6, `ARCHI` §10). Aucun `business_id` issu du texte n’est accepté (`D6`).

### 5.2 Réponse

Le contrat de sortie réellement implémenté est `ExtractionResult.operations: list[TransactionOperationDraft]` (`backend/app/schemas/transaction.py:55-61`), avec `needs_clarification`, `clarification_question` et `errors`. Chaque opération porte `operation_index`, `transaction_type`, `amount` (entier XOF), `payment_method` (`cash`, `mobile_money`, `unknown`), `occurred_at`, `customer_name`, `confidence`, `needs_clarification`, `clarification_question`, `raw_excerpt` (`:14-35`). `IntentResult` est un contrat proposé, non implémenté (`AI_IO_ARCHITECTURE.md:137-160`), et ne doit pas être utilisé comme schéma de sortie du benchmark.

L’adaptateur doit extraire de la réponse RodiumAI : `usage`, `X-Request-Id`, `error.code`, `rodiumai_routing` et `fallback_used`. Le client actuel ne lit aucun de ces champs (`rodium_financial_provider.py:178-219`).

## 6. Validation backend des sorties structurées

Chaîne obligatoire :

```text
réponse fournisseur -> JSON strict -> Pydantic (extra="forbid")
-> validate_operations(liste) -> champs manquants -> clarification
-> aperçu -> confirmation explicite -> écriture atomique -> audit
```

`validate_operations` (`financial_rules.py:164-226`) refuse une liste vide, un montant ≤ 0, une devise ≠ XOF, `needs_clarification=True`, un moyen de paiement `unknown` sauf crédit et transfert, un crédit ou remboursement sans client, un transfert sans direction, et une incohérence type/paiement des ventes. `can_compute_net_profit` reste `False` (`:214-217`).

Le LLM ne calcule ni solde ni bénéfice, n’écrit pas en base et ne confirme pas à la place du commerçant (`D7`). Une opération ambiguë produit une clarification, jamais une écriture.

## 7. Gestion des timeouts

- Timeout configurable **par capability et par modèle** (`D11`), valeur à valider avant implémentation.
- Aucune valeur numérique n’est arrêtée dans ce document.
- Un timeout n’entraîne **aucun retry automatique** : l’état est vérifié avant toute nouvelle tentative et l’idempotence est utilisée (`D12`).
- Le timeout total d’un tour conversationnel reste à définir (`REVUE` §7 point 6).
- Si la voie temps réel est envisagée plus tard, `gemini-3.5-transcribe-live` est `unavailable` dans le catalogue : ne pas le sélectionner.

## 8. Gestion des erreurs 402, 403, 429 et 5xx

| Statut | Signification visée | Comportement cible |
|---|---|---|
| `402` | solde RODI insuffisant | **Terminal** pour la capacité ; blocage, message clair, aucun basculement |
| `403` | modèle non autorisé ou périmètre insuffisant | **Terminal** ; vérifier la liste d’autorisation, aucun basculement |
| `429` | quota ou limite atteinte | **Terminal** ; fonctionnalités déterministes maintenues (`D3`) ; pas de changement de modèle ni de fournisseur |
| `5xx` | indisponibilité fournisseur | Erreur explicite ; repli uniquement déterministe ou texte, jamais un autre fournisseur payant |
| timeout / réseau | issue incertaine | État `unknown_after_call`, vérification avant retry identifié (`D12`) |

**Divergence de code signalée, non corrigée :** `financial_analysis_provider_factory.py:49-69` intercepte toute `FinancialAnalysisUnavailable`, ce qui inclut 402 et 429 (`rodium_financial_provider.py:156-176`), et appelle le modèle de secours configuré (`RODIUM_FALLBACK_MODELS=google/gemini-3.1-pro-preview`, `render.yaml:119-120`). Le service convertit toutes ces erreurs en HTTP 503 (`financial_analysis_service.py:458-487`), sans préserver 402/403/429 vers l’API. Cette passe documentaire ne modifie pas le code ; la correction est à prévoir dans la phase d’implémentation.

## 9. Quotas par commerçant

- Réservation **atomique avant appel**, par commerce, utilisateur, capability, modèle, période et concurrence (`REVUE` §10, `M5_03` §6).
- Unités suivies séparément : tokens entrée, tokens sortie, secondes audio, cache, nombre d’appels, erreurs, latence.
- Quota atteint : bloquer le nouvel appel IA ; maintenir les fonctionnalités financières déterministes ; aucune bascule automatique (`D3`).
- Un modèle secondaire via RodiumAI reste soumis aux **mêmes** quotas, budgets, permissions et règles de confidentialité que le modèle principal.
- Le quota applicatif est indépendant du quota de clé RodiumAI : le catalogue signale un léger dépassement possible sous concurrence.
- Valeurs numériques à valider par le Team Lead (`M5_03` §6, §11).

## 10. Suivi des coûts

Dimensions obligatoires enrichies par la décision M5-0.7 :

1. commerce ;
2. utilisateur lorsque pertinent ;
3. **fournisseur d’accès : RodiumAI** ;
4. **fournisseur du modèle sous-jacent : Google, OpenAI, Anthropic, Mistral, etc.** ;
5. modèle exact ;
6. fonctionnalité ;
7. type d’appel : LLM, STT ou TTS (TTS désactivé, `D2`) ;
8. consommation : tokens, secondes audio, cache ;
9. coût estimé ou confirmé ;
10. devise : RODI, sans conversion inventée ;
11. période.

Aucun tarif n’est codé en dur (`D4`). Le coût réel est obtenu depuis les données disponibles auprès de RodiumAI : `usage` ne contient pas de montant RODI, donc dashboard ou écart de `GET /v1/wallet`. Le code actuel affiche `cost_estimate: None` (`admin_analytics_service.py:157-158`), à corriger en phase d’implémentation.

## 11. Journalisation et traçabilité

Champs à enregistrer : `business_id`, `user_id`, `provider_access` (`rodium`), `provider_model`, `model`, `capability`, `call_type`, `timestamp`, `input_units`, `output_units`, `audio_seconds`, `cache_write_units`, `cache_read_units`, `cost_estimated`, `cost_confirmed`, `cost_status`, `call_status`, `billing_uncertain`, `retry_class`, `correlation_id`, `provider_request_id`, `fallback_used`, `retry_count`, `latency_ms`, `outcome`.

Interdictions : aucun prompt, audio, transcription complète ni réponse brute dans les logs par défaut ; aucune clé, token ou secret ; erreurs provider sans corps brut. Le `X-Request-ID` local et l’identifiant fournisseur restent distingués.

## 12. Règles de confidentialité

- RodiumAI conserve les prompts et réponses **90 jours par défaut** ; la désactivation du stockage de contenu est possible dans le dashboard, **sans en déduire une absence de rétention chez l’upstream** (`M5_01_ETUDE` §2.7).
- L’audio n’est pas conservé par la passerelle, mais chaque éditeur applique sa propre politique.
- Aucune donnée financière réelle n’est envoyée à un fournisseur sans validation des règles applicables et autorisation distincte.
- Fichier audio supprimé après transcription réussie, sauf consentement explicite (`D5`) ; rétention de la transcription textuelle distincte et à préciser.
- Isolation stricte entre commerces : `business_id` résolu côté serveur, jamais déduit du texte (`D6`).
- Palier payant à privilégier : le palier gratuit Gemini utilise les contenus pour amélioration des produits.

## 13. Stratégie de transcription vocale

- Deux candidats vérifiés dans le catalogue : `google/gemini-3.5-transcribe` (disponible, entrée audio, sortie texte) et `openai/gpt-transcribe` (disponible, 3,5 RODI/min).
- `google/gemini-3.5-transcribe-live` est `unavailable` : connexion temps réel non offerte par la passerelle.
- Les appels passent par RodiumAI : `POST {RODIUM_API_URL}/audio/transcriptions`, avec identifiant STT exact.
- **Divergence de code signalée :** `deps.py:326-335` utilise `OpenAITranscriptionProvider` avec `RODIUM_FAST_MODEL = google/gemini-3.8-flash` (`config.py:99`, `render.yaml:125-126`) sur l’endpoint audio. Ce n’est pas un modèle STT dédié. Correction à prévoir en implémentation.
- `language="fr"` est un indice, pas une garantie (`D1`) ; `custom_vocabulary` Gemini et `keywords` OpenAI sont des indices, pas des sorties obligatoires.
- Contextualisation, bruit, accents et vocabulaire commercial : mesures à réaliser dans le benchmark STT, **non exécuté**.
- Aucune mesure WER/CER, aucune latence chiffrée et aucune performance réelle disponible à ce jour.

## 14. Intégration future de WhatsApp

- Événements normalisés indépendants de Meta (`D9`) : réception → normalisation → traitement → envoi.
- Le cœur conversationnel ne dépend pas du format propriétaire WhatsApp ; le Web reste testable indépendamment.
- Client Cloud existant (`whatsapp_cloud.py:171-494`) : signature HMAC, idempotence `WebhookEvent`, reprise 24 h, verrou par expéditeur, médias, interactif avec repli texte.
- **Divergences signalées :** `get_messaging_provider()` renvoie toujours le simulateur (`deps.py:54-56`) ; le provider d’analyse n’est pas transmis par le webhook ni par la route simulate (`whatsapp_webhook.py:353-357`, `simulate.py:44-54`) ; `upload_media`, `send_audio` et `send_template` ne sont pas appelés en production.
- Aucune écriture financière n’est déclenchée par un événement WhatsApp sans validation backend et confirmation utilisateur (`D7`).
- Aucune recette Meta réelle : statut **non exécuté**.

## 15. Tests et critères d’acceptation

Aucun test n’est exécuté dans cette mission. Critères à vérifier en phase d’implémentation :

1. seuls les identifiants de la liste d’autorisation sont acceptés ; les alias `rodium/*` sont refusés ;
2. aucune clé ni secret dans le frontend, les logs, les réponses ou le corpus ;
3. `402`, `403`, `429` sont terminaux : aucun appel de secours, determined financières maintenues (`D3`) ;
4. `unknown_after_call` vérifié avant toute nouvelle tentative, avec idempotence (`D12`) ;
5. quota réservé avant appel, libéré ou consommé selon l’issue ;
6. coût tracé selon les onze dimensions du §10, sans tarif codé en dur (`D4`) ;
7. sorties strictes `ExtractionResult`/`TransactionOperationDraft`, `extra="forbid"` ;
8. aucune écriture sans confirmation explicite, aucun montant inventé (`D7`) ;
9. isolation inter-commerces vérifiée par test d’accès croisé (`D6`) ;
10. suppression du fichier audio après transcription réussie (`D5`) ;
11. aucun fournisseur direct alternatif activé sans autorisation ;
12. validation humaine du corpus et autorisation distincte préalables à tout appel facturé.

## 16. Mises à jour documentaires nécessaires (mission séparée)

Aucun document existant n’est modifié dans cette mission. Les passages suivants deviennent obsolètes et devront être mis à jour dans une passe ultérieure :

| Document | Passage | Correction à prévoir |
|---|---|---|
| `M5_01_DECISIONS_TECHNIQUES.md` | :21, :29, :123, :137, :144 | RodiumAI n’est plus « optionnel » ni « pas recommandé comme chemin unique » |
| `M5_02_ARBITRAGE_FOURNISSEURS_IA.md` | :17, :44, :116, :171, :177, :227, :249, :255 | RodiumAI devient fournisseur principal ; retirer la décision « confirmer le statut optionnel » en attente |
| `M5_03_POLITIQUE_COUTS_QUOTAS.md` | :15, :39, :40, :67, :249, :378 | Rôle principal ; ajouter les dimensions « fournisseur d’accès » et « éditeur du modèle » |
| `M5_04_PROTOCOLE_BENCHMARK_IA.md` | :16, :29, :35, :362, :399 | RodiumAI n’est plus un simple canal distinct ; les modèles sont appelés via son catalogue |
| `AI_IO_ARCHITECTURE.md` | :314-316, :273, :275 | Remplacer la recommandation provisoire par la décision validée |
| `REVUE_ET_VALIDATION_M5.md` | :380, :386, :705, :728-730 | RodiumAI confirmé ; modèles à figer selon le registre |
| `PLAN_MISSION_M5.md` | :40, :513 | Modèles exacts désormais issus du catalogue vérifié |
| `AUDIT_TECHNIQUE_M5.md` | :420 | Idem |
| `PLAN_FINALISATION_BIZSENSE_AI.md` | :17, :45, :222-235, :307, :370-371 | RodiumAI n’est plus « bloqué » par l’absence de décision de fournisseur ; la décision est prise, les accès restent à valider |
| `M5_05_AUDIT_CORPUS_BENCHMARK.md` | :322 | Trace d’audit initial : laisser inchangé, mais signaler la nouvelle décision dans une note de contexte si nécessaire |

Les fournisseurs directs Gemini, OpenAI, Anthropic et Mistral ne doivent pas être présentés comme des alternatives activables ; toute activation nécessite une décision explicite du Team Lead.

*Fin du document. Aucun code, aucune configuration, aucune dépendance, aucune migration, aucun secret, aucun appel API facturé, aucun benchmark, aucun mock, aucun commit, push, merge ou déploiement. Aucun document existant n’a été modifié.*
