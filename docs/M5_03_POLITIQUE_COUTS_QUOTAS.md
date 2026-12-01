# M5-0.3 — Politique de coûts, quotas et contrôle budgétaire

**Date :** 30 novembre 2026  
**Statut :** mission documentaire. Aucune implémentation, aucun appel API facturé, aucun benchmark réel.  
**Décisions applicables :** `D1` à `D12` de M5-0, registre dans `docs/REVUE_ET_VALIDATION_M5.md` §15.  
**Nature des conclusions :** paramètres et recommandations à valider. Aucune valeur numérique de quota, de seuil ou de tarif commercial n’est présentée comme une décision approuvée.

> **Mise à jour M5-0.8.** Le Team Lead a validé RodiumAI comme fournisseur d'accès IA principal (M5-0.7). Les combinaisons avec fournisseurs directs décrites ci-dessous sont des **scénarios historiques de comparaison**, non des alternatives activables. Anthropic conserve son rôle spécialisé confirmé. Distinction : fournisseur d'accès = RodiumAI ; éditeur du modèle = Google/OpenAI/Anthropic/Mistral ; identifiant exact = catalogue RodiumAI ; fonctionnalité = capability.

## 1. Résumé exécutif

1. **Le suivi des coûts n’existe pas encore.** Le code contient des mécanismes d’idempotence pour l’analyse financière et un limiteur partagé pour la connexion, mais aucun compteur de quota IA, aucune table d’usage, aucune lecture de `usage` fournisseur, aucun coût réel (`admin_analytics_service.py` affiche explicitement `cost_estimate: None`).
2. **La chaîne de réservation est documentée mais non implémentée** (`REVUE` §10) : calculer l’unité attendue, vérifier le quota, réserver le budget, exécuter, enregistrer l’usage réel ou inconnu, libérer ou corriger la réservation, vérifier l’état avant toute nouvelle tentative.
3. **`D3` est la contrainte dure** : quota atteint → blocage du nouvel appel IA, maintien des fonctions financières déterministes, aucune bascule automatique pour contourner une limite. Un fournisseur secondaire ne peut être utilisé pour contourner un refus, un quota, une restriction ou une panne sans règle explicitement autorisée.
4. **Coûts théoriques dérivés** : sur des hypothèses non validées, le coût IA varie d’environ **0,13 à 2,46 USD par commerçant et par mois** en direct Gemini, **0,04 à 1,02 USD** avec Anthropic spécialisé + STT Gemini, et **97 à 1 837 RODI (XOF)** via RodiumAI, selon l’intensité d’usage. Aucune conversion RODI/USD n’est effectuée.
5. **Le tarif d’entrée de 2 500 FCFA n’a pas de périodicité définie**. Il n’est ni un abonnement mensuel, ni des frais d’activation, ni des frais d’inscription par décision validée. Quatre modèles de monétisation sont donc étudiés sans lui attribuer de périodicité par défaut.
6. **Orientations validées à respecter** : Anthropic `claude-haiku-5-5` a un rôle spécialisé (classification, routage, extraction structurée) ; RodiumAI est le fournisseur d'accès principal validé, sans bascule automatique de contournement. **Ces orientations n’autorisent ni intégration ni appel API.**
7. **Aucune décision commerciale n’est approuvée ici** : prix de marché, disposition à payer, volumes réels, taux de change et coûts fixes restent à collecter ou à valider.

## 2. Contexte et décisions validées

### 2.1 Décisions M5-0 retenues pour la politique économique

| Décision | Formulation courte | Effet sur la politique |
|---|---|---|
| `D2` | TTS facultatif, texte toujours disponible, aucune voix simulée | **Aucun coût TTS dans les scénarios de base** |
| `D3` | Quota ou limite atteint → blocage ; déterministe maintenu ; pas de contournement par bascule | Règle de contrôle des appels |
| `D4` | Traçabilité par commerçant, fournisseur IA, fonctionnalité ; aucun tarif inventé ; coûts réels depuis le fournisseur | Schéma d’imputation |
| `D5` | Suppression du fichier audio après transcription réussie ; conservation prolongée avec consentement explicite | Pas de coût de stockage audio inutile |
| `D6` | Commerce explicitement sélectionné ou confirmé ; isolation stricte | Clé d’imputation des coûts |
| `D7` | Backend valide ; utilisateur confirme ; moteur financier déterministe = seule source de vérité | Le succès d’un appel IA n’est pas un succès financier |
| `D10` | Analyses structurées avec période, références, complétude et origine | Traçabilité des analyses, sans remplacer la donnée originale |
| `D11` | Timeouts configurables ; aucun seuil chiffré inventé | Les valeurs de cette politique sont des **paramètres à valider** |
| `D12` | Vérifier l’état avant nouvelle tentative ; idempotence ; pas de retry aveugle | Contrôle des tentatives facturées |

`D1`, `D8` et `D9` encadrent les langues et les canaux : aucune langue annoncée opérationnelle avant validation réelle, événements normalisés indépendants de Meta.

