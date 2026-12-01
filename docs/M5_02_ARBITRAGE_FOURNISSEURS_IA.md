# M5-0.2 — Arbitrage technique des fournisseurs IA

**Date :** 30 novembre 2026  
**Statut :** analyse et documentation uniquement. Aucune sélection définitive de fournisseur.  
**Décisions applicables :** `D1` à `D12` de M5-0, telles que tracées dans `docs/REVUE_ET_VALIDATION_M5.md` §15.  
**Nature des conclusions :** recommandations techniques soumises au Team Lead. Aucune recommandation n’est une décision validée.

> **Mise à jour M5-0.8.** Le Team Lead a validé RodiumAI comme fournisseur d'accès IA principal (M5-0.7). Les combinaisons avec fournisseurs directs décrites ci-dessous sont des **scénarios historiques de comparaison**, non des alternatives activables. Anthropic conserve son rôle spécialisé confirmé. Distinction : fournisseur d'accès = RodiumAI ; éditeur du modèle = Google/OpenAI/Anthropic/Mistral ; identifiant exact = catalogue RodiumAI ; fonctionnalité = capability.

## 1. Résumé exécutif

Cinq candidats ont été examinés à partir des documents M5-0 et M5-0.1, sans nouvel appel API, sans benchmark et sans modification du dépôt.

1. **Aucun arbitrage définitif n’est possible à ce stade.** Aucun fournisseur n’a de mesure de compréhension financière en français, de latence chiffrée, de précision sur montants ou de coût réel facturé. Les scores disponibles sont des **évaluations documentaires**, pas des performances mesurées.
2. **Trois rôles distincts doivent être distingués** : le fournisseur natif, le modèle exact et le canal d’accès. RodiumAI est un **agrégateur**, pas un modèle concurrent de Claude, Gemini ou GPT. Claude Haiku 5.5 est un **candidat LLM**, sans capacité STT ni TTS documentée.
3. **Recommandation provisoire conservée** : LLM principal Gemini `gemini-3.8-flash`, second OpenAI `gpt-4o-mini`, STT principal Gemini `gemini-3.5-transcribe`, second OpenAI `gpt-transcribe`, TTS désactivé (`D2`). Cette recommandation reprend celle de M5-0.1 et reste à valider.
4. **Anthropic `claude-haiku-5-5`** est proposé comme adaptateur **candidat** pour classification, routage et extraction structurée, sans déplacer le choix principal avant benchmark sur corpus français. Son coût de base est le plus bas mais son adoption imposerait une configuration hybride avec un fournisseur STT distinct.
5. **Mistral n’est pas retenu pour le MVP** : audio en Public Preview sans ZDR ni opt-out d’entraînement, contradiction de prix officielle et Statut non accessible.
6. **RodiumAI ne doit être utilisé qu’avec sept garde-fous obligatoires**, dont l’interdiction des alias `rodium/*` et un quota applicatif atomique indépendant du quota de clé.
7. Le code actuel ne contient **ni gateway, ni registre de capacités, ni suivi de coût/quota** ; les services existants sont pré-M5 et ne doivent pas être présentés comme une implémentation M5 (`AUDIT` §1 : « aucun fournisseur réel ne doit être considéré comme opérationnel uniquement parce que le code existe »).

## 2. Périmètre et méthode

### 2.1 Documents lus

Sept documents lus intégralement : `AUDIT_TECHNIQUE_M5.md`, `AI_IO_ARCHITECTURE.md`, `PLAN_MISSION_M5.md`, `REVUE_ET_VALIDATION_M5.md`, `M5_01_ETUDE_FOURNISSEURS_IA.md`, `M5_01_COMPARATIF_COUTS_IA.md`, `M5_01_DECISIONS_TECHNIQUES.md`. Les configurations et interfaces fournisseurs du dépôt ont été inspectées en lecture seule (`config.py`, `deps.py`, `financial_analysis_provider*.py`, `providers/rodium_financial_provider.py`, `ai/sale_extraction.py`, `ai/message_rewriter.py`, `transcription/`, `messaging/`, `integrations/whatsapp_cloud.py`, `render.yaml`, `backend/.env.example`, `docs/ENVIRONMENT_VARIABLES.md`). Aucun de ces fichiers n’a été modifié.

### 2.2 Règles de preuve

- Faits documentés : tarifs officiels au **2026-11-30**, capacités et limites publiées, extraits des documents M5-0 et M5-0.1.
- Hypothèses : volumes et tokens non validés du `COMPARATIF_COUTS_IA.md` §1.3, explicitement marqués comme tels.
- Aucun chiffre de performance n’est inventé. Les performances annoncées par les fournisseurs (catégorie « Fastest », témoignage client Asana, « strong expected performance ») sont distinguées des mesures BizSense AI, qui n’existent pas à ce jour.
- État des validations externes : **non exécuté** (recette Meta, appels facturés, STT/TTS réels, coûts et latence réels, validation native des langues).
- Les montants RODI (1 RODI = 1 XOF au rechargement) ne sont ni convertis ni additionnés aux montants USD : aucun taux de change officiel n’est documenté.

