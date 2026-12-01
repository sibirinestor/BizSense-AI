# M5-0.1 — Décisions techniques proposées

**Date :** 30 novembre 2026  
**Statut :** recommandation soumise au Team Lead. Aucune implémentation, aucun appel externe, aucun secret. Anthropic Claude Haiku 5.5 est ajouté comme **cinquième fournisseur évalué et candidat**, sans sélection définitive.  
**Décisions M5-0 applicables :** `D1` à `D12`, en particulier `D2` (TTS facultatif), `D3` (quota bloquant), `D4` (coûts réels), `D9` (contrat indépendant de Meta), `D11` (timeouts sans seuil inventé), `D12` (appel inconnu).

> **Mise à jour M5-0.8.** Le Team Lead a validé RodiumAI comme fournisseur d'accès IA principal (M5-0.7). Les scénarios de fournisseurs directs décrits dans ce document sont des **références historiques d'étude** : ils ne constituent pas des alternatives activables sans décision explicite. Anthropic conserve son rôle spécialisé confirmé. La distinction s'applique : fournisseur d'accès = RodiumAI ; éditeur du modèle = Google/OpenAI/Anthropic/Mistral ; identifiant exact = valeur du catalogue RodiumAI ; fonctionnalité = capability.

## 1. Recommandation finale

### 1.1 Principe directeur

**Ne pas retenir un fournisseur unique obligatoire.** Le contrat interne reste propriétaire et indépendant des formats propriétaires. L’AI Gateway expose des capacités (`understand_message`, `extract_sale`, `analyze_financial_snapshot`, `transcribe_audio`, `synthesize_speech`) et chaque fournisseur est derrière un adaptateur réel, avec erreur explicite si indisponible. Le cœur financier déterministe reste la seule source de vérité (`D7`).

### 1.2 Affectation recommandée par capacité

| Capacité | Choix recommandé | Justification courte | Statut |
|---|---|---|---|
| LLM compréhension / extraction structurée | **Gemini `gemini-3.8-flash`** en adapter principal, **OpenAI `gpt-4o-mini`** en second adapter | Structured Outputs documentés, coût maîtrisé, deux contrats indépendants pour éviter le verrouillage | À valider par le Team Lead — recommandation historique, non activable sans décision M5-0.7 |
| LLM classification / routage / extraction (**candidat ajouté**) | **Anthropic `claude-haiku-5-5`** en adaptateur candidat, sans remplacement des choix ci-dessus | Décodage contraint documenté, limites de schéma explicites, tarif de base le plus bas, usage officiellement cité pour classification, routage et extraction ; **aucun STT/TTS documenté pour ce modèle** | Candidat, à valider ; aucune sélection sans arbitrage du Team Lead — rôle spécialisé validé ; activation du modèle à décider |
| STT français | **Gemini `gemini-3.5-transcribe`** en principal, **OpenAI `gpt-transcribe`** en second | `fr-FR` documenté, `custom_vocabulary` jusqu’à 1 000 termes, normalisation des nombres et devises ; `keywords` documentés côté OpenAI | À valider — recommandation historique, non activable sans décision M5-0.7 |
| TTS | **Désactivé au lancement**. Si activé plus tard : **Gemini `gemini-3.8-flash-tts`** | `D2` : texte canonique toujours disponible, aucune voix simulée. Français documenté, filigrane SynthID à divulguer | Décision de lancement validée ; activation ultérieure à arbitrer — recommandation historique, non activable sans décision M5-0.7 |
| RodiumAI | **Fournisseur d'accès principal validé (M5-0.7)** ; tous les appels IA passent par son API ; chaque modèle doit être explicitement autorisé | API OpenAI-compatible, facturation en RODI/XOF, catalogue de 218 modèles, mais absence de SLA et de statut public, rétention des prompts 90 jours et rétention upstream non contrôlée | **Validé** pour le rôle ; liste des modèles à valider |
| Mistral AI | **Troisième adaptateur et référence de coût uniquement** | Tarifs bas et français documenté, mais Voxtral audio en Public Preview sans ZDR ni opt-out d’entraînement, et contradiction de prix officielle | Non retenu pour le lancement — recommandation historique, non activable sans décision M5-0.7 |

### 1.3 Avantages de cette recommandation

