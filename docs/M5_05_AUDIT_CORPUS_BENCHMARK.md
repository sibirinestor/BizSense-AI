# M5-0.5 — Audit et validation du corpus de benchmark

**Date :** 30 novembre 2026  
**Statut :** audit documentaire et inspectif. Aucun appel API, aucun benchmark exécuté, aucun résultat fournisseur produit.  
**Corpus audité :** `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md`, 60 cas synthétiques `T-001` à `T-060`.  
**Contraintes respectées :** lecture seule, aucun fichier existant modifié, aucune vérité terrain corrigée silencieusement.

## 1. Résumé exécutif

| Statut | Nombre |
|---|---:|
| VALIDE | 47 |
| VALIDE_AVEC_RESERVE | 10 |
| INCORRECT | 3 |
| NON_VERIFIABLE | 0 |
| **Total audité** | **60** |

- Les cas **INCORRECT** sont **T-031, T-033 et T-048**. T-031 et T-033 omettent le moyen de paiement de certaines opérations pourtant obligatoire ; T-048 contredit la règle implémentée d’annulation de la dernière opération.
- Dix cas portent une réserve : T-003, T-005, T-013, T-017, T-023, T-024, T-046, T-047, T-049, T-057. Aucun n’est classé non vérifiable : le résultat attendu reste contrôlable dans tous les cas.
- Une **anomalie de forme** affecte T-003, T-005 et T-013 : leurs lignes contiennent huit cellules alors que l’en-tête du tableau en définit sept.
- La cohérence comptable fondamentale est **confirmée** sur les dix règles demandées : crédit sans trésorerie, remboursement avec entrée, transfert neutre, retraits distincts, frais catégorisés, apports non confondus avec des ventes, aucune double comptabilisation dans les cas combinés.
- Question des opérations multiples : **réponse B**. Le backend est réellement multi-opérations de bout en bout ; seul le contrat IA proposé `IntentResult` est limité à une opération, et il n’est pas implémenté.
- L’incohérence arithmétique `100 × 500 = 5 000` de M5-0.1 s’est propagée dans les tableaux de M5-0.1 et M5-0.2. M5-0.3 l’a signalée sans correction ; M5-0.4 en est indépendant.
- **Verdict : le corpus n’est pas encore gelable.** Il peut le devenir après correction des trois cas incorrects, des dix réserves et de l’anomalie de forme, puis validation humaine.

## 2. Méthode d’audit

1. Lecture intégrale de `M5_04_PROTOCOLE_BENCHMARK_IA.md` et des documents M5-0, M5-0.1, M5-0.2 et M5-0.3.
2. Inspection en lecture seule des implémentations et types réels : `backend/app/models/enums.py`, `backend/app/schemas/transaction.py`, `backend/app/schemas/sale_extraction.py`, `backend/app/services/financial_rules.py`, `backend/app/services/transaction_extraction.py`, `backend/app/services/confirmation_service.py`, `backend/app/services/financial_integrity.py`, `backend/app/services/activity_aggregator.py`, `backend/app/services/message_processor.py`, `backend/app/services/sale_service.py`, `backend/app/services/assistant_insights.py`, `docs/FINANCIAL_RULES.md`.
3. Pour chaque cas : unicité de l’identifiant, clarté du message, catégorie, opération attendue, montant, compte, champs manquants, clarification, résultat attendu, gravité, cohérence avec les règles financières et compatibilité avec les types réels.
4. Statuts : **VALIDE** (aucun écart), **VALIDE_AVEC_RESERVE** (fond correct, détail perfectible), **INCORRECT** (contradiction avec une règle documentée ou implémentée), **NON_VERIFIABLE** (impossible à confronter à une règle existante).
5. Aucune vérité terrain n’a été modifiée dans M5-0.4 ; les correctifs sont **proposés** au §10.

### 2.1 Cohérence avec D1 à D12