### 2.3 Distinction systématique des rôles

| Fournisseur | Modèle exact | API utilisée | Canal | Capacités documentées |
|---|---|---|---|---|
| Google Gemini | `gemini-3.8-flash`, `gemini-3.5-flash-lite` | Gemini Developer API (Interactions API pour structured output, `v1beta` pour TTS) | Direct | LLM ; STT `gemini-3.5-transcribe` ; TTS `gemini-3.8-flash-tts` |
| OpenAI | `gpt-4o-mini`, `gpt-6-luna`, `gpt-transcribe` | Chat Completions / Responses, `/v1/audio/transcriptions`, `/v1/audio/speech` | Direct | LLM ; STT ; TTS |
| Anthropic | `claude-haiku-5-5` | Messages API (`output_config.format`) | Direct | LLM uniquement ; **aucun STT/TTS documenté pour ce modèle** |
| Mistral | `mistral-small-4`, `mistral-large-4-0`, `voxtral-mini-transcribe-3-0`, `voxtral-mini-tts-3-0` | `/v1/audio/transcriptions`, `/v1/audio/speech`, chat | Direct (`api.*.mistral.ai`) | LLM ; STT ; TTS (Public Preview) |
| RodiumAI | `<provider>/<model>` (ex. `google/gemini-3.8-flash`) ; 6 alias `rodium/*` | `/v1/chat/completions`, `/v1/messages`, `/v1/responses`, `/v1/audio/*` | **Agrégateur** vers plus de dix fournisseurs et infrastructures (Azure AI Foundry, Amazon Bedrock) | LLM/STT/TTS par modèle tiers ; aucun modèle propre |

RodiumAI est évalué comme **canal d’accès et couche de facturation**, jamais comme un modèle de langage concurrent. L’étude M5-0.1 §2.1 le confirme officiellement : « plateforme d’infrastructure et de facturation, pas un nom de modèle ».

Tarifs RodiumAI repris sans altération de M5-0.1 (instantané du 2026-11-30, en RODI par million de tokens, entrée / sortie / cache) : `google/gemini-3.8-flash` **578,6 / 2 892,7 / 57,9** ; `openai/gpt-4o` **1 928,5 / 7 713,8 / 964,3** ; `anthropic/claude-sonnet-4-6` **2 314,2 / 11 570,7 / 231,5**. Audio : `openai/gpt-transcribe` **3,5 RODI/minute**, `openai/gpt-4o-transcribe-diarize` **4,7 RODI/minute**. Aucun taux de conversion RODI/XOF vers USD n’est documenté.

## 3. Analyse comparative LLM

### 3.1 Critères et faits documentés

| Critère | Gemini 3.8 Flash | OpenAI `gpt-4o-mini` | Anthropic Haiku 5.5 | Mistral Small 4 |
|---|---|---|---|---|
| Compréhension du français | Multilinguisme générique ; aucun benchmark français publié | Multilinguisme générique ; aucun benchmark LLM français publié | Multilinguisme générique ; aucun benchmark français publié | « strong expected performance », « 160+ langues » ; aucun score par langue |
| Extraction structurée | `response_format` JSON Schema via Interactions API ; tous champs requis ; combinaison avec outils en preview | Structured Outputs stricts : racine objet, champs requis, `additionalProperties: false`, ≤ 5 000 propriétés, 10 niveaux | `output_config.format` avec décodage contraint, `required`, `additionalProperties: false`, limites de compilation (20 outils, 24 optionnels, 16 union, 180 s) | Custom structured outputs Pydantic/Zod/JSON Schema, `strict: true` ; le JSON mode seul ne garantit pas le schéma |
| Ambiguïté / champs manquants | Schéma avec champs requis ; recommandation de ne pas imposer l’ordre des champs | Recommandation officielle : demander le fait manquant plutôt que deviner ; `status: "incomplete"` | Sortie partielle à jeter ; `stop_reason: "max_tokens"` → augmenter `max_tokens` ; casse des `enum` non garantie | `safe_prompt` comme première niveau de modération ; score d’ambiguïté non documenté |
| Refus | Blocage HTTP 400, codes `safety`, `jailbreak`, `language`, `content_blocked` ; aucun seuil paramétrable documenté | Pièce `refusal` détectable ; refus compté dans la réponse | HTTP 200 avec `stop_reason: "refusal"` et `stop_details` ; **aucun fallback serveur ni fallback credit** pour ce modèle | Champ `refusal` et politique formalisée : non documenté |
| Coût (USD / M tokens, ≤ 100 K) | 0,75 / 3,75 → 1,50 / 7,50 dès 2027-01-01 | 0,15 / 0,60 | 0,10 / 0,50 ; > 100 K : 0,50 / 2,50 | 0,15 / 0,60 (doc technique ; FAQ 0,50 / 1,50) |
| Confidentialité | Palier gratuit : contenu utilisé pour amélioration ; palier payant : non ; abuse 55 j ; EEA/CH/UK payant obligatoire | Pas d’entraînement depuis 2023-03-01 sauf opt-in ; abuse 30 j ; ZDR sur approbation ; résidence +10 % | Pas d’utilisation commerciale pour entraînement par défaut ; 30 j ; ZDR sur demande ; schéma JSON en cache jusqu’à 24 h | Entraînement sous réserve d’opt-out ; 30 j glissants ; ZDR stateless uniquement, Public Preview exclu |
| Latence documentée | Catégories qualitatives ; aucun chiffre | Catégories qualitatives ; aucun chiffre | Catégorie « Fastest » ; témoignage client ; aucun TTFT/p50/p95 | Catégories qualitatives et icônes de vitesse ; aucun chiffre |
| Quotas / disponibilité | RPM/TPM/RPD par projet ; pas de SLA Developer API | Par organisation et projet ; statut agrégé ; pas de SLA contractuel public | Par organisation ; `429` sans `retry-after` au plafond de dépense ; page de statut publique ; pas de SLA chiffré | Par Workspace ; statut 403 ; pas de SLA public hors Enterprise |
| Intégration | SDK Pydantic/Zod ; `v1beta` pour TTS | SDK nombreux ; Structured Outputs documentés | SDK `messages.parse()` / `zodOutputFormat()` ; schémas à transformer | SDK Pydantic/Zod ; limitations JSON Schema non exhaustives |
| Observabilité | Journaux développeurs 7/14/28/55 j | En-têtes `Retry-After`, `x-ratelimit-*` | `anthropic-ratelimit-*`, `request_id`, `usage.iterations` | `Retry-After`, `x-ratelimit-*`, codes à 4 chiffres |

