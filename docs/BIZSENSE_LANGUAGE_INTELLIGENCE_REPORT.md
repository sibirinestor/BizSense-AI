# BizSense AI — Rapport Language Intelligence pré-pilote

**Date :** 2026-12-09
**Branche :** `feat/ai-finalization`
**Périmètre :** amélioration du matching, sans changer modèles, règles financières, confirmation, `business_id`, ni données source.

## 1. Principes appliqués

- Conserver **le message original**. La normalisation (minuscules, accents, espaces, apostrophes, ponctuation, corrections conservatrices) sert uniquement à comprendre / matcher.
- Aucun supprimer accents destructif de données persistées. Noms personnes, produits, commerces ne sont pas corrigés ni renommés.
- Un montant n'est créé que s'il est explicite. Un verbe, une quantité, un contexte ou une expression ambiguë ne permet pas d'inventer `1 000`, `1 000 000`, `0`, date, client, fournisseur, catégorie, paiement.
- Une phrase admettant plusieurs interprétations -> clarification. Une expression inconnue -> pas de conversion certaine.
- Type financier exact : vente, encaissement, remboursement client, créance, dépense, achat stock, paiement fournisseur, transfert interne, retrait, apport. Confusion interdite.
- Corrections = nouvelle version du brouillon ou flux reversal / correction explicite, jamais opération supplémentaire accidentelle.
- Tout aperçu exige confirmation.

## 2. Corpus gelé synthétique

Fichier `backend/app/tests/corpus/ai_finalization/language_intelligence.json`.

| Corpus | Volume | Résultat |
|---|---:|---|
| Paires accentuées / non accentuées | 100 | 100 testées ; matching `_normalize` équivalent |
| Formulations orales et familières synthétiques | 100 | incluses ; scénarios concrets testés séparément ; **pas prétendre 100% extraction sans vérification réelle** |
| Abréviations | 12+ | `svp`, `stp`, `bjr`, `slt`, `ajd`, `pr`, `30k`, `2,5k`, `1m`, `F`, `FCFA`, `ajd`, etc. |
| Ambiguïtés | 13+ | pas d'opération confirmée silencieuse ; clarification ou refus |
| Contextes conversationnels | pending + `Et pour hier` + `Et mes dépenses` + corrections | `expand_followup_query`, pipeline aperçu, correction `25 mille` testés |
| Mina | 0 inventé | `UNAVAILABLE_LOCALES`, corpus vide en attente locuteurs + consentement |
| Éwé | 0 inventé | `UNAVAILABLE_LOCALES`, corpus vide en attente locuteurs + consentement |
| Anglais | fondation existante | non prétendu complet |
| Voix réelle consentie | 0 réel | tests synthétiques backend + web + gateway séparés ; protocole ci-dessous |

**Tests spécifiques :** `backend/app/tests/test_prepilot_language_intelligence.py`, **135 passed**.

**Évaluation pré-changement** dans ce lot : 126 passed + 9 failed ; root causes ciblées puis correction. Échec du test `mille mille` root-causé jusqu'à `_collapse_repeated_words` qui collapsait les mots répétés ; correction + validation syntaxe invalide. Le test `Le client m'a remis...` a révélé faux nom `Remis`, bloqué.

Corpus préexistant Finalization 190 + nouveau Language Intelligence restent.

## 3. Corrections apportées

### Normalisation accent + matching

- Normalisation Unicode NFKD, accents séparés retirés pour matching, accented / unaccented, `e/é/è`, apostrophes, espaces.
- `te._normalize` conservative corrections : `vandu`, `jai`, `remboursment`, `rembourssement`, `remboursm*`, `ajd`, `aujourdhui`, `bjr`, `slt`, `pr`, etc.
- Conservative `remboursement` matching pour fautes `remboursment`, `rembourssement`, `remboursm*`, pas conversion de noms.
- Correspondance diagnostic / business existante avec `[ée]` + matching unaccented vérifiée ; `detect_diagnostic_kind`, `detect_business_topic`.
- `_looks_like_consultation`, conversation context `Et pour hier`, `Et mes dépenses`, `Et mes depenses`, `pour`, `aujourdhui`, `la semaine passee`.
- Source `original`, `raw_excerpt`, `description` non normalisés.

### Expressions orales / commerce

- `J'ai fait 30k...` comme vente quand aucun autre type contradictoire n'apparaît.
- `J'ai pris 3 cartons chez le fournisseur...` comme stock purchase seulement avec explicit purchase source + item.
- `J'ai envoyé l'argent du cash vers le mobile money` comme transfert interne seulement source + destination explicites.
- `Le client m'a remis...` ne produit plus faux `Remis`. Sans nom + repayment reference suffisantes, clarification.
- `m'a remis`, `m'a rendu`, `m'a payé`, `m'a réglé`, `a remboursé`, `a payé sa dette`, `sa créance`, `devait`, `me doit`, `sur sa dette`, `pour sa dette`, `pour ce qu'il me devait` contexts vérifiés lorsqu'ils existent.
- `Il a complété...`, `Il a complété les...`, `completé`, `rempli`, `récupéré`, `encaissé`, `payé`, `acheté`, `trésorerie`, `crédit`, `échéance`, `bénéfice` accent-insensitive.
- Retours, remboursements, créances, ventes à crédit restent distincts.

