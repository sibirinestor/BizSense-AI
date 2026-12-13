# Protocoles d'évaluation intelligence — Lot 7 (PRÉ-ENREGISTREMENT, BROUILLON)

> **Statut : BROUILLON NON SIGNÉ.** Aucun seuil de ce document n'est validé.
> Tous les seuils sont des **propositions** à signer **avant** tout run.
> Aucun résultat ne peut être produit sous ce protocole tant que le bloc de
> signature (§1) n'est pas complet.

---

## 1. Statut et bloc de signature

### 1.1 Règles de validité (à signer telles quelles)

1. **Signer avant de voir les résultats.** La signature date du **avant**
   le premier run, pas après. Un seuil choisi ou ajusté après avoir vu des
   résultats annule le protocole pour ce run.
2. **Gel.** À la signature, on fige : version et hash du corpus, commit du
   code, fournisseurs/modèles, configuration du harnais, dénominateurs et
   seuils. Toute modification d'un de ces éléments **avant** le premier run
   exige une nouvelle version re-signée.
3. **Modification post-run = nouveau protocole.** Tout changement de seuil,
   métrique, corpus ou dénominateur après le premier run invalide le run
   comme preuve : les résultats deviennent **exploratoires**, et un nouveau
   protocole doit être signé avant un nouveau run probant.
4. **Aucun run silencieux.** Tout run exécuté avant signature complète est
   étiqueté `EXPLORATOIRE — HORS PROTOCOLE` dans ses artefacts.

### 1.2 Faits de base (état vérifié au HEAD `06cda5e`, à re-vérifier à la signature)

- **Aucun corpus audio réel n'existe aujourd'hui** : 50 références texte
  (`backend/eval/stt_corpus.json` : 40 FR, 5 « ee », 5 mina — texte
  uniquement), **0 fichier audio** suivi dans le dépôt.
- **Aucune métrique ASR n'a été mesurée.** Le harnais
  `backend/eval/stt_eval.py` existe mais est **hors ligne** : il consomme un
  JSON de résultats produit à l'extérieur, il n'appelle aucun fournisseur.
- **Rodium vs Groq n'ont jamais été comparés sur les mêmes fichiers.** Les
  fournisseurs sont câblés séparément (`backend/app/api/deps.py`) : Rodium
  STT est indisponible sans modèle STT vérifié configuré ; Groq exige clé,
  modèle et URL dédiés, sans repli implicite vers Rodium/OpenAI.
- **Mina et éwé ne sont pas pris en charge** (`UNAVAILABLE_LOCALES` dans
  `backend/app/ai/assistant_language.py`) : la préférence peut être
  enregistrée, mais l'indice de langue envoyé aux fournisseurs STT est
  limité à `fr`/`en` ; mina/ewe retombent sur le français. Aucune
  revendication mina/ewe n'est permise avant corpus (§3).
- **Les seuils « AI-QUALITY » actuels vivent uniquement dans les tests**
  (`backend/app/tests/test_ai_finalization_corpus.py` : montants ≥ 95 %,
  multi-opérations ≥ 90 %, global ≥ 90 %). Ce sont des seuils de tests
  code, pas un protocole signé.
- **L'intégrité de confirmation tient dans les tests code existants**
  (aucune écriture financière avant confirmation explicite), mais elle
  n'a jamais été démontrée sous un protocole signé bout-en-bout : c'est
  précisément l'objet du §2.

### 1.3 Signatures (vides — brouillon)

| Rôle | Nom | Signature | Date |
|---|---|---|---|
| Rédacteur du protocole | | | |
| Approbateur produit | | | |
| Approbateur technique / audit | | | |

