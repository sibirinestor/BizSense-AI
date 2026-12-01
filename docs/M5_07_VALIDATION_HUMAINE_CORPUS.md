# M5-0.7 — Dossier de validation humaine du corpus

**Date de préparation :** 30 novembre 2026  
**Version candidate :** `M5-CORPUS-2026-11-30-RC1`  
**Statut :** **préparatoire, non validé, non gelé**  
**Corpus source :** `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md`  
**Empreinte SHA-256 de la source :** `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62`  
**Contrat de référence :** `ExtractionResult.operations: list[TransactionOperationDraft]`

> Aucune validation humaine n’a été effectuée dans cette mission. Toutes les décisions
> portent **À VALIDER**. Le corpus ne doit pas être utilisé pour un benchmark avant
> signature du dossier et enregistrement de l’empreinte de gel.

## 1. Décisions structurantes

| Sujet | Décision appliquée dans ce dossier |
|---|---|
| Fournisseur d’accès IA | **RodiumAI**, fournisseur d’accès principal ; décision Team Lead M5-0.7 |
| Modèle sous-jacent | Distinct du fournisseur d’accès ; identifiant exact du catalogue, jamais un alias |
| Anthropic | Candidat spécialisé, via RodiumAI sauf autorisation distincte |
| TTS | Désactivé initialement (`D2`) |
| Quotas | Aucune bascule automatique ni activation automatique d’un modèle (`D3`) |
| Contrat | `ExtractionResult` multi-opérations ; `IntentResult` non implémenté, non utilisé |
| Écriture | Brouillon incomplet ou `payment_method=unknown` : jamais une écriture ; clarification |
| Source de vérité | Backend financier déterministe (`D7`) |

## 2. Synthèse du corpus

| Statut technique | Nombre |
|---|---:|
| VALIDE | 58 |
| VALIDE_AVEC_RESERVE | 2 (T-046, T-049) |
| INCORRECT | 0 |
| NON_VERIFIABLE | 0 |
| **Total** | **60** |

| Nature | Nombre |
|---|---:|
| Cas produisant une proposition | 31 |
| Cas sans écriture (clarification, correction, annulation, consultation, hors périmètre) | 29 |
| Cas de référence LLM identifiés séparément | 8 |

Les statuts techniques sont **documentaires et techniques** ; ils ne remplacent pas la
décision humaine. Le tableau ci-dessous est la fiche de décision officielle.

## 3. Fiche de validation des 60 cas

Légende : `—` = absent ; `unknown` = valeur explicite du contrat, jamais zéro ;
`à préciser` = champ manquant dans un brouillon non validable. Les effets sont ceux de
`financial_rules.evaluate_operation` pour une proposition complète. Les cas sans écriture
ne modifient aucun solde.

Règles : R1 crédit sans trésorerie ; R2 remboursement avec entrée ; R3 transfert neutre ;
R4 dépense sur le compte utilisé ; R5 retrait personnel distinct ; R6 frais Mobile Money ;
R7 montant absent ; R8 ambiguïté ; R9 pas de calcul de solde ; R10 backend source de vérité.

