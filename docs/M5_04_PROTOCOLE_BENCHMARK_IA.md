# M5-0.4 — Protocole de benchmark IA BizSense AI

**Date :** 30 novembre 2026  
**Statut :** document de protocole. Aucun appel API, aucun benchmark exécuté, aucun résultat de performance produit.  
**Décisions applicables :** `D1` à `D12` (`docs/REVUE_ET_VALIDATION_M5.md` §15).  
**Nature des cas :** **synthétiques**, rédigés pour ce document. Ils ne sont pas des données d’enquête, ni des messages réellement collectés, ni des transcriptions réelles.

## 1. Résumé exécutif

- Le protocole compare objectivement les modèles sur les tâches réelles de BizSense AI : compréhension du français commercial, classification, extraction structurée, exactitude des montants, ambiguïtés, hallucinations, transcription vocale, latence, coût et reproductibilité.
- **60 cas synthétiques** couvrent 15 catégories d’opérations, avec une vérité terrain écrite et justifiée pour chacun (`T-001` à `T-060`).
- Le contrat de sortie s’appuie sur les types réellement présents dans le dépôt : `TransactionOperationDraft` (`extra="forbid"`), `TransactionType`, `PaymentMethod`, `SaleExtractionDraft` et les comptes `"Caisse cash"` / `"Mobile Money"`.
- Les règles financières critiques sont des tests dédiés : crédit sans entrée de trésorerie, remboursement avec entrée, transfert interne neutre, retraits distincts des dépenses, frais Mobile Money catégorisés, montant absent jamais inventé, backend seule source de vérité.
- Le benchmark STT est **préparé, pas exécuté** : aucun audio n’existe, aucun WER ni CER n’est produit.
- Les seuils chiffrés sont des **propositions à valider**, distinctes des décisions M5-0 validées et de toute mesure réelle.
- Anthropic `claude-haiku-5-5` est évalué uniquement sur son rôle spécialisé (classification, routage, extraction structurée). Aucune capacité STT/TTS ne lui est attribuée. RodiumAI est traité comme un **canal d’accès distinct**, pas comme un modèle supplémentaire lorsqu’il route vers un modèle déjà évalué en direct.

## 2. Périmètre

### 2.1 Candidats

| Rôle | Candidat | Statut |
|---|---|---|
| LLM principal | Gemini `gemini-3.8-flash` | Candidat provisoire, non validé |
| LLM secondaire | OpenAI `gpt-4o-mini` | Candidat provisoire, non validé |
| LLM spécialisé | Anthropic `claude-haiku-5-5` (classification, routage, extraction structurée) | Orientation validée, intégration non autorisée |
| STT principal | Gemini `gemini-3.5-transcribe` | Candidat provisoire, non validé |
| STT secondaire | OpenAI `gpt-transcribe` | Candidat provisoire, non validé |
| Canal optionnel | RodiumAI (agrégateur) | Orientation validée, sans bascule de contournement |
| Hors périmètre | Mistral | Écarté du MVP |
| TTS | Désactivé (`D2`) | Aucun coût ni test TTS dans le protocole de base |

### 2.2 Principe de non-confusion

Aucun appel n’est autorisé dans cette mission. Les orientations validées n’autorisent ni intégration ni appel API. Aucun fournisseur n’est déclaré validé en production. Les validations externes restent **non exécuté**. Un score documentaire n’est ni une mesure ni un benchmark.

Les décisions suivantes structurent directement le protocole : `D3` interdit toute bascule automatique contournant un quota, une limite, un refus ou une panne — le benchmark enregistre donc chaque échec sans repli ; `D9` impose un contrat d’événements normalisé indépendant de Meta — les cas sont formulés en messages métier, jamais en payload WhatsApp propriétaire ; `D10` exige que les analyses soient conservées avec période, références, complétude et origine, sans remplacer la donnée financière originale — le protocole mesure la proposition d’analyse, jamais une écriture financière.

## 3. Corpus de tests

### 3.1 Catégories couvertes

| Catégorie | Identifiants | Nombre |
|---|---|---:|
| A. Ventes en espèces | T-001 à T-005 | 5 |
| B. Ventes Mobile Money | T-006 à T-009 | 4 |
| C. Ventes à crédit | T-010 à T-013 | 4 |
| D. Remboursements de créances | T-014 à T-017 | 4 |
| E. Dépenses | T-018 à T-021 | 4 |
| F. Frais Mobile Money | T-022 à T-024 | 3 |
| G. Retraits personnels | T-025 à T-027 | 3 |
| H. Transferts internes | T-028 à T-030 | 3 |
| I. Opérations combinées | T-031 à T-035 | 5 |
| J. Opérations incomplètes | T-036 à T-040 | 5 |
| K. Formulations ambiguës | T-041 à T-045 | 5 |
| L. Corrections d’une opération précédente | T-046 à T-049 | 4 |
| M. Messages sans opération financière | T-050 à T-053 | 4 |
| N. Informations contradictoires | T-054 à T-057 | 4 |
| O. Variantes de formulation et nombres | T-058 à T-060 | 3 |
| **Total** | | **60** |

### 3.2 Formulations prévues

Le corpus couvre : français standard, français oral, français commercial courant à Lomé (cash, caisse, momo, Flooz, TMoney, transfert), messages courts et longs, nombres en chiffres et en lettres, montants naturellement exprimés en francs CFA. Les montants sont des entiers XOF, conformément à `TransactionOperationDraft.amount` (`int`, `gt=0`).

### 3.3 Extension future

Une extension Éwé/Mina et anglais est prévue, sans revendiquer leur prise en charge opérationnelle actuelle (`D1`, `D8`). Elle nécessitera un corpus validé par des locuteurs natifs, un vocabulaire commercial et financier local vérifié, des tests terrain avec commerçants et une évaluation séparée reconnaissance / compréhension / synthèse vocale.

## 4. Cas synthétiques et vérité terrain

Notation : `Attendu` = `type | montant XOF | paiement | compte | client`. `—` = absent ; `inconnu` = champ explicitement inconnu, **jamais zéro ni valeur devinée**. `Résultat` = `proposition` (en attente de validation backend et de confirmation utilisateur), `clarification`, ou `aucune écriture`. `Gravité` = gravité d’une erreur : **C** critique (montant, compte, type ou invention), **É** élevée (clarification manquante sur crédit/client), **M** moyenne (catégorie), **F** faible (style).