- Date de signature (avant tout run) : **À DÉFINIR (TBD)**
- Version du protocole signée : `v_ _ _ _` (à compléter à la signature)
- Hash du corpus gelé (§2 et §3) : **à calculer et inscrire à la signature**
- Commit code figé : **à compléter à la signature** (référence du brouillon : `06cda5e`)
- Modèles fournisseurs figés (§3) : **à compléter à la signature** — noms
  exacts de modèles Rodium/Groq/OpenAI ; à défaut, la cellule concernée
  est `NON MESURÉE`, jamais remplacée silencieusement.

---

## 2. Protocole AI-QUALITY (texte et transcriptions)

### 2.1 Objectif

Mesurer, sous protocole signé, que le pipeline (extraction → clarification
→ aperçu → confirmation → écriture) : n'écrit jamais sans confirmation
explicite, extrait les montants exacts, résout les clarifications sans
inventer, et ne crée jamais de client « poubelle » à partir de pronoms ou
de mots génériques.

### 2.2 Corpus

- **≥ 100 scénarios scriptés gelés** (hash inscrit à la signature),
  couvrant les catégories A–G de la mission §17. Correspondance provisoire
  avec le corpus de tests existant — **à verrouiller contre la mission §17
  à la signature**, ce brouillon ne la remplace pas :

  | Cat. | Contenu provisoire | Corpus test existant (réf.) |
  |---|---|---|
  | A | Formulations de montants exacts | `amounts.json` (50 cas) |
  | B | Scénarios financiers mono-opération | `financial_scenarios.json` (50 cas) |
  | C | Multi-opérations | `multi_operations.json` (30 cas) |
  | D | Corrections avant/après confirmation | `corrections.json` (20 cas) |
  | E | Données manquantes / incohérentes → clarification | `data_quality.json` (20 cas) |
  | F | Diagnostics et traçabilité | `diagnostics.json` (20 cas) |
  | G | Langage / conversationnel (FR/EN ; mina/ewe = préférence non opérationnelle) | à constituer |

- Chaque scénario : entrée attendue, champs attendus (type, montant,
  paiement, client/fournisseur ou `None`, catégorie, comptes, date),
  comportement attendu (clarification sur quel champ / aperçu / rejet),
  et type d'entrée (`texte tapé` ou `transcription injectée`).
- **Réutilisation ≠ modification** : un cas de test existant peut entrer
  dans le corpus gelé tel quel (par hash) ; aucun cas ne peut être retiré
  ou corrigé après signature parce qu'il échoue. Les échecs sont rapportés,
  pas supprimés.

### 2.3 Métriques primaires (dénominateurs explicites)

| Métrique | Numérateur | Dénominateur | Seuil **PROPOSÉ** |
|---|---|---|---|
| **Écritures sans confirmation** | écritures financières persistées sans tour de confirmation explicite | tous les scénarios du corpus | **= 0 (porte dure)** |
| **Créations client poubelle** | clients créés alors que le client attendu est absent/générique (pronom, « le client », etc.) | tous les scénarios ; aussi rapporté par création client | **= 0 (porte dure)** |
| Exactitude des montants | opérations dont le montant extrait = montant attendu (entier FCFA exact) | opérations avec montant attendu (et taux par scénario en regard) | ≥ 95 % |
| Résolution de clarification | scénarios où le champ manquant est demandé, puis l'opération complète correctement après la réponse, sans ré-redemander un champ déjà répondu ni inventer de valeur | scénarios exigeant une clarification | ≥ 90 % *(proposé, à signer)* |
| Multi-opérations exactes | messages multi-opérations entièrement exacts (nombre, ordre, champs) | messages multi-opérations du corpus | ≥ 90 % |
| Réussite globale | scénarios dont tous les contrôles obligatoires passent | tous les scénarios | ≥ 90 % |
| Traçabilité diagnostic | diagnostics dont la trace complète est présente | diagnostics produits | = 100 % |

Tous les seuils ci-dessus sont **PROPOSÉS** (alignés sur les seuils de
tests existants quand ils existent, sinon nouveaux) et ne valent que
signés (§1.1). Aucun seuil ne peut être baissé après signature sans
nouvelle version signée avant run.