- Deux adaptateurs réels par capacité critique, sans dépendance obligatoire à un fournisseur unique.
- Le contrat structuré le plus strictement documenté (OpenAI Structured Outputs) sert de référence de conformité de schéma.
- Le meilleur compromis coût/capacité audio documenté (Gemini Transcribe et TTS dans la même API) sert pour le français.
- RodiumAI reste utilisable immédiatement dans le dépôt, avec un chemin de migration et des garde-fous explicites.
- Aucun coût TTS au lancement, conformément à `D2`.
- Le candidat Anthropic apporte une troisième mécanique de sortie structurée réellement documentée et un tarif de base inférieur à ceux des autres LLM évalués, sans déplacer les choix recommandés tant que le français et la latence n’ont pas été mesurés.

### 1.4 Limites et risques de cette recommandation

- Aucune mesure de qualité française, de latence ou de précision sur montants n’existe à ce jour : les choix ci-dessus reposent sur la **documentation**, pas sur des performances mesurées.
- Gemini Developer API n’a pas de SLA chiffré public ; OpenAI publie un uptime agrégé mais pas de SLA contractuel public trouvé.
- Les grilles tarifaires Gemini changent en 2026-12 et 2027-01 ; les modèles audio OpenAI sont dépréciés en 2027-01 et 2027-02. Une revue périodique est nécessaire.
- Le filigrane SynthID est appliqué à tout audio Gemini sans désactivation documentée : l’information à l’utilisateur final doit être prévue si le TTS est activé.
- Le palier gratuit Gemini utilise les contenus pour amélioration ; le palier payant est obligatoire pour EEA/Suisse/Royaume-Uni et recommandé pour les données commerciales.
- Claude Haiku 5.5 ne couvre ni STT ni TTS : l’adopter impose une configuration hybride avec un second fournisseur, donc un second contrat, un second quota et une seconde piste de coût à tracer (`D4`).
- Son tarif dépend de la longueur du prompt (seuil 100 K, cache inclus), son tokenizer consomme environ 30 % de tokens de plus que Haiku 4.5, et les structured outputs injectent un prompt facturé : le faible prix affiché n’est pas le coût réel garanti.
- Anthropic ne fournit aucun fallback serveur ni fallback credit pour ce modèle : le fallback SDK client doit être désactivé ou borné pour ne pas contourner un quota atteint (`D3`).

## 2. Grille de sélection pondérée

Scores de **documentation**, de 1 à 5. Aucun score n’est une mesure de performance : `(D)` indique un fait documenté, `(NM)` une absence de mesure. La colonne « justificatif » renvoie aux éléments vérifiables de l’étude.

| Critère | Poids | RodiumAI | OpenAI | Gemini | Mistral | Anthropic Haiku 5.5 |
|---|---:|---:|---:|---:|---:|---:|
| Qualité fonctionnelle | 20 | 4 (D) | 5 (D) | 4 (D) | 4 (D) | 5 (D) |
| Qualité du français | 15 | 3 (D/NM) | 3 (D/NM) | 4 (D/NM) | 4 (D/NM) | 3 (D/NM) |
| Précision données structurées | 20 | 3 (D) | 5 (D) | 4 (D) | 4 (D) | 5 (D) |
| Coût | 15 | 4 (D) | 3 (D) | 5 (D) | 5 (D) | 5 (D) |
| Latence | 5 | 2 (NM) | 2 (NM) | 2 (NM) | 2 (NM) | 2 (NM) |
| Confidentialité | 10 | 3 (D) | 5 (D) | 4 (D) | 2 (D) | 5 (D) |
| Fiabilité | 5 | 2 (D) | 4 (D) | 3 (D) | 2 (NM) | 3 (D) |
| Facilité d’intégration | 5 | 5 (D) | 4 (D) | 4 (D) | 3 (D) | 4 (D) |
| Disponibilité services audio | 5 | 4 (D) | 4 (D) | 5 (D) | 4 (D) | 1 (D) |
| **Score pondéré / 10** | **100** | **6,8** | **8,2** | **8,1** | **7,4** | **8,4** |

### Justification des scores

