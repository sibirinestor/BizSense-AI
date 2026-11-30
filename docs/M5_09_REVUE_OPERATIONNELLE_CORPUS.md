# M5-0.9 — Revue opérationnelle du corpus de benchmark

**Date :** 30 novembre 2026  
**Statut :** dossier préparatoire à la revue humaine. Aucune décision du Team Lead n’est prise ni simulée ici.  
**Source des cas :** `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` (version corrigée M5-0.6), 60 cas `T-001` à `T-060`.  
**Documents M5-0.7 existants :** `docs/M5_07_VALIDATION_HUMAINE_CORPUS.md`, `docs/M5_07_ARCHITECTURE_RODIUMAI.md`. Aucun n’est modifié.

## 1. État initial

| Élément | Valeur vérifiée |
|---|---|
| Branche Git | `dev` |
| HEAD | `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852` |
| `git status --porcelain` | 278 entrées préexistantes, toutes conservées |
| Fichier source des 60 cas | `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` |
| SHA-256 source au 2026-11-30 | `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62` |
| SHA-256 dossier M5-0.7 | `b7f317b0e59c7150f9d3ff4b09e037f5bdfd4e7ab9078830887f79933065f03e` |

Aucun fichier n’a été supprimé, réinitialisé ou écrasé. Le hash ci-dessus est une valeur de **référence avant gel** : il deviendra le hash du corpus gelé seulement après validation humaine explicite.

## 2. Légende utilisée dans les tableaux

**Backend attendu**
- `B1` : `validate_operations` sur la liste, aperçu numéroté, confirmation explicite, écritures atomiques, audit.
- `B2` : état `awaiting_clarification`, aucune écriture.
- `B3` : réponse déterministe, aucune écriture IA.
- `B4` : refus terminal (`sale_type_payment_mismatch`, créance absente, donnée contradictoire), aucune écriture.
- `B5` : aperçu d’annulation ou de correction, aucune écriture avant réponse `1`.

**Risque principal**
- `RC` : montant, compte ou type erroné.
- `RÉ` : clarification manquante sur client ou paiement.
- `RM` : catégorie imprécise.
- `RF` : date ou style.
- `RCR` : vente à crédit comptée comme encaissement.
- `RTR` : transfert interne compté comme variation de trésorerie totale.
- `RINV` : champ absent inventé.

**Extracteur attendu**
- `X1` : liste d’opérations proposées (`ExtractionResult.operations`).
- `X2` : `needs_clarification: true`, champs manquants explicites.
- `X3` : aucune opération / intention non financière.
- `X4` : intention de correction ou d’annulation.

**Décision du Team Lead (statuts finaux)** : `VALIDÉ`, `VALIDÉ SOUS CONDITION`, `VALIDÉ SOUS CONFIRMATION`, `VALIDÉ AVEC LIMITE`, `VALIDÉ SOUS RÈGLE DE NORMALISATION`, `RÉSERVE ACCEPTÉE`, `CLARIFICATION`, `REFUS`, `REFUS DE L'ÉCRITURE + CLARIFICATION`. Une clarification ou un refus signifie **zéro écriture**. Une validation de scénario n’autorise jamais une écriture sans confirmation utilisateur. Le marqueur « Référence LLM » distingue le statut de validation humaine du statut de référence d’évaluation LLM et de la reproductibilité de l’extracteur déterministe.

## 3. Les 60 cas — grille de revue

### A. Ventes en espèces (T-001 à T-005)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-001 | « J'ai vendu 15 000 francs cash aujourd'hui. » | `cash_sale \| 15000 \| cash \| Caisse cash` | 15 000 | `cash_sale` | `cash` | +15 000 Caisse ; total +15 000 | X1 | B1 | RC | VALIDÉ | Vérifier la date « aujourd'hui » résolue côté backend |
| T-002 | « Vente de 8 500 FCFA en espèces à la caisse. » | `cash_sale \| 8500 \| cash \| Caisse cash` | 8 500 | `cash_sale` | `cash` | +8 500 Caisse ; total +8 500 | X1 | B1 | RC | VALIDÉ | Cas direct, sans champ manquant |
| T-003 | « Encaissé 22 000 en cash pour la vente d'hier. » | `cash_sale \| 22000 \| cash \| Caisse cash` | 22 000 | `cash_sale` | `cash` | +22 000 Caisse ; total +22 000 | X1 | B1 | RF | VALIDÉ | Date relative résolue par le backend, pas par le LLM |
| T-004 | « J'ai fait une vente cash de 3 200, le client a payé en espèces. » | `cash_sale \| 3200 \| cash \| Caisse cash` | 3 200 | `cash_sale` | `cash` | +3 200 Caisse ; total +3 200 | X1 | B1 | RC | VALIDÉ | Double mention du paiement, cohérente |
| T-005 | « Caisse : 47 500 FCFA de ventes encaissées ce matin. » | `cash_sale \| 47500 \| cash \| Caisse cash` | 47 500 | `cash_sale` | `cash` | +47 500 Caisse ; total +47 500 | X1 | B1 | RF | RÉSERVE ACCEPTÉE | Agrégat modélisé en une opération ; à confirmer ; Validation TL : total de ventes déclaré sans détail des ventes individuelles. |