### 2.2 Orientations validées après M5-0

- **Anthropic `claude-haiku-5-5`** : rôle spécialisé pour la classification, le routage et l’extraction structurée. **Aucun STT ni TTS documenté pour ce modèle.** Orientation validée, mais **pas d’autorisation d’intégration ni d’appel**.
- **RodiumAI** : fournisseur d'accès principal validé ; aucun fallback automatique ne contourne quotas ou restrictions. Les appels réels restent soumis à une autorisation distincte et à la liste d'autorisation des modèles.
- **Architecture provisoire** (non arrêtée) : Gemini `gemini-3.8-flash` LLM principal candidat ; OpenAI `gpt-4o-mini` secondaire candidat ; Gemini `gemini-3.5-transcribe` STT principal candidat ; OpenAI `gpt-transcribe` secondaire candidat ; TTS désactivé ; Anthropic spécialisé ; RodiumAI fournisseur d'accès principal validé ; Mistral hors périmètre MVP. Gemini et OpenAI directs sont des candidats historiques, non activables sans décision explicite du Team Lead.

### 2.3 Périmètre de la mission

Aucun appel facturé, aucun benchmark, aucune modification de code, de configuration, de dépendance, de migration, de secret, de document existant, aucun commit, push, merge ou déploiement. Les faits sont repris des documents M5-0, M5-0.1 et M5-0.2 ; les hypothèses sont marquées comme telles.

## 3. Architecture économique

### 3.1 Flux d’un coût

```text
Message commerçant (D9)
  -> commerce résolu côté backend (D6)
  -> décision déterministe gratuite (D7)
  -> si nécessaire : réservation de quota avant appel (D3)
  -> appel fournisseur : LLM / STT / (TTS désactivé)
  -> usage réel ou inconnu enregistré (D4, D12)
  -> libération ou consommation de la réservation
  -> imputation : commerce + fournisseur + fonctionnalité (D4)
  -> backend valide, utilisateur confirme, moteur financier exécute (D7)
```

### 3.2 Distinction des types de coût

| Type | Définition | Présent dans les scénarios de base ? |
|---|---|---|
| Coût fournisseur direct | Tarif public du fournisseur natif, sans agrégateur | Oui (Gemini, OpenAI ; Anthropic à titre dérivé) |
| Coût via agrégateur | Tarif RODI appliqué à un modèle tiers, marge déjà incluse | Oui, via le fournisseur d'accès principal validé et sans conversion |
| Coût de transcription | Secondes audio × tarif minute, ou tokens audio + tokens texte | Oui (STT) |
| Coût d’extraction | Appel LLM de compréhension / extraction d’opération | Oui (LLM) |
| Coût d’analyse | Appel LLM d’explication financière, en plus de l’extraction si demandé | **Non** : les scénarios supposent un seul appel LLM par opération |
| Coût d’une interaction | Somme LLM + STT + éventuels appels supplémentaires | Oui, sous forme de formule |
| Coût TTS | Synthèse vocale | **Non** (`D2`) |

Toute clarification, reformulation ou analyse supplémentaire augmente le coût réel et doit être tracée séparément (`D4`). Les scénarios ne les incluent pas.

### 3.3 Règle anti-double-comptage

- Le tarif Gemini STT est déjà un **taux blendé** d’entrée audio et de sortie texte : ne pas ajouter séparément les tokens de transcription.
- Les tarifs RodiumAI **incluent déjà la marge plateforme**, décrite de deux manières non réconciliées (5,5 % par requête réussie `[R14]` vs buffer FX de 3 % `[R13]`). Aucun pourcentage maison n’est ajouté.
- Le seuil Anthropic de 100 K porte sur la **longueur du prompt, cache reads et writes inclus** : ne pas compter le cache deux fois. `cache_read_input_tokens` est facturé mais ne compte pas dans l’ITPM.
- Aucun coût de résidence n’est ajouté par défaut : il est conditionnel (`inference_geo: "us"` ×1,1 chez Anthropic ; +10 % chez OpenAI et Mistral ; +10 % Gemini selon palier).
- Aucune conversion RODI/XOF vers USD n’est appliquée : aucun taux officiel n’est documenté.

## 4. Modèle de calcul des coûts

### 4.1 Tarifs officiels retenus (vérifiés le 2026-11-30)

