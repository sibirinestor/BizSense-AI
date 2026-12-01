# M5-0.1 — Comparatif des coûts IA

**Date :** 30 novembre 2026  
**Statut :** phase de conception. Aucune facturation réelle, aucun appel facturé, aucune implémentation.  
**Règle :** tous les prix ci-dessous sont des **tarifs officiels publics datés du 2026-11-30**, repris de `docs/M5_01_ETUDE_FOURNISSEURS_IA.md`. Aucun prix, taux de change, volume ou coût n’est inventé. Les volumes utilisés dans les scénarios sont des **hypothèses de dimensionnement explicitement non validées**, à remplacer par les valeurs du Team Lead. Anthropic Claude Haiku 5.5 est ajouté comme **candidat** ; aucun STT ni TTS ne lui est attribué faute de documentation officielle spécifique.

> **Mise à jour M5-0.8.** Le Team Lead a validé RodiumAI comme fournisseur d'accès IA principal (M5-0.7). Les scénarios de fournisseurs directs décrits dans ce document sont des **références historiques d'étude** : ils ne constituent pas des alternatives activables sans décision explicite. Anthropic conserve son rôle spécialisé confirmé. La distinction s'applique : fournisseur d'accès = RodiumAI ; éditeur du modèle = Google/OpenAI/Anthropic/Mistral ; identifiant exact = valeur du catalogue RodiumAI ; fonctionnalité = capability. Les tarifs officiels datés restent valides comme référence historique : aucun tarif n'est modifié et aucune conversion RODI/USD n'est inventée. Les scénarios de coût doivent être relus avec le fournisseur d'accès RodiumAI avant toute décision budgétaire.

## 1. Méthode de chiffrage

### 1.1 Ce qui est une donnée officielle

| Capacité | Fournisseur | Unité officielle | Tarif officiel au 2026-11-30 | Source |
|---|---|---|---|---|
| LLM | Gemini `gemini-3.8-flash` | USD / M tokens | 0,75 entrée / 3,75 sortie, puis 1,50 / 7,50 dès 2027-01-01 | `[G2]` |
| LLM | Gemini `gemini-3.5-flash-lite` | USD / M tokens | 0,30 / 2,50 | `[G2]` |
| LLM | OpenAI `gpt-4o-mini` | USD / M tokens | 0,15 / 0,60 | `[O3]` |
| LLM | OpenAI `gpt-6-luna` | USD / M tokens | 0,10 / 0,50 | `[O3]` |
| LLM | Mistral Small 4 | USD / M tokens | 0,15 / 0,60 (doc technique) | `[M11]` |
| LLM | Mistral Large 4 | USD / M tokens | 0,70 / 2,10 (doc technique) ; FAQ : 0,50 / 1,50 | `[M11][M3]` |
| LLM | Anthropic `claude-haiku-5-5`, prompt ≤ 100 K | USD / M tokens | 0,10 entrée / 0,50 sortie | `[H2]` |
| LLM | Anthropic `claude-haiku-5-5`, prompt > 100 K | USD / M tokens | 0,50 entrée / 2,50 sortie | `[H2]` |
| Cache Anthropic | `claude-haiku-5-5`, prompt ≤ 100 K | USD / M tokens | 0,125 write 5 min / 0,20 write 1 h / 0,01 read | `[H2]` |
| Batch Anthropic | `claude-haiku-5-5`, prompt ≤ 100 K | USD / M tokens | 0,05 entrée / 0,25 sortie | `[H2]` |
| LLM via Rodium | `google/gemini-3.8-flash` | RODI / M tokens | 578,6 / 2 892,7 / 57,9 cache | `[R27]` |
| LLM via Rodium | `openai/gpt-4o` | RODI / M tokens | 1 928,5 / 7 713,8 / 964,3 cache | `[R27]` |
| STT | Gemini `gemini-3.5-transcribe` | USD / minute blendé | ~0,005 | `[G2][G6]` |
| STT | OpenAI `gpt-transcribe` | USD / minute | 0,0045 | `[O3][O7]` |
| STT | Mistral `voxtral-mini-transcribe-3-0` | USD / minute | 0,0035 | `[M11]` |
| STT via Rodium | `openai/gpt-transcribe` | RODI / minute | 3,5 | `[R27][R31]` |
| STT via Rodium | `openai/gpt-4o-transcribe-diarize` | RODI / minute | 4,7 | `[R27]` |
| TTS | Gemini `gemini-3.8-flash-tts` | USD / 10 s audio | ~0,00225, puis ~0,0045 dès 2027-01-01 | `[G9][G11]` |
| TTS | OpenAI `tts-1` | USD / M caractères | 15 | `[O3]` |
| TTS | Mistral `voxtral-mini-tts-3-0` | USD / M caractères | 13 | `[M11]` |
| TTS via Rodium | `xai/tts`, `qwen/qwen3-tts-1-7b-*` | RODI / 1 000 caractères | 11,6 | `[R27][R32]` |
| TTS via Rodium | `minimax/speech-2-8` | RODI / 1 000 caractères | 77,2 | `[R27][R32]` |