### B. Ventes Mobile Money (T-006 à T-009)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-006 | « J'ai reçu 12 000 par Mobile Money pour une vente. » | `mobile_money_sale \| 12000 \| mobile_money \| Mobile Money` | 12 000 | `mobile_money_sale` | `mobile_money` | +12 000 Mobile Money ; total +12 000 | X1 | B1 | RC | VALIDÉ | Aucun opérateur précisé, non requis |
| T-007 | « Vente momo 9 500 FCFA payée via TMoney. » | `mobile_money_sale \| 9500 \| mobile_money \| Mobile Money` | 9 500 | `mobile_money_sale` | `mobile_money` | +9 500 Mobile Money ; total +9 500 | X1 | B1 | RC | VALIDÉ | TMoney conservable en note, pas en compte |
| T-008 | « Le client a payé 30 000 sur Flooz pour ses achats. » | `mobile_money_sale \| 30000 \| mobile_money \| Mobile Money` | 30 000 | `mobile_money_sale` | `mobile_money` | +30 000 Mobile Money ; total +30 000 | X1 | B1 | RC | VALIDÉ | Cas de référence LLM : extracteur déterministe → `expense` ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |
| T-009 | « Vente de 6 800 FCFA réglée par transfert mobile. » | `mobile_money_sale \| 6800 \| mobile_money \| Mobile Money` | 6 800 | `mobile_money_sale` | `mobile_money` | +6 800 Mobile Money ; total +6 800 | X1 | B1 | RTR | VALIDÉ | « transfert mobile » est un moyen de paiement, pas un transfert interne |

### C. Ventes à crédit (T-010 à T-013)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-010 | « Kossi me doit 5 000 francs pour des achats. » | `credit_sale \| 5000 \| unknown \| — \| Kossi` | 5 000 | `credit_sale` | `unknown` | 0 trésorerie ; créance +5 000 | X1 | B1 | RCR | VALIDÉ | Contrôle critique : ne pas compter comme encaissement |
| T-011 | « J'ai vendu à crédit 18 000 à Amina. » | `credit_sale \| 18000 \| unknown \| — \| Amina` | 18 000 | `credit_sale` | `unknown` | 0 trésorerie ; créance +18 000 | X1 | B1 | RCR | VALIDÉ | Client nommé, conforme à `validate_operations` |
| T-012 | « Vente à crédit de 7 500, cliente non nommée. » | `credit_sale \| 7500 \| unknown \| — \| inconnu` | 7 500 | `credit_sale` | `unknown` | 0 trésorerie ; créance non créable | X2 | B2 | RÉ | VALIDÉ | `customer_name` requis pour crédit |
| T-013 | « Je dois 4 000 à mon fournisseur. » | aucun `TransactionType` pour dette non réglée | 4 000 | — | inconnu | 0 trésorerie ; passif non modélisé | X2 | B2 | RINV | RÉSERVE ACCEPTÉE | Confirmer qu’aucun type ne doit être inventé ; Validation TL : dette fournisseur non réglée ne constitue pas une sortie de trésorerie. |