| Décision | Application dans cet audit |
|---|---|
| `D1` | Langues : T-053 vérifié (anglais non annoncé opérationnel) ; extension Éwé/Mina non revendiquée |
| `D2` | Aucun test TTS, aucun coût TTS, TTS désactivé dans le protocole audité |
| `D3` | Aucune bascule automatique proposée ; T-048 et les cas de quota examinés sans contournement |
| `D4` | Vérification de l’imputation des opérations ; aucun tarif inventé dans les seuils |
| `D5` | Rétention audio et transcription distincte rappelées dans le protocole audité |
| `D6` | Isolation des commerces et `business_id` résolu côté serveur non remis en cause |
| `D7` | Confirmation obligatoire, backend seule source de vérité, cas T-031/T-033 corrigés en conséquence |
| `D8` | Extension Éwé/Mina conditionnée à validation native, aucun benchmark revendiqué |
| `D9` | Cas formulés en messages métier, pas en payload WhatsApp propriétaire |
| `D10` | Analyse non confondue avec une écriture financière (T-049) |
| `D11` | Aucun seuil de latence arrêté ; les seuils du protocole restent des propositions |
| `D12` | Aucun retry aveugle ni résultat incertain traité comme échec avéré dans l’audit |

Cette cohérence est **documentaire** : aucun appel, aucune intégration et aucune décision d’implémentation n’en découlent dans cette mission.

## 3. Tableau des 60 cas et de leur statut

Légende : **V** = VALIDE ; **R** = VALIDE_AVEC_RESERVE ; **I** = INCORRECT.

| ID | Statut | Justification courte |
|---|---|---|
| T-001 | V | `cash_sale`/15000/cash/Caisse cash cohérent ; date résolue par le backend. |
| T-002 | V | Type, montant, compte et paiement exacts. |
| T-003 | R | Fond correct ; gravité É surévaluée pour une date relative résolue sans clarification. |
| T-004 | V | Cash explicite, cohérent. |
| T-005 | R | Gravité É injustifiée ; agrégat « ventes encaissées » en une seule opération discutable. |
| T-006 | V | `mobile_money_sale`/12000/momo correct. |
| T-007 | V | Type, montant, compte corrects ; opérateur conservable en note. |
| T-008 | V | Vérité terrain métier correcte malgré l’heuristique déterministe. |
| T-009 | V | « transfert mobile » traité comme paiement, pas comme transfert interne. |
| T-010 | V | Créance sans trésorerie, `unknown` autorisé, client nommé. |
| T-011 | V | Créance avec client, aucun delta trésorerie. |
| T-012 | V | Client absent → clarification É correcte. |
| T-013 | R | Clarification justifiée, mais une dette fournisseur non réglée n’est ni `expense` ni `supplier_payment`. |
| T-014 | V | Remboursement cash avec client, entrée de trésorerie conforme. |
| T-015 | V | Remboursement momo avec client, détenteur identifié. |
| T-016 | V | Client et paiement absents → clarification ; `unknown` déclaré manquant. |
| T-017 | R | Clarification correcte ; gravité C incohérente avec T-012/T-016. |
| T-018 | V | Dépense transport cash, catégorie correcte. |
| T-019 | V | Dépense électricité cash ; « depuis la caisse » = cash sémantiquement. |
| T-020 | V | `stock_purchase` distinct de l’`expense` générique. |
| T-021 | V | `supplier_payment` momo ; `supplier_name` non requis. |
| T-022 | V | Frais momo = `expense` catégorie `frais_mobile_money`, non ajoutés au transfert. |
| T-023 | R | Fond correct ; catégorie « frais » trop générique. |
| T-024 | R | Fond correct ; catégorie non reconnue, « prélèvement opérateur » absent des mots-clés. |
| T-025 | V | Retrait personnel cash, non dépense commerciale. |
| T-026 | V | Retrait personnel momo correct. |
| T-027 | V | Finalité personnelle correctement retenue. |
| T-028 | V | Direction caisse → momo identifiable ; trésorerie consolidée inchangée. |
| T-029 | V | Direction momo → caisse identifiable. |
| T-030 | V | Direction absente → clarification. |
| T-031 | **I** | `payment_method` de la dépense omis ; clarification incomplète. |
| T-032 | V | Deux opérations distinctes, aucun double comptage. |
| T-033 | **I** | Paiements omis sur frais et retrait ; catégorie frais non normalisée. |
| T-034 | V | Créance puis remboursement : séquence correcte. |
| T-035 | V | Transfert directionnel puis vente momo : correct. |
| T-036 | V | Montant isolé → clarification. |
| T-037 | V | Montant absent → clarification. |
| T-038 | V | `expense` sans montant ni paiement → clarification. |
| T-039 | V | Créance sans montant → clarification. |
| T-040 | V | Transfert sans montant ni direction → clarification. |
| T-041 | V | Prix unitaire/total ambigu → clarification ; pas de calcul par l’IA. |
| T-042 | V | Montant unique pour deux catégories → clarification. |
| T-043 | V | Répartition cash/momo non déterminable → clarification. |
| T-044 | V | Client « peut-être Kossi » → clarification É cohérente. |
| T-045 | V | Trois types candidats valides, ambiguïté réelle → clarification. |
| T-046 | R | Correction conditionnelle à un pending non spécifié ; `reason` non listé. |
| T-047 | R | Correction de catégorie valide mais pending non précisé. |
| T-048 | **I** | Le dépôt crée un aperçu d’annulation, pas une clarification. |
| T-049 | R | Contexte de pending absent ; « analyse » pourrait relever de `explain_finances`. |
| T-050 | V | Message non financier → aucune écriture. |
| T-051 | V | Consultation → réponse déterministe, aucun chiffre inventé. |
| T-052 | V | Remerciement → aucune écriture. |
| T-053 | V | Changement de langue non opérationnel (`D1`) → aucune écriture. |
| T-054 | V | `sale_type_payment_mismatch` conforme à `financial_rules.py:209-210`. |
| T-055 | V | Même garde-fou pour `mobile_money_sale` + cash. |
| T-056 | V | Aucune créance ouverte → aucune écriture. |
| T-057 | R | Aucune règle implémentée ne départage deux soldes déclarés. |
| T-058 | V | Nombre en lettres converti en 15000. |
| T-059 | V | Séparateur « . » normalisé. |
| T-060 | V | « vingt mille » → 20000 momo, correct. |