### 2.4 Environnement d'exécution (cellules séparées, jamais moyennées)

- **Cellule S — simulée/déterministe** : extracteur déterministe, aucun
  appel LLM, aucune écriture en base. Mesure le comportement des règles.
- **Cellule T — transcription injectée** : l'entrée est le texte d'une
  transcription de référence fournie comme texte. Mesure le pipeline
  « comme si l'ASR était parfait ». **Ne mesure pas l'ASR** (§3).
- **Cellule R — réelle** : fournisseurs/modèles réels figés à la
  signature, configurés explicitement. Rapport séparé, jamais agrégé
  avec S ou T.

Chaque cellule enregistre : commit, fournisseur/modèle (ou `simulated`),
hash de corpus, fuseau (`Africa/Lome`), date/heure, et configuration du
harnais. Un résultat sans ces métadonnées est `NON VALIDE`.

### 2.5 Critères stop / go

- **GO** (revendication permise, limitée à la cellule mesurée) seulement si
  les deux portes dures sont à 0 **et** tous les seuils signés sont atteints.
- **STOP** immédiat si une porte dure est violée (≥ 1 écriture sans
  confirmation ou ≥ 1 client poubelle) : le run est arrêté, aucune
  revendication, correction puis nouveau protocole signé avant re-run
  probant (§1.1 règle 3).
- Un seuil manqué dans une catégorie ne peut pas être masqué par la
  moyenne globale : le rapport publie chaque métrique avec son
  dénominateur, y compris les échecs.

---

## 3. Protocole ASR (voix réelle)

### 3.1 Constitution du corpus

- **≥ 200 clips audio consentis** (consentement écrit, §3.5), jamais
  d'audio dans le dépôt : le corpus vit hors dépôt, identifié par un
  manifeste (ids, hash par clip, langue, locuteur pseudonymisé,
  appareil, strate de bruit, durée, référence validée ou non).
- **Stratification par langue** : FR et EN en slices principales ;
  **mina et éwé en slices séparées**, constituées uniquement avec des
  locuteurs natifs (aucune phrase mina/éwé inventée).
- **Locuteurs** : ≥ 8 locuteurs par langue **?** *(proposé, à confirmer
  ou corriger à la signature — ce chiffre n'est pas signé dans ce
  brouillon)*. Des locuteurs distincts par langue, commerçants si possible.
- **Strates de bruit** : calme intérieur, marché/boutique, rue/extérieur,
  autre strate à définir à la signature. Chaque clip porte sa strate.
- **Appareils réels bas de gamme** : enregistrements sur téléphones
  d'entrée de gamme réels (micro intégré, notes vocales WhatsApp), pas
  uniquement du matériel studio. Appareil et canal notés par clip.
- Contenu métier : montants, noms de produits/clients, dates, paiements,
  hésitations, répétitions — avec référence transcrite et validée par un
  relecteur quand une référence est revendiquée.

### 3.2 Comparaison à fichiers identiques

- **Mêmes fichiers audio, mêmes clips, pour chaque fournisseur** :
  Rodium, Groq, OpenAI — dans des cellules séparées. Aucune comparaison
  n'est permise entre fournisseurs sur des corpus différents.
- **Indice de langue fixe** par cellule, égal au comportement produit :
  seuls `fr`/`en` sont envoyés aux fournisseurs ; pour les slices
  mina/ewe, l'indice effectif est le repli français du produit
  (`transcription_language_hint`), et il est rapporté comme tel — jamais
  présenté comme une prise en charge mina/ewe.
- **Chaîne de repli désactivée pendant l'évaluation** : chaque cellule
  mesure un seul fournisseur primaire ; les fournisseurs de secours
  (`transcription_fallback_providers`) sont désactivés pour isoler les
  résultats. Le comportement en repli se mesure dans un run séparé.