### Numérique / correction

- Conservation des corrections `montant 1,5 million`, `montant 2,5k`, `montant vingt mille`, `Pas 25 000 mais 30 000`, `Non, c'était 25 mille`, `Je voulais dire...`.
- `1m` intentionnellement **non converti** en `1 000` ou `1 000 000`.
- `mille mille`, `million million`, `milliard milliard`, `cent cent`, `mille`, `million` confusion invalide ; `_collapse_repeated_words` ne collapse plus mots répétés monétaires / échelle / chiffres contre règle de hésitation `trois trois`.
- Rejet `demain`, dates invalides, montants `0`, négatifs, multi-montants ambigu, prix unitaire vs total `price_ambiguous`.
- `j'ai vendu 5 mille ou 6 mille` -> clarification, jamais choix silencieux.
- `J'ai encaissé mais argent pas arrivé` ne confond pas encaissement client et transfert mobile / arrivée compte si non explicite.
- `Le bénéfice n'est pas bon`, `La caisse ne correspond pas` -> diagnostic / clarification, pas fausse transaction.

## 4. Langue / accents / expression togolaise

**Lomé / Togo :** le pilote cible Lomé, FCFA, `Africa/Lome`. Français reste langue pleine.

**Expressions locales :** aucun dictionnaire Mina/Éwé inventé. `UNAVAILABLE_LOCALES`, `RECOGNIZED_LOCALES`, `VALIDATED_LOCALES={fr}`. Corpus `multilingual_preparation` vide pour `mina`, `ewe`.

**Protocole pour expression réelle :**
- recueillir formulations avec consentement explicite ; pas données personnelles sans consentement.
- code anonymisé P__ ; expression + accented/unaccented + transcription + traduction + intention + opération + entités + ambiguïté + source + validateur locuteur + version + confiance.
- relecture native speakers + validation métier + séparation expressions commerce vs expressions personnelles.
- synonyme ajouté seulement si vérifié ; jamais conversion approximative d'un mot métier similaire.

**Mixed French + local language :** préparation only ; pas validation sans corpus + STT test + réponse en langue appropriée. `_parse_language_selection`, `Mina`, `Éwé`, `English`, `French` preference existe mais `UNAVAILABLE`.

## 5. Vocal et accents régionaux

Pipeline `audio -> transcription -> langue -> extraction -> validation -> confirmation -> backend`, voix + WhatsApp + web + voice testés synthétiques.

Tests projet `test_voice*`, `test_phase3_task4_voice_transcription`, `test_phase_h_voice_assistant_finalization`, web voice tests + frontend speech + gateway voice + tests voice. Confirmation non contournée, `1`, `2`, `3`, corrections, idempotence, no double write.

**Pas mesuré sans enregistrements volontaires consentis** : bruit ambiant, débit, accent togolais, prononciation `mille`, `million`, `FCFA`, noms propres, produits, messages longs, Mina/Éwé, WER, taux transcription montant / intentions, correction humaine, production.

**Protocole terrain** : accents régionaux testés séparément des accents écrits ; échantillons vocaux synthétiques + volontaires ; relecture transcription ; référence exacte si disponible ; métriques `WER`, amount accuracy, intent accuracy, proper noun accuracy, clarification, correction, latence ; politique audio `docs/pilot-lome-10-15/DATA_POLICY.md`, `docs/AI_IO_ARCHITECTURE.md`, `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md`, `docs/M5_09_REVUE_OPERATIONNELLE_CORPUS.md`. Suppression audio selon provider + retention confirmée avant pilote.

## 6. Seuils et limites

- Seuils repo conservés : montants ≥95%, multi ≥90%, global ≥90%, diagnostic traçabilité 100%, zéro invented, zéro unconfirmed, zéro leak.
- Mesures actuelles **synthetic**, pas pilote réel.
- Le test `test_accented_and_unaccented_matching_layer_is_equivalent` prouve matching layer, pas accuracy STT.
- Le test `test_oral...` prouve scénarios explicites sélectionnés, pas toutes expressions togolaises.
- **Ambiguïté honnête** reste préférable à une conversion.
- D1/D4/D5 non touchés.
- Fuite inter-commerce, écriture non confirmée, montant faux confirmé = bloque pilote.

## 7. Validation

- Backend complet : **1693 passed, 19 skipped, 0 failed** (2872 warnings, ~516s).
- Language file : **135 passed**.
- Frontend : **277 passed** + `npm run build`.
- WhatsApp gateway : **37 passed** + typecheck. *(Lancement initial impossible `ERR_MODULE_NOT_FOUND` + `tsc not found`, résolu par `npm ci`, pas modification production.)*
- `git diff --check`.
- Modèles inchangés.