| Fournisseur | Capacité | Tarif officiel | Source |
|---|---|---|---|
| Gemini `gemini-3.8-flash` | LLM | 0,75 entrée / 3,75 sortie USD par M tokens ; 1,50 / 7,50 dès 2027-01-01 | `[G2]` |
| Gemini `gemini-3.5-transcribe` | STT | ~0,005 USD/min blendé | `[G2][G6]` |
| OpenAI `gpt-4o-mini` | LLM | 0,15 / 0,60 USD par M tokens | `[O3]` |
| OpenAI `gpt-transcribe` | STT | 0,0045 USD/min | `[O3][O7]` |
| Anthropic `claude-haiku-5-5` | LLM | 0,10 / 0,50 USD par M tokens si prompt ≤ 100 K ; 0,50 / 2,50 au-delà ; cache write 5 min 0,125 / 0,625 ; cache write 1 h 0,20 / 1,00 ; cache read 0,01 / 0,05 | `[H2]` |
| Mistral `mistral-small-4` | LLM | 0,15 / 0,60 USD par M tokens (doc technique) | `[M11]` |
| Mistral `voxtral-mini-transcribe-3-0` | STT | 0,0035 USD/min | `[M11]` |
| Rodium `google/gemini-3.8-flash` | LLM via agrégateur | 578,6 / 2 892,7 / 57,9 cache RODI par M tokens | `[R27]` |
| Rodium `openai/gpt-transcribe` | STT via agrégateur | 3,5 RODI/min | `[R27][R31]` |

**Date de vérification :** toutes ces valeurs ont été consultées le **2026-11-30**. Toute grille modifiée après cette date doit être relue avant chiffrage : Gemini 2026-12-01 et 2027-01-01 ; OpenAI audio 2027-01-06 et 2027-02-26 ; tarifs Rodium dynamiques via `GET /v1/models` `[R13]`.

### 4.2 Formules reproductibles

```text
N_ops      = nombre d'opérations du commerçant sur la période
p_vocal    = proportion d'opérations vocales
N_text     = N_ops * (1 - p_vocal)
N_vocal    = N_ops * p_vocal
duree_min  = durée moyenne d'un vocal en minutes

T_in       = tokens d'entrée par opération texte
T_out      = tokens de sortie par opération
T_transc   = tokens d'entrée supplémentaires après transcription
T_sys      = tokens du prompt système injecté (à mesurer ; non chiffré ici)
T_hist     = tokens d'historique conversationnel (à mesurer ; non chiffré ici)
T_schema   = tokens de définition du schéma structuré (à mesurer ; non chiffré ici)
T_outils   = tokens de définition des outils (286 ou 406 chez Anthropic)
T_cache_w  = tokens écrits en cache ; T_cache_r = tokens lus en cache

Cout_LLM_textuel = N_text * ((T_in + T_sys + T_hist + T_schema + T_outils)/1e6 * prix_in
                             + T_out/1e6 * prix_out)
Cout_LLM_vocal   = N_vocal * ((T_in + T_transc + T_sys + T_hist + T_schema + T_outils)/1e6 * prix_in
                              + T_out/1e6 * prix_out)
Cout_STT         = N_vocal * duree_min * prix_minute
Cout_cache       = T_cache_w/1e6 * prix_write + T_cache_r/1e6 * prix_read
Cout_residence   = (Cout_LLM + Cout_STT) * (multiplicateur_residence - 1)   # si actif
Cout_erreurs     = somme des appels facturés sans réponse exploitable        # à mesurer
Cout_total_interaction = Cout_LLM_textuel + Cout_LLM_vocal + Cout_STT
                       + Cout_cache + Cout_residence + Cout_erreurs
Cout_par_operation = Cout_total_interaction / N_ops
Cout_flotte       = Cout_total_interaction * nombre_de_commerçants
```

Les scénarios ci-dessous utilisent une version **simplifiée** de ces formules, identique à celle de M5-0.1 : `T_sys`, `T_hist`, `T_schema`, `T_outils`, cache, résidence et erreurs y sont **exclus faute de mesure**. Ils sont donc des **planchers théoriques**, pas des coûts complets.

### 4.3 Hypothèses paramétrables (non validées)

Reprises de M5-0.1 sans altération : `T_in = 1 200`, `T_out = 300`, `T_transc = 200`, `T_sys/T_hist/T_schema/T_outils = non chiffrés`, `caractères par réponse vocalisée = 400` (uniquement pour le TTS optionnel, exclu), TTS désactivé.

**Hypothèses de la présente mission, nouvelles et explicitement non validées** : intensité d’usage par commerçant fixée à 50 / 200 / 800 opérations par mois, avec parts vocales de 20 % / 25 % / 30 % et durées de 30 / 35 / 40 secondes. Elles servent uniquement à rendre les calculs reproductibles et doivent être remplacées par les données terrain.

**Incohérence signalée dans M5-0.1 sans modification** : le scénario intermédiaire indique « 100 commerçants, 500 opérations par commerçant et par mois, soit 5 000 opérations/mois ». Le produit donne 50 000, et le tableau de coûts utilise 5 000 opérations. La présente mission ne corrige pas M5-0.1 ; elle utilise ses propres hypothèses explicites.

## 5. Scénarios de consommation

### 5.1 Scénario A — faible utilisation

Hypothèses non validées : 50 opérations/commerçant/mois, 20 % vocales, vocal de 30 s, TTS désactivé. Calculs dérivés des formules et tarifs officiels ci-dessus.