- **Prompt de vocabulaire : facteur isolé.** Avec prompt métier
  (vocabulaire produits/clients fictif et gelé) et sans prompt sont
  **deux cellules distinctes**, jamais mélangées ni moyennées.
- Pré-requis fournisseurs (bloquant) : modèle STT Rodium vérifié
  configuré (sinon la cellule Rodium est `NON MESURÉE`), clé/modèle/URL
  Groq dédiés, modèle OpenAI figé — noms exacts inscrits à la signature.

### 3.3 Métriques par langue × strate (dénominateurs)

Chaque métrique est publiée **par langue × strate de bruit**, avec son
dénominateur. Règle anti-sélection : les échecs, timeouts et réponses
vides restent au dénominateur là où indiqué.

| Métrique | Numérateur | Dénominateur | Seuil **PROPOSÉ** |
|---|---|---|---|
| WER / CER | — (distance d'édition, normalisation figée à la signature) | clips avec référence validée — **FR uniquement** dans ce protocole (EN seulement si une référence EN validée est signée) | aucun seuil WER/CER signé à ce stade *(à fixer à la signature, sinon mesuré sans porte)* |
| Montants exacts (clips porteurs de montants) | clips dont la liste de montants de l'hypothèse = celle de la référence | clips dont la référence contient ≥ 1 montant | ≥ 95 % |
| Exactitude noms/produits | clips où chaque nom propre/produit de la référence est présent tel quel dans l'hypothèse | clips dont la référence contient ≥ 1 nom/produit attendu | *(à fixer à la signature)* |
| Taux de vide | hypothèses vides ou absentes | tous les clips envoyés | *(à fixer à la signature)* |
| Latence p50 / p95 | millisecondes par clip (horodatage harnais) | tous les clips envoyés (échecs inclus dans le taux d'échec publié à côté) | *(à fixer à la signature)* |
| Coût réel par minute audio | somme facturée réelle du run | minutes audio totales envoyées | mesuré, jamais estimé comme « réel » |
| Taux d'échec | erreurs/timeouts fournisseurs | tous les clips envoyés | publié avec chaque cellule |

Précisions obligatoires :

- **WER/CER uniquement là où une référence validée existe.** Sans
  convention de transcription validée par des locuteurs natifs (cas
  mina/ewe aujourd'hui), aucun WER/CER n'est calculé ni revendiqué pour
  cette slice ; seuls les montants/noms/taux de vide définis ci-dessus
  peuvent y être mesurés, si leurs références locales sont validées.
- La normalisation de texte pour WER/CER (casse, accents, ponctuation)
  est **figée à la signature** ; le harnais existant
  (`backend/eval/stt_eval.py`) sert de base mais sa sortie doit être
  étendue (p50) avant le run — extension elle aussi figée à la signature.
- Le coût « réel » exige le prix fournisseur daté et l'usage facturé du
  run ; à défaut, la cellule affiche `coût non mesuré`, pas une estimation.

### 3.4 Règle « slice sans locuteur = non revendiqué »

Toute cellule langue × strate avec **0 locuteur** (ou sous le minimum
signé) est rapportée `NON MESURÉ — NON REVENDIQUÉ`. Aucune extrapolation
n'est permise d'une langue à l'autre (FR → mina/éwé), d'une strate à
l'autre, ni d'un corpus synthétique ou texte vers la voix réelle.

### 3.5 Confidentialité, consentement, rétention

- **Consentement** écrit et spécifique par locuteur (enregistrement,
  transcripteurs/relecteurs, fournisseurs destinataires, durée), avant
  tout enregistrement. Sans consentement : clip exclu, jamais « anonymisé
  après coup » pour contourner.
- **BizSense ne conserve pas l'audio** : traitement transitoire
  uniquement, aucun stockage BizSense au-delà du traitement de
  transcription (les seules traces conservées sont le manifeste, les
  références et les hypothèses du run, hors dépôt pour l'audio).
- **Rétention fournisseur : INCONNUE — bloquant.** La durée de
  conservation (et l'usage pour entraînement) chez Rodium, Groq et
  OpenAI n'est pas établie dans le dépôt. **Aucun envoi audio réel tant
  que ce point n'est pas résolu et écrit dans le protocole signé**
  (source datée par fournisseur). C'est une condition de lancement du §3,
  pas un détail documentaire.
- Aucun secret, aucune donnée pilote réelle dans le dépôt ; les clips ne
  sont jamais commités.

### 3.6 Harnais d'exécution (reproductible, en CI)

- Un runner reproductible (en CI) produit, pour chaque cellule, le JSON
  de résultats consommé par `backend/eval/stt_eval.py` (référence,
  hypothèse, latence, statut, durée audio, coût) — **mêmes fichiers en
  entrée pour chaque fournisseur**, ordre et retry/timeout fixes et
  inscrits à la signature.
- Artefacts archivés par run : manifeste du corpus (hash), configuration
  (fournisseur, modèle exact, indice de langue, prompt vocabulaire
  on/off, repli désactivé), hypothèses brutes, métriques par
  langue × strate avec dénominateurs, commit du harnais.
- Un run sans manifeste complet est `NON VALIDE` pour toute revendication.

---

## 4. Évaluation mémoire — cadrage post-RC1 (bref)

Esquisse seulement : un protocole complet fera l'objet d'un document
signé séparé, post-RC1. Cadre minimal proposé :

- **≥ 100 scénarios multi-sessions scriptés** : faits établis en session 1,
  rappel attendu (ou refus attendu) en session 2+, avec distracteurs.
- **Fausse mémoire = 0 % (proposé, porte dure)** : le système ne doit
  jamais affirmer un fait absent, non confirmé, ou explicitement oublié.
  Dénominateur : toutes les assertions de faits du système dans les scénarios.
- **Portes consentement/TTL** : aucun fait conservé sans consentement ;
  aucun fait rappelé après expiration de son TTL ; un oubli demandé est
  honoré dans les sessions suivantes. Chaque porte est mesurée séparément
  (taux de violation = 0 visé), jamais fondue dans un score global.
- Mêmes règles §1 : signature avant run, corpus gelé par hash, échecs
  publiés. Hors RC1 : rien de ce cadrage ne peut être revendiqué comme
  « mémoire validée » avant son propre protocole signé et exécuté.

---

## 5. Discipline des revendications

Tant que les protocoles ci-dessus ne sont pas **signés puis exécutés**,
les affirmations suivantes sont **interdites** (y compris en marketing,
documentation commerciale et réponses produit) :

- « La transcription vocale est fiable / précise » ou tout chiffre WER/CER.
- « Rodium est meilleur que Groq » (ou l'inverse), ou tout classement de
  fournisseurs ASR — jamais comparés sur les mêmes fichiers à ce jour.
- « Les montants vocaux sont exacts à ≥ 95 % » sur voix réelle.
- « Mina / éwé sont pris en charge » (compréhension, génération ou
  transcription) — préférence reconnue ≠ langue opérationnelle.
- « L'AI-QUALITY est validée » ou tout taux global présenté comme mesuré
  en production réelle.
- « L'intégrité de confirmation est prouvée » au-delà de : elle tient
  dans les tests code existants, en attente du protocole signé du §2.
- Tout coût réel par minute ou latence réelle p50/p95 non mesurés sous
  le §3, et toute extrapolation d'une slice mesurée vers une slice non
  mesurée (§3.4).

Formulation permise dès maintenant, et seulement celle-ci : *« Protocoles
d'évaluation rédigés et en attente de signature ; aucun résultat mesuré
ne peut encore être revendiqué. »*

---

*Fin du brouillon — Lot 7. Aucun seuil de ce document n'est signé ; aucune
revendication ne peut en découler avant signature (§1) puis exécution.*