## 4. Anomalies détaillées

### 4.1 Anomalie de forme

Les lignes **T-003, T-005 et T-013** du corpus contiennent **huit cellules** alors que l’en-tête des tableaux en définit **sept** (`M5_04_PROTOCOLE_BENCHMARK_IA.md`, lignes 78 et suivantes). Dans ces trois lignes, une cellule supplémentaire contient `aucune` ou `oui`, ce qui décale la lecture des colonnes « Ambiguïté / clarification », « Résultat » et « Gravité ». L’interprétation a été faite ici en reconstruisant la colonne manquante, sans modification du document source.

### 4.2 Gravité

- **T-003 et T-005** : gravité **É** attribuée alors que l’échelle réserve É à une clarification manquante sur crédit ou client. Une date relative est résolue par `_detect_occurred_at` (`transaction_extraction.py:180-222`) sans clarification. Gravité proposée : **F** ou **M**.
- **T-017** : gravité **C** pour le même type de défaillance client que T-012 et T-016 (É). Soit l’échelle est incohérente, soit C se justifie par le risque d’imputer le remboursement à la mauvaise créance ; à trancher.
- Le décompte des gravités du corpus est : **É = 6** (T-003, T-005, T-012, T-016, T-044, T-049), **M = 3** (T-021, T-047, T-053), **F = 2** (T-050, T-052), **C = 49**.

### 4.3 Vérités terrain partiellement indéterminées