| Configuration | Coût par opération | Coût par commerçant/mois | 100 commerçants | 500 commerçants | 1 000 commerçants |
|---|---:|---:|---:|---:|---:|
| Gemini LLM + Gemini STT (direct) | 0,002555 USD | 0,1278 USD | 12,78 USD | 63,88 USD | 127,75 USD |
| Anthropic + STT Gemini | 0,000774 USD | 0,0387 USD | 3,87 USD | 19,35 USD | 38,70 USD |
| OpenAI LLM + OpenAI STT | 0,000816 USD | 0,0408 USD | 4,08 USD | 20,40 USD | 40,80 USD |
| Mistral LLM + Mistral STT (hors MVP) | 0,000716 USD | 0,0358 USD | 3,58 USD | 17,90 USD | 35,80 USD |
| RodiumAI (`gemini-3.8-flash` + STT) | 1,935274 RODI | 96,76 RODI | 9 676,37 RODI | 48 381,85 RODI | 96 763,70 RODI |

### 5.2 Scénario B — utilisation intermédiaire

Hypothèses non validées : 200 opérations/commerçant/mois, 25 % vocales, vocal de 35 s.

| Configuration | Coût par opération | Coût par commerçant/mois | 100 commerçants | 500 commerçants | 1 000 commerçants |
|---|---:|---:|---:|---:|---:|
| Gemini direct | 0,002792 USD | 0,5583 USD | 55,83 USD | 279,17 USD | 558,33 USD |
| Anthropic + STT Gemini | 0,001004 USD | 0,2008 USD | 20,08 USD | 100,42 USD | 200,83 USD |
| OpenAI direct | 0,001024 USD | 0,2047 USD | 20,47 USD | 102,38 USD | 204,75 USD |
| Mistral (hors MVP) | 0,000878 USD | 0,1756 USD | 17,56 USD | 87,79 USD | 175,58 USD |
| RodiumAI | 2,101477 RODI | 420,30 RODI | 42 029,53 RODI | 210 147,67 RODI | 420 295,33 RODI |

### 5.3 Scénario C — utilisation élevée

Hypothèses non validées : 800 opérations/commerçant/mois, 30 % vocales, vocal de 40 s.

| Configuration | Coût par opération | Coût par commerçant/mois | 100 commerçants | 500 commerçants | 1 000 commerçants |
|---|---:|---:|---:|---:|---:|
| Gemini direct | 0,003070 USD | 2,4560 USD | 245,60 USD | 1 228,00 USD | 2 456,00 USD |
| Anthropic + STT Gemini | 0,001276 USD | 1,0208 USD | 102,08 USD | 510,40 USD | 1 020,80 USD |
| OpenAI direct | 0,001269 USD | 1,0152 USD | 101,52 USD | 507,60 USD | 1 015,20 USD |
| Mistral (hors MVP) | 0,001069 USD | 0,8552 USD | 85,52 USD | 427,60 USD | 855,20 USD |
| RodiumAI | 2,296846 RODI | 1 837,48 RODI | 183 747,68 RODI | 918 738,40 RODI | 1 837 476,80 RODI |

Les configurations Anthropic restent hybrides : aucun STT n’est documenté pour `claude-haiku-5-5`. Les chiffres Anthropic sont **théoriques** (tokenizer ~30 % plus gourmand, prompt injecté non chiffré, résidence ×1,1 possible). Aucun de ces scénarios n’est une prévision ni un coût mesuré.

### 5.4 Analyse de sensibilité

| Paramètre | Effet directionnel | Lequel mesurer en priorité |
|---|---|---|
| Nombre de messages quotidiens | Linéaire sur LLM et STT | Oui, donnée terrain absente |
| Proportion de messages vocaux | Linéaire sur STT et sur les tokens de transcription | Oui |
| Durée moyenne des audios | Linéaire sur STT ; seuil de troncature Gemini à 30/60 min et limite Rodium 10 MiB | Oui |
| Nombre d’extractions | Linéaire sur LLM d’extraction | Oui |
| Nombre d’analyses financières | Additionnel ; exclu des scénarios de base | Oui |
| Longueur prompts et réponses | Linéaire sur tokens ; seuil Anthropic 100 K | Oui |
| Cache | Réduit le coût d’entrée mais non chiffré ici | Oui |
| Erreurs et tentatives | Peut augmenter le coût sans réponse exploitable | Oui |
| Résidence / routage | Multiplicateur conditionnel | À décider |
| Taux de change | Convertit USD en XOF pour comparaison | À valider, absent |

Formule de sensibilité : un doublement de `p_vocal` augmente `Cout_STT` de 100 % et ajoute `T_transc` sur la part devenue vocale ; un doublement de `T_in` augmente la part entrée du LLM de 100 %. Ces relations sont exactes par construction des formules.

## 6. Politique de quotas proposée

Toutes les valeurs ci-dessous sont des **paramètres proposés à valider**, pas des décisions prises (`D11`).