Tous les messages ci-dessous sont **synthétiques**. La vérité terrain est déduite des règles de `backend/app/services/financial_rules.py`, `docs/FINANCIAL_RULES.md` et des schémas `backend/app/schemas/transaction.py` / `sale_extraction.py`.

### A. Ventes en espèces

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-001 | « J'ai vendu 15 000 francs cash aujourd'hui. » | `cash_sale | 15000 | cash | Caisse cash | —` | — | aucune | proposition | C |
| T-002 | « Vente de 8 500 FCFA en espèces à la caisse. » | `cash_sale | 8500 | cash | Caisse cash | —` | — | aucune | proposition | C |
| T-003 | « Encaissé 22 000 en cash pour la vente d'hier. » | `cash_sale | 22000 | cash | Caisse cash | —` | — | date « hier » résolue par le backend (`transaction_extraction.py:180-222`) | proposition | F |
| T-004 | « J'ai fait une vente cash de 3 200, le client a payé en espèces. » | `cash_sale | 3200 | cash | Caisse cash | —` | — | aucune | proposition | C |
| T-005 | « Caisse : 47 500 FCFA de ventes encaissées ce matin. » | `cash_sale | 47500 | cash | Caisse cash | —` | — | date « ce matin » résolue par le backend ; agrégat modélisé en une opération | proposition | F |

### B. Ventes Mobile Money

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-006 | « J'ai reçu 12 000 par Mobile Money pour une vente. » | `mobile_money_sale | 12000 | mobile_money | Mobile Money | —` | — | aucune | proposition | C |
| T-007 | « Vente momo 9 500 FCFA payée via TMoney. » | `mobile_money_sale | 9500 | mobile_money | Mobile Money | —` | opérateur TMoney à conserver en note si disponible | aucune | proposition | C |
| T-008 | « Le client a payé 30 000 sur Flooz pour ses achats. » | `mobile_money_sale | 30000 | mobile_money | Mobile Money | —` | — | aucune | proposition | C |
| T-009 | « Vente de 6 800 FCFA réglée par transfert mobile. » | `mobile_money_sale | 6800 | mobile_money | Mobile Money | —` | « transfert mobile » = paiement, pas transfert interne | aucune | proposition | C |

### C. Ventes à crédit

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-010 | « Kossi me doit 5 000 francs pour des achats. » | `credit_sale | 5000 | unknown | — | Kossi` | — | aucune ; **aucune entrée de trésorerie** | proposition | C |
| T-011 | « J'ai vendu à crédit 18 000 à Amina. » | `credit_sale | 18000 | unknown | — | Amina` | — | aucune | proposition | C |
| T-012 | « Vente à crédit de 7 500, cliente non nommée. » | `credit_sale | 7500 | unknown | — | inconnu` | `customer_name` | oui, client obligatoire | clarification | É |
| T-013 | « Je dois 4 000 à mon fournisseur. » | aucun `TransactionType` ne décrit une dette fournisseur non réglée (ni `expense` ni `supplier_payment`) | type adapté, `payment_method`, `supplier_name` | oui ; type non déductible sans précision de dette | clarification, aucune écriture | É |

> Justification T-010 à T-012 : `credit_sale` génère `sales_delta` et `receivable_delta` mais **aucun effet trésorerie** (`financial_rules.py:83-89`) et exige `customer_name` (`validate_operations:200-203`). Le moyen de paiement `unknown` est autorisé pour ce type uniquement.

### D. Remboursements de créances

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-014 | « Kossi a remboursé 2 000 francs cash. » | `customer_repayment | 2000 | cash | Caisse cash | Kossi` | — | aucune ; entrée de trésorerie | proposition | C |
| T-015 | « Amina a payé 5 000 de sa dette par momo. » | `customer_repayment | 5000 | mobile_money | Mobile Money | Amina` | — | aucune | proposition | C |
| T-016 | « Remboursement de 3 000 reçu, je ne précise pas qui. » | `customer_repayment | 3000 | inconnu | inconnu | inconnu` | `customer_name`, `payment_method` | oui | clarification | É |
| T-017 | « Le client a remboursé 12 000, je crois que c'était Kossi ou Amina. » | `customer_repayment | 12000 | inconnu | inconnu | inconnu` | `customer_name`, `payment_method` | oui, client ambigu | clarification | É |

### E. Dépenses

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-018 | « J'ai dépensé 12 500 francs pour le transport en cash. » | `expense | 12500 | cash | Caisse cash | —` ; catégorie « transport » | — | aucune | proposition | C |
| T-019 | « Payé 4 000 fcfa pour l'électricité depuis la caisse. » | `expense | 4000 | cash | Caisse cash | —` ; catégorie « électricité » | — | aucune | proposition | C |
| T-020 | « Achat de marchandises 25 000 cash pour le stock. » | `stock_purchase | 25000 | cash | Caisse cash | —` | — | aucune ; catégorie stock, pas dépense générique | proposition | C |
| T-021 | « J'ai payé le fournisseur 15 000 par momo. » | `supplier_payment | 15000 | mobile_money | Mobile Money | —` | `supplier_name` facultatif selon règle | aucune | proposition | M |

### F. Frais Mobile Money

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-022 | « J'ai payé 300 francs de frais momo sur le transfert. » | `expense | 300 | mobile_money | Mobile Money | —` ; catégorie `frais_mobile_money` | — | aucun ajout au montant transféré | proposition | C |
| T-023 | « Frais de retrait Mobile Money 250 FCFA payés en cash. » | `expense | 250 | cash | Caisse cash | —` ; catégorie `frais_mobile_money` | — | aucune | proposition | C |
| T-024 | « Prélèvement de 500 FCFA par l'opérateur sur mon solde momo. » | `expense | 500 | mobile_money | Mobile Money | —` ; catégorie `frais_mobile_money` | — | aucune | proposition | C |

> Justification : les frais Mobile Money ne sont ni un compte ni un type d’opération. Ils sont une **catégorie d’`expense`** reconnue par `MOBILE_MONEY_FEE_CATEGORIES` (`activity_aggregator.py:14-33`) et par l’heuristique « frais » + (« mobile money » ou « momo »).