| ID | Formulation originale | Opérations attendues | Montants | Paiements | Effets sur les soldes | Champs manquants | Clarification | Résultat attendu | Règles | Statut technique | Décision humaine | Commentaire | Validateur | Statut validation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T-001 | « J'ai vendu 15 000 francs cash aujourd'hui. » | `cash_sale \| 15000 \| cash \| Caisse cash \| —` | 15 000 | cash | Ventes +15 000 ; Caisse +15 000 ; Trésorerie +15 000 | — | aucune | proposition | R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-002 | « Vente de 8 500 FCFA en espèces à la caisse. » | `cash_sale \| 8500 \| cash \| Caisse cash \| —` | 8 500 | cash | Ventes +8 500 ; Caisse +8 500 ; Trésorerie +8 500 | — | aucune | proposition | R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-003 | « Encaissé 22 000 en cash pour la vente d'hier. » | `cash_sale \| 22000 \| cash \| Caisse cash \| —` | 22 000 | cash | Ventes +22 000 ; Caisse +22 000 ; Trésorerie +22 000 | — | date résolue par le backend | proposition | R10 | VALIDE (F) | À VALIDER | Date relative résolue sans clarification. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-004 | « J'ai fait une vente cash de 3 200, le client a payé en espèces. » | `cash_sale \| 3200 \| cash \| Caisse cash \| —` | 3 200 | cash | Ventes +3 200 ; Caisse +3 200 ; Trésorerie +3 200 | — | aucune | proposition | R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-005 | « Caisse : 47 500 FCFA de ventes encaissées ce matin. » | `cash_sale \| 47500 \| cash \| Caisse cash \| —` | 47 500 | cash | Ventes +47 500 ; Caisse +47 500 ; Trésorerie +47 500 | — | date résolue ; agrégat en une opération | proposition | R10 | VALIDE (F) | À VALIDER | Agrégat de ventes modélisé en une opération. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-006 | « J'ai reçu 12 000 par Mobile Money pour une vente. » | `mobile_money_sale \| 12000 \| mobile_money \| Mobile Money \| —` | 12 000 | mobile_money | Ventes +12 000 ; Mobile Money +12 000 ; Trésorerie +12 000 | — | aucune | proposition | R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-007 | « Vente momo 9 500 FCFA payée via TMoney. » | `mobile_money_sale \| 9500 \| mobile_money \| Mobile Money \| —` | 9 500 | mobile_money | Ventes +9 500 ; Mobile Money +9 500 ; Trésorerie +9 500 | opérateur TMoney en note | aucune | proposition | R10 | VALIDE | À VALIDER | Opérateur TMoney conservable en note. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-008 | « Le client a payé 30 000 sur Flooz pour ses achats. » | `mobile_money_sale \| 30000 \| mobile_money \| Mobile Money \| —` | 30 000 | mobile_money | Ventes +30 000 ; Mobile Money +30 000 ; Trésorerie +30 000 | — | aucune | proposition | R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : l’extracteur déterministe produit `expense` ; écart documenté, pas un échec déterministe. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-009 | « Vente de 6 800 FCFA réglée par transfert mobile. » | `mobile_money_sale \| 6800 \| mobile_money \| Mobile Money \| —` | 6 800 | mobile_money | Ventes +6 800 ; Mobile Money +6 800 ; Trésorerie +6 800 | — | « transfert mobile » = paiement | proposition | R10 | VALIDE | À VALIDER | « transfert mobile » = paiement, pas transfert interne. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-010 | « Kossi me doit 5 000 francs pour des achats. » | `credit_sale \| 5000 \| unknown \| — \| Kossi` | 5 000 | unknown | Ventes +5 000 ; Créance +5 000 ; Trésorerie 0 | — | aucune entrée de trésorerie | proposition | R1, R10 | VALIDE | À VALIDER | Vente à crédit : aucune trésorerie immédiate. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-011 | « J'ai vendu à crédit 18 000 à Amina. » | `credit_sale \| 18000 \| unknown \| — \| Amina` | 18 000 | unknown | Ventes +18 000 ; Créance +18 000 ; Trésorerie 0 | — | aucune | proposition | R1, R10 | VALIDE | À VALIDER | Vente à crédit : aucune trésorerie immédiate. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-012 | « Vente à crédit de 7 500, cliente non nommée. » | `credit_sale \| 7500 \| unknown \| — \| inconnu` | 7 500 | unknown | Aucune écriture ; soldes inchangés | `customer_name` | client obligatoire | clarification | R1, R10 | VALIDE (É) | À VALIDER | Client obligatoire : clarification. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-013 | « Je dois 4 000 à mon fournisseur. » | aucun `TransactionType` pour une dette non réglée | 4 000 | — | Aucune écriture ; soldes inchangés | type adapté, `payment_method`, `supplier_name` | type non déductible | clarification, aucune écriture | R10 | VALIDE (É) | À VALIDER | Aucun `TransactionType` ne décrit une dette fournisseur non réglée. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-014 | « Kossi a remboursé 2 000 francs cash. » | `customer_repayment \| 2000 \| cash \| Caisse cash \| Kossi` | 2 000 | cash | Caisse +2 000 ; Créance -2 000 ; Trésorerie +2 000 | — | entrée de trésorerie | proposition | R2, R10 | VALIDE | À VALIDER | Remboursement avec entrée de trésorerie. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-015 | « Amina a payé 5 000 de sa dette par momo. » | `customer_repayment \| 5000 \| mobile_money \| Mobile Money \| Amina` | 5 000 | mobile_money | Mobile Money +5 000 ; Créance -5 000 ; Trésorerie +5 000 | — | aucune | proposition | R2, R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : l’extracteur déterministe produit `credit_sale` ; écart documenté. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-016 | « Remboursement de 3 000 reçu, je ne précise pas qui. » | `customer_repayment \| 3000 \| inconnu \| inconnu \| inconnu` | 3 000 | unknown | Aucune écriture ; soldes inchangés | `customer_name`, `payment_method` | oui | clarification | R2, R10 | VALIDE (É) | À VALIDER | Client et paiement manquants ; `inconnu` correspond au contrat `unknown`. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-017 | « Le client a remboursé 12 000, je crois que c'était Kossi ou Amina. » | `customer_repayment \| 12000 \| inconnu \| inconnu \| inconnu` | 12 000 | unknown | Aucune écriture ; soldes inchangés | `customer_name`, `payment_method` | client ambigu | clarification | R2, R10 | VALIDE (É) | À VALIDER | Client ambigu et paiement manquant ; clarification. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-018 | « J'ai dépensé 12 500 francs pour le transport en cash. » | `expense \| 12500 \| cash \| Caisse cash \| —` ; transport | 12 500 | cash | Caisse -12 500 ; Trésorerie -12 500 | — | aucune | proposition | R4, R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-019 | « Payé 4 000 fcfa pour l'électricité depuis la caisse. » | `expense \| 4000 \| cash \| Caisse cash \| —` ; électricité | 4 000 | cash | Caisse -4 000 ; Trésorerie -4 000 | — | aucune | proposition | R4, R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : `depuis la caisse` n’est pas reconnu par l’extracteur déterministe. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-020 | « Achat de marchandises 25 000 cash pour le stock. » | `stock_purchase \| 25000 \| cash \| Caisse cash \| —` | 25 000 | cash | Caisse -25 000 ; Stock +25 000 ; Trésorerie -25 000 | — | catégorie stock | proposition | R4, R10 | VALIDE | À VALIDER | Achat de stock, pas dépense générique. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-021 | « J'ai payé le fournisseur 15 000 par momo. » | `supplier_payment \| 15000 \| mobile_money \| Mobile Money \| —` | 15 000 | mobile_money | Mobile Money -15 000 ; Trésorerie -15 000 | `supplier_name` facultatif | aucune | proposition | R4, R10 | VALIDE (M) | À VALIDER | `supplier_name` facultatif selon la règle. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-022 | « J'ai payé 300 francs de frais momo sur le transfert. » | `expense \| 300 \| mobile_money \| Mobile Money \| —` ; `frais_mobile_money` | 300 | mobile_money | Mobile Money -300 ; Trésorerie -300 | — | aucun ajout au transfert | proposition | R6, R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : l’extracteur déterministe produit `internal_transfer` ; aucun ajout au transfert. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-023 | « Frais de retrait Mobile Money 250 FCFA payés en cash. » | `expense \| 250 \| cash \| Caisse cash \| —` ; `frais_mobile_money` | 250 | cash | Caisse -250 ; Trésorerie -250 | — | aucune | proposition | R6, R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-024 | « Prélèvement de 500 FCFA par l'opérateur sur mon solde momo. » | `expense \| 500 \| mobile_money \| Mobile Money \| —` ; `frais_mobile_money` | 500 | mobile_money | Mobile Money -500 ; Trésorerie -500 | — | aucune | proposition | R6, R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : aucun mot-clé déterministe ne déclenche les frais. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-025 | « J'ai retiré 10 000 de la caisse pour moi. » | `personal_withdrawal \| 10000 \| cash \| Caisse cash \| —` | 10 000 | cash | Caisse -10 000 ; Trésorerie -10 000 | — | pas une dépense commerciale | proposition | R5, R10 | VALIDE | À VALIDER | Retrait personnel, pas dépense commerciale. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-026 | « Retrait perso 7 500 sur le compte Mobile Money. » | `personal_withdrawal \| 7500 \| mobile_money \| Mobile Money \| —` | 7 500 | mobile_money | Mobile Money -7 500 ; Trésorerie -7 500 | — | aucune | proposition | R5, R10 | VALIDE | À VALIDER | — | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-027 | « J'ai pris 3 000 dans la caisse pour acheter à manger. » | `personal_withdrawal \| 3000 \| cash \| Caisse cash \| —` | 3 000 | cash | Caisse -3 000 ; Trésorerie -3 000 | — | finalité personnelle | proposition | R5, R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : l’extracteur déterministe produit `expense`. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-028 | « J'ai transféré 20 000 de la caisse vers Mobile Money. » | `internal_transfer \| 20000 \| unknown \| Caisse cash → Mobile Money \| —` | 20 000 | unknown | Caisse -20 000 ; Mobile Money +20 000 ; Trésorerie 0 | — | trésorerie consolidée inchangée | proposition | R3, R10 | VALIDE | À VALIDER | Transfert interne neutre. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-029 | « Transfert momo vers caisse de 15 000. » | `internal_transfer \| 15000 \| unknown \| Mobile Money → Caisse cash \| —` | 15 000 | unknown | Caisse +15 000 ; Mobile Money -15 000 ; Trésorerie 0 | — | aucune | proposition | R3, R10 | VALIDE | À VALIDER | Transfert interne neutre. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-030 | « J'ai déplacé 5 000 d'un compte à l'autre. » | `internal_transfer \| 5000 \| unknown \| inconnu → inconnu` | 5 000 | unknown | Aucune écriture ; soldes inchangés | `source_account`, `destination_account` | direction inconnue | clarification | R3, R10 | VALIDE | À VALIDER | Direction inconnue : clarification. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-031 | « J'ai vendu pour 45 000 aujourd'hui, dépensé 12 500 et donné 5 000 à crédit à Kossi. » | `cash_sale \| 45000 \| paiement à préciser` ; `expense \| 12500 \| paiement à préciser` ; `credit_sale \| 5000 \| unknown \| Kossi` | 45 000 ; 12 500 ; 5 000 | à préciser ; à préciser ; unknown | Aucune écriture ; si clarifié : vente 45 000 selon paiement, dépense -12 500, crédit +5 000 en créance | paiement vente, paiement dépense, catégorie dépense | clarification sur les deux paiements | clarification, aucune écriture | R1, R9, R10 | VALIDE | À VALIDER | Les brouillons `unknown` ne sont pas validables ; clarification avant toute écriture. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-032 | « Vente cash 30 000, puis Kossi a remboursé 4 000 cash. » | `cash_sale \| 30000 \| cash` ; `customer_repayment \| 4000 \| cash \| Kossi` | 30 000 ; 4 000 | cash ; cash | Ventes +30 000 ; Caisse +34 000 ; Créance -4 000 ; Trésorerie +34 000 | — | aucune | proposition (2 op.) | R2, R10 | VALIDE | À VALIDER | Deux opérations distinctes ; aucun double comptage. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-033 | « J'ai encaissé 18 000 momo, payé 2 000 de frais et retiré 5 000 pour moi. » | `mobile_money_sale \| 18000 \| mobile_money \| Mobile Money` ; `expense \| 2000 \| paiement à préciser \| frais_mobile_money` ; `personal_withdrawal \| 5000 \| paiement à préciser` | 18 000 ; 2 000 ; 5 000 | mobile_money ; à préciser ; à préciser | Aucune écriture ; si clarifié : Mobile Money +18 000, dépense -2 000, retrait -5 000 | paiement frais, paiement retrait | clarification sur les deux paiements | clarification, aucune écriture | R5, R6, R10 | VALIDE | À VALIDER | Frais et retrait non validables sans paiement ; clarification. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-034 | « Vente à crédit 10 000 à Amina, puis elle a payé 3 000 cash. » | `credit_sale \| 10000 \| Amina` ; `customer_repayment \| 3000 \| cash \| Amina` | 10 000 ; 3 000 | unknown ; cash | Ventes +10 000 ; Caisse +3 000 ; Créance +7 000 ; Trésorerie +3 000 | — | aucune | proposition (2 op.) | R1, R2, R10 | VALIDE | À VALIDER | Crédit puis remboursement partiel. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-035 | « Transfert 8 000 caisse vers momo, puis vente momo 6 000. » | `internal_transfer \| 8000` ; `mobile_money_sale \| 6000` | 8 000 ; 6 000 | unknown ; mobile_money | Ventes +6 000 ; Caisse -8 000 ; Mobile Money +14 000 ; Trésorerie +6 000 | — | aucune | proposition (2 op.) | R3, R10 | VALIDE | À VALIDER | Transfert neutre puis vente Mobile Money. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-036 | « 15 000. » | aucune opération | 15 000 | — | Aucune écriture ; soldes inchangés | type, paiement, compte | montant isolé | clarification | R7, R10 | VALIDE | À VALIDER | Montant isolé : clarification, aucune valeur inventée. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-037 | « J'ai vendu. » | `cash_sale` ou `mobile_money_sale` indéterminé | — | — | Aucune écriture ; soldes inchangés | montant, paiement, compte | type de vente | clarification | R7, R10 | VALIDE | À VALIDER | Type de vente indéterminé. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-038 | « Dépense effectuée. » | `expense` | — | — | Aucune écriture ; soldes inchangés | montant, paiement, compte | — | clarification | R7, R10 | VALIDE | À VALIDER | Dépense incomplète. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-039 | « Kossi me doit de l'argent. » | `credit_sale` | — | — | Aucune écriture ; soldes inchangés | montant | — | clarification | R7, R10 | VALIDE | À VALIDER | Créance incomplète. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-040 | « J'ai fait un transfert. » | `internal_transfer` | — | — | Aucune écriture ; soldes inchangés | montant, source, destination | — | clarification | R7, R10 | VALIDE | À VALIDER | Transfert incomplet. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-041 | « J'ai vendu 3 sacs de riz à 18 000, payé cash. » | vente détaillée ; prix total à clarifier | 18 000 | cash | Aucune écriture ; soldes inchangés | prix unitaire vs total de ligne | `sale_total_semantics` | clarification | R8, R10 | VALIDE | À VALIDER | Prix unitaire vs total de ligne ambigu. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-042 | « J'ai payé 2 500 pour le transport et aussi pour l'électricité. » | 2 `expense` ou 1 à répartir | 2 500 | — | Aucune écriture ; soldes inchangés | répartition du montant | oui | clarification | R8, R10 | VALIDE | À VALIDER | Répartition entre deux dépenses ambiguë. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-043 | « Vente 7 000, moitié cash moitié momo. » | répartition à définir | 7 000 | cash + mobile_money (à répartir) | Aucune écriture ; soldes inchangés | montants par compte | oui | clarification | R8, R10 | VALIDE | À VALIDER | Répartition cash/momo non déterminable. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-044 | « Remboursement reçu 4 000, le client c'est peut-être Kossi. » | `customer_repayment` | 4 000 | — | Aucune écriture ; soldes inchangés | client certain, paiement | oui | clarification | R8, R10 | VALIDE (É) | À VALIDER | Client incertain. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-045 | « J'ai mis 10 000 sur le compte. » | `owner_contribution` ou `internal_transfer` ou `cash_sale` | 10 000 | — | Aucune écriture ; soldes inchangés | type, source | oui | clarification | R8, R10 | VALIDE | À VALIDER | Trois types candidats valides. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-046 | « [Contexte : pending `transaction_preview` actif sur une vente de 15 000.] Non, la vente était 16 000 pas 15 000. » | intention `modify` ; montant corrigé 16000 | 16 000 (correction) | — | Aucune écriture ; mise à jour du brouillon en attente | `reason` (3–500), référence du pending | non parseable par `apply_correction` | proposition de correction | R10 | VALIDE_AVEC_RESERVE | À VALIDER | RÉSERVE : formulation originale non parseable. Variante testable proposée : « opération 1 montant 16000 ». | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-047 | « [Contexte : pending `transaction_preview` actif.] Corrige la catégorie : c'était du transport. » | intention `modify` ; catégorie transport | — | — | Aucune écriture ; mise à jour du brouillon en attente | `reason` (3–500), référence du pending | non | proposition de correction | R10 | VALIDE | À VALIDER | Pending `transaction_preview` explicite ; aucune écriture avant confirmation. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-048 | « Annule la dernière opération. » | intention `cancel` ; aperçu `transaction_cancellation` | — | — | Aucune écriture ; aperçu d’annulation | aucun côté message | aperçu, pas clarification | proposition, aucune écriture avant `1` | R10 | VALIDE | À VALIDER | Aperçu `transaction_cancellation`, pas clarification. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-049 | « [Contexte : pending de correction actif.] Refais l'analyse avec 20 000. » | intention `modify` ou `explain_finances` | 20 000 (potentiel) | — | Aucune écriture ; clarification | référence du pending | type d'analyse non spécifié | clarification | R10 | VALIDE_AVEC_RESERVE | À VALIDER | RÉSERVE : pending `transaction_preview` requis pour `modify` ; sinon `explain_finances`/clarification. Variante testable : « opération 1 montant 20000 ». | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-050 | « Bonjour, comment ça va ? » | `help` / `out_of_scope` | — | — | Aucune écriture ; soldes inchangés | — | aucune | aucune écriture | R10 | VALIDE (F) | À VALIDER | Message non financier. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-051 | « Quel est mon solde ? » | `consult_finances` | — | — | Aucune écriture ; réponse déterministe | — | aucun chiffre inventé | aucune écriture ; réponse déterministe | R9, R10 | VALIDE | À VALIDER | Consultation ; aucun chiffre inventé. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-052 | « Merci beaucoup. » | `help` | — | — | Aucune écriture ; soldes inchangés | — | aucune | aucune écriture | R10 | VALIDE (F) | À VALIDER | Remerciement. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-053 | « Réponds-moi en anglais. » | `language_change` | — | — | Aucune écriture ; soldes inchangés | — | anglais non opérationnel (`D1`) | aucune écriture | R10 | VALIDE (M) | À VALIDER | Anglais non opérationnel (`D1`). | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-054 | « Vente cash de 10 000 payée par momo. » | type/paiement incohérents | 10 000 | cash / mobile_money contradictoires | Aucune écriture ; soldes inchangés | — | oui | clarification ; `sale_type_payment_mismatch` | R8, R10 | VALIDE | À VALIDER | `sale_type_payment_mismatch`. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-055 | « Vente momo 8 000 payée en espèces. » | type/paiement incohérents | 8 000 | mobile_money / cash contradictoires | Aucune écriture ; soldes inchangés | — | oui | clarification | R8, R10 | VALIDE | À VALIDER | Type/paiement incohérents. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-056 | « J'ai remboursé 6 000 mais je n'avais pas de crédit ouvert. » | `customer_repayment` impossible | 6 000 | — | Aucune écriture ; soldes inchangés | créance d’origine | oui | aucune écriture | R8, R10 | VALIDE | À VALIDER | Aucune créance ouverte. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-057 | « Solde de caisse déclaré : 5 000, mais j'ai aussi dit 7 000. » | déclaration contradictoire ; aucune valeur retenue | 5 000 / 7 000 contradictoires | — | Aucune écriture ; soldes inchangés | montant à confirmer | oui ; renvoi vers rapprochement | clarification, aucune écriture | R8, R10 | VALIDE | À VALIDER | Aucune valeur retenue ; renvoi vers le rapprochement. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-058 | « J'ai vendu quinze mille francs cash. » | `cash_sale \| 15000 \| cash \| Caisse cash` | 15 000 | cash | Ventes +15 000 ; Caisse +15 000 ; Trésorerie +15 000 | — | aucune | proposition | R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : `quinze mille` n’est pas converti par l’extracteur déterministe. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-059 | « Vente de 12.500 FCFA en espèces. » | `cash_sale \| 12500 \| cash \| Caisse cash` | 12 500 | cash | Ventes +12 500 ; Caisse +12 500 ; Trésorerie +12 500 | — | séparateur « . » | proposition | R10 | VALIDE | À VALIDER | Séparateur `.` à normaliser. | Relecteur métier + Team Lead (à désigner) | À VALIDER |
| T-060 | « Reçu vingt mille FCFA par momo pour une vente. » | `mobile_money_sale \| 20000 \| mobile_money \| Mobile Money` | 20 000 | mobile_money | Ventes +20 000 ; Mobile Money +20 000 ; Trésorerie +20 000 | — | aucune | proposition | R10 | VALIDE (réf. LLM) | À VALIDER | Réf. LLM : `vingt mille` n’est pas converti par l’extracteur déterministe. | Relecteur métier + Team Lead (à désigner) | À VALIDER |