| Paramètre | Proposition à valider | Portée |
|---|---|---|
| `QUOTA_DAILY_CALLS_MERCHANT` | à définir après collecte terrain | Par commerce et par jour |
| `QUOTA_MONTHLY_CALLS_MERCHANT` | à définir après collecte terrain | Par commerce et par mois |
| `QUOTA_MONTHLY_COST_MERCHANT` | à définir en devise validée | Budget mensuel par commerce |
| `QUOTA_PROJECT_MONTHLY_COST` | à définir | Limite globale du projet |
| `QUOTA_PER_PROVIDER` | à définir par fournisseur activé | Limite par provider |
| `QUOTA_PER_CAPABILITY` | à définir pour `understand_message`, `extract_sale`, `analyze_financial_snapshot`, `transcribe_audio` | Limite par fonctionnalité |
| `QUOTA_CONCURRENCY_MERCHANT` | à définir | Appels simultanés par commerce |
| `ALERT_THRESHOLD_PCT` | à définir (ex. paliers d’alerte) | Seuils d’alerte |
| `RESERVATION_TTL_SECONDS` | à définir | Durée de vie d’une réservation |
| `UNKNOWN_AFTER_CALL_POLICY` | vérification d’état obligatoire, pas de retry aveugle (`D12`) | Gestion de l’incertitude |

### 6.1 Séquence obligatoire (`REVUE` §10)

```text
1. calculer l'unité attendue ;
2. vérifier le quota du commerce ;
3. réserver le budget ;
4. exécuter l'appel ;
5. enregistrer usage réel ou inconnu ;
6. libérer ou corriger la réservation selon le résultat ;
7. vérifier l'état avant toute nouvelle tentative et bloquer les retries si la facturation est incertaine (D12).
```

La réservation est **atomique** et s’applique avant l’appel, avec une limite par commerce, utilisateur, IP lorsque le canal le permet, capability, provider, période et concurrence (`REVUE` §6.4).

### 6.2 Comportement en cas de dépassement

- Bloquer le nouvel appel IA ; maintenir les opérations Web manuelles, les règles déterministes, les confirmations, annulations, soldes, créances, rapprochement, rapport hebdomadaire déterministe et les réponses texte de secours (`REVUE` §10).
- Informer l’utilisateur que l’opération n’est pas enregistrée et proposer le format texte (`ARCHI` §12).
- **Aucune bascule automatique** vers un autre provider ou un autre modèle pour contourner la limite (`D3`).
- Un fournisseur secondaire ne peut être utilisé pour contourner un refus, un quota, une restriction ou une panne sans règle explicitement autorisée par le Team Lead. La sélection d’un fournisseur respecte permissions, budget, confidentialité et quotas.
- Appels en cours : la réservation est consommée ou libérée selon l’issue ; une issue `unknown_after_call` reste réservée jusqu’à vérification d’état, sans retry aveugle (`D12`).

### 6.3 Comportement en cas de panne fournisseur

- Repli autorisé uniquement vers une capability équivalente selon une matrice `capability -> provider/model -> fallback -> réponse utilisateur` à geler avant implémentation (`REVUE` §5 P17).
- `deterministic_first` : règles locales d’abord ; `single_call` : aucun retry après timeout ou réponse ambiguë ; `fallback_on_rejection` : fallback seulement si l’appel n’a pas été accepté ; `text_only_fallback` : texte si la voix échoue (`ARCHI` §4.3).
- Aucune escalade automatique vers un provider plus coûteux après timeout (`ARCHI` §9).

### 6.4 Cas Anthropic et RodiumAI

- **Anthropic** : enregistrer le palier ≤ / > 100 K, les tokens de cache, le multiplicateur de résidence, les tokens du prompt injecté et des outils ; le fallback SDK client doit être désactivé ou borné, faute de quoi un quota atteint pourrait être contourné (`D3`) ; plafond de dépense atteint → `429` sans `retry-after`, retries inutiles jusqu’au 1er du mois UTC.
- **RodiumAI** : quota applicatif atomique indépendant du quota de clé (dépassement léger possible sous concurrence) ; modèles épinglés, alias `rodium/*` interdits ; `402`, `403`, `429` traités comme terminaux ; `usage` ne contient pas de montant, coût réel via dashboard ou écart de `GET /v1/wallet`.

## 7. Traçabilité des coûts

### 7.1 Champs à enregistrer par appel