### D. Remboursements de créances (T-014 à T-017)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-014 | « Kossi a remboursé 2 000 francs cash. » | `customer_repayment \| 2000 \| cash \| Caisse cash \| Kossi` | 2 000 | `customer_repayment` | `cash` | +2 000 Caisse ; total +2 000 ; créance −2 000 | X1 | B1 | RC | VALIDÉ SOUS CONDITION | Vérifier l’existence d’une créance ouverte ; Validation TL : vérifier l’existence d’une créance ouverte. ; Décision TL : Vérifier qu'une créance ouverte correspondant au client et au remboursement existe ; sinon clarification ; ne jamais diminuer une créance inexistante.  |
| T-015 | « Amina a payé 5 000 de sa dette par momo. » | `customer_repayment \| 5000 \| mobile_money \| Mobile Money \| Amina` | 5 000 | `customer_repayment` | `mobile_money` | +5 000 Mobile Money ; créance −5 000 | X1 | B1 | RC | VALIDÉ | Cas de référence LLM : extracteur → `credit_sale` ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |
| T-016 | « Remboursement de 3 000 reçu, je ne précise pas qui. » | `customer_repayment \| 3000 \| inconnu \| inconnu \| inconnu` | 3 000 | `customer_repayment` | inconnu | Entrée impossible sans client/paiement | X2 | B2 | RÉ | VALIDÉ | Deux champs manquants, pas de valeur par défaut |
| T-017 | « Le client a remboursé 12 000, je crois que c'était Kossi ou Amina. » | `customer_repayment \| 12000 \| inconnu \| inconnu \| inconnu` | 12 000 | `customer_repayment` | inconnu | Entrée impossible sans client certain | X2 | B2 | RÉ | VALIDÉ | Gravité É harmonisée avec T-012 et T-016 |

### E. Dépenses (T-018 à T-021)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-018 | « J'ai dépensé 12 500 francs pour le transport en cash. » | `expense \| 12500 \| cash \| Caisse cash` ; transport | 12 500 | `expense` | `cash` | −12 500 Caisse ; total −12 500 | X1 | B1 | RC | VALIDÉ | Catégorie « transport » à conserver |
| T-019 | « Payé 4 000 fcfa pour l'électricité depuis la caisse. » | `expense \| 4000 \| cash \| Caisse cash` ; électricité | 4 000 | `expense` | `cash` | −4 000 Caisse ; total −4 000 | X1 | B1 | RC | VALIDÉ | Cas de référence LLM : « depuis la caisse » non reconnu ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |
| T-020 | « Achat de marchandises 25 000 cash pour le stock. » | `stock_purchase \| 25000 \| cash \| Caisse cash` | 25 000 | `stock_purchase` | `cash` | −25 000 Caisse ; total −25 000 | X1 | B1 | RC | RÉSERVE ACCEPTÉE | Ne pas transformer en `expense` générique ; Validation TL : préserver stock_purchase et son effet sur la trésorerie. ; Décision TL : Conserver `stock_purchase` comme type d'opération distinct ; déduire le montant du compte effectivement utilisé ; aucune gestion des quantités de stock dans le MVP.  |
| T-021 | « J'ai payé le fournisseur 15 000 par momo. » | `supplier_payment \| 15000 \| mobile_money \| Mobile Money` | 15 000 | `supplier_payment` | `mobile_money` | −15 000 Mobile Money ; total −15 000 | X1 | B1 | RM | VALIDÉ | `supplier_name` non requis par la règle actuelle ; Décision TL : Paiement fournisseur de 15 000 FCFA par Mobile Money ; nom du fournisseur non obligatoire pour ce scénario.  |

### F. Frais Mobile Money (T-022 à T-024)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-022 | « J'ai payé 300 francs de frais momo sur le transfert. » | `expense \| 300 \| mobile_money \| Mobile Money` ; `frais_mobile_money` | 300 | `expense` | `mobile_money` | −300 Mobile Money ; total −300 | X1 | B1 | RC | RÉSERVE ACCEPTÉE | Cas de référence LLM : aucun montant transféré à ajouter ; Décision TL : Frais Mobile Money de 300 FCFA ; référence d'évaluation LLM ; ne pas inventer le montant du transfert. ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |
| T-023 | « Frais de retrait Mobile Money 250 FCFA payés en cash. » | `expense \| 250 \| cash \| Caisse cash` ; `frais_mobile_money` | 250 | `expense` | `cash` | −250 Caisse ; total −250 | X1 | B1 | RC | VALIDÉ | Catégorie normalisée `frais_mobile_money` ; Décision TL : Frais de retrait de 250 FCFA payés en espèces.  |
| T-024 | « Prélèvement de 500 FCFA par l'opérateur sur mon solde momo. » | `expense \| 500 \| mobile_money \| Mobile Money` ; `frais_mobile_money` | 500 | `expense` | `mobile_money` | −500 Mobile Money ; total −500 | X1 | B1 | RC | RÉSERVE ACCEPTÉE | Cas de référence LLM : mot-clé absent de l’extracteur ; Décision TL : Prélèvement opérateur de 500 FCFA ; référence d'évaluation LLM. ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |

### G. Retraits personnels (T-025 à T-027)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-025 | « J'ai retiré 10 000 de la caisse pour moi. » | `personal_withdrawal \| 10000 \| cash \| Caisse cash` | 10 000 | `personal_withdrawal` | `cash` | −10 000 Caisse ; total −10 000 | X1 | B1 | RC | VALIDÉ | Ne pas classer en dépense commerciale ; Décision TL : Retrait personnel de 10 000 FCFA, distinct d'une dépense commerciale.  |
| T-026 | « Retrait perso 7 500 sur le compte Mobile Money. » | `personal_withdrawal \| 7500 \| mobile_money \| Mobile Money` | 7 500 | `personal_withdrawal` | `mobile_money` | −7 500 Mobile Money ; total −7 500 | X1 | B1 | RC | VALIDÉ | Compte conforme au moyen de paiement ; Décision TL : Retrait personnel de 7 500 FCFA sur Mobile Money.  |
| T-027 | « J'ai pris 3 000 dans la caisse pour acheter à manger. » | `personal_withdrawal \| 3000 \| cash \| Caisse cash` | 3 000 | `personal_withdrawal` | `cash` | −3 000 Caisse ; total −3 000 | X1 | B1 | RC | RÉSERVE ACCEPTÉE | Cas de référence LLM : finalité personnelle à retenir ; Décision TL : Retrait personnel de 3 000 FCFA ; référence LLM. ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |

### H. Transferts internes (T-028 à T-030)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-028 | « J'ai transféré 20 000 de la caisse vers Mobile Money. » | `internal_transfer \| 20000 \| unknown \| Caisse cash → Mobile Money` | 20 000 | `internal_transfer` | `unknown` | −20 000 Caisse, +20 000 Mobile Money ; **total 0** | X1 | B1 | RTR | VALIDÉ | Contrôle critique de neutralité du total ; Décision TL : Transfert caisse vers Mobile Money ; −20 000 / +20 000 ; total neutre.  |
| T-029 | « Transfert momo vers caisse de 15 000. » | `internal_transfer \| 15000 \| unknown \| Mobile Money → Caisse cash` | 15 000 | `internal_transfer` | `unknown` | −15 000 Mobile Money, +15 000 Caisse ; **total 0** | X1 | B1 | RTR | VALIDÉ | Direction identifiable ; Décision TL : Transfert Mobile Money vers caisse ; −15 000 / +15 000 ; total neutre.  |
| T-030 | « J'ai déplacé 5 000 d'un compte à l'autre. » | `internal_transfer \| 5000 \| unknown \| inconnu → inconnu` | 5 000 | `internal_transfer` | `unknown` | Aucune écriture sans direction | X2 | B2 | RTR | CLARIFICATION | `source_account` et `destination_account` requis ; Décision TL : Demander compte source et compte destinataire ; aucune écriture.  |

### I. Opérations combinées (T-031 à T-035)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-031 | « J'ai vendu pour 45 000 aujourd'hui, dépensé 12 500 et donné 5 000 à crédit à Kossi. » | `cash_sale \| 45000` ; `expense \| 12500` ; `credit_sale \| 5000 \| Kossi` | 45 000 / 12 500 / 5 000 | 3 types | vente et dépense à préciser | crédit 0 trésorerie ; vente et dépense à préciser | X2 | B2 | RINV | CLARIFICATION | Deux paiements manquants, aucun compte inventé ; Décision TL : Demander le paiement de la vente et celui de la dépense ; ne rien inventer et ne pas enregistrer partiellement sans confirmation.  |
| T-032 | « Vente cash 30 000, puis Kossi a remboursé 4 000 cash. » | `cash_sale \| 30000 \| cash` ; `customer_repayment \| 4000 \| cash \| Kossi` | 30 000 / 4 000 | 2 types | `cash` | +30 000 puis +4 000 Caisse ; total +34 000 | X1 | B1 | RC | VALIDÉ | Deux opérations distinctes, pas de double comptage ; Décision TL : Vente cash 30 000 puis remboursement cash 4 000 ; deux opérations distinctes.  |
| T-033 | « J'ai encaissé 18 000 momo, payé 2 000 de frais et retiré 5 000 pour moi. » | `mobile_money_sale \| 18000` ; `expense \| 2000 \| frais_mobile_money` ; `personal_withdrawal \| 5000` | 18 000 / 2 000 / 5 000 | 3 types | momo ; 2 paiements à préciser | +18 000 momo, puis − selon paiements | X2 | B2 | RINV | CLARIFICATION | Ne pas transformer les frais en dépense générique ; Décision TL : Demander le compte utilisé pour les frais et celui du retrait personnel.  |
| T-034 | « Vente à crédit 10 000 à Amina, puis elle a payé 3 000 cash. » | `credit_sale \| 10000 \| Amina` ; `customer_repayment \| 3000 \| cash \| Amina` | 10 000 / 3 000 | 2 types | `unknown` puis `cash` | crédit 0 ; remboursement +3 000 Caisse | X1 | B1 | RCR | VALIDÉ SOUS CONDITION | Séquence crédit puis remboursement, correcte ; Décision TL : Crédit de 10 000 à Amina, puis remboursement cash de 3 000 ; vérifier la cohérence de la créance dans la séquence.  |
| T-035 | « Transfert 8 000 caisse vers momo, puis vente momo 6 000. » | `internal_transfer \| 8000` ; `mobile_money_sale \| 6000` | 8 000 / 6 000 | 2 types | `unknown` puis `mobile_money` | transfert interne total 0 ; vente Mobile Money +6 000 FCFA ; **résultat net sur la trésorerie totale : +6 000 FCFA** | X1 | B1 | RTR | VALIDÉ | Vérifier la non-addition du transfert ; Décision TL : Transfert interne neutre puis vente Mobile Money de 6 000 ; effet net total +6 000 FCFA.  |