### 3.2 Cas d’usage : formulation commerciale multimodale

Phrase à traiter :

> « J'ai vendu pour 45 000 francs aujourd'hui, dépensé 12 500 francs et donné 5 000 francs à crédit à un client. »

Ce que le LLM peut **proposer** sous forme structurée, conformément au contrat réel multi-opérations `ExtractionResult` / `TransactionOperationDraft` (`backend/app/schemas/transaction.py`) : `ExtractionResult.operations` est une liste, ce qui permet de représenter les trois intentions sans omission structurelle. `IntentResult`, décrit dans `AI_IO_ARCHITECTURE.md` §3, reste une proposition documentaire non implémentée et n’est pas utilisé ici.

| Opération candidate | Montant | Ce qui est connu | Ce qui manque impérativement |
|---|---:|---|---|
| Vente | 45 000 XOF | Montant, devise implicite « francs », date relative « aujourd’hui » | Moyen de paiement (espèces / Mobile Money), compte cible, résolution de « aujourd’hui » par le serveur |
| Dépense | 12 500 XOF | Montant | Catégorie, compte de paiement, précision de la nature de la dépense |
| Vente à crédit / créance | 5 000 XOF | Montant, intention de crédit | Identité du client, échéance, confirmation que le solde en espèces ne doit pas bouger |

Règles applicables (`D7`, `D6`, `AUDIT` §6 et `ARCHI` §6) :

- Le modèle doit renseigner `missing_fields` et `ambiguity_codes`, jamais inventer client, catégorie, moyen de paiement ou compte par défaut.
- Le `business_id` est résolu côté backend, jamais déduit du texte.
- La vente à crédit crée une **créance** et n’augmente pas la trésorerie ; le rapprochement compare solde attendu et solde compté.
- Le backend calcule les totaux ; le LLM ne calcule pas le total final et ne promet pas de bénéfice net.
- Le résultat reste une proposition jusqu’à validation backend puis confirmation explicite de l’utilisateur.

**Conclusion pour l’arbitrage :** aucun des quatre modèles n’a de mesure publiée sur ce type de phrase en français. La robustesse attendue vient donc principalement du **contrat strict et du backend déterministe**, pas d’une supposition de qualité du modèle. C’est précisément ce que le plan de benchmark du §10 devra mesurer.

## 4. Analyse comparative STT