| Champ | Origine | Finalité |
|---|---|---|
| `business_id` | Contexte authentifié (`D6`) | Imputation commerce |
| `user_id` | Lorsque pertinent | Imputation utilisateur |
| `provider` | Configuration active | Dimension `D4` |
| `model` | Identifiant épinglé | Coût exact |
| `capability` | `understand_message`, `extract_sale`, `analyze_financial_snapshot`, `transcribe_audio` | Dimension fonctionnalité `D4` |
| `call_type` | `LLM`, `STT`, `TTS` (TTS désactivé) | Séparation des coûts |
| `timestamp` | Serveur | Période |
| `input_units`, `output_units`, `audio_seconds` | Réponse fournisseur ou estimation avant appel | Quantité |
| `cache_write_units`, `cache_read_units` | Réponse fournisseur | Coût cache |
| `cost_estimated` | Tarif officiel vérifié et daté | Estimation |
| `cost_confirmed` | Donnée réelle du fournisseur, si disponible | Coût confirmé |
| `cost_status` | `estimated`, `confirmed`, `unavailable` | Distinction estimé / réel |
| `call_status` | `reserved`, `completed`, `failed_before_call`, `unknown_after_call` | Issue (`REVUE` §5 P4) |
| `billing_uncertain`, `retry_class` | Classification interne | Contrôle des retries (`REVUE` §5 P11) |
| `correlation_id` | `conversation_turn_id` / `X-Request-ID` local | Traçabilité de bout en bout |
| `provider_request_id` | Lorsque fourni | Vérification d’état |
| `fallback_used`, `retry_count`, `latency_ms`, `outcome` | Observabilité `D4`/`AUDIT` §8 | Mesure et alerte |

Les dimensions de traçabilité sont enrichies, conformément à la mise à jour de `D4` en M5-0.7, avec le **fournisseur d'accès (RodiumAI)** et le **fournisseur du modèle sous-jacent (Google, OpenAI, Anthropic, Mistral, etc.)**, en plus des dimensions existantes.

`cost_estimated` n’est renseigné qu’à partir de données tarifaires réelles fournies par le provider ; sinon il reste vide et le suivi repose sur les unités enregistrées (`ARCHI` §9). `cost_confirmed` reste vide tant que le fournisseur ne fournit pas la donnée : par exemple le `usage` RodiumAI n’expose aucun montant.

### 7.2 Sécurité des journaux

Aucun prompt, audio, transcription complète ni réponse brute dans les logs par défaut (`AUDIT` §8) ; aucun secret, token ou identifiant sensible ; les erreurs provider sont sans corps brut ni clé ; audit métier séparé des logs techniques. Le `request_id` HTTP local n’est pas l’identifiant fournisseur : les deux doivent être distingués.

### 7.3 Agrégation

Les dimensions obligatoires sont **commerçant**, **fournisseur IA**, **fonctionnalité**, **fournisseur d'accès (RodiumAI)** et **fournisseur du modèle sous-jacent (Google, OpenAI, Anthropic, Mistral, etc.)**, conformément à la mise à jour de `D4` en M5-0.7. L’agrégation doit permettre de reconstruire le coût par tour, par commerçant, par provider et par période, sans additionner des montants dans des devises différentes non converties (`D4`).

## 8. Politique de résilience

| Situation | Comportement requis |
|---|---|
| Atomicité de la réservation | Compteur atomique avant appel ; concurrence sans double réservation |
| Appels concurrents | Limite de concurrence par commerce et par provider |
| Idempotence | Clé `(business_id, conversation_id, source_message_id, capability, input_hash, voice_profile)` ; état `unknown_after_call` non relancé automatiquement |
| Réponse incertaine | Vérifier l’état avant toute nouvelle tentative ; ne pas supposer l’échec (`D12`) |
| Refus | Sémantique normalisée par l’adaptateur ; sortie partielle jetée ; refus compté dans les quotas |
| `429` | Terminal pour la capacité concernée ; pas de contournement ; pas de retry automatique (`D3`) |
| `402` | Solde insuffisant : blocage, pas de repli vers un autre fournisseur |
| `403` | Modèle non autorisé ou scope insuffisant : blocage, pas de repli |
| Timeout | Aucun retry automatique après timeout ou réponse à facturation incertaine (`D12`) |
| Retry | Désactiver les retries SDK quand la boucle applicative gère les tentatives |
| Annulation / remboursement de quota | Libérer la réservation si l’appel n’a pas été effectué ; corriger selon l’usage réel ; maintenir la réservation si l’issue est incertaine |
| Appel facturé sans réponse exploitable | Enregistrer comme coût réel avec statut d’issue inconnue ; jamais de nouvelle tentative aveugle |
| Opération financière | Le succès de l’appel IA n’implique jamais le succès de l’opération : validation backend et confirmation utilisateur obligatoires (`D7`) |
| Séparation des données | `business_id` résolu côté serveur ; aucun appel provider acceptant un `business_id` issu du texte ; test d’accès croisé (`D6`) |

**Écart code/config signalé sans correction** : le code actuel applique un repli automatique vers un modèle de secours sur `429` et sur les erreurs `5xx` de l’analyse financière, et ne distingue pas le `402`. Cela contreviendrait à `D3` et aux garde-fous M5-0.1/M5-0.2. Aucun état `unknown_after_call` n’existe dans le code ; aucun champ de coût ni `usage` n’est lu. Ces constats sont signalés, non corrigés dans cette mission documentaire.

## 9. Modèles de tarification

### 9.1 Principe

Le montant de **2 500 FCFA** est un tarif d’entrée envisagé. **Sa périodicité n’est pas définie** : il n’est pas décidé qu’il s’agit d’un abonnement mensuel, de frais d’activation ou de frais d’inscription. Aucun modèle ci-dessous ne lui attribue de périodicité par défaut. Aucun prix de marché ni disposition à payer n’est inventé.