- **RodiumAI** : intégration OpenAI-compatible déjà présente dans le dépôt et catalogue de 218 modèles (facilité 5), mais sémantique stricte de `json_schema` non documentée (structuré 3), pas de page de statut ni de SLA (fiabilité 2), rétention des prompts 90 jours et upstream non contrôlé (confidentialité 3).
- **OpenAI** : Structured Outputs avec schéma strict, champs requis et refus détectable (structuré 5), non-utilisation des données pour entraînement, ZDR et certifications (confidentialité 5), mais tarifs LLM plus élevés et dépréciation des modèles audio (coût 3, audio 4). Français documenté pour STT/TTS, pas de benchmark LLM (3).
- **Gemini** : `gemini-3.5-transcribe` et `gemini-3.8-flash-tts` dans la même API avec `fr-FR`/`fr-CA` (audio 5, français 4), grille flash avantageuse mais doubles augmentations annoncées (coût 5), pas de SLA Developer API (fiabilité 3).
- **Mistral** : tarifs LLM et STT bas (coût 5), français explicitement annoncé et voix françaises preset (français 4), mais audio en Public Preview sans ZDR ni opt-out (confidentialité 2), page de statut inaccessible et prix FAQ divergent (fiabilité 2).
- **Anthropic Haiku 5.5** : décodage contraint avec limites de compilation chiffrées, `required`, `additionalProperties: false` et refus `stop_reason` documentés (structuré 5), usages officiellement cités de classification, routage et extraction (fonctionnel 5), tarif de base le plus bas du comparatif (coût 5), aucune utilisation commerciale pour entraînement par défaut et ZDR sur demande (confidentialité 5). Le score est plafonné par l’absence de benchmark français (3), l’absence de latence chiffrée (2) et surtout l’**absence de STT/TTS documentée pour ce modèle** (audio 1). Page de statut publique mais pas de SLA chiffré (fiabilité 3).

Ces scores sont **révisables** dès que des mesures réelles seront produites (`D8`, `D11`). Le score le plus élevé d’Anthropic ne constitue **pas** une sélection : il reflète la qualité de la documentation, pas une performance mesurée, et il pénalise l’absence de capacités audio.

## 3. Architecture cible indépendante des fournisseurs

```text
Web / WhatsApp
  -> Channel Adapter (contrat d'événements normalisé, D9)
  -> NormalizedInboundMessage
  -> Conversation Manager
  -> AI Gateway
       |-- LLM Provider Adapter
       |-- STT Provider Adapter
       |-- TTS Provider Adapter (désactivé au lancement)
       |-- Cost Tracking        (D4)
       |-- Quota Management     (D3)
       |-- Timeout Management   (D11)
       |-- Error Handling       (D12)
       |-- Provider Configuration (identifiants épinglés, allowlists)
  -> Financial Domain Services (validation, écriture atomique, audit)
  -> Output Composer (texte canonique, TTS optionnel)
```

### 3.1 Contrats internes

- Aucun contrat n’expose un champ propriétaire d’un fournisseur. L’adaptateur Meta convertit les événements entrants vers le contrat interne, et le moteur conversationnel ne dépend pas du format WhatsApp (`D9`).
- Les capacités sont typées et versionnées. Un provider déclare ses capacités, ses modèles épinglés et son statut d’activation.
- Aucun provider ne reçoit d’accès SQL ni d’outil d’écriture. Le LLM propose des données structurées, le backend valide, l’utilisateur confirme, le moteur financier exécute (`D7`).
- Aucun secret, token ou clé n’apparaît dans un document, le frontend ou un log. Les clés restent côté backend et sont injectées à l’adaptateur.

### 3.2 Cost Tracking (`D4`)

Enregistrer séparément, pour chaque appel : `business_id`, `provider`, `capability`, `model`, unités d’entrée/sortie/audio, coût calculé à partir des données réelles du fournisseur, statut, date. Les trois dimensions obligatoires sont **commerçant**, **fournisseur IA** et **fonctionnalité** (génération, transcription, synthèse vocale). Aucun tarif n’est codé en dur : pour RodiumAI, le catalogue est lu via `GET /v1/models` et le coût réel via dashboard ou écart de wallet `[R13][R27]`. Pour Anthropic, enregistrer le palier de longueur du prompt (≤ / > 100 K), les tokens de cache_write et cache_read, le multiplicateur de résidence éventuel, les tokens du system prompt injecté par structured outputs et ceux des outils, sans quoi le coût réel ne peut être recomposé `[H2][H3]`.

### 3.3 Quota Management (`D3`)

Le quota est vérifié **côté application, avant l’appel**, de manière atomique. Quota atteint : bloquer le nouvel appel IA, maintenir les fonctionnalités financières déterministes, ne pas basculer automatiquement vers un autre fournisseur pour contourner la limite. Toute bascule ultérieure respecte autorisations, quotas, budgets et confidentialité. Les erreurs `402`, `403` (quota, modèle non autorisé, scope) et `429` sont **terminales pour la capacité IA concernée** ; le repli autorisé est déterministe ou texte, jamais un autre fournisseur contournant la limite. Avec Anthropic, le plafond de dépense atteint renvoie un `429` **sans en-tête `retry-after`** et les retries échouent jusqu’au 1er du mois UTC ; un `429` de ramp limit doit être traité comme une limite, pas comme une panne `[H5]`. Le fallback SDK client d’Anthropic réessaie sur un autre modèle après refus : il doit être désactivé ou borné, faute de quoi un quota atteint pourrait être contourné (`D3`) `[H8]`.