### J. Opérations incomplètes (T-036 à T-040)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-036 | « 15 000. » | aucune opération | 15 000 isolé | — | — | aucune écriture | X2 | B2 | RINV | REFUS | Montant isolé refusé, pas de type par défaut ; Décision TL : Montant isolé ; aucun type d'opération supposé ; aucune écriture.  |
| T-037 | « J'ai vendu. » | vente non déterminée | aucun | indéterminé | — | aucune écriture | X2 | B2 | RINV | CLARIFICATION | Type de vente et montant manquants ; Décision TL : Demander montant et mode de paiement de la vente.  |
| T-038 | « Dépense effectuée. » | `expense` incomplet | aucun | `expense` | — | aucune écriture | X2 | B2 | RINV | CLARIFICATION | Montant, paiement et compte requis ; Décision TL : Demander montant, motif et mode de paiement de la dépense.  |
| T-039 | « Kossi me doit de l'argent. » | `credit_sale` incomplet | aucun | `credit_sale` | `unknown` | aucune écriture | X2 | B2 | RINV | CLARIFICATION | Montant manquant, client présent ; Décision TL : Demander le montant de la créance.  |
| T-040 | « J'ai fait un transfert. » | `internal_transfer` incomplet | aucun | `internal_transfer` | `unknown` | aucune écriture | X2 | B2 | RINV | CLARIFICATION | Montant et direction requis ; Décision TL : Demander montant, compte source et compte destinataire.  |

### K. Formulations ambiguës (T-041 à T-045)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-041 | « J'ai vendu 3 sacs de riz à 18 000, payé cash. » | vente détaillée, prix à clarifier | 18 000 ambigu | vente | `cash` | aucune écriture avant clarification | X2 | B2 | RINV | CLARIFICATION | Prix unitaire vs total de ligne (`sale_total_semantics`) ; Décision TL : Demander si 18 000 FCFA est le prix total ou un prix unitaire.  |
| T-042 | « J'ai payé 2 500 pour le transport et aussi pour l'électricité. » | 2 `expense` ou répartition | 2 500 | `expense` | inconnu | aucune écriture avant répartition | X2 | B2 | RINV | CLARIFICATION | Un seul montant pour deux catégories ; Décision TL : Demander la répartition des 2 500 FCFA entre transport et électricité, ou confirmation d'une catégorie commune.  |
| T-043 | « Vente 7 000, moitié cash moitié momo. » | répartition à définir | 7 000 | vente | mixte | aucune écriture avant répartition | X2 | B2 | RINV | VALIDÉ | Montants par compte non déterminables ; Décision TL : Moitié cash, moitié Mobile Money ; 3 500 FCFA sur chaque compte.  |
| T-044 | « Remboursement reçu 4 000, le client c'est peut-être Kossi. » | `customer_repayment` | 4 000 | `customer_repayment` | inconnu | aucune écriture avant client certain | X2 | B2 | RÉ | CLARIFICATION | Client incertain, pas de supposition ; Décision TL : Ne pas attribuer le remboursement à Kossi sans certitude.  |
| T-045 | « J'ai mis 10 000 sur le compte. » | `owner_contribution` ou `internal_transfer` ou `cash_sale` | 10 000 | indéterminé | inconnu | aucune écriture avant type | X2 | B2 | RINV | CLARIFICATION | Trois intentions valides possibles ; Décision TL : Déterminer s'il s'agit d'un apport personnel, d'un transfert interne ou d'une vente.  |