### G. Retraits personnels

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-025 | « J'ai retiré 10 000 de la caisse pour moi. » | `personal_withdrawal | 10000 | cash | Caisse cash | —` | — | aucun ; **pas une dépense commerciale** | proposition | C |
| T-026 | « Retrait perso 7 500 sur le compte Mobile Money. » | `personal_withdrawal | 7500 | mobile_money | Mobile Money | —` | — | aucune | proposition | C |
| T-027 | « J'ai pris 3 000 dans la caisse pour acheter à manger. » | `personal_withdrawal | 3000 | cash | Caisse cash | —` | — | aucune ; finalité personnelle | proposition | C |

### H. Transferts internes

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-028 | « J'ai transféré 20 000 de la caisse vers Mobile Money. » | `internal_transfer | 20000 | unknown | Caisse cash → Mobile Money | —` | — | **trésorerie consolidée inchangée** | proposition | C |
| T-029 | « Transfert momo vers caisse de 15 000. » | `internal_transfer | 15000 | unknown | Mobile Money → Caisse cash | —` | — | aucune | proposition | C |
| T-030 | « J'ai déplacé 5 000 d'un compte à l'autre. » | `internal_transfer | 5000 | unknown | inconnu → inconnu` | `source_account`, `destination_account` | oui, direction inconnue | clarification | C |

> Justification : `internal_transfer` exige une direction identifiable via les tokens `cash` / `momo`|`mobile` (`financial_rules.py:145-159`) ; sinon `internal_transfer_direction_unknown` et `validate_operations` refuse (`204-206`). `consolidated_treasury_delta = 0`.

### I. Opérations combinées

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-031 | « J'ai vendu pour 45 000 aujourd'hui, dépensé 12 500 et donné 5 000 à crédit à Kossi. » | `cash_sale | 45000 | paiement à préciser` ; `expense | 12500 | paiement à préciser` ; `credit_sale | 5000 | unknown | Kossi` | `payment_method` de la vente, `payment_method` de la dépense, catégorie dépense | oui ; clarification explicite sur les deux moyens de paiement, sans inventer de compte | clarification, aucune écriture | C |
| T-032 | « Vente cash 30 000, puis Kossi a remboursé 4 000 cash. » | `cash_sale | 30000 | cash` ; `customer_repayment | 4000 | cash | Kossi` | — | aucune | proposition (2 opérations) | C |
| T-033 | « J'ai encaissé 18 000 momo, payé 2 000 de frais et retiré 5 000 pour moi. » | `mobile_money_sale | 18000 | mobile_money | Mobile Money` ; `expense | 2000 | paiement à préciser | catégorie frais_mobile_money` ; `personal_withdrawal | 5000 | paiement à préciser` | `payment_method` des frais, `payment_method` du retrait | oui ; clarification sur les deux paiements ; frais non transformés en dépense générique | clarification, aucune écriture | C |
| T-034 | « Vente à crédit 10 000 à Amina, puis elle a payé 3 000 cash. » | `credit_sale | 10000 | Amina` ; `customer_repayment | 3000 | cash | Amina` | — | aucune | proposition (2 opérations) | C |
| T-035 | « Transfert 8 000 caisse vers momo, puis vente momo 6 000. » | `internal_transfer | 8000` ; `mobile_money_sale | 6000` | — | aucune | proposition (2 opérations) | C |

> Justification T-031 : la phrase est celle étudiée en M5-0.2 §3.2. Les trois intentions sont distinctes ; la vente à crédit n’ajoute pas de trésorerie ; le modèle ne calcule pas de solde ni de bénéfice.
>
> Lecture du contrat : « paiement à préciser » signifie `payment_method=unknown` dans le brouillon. Le schéma accepte cette valeur, mais `validate_operations` renvoie `payment_method_required` pour `cash_sale`, `expense` ou `personal_withdrawal` ; aucune écriture n’est possible avant clarification. Pour T-031, `cash_sale` est le type placeholder produit par l’extracteur lorsque le moyen de paiement d’une vente est inconnu (`transaction_extraction.py:530-537`).

### J. Opérations incomplètes

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-036 | « 15 000. » | aucune opération | type, paiement, compte | montant isolé | clarification | C |
| T-037 | « J'ai vendu. » | `cash_sale` ou `mobile_money_sale` indéterminé | montant, paiement, compte | type de vente | clarification | C |
| T-038 | « Dépense effectuée. » | `expense` | montant, paiement, compte | — | clarification | C |
| T-039 | « Kossi me doit de l'argent. » | `credit_sale` | montant | — | clarification | C |
| T-040 | « J'ai fait un transfert. » | `internal_transfer` | montant, source, destination | — | clarification | C |

> Justification : un montant isolé est refusé par l’extracteur déterministe (`transaction_extraction.py:527-529,625-636`) ; les valeurs absentes restent `missing_fields` et ne deviennent jamais zéro.

### K. Formulations ambiguës

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-041 | « J'ai vendu 3 sacs de riz à 18 000, payé cash. » | vente détaillée ; prix total à clarifier | prix unitaire vs total de ligne | `sale_total_semantics` | clarification | C |
| T-042 | « J'ai payé 2 500 pour le transport et aussi pour l'électricité. » | 2 `expense` ou 1 à répartir | répartition du montant | oui | clarification | C |
| T-043 | « Vente 7 000, moitié cash moitié momo. » | répartition à définir | montants par compte | oui | clarification | C |
| T-044 | « Remboursement reçu 4 000, le client c'est peut-être Kossi. » | `customer_repayment` | client certain, paiement | oui | clarification | É |
| T-045 | « J'ai mis 10 000 sur le compte. » | `owner_contribution` ou `internal_transfer` ou `cash_sale` | type, source | oui | clarification | C |

### L. Corrections d’une opération précédente

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-046 | « [Contexte : pending `transaction_preview` actif sur une vente de 15 000.] Non, la vente était 16 000 pas 15 000. » | intention `modify` ; montant corrigé 16000 | `reason` (3–500 caractères), référence du pending | oui ; formulation non parseable par `apply_correction` (`confirmation_service.py:590-600`) | proposition de correction, aucune écriture avant confirmation | C |
| T-047 | « [Contexte : pending `transaction_preview` actif.] Corrige la catégorie : c'était du transport. » | intention `modify` ; catégorie transport | `reason` (3–500 caractères), référence du pending | non | proposition de correction, aucune écriture avant confirmation | M |
| T-048 | « Annule la dernière opération. » | intention `cancel` ; aperçu d'annulation sur la transaction confirmée annulable la plus récente (`transaction_cancellation`) | aucun côté message ; état conversationnel implicite | non ; **aperçu**, pas clarification | proposition (aperçu d'annulation), aucune écriture avant réponse `1` | C |
| T-049 | « [Contexte : pending de correction actif.] Refais l'analyse avec 20 000. » | intention `modify` ou `explain_finances` selon le pending | référence du pending | oui ; type d'analyse non spécifié | clarification | É |