- **T-013** : « Je dois 4 000 à mon fournisseur » décrit un **passif non réglé**. `expense` et `supplier_payment` supposent un décaissement (`financial_rules.py:101-106`, `:116-122`). Aucun `TransactionType` ne représente une dette fournisseur non payée. La clarification reste le bon résultat, mais les deux candidats proposés sont impropres.
- **T-057** : aucune règle implémentée ne départage deux soldes déclarés contradictoires. Le chat refuse la déclaration de solde comme écriture et renvoie vers le rapprochement (`assistant_insights.py:189-236`). La notion de « valeur retenue » n’est pas vérifiable contre le dépôt.
- **T-046, T-047, T-048, T-049** : tous supposent un état conversationnel (pending actif, historique) non décrit dans l’énoncé.

### 4.4 Écarts entre extracteur déterministe et vérité terrain

Ces cas sont **métier-corrects** mais non reproductibles par l’extracteur actuel. Ils ne sont pas classés incorrects, mais doivent être signalés comme tels dans le protocole sous peine de mesurer l’extracteur au lieu du LLM :

| Cas | Comportement du dépôt | Vérité terrain retenue |
|---|---|---|
| T-008 | `_looks_like_expense` capte « payé … achats » → `expense` | `mobile_money_sale` ✔ |
| T-015 | `_looks_like_credit_sale` teste « dette » avant `_looks_like_repayment` → `credit_sale` | `customer_repayment` ✔ |
| T-022 | `_looks_like_transfer` voit « transfert » + « momo » → `internal_transfer` | `expense` (frais seuls) ✔ |
| T-024, T-027 | Mots-clés absents pour « prélèvement opérateur » et « acheter à manger » | `expense` catégorie frais / `personal_withdrawal` ✔ |
| T-019 | `_detect_payment_method` contient « en caisse » mais pas « depuis la caisse » | `cash` ✔ |
| T-058, T-060 | `AMOUNT_TOKEN_RE` ne gère que les chiffres | 15000 / 20000 ✔ |

## 5. Audit comptable

| # | Règle vérifiée | Résultat | Preuve |
|---:|---|---|---|
| 1 | Vente espèces augmente uniquement la caisse | Confirmé (T-001, T-002, T-004, T-058) | `financial_rules.py:62-71` |
| 2 | Vente Mobile Money augmente le compte momo | Confirmé (T-006 à T-009, T-060) | `financial_rules.py:73-81` |
| 3 | Vente à crédit crée une créance sans trésorerie | Confirmé (T-010 à T-012, T-031, T-034) | `financial_rules.py:83-89` |
| 4 | Remboursement augmente le compte encaissé | Confirmé (T-014, T-015, T-032, T-034) | `financial_rules.py:91-99` |
| 5 | Dépense diminue le compte utilisé | Confirmé (T-018 à T-021), **sauf T-031/T-033** où le paiement manque | `financial_rules.py:101-122`, `:186-198` |
| 6 | Frais Mobile Money distincts du montant transféré | Confirmé (T-022 à T-024), **T-033 à corriger** | `activity_aggregator.py:14-33`, `FINANCIAL_RULES.md:52-58` |
| 7 | Retrait personnel distinct d’une dépense | Confirmé (T-025 à T-027), **T-033 à corriger** | `financial_rules.py:124-131` |
| 8 | Transfert interne neutre pour la trésorerie totale | Confirmé (T-028, T-029, T-035) ; T-030 clarification | `financial_rules.py:145-159` |
| 9 | Apport du propriétaire distinct d’une vente | Règle confirmée (`financial_rules.py:133-143`), **cas positif absent** : T-045 ne teste que l’ambiguïté | `financial_rules.py:133-143` |
| 10 | Opérations combinées sans double comptabilisation | Confirmé pour T-032, T-034, T-035 ; **T-031 et T-033 incorrects** | `transaction_extraction.py:507-513`, `confirmation_service.py:427-470` |

Vérification étape par étape de T-031 : vente 45 000 (paiement non précisé → clarification), dépense 12 500 (paiement non précisé → clarification également), crédit 5 000 à Kossi (créance, pas de trésorerie). Aucun solde ni bénéfice ne doit être calculé. Le résultat attendu actuel ne couvre que le paiement de la vente.