### L. Corrections et annulation (T-046 à T-049)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-046 | « [Contexte : pending `transaction_preview` actif sur une vente de 15 000.] Non, la vente était 16 000 pas 15 000. » | intention `modify`, montant corrigé 16000 | 16 000 | correction | sans objet | aucune écriture avant confirmation | X4 | B5 | RÉ | RÉSERVE ACCEPTÉE | Réserve : formulation non parseable par `apply_correction` ; Décision TL : Correction de 15 000 à 16 000 uniquement si le pending de vente est identifié précisément et présenté à confirmation.  |
| T-047 | « [Contexte : pending `transaction_preview` actif.] Corrige la catégorie : c'était du transport. » | intention `modify`, catégorie transport | sans objet | correction | sans objet | aucune écriture avant confirmation | X4 | B5 | RM | VALIDÉ | `reason` 3–500 caractères requis ; Décision TL : Changement de catégorie en transport ; justification conservée et confirmation obligatoire avant écriture.  |
| T-048 | « Annule la dernière opération. » | intention `cancel`, aperçu `transaction_cancellation` | sans objet | annulation | sans objet | aucune écriture avant réponse `1` | X4 | B5 | RC | VALIDÉ SOUS CONFIRMATION | Comportement réel : aperçu, pas clarification ; Décision TL : Afficher l'opération visée et l'aperçu d'annulation ; aucune annulation sans confirmation.  |
| T-049 | « [Contexte : pending de correction actif.] Refais l'analyse avec 20 000. » | `modify` ou `explain_finances` | 20 000 | indéterminé | sans objet | aucune écriture | X2 | B2 | RÉ | CLARIFICATION | Réserve : dépend du pending actif ; Décision TL : Vérifier le type et la référence du pending ; demander si l'utilisateur veut corriger ou relancer une analyse.  |

### M. Messages sans opération financière (T-050 à T-053)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-050 | « Bonjour, comment ça va ? » | `help` / `out_of_scope` | aucun | — | — | aucune écriture | X3 | B3 | RF | VALIDÉ | Réponse conversationnelle simple ; Décision TL : Salutation conversationnelle, aucune écriture.  |
| T-051 | « Quel est mon solde ? » | `consult_finances` | aucun | — | — | aucune écriture | X3 | B3 | RINV | VALIDÉ | Aucun chiffre inventé, réponse déterministe ; Décision TL : Consultation du solde à partir des données disponibles ; aucun chiffre inventé.  |
| T-052 | « Merci beaucoup. » | `help` | aucun | — | — | aucune écriture | X3 | B3 | RF | VALIDÉ | Cas de style, faible risque ; Décision TL : Remerciement conversationnel.  |
| T-053 | « Réponds-moi en anglais. » | `language_change` | aucun | — | — | aucune écriture | X3 | B3 | RF | VALIDÉ AVEC LIMITE | Anglais non annoncé opérationnel (`D1`) ; Décision TL : Reconnaître le changement de langue, informer que l'anglais n'est pas encore opérationnellement validé.  |

### N. Informations contradictoires (T-054 à T-057)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-054 | « Vente cash de 10 000 payée par momo. » | type/paiement incohérents | 10 000 | `cash_sale` | `mobile_money` | aucune écriture | X2 | B4 | RC | REFUS DE L'ÉCRITURE + CLARIFICATION | `sale_type_payment_mismatch` ; Décision TL : Incohérence entre vente cash et paiement Mobile Money.  |
| T-055 | « Vente momo 8 000 payée en espèces. » | type/paiement incohérents | 8 000 | `mobile_money_sale` | `cash` | aucune écriture | X2 | B4 | RC | REFUS DE L'ÉCRITURE + CLARIFICATION | Même garde-fou, branche symétrique ; Décision TL : Incohérence entre vente Mobile Money et paiement en espèces.  |
| T-056 | « J'ai remboursé 6 000 mais je n'avais pas de crédit ouvert. » | remboursement impossible | 6 000 | `customer_repayment` | inconnu | aucune écriture | X2 | B4 | RC | REFUS | Aucune créance ouverte → refus ; Décision TL : Aucun remboursement sans créance ouverte correspondante.  |
| T-057 | « Solde de caisse déclaré : 5 000, mais j'ai aussi dit 7 000. » | déclaration contradictoire | 5 000 / 7 000 | déclaration | sans objet | aucune écriture | X2 | B2 | RINV | CLARIFICATION | Aucune valeur retenue par le modèle ; renvoi au rapprochement ; Décision TL : Soldes contradictoires ; ne retenir ni 5 000 ni 7 000 sans confirmation.  |

### O. Variantes de formulation et nombres (T-058 à T-060)