| Critère | Gemini Transcribe | OpenAI `gpt-transcribe` | Mistral Voxtral | RodiumAI (voie d’accès) |
|---|---|---|---|---|
| Français documenté | `fr-FR` explicite, détection auto, code-switching | `fr` explicite avec exemple de transcription | 53 langues dont `fr` | `language=fr` documenté comme **indice** pour les modèles tiers |
| Montants / nombres | Mode `smart` : « twenty six million dollars » → `$26M`, dates et devises normalisées | Aucune performance chiffrée ; `prompt` et `keywords` comme indices souples | Contexte `context_bias` ; aucune métrique chiffrée | Indice souple (`prompt`) ; dépend du modèle upstream |
| Vocabulaire commercial | `custom_vocabulary` jusqu’à 1 000 termes (meilleurs résultats ≤ 100), incompatible diarisation/timestamps | `keywords` un par ligne, sans `<`/`>` ni retour ligne ; avertissement officiel sur les termes non prononcés | Keyphrases + texte libre, « favorise sans imposer », fenêtre partagée avec l’audio | `prompt` transmis tel quel au modèle tiers |
| Bruit / accents | Affirmation qualitative ; aucun WER | Non documenté | « heavy background noise reduces accuracy » ; aucune métrique | Dépend de l’upstream |
| Contextualisation | `custom_vocabulary`, `language_codes`, `mode: smart/verbatim` | `prompt`, `keywords`, `languages` | `context_bias`, keyphrases | `prompt`, `language`, `response_format` |
| Limites | 1 h unary ; 30 min avec diarisation/timestamps ; troncature silencieuse ; Live 10 min | 25 MB max | 60 min, 500 Mo, WAV/MP3/FLAC/OGG/WEBM | **10 MiB requête entière** (guide) vs 25 MB (fiches modèles) → retenir 10 MiB |
| Coût | ~0,005 USD/min blendé | 0,0045 USD/min | 0,0035 USD/min | 3,5 RODI/min (`gpt-transcribe`) ; 4,7 RODI/min (diarize) |
| Confidentialité | Payant : pas d’amélioration ; gratuit : contenu utilisé | ZDR éligible, abuse monitoring nul pour `/audio/transcriptions` | Public Preview : pas d’opt-out d’entraînement, pas de ZDR | Audio non conservé par la passerelle ; **upstream applique sa propre rétention** |
| Statut | Modèle dédié dans l’API Gemini | Dépréciations `whisper-1`, `gpt-4o-transcribe` au 2027-02-26 | Voxtral 3 en Public Preview | Catalogue dynamique, 34/218 modèles `unavailable` le 30/11/2026 |

**Claude Haiku 5.5 n’est pas évalué en STT** : aucune modalité audio n’est documentée pour ce modèle. Lui attribuer une capacité de transcription contreviendrait à la règle « ne pas inventer les informations absentes des documents ».

## 5. Scénarios d’architecture hybride

Les coûts ci-dessous reprennent exactement les scénarios M5-0.1 pour Gemini, RodiumAI et Anthropic+Gemini. Les scénarios OpenAI et Mistral sont **des calculs dérivés** des tarifs officiels du 2026-11-30 et des hypothèses non validées du `COMPARATIF_COUTS_IA.md` §1.3 ; ils ne figurent pas dans M5-0.1 et ne constituent pas des prévisions.

| Combinaison | Petit volume (2 000 ops) | Volume intermédiaire (50 000 ops) | Volume élevé (800 000 ops) | Avantages | Risques principaux |
|---|---:|---:|---:|---|---|
| Gemini LLM + Gemini STT (direct) | 5,11 USD | 139,60 USD | 2 456,00 USD | Un seul fournisseur, un seul contrat, `fr-FR` et vocabulaire local documentés, texte canonique, TTS désactivé | Aucun SLA Developer API ; doublement tarifaire 2027-01 ; structured output + outils en preview ; exiger le palier payant |
| Anthropic LLM + Gemini STT | 1,55 USD | 50,20 USD | 1 020,80 USD | Tarif LLM le plus bas, décodage contraint le plus strict, refus explicite | Deux fournisseurs, deux quotas, deux contrats à tracer (`D4`) ; aucun audio chez Anthropic ; tokenizer ~30 % plus gourmand ; prompt injecté non chiffré ; fallback SDK à désactiver (`D3`) |
| OpenAI LLM + OpenAI STT (dérivé) | 1,64 USD | 51,20 USD | 1 015,20 USD | Structured Outputs stricts, confidentialité et certifications les plus solides, STT avec `keywords` | Pas de benchmark LLM français ; dépréciations audio 2027-01 et 2027-02 ; coût supérieur à Gemini pour les modèles phares |
| Mistral LLM + Mistral STT (dérivé) | 1,44 USD | 43,90 USD | 855,20 USD | Coût le plus bas, français annoncé, 4 voix françaises (TTS non activé) | Audio en Public Preview, pas de ZDR ni d’opt-out d’entraînement, prix FAQ divergent, statut inaccessible → **écarté du MVP** |
| LLM direct + STT d’un autre fournisseur | Voir Anthropic+Gemini | Voir Anthropic+Gemini | Voir Anthropic+Gemini | Flexibilité, meilleur modèle par capacité | Multiplicité des contrats, des formats de refus, des quotas et des devises ; complexité de traçabilité (`D4`) |
| Accès via RodiumAI (agrégateur) | 3 870 RODI | 105 070 RODI | 1 837 477 RODI | Intégration OpenAI-compatible déjà présente, facturation XOF, catalogue de 218 modèles | 7 garde-fous obligatoires ; pas de SLA ni de statut public ; rétention prompts 90 j et upstream non contrôlé ; **aucune conversion RODI/USD** |

Le TTS reste désactivé dans toutes les combinaisons (`D2`) ; le texte canonique reste la réponse de référence. Aucune combinaison n'est retenue définitivement.