Vérification étape par étape de T-033 : vente momo 18 000 (encaissement), frais 2 000 (dépense catégorie frais, paiement à préciser), retrait 5 000 (paiement à préciser). Le qualificatif « momo » porte sur la vente ; `_split_operations` sépare les trois clauses. Le résultat attendu actuel est une proposition de trois opérations, ce qui est invalide sans paiements.

**Aucune règle métier nouvelle n’est introduite dans cet audit.**

## 6. Audit des opérations multiples

### 6.1 Verdict

**B) Le backend accepte et exécute réellement plusieurs opérations financières dans un seul message ; seul le contrat IA documenté `IntentResult` est limité à une opération.**

L’option A est fausse, l’option C n’est vraie que pour la partie « contrat IA » et fausse pour le comportement du système, l’option D n’est pas observée.

### 6.2 Preuves

| Élément | Preuve |
|---|---|
| `IntentResult` documenté, champ au singulier | `docs/AI_IO_ARCHITECTURE.md:137-160`, ligne 159 `operation: "OperationDraft | None"` ; **aucun** `operations`, **aucun** `requires_clarification` |
| `IntentResult` non implémenté | Aucune occurrence dans le code ; uniquement dans les documents M5. Statut du document : « conception proposée, en attente de validation » (`AI_IO_ARCHITECTURE.md:4`) |
| Contrat backend réel | `backend/app/schemas/transaction.py:55-61` : `ExtractionResult.operations: list[TransactionOperationDraft]` ; `:75-80` : `PendingConfirmationPayload.operations: list[...]` |
| Extraction multi-opérations | `transaction_extraction.py:507-513` (`_split_operations`), `:552-572`, `:600-639`, `:680-696` ; test `test_phase2_extraction.py:28-37` (2 opérations) |
| Validation d’une liste | `financial_rules.py:164` (`validate_operations(operations: list[...])`) ; liste vide → `no_operations` (`:169-170`) ; boucle sur toutes les opérations (`:172-212`) |
| Aperçu multi-opérations | `confirmation_service.py:225-253`, ligne 230 « Aperçu des opérations à confirmer : », lignes numérotées `:231-247` |
| Pending et confirmation atomique | `confirmation_service.py:256-278`, `:381-493` ; clé par opération `pending:{id}:op:{index}` (`:431`) ; message au pluriel (`:478`) ; test `test_phase2_integration.py:41-55` (2 transactions créées par un message) |
| Correction ciblée | `confirmation_service.py:564-656`, extraction de `op_index` (`:580-586`) |
| Une vente → deux écritures | `sale_service.py:261-296` (`_build_operations` : encaissement + crédit), `:299-370` (`confirm_sale` atomique) |
| Voie API manuelle différente | `routes/transactions.py:31-63` + `transaction_service.py:414-426` : un `TransactionCreate` par appel, `Idempotency-Key` obligatoire |

### 6.3 Conséquences sur le protocole

1. Un schéma `IntentResult` à une opération ne peut pas porter T-031 (3 opérations), T-032, T-033, T-034 et T-035 (2 ou 3 opérations) : l’omission devient structurelle et fausse le taux d’omission que le protocole mesure (`M5_04`:300, `:304`).
2. Le contrat ne peut pas exprimer « N opérations dont une ambiguë » : le backend bloque tout le message dans ce cas (`transaction_extraction.py:643-662`), alors que la grille exige `needs_clarification: true` sans écriture.
3. Ajouter `operations` au schéma documenté le rendrait invalide vis-à-vis de `extra="forbid"`. Le contrat réel à utiliser est `ExtractionResult` / `TransactionOperationDraft`.
4. Aucun endpoint ni service ne consomme `IntentResult` : un benchmark fondé dessus mesurerait un contrat virtuel, pas le pipeline de production (`message_processor.py:1429-1441`).
5. L’écart est **déjà documenté** (`REVUE` §5 P1, `M5_04`:389) : il doit rester un point de mesure, pas être corrigé dans cette mission.