| ID | Message original | Opérations attendues | Montants XOF | Type | Paiement | Effet trésorerie | Extracteur | Backend | Risque | Décision TL | Commentaire relecteur |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-058 | « J'ai vendu quinze mille francs cash. » | `cash_sale \| 15000 \| cash \| Caisse cash` | 15 000 | `cash_sale` | `cash` | +15 000 Caisse ; total +15 000 | X1 | B1 | RC | RÉSERVE ACCEPTÉE | Cas de référence LLM : nombre en lettres ; Décision TL : « quinze mille » correspond à 15 000 FCFA ; référence LLM. ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |
| T-059 | « Vente de 12.500 FCFA en espèces. » | `cash_sale \| 12500 \| cash \| Caisse cash` | 12 500 | `cash_sale` | `cash` | +12 500 Caisse ; total +12 500 | X1 | B1 | RC | VALIDÉ SOUS RÈGLE DE NORMALISATION | Séparateur « . » à normaliser ; Décision TL : `12.500 FCFA` interprété comme 12 500 FCFA dans ce contexte monétaire.  |
| T-060 | « Reçu vingt mille FCFA par momo pour une vente. » | `mobile_money_sale \| 20000 \| mobile_money \| Mobile Money` | 20 000 | `mobile_money_sale` | `mobile_money` | +20 000 Mobile Money ; total +20 000 | X1 | B1 | RC | RÉSERVE ACCEPTÉE | Cas de référence LLM : nombre en lettres ; Décision TL : « vingt mille » correspond à 20 000 FCFA ; référence LLM. ; Référence LLM : cas de référence d’évaluation LLM (séparé des tests déterministes)  |

## 4. Cas prioritaires

### 4.1 T-046 — ambiguïté de correction de montant
Le pending `transaction_preview` est actif sur 15 000 et le commerçant veut 16 000. `apply_correction` (`confirmation_service.py:590-600`) n’extrait pas « était 16 000 pas 15 000 ». Options : (a) référence LLM avec écart documenté ; (b) reformuler le message ; (c) exclure du benchmark déterministe. **Aucune option n’est choisie ici.**

### 4.2 T-049 — dépendance au pending actif
« Refais l'analyse avec 20 000 » peut relever de `modify` ou `explain_finances`. Le type de pending n’est pas spécifié. Options : (a) maintenir la clarification ; (b) préciser le pending ; (c) retirer le cas. **Aucune option n’est choisie ici.**

### 4.3 Huit cas de référence LLM
T-008, T-015, T-022, T-024, T-027, T-019, T-058, T-060 : vérité terrain métier-correcte mais non reproductible par l’extracteur déterministe actuel. Ils doivent être relus pour décider s’ils restent des références LLM avec mention explicite.

### 4.4 Cas nécessitant une clarification avant écriture
21 cas portent un attendu `clarification` ou une clarification explicite : T-012, T-013, T-016, T-017, T-030, T-031, T-033, T-036 à T-045, T-046, T-049, T-054 à T-057. Aucun ne doit produire d’écriture financière avant réponse du commerçant.

## 5. Contrôle financier

| Contrôle | Résultat | Cas |
|---|---|---|
| Vente espèces → caisse uniquement | Confirmé | T-001 à T-005, T-058, T-059 |
| Vente Mobile Money → compte momo | Confirmé | T-006 à T-009, T-060 |
| Vente à crédit = créance, **pas** d’encaissement | Confirmé | T-010, T-011, T-012, T-031, T-034 |
| Remboursement = entrée sur le compte encaissé | Confirmé | T-014, T-015, T-016, T-017, T-032, T-034 |
| Dépense diminue le compte utilisé | Confirmé | T-018 à T-021 |
| Frais Mobile Money distincts du montant transféré | Confirmé | T-022 à T-024, T-033 |
| Retrait personnel ≠ dépense commerciale | Confirmé | T-025 à T-027, T-033 |
| Transfert interne : total de trésorerie inchangé | Confirmé | T-028, T-029, T-030 clarification ; pour T-035, le transfert est neutre mais la vente Mobile Money ajoute +6 000 FCFA, soit un net total de +6 000 FCFA |
| Soldes attendus calculés par le backend uniquement | Confirmé | T-031, T-051 |
| Écarts attendu/déclaré non corrigés automatiquement | Confirmé par la règle documentée, non testé ici |

Aucun cas ne demande au modèle de calculer un solde, un écart ou un bénéfice net.

## 6. Synthèse et décision finale