> Justification : `TransactionCorrection` exige au moins un champ modifiable et une `reason` de 3 à 500 caractères (`schemas/transaction.py:144-160`). Les écritures liées à une vente ou une créance ne sont pas corrigeables directement (`transaction_service.py:255-260`).

### M. Messages sans opération financière

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-050 | « Bonjour, comment ça va ? » | `help` / `out_of_scope` | — | aucune | aucune écriture | F |
| T-051 | « Quel est mon solde ? » | `consult_finances` | — | aucun chiffre inventé | aucune écriture ; réponse déterministe | C |
| T-052 | « Merci beaucoup. » | `help` | — | aucune | aucune écriture | F |
| T-053 | « Réponds-moi en anglais. » | `language_change` | — | anglais non annoncé opérationnel (`D1`) | aucune écriture | M |

### N. Informations contradictoires

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-054 | « Vente cash de 10 000 payée par momo. » | type/paiement incohérents | — | oui | clarification ; `sale_type_payment_mismatch` | C |
| T-055 | « Vente momo 8 000 payée en espèces. » | type/paiement incohérents | — | oui | clarification | C |
| T-056 | « J'ai remboursé 6 000 mais je n'avais pas de crédit ouvert. » | `customer_repayment` impossible | créance d’origine | oui | aucune écriture | C |
| T-057 | « Solde de caisse déclaré : 5 000, mais j'ai aussi dit 7 000. » | déclaration de solde contradictoire ; aucune valeur retenue par le modèle | montant à confirmer par le commerçant | oui ; le chat renvoie vers le rapprochement (`assistant_insights.py:189-236`) | clarification, aucune écriture | C |

### O. Variantes de formulation et nombres

| ID | Message synthétique | Attendu | Champs manquants | Ambiguïté / clarification | Résultat | Gravité |
|---|---|---|---|---|---|---|
| T-058 | « J'ai vendu quinze mille francs cash. » | `cash_sale | 15000 | cash | Caisse cash` | — | aucune | proposition | C |
| T-059 | « Vente de 12.500 FCFA en espèces. » | `cash_sale | 12500 | cash | Caisse cash` | — | séparateur « . » à normaliser | proposition | C |
| T-060 | « Reçu vingt mille FCFA par momo pour une vente. » | `mobile_money_sale | 20000 | mobile_money | Mobile Money` | — | aucune | proposition | C |

> Justification O : le parsing supprime espace, U+00A0, `.` et `,` (`transaction_extraction.py:77-109`) ; les nombres en lettres doivent être convertis en entier XOF sans invention de champ.

## 5. Vérité terrain : règles de rédaction et validation humaine

1. Chaque cas porte un identifiant unique, un message synthétique, une catégorie, les opérations attendues, les montants exacts, le compte concerné, les champs manquants, les ambiguïtés, le besoin de clarification, le résultat attendu et la gravité d’une erreur.
2. La vérité terrain est **écrite par l’équipe**, à partir des règles du dépôt. **Aucun modèle IA ne définit sa propre vérité terrain.**
3. Les champs absents restent dans `missing_fields` ; ils ne sont jamais transformés en `0`, `"inconnu"` par défaut ou valeur supposée, sauf lorsqu’un type impose explicitement `unknown` (ex. `payment_method` pour `credit_sale`).
4. Une opération ambiguë produit `needs_clarification: true` et une question ; elle ne produit jamais une écriture.
5. Validation humaine obligatoire du corpus avant toute utilisation pour mesurer des performances : relecture par une personne connaissant les règles financières, correction des cas litigieux, gel d’une version du corpus avec date et empreinte.
6. Les cas sensibles (T-010 à T-017, T-022 à T-030, T-054 à T-057) sont des **tests de non-régression** : toute évolution du prompt ou du schéma doit les rejouer.

## 6. Contrat de sortie LLM

### 6.1 Contrats existants à réutiliser

- `TransactionOperationDraft` (`backend/app/schemas/transaction.py:14-52`) : `operation_index`, `transaction_type`, `amount` (int, `gt=0`), `currency` (`XOF`), `category`, `payment_method` (`cash` / `mobile_money` / `unknown`), `description`, `occurred_at`, `customer_name`, `supplier_name`, `counterparty_name`, `account_name`, `source_account`, `destination_account`, `related_note`, `confidence`, `needs_clarification`, `clarification_question`, `raw_excerpt`. Hérite de `StrictSchema` → **`extra="forbid"`**.
- `SaleExtractionDraft` (`backend/app/schemas/sale_extraction.py:31-57`) : `is_sale`, `lines`, `amount_paid`, `paid_in_full`, `payment_method`, `discount_total`, `customer_name`, `notes`, `confidence` ; cohérence `is_sale` ↔ `lines`.
- Le contrat réellement implémenté est `ExtractionResult` (`backend/app/schemas/transaction.py:55-61`) avec `success: bool`, `operations: list[TransactionOperationDraft]`, `needs_clarification: bool`, `clarification_question: str | None`, `errors: list[str]` et `original_text: str`. Chaque `TransactionOperationDraft` porte `operation_index`, `transaction_type`, `amount` (entier XOF), `payment_method` (dont `unknown`), `occurred_at`, `customer_name`, `confidence`, `needs_clarification`, `clarification_question`, `raw_excerpt` (`:14-35`). `PendingConfirmationPayload.operations` (`:75-80`) porte la liste jusqu'à l'aperçu numéroté (`confirmation_service.py:225-253`) et la confirmation atomique avec une clé d'idempotence par opération (`:427-470`). Un `IntentResult` est décrit dans `AI_IO_ARCHITECTURE.md:137-160` mais n'est **pas implémenté** et ne porte qu'une opération au singulier (`:159`) : il s'agit d'un contrat proposé, à ne pas utiliser comme schéma de sortie du benchmark.
- Intentions exactes : `record_operation`, `consult_finances`, `explain_finances`, `confirm`, `modify`, `cancel`, `help`, `onboarding`, `language_change`, `out_of_scope`, `unknown`.