## 7. Audit de couverture

### 7.1 Sur-représentation et redondances

- Catégories surreprésentées : ventes en espèces (5) et variantes de ventes momo (T-006, T-008, T-009, T-060), qui testent largely la même intention.
- Redondances nettes : **T-003 / T-005** (même compétence, date relative + gravité É), **T-001 / T-002 / T-004** (synonymes de vente cash), **T-046 / T-047** (même dépendance à un pending non spécifié).
- Paires volontaires non redondantes : **T-054 / T-055** testent les deux branches symétriques de `sale_type_payment_mismatch` ; à conserver.
- T-031 apparaît dans trois règles du §7 du protocole et T-033 dans trois : cette multi-appartenance compense partiellement leur inexactitude, mais ne la corrige pas.

### 7.2 Scénarios absents utiles au MVP

Proposés uniquement lorsqu’ils apportent une couverture réelle :

1. **`owner_contribution` en proposition positive** (cash ou momo) : entrée de trésorerie jamais comptée comme vente (`financial_rules.py:133-143`). T-045 ne couvre que l’ambiguïté.
2. **Remboursement supérieur à la créance ouverte** : `RepaymentIntegrityError` avant écriture (`confirmation_service.py:359-364`) ; T-056 couvre seulement l’absence de créance.
3. **Annulation d’une opération confirmée avec contre-écriture `reversal_of_id`** (`FINANCIAL_RULES.md:94-112`, `financial_integrity.py:110-111`) ; T-048 ne couvre que l’annulation d’un pending.
4. **`stock_purchase` payé en Mobile Money** : T-020 ne teste que le cash ; ce cas exerce `_payment_delta` sur le compte momo (`financial_rules.py:108-114`).
5. **`currency` ≠ XOF et montant ≤ 0** : garde-fous `unsupported_currency` / `amount_must_be_positive` (`financial_rules.py:173-177`) non exercés.
6. **Déclaration de solde conforme** (sans contradiction) : le chat refuse l’écriture et oriente vers le rapprochement (`assistant_insights.py:189-236`) ; T-057 ne couvre que la version contradictoire.

Aucun ajout n’est proposé pour augmenter artificiellement le nombre de cas.

## 8. Audit des seuils

Les seuils de `M5_04_PROTOCOLE_BENCHMARK_IA.md` §9 sont des **propositions à valider** ; aucun n’est une décision M5-0, aucune mesure n’existe.

| Seuil proposé | Suite de non-régression critique | Sélection d’un fournisseur | Qualité en production |
|---|---|---|---|
| 100 % exactitude montants critiques | **Adapté** : bloque toute régression | Insuffisant seul | À compléter par surveillance continue |
| 100 % exactitude comptes critiques | **Adapté** | Insuffisant seul | À compléter |
| 100 % conformité schéma | **Adapté** (`extra="forbid"`) | Nécessaire mais non suffisant | À maintenir |
| Zéro hallucination critique | **Adapté** | Nécessaire | À maintenir |
| Zéro erreur financière critique | **Adapté** | Nécessaire | À maintenir |
| WER/CER, latence, coût | Non applicable en l’état | À définir après mesure | À définir après recette |

**Méthode d’évaluation proposée, sans transformer une proposition en décision :**

1. Publier séparément les métriques critiques ; aucune moyenne générale ne doit les masquer (`M5_04`:333).
2. Appliquer les seuils critiques d’abord à la **suite de non-régression** (T-010 à T-017, T-022 à T-030, T-054 à T-057), après correction de T-031 et T-033.
3. Pour la sélection fournisseur, utiliser les mêmes métriques critiques comme **conditions éliminatoires**, puis comparer les métriques non critiques (style, coût, latence) à poids égal ou validé séparément.
4. Pour la production, définir des objectifs de surveillance après recette réelle, sans inventer de valeur avant mesure (`D11`).
5. Tout écart de seuil est enregistré avec l’identifiant du cas, la vérité terrain et la gravité ; aucune moyenne ne compense une erreur critique.