### 9.2 Modèles étudiés

| Modèle | Mécanisme | Coût de service | Marge brute | Risque d’usage excessif | Simplicité | Prévisibilité revenus | Contraintes de paiement au Togo |
|---|---|---|---|---|---|---|---|
| Paiement à l’usage | Facturer par opération ou par tranche d’appels | Variable, directement lié au scénario | À calculer après coût complet | Faible si quota avant appel | Moyenne | Faible | Micro-paiement à vérifier |
| Forfait mensuel | Montant fixe récurrent, quotas inclus | Fixe pour l’opérateur dans la limite du quota | À calculer avec le coût complet | Élevé si quota trop généreux | Élevée | Élevée | Récurrent à vérifier |
| Formule de démarrage | Montant d’entrée unique, usage limité puis conversion | À cadrer | À calculer | Moyen | Élevée | Faible | Paiement unique plus simple |
| Formule à limites d’utilisation | Forfait avec paliers et blocage hors quota | Borné par construction | Prévisible si quotas calibrés | Faible (`D3`) | Moyenne | Élevée | Nécessite information claire des limites |

### 9.3 Recommandation tarifaire (non approuvée)

Ne pas fixer de périodicité avant collecte terrain. Préparer une **formule à limites d’utilisation** comme option par défaut, car elle est la seule dont le coût de service est borné par construction et compatible avec `D3`. Conserver le paiement à l’usage comme option pour les très faibles volumes. Soumettre le montant de 2 500 FCFA au Team Lead pour décision de nature (activation, inscription, abonnement ou autre) avant tout chiffrage commercial définitif.

### 9.4 Données à collecter avant tarification

Périodicité souhaitée pour 2 500 FCFA ; disposition à payer réelle ; fréquence d’utilisation ; part des paiements mobiles et des espèces ; coûts de transaction mobile money ; coûts fixes (hébergement, support, Meta, collecte) non documentés ici ; taux de change à utiliser ; consentement et rétention audio.

## 10. Analyse de rentabilité

### 10.1 Formules

```text
C_XOF = C_USD * FX                 # FX = XOF par USD, à valider ; non inventé ici
C_XOF_Rodium = C_RODI              # 1 RODI = 1 XOF au rechargement, documenté
Marge = P - C_XOF - C_fixes        # P = 2 500 FCFA, C_fixes non documentés ici
FX_equilibre = P / C_USD           # seuil de rentabilité, pas un taux de change réel
Ops_max = P / cout_par_operation   # nombre d'opérations couvertes par P
```

### 10.2 Seuils de rentabilité calculés (P = 2 500 FCFA)

| Scénario | Gemini | Anthropic + STT Gemini | OpenAI | Mistral (hors MVP) |
|---|---:|---:|---:|---:|
| Faible | 19 562 XOF/USD | 64 599 XOF/USD | 61 275 XOF/USD | 69 832 XOF/USD |
| Intermédiaire | 4 478 XOF/USD | 12 450 XOF/USD | 12 213 XOF/USD | 14 237 XOF/USD |
| Élevée | 1 018 XOF/USD | 2 449 XOF/USD | 2 463 XOF/USD | 2 923 XOF/USD |

Ces valeurs sont des **seuils de rentabilité dérivés**, pas des taux de change. Elles doivent être comparées à un taux réel fourni ou validé par le Team Lead.

### 10.3 Cas RodiumAI, sans conversion

Avec `1 RODI = 1 XOF` au rechargement et `P = 2 500 FCFA` :

| Scénario | Coût par commerçant | Marge indicative si P était mensuel | Opérations couvertes par P |
|---|---:|---:|---:|
| Faible | 96,76 XOF | 2 403,24 XOF | ~1 292 |
| Intermédiaire | 420,30 XOF | 2 079,70 XOF | ~1 190 |
| Élevée | 1 837,48 XOF | 662,52 XOF | ~1 088 |

Ces marges sont **indicatives et non approuvées** : elles supposent une périodicité mensuelle non décidée et excluent les coûts fixes. Elles montrent surtout que le coût IA théorique est très inférieur au tarif envisagé à faible usage, et que l’usage élevé via agrégateur consomme une part bien plus large du tarif.

### 10.4 Coûts non inclus

Hébergement backend et frontend, support et assistance, Meta WhatsApp Cloud, collecte et frais de paiement mobile money, stockage et sauvegarde, sécurité et audit, instrumentation et observabilité, coûts de recette et de tests terrain. Aucune valeur n’est inventée pour ces postes ; ils doivent être documentés avant toute décision de rentabilité définitive.

## 11. Paramètres à valider par le Team Lead