### 3.4 Timeout Management (`D11`)

Délais maximums configurables par opération et par fournisseur, gestion explicite des erreurs et information claire si le traitement échoue. **Aucun seuil chiffré n’est arrêté dans ce document** : des valeurs techniques seront proposées puis validées avant implémentation. Les dépréciations annoncées et les timeouts documentés (routeur RodiumAI 12 s `[R8]`, compilation de grammaire Anthropic 180 s `[H3]`) sont des données d’entrée, pas des seuils retenus. La catégorie « Fastest » d’Haiku 5.5 et le témoignage client publié par Anthropic ne sont pas des mesures BizSense AI et ne fixent aucun seuil.

### 3.5 Error Handling (`D12`)

- Résultat incertain : vérifier l’état de l’opération avant toute nouvelle tentative ; ne pas supposer l’échec.
- Idempotence par identifiant avant appel ; jamais de répétition aveugle d’une opération financière.
- Distinguer l’incertitude d’un appel fournisseur IA de celle d’une opération financière déjà exécutée par le backend.
- En streaming RodiumAI, inspecter chaque chunk car le statut HTTP reste 200 même lors d’une erreur `[R16]`.
- Désactiver les retries automatiques des SDK (`max_retries=0` côté OpenAI compatible) lorsque la boucle applicative gère elle-même les tentatives `[R16]`.
- Avec Anthropic, un refus est un **HTTP 200** avec `stop_reason: "refusal"` et `stop_details` ; le confondre avec une erreur de transport ou supposer l’échec violerait `D12`. Jeter toute sortie partielle, journaliser le `request_id`, vérifier l’état avant nouvelle tentative, et ne jamais rejouer une opération financière `[H8][H9]`. Distinguer l’incertitude de l’appel IA de celle d’une opération déjà exécutée par le backend (`D7`).

### 3.6 Provider Configuration

Identifiants de modèles **épinglés** (`major.minor`), jamais `-latest` ni alias intelligent. Pour RodiumAI : interdire `rodiumai/smart`, `rodium/auto`, `rodium/basic`, `rodium/fast`, `rodium/pro`, `rodium/max`; restreindre la clé via `allowed_models`. Désactiver la conservation des prompts dans le dashboard RodiumAI si ce chemin est utilisé, sans en déduire une absence de rétention chez l’upstream. Pour Anthropic, épingler `claude-haiku-5-5`, imposer `additionalProperties: false`, lister toutes les clés du schéma, normaliser la casse des `enum` et éviter les contraintes non supportées (ou laisser le helper SDK les transformer). Aucune PHI ne doit figurer dans la définition du schéma : les grammaires compilées sont mises en cache jusqu’à 24 h `[H3][H6]`.

## 4. Garde-fous obligatoires si RodiumAI est utilisé

1. Épingler `RODIUM_MODEL` et `RODIUM_FALLBACK_MODELS` à des identifiants concrets ; interdire les alias `rodium/*`.
2. Appliquer `allowed_models` sur la clé pour limiter les modèles autorisés `[R18]`.
3. Quota applicatif atomique avant appel, indépendant du quota de clé RodiumAI (qui peut être légèrement dépassé sous concurrence) `[R18]`.
4. Traiter `402`, `403`, `429` comme terminaux ; pas de fallback vers un autre modèle ou fournisseur après ces réponses.
5. Désactiver les retries SDK automatiques et borner les timeouts et tokens de sortie.
6. Journaliser `X-Request-Id`, `error.code`, `usage`, `rodiumai_routing`/`fallback_used` et l’écart de `GET /v1/wallet` ; ne pas supposer que `model` identifie l’upstream réel `[R4][R8][R13]`.
7. Ne pas tenter de contourner les limites : la Acceptable Use Policy de RodiumAI l’interdit explicitement `[R23]`.

## 5. Cohérence avec les documents M5-0

Aucune contradiction avec `D1` à `D12` n’a été trouvée. Aucun des quatre documents M5-0 n’a été modifié.

Un point de **reconciliation** était signalé au Team Lead : `docs/AI_IO_ARCHITECTURE.md` §5 contient une recommandation provisoire (« conserver Rodium pour les usages déjà fonctionnels pendant M5-B » et « ajouter OpenAI comme deuxième adaptateur »). Cette recommandation historique est **remplacée** par la décision M5-0.7 : RodiumAI est le chemin d’accès IA principal et tous les appels IA passent par son API, chaque modèle devant être explicitement autorisé. L’alignement du §5 de `docs/AI_IO_ARCHITECTURE.md` est traité en M5-0.8. OpenAI n’est pas un adaptateur direct activé par défaut : comme tout modèle, son utilisation reste subordonnée à une décision explicite du Team Lead.