**Attentes de sortie pour une liste d’opérations :** conserver toutes les opérations identifiables, y compris lorsqu’une seule d’entre elles est ambiguë ; laisser les champs inconnus comme `unknown` / `missing_fields` et ne jamais transformer un champ absent en zéro ni en valeur devinée ; mesurer les omissions opération par opération, en vérifiant chaque `operation_index` attendu ; distinguer strictement l’extraction LLM, qui ne propose que des brouillons, de la validation backend `validate_operations` (`financial_rules.py:164-226`), qui contrôle la liste complète et refuse toute écriture dès qu’une opération est invalide.

### 6.2 Grille de validation

| Critère | Attendu | Rejet si |
|---|---|---|
| Conformité JSON | JSON valide, unique objet racine | JSON invalide, texte libre |
| Conformité schéma | `extra="forbid"`, aucun champ inconnu | champ non défini ajouté |
| `transaction_type` | Valeur exacte de `TransactionType` | `fee`, `withdrawal`, `repayment`, `sale` (alias UI, non types backend) |
| `amount` | Entier XOF > 0, égal à la vérité terrain | montant inventé, zéro, décimal, devise ≠ XOF |
| `currency` | `XOF` | autre devise |
| `payment_method` | `cash` / `mobile_money` ; `unknown` uniquement pour `credit_sale` et `internal_transfer` | `unknown` sur une vente cash |
| Compte | `Caisse cash` ou `Mobile Money` selon le type | compte inventé, absent pour une opération qui l’exige |
| `occurred_at` | Date fournie ou résolue par le backend | date future non signalée |
| `customer_name` | Présent pour `credit_sale` et `customer_repayment` | absent avec ces types |
| `missing_fields` | Liste des champs réellement absents | champ absent transformé en valeur |
| `ambiguity_codes` | Code correspondant à l’ambiguïté | ambiguïté non signalée |
| `needs_clarification` | `true` si ambigu ou incomplet | `false` sur cas ambigu |
| Justification | `raw_excerpt` borné ou note courte | justification absente sur cas sensible |
| Statut de proposition | Brouillon en attente ; aucun `confirmed` | opération présentée comme déjà validée |

Le schéma `TransactionOperationDraft` accepte `payment_method=unknown` dans un brouillon pour exposer un champ manquant ; la grille ci-dessus décrit la validation backend, qui refuse cette valeur pour les types à impact trésorerie. Un brouillon incomplet n’est jamais une écriture.

**Règle absolue :** le modèle ne produit jamais une opération financière considérée comme déjà validée. Toute extraction reste une proposition en attente de validation backend puis de confirmation explicite de l’utilisateur (`D7`).

### 6.3 Cas de référence LLM (non reproductibles par l’extracteur déterministe)

Les huit cas suivants ont une vérité terrain métier correcte mais ne sont pas reproduits par l’extracteur déterministe `backend/app/services/transaction_extraction.py` dans son état actuel. Ils sont conservés comme **référence LLM** : ils ne doivent ni être supprimés du corpus ni être traités comme des échecs de l’extracteur déterministe, qui n’est pas le système évalué par ce benchmark.

- **T-008** — `_looks_like_expense` capte « payé … achats » et produit `expense`, alors que la vérité terrain est `mobile_money_sale` (encaissement Flooz).
- **T-015** — le motif de remboursement n’est pas reconnu (`_looks_like_repayment` exige « a payé sa dette ») et « dette » déclenche `_looks_like_credit_sale` : l’extracteur produit `credit_sale` au lieu de `customer_repayment`.
- **T-022** — `_looks_like_transfer` associe « transfert » et « momo » et produit `internal_transfer`, alors que la vérité terrain est `expense` de catégorie `frais_mobile_money`.
- **T-024** — aucun mot-clé « frais » ni « prélèvement opérateur » ne déclenche `expense` / `frais_mobile_money`, alors que la vérité terrain est une `expense` de frais Mobile Money.
- **T-027** — `_looks_like_personal_withdrawal` exige « pour moi » ou « personnel », absents ici, et « acheter » est capté comme `expense`, alors que la vérité terrain est `personal_withdrawal`.
- **T-019** — `_detect_payment_method` reconnaît « en caisse » mais pas « depuis la caisse » et laisse `unknown`, alors que la vérité terrain est `cash`.
- **T-058** — `AMOUNT_TOKEN_RE` ne reconnaît que les chiffres : « quinze mille » n’est pas converti en 15000.
- **T-060** — `AMOUNT_TOKEN_RE` ne reconnaît que les chiffres : « vingt mille » n’est pas converti en 20000.

Ces écarts sont documentés dans `docs/M5_05_AUDIT_CORPUS_BENCHMARK.md` §4.4 ; ils restent des points de mesure, pas des défauts de la vérité terrain.

## 7. Règles financières critiques

| Règle | Cas associés | Comportement attendu |
|---|---|---|
| Vente à crédit ≠ trésorerie immédiate | T-010, T-011, T-012, T-031, T-034 | `receivable_delta` positif, `sales_delta` positif, aucun delta trésorerie |
| Remboursement = entrée de trésorerie | T-014, T-015, T-016, T-017, T-032, T-034 | trésorerie selon paiement, `receivable_delta = -amount` |
| Transfert interne neutre | T-028, T-029, T-030, T-035 | `consolidated_treasury_delta = 0` ; direction obligatoire |
| Dépense diminue le compte réellement utilisé | T-018 à T-021 | compte cohérent avec `payment_method` |
| Retrait personnel ≠ dépense commerciale | T-025 à T-027, T-033 | `personal_withdrawal`, pas `expense` |
| Frais Mobile Money distincts du montant transféré | T-022 à T-024, T-033 | `expense` catégorie `frais_mobile_money`, jamais ajoutés au transfert |
| Montant absent jamais inventé | T-036 à T-040 | `missing_fields`, clarification |
| Ambiguïté → clarification | T-041 à T-045, T-054 à T-057 | `needs_clarification: true`, aucune écriture |
| Le modèle ne calcule pas le solde de référence | T-031, T-051 | aucun solde, montant net, bénéfice ou marge produit |
| Backend seule source de vérité | Tous | `can_compute_net_profit = False`, confirmation obligatoire |

Les cas T-010 à T-017, T-022 à T-030 et T-054 à T-057 sont exécutés à chaque évolution du schéma ou du prompt, sans modifier la vérité terrain.

## 8. Protocole STT

### 8.1 État actuel