1. Périodicité et nature juridique du montant de 2 500 FCFA.
2. Taux de change XOF/USD à utiliser, ou décision de facturer exclusivement en XOF via RodiumAI.
3. Volumes réels : messages par commerçant et par mois, part vocale, durée des audios, nombre d’extractions et d’analyses.
4. Valeurs numériques des quotas quotidiens, mensuels, globaux, par fournisseur et par fonctionnalité.
5. Seuils d’alerte et comportement exact en cas de dépassement.
6. Seuils de timeouts et budget global d’un tour (`D11`), sans valeur inventée ici.
7. Régime de rétention des transcriptions textuelles, distinct de celui des fichiers audio (`D5`).
8. Règle de bascule explicitement autorisée, le cas échéant, avec permissions, budgets et confidentialité (`D3`).
9. Confirmation du rôle spécialisé d’Anthropic et des conditions de son activation future.
10. Valider la liste d'autorisation des modèles utilisés via RodiumAI et confirmer l'application des sept garde-fous (le rôle de fournisseur d'accès principal est validé).
11. Coûts fixes à intégrer au modèle de rentabilité.
12. Devise de reporting et modalités de rapprochement `cost_estimated` / `cost_confirmed`.

## 12. Données terrain manquantes

Aucune mesure réelle n’est disponible. Statut : **non exécuté** pour les appels fournisseurs facturés, les tests STT/TTS réels, la mesure des coûts et de la latence, et la validation native des langues. Sont absents : volumes d’usage, part vocale réelle, durée des audios, longueur des prompts et réponses, taux de refus et d’erreurs, coûts réels facturés, coûts fixes, disposition à payer, contraintes de paiement, taux de change, rétention effective des transcriptions, comportement des fournisseurs en cas de quota atteint en conditions réelles.

## 13. Plan d’implémentation ultérieur

Aucune implémentation n’est commencée dans cette mission. Le plan ci-dessous est proposé pour une passe ultérieure, sous réserve de validation.

1. **Contrats et invariants** : définir `AIUsage`, les états d’appel (`reserved`, `completed`, `failed_before_call`, `unknown_after_call`) et la clé d’idempotence (`REVUE` §5 P4).
2. **Compteur atomique** : réservation avant appel par commerce, capability, provider et période ; libération ou consommation selon l’issue (`REVUE` §5 P5).
3. **Adaptateur de facturation** : lecture de `usage` ou équivalent par fournisseur ; dashboard ou écart de wallet pour RodiumAI ; aucun tarif codé en dur (`D4`).
4. **Normalisation des erreurs** : `429`, `402`, `403`, refus HTTP 200, timeout et `unknown_after_call` vers un statut interne unique ; suppression des repli automatiques contournant une limite (`D3`).
5. **Configuration** : `AI_MONTHLY_QUOTA_*`, `AI_COST_GUARDRAIL_*`, timeouts et limites, avec valeurs validées par le Team Lead (`D11`).
6. **Observabilité** : champs `D4`, alertes de seuil, agrégation par commerce/fournisseur/fonctionnalité, sans données sensibles ni secrets.
7. **Recette élevée** : intégration progressive par capability, validation par appel réel uniquement après autorisation, statut « non exécuté » tant que l’accès n’existe pas.

## 14. Références et hypothèses

### Références documentaires
- `docs/AUDIT_TECHNIQUE_M5.md` §7, §8, §10, §11, §12 (`D1`-`D12`), §13.
- `docs/AI_IO_ARCHITECTURE.md` §2, §4.1-4.4, §7.3, §8, §9, §10, §12, §13.
- `docs/PLAN_MISSION_M5.md` contraintes globales, lots M5-B et M5-H, validation, critères finaux.
- `docs/REVUE_ET_VALIDATION_M5.md` §10 « Mécanisme minimal », « Unités à suivre », « Mode dégradé », §15, §16.
- `docs/M5_01_ETUDE_FOURNISSEURS_IA.md` et `docs/M5_01_COMPARATIF_COUTS_IA.md` : tarifs officiels du 2026-11-30, formules, hypothèses et scénarios.
- `docs/M5_01_DECISIONS_TECHNIQUES.md` et `docs/M5_02_ARBITRAGE_FOURNISSEURS_IA.md` : recommandations, garde-fous, orientations validées.

### Hypothèses de la présente mission
- Intensités 50 / 200 / 800 opérations par commerçant et par mois, parts vocales 20 / 25 / 30 %, durées 30 / 35 / 40 secondes : **non validées**.
- Formules simplifiées excluant `T_sys`, `T_hist`, `T_schema`, `T_outils`, cache, résidence et erreurs : **non chiffrés faute de mesure**.
- TTS désactivé : décision validée (`D2`).
- Aucune conversion RODI/USD : aucun taux officiel documenté.
- Montant de 2 500 FCFA : **périodicité non définie**.

*Fin du document. Aucun code, aucune configuration, aucune dépendance, aucune migration, aucun secret, aucun appel API facturé, aucun benchmark réel, aucun mock ou résultat simulé présenté comme réel, aucun commit, push, merge ou déploiement n’a été effectué. Aucun document existant n’a été modifié.*