### 1.2 Règles applicables au chiffrage

- **RODI :** 1 RODI = 1 XOF au rechargement, portefeuille prépayé, recharge minimale 500 RODI `[R13][R14]`. Aucun taux de conversion XOF vers USD ou EUR n’est documenté dans les sources consultées : **les montants RODI et USD ne sont donc pas convertis ni additionnés** dans ce document.
- Les tarifs RodiumAI sont **dynamiques** : le guide demande explicitement de les lire depuis `GET /v1/models` plutôt que de les figer `[R13]`. Les valeurs ci-dessus sont un instantané du 2026-11-30.
- Deux grilles Gemini changent le 2026-12-01 et le 2027-01-01 `[G2]` ; les modèles audio OpenAI `tts-1`/`gpt-4o-mini-tts` sont retirés le 2027-01-06 et `whisper-1`/`gpt-4o-transcribe` le 2027-02-26 `[O6][O8]`. Tout chiffrage doit porter la date de grille applicable.
- La marge RodiumAI est décrite de deux manières incompatibles dans ses propres sources (5,5 % sur requête réussie vs buffer FX de 3 % inclus) `[R13][R14]`. Aucun pourcentage maison n’est appliqué ici.
- Conformément à `D4`, les coûts réels devront être calculés à partir des données disponibles auprès des fournisseurs. Pour RodiumAI, `usage` ne contient pas de montant : il faut utiliser le dashboard ou l’écart de `GET /v1/wallet` `[R13]`.
- **Anthropic :** le seuil de 100 K porte sur la longueur du **prompt**, cache reads et writes inclus ; chaque requête est tarifée séparément et le prix de sortie dépend du prompt, pas de la sortie. Aucun tarif dégressif sur le contexte 1 M. La résidence `inference_geo: "us"` applique un multiplicateur ×1,1 sur toutes les catégories `[H2]`. Le tool use injecte un system prompt de 286 ou 406 tokens facturés, et les structured outputs injectent un prompt supplémentaire facturé `[H2][H3]`. Le tokenizer est environ 30 % plus gourmand que Haiku 4.5 : les estimations issues d’autres modèles ne sont pas transposables `[H1][H4]`. Le cache read ne compte pas dans l’ITPM mais est facturé `[H5]`. Les refus `bio`, `frontier_llm` et `reasoning_extraction` sont facturés avant sortie, et Haiku 5.5 n’a pas de fallback credit `[H8]`. Aucun tarif n’est codé en dur.

### 1.3 Hypothèses de dimensionnement (à valider par le Team Lead)

Ces valeurs **ne proviennent d’aucune mesure** et ne sont pas des prévisions. Elles servent uniquement à rendre le modèle de calcul lisible et doivent être remplacées par les paramètres réels avant décision.

| Paramètre | Valeur illustrative | Statut |
|---|---|---|
| Tokens d’entrée par opération texte | 1 200 | Hypothèse non validée |
| Tokens de sortie par opération | 300 | Hypothèse non validée |
| Tokens d’entrée supplémentaires après transcription | 200 | Hypothèse non validée |
| Durée moyenne d’un vocal | 30 s / 35 s / 40 s selon scénario | Hypothèse non validée |
| Caractères par réponse vocalisée | 400 | Hypothèse non validée |
| Part des opérations vocales | 20 % / 25 % / 30 % | Hypothèse non validée |
| TTS activé | Non au lancement (`D2`) ; chiffré à titre optionnel | Décision validée pour le lancement |

Formules utilisées :