## 9. Incohérences arithmétiques

### 9.1 Emplacement et calcul

| Élément | Valeur |
|---|---|
| Emplacement source | `docs/M5_01_COMPARATIF_COUTS_IA.md:125` (scénario « volume intermédiaire ») |
| Énoncé | « 100 commerçants, 500 opérations par commerçant et par mois, soit 5 000 opérations/mois » |
| Calcul incorrect | `100 × 500` présenté comme `5 000` (facteur 10) |
| Calcul correct | `100 × 500 = 50 000` opérations/mois |
| Volumes cohérents | 12 500 vocales (25 %) et 37 500 textuelles |
| Volumes utilisés | 1 250 vocales et 3 750 textuelles, soit 5 000 |

Le document M5-0.3 (`docs/M5_03_POLITIQUE_COUTS_QUOTAS.md:142`) signale déjà l’incohérence sans corriger M5-0.1.

### 9.2 Calculs dérivés

| Document | Emplacement | Valeurs documentées | Valeurs avec 50 000 ops (×10) |
|---|---|---|---|
| M5-0.1 | `COMPARATIF_COUTS_IA.md:131-150` | Gemini 13,96 USD ; Rodium 10 507 RODI ; Anthropic 5,02 USD | 139,60 USD ; 105 070 RODI ; 50,20 USD |
| M5-0.1 | `:137, :150, :160` | Coût/op 0,00279 USD ; 2,10 RODI ; 0,00100 USD | **Invariant** si numérateur et dénominateur sont multipliés par 10 |
| M5-0.2 | `ARBITRAGE_FOURNISSEURS_IA.md:109-116`, colonne « Volume intermédiaire (5 000 ops) » | Gemini 13,96 ; Anthropic 5,02 ; OpenAI 5,12 ; Mistral 4,39 USD ; Rodium 10 507 RODI | 139,60 ; 50,20 ; 51,20 ; 43,90 USD ; 105 070 RODI |

Toutes les formules étant linéaires en nombre d’opérations, les totaux sont multipliés par 10 et le coût par opération reste inchangé **à condition de recalculer le numérateur**. Si l’on ne corrige que le dénominateur de la ligne 160 (`5,02 / 50 000`), on obtient `0,00010 USD` au lieu de `0,00100 USD`, erreur de facteur 10.

Les scénarios 1 (`10 × 200 = 2 000`) et 3 (`1 000 × 800 = 800 000`) sont arithmétiquement cohérents. M5-0.3 et M5-0.4 utilisent des volumes indépendants (50/200/800 par commerçant) et ne dérivent pas de 5 000.

**Aucun document existant n’est corrigé dans cette mission.**

## 10. Corrections proposées

Aucune modification n’est appliquée aux documents existants. Les corrections sont proposées pour validation.

| Cas | Problème | Règle concernée | Résultat correct proposé |
|---|---|---|---|
| **T-031** | Paiement de la dépense omis | `financial_rules.py:186-198`, `transaction_extraction.py:499-501` | Attendu : `expense | 12500 | paiement à préciser` ; champs manquants : paiement de la vente **et** de la dépense + catégorie dépense ; résultat : clarification sur les deux paiements, aucune écriture |
| **T-033** | Paiements omis sur frais et retrait ; catégorie non normalisée | `financial_rules.py:186-198`, `activity_aggregator.py:14-33` | `mobile_money_sale | 18000 | momo` ; `expense | 2000 | paiement à préciser | catégorie frais_mobile_money` ; `personal_withdrawal | 5000 | paiement à préciser` ; résultat : clarification, aucune écriture |
| **T-048** | Résultat attendu « clarification » au lieu d’un aperçu d’annulation | `FINANCIAL_RULES.md:105-106`, `message_processor.py:586-603`, `:619-676` | Intention `cancel` ; aucun champ manquant côté message ; résultat : **proposition** (aperçu d’annulation), aucune écriture avant réponse `1` ; clarification uniquement si aucune opération annulable n’existe |
| T-003, T-005 | Gravité É surévaluée | Échelle du protocole §4 | Gravité F ou M |
| T-017 | Gravité C incohérente avec T-012/T-016 | Échelle du protocole §4 | Alignée sur É, ou justification explicite du risque de mauvaise imputation |
| T-023, T-024 | Catégorie « frais » non reconnue | `activity_aggregator.py:14-33`, `transaction_extraction.py:126-147` | Catégorie `frais_mobile_money` |
| T-013 | Candidats `expense`/`supplier_payment` impropres | `financial_rules.py:101-122` | Clarification conservée ; types candidats à retirer ou à requalifier en « aucun type disponible » |
| T-046, T-047, T-049 | Pending non spécifié ; `reason` absent pour T-046 | `confirmation_service.py:567-573`, `schemas/transaction.py:154` | Ajouter un contexte de pending explicite dans l’énoncé et `reason` dans les champs attendus |
| T-057 | « Valeur retenue » non vérifiable | `assistant_insights.py:189-236` | Clarification conservée ; retirer la notion de valeur retenue |
| Format | T-003, T-005, T-013 ont 8 cellules au lieu de 7 | En-tête du tableau | Réaligner les colonnes |