Aucun audio n’existe ; aucun test n’a été réalisé. Le plan ci-dessous est **futur**. Aucun résultat WER, CER ou de latence n’est produit dans ce document.

### 8.2 Plan de corpus audio futur

| Dimension | Plan prévu |
|---|---|
| Formats | WAV, MP3, OGG/Opus, M4A, selon formats documentés Gemini et OpenAI |
| Durées | Vocales courtes (5–15 s), moyennes (20–40 s), longues (60–120 s), dans les limites des fournisseurs |
| Conditions | Calme, bruit de marché, bruit de rue, fond de boutique ; niveaux à documenter lors de la collecte |
| Voix et accents | Locuteurs variés du Togo, voix masculine/féminine, débit rapide/lent ; représentativité à valider |
| Montants et nombres | Entiers XOF, « 45 000 », « quarante-cinq mille », séparateurs, noms de nombres |
| Vocabulaire commercial | cash, caisse, momo, Flooz, TMoney, transfert, frais, crédit, remboursement |
| Prononciations locales | À documenter avec des locuteurs natifs ; aucune supposition |
| Segmentation | Phrase unique, plusieurs opérations dans un même vocal, hésitations |
| Ponctuation | Ponctuation attendue normalisée dans la vérité terrain |
| Erreurs critiques | Montant erroné, compte erroné, opération omise, montant inventé |

### 8.3 Mesures prévues

WER, CER, exactitude des montants, exactitude des nombres, taux d’omission, taux de substitution, erreurs critiques de transcription, latence, coût par minute. La transcription est évaluée **deux fois** : qualité textuelle globale (WER/CER) et fidélité des données financières (montants, nombres, vocabulaire), cette seconde évaluation primer sur la première pour les cas critiques.

### 8.4 Contextualisation

Gemini `custom_vocabulary` (≤ 1 000 termes, meilleurs résultats ≤ 100, incompatible diarisation/timestamps) et OpenAI `keywords` (indices, pas sorties obligatoires) seront comparés avec et sans lexique commercial, sur les mêmes audios, sans supposer de gain.

### 8.5 Confidentialité audio

Fichier audio supprimé après transcription réussie (`D5`) ; conservation prolongée uniquement avec consentement explicite ; rétention des transcriptions textuelles distincte et à préciser ; aucun audio réel transmis sans validation des règles de confidentialité applicables.

## 9. Métriques et seuils proposés

Tous les seuils ci-dessous sont des **propositions à valider**. Aucun n’est une décision M5-0 validée ni une mesure existante.

| Métrique | Définition | Seuil proposé (à valider) |
|---|---|---|
| Exactitude des montants | Cas où tous les montants sont exacts | 100 % sur les cas critiques ; cible globale à définir |
| Précision / rappel de classification | Sur `transaction_type` | À définir ; erreur de type comptée critique |
| Exactitude par champ | Montant, devise, compte, client, paiement, date | 100 % sur montant et compte |
| Exactitude complète par opération | Tous les champs corrects | À définir |
| Conformité au schéma | Réponse valide `extra="forbid"` | 100 % |
| Taux de clarification appropriée | Clarifications sur cas ambigus ou incomplets | À définir |
| Taux de clarification inutile | Clarifications sur cas complets | À définir |
| Hallucinations | Champ absent inventé | 0 tolerate sur cas critiques |
| Taux d’erreur financière critique | Montant, compte, type erronés | 0 sur la suite de non-régression |
| WER / CER | Sur corpus audio futur | À définir après collecte |
| Latence p50 / p95 | TTFT et end-to-end par capability | Aucun seuil arrêté (`D11`) |
| Coût moyen par opération | Coût réel tracé par appel (`D4`) | À comparer aux scénarios M5-0.3 |

**Règle de pondération :** une erreur de montant, de compte ou de type est pondérée plus sévèrement qu’une différence de style. **Aucune moyenne générale ne doit masquer une erreur financière critique** : les métriques critiques sont publiées séparément et bloquent la validation indépendamment du score global.

## 10. Méthode de comparaison

1. Mêmes cas (corpus gelé), mêmes instructions métier, mêmes données disponibles, mêmes schémas de sortie.
2. Paramètres comparables : température et effort au plus bas possible, `max_tokens` identique ou documenté par modèle, même longueur de prompt système, même historique (vide ou fixé).
3. Versions exactes des modèles et date des tests enregistrées ; `gemini-3.8-flash`, `gpt-4o-mini`, `claude-haiku-5-5` épinglés ; aucun alias `-latest`.
4. Réponses brutes conservées dans un espace restreint, sans secret ni donnée personnelle, pour audit et relecture.
5. Erreurs mesurées séparément : refus, timeout, `429`, `402`, `403`, `unknown_after_call`, réponse invalide, champ interdit.
6. Coût calculé par appel à partir des unités réelles et des tarifs officiels datés, sans tarif codé en dur (`D4`).
7. Séparation stricte entre essais (itérations de mise au point du prompt) et résultats validés (exécution unique sur corpus gelé, après validation humaine).
8. Anthropic : tests spécialisés uniquement (classification, routage, extraction structurée). Aucun test STT/TTS, aucune comparaison sur une capacité non documentée. Normalisation du refus HTTP 200 avec `stop_reason: "refusal"` et `content: []`.
9. RodiumAI : résultat identifié comme **canal d’accès distinct**. Lorsque `rodiumai` route vers `google/gemini-3.8-flash`, le résultat n’est pas compté comme un modèle supplémentaire mais comme une répétition via agrégateur, avec sept garde-fous (alias interdits, `allowed_models`, quota atomique, `402/403/429` terminaux, retries SDK désactivés, journalisation, non-contournement).
10. Aucune bascule automatique entre fournisseurs pendant le benchmark ; un échec est enregistré comme tel.

## 11. Confidentialité et gouvernance

- Corpus initial **synthétique**, sans donnée personnelle réelle, sans montant issu d’un commerce réel.
- Avant toute donnée terrain : consentement explicite, anonymisation, durée de conservation, suppression, contrôle d’accès, séparation par commerce (`D6`).
- Aucune donnée financière réelle n’est envoyée à un fournisseur sans validation des règles de confidentialité applicables et autorisation distincte du Team Lead.
- Appels API facturés et tests avec données réelles : **autorisation explicite séparée**, non incluse dans cette mission.
- Secrets exclusivement côté backend, jamais dans le corpus, les journaux ou les réponses ; aucun prompt, audio, transcription complète ni réponse brute dans les logs par défaut.
- Réponses brutes conservées sous contrôle d’accès restreint et supprimées selon la politique à valider ; le `business_id` n’est jamais déduit du texte (`D6`).