```text
Cout_LLM_textuel = N_ops_texte * (tokens_in/1e6 * prix_in + tokens_out/1e6 * prix_out)
Cout_LLM_vocal   = N_ops_vocal * ((tokens_in + tokens_transcription)/1e6 * prix_in
                                  + tokens_out/1e6 * prix_out)
Cout_STT         = N_ops_vocal * duree_minutes * prix_minute
Cout_TTS         = N_reponses_vocalisees * caracteres * prix_par_caractere
Cout_total       = Cout_LLM_textuel + Cout_LLM_vocal + Cout_STT + Cout_TTS_optionnel
Cout_par_operation = Cout_total / (N_ops_texte + N_ops_vocal)
```

Le coût d’un appel au routeur `rodiumai/smart`, s’il était utilisé, s’ajouterait au prix du modèle routeur et à ses limites de débit `[R8]`. Conformément à la recommandation technique, les alias intelligents sont interdits en M5, donc ce coût n’est pas retenu dans les scénarios.

Formule Anthropic, valable uniquement pour les prompts ≤ 100 K (cas des scénarios ci-dessous) :

```text
Cout_LLM_Haiku = N_ops * (tokens_in/1e6 * 0,10 + tokens_out/1e6 * 0,50)
```

Les tokens supplémentaires du system prompt injecté par structured outputs ne sont **pas chiffrés ici**, faute de valeur officielle pour Haiku 5.5 : ils sont signalés comme coût additionnel à mesurer en recette réelle (`D4`). Aucun STT ni TTS n’étant documenté pour ce modèle, les configurations Anthropic ci-dessous sont **hybrides** : LLM Haiku 5.5 et STT Gemini, avec TTS désactivé.

## 2. Scénario 1 : petit volume (prototype et premiers commerçants)

**Hypothèses de volume non validées :** 10 commerçants, 200 opérations par commerçant et par mois, soit 2 000 opérations/mois ; 20 % vocales (400), 1 600 textuelles ; vocal de 30 s ; TTS non activé.

### Configuration directe Gemini (USD)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte | 1 600 × (1 200×0,75 + 300×3,75)/1e6 | 3,24 USD |
| LLM vocal | 400 × (1 400×0,75 + 300×3,75)/1e6 | 0,87 USD |
| STT | 400 × 0,5 min × 0,005 | 1,00 USD |
| TTS optionnel | 400 × ~0,0045 / 20 s | 1,80 USD |
| **Total sans TTS** | | **5,11 USD** |
| **Total avec TTS** | | **6,91 USD** |
| **Coût par opération sans TTS** | 5,11 / 2 000 | **0,00256 USD** |
| **Coût par opération avec TTS** | 6,91 / 2 000 | **0,00346 USD** |

### Configuration via RodiumAI (RODI, sans conversion)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte | 1 600 × (1 200×578,6 + 300×2 892,7)/1e6 | 2 499 RODI |
| LLM vocal | 400 × (1 400×578,6 + 300×2 892,7)/1e6 | 671 RODI |
| STT (`openai/gpt-transcribe`) | 400 × 0,5 × 3,5 | 700 RODI |
| TTS optionnel (`xai/tts`) | 400 × 400 × 11,6/1 000 | 1 856 RODI |
| **Total sans TTS** | | **3 870 RODI** |
| **Total avec TTS** | | **5 726 RODI** |
| **Coût par opération sans TTS** | | **1,935 RODI** |

### Configuration hybride Anthropic Haiku 5.5 + STT Gemini (USD)

Aucun STT ni TTS n’étant documenté pour `claude-haiku-5-5`, seul le LLM est remplacé. Les prompts restent sous le seuil de 100 K, donc le tarif de base s’applique.

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte Haiku | 1 600 × (1 200×0,10 + 300×0,50)/1e6 | 0,43 USD |
| LLM vocal Haiku | 400 × (1 400×0,10 + 300×0,50)/1e6 | 0,12 USD |
| STT Gemini (inchangé) | 400 × 0,5 min × 0,005 | 1,00 USD |
| **Total sans TTS** | | **1,55 USD** |
| **Coût par opération sans TTS** | 1,55 / 2 000 | **0,00077 USD** |
| Coût additionnel non chiffré | prompt injecté par structured outputs, cache, tool use, ×1,1 si `inference_geo: "us"` | à mesurer en recette réelle |

## 3. Scénario 2 : volume intermédiaire (premiers clients actifs)