Le document `docs/PLAN_MISSION_M5.md` prévoit explicitement « providers et modèles exacts : à valider avant implémentation et avant tout appel réel ». La présente mission répond à ce point.

## 6. Décisions restant à valider par le Team Lead

1. Valider ou infirmer l’affectation par capacité du §1.2, notamment le choix de Gemini comme principal LLM/STT et d’OpenAI comme second, et décider si `claude-haiku-5-5` devient un adaptateur LLM supplémentaire pour classification, routage et extraction. Aucune sélection définitive n’est faite ici.
2. Valider la liste d'autorisation des identifiants de modèles exacts à utiliser via RodiumAI, par capability (le rôle de fournisseur d'accès principal est désormais validé).
3. Fournir les volumes réels (commerçants, opérations/mois, part vocale, durée des vocaux) pour remplacer les hypothèses du comparatif de coûts.
4. Fournir ou valider le taux de conversion RODI/XOF vers la devise de reporting ; aucun taux n’est inventé ici.
5. Trancher la contradiction de prix Mistral (FAQ 0,50/1,50 vs doc technique 0,70/2,10) et celle de la marge RodiumAI (5,5 % vs 3 %).
6. Décider du régime de confidentialité requis (ZDR, rétention, région) et donc du palier payant à utiliser.
7. Confirmer que le TTS reste désactivé au lancement et, si activation ultérieure, valider la divulgation du filigrane SynthID.
8. Valider les valeurs techniques de timeouts et de quotas avant implémentation (`D11`), sans seuil chiffré inventé à ce stade.
9. Programmer les tests terrain et le corpus natif pour le français, puis pour Éwé/Mina (`D8`) avant toute annonce de support.
10. Planifier la migration avant les dépréciations Gemini (2026-12-01, 2027-01-01), OpenAI audio (2027-01-06, 2027-02-26) et Claude Haiku 5.5 (retrait annoncé pas avant le 2027-10-07) `[H1]`.
11. Pour Anthropic : confirmer le régime ZDR ou BAA, le choix d’`inference_geo` et son multiplicateur ×1,1, la politique de fallback client après refus, et l’acceptation d’une configuration hybride avec un fournisseur STT distinct.
12. Décider si les scénarios de coûts doivent être refaits avec les volumes réels avant toute comparaison définitive entre Haiku 5.5 et les autres LLM.

## 7. Points non vérifiés

- Aucune mesure de latence, de qualité française, de précision sur montants ou de robustesse au bruit n’a été produite.
- Aucune recette Meta, aucun appel fournisseur facturé et aucun test terrain n’ont été réalisés : statut **non exécuté**.
- Aucun SLA chiffré pour Gemini Developer API, OpenAI au niveau contractuel public et Mistral hors Enterprise ; page de statut RodiumAI inaccessible et page Mistral en 403.
- Les prix RodiumAI et Gemini sont volatils et datés ; toute décision définitive doit les relire à la date de démarrage.
- Pour Claude Haiku 5.5 : aucun TTFT, token/s, p50 ou p95, aucun benchmark français, aucun taux de refus mesuré, aucun SLA chiffré, aucune certification détaillée consultée et aucune limite numérique de profondeur de schéma au-delà des limites de compilation publiées. Les chiffres de performance publiés par Anthropic et le témoignage client Asana sont des **performances annoncées**, pas des mesures BizSense AI `[H4]`.
- Aucune capacité STT ou TTS n’est documentée pour `claude-haiku-5-5` : il ne doit pas être présenté comme un fournisseur audio.

## 8. Livrables de la mission

- `docs/M5_01_ETUDE_FOURNISSEURS_IA.md`
- `docs/M5_01_COMPARATIF_COUTS_IA.md`
- `docs/M5_01_DECISIONS_TECHNIQUES.md` (le présent document)

Ces trois documents ont été **actualisés** pour ajouter Anthropic Claude Haiku 5.5 comme cinquième fournisseur évalué. Les références officielles détaillées, y compris les sources Anthropic `[H1]` à `[H13]`, figurent dans l’étude des fournisseurs. Aucun code, aucune configuration, aucune dépendance, aucune migration, aucun secret, aucun commit, push, merge ou déploiement n’a été effectué.