**Erratum et contrôle des calculs dérivés (M5-0.6).** La colonne « Volume intermédiaire » portait initialement 5 000 opérations, valeur issue de l'incohérence arithmétique corrigée en M5-0.1 (`100 × 500 = 50 000`). Le volume retenu est désormais 50 000 opérations/mois (12 500 vocales, 37 500 textuelles). Toutes les valeurs de cette colonne ont été recalculées à partir des mêmes tarifs officiels du 2026-11-30, sans appliquer un facteur en bloc : Gemini 139,60 USD, Anthropic 50,20 USD, OpenAI 51,20 USD, Mistral 43,90 USD, RodiumAI 105 070 RODI. Les valeurs OpenAI et Mistral, dérivées dans ce document, proviennent des formules et non des totaux M5-0.1 : OpenAI 1,632 / 51,1875 / 1 015,20 USD ; Mistral 1,432 / 43,8958 / 855,20 USD. Elles sont arrondies au centime supérieur par poste, ce qui explique les écarts d'un centime dans le tableau. Le classement relatif des combinaisons est inchangé. Aucune conversion RODI/USD ni taux de change n'est introduit.

## 6. Matrice de décision

### 6.1 Nouvelle matrice, adaptée aux besoins MVP

Poids total 100. Notes de **documentation** de 1 à 5 : `(D)` = fait documenté, `(NM)` = absence de mesure. Aucune note n’est un benchmark. RodiumAI est noté **en tant que canal**, pas en tant que modèle.

| Critère | Poids | Gemini 3.8 Flash | OpenAI gpt-4o-mini | Anthropic Haiku 5.5 | Mistral Small 4 | RodiumAI (canal) |
|---|---:|---:|---:|---:|---:|---:|
| Fiabilité de l’extraction financière | 25 | 3 (D) | 4 (D) | 4 (D) | 3 (D) | 2 (D) |
| Sécurité et confidentialité | 20 | 4 (D) | 5 (D) | 5 (D) | 2 (D) | 2 (D) |
| Coût total | 15 | 4 (D) | 3 (D) | 5 (D) | 5 (D) | 4 (D) |
| Qualité linguistique (français) | 15 | 4 (D/NM) | 3 (D/NM) | 3 (D/NM) | 4 (D/NM) | 3 (D/NM) |
| Robustesse des sorties structurées | 15 | 4 (D) | 5 (D) | 5 (D) | 4 (D) | 3 (D) |
| Disponibilité et facilité d’exploitation | 10 | 4 (D) | 4 (D) | 3 (D) | 2 (NM) | 5 (D) |
| **Score pondéré / 10** | **100** | **7,5** | **8,1** | **8,5** | **6,6** | **5,8** |

Justification courte : OpenAI et Anthropic sont favorisés par la rigueur de leurs contrats structurés et leur position de confidentialité ; Anthropic est pénalisé sur l’exploitation (aucun audio, fallback client à désactiver) ; Gemini est favorisé par le français STT et la cohérence d’un fournisseur unique, mais sa grille tarifaire est volatile ; Mistral est pénalisé par le statut Public Preview de son audio ; RodiumAI, en tant que canal, offre la meilleure intégration mais la plus faible traçabilité et confidentialité.

### 6.2 Traçabilité avec la grille M5-0.1 (scores non modifiés)

La grille M5-0.1 reste **inchangée** et conserve sa finalité d’évaluation documentaire globale :

| Critère M5-0.1 | Poids | RodiumAI | OpenAI | Gemini | Mistral | Anthropic |
|---|---:|---:|---:|---:|---:|---:|
| Qualité fonctionnelle | 20 | 4 | 5 | 4 | 4 | 5 |
| Qualité du français | 15 | 3 | 3 | 4 | 4 | 3 |
| Précision données structurées | 20 | 3 | 5 | 4 | 4 | 5 |
| Coût | 15 | 4 | 3 | 5 | 5 | 5 |
| Latence | 5 | 2 | 2 | 2 | 2 | 2 |
| Confidentialité | 10 | 3 | 5 | 4 | 2 | 5 |
| Fiabilité | 5 | 2 | 4 | 3 | 2 | 3 |
| Facilité d’intégration | 5 | 5 | 4 | 4 | 3 | 4 |
| Disponibilité services audio | 5 | 4 | 4 | 5 | 4 | 1 |
| **Score / 10** | **100** | **6,8** | **8,2** | **8,1** | **7,4** | **8,4** |

Méthode de la nouvelle matrice : critères **répondus aux besoins MVP** (fiabilité financière, confidentialité, coût, langue, schéma, exploitation), poids redistribués et notes réévaluées à partir des **mêmes faits documentés** de M5-0.1, sans nouvelles mesures. Les deux grilles ne se remplacent pas : la première mesure la qualité de documentation d’un fournisseur, la seconde mesure l’adéquation d’une combinaison aux contraintes du MVP. Leur divergence apparente (Anthropic 8,4 puis 8,5, Gemini 8,1 puis 7,5) s’explique par le poids accordé à la disponibilité audio et à la fiabilité d’exploitation.

**Règle de non-confusion :** score documentaire ≠ performance réelle ≠ résultat de benchmark. Aucun benchmark n’a été produit dans cette mission.

## 7. Recommandation technique (provisoire)