**Hypothèses de volume non validées :** 100 commerçants, 500 opérations par commerçant et par mois, soit 50 000 opérations/mois ; 25 % vocales (12 500), 37 500 textuelles ; vocal de 35 s ; TTS non activé.

### Configuration directe Gemini (USD)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte | 37 500 × (1 200×0,75 + 300×3,75)/1e6 | 75,90 USD |
| LLM vocal | 12 500 × (1 400×0,75 + 300×3,75)/1e6 | 27,20 USD |
| STT | 12 500 × 0,583 × 0,005 | 36,50 USD |
| TTS optionnel | 12 500 × ~0,0045 / 20 s | 56,30 USD |
| **Total sans TTS** | | **139,60 USD** |
| **Total avec TTS** | | **195,90 USD** |
| **Coût par opération sans TTS** | | **0,00279 USD** |
| **Coût par opération avec TTS** | | **0,00392 USD** |

### Configuration via RodiumAI (RODI)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte | 37 500 × (1 200×578,6 + 300×2 892,7)/1e6 | 58 580 RODI |
| LLM vocal | 12 500 × (1 400×578,6 + 300×2 892,7)/1e6 | 20 970 RODI |
| STT | 12 500 × 0,583 × 3,5 | 25 520 RODI |
| TTS optionnel | 12 500 × 400 × 11,6/1 000 | 58 000 RODI |
| **Total sans TTS** | | **105 070 RODI** |
| **Total avec TTS** | | **163 070 RODI** |
| **Coût par opération sans TTS** | | **2,10 RODI** |

### Configuration hybride Anthropic Haiku 5.5 + STT Gemini (USD)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte Haiku | 37 500 × (1 200×0,10 + 300×0,50)/1e6 | 10,10 USD |
| LLM vocal Haiku | 12 500 × (1 400×0,10 + 300×0,50)/1e6 | 3,60 USD |
| STT Gemini (inchangé) | 12 500 × 0,583 × 0,005 | 36,50 USD |
| **Total sans TTS** | | **50,20 USD** |
| **Coût par opération sans TTS** | 50,20 / 50 000 | **0,00100 USD** |
| Coût additionnel non chiffré | prompt injecté par structured outputs, cache, tool use, ×1,1 si `inference_geo: "us"` | à mesurer en recette réelle |

**Erratum (M5-0.6).** La version initiale de ce scénario indiquait « 100 commerçants, 500 opérations par commerçant et par mois, soit 5 000 opérations/mois ». Le produit correct est 50 000. L’erreur venait d’un facteur 10 omis sur le volume total, alors que les formules utilisaient 1 250 opérations vocales et 3 750 textuelles. Après correction, les volumes sont 12 500 vocales et 37 500 textuelles ; tous les postes et totaux sont multipliés par 10 (13,96 → 139,60 USD ; 10 507 → 105 070 RODI ; 5,02 → 50,20 USD). Le coût par opération reste inchangé car le numérateur et le dénominateur ont été multipliés par le même facteur. Les scénarios 1 et 3, ainsi que les tarifs officiels du 2026-11-30, ne sont pas modifiés. Aucun taux de change n’est inventé.

## 4. Scénario 3 : volume élevé (croissance)

**Hypothèses de volume non validées :** 1 000 commerçants, 800 opérations par commerçant et par mois, soit 800 000 opérations/mois ; 30 % vocales (240 000), 560 000 textuelles ; vocal de 40 s ; TTS non activé.

### Configuration directe Gemini (USD)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte | 560 000 × (1 200×0,75 + 300×3,75)/1e6 | 1 134,00 USD |
| LLM vocal | 240 000 × (1 400×0,75 + 300×3,75)/1e6 | 522,00 USD |
| STT | 240 000 × 0,667 × 0,005 | 800,00 USD |
| TTS optionnel | 240 000 × ~0,0045 / 20 s | 1 080,00 USD |
| **Total sans TTS** | | **2 456,00 USD** |
| **Total avec TTS** | | **3 536,00 USD** |
| **Coût par opération sans TTS** | | **0,00307 USD** |
| **Coût par opération avec TTS** | | **0,00442 USD** |

### Configuration via RodiumAI (RODI)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte | 560 000 × (1 200×578,6 + 300×2 892,7)/1e6 | 874 793 RODI |
| LLM vocal | 240 000 × (1 400×578,6 + 300×2 892,7)/1e6 | 402 684 RODI |
| STT | 240 000 × 0,667 × 3,5 | 560 000 RODI |
| TTS optionnel | 240 000 × 400 × 11,6/1 000 | 1 113 600 RODI |
| **Total sans TTS** | | **1 837 477 RODI** |
| **Total avec TTS** | | **2 951 077 RODI** |
| **Coût par opération sans TTS** | | **2,297 RODI** |