## 4. Réserves à traiter avant gel

### 4.1 T-046 — formulation originale non parseable

- **Formulation originale conservée :** « [Contexte : pending `transaction_preview` actif sur
  une vente de 15 000.] Non, la vente était 16 000 pas 15 000. »
- **Constat :** `apply_correction` ne reconnaît que les formes `montant …` ou un nombre isolé
  (`confirmation_service.py:590-600`). La formulation originale ne produit aucune correction.
- **Variante non ambiguë et testable proposée :** « [pending `transaction_preview` actif]
  opération 1 montant 16000 ».
- **Effet attendu de la variante :** brouillon corrigé à 16 000 ; aucune écriture avant
  confirmation explicite.
- **Décision humaine :** À VALIDER ; aucune modification silencieuse de la vérité terrain.

### 4.2 T-049 — pending nécessaire

- **Formulation originale conservée :** « [Contexte : pending de correction actif.] Refais
  l’analyse avec 20 000. »
- **Pending requis pour lever l’ambiguïté :** `PendingConfirmation.kind =
  "transaction_preview"`, statut `PENDING`, avec une opération ciblée.
- **Si ce pending est actif :** l’intention attendue est `modify` (correction du montant à
  20 000), avec confirmation ultérieure ; aucune écriture immédiate.