| Élément | Recommandation | Statut |
|---|---|---|
| LLM principal | Gemini `gemini-3.8-flash`, palier **payant** | Recommandation provisoire, à valider |
| LLM secondaire | OpenAI `gpt-4o-mini` | Recommandation provisoire, à valider |
| LLM candidat supplémentaire | Anthropic `claude-haiku-5-5` pour classification, routage et extraction structurée | Candidat, à benchmarker avant toute activation |
| STT principal | Gemini `gemini-3.5-transcribe` | Recommandation provisoire, à valider |
| STT secondaire | OpenAI `gpt-transcribe` | Recommandation provisoire, à valider |
| TTS | Désactivé au lancement (`D2`) ; texte canonique toujours disponible | Décision validée en M5-0 |
| RodiumAI | **Fournisseur d'accès principal validé**, avec les 7 garde-fous du §8.3 | Validé pour le rôle ; modèles à autoriser |
| Mistral | Écarté du MVP | Recommandation, à confirmer |

L'orientation spécialisée d'Anthropic (classification, routage, extraction structurée) est **validée** ; son activation éventuelle reste à décider par le Team Lead.

**Solutions écartées et raisons :**
- Mistral pour le lancement : audio Public Preview sans ZDR ni opt-out d’entraînement, prix officiel contradictoire, page de statut inaccessible.
- Claude Haiku 5.5 comme LLM **principal unique** : aucun STT/TTS documenté, aucun benchmark français, fallback SDK à neutraliser ; « score documentaire élevé » n’égale pas « aptitude opérationnelle démontrée ».
- RodiumAI comme chemin unique : absence de SLA et de statut public, rétention des prompts 90 jours, rétention upstream non contrôlée, routage interne invisible.
- Tout provider activé en production avant M5-H et sans appel réel : interdit par `PLAN_MISSION_M5.md`.

**Conditions qui feraient changer la recommandation :** benchmark français démontrant une supériorité nette d’Anthropic ou OpenAI sur l’extraction multi-opérations ; mesure de latence p95 défavorable à Gemini ; obtention d’un SLA et d’une clarification écrite de la marge chez RodiumAI ; fourniture des volumes réels modifiant significativement le coût total ; exigence de résidence ou de ZDR incompatible avec un palier retenu.

## 8. Architecture de sécurité et risques multi-fournisseurs

### 8.1 Rappels non négociables (D1 à D12)

- `D1` : français prioritaire, anglais en deuxième étape, Éwé/Mina après validation réelle.
- `D2` : TTS facultatif, texte toujours disponible, aucune voix simulée.
- `D3` : quota ou limite atteinte → blocage de l’appel IA, déterministe maintenu, aucune bascule contournant une limite.
- `D4` : coûts réels tracés par commerçant, fournisseur, fonctionnalité ; aucun tarif inventé.
- `D5` : suppression du fichier audio après transcription réussie ; conservation prolongée seulement avec consentement explicite ; rétention des transcriptions distincte.
- `D6` : commerce explicitement sélectionné ou confirmé, jamais deviné ; isolation stricte.
- `D7` : backend valide, utilisateur confirme, moteur financier déterministe exécute ; aucune invention de montant, solde ou transaction.
- `D8` : corpus natif, vocabulaire local, tests terrain et évaluations séparées avant Éwé/Mina.
- `D9` : événements normalisés indépendants de Meta ; réception / normalisation / traitement / envoi.
- `D10` : analyses structurées avec période, références, complétude et origine ; elles ne remplacent pas la donnée financière.
- `D11` : timeouts configurables, aucun seuil chiffré inventé.
- `D12` : vérifier l’état avant nouvelle tentative ; idempotence ; distinguer incertitude IA et opération financière exécutée.

Frontière de confiance (`ARCHI` §2) : le provider ne reçoit ni accès SQL, ni token utilisateur, ni outil d’écriture, ni donnée d’un autre commerce. Le snapshot est minimisé et construit à partir d’un `business_id` résolu côté serveur.

### 8.2 Chaîne obligatoire pour toute opération

```text
message canal -> contrat interne normalisé (D9) -> Conversation Manager
-> draft structuré -> validation Pydantic et règles financières (D7)
-> champs manquants -> clarification
-> aperçu -> confirmation explicite -> écriture atomique -> audit
```

Aucun LLM n’écrit directement en base. Aucune écriture ne précède la confirmation. Le quota est réservé avant l’appel externe et libéré ou corrigé selon l’issue (`REVUE` §10).

### 8.3 Risques spécifiques aux architectures multi-fournisseurs