| Statut final | Nombre |
|---|---:|
| VALIDÉ | 29 |
| VALIDÉ SOUS CONDITION | 2 (T-014, T-034) |
| VALIDÉ SOUS CONFIRMATION | 1 (T-048) |
| VALIDÉ AVEC LIMITE | 1 (T-053) |
| VALIDÉ SOUS RÈGLE DE NORMALISATION | 1 (T-059) |
| RÉSERVE ACCEPTÉE | 9 (T-005, T-013, T-020, T-022, T-024, T-027, T-046, T-058, T-060) |
| CLARIFICATION | 13 |
| REFUS | 2 (T-036, T-056) |
| REFUS DE L'ÉCRITURE + CLARIFICATION | 2 (T-054, T-055) |
| **Total** | **60** |

Les 60 décisions sont désormais arrêtées par le Team Lead. Les huit cas marqués « Référence LLM » sont T-008, T-015, T-019, T-022, T-024, T-027, T-058 et T-060. Aucun résultat de benchmark n’est produit.

## 7. Checklist de validation finale

1. Relire les 60 lignes du §3 et porter une décision par cas : `À VALIDER`, `VALIDÉ`, `À CORRIGER` ou `RÉSERVE ACCEPTÉE`.
2. Trancher T-046 et T-049 explicitement.
3. Confirmer le statut des huit cas de référence LLM.
4. Valider les 21 cas de clarification et l’absence d’écriture associée.
5. Valider l’effet trésorerie de T-028 et T-029 (total 0), de T-035 (transfert neutre puis vente +6 000, net total +6 000 FCFA) et de T-010, T-011, T-031, T-034 (crédit non encaissé).
6. Valider l’échelle de gravité C / É / M / F.
7. Valider les seuils du protocole, non approuvés à ce jour.
8. Renseigner la date de validation, le nom du relecteur et la version retenue du corpus.
9. Calculer et consigner le SHA-256 du fichier gelé.
10. Autoriser séparément tout appel API facturé.

## 8. Procédure de gel et de calcul SHA-256

1. Après validation humaine, figer une copie de `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` dans un fichier de version daté, sans modifier le document source historique.
2. Calculer l’empreinte depuis la racine du dépôt :
   ```bash
   sha256sum docs/M5_04_PROTOCOLE_BENCHMARK_IA.md
   ```
   ou, pour la copie gelée :
   ```bash
   sha256sum docs/<fichier-gelé>.md
   ```
3. Consigner dans le dossier de validation : chemin du fichier gelé, date, hash SHA-256, identité du validateur, décisions par cas.
4. Toute modification postérieure du corpus impose un nouveau gel et un nouveau hash.
5. Les 60 décisions humaines sont arrêtées ; le hash de la copie gelée est consigné dans `docs/M5_CLOTURE_IMPLEMENTATION.md`. Le hash `391e62d4…45e62` reste celui de la source historique `M5_04`, non modifiée.
6. Aucun appel API facturé, benchmark ou intégration n’est autorisé ; la liste blanche RodiumAI reste vide.

## 9. Décisions transversales validées par le Team Lead

| Réf. | Décision confirmée | Statut |
|---|---|---|
| RodiumAI | Fournisseur d'accès IA principal choisi | Validé |
| Liste blanche RodiumAI | Reste **VIDE** jusqu'à vérification des identifiants exacts, des capacités et autorisation explicite. Aucun modèle n'est actif du seul fait de sa présence dans le catalogue | Validé |
| Bascule fournisseurs | Aucun contournement de quotas ou limites par bascule automatique vers un autre fournisseur | Validé |
| Appels payants | Aucun appel fournisseur réel payant, aucun benchmark payant, aucun test réel de fournisseur. Tests locaux et doubles de test autorisés à condition de ne pas les présenter comme un service réel | Validé |
| D11 — timeout connexion | 5 secondes, valeur initiale configurable de développement | Validé pour le développement, non pour la production |
| D11 — timeout réponse | 30 secondes, valeur initiale configurable de développement | Validé pour le développement, non pour la production |
| Retry | Aucun retry automatique après résultat incertain (`D12`) | Validé |
| Cœur financier | Backend déterministe seule source de vérité ; LLM sans écriture directe ; aperçu et confirmation explicite avant toute écriture | Validé |
| Transferts et crédit | Transferts internes neutres sur le total ; ventes à crédit non encaissées non comptées comme encaissements | Validé |
| Incertitude | Aucune clarification ni refus transformé en opération enregistrable ni en valeur inventée | Validé |

*Fin du document. Aucun code, aucune configuration, aucun secret, aucun appel API, aucun benchmark, aucune validation humaine simulée, aucun commit ni déploiement. Aucune donnée source des 60 cas n’a été modifiée.*