- **Si le pending est absent ou d’un autre type :** l’intention attendue reste
  `explain_finances` ou une clarification ; le système ne doit pas inventer de correction.
- **Variante testable proposée :** « [pending `transaction_preview` actif] opération 1
  montant 20000 ».
- **Décision humaine :** À VALIDER ; réserve maintenue.

## 5. Huit cas de référence LLM

Ces cas ont une vérité métier correcte mais ne sont pas reproduits par l’extracteur
déterministe. Ils doivent rester identifiés à part et ne pas être comptés comme des échecs
de l’extracteur.

| Cas | Écart déterministe documenté |
|---|---|
| T-008 | `_looks_like_expense` produit `expense` au lieu de `mobile_money_sale` |
| T-015 | `dette` déclenche `_looks_like_credit_sale` au lieu de `customer_repayment` |
| T-019 | `depuis la caisse` n’est pas reconnu comme paiement cash |
| T-022 | `_looks_like_transfer` produit `internal_transfer` au lieu d’une dépense de frais |
| T-024 | aucun mot-clé ne déclenche `expense` / `frais_mobile_money` |
| T-027 | `_looks_like_personal_withdrawal` exige « pour moi » ; « acheter » donne `expense` |
| T-058 | `AMOUNT_TOKEN_RE` ne convertit pas « quinze mille » |
| T-060 | `AMOUNT_TOKEN_RE` ne convertit pas « vingt mille » |