| Risque | Manifestation | Garde-fou |
|---|---|---|
| Quota contourné par bascule | Rodium `rodium/*`, fallback SDK Anthropic, repli automatique vers un second fournisseur | Modèles épinglés ; interdiction des alias ; `402`/`403`/`429` terminaux ; repli déterministe ou texte uniquement (`D3`) |
| Sémantiques de refus divergentes | HTTP 200 `refusal` (Anthropic), pièce `refusal` (OpenAI), HTTP 400 `safety`/`language` (Gemini) | Normalisation dans l’adaptateur vers un seul statut interne ;Sortie partielle jetée ; aucun retry aveugle (`D12`) |
| Traçabilité des coûts hétérogène | USD/tokens, RODI/tokens ou minutes, minutes audio, caractères TTS | Unités brutes enregistrées ; coût réel calculé côté backend ; aucune conversion RODI inventée (`D4`) |
| Rétention et confidentialité inégales | Gratuit Gemini avec amélioration produit, Preview Mistral, 90 j Rodium, schéma Anthropic en cache 24 h | Palier payant obligatoire ; consentement explicite ; suppression audio (`D5`) ; pas de PHI dans les schémas |
| Multiplicité des clés et régions | Une clé par fournisseur, résidence +10 %, control plane non régional | Clés backend uniquement ; aucune valeur dans les documents ; région validée avant activation |
| Budget de latence cumulé | STT puis LLM puis éventuel second appel | Timeout par opération et par fournisseur, valeurs à valider (`D11`) ; aucun seuil inventé ici |
| Idempotence inter-fournisseurs | Doublon si retry après réponse incertaine | Clé `(business_id, conversation_id, source_message_id, capability, input_hash, voice_profile)` ; état `unknown_after_call` non relancé (`D12`) |
| Disponibilité et dépréciations | Pas de SLA Developer API, arrêts 2027-01/02, catalogue Rodium dynamique | Surveiller le statut, épingler les modèles, plan de migration avant date |
| Injection de prompt multi-sources | Texte, transcription et champs libres vers plusieurs providers | Séparation system/data, schémas stricts, champs inconnus rejetés, aucun outil d’écriture |
| Dérive contractuelle | Chaque fournisseur expose un format de schéma différent | Contrats internes versionnés indépendants ; adaptateur par capacité ; aucun champ propriétaire dans le contrat commun |

### 8.4 Garde-fous RodiumAI obligatoires (repris sans altération de M5-0.1)

1. Épingler `RODIUM_MODEL` et `RODIUM_FALLBACK_MODELS` ; interdire `rodiumai/smart`, `rodium/auto`, `rodium/basic`, `rodium/fast`, `rodium/pro`, `rodium/max`.
2. Restreindre la clé via `allowed_models`.
3. Quota applicatif atomique avant appel, indépendant du quota de clé (dépassement léger possible sous concurrence).
4. `402`, `403`, `429` traités comme terminaux ; aucun fallback vers un autre modèle ou fournisseur.
5. Désactiver les retries SDK automatiques ; borner timeouts et tokens de sortie.
6. Journaliser `X-Request-Id`, `error.code`, `usage`, `rodiumai_routing`/`fallback_used`, écart de wallet ; ne pas supposer que `model` identifie l’upstream.
7. Ne pas contourner les limites ; la Acceptable Use Policy l’interdit.

### 8.5 Écart code/config à signaler, sans modification

L’inspection en lecture seule a relevé : absence de gateway et de registre de capacités ; défauts locaux `simulated` pour la vente et la messagerie (défauts pré-M5, aucune implémentation M5 commencée) ; `TRANSCRIPTION_PROVIDER=rodium` réutilisant `OpenAITranscriptionProvider` avec `RODIUM_FAST_MODEL`, sans adaptateur Rodium dédié ; repli actuel du `429` Rodium vers un modèle de secours dans la factory, ce qui contreviendrait à `D3` ; absence de suivi de coût/quota ; seuils de configuration déjà présents (90 s, 25 s, 20 s, 10 Mo, 300 s) alors que `D11` interdit de les arrêter sans validation. Ces constats sont **signalés**, non corrigés dans cette mission documentaire.

## 9. Décisions à soumettre au Team Lead

### 9.1 Déjà validées

Les 12 arbitrages `D1` à `D12` (`REVUE_ET_VALIDATION_M5.md` §15) et le maintien du TTS désactivé au lancement (`D2`). M5-0.7 a validé le rôle de RodiumAI comme fournisseur d'accès principal et l'orientation spécialisée d'Anthropic ; aucun modèle précis n'est autorisé et aucune activation de fournisseur direct n'est décidée.

### 9.2 Recommandations techniques (non validées)

LLM principal Gemini 3.8 Flash ; second OpenAI `gpt-4o-mini` ; STT Gemini 3.5 Transcribe puis OpenAI `gpt-transcribe` ; Anthropic candidat limité à classification/routage/extraction ; RodiumAI fournisseur d'accès principal validé ; liste des modèles autorisés à valider ; Mistral écarté du MVP. Les recommandations Gemini/OpenAI directes sont des **scénarios historiques de comparaison**, non des alternatives activables sans décision explicite du Team Lead.

### 9.3 Décisions nécessitant l’approbation du Team Lead