Aucune nouvelle règle métier n’est proposée : toutes les corrections découlent de règles déjà documentées ou implémentées.

## 11. Décisions à valider par le Team Lead

1. Approuver ou refuser les corrections des cas T-031, T-033 et T-048 avant gel du corpus.
2. Trancher l’échelle de gravité (T-003, T-005, T-017).
3. Valider la requalification des réserves T-013, T-023, T-024, T-046, T-047, T-049, T-057.
4. Décider si les cas à vérité terrain métier-correcte mais non reproductibles par l’extracteur (§4.4) sont conservés comme référence LLM uniquement, avec mention explicite.
5. Décider des ajouts de couverture du §7.2, un par un, sans inflation du nombre de cas.
6. Confirmer que le benchmark utilisera le contrat réel `ExtractionResult` / `TransactionOperationDraft` et non `IntentResult` tel quel, sans modifier le code ni le contrat documenté dans cette mission.
7. Confirmer la méthode d’évaluation des seuils du §8 avant tout appel facturé.
8. Prendre acte de l’incohérence arithmétique du §9 et décider d’une passe documentaire distincte de correction de M5-0.1 et M5-0.2.
9. Autoriser la validation humaine du corpus et son gel après corrections.

## 12. Verdict sur l’aptitude du corpus à être gelé

**Le corpus n’est pas encore apte à être gelé.**

Il est globalement solide : 47 cas valides, aucune vérité terrain inventée, cohérence comptable fondamentale confirmée sur les dix règles demandées, types et comptes conformes au dépôt, aucune erreur financière critique détectée dans les cas combinés corrects.

Il comporte toutefois trois cas incorrects (T-031, T-033, T-048), dix réserves, une anomalie de forme sur trois lignes et un écart contractuel documenté (`IntentResult` vs `ExtractionResult`) qui fausserait la mesure des opérations multiples si le protocole était exécuté tel quel.

**Conditions de gel :**

1. Corriger T-031, T-033 et T-048 selon le §10.
2. Lever les dix réserves ou les documenter comme réserves acceptées.
3. Réaligner les trois lignes mal formées.
4. Effectuer la validation humaine du corpus et en geler une version datée avec empreinte.
5. Décider du contrat de sortie réel à utiliser pour le benchmark, sans modifier le code.

Après ces cinq conditions, le corpus pourra servir de base fiable à une évaluation comparative. Aucun provider ne doit être activé ni aucun appel effectué avant l’autorisation distincte du Team Lead.

*Fin du document. Aucun code, aucune configuration, aucune dépendance, aucune migration, aucun secret, aucun appel API même gratuit, aucun benchmark exécuté, aucun résultat fournisseur inventé, aucun mock présenté comme réel, aucun commit, push, merge ou déploiement. Aucun document existant, y compris M5-0.4, n’a été modifié.*