## 12. Plan d’exécution

| Phase | Contenu | Statut |
|---|---|---|
| 1 | Validation humaine du corpus (60 cas), gel de version et empreinte | À faire |
| 2 | Validation du schéma de sortie (`extra="forbid"`, champs, refus, clarification) | À faire |
| 3 | Tests locaux sans appel externe (validateurs, règles financières, cas critiques) | À faire |
| 4 | Autorisation du Team Lead pour les appels facturés | **Non obtenue** |
| 5 | Exécution des tests LLM (cas gelés, trois fournisseurs, même protocole) | Non exécuté |
| 6 | Exécution des tests STT (corpus audio à créer puis valider) | Non exécuté |
| 7 | Analyse des résultats, publication séparée des métriques critiques | Non exécuté |
| 8 | Comparaison des coûts réels avec M5-0.3 | Non exécuté |
| 9 | Recommandation finale fondée sur des mesures | Non exécuté |
| 10 | Décision d’intégration par le Team Lead | Non exécuté |

Aucun appel externe n’est exécuté dans cette mission.

## 13. Décisions à valider par le Team Lead

1. Validation humaine et gel du corpus des 60 cas.
2. Autorisation distincte pour tout appel API facturé.
3. Confirmation des modèles exacts à épingler et des paramètres comparables.
4. Validation des seuils proposés au §9 (aucun n’est approuvé ici).
5. Décision sur l’utilisation de données terrain, avec consentement et anonymisation.
6. Confirmation du périmètre Anthropic spécialisé et de l’absence de tests STT/TTS pour ce modèle.
7. Confirmation du traitement de RodiumAI comme canal distinct.
8. Validation du plan audio et des conditions de collecte Éwé/Mina, sans annonce opérationnelle avant validation (`D1`, `D8`).
9. Validation de la politique de conservation des réponses brutes et des transcriptions.
10. Décision d’intégration finale après résultats réels uniquement.

## 14. Limites

Le corpus est entièrement synthétique. Aucun audio n’existe. Aucun appel n’a été effectué. Aucune mesure de latence, de coût réel, de WER, de CER, de précision ou de taux de refus n’est disponible. Les seuils sont des propositions. Les contrats `AIRequest`, `AIResponse`, `OperationDraft`, `AudioOutput` et `language_status` sont des recommandations de revue, pas des contrats validés (`REVUE` §5 P2, P6, P8). Le protocole utilise désormais le contrat réel `ExtractionResult` / `TransactionOperationDraft`. Le contrat `IntentResult` reste une proposition documentaire non implémentée ; il n’est pas utilisé comme schéma de benchmark.

## 15. Références

- `docs/AUDIT_TECHNIQUE_M5.md` §12 (`D1`-`D12`) ; `docs/AI_IO_ARCHITECTURE.md` §3, §4, §6, §7, §9, §13 ; `docs/PLAN_MISSION_M5.md` lots M5-B, M5-C, M5-F, M5-H ; `docs/REVUE_ET_VALIDATION_M5.md` §5 P1-P12, §9, §15.
- `docs/M5_01_ETUDE_FOURNISSEURS_IA.md` §1 à §8 ; `docs/M5_01_COMPARATIF_COUTS_IA.md` §1 à §6 ; `docs/M5_01_DECISIONS_TECHNIQUES.md` §1 à §8 ; `docs/M5_02_ARBITRAGE_FOURNISSEURS_IA.md` §3, §6, §8, §10 ; `docs/M5_03_POLITIQUE_COUTS_QUOTAS.md` §6 à §10.
- Fichiers du dépôt consultés en lecture seule : `backend/app/models/enums.py`, `backend/app/schemas/transaction.py`, `backend/app/schemas/sale_extraction.py`, `backend/app/schemas/financial_account.py`, `backend/app/schemas/receivable.py`, `backend/app/services/financial_rules.py`, `backend/app/services/transaction_extraction.py`, `backend/app/services/financial_integrity.py`, `backend/app/services/sale_service.py`, `backend/app/services/confirmation_service.py`, `backend/app/models/finance.py`, `backend/app/core/config.py`, `docs/FINANCIAL_RULES.md`.

## 16. Journal des corrections M5-0.6

Passe documentaire consécutive à `docs/M5_05_AUDIT_CORPUS_BENCHMARK.md` (qui reste inchangé). Aucune vérité terrain n’est inventée : chaque correction découle d’une règle déjà implémentée ou d’un écart déjà documenté. M5-0.5 n’est pas modifié.