1. Confirmer ou infirmer l’affectation provisoire ci-dessus.
2. Autoriser ou refuser l’activation d’Anthropic comme adaptateur candidat, et définir son périmètre exact.
3. Valider la liste d'autorisation des modèles à utiliser via RodiumAI (le rôle de fournisseur d'accès principal est validé).
4. Fournir les volumes réels (commerçants, opérations/mois, part vocale, durée des vocaux) et relire les grilles à la date de démarrage.
5. Fournir ou valider le taux de conversion RODI/XOF si une comparaison monétaire directe est requise.
6. Trancher la contradiction de prix Mistral et celle de la marge RodiumAI.
7. Valider le régime de confidentialité (palier payant, ZDR, BAA, région) retenu pour chaque fournisseur activé.
8. Valider les valeurs numériques de timeouts, quotas et seuils de confiance (`D11`, `D7`).
9. Approuver le plan de benchmark du §10 avant tout appel facturé.

### 9.4 Informations encore manquantes

Mesures de latence p50/p95 et TTFT ; performance française sur corpus commercial ; précision sur montants et vocabulaire Mobile Money ; robustesse au bruit ; coût réel facturé ; taux de refus ; SLA chiffrés ; certificats détaillés ; volumes réels ; statut de la page Mistral ; clarification écrite de la marge RodiumAI. Statut global de ces validations externes : **non exécuté**.

### 9.5 Tests indispensables avant intégration

Voir §10. Aucun de ces tests n’a été réalisé dans cette mission.

## 10. Plan de benchmark avant intégration

1. **Corpus français métier** : phrases multi-opérations, montants en francs CFA, ventes encaissées, crédits, remboursements, dépenses, transferts de caisse. Mesurer champs manquants détectés, champs inventés, opérations oubliées.
2. **Conformité JSON Schema** : schémas stricts avec `required`, `additionalProperties: false`, refus, `max_tokens`, instabilité de casse des `enum`; vérifier le rejet des champs inconnus par le backend.
3. **STT français réel** : voix humaines avec accents et bruit, montants et noms de produits, avec et sans vocabulaire contextuel ; mesurer la transcription avant et après contextualisation, sans inventer de WER cible.
4. **Latence** : TTFT et end-to-end, p50 et p95, par fournisseur et par capability, sur trafic représentatif ; comparer aux valeurs à valider (`D11`).
5. **Coût réel** : rapprocher `usage`, dashboard ou wallet des fournisseurs des enregistrements `D4`, séparément par commerçant, fournisseur et fonctionnalité ; aucun tarif codé en dur.
6. **Quotas et erreurs** : comportement à `429`, `402`, `403`, `unknown_after_call`, refus HTTP 200 ; vérifier l’absence de contournement et l’absence de retry aveugle.
7. **Isolation et idempotence** : deux commerces, pending d’un autre commerce, message rejoué, confirmation répétée, double traitement Web/WhatsApp.
8. **Audio et confidentialité** : suppression du fichier après transcription, conservation prolongée avec consentement explicite, absence de contenu brut dans les logs, vérification de la rétention chez l’upstream.
9. **Chaîne complète** : message → contrat interne → backend → confirmation → écriture, sur le même pipeline pour Web et WhatsApp (`D9`).
10. **Statut** : chaque test externe non réalisé est marqué **non exécuté** ; aucun fournisseur n’est déclaré validé sans appel réel.

## 11. Références

### Documents M5-0
- `docs/AUDIT_TECHNIQUE_M5.md` : §1, §2.2, §4, §6, §7, §8, §10, §11, §12 (D1-D12), §13.
- `docs/AI_IO_ARCHITECTURE.md` : §1, §2, §3, §4, §5, §6, §7, §8, §9, §10, §12, §13.
- `docs/PLAN_MISSION_M5.md` : contraintes globales, lots M5-B à M5-H, validation, critères finaux.
- `docs/REVUE_ET_VALIDATION_M5.md` : §15 (registre D1-D12), §16, §17.

### Documents M5-0.1
- `docs/M5_01_ETUDE_FOURNISSEURS_IA.md` : §1 à §8, références `[Rxx]`, `[Oxx]`, `[Gxx]`, `[Mxx]`, `[Hxx]`.
- `docs/M5_01_COMPARATIF_COUTS_IA.md` : §1 à §6, scénarios et hypothèses non validées.
- `docs/M5_01_DECISIONS_TECHNIQUES.md` : §1 à §8, grille pondérée originale et garde-fous.

### Fichiers du dépôt inspectés en lecture seule
`backend/app/core/config.py`, `backend/app/api/deps.py`, `backend/app/services/financial_analysis_provider.py`, `backend/app/services/financial_analysis_provider_factory.py`, `backend/app/services/providers/rodium_financial_provider.py`, `backend/app/ai/sale_extraction.py`, `backend/app/ai/message_rewriter.py`, `backend/app/transcription/`, `backend/app/messaging/`, `backend/app/integrations/whatsapp_cloud.py`, `render.yaml`, `backend/.env.example`, `docs/ENVIRONMENT_VARIABLES.md`.

---

**Fin du document.** Aucun code, aucune configuration, aucune dépendance, aucune migration, aucun secret, aucun appel API avec clé, aucun mock, aucune simulation présentée comme un test réel, aucun benchmark inventé, aucun commit, push, merge ou déploiement n’a été effectué. Aucun des six documents existants n’a été modifié.