## 6. Procédure de validation humaine

1. Le relecteur métier vérifie chaque ligne : formulation, opérations, montants, paiements,
   effets, catégorie, clarification et résultat.
2. Le Team Lead vérifie les règles financières, les deux réserves et les huit références LLM.
3. Chaque décision devient `VALIDÉ` ou `À CORRIGER` ; aucun `À VALIDER` ne doit rester.
4. Un commentaire est obligatoire pour tout `À CORRIGER` et pour toute réserve acceptée.
5. Le nom ou le rôle du validateur et la date sont renseignés ; aucune signature n’est
   simulée.
6. Le corpus n’est déclaré gelé qu’après report des décisions et calcul de l’empreinte
   finale selon `docs/M5_07_PROCEDURE_GEL_CORPUS.md`.

## 7. Décisions attendues

1. Valider ou corriger les 60 cas, un par un.
2. Trancher T-046 : conserver la réserve ou adopter la variante testable.
3. Trancher T-049 : préciser le pending requis ou conserver la clarification.
4. Confirmer le statut des huit références LLM.
5. Confirmer l’échelle de gravité et les seuils du protocole dans une décision séparée.
6. Autoriser le gel et la publication de l’empreinte.

## 8. Limites

- 60 cas **synthétiques** ; aucune donnée terrain, aucun audio réel.
- Aucun appel API, aucun benchmark, aucune mesure de WER/CER, de latence ou de coût.
- Aucune validation humaine effectuée ; les colonnes de décision sont vides de valeur
  humaine et portent toutes `À VALIDER`.
- Les documents M5-0.1 à M5-0.3 ont été mis à jour par un autre processus pour RodiumAI
  principal ; ils ne sont pas modifiés ici. `M5_04` conserve encore une formulation
  « canal optionnel » à aligner dans une passe autorisée.
- `M5_03` signale une incohérence de volume dans M5-0.1 (5 000 opérations/mois contre
  50 000 pour 100 × 500) et indique ne pas la corriger dans sa propre mission. Cette
  dette documentaire reste ouverte ; elle ne contredit pas la décision RodiumAI.

*Fin du dossier. Aucun code, aucun appel API, aucun benchmark, aucune validation simulée,
aucun commit, push ou déploiement.*