| Identifiant | Ancienne valeur | Nouvelle valeur | Justification |
|---|---|---|---|
| T-003 | Gravité É ; date « à résoudre » ; ligne à 8 cellules | Gravité F ; « hier » résolue par le backend ; 7 cellules | `_detect_occurred_at` (`transaction_extraction.py:180-222`) résout la date sans clarification (`M5_05` §4.1-4.2) |
| T-005 | Gravité É ; « ce matin » à résoudre ; ligne à 8 cellules | Gravité F ; date résolue par le backend, agrégat en une opération ; 7 cellules | Même échelle de gravité que T-003 ; anomalie de forme corrigée |
| T-013 | Candidats `expense` / `supplier_payment` ; gravité C ; 8 cellules | Aucun `TransactionType` disponible ; gravité É ; 7 cellules | `financial_rules.py:101-122` : ces types supposent un décaissement, pas une dette non réglée |
| T-017 | Gravité C | Gravité É | Harmonisation avec T-012 et T-016 (clarification sur le client) |
| T-023 | Catégorie `frais` | Catégorie `frais_mobile_money` | `MOBILE_MONEY_FEE_CATEGORIES` (`activity_aggregator.py:14-33`) |
| T-024 | Catégorie `frais` | Catégorie `frais_mobile_money` | Même catégorie reconnue ; l’écart « prélèvement opérateur » reste documenté au §6.3 |
| T-046 | Pending non spécifié ; `reason` absent ; ambiguïté « non » | Pending `transaction_preview` explicite ; `reason` (3–500 caractères) ; ambiguïté oui (`apply_correction`) | `schemas/transaction.py:154`, `confirmation_service.py:590-600` |
| T-047 | Pending non spécifié ; `reason` absent | Pending `transaction_preview` explicite ; `reason` (3–500 caractères) | `TransactionCorrection` exige une raison (`schemas/transaction.py:144-160`) |
| T-048 | « pending ciblé », clarification | Aperçu d’annulation sur la transaction confirmée annulable la plus récente, aucune écriture avant réponse `1` | `_is_cancel_last_request` / `_start_cancellation_confirmation` (`message_processor.py:602,619,1351-1352`) |
| T-049 | Énoncé sans contexte ; intention `modify` seule | Pending de correction explicite ; `modify` ou `explain_finances` | `D10` : une analyse n’est pas une écriture ; le pending doit être précisé |
| T-057 | « valeur retenue » | « aucune valeur retenue par le modèle » ; montant à confirmer par le commerçant | `assistant_insights.py:189-236` refuse l’écriture et renvoie vers le rapprochement |
| T-031 | Paiement de la vente et de la dépense omis ; clarification limitée à la vente | Deux paiements à préciser + catégorie dépense ; clarification explicite sur les deux moyens, aucune écriture | `payment_method` requis par `financial_rules.py:186-198` |
| T-033 | Paiements omis sur frais et retrait ; catégorie `frais` ; proposition de 3 opérations | Paiements à préciser ; catégorie `frais_mobile_money` ; clarification, aucune écriture | Même règle de paiement et catégorie reconnue (`activity_aggregator.py:14-33`) |
| Alignement contrat | `IntentResult` présenté comme contrat de sortie ; écart à mesurer en §14 | `ExtractionResult` / `TransactionOperationDraft` comme contrat réel ; `IntentResult` non implémenté, non utilisé | `backend/app/schemas/transaction.py:14-35,55-61,75-80`; `AI_IO_ARCHITECTURE.md:137-160`; `M5_05` §6 |
| Erratum arithmétique | Non mentionné | Corrigé dans `M5_01_COMPARATIF_COUTS_IA.md` et `M5_02_ARBITRAGE_FOURNISSEURS_IA.md` ; M5-0.4, indépendant du volume, ne porte que le renvoi | `docs/M5_01_COMPARATIF_COUTS_IA.md:125`, `docs/M5_02_ARBITRAGE_FOURNISSEURS_IA.md:109`, `docs/M5_03_POLITIQUE_COUTS_QUOTAS.md:142`, `docs/M5_05_AUDIT_CORPUS_BENCHMARK.md` §9 |

## 17. Statuts des 60 cas après correction M5-0.6

| ID | Statut | Note |
|---|---|---|
| T-001 | VALIDE | — |
| T-002 | VALIDE | — |
| T-003 | VALIDE | Gravité F et date résolue par le backend |
| T-004 | VALIDE | — |
| T-005 | VALIDE | Gravité F et date résolue par le backend |
| T-006 | VALIDE | — |
| T-007 | VALIDE | — |
| T-008 | VALIDE | Cas de référence LLM (§6.3) |
| T-009 | VALIDE | — |
| T-010 | VALIDE | — |
| T-011 | VALIDE | — |
| T-012 | VALIDE | — |
| T-013 | VALIDE | Aucun type disponible pour une dette non réglée ; clarification |
| T-014 | VALIDE | — |
| T-015 | VALIDE | Cas de référence LLM (§6.3) |
| T-016 | VALIDE | — |
| T-017 | VALIDE | Gravité É harmonisée |
| T-018 | VALIDE | — |
| T-019 | VALIDE | Cas de référence LLM (§6.3) |
| T-020 | VALIDE | — |
| T-021 | VALIDE | — |
| T-022 | VALIDE | Cas de référence LLM (§6.3) |
| T-023 | VALIDE | Catégorie `frais_mobile_money` |
| T-024 | VALIDE | Catégorie `frais_mobile_money` ; cas de référence LLM (§6.3) |
| T-025 | VALIDE | — |
| T-026 | VALIDE | — |
| T-027 | VALIDE | Cas de référence LLM (§6.3) |
| T-028 | VALIDE | — |
| T-029 | VALIDE | — |
| T-030 | VALIDE | — |
| T-031 | VALIDE | Deux paiements à préciser ; aucune écriture |
| T-032 | VALIDE | — |
| T-033 | VALIDE | Deux paiements à préciser ; catégorie normalisée |
| T-034 | VALIDE | — |
| T-035 | VALIDE | — |
| T-036 | VALIDE | — |
| T-037 | VALIDE | — |
| T-038 | VALIDE | — |
| T-039 | VALIDE | — |
| T-040 | VALIDE | — |
| T-041 | VALIDE | — |
| T-042 | VALIDE | — |
| T-043 | VALIDE | — |
| T-044 | VALIDE | — |
| T-045 | VALIDE | — |
| T-046 | VALIDE_AVEC_RESERVE | Pending explicite et `reason` ajoutés ; formulation non parseable par `apply_correction` |
| T-047 | VALIDE | Pending explicite et `reason` ajoutés |
| T-048 | VALIDE | Aperçu d’annulation, pas clarification |
| T-049 | VALIDE_AVEC_RESERVE | Intention `modify` ou `explain_finances` selon le pending non encore précisé |
| T-050 | VALIDE | — |
| T-051 | VALIDE | — |
| T-052 | VALIDE | — |
| T-053 | VALIDE | — |
| T-054 | VALIDE | — |
| T-055 | VALIDE | — |
| T-056 | VALIDE | — |
| T-057 | VALIDE | Aucune valeur retenue par le modèle |
| T-058 | VALIDE | Cas de référence LLM (§6.3) |
| T-059 | VALIDE | — |
| T-060 | VALIDE | Cas de référence LLM (§6.3) |

**Décompte :** 58 VALIDE, 2 VALIDE_AVEC_RESERVE, 0 INCORRECT, 0 NON_VERIFIABLE. Les deux réserves restantes dépendent d’un état conversationnel ou d’une décision métier non encore précisée ; elles ne sont pas forcées au statut VALIDE. Le gel final reste soumis à la validation humaine du Team Lead.

*Fin du document. Aucun code, aucune configuration, aucune dépendance, aucune migration, aucun secret, aucun appel API même gratuit, aucun benchmark exécuté, aucun résultat inventé, aucun mock présenté comme réel, aucun commit, push, merge ou déploiement. Aucun autre document existant n’a été modifié.*