### Configuration hybride Anthropic Haiku 5.5 + STT Gemini (USD)

| Poste | Calcul | Coût mensuel |
|---|---|---:|
| LLM texte Haiku | 560 000 × (1 200×0,10 + 300×0,50)/1e6 | 151,20 USD |
| LLM vocal Haiku | 240 000 × (1 400×0,10 + 300×0,50)/1e6 | 69,60 USD |
| STT Gemini (inchangé) | 240 000 × 0,667 × 0,005 | 800,00 USD |
| **Total sans TTS** | | **1 020,80 USD** |
| **Coût par opération sans TTS** | 1 020,80 / 800 000 | **0,00128 USD** |
| Coût additionnel non chiffré | prompt injecté par structured outputs, cache, tool use, ×1,1 si `inference_geo: "us"` | à mesurer en recette réelle |

## 5. lecture et sensibilité

- Le poste dominant est le **LLM**, suivi du **STT** dès que la part vocale augmente. Le TTS, bien qu’optionnel au lancement, pèserait environ 26 à 31 % du coût total s’il était activé sur toutes les réponses vocales (1,80 / 6,91 ; 56,30 / 195,90 ; 1 080 / 3 536).
- Le passage de la grille Gemini au 2027-01-01 **double le prix d’entrée et de sortie** de `gemini-3.8-flash` : les scénarios ci-dessus deviennent alors ~2× plus chers pour le LLM. Le passage du 2026-12-01 double également `gemini-4-carbon` et `gemini-4-argon` `[G2]`.
- RodiumAI facture à la réservation (`hold`) puis règle sur l’usage réel, avec arrondi au 0,1 RODI supérieur par compartiment `[R13]`. Un dépassement de quota mensuel de clé donne `403 api_key_quota_exceeded` avec léger dépassement possible sous concurrence `[R18]`.
- Les coûts ci-dessus supposent un seul appel LLM par opération. Toute clarification, reformulation ou analyse supplémentaire augmente le coût réel et doit être tracée séparément (`D4`).
- **Claude Haiku 5.5** affiche le tarif de base le plus bas de ce comparatif (0,10 / 0,50 USD par million pour un prompt ≤ 100 K). Sur les hypothèses non validées retenues, le **LLM seul** passe de 4,11 USD (3,24 + 0,87) à 0,55 USD par mois au petit volume, tandis que le **total avec STT** passe de 5,11 USD à 1,55 USD ; au volume élevé, le total passe de 2 456 USD à 1 020,80 USD une fois le STT Gemini conservé. Ce résultat est **théorique** : le tokenizer environ 30 % plus gourmand, le prompt injecté par structured outputs, le multiplicateur de résidence éventuel et l’absence de mesure française peuvent le dégrader. Il ne justifie aucune sélection sans validation du Team Lead.
- Haiku 5.5 ne couvre pas le STT ni le TTS : toute configuration avec ce modèle reste hybride, ce qui ajoute un second contrat et un second fournisseur à tracer (`D4`).

## 6. Ce que ces chiffres ne sont pas

- Ce ne sont **pas des prévisions financières** : les volumes et les tokens sont des hypothèses de dimensionnement non validées.
- Ce ne sont **pas des coûts mesurés** : aucun appel facturé n’a été effectué, conformément aux contraintes de la mission.
- Ce ne sont **pas des tarifs négociés** : seuls les tarifs publics officiels du 2026-11-30 sont utilisés, avec les contradictions signalées (Mistral FAQ vs doc, marge RodiumAI 5,5 % vs 3 %).
- Aucune conversion RODI/XOF vers USD ou EUR n’est effectuée, faute de taux officiel documenté. Le Team Lead devra fournir ou valider le taux utilisé pour toute comparaison monétaire directe.

Avant validation finale, le Team Lead doit fournir : nombre de commerçants cible, nombre d’opérations par commerçant et par mois, part réelle des vocaux, durée moyenne des vocaux, et grille tarifaire applicable à la date de démarrage. Ces valeurs remplaceront les hypothèses ci-dessus dans une version révisée du présent document.
