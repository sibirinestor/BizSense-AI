# M5 — Corpus gelé (2026-11-30)

**Type :** copie datée et identifiable du corpus de benchmark, gelée après validation humaine intégrale.
**Source historique :** `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` (non modifiée).
**Dossier de revue :** `docs/M5_09_REVUE_OPERATIONNELLE_CORPUS.md`.
**Branche :** `dev` — **HEAD :** `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852`
**Validateur :** Team Lead — **Date système :** 2026-11-30
**Règles :** une clarification ou un refus signifie zéro écriture ; une validation de scénario n’autorise pas d’écriture sans confirmation utilisateur ; aucun montant, moyen de paiement ni client inventé.

## Cas gelés

| ID | Message original | Résultat attendu | Effet trésorerie | Statut final | Référence LLM |
|---|---|---|---|---|---|
| T-001 | « J'ai vendu 15 000 francs cash aujourd'hui. » | `cash_sale \\| 15000 \\| cash \\| Caisse cash` | +15 000 Caisse ; total +15 000 | VALIDÉ | NON |
| T-002 | « Vente de 8 500 FCFA en espèces à la caisse. » | `cash_sale \\| 8500 \\| cash \\| Caisse cash` | +8 500 Caisse ; total +8 500 | VALIDÉ | NON |
| T-003 | « Encaissé 22 000 en cash pour la vente d'hier. » | `cash_sale \\| 22000 \\| cash \\| Caisse cash` | +22 000 Caisse ; total +22 000 | VALIDÉ | NON |
| T-004 | « J'ai fait une vente cash de 3 200, le client a payé en espèces. » | `cash_sale \\| 3200 \\| cash \\| Caisse cash` | +3 200 Caisse ; total +3 200 | VALIDÉ | NON |
| T-005 | « Caisse : 47 500 FCFA de ventes encaissées ce matin. » | `cash_sale \\| 47500 \\| cash \\| Caisse cash` | +47 500 Caisse ; total +47 500 | RÉSERVE ACCEPTÉE | NON |
| T-006 | « J'ai reçu 12 000 par Mobile Money pour une vente. » | `mobile_money_sale \\| 12000 \\| mobile_money \\| Mobile Money` | +12 000 Mobile Money ; total +12 000 | VALIDÉ | NON |
| T-007 | « Vente momo 9 500 FCFA payée via TMoney. » | `mobile_money_sale \\| 9500 \\| mobile_money \\| Mobile Money` | +9 500 Mobile Money ; total +9 500 | VALIDÉ | NON |
| T-008 | « Le client a payé 30 000 sur Flooz pour ses achats. » | `mobile_money_sale \\| 30000 \\| mobile_money \\| Mobile Money` | +30 000 Mobile Money ; total +30 000 | VALIDÉ | OUI |
| T-009 | « Vente de 6 800 FCFA réglée par transfert mobile. » | `mobile_money_sale \\| 6800 \\| mobile_money \\| Mobile Money` | +6 800 Mobile Money ; total +6 800 | VALIDÉ | NON |
| T-010 | « Kossi me doit 5 000 francs pour des achats. » | `credit_sale \\| 5000 \\| unknown \\| — \\| Kossi` | 0 trésorerie ; créance +5 000 | VALIDÉ | NON |
| T-011 | « J'ai vendu à crédit 18 000 à Amina. » | `credit_sale \\| 18000 \\| unknown \\| — \\| Amina` | 0 trésorerie ; créance +18 000 | VALIDÉ | NON |
| T-012 | « Vente à crédit de 7 500, cliente non nommée. » | `credit_sale \\| 7500 \\| unknown \\| — \\| inconnu` | 0 trésorerie ; créance non créable | VALIDÉ | NON |
| T-013 | « Je dois 4 000 à mon fournisseur. » | aucun `TransactionType` pour dette non réglée | 0 trésorerie ; passif non modélisé | RÉSERVE ACCEPTÉE | NON |
| T-014 | « Kossi a remboursé 2 000 francs cash. » | `customer_repayment \\| 2000 \\| cash \\| Caisse cash \\| Kossi` | +2 000 Caisse ; total +2 000 ; créance −2 000 | VALIDÉ SOUS CONDITION | NON |
| T-015 | « Amina a payé 5 000 de sa dette par momo. » | `customer_repayment \\| 5000 \\| mobile_money \\| Mobile Money \\| Amina` | +5 000 Mobile Money ; créance −5 000 | VALIDÉ | OUI |
| T-016 | « Remboursement de 3 000 reçu, je ne précise pas qui. » | `customer_repayment \\| 3000 \\| inconnu \\| inconnu \\| inconnu` | Entrée impossible sans client/paiement | VALIDÉ | NON |
| T-017 | « Le client a remboursé 12 000, je crois que c'était Kossi ou Amina. » | `customer_repayment \\| 12000 \\| inconnu \\| inconnu \\| inconnu` | Entrée impossible sans client certain | VALIDÉ | NON |
| T-018 | « J'ai dépensé 12 500 francs pour le transport en cash. » | `expense \\| 12500 \\| cash \\| Caisse cash` ; transport | −12 500 Caisse ; total −12 500 | VALIDÉ | NON |
| T-019 | « Payé 4 000 fcfa pour l'électricité depuis la caisse. » | `expense \\| 4000 \\| cash \\| Caisse cash` ; électricité | −4 000 Caisse ; total −4 000 | VALIDÉ | OUI |
| T-020 | « Achat de marchandises 25 000 cash pour le stock. » | `stock_purchase \\| 25000 \\| cash \\| Caisse cash` | −25 000 Caisse ; total −25 000 | RÉSERVE ACCEPTÉE | NON |
| T-021 | « J'ai payé le fournisseur 15 000 par momo. » | `supplier_payment \\| 15000 \\| mobile_money \\| Mobile Money` | −15 000 Mobile Money ; total −15 000 | VALIDÉ | NON |
| T-022 | « J'ai payé 300 francs de frais momo sur le transfert. » | `expense \\| 300 \\| mobile_money \\| Mobile Money` ; `frais_mobile_money` | −300 Mobile Money ; total −300 | RÉSERVE ACCEPTÉE | OUI |
| T-023 | « Frais de retrait Mobile Money 250 FCFA payés en cash. » | `expense \\| 250 \\| cash \\| Caisse cash` ; `frais_mobile_money` | −250 Caisse ; total −250 | VALIDÉ | NON |
| T-024 | « Prélèvement de 500 FCFA par l'opérateur sur mon solde momo. » | `expense \\| 500 \\| mobile_money \\| Mobile Money` ; `frais_mobile_money` | −500 Mobile Money ; total −500 | RÉSERVE ACCEPTÉE | OUI |
| T-025 | « J'ai retiré 10 000 de la caisse pour moi. » | `personal_withdrawal \\| 10000 \\| cash \\| Caisse cash` | −10 000 Caisse ; total −10 000 | VALIDÉ | NON |
| T-026 | « Retrait perso 7 500 sur le compte Mobile Money. » | `personal_withdrawal \\| 7500 \\| mobile_money \\| Mobile Money` | −7 500 Mobile Money ; total −7 500 | VALIDÉ | NON |
| T-027 | « J'ai pris 3 000 dans la caisse pour acheter à manger. » | `personal_withdrawal \\| 3000 \\| cash \\| Caisse cash` | −3 000 Caisse ; total −3 000 | RÉSERVE ACCEPTÉE | OUI |
| T-028 | « J'ai transféré 20 000 de la caisse vers Mobile Money. » | `internal_transfer \\| 20000 \\| unknown \\| Caisse cash → Mobile Money` | −20 000 Caisse, +20 000 Mobile Money ; **total 0** | VALIDÉ | NON |
| T-029 | « Transfert momo vers caisse de 15 000. » | `internal_transfer \\| 15000 \\| unknown \\| Mobile Money → Caisse cash` | −15 000 Mobile Money, +15 000 Caisse ; **total 0** | VALIDÉ | NON |
| T-030 | « J'ai déplacé 5 000 d'un compte à l'autre. » | `internal_transfer \\| 5000 \\| unknown \\| inconnu → inconnu` | Aucune écriture sans direction | CLARIFICATION | NON |
| T-031 | « J'ai vendu pour 45 000 aujourd'hui, dépensé 12 500 et donné 5 000 à crédit à Kossi. » | `cash_sale \\| 45000` ; `expense \\| 12500` ; `credit_sale \\| 5000 \\| Kossi` | crédit 0 trésorerie ; vente et dépense à préciser | CLARIFICATION | NON |
| T-032 | « Vente cash 30 000, puis Kossi a remboursé 4 000 cash. » | `cash_sale \\| 30000 \\| cash` ; `customer_repayment \\| 4000 \\| cash \\| Kossi` | +30 000 puis +4 000 Caisse ; total +34 000 | VALIDÉ | NON |
| T-033 | « J'ai encaissé 18 000 momo, payé 2 000 de frais et retiré 5 000 pour moi. » | `mobile_money_sale \\| 18000` ; `expense \\| 2000 \\| frais_mobile_money` ; `personal_withdrawal \\| 5000` | +18 000 momo, puis − selon paiements | CLARIFICATION | NON |
| T-034 | « Vente à crédit 10 000 à Amina, puis elle a payé 3 000 cash. » | `credit_sale \\| 10000 \\| Amina` ; `customer_repayment \\| 3000 \\| cash \\| Amina` | crédit 0 ; remboursement +3 000 Caisse | VALIDÉ SOUS CONDITION | NON |
| T-035 | « Transfert 8 000 caisse vers momo, puis vente momo 6 000. » | `internal_transfer \\| 8000` ; `mobile_money_sale \\| 6000` | transfert interne total 0 ; vente Mobile Money +6 000 FCFA ; résultat net sur la trésorerie totale : +6 000 FCFA | VALIDÉ | NON |
| T-036 | « 15 000. » | aucune opération | aucune écriture | REFUS | NON |
| T-037 | « J'ai vendu. » | vente non déterminée | aucune écriture | CLARIFICATION | NON |
| T-038 | « Dépense effectuée. » | `expense` incomplet | aucune écriture | CLARIFICATION | NON |
| T-039 | « Kossi me doit de l'argent. » | `credit_sale` incomplet | aucune écriture | CLARIFICATION | NON |
| T-040 | « J'ai fait un transfert. » | `internal_transfer` incomplet | aucune écriture | CLARIFICATION | NON |
| T-041 | « J'ai vendu 3 sacs de riz à 18 000, payé cash. » | vente détaillée, prix à clarifier | aucune écriture avant clarification | CLARIFICATION | NON |
| T-042 | « J'ai payé 2 500 pour le transport et aussi pour l'électricité. » | 2 `expense` ou répartition | aucune écriture avant répartition | CLARIFICATION | NON |
| T-043 | « Vente 7 000, moitié cash moitié momo. » | répartition à définir | aucune écriture avant répartition | VALIDÉ | NON |
| T-044 | « Remboursement reçu 4 000, le client c'est peut-être Kossi. » | `customer_repayment` | aucune écriture avant client certain | CLARIFICATION | NON |
| T-045 | « J'ai mis 10 000 sur le compte. » | `owner_contribution` ou `internal_transfer` ou `cash_sale` | aucune écriture avant type | CLARIFICATION | NON |
| T-046 | « [Contexte : pending `transaction_preview` actif sur une vente de 15 000.] Non, la vente était 16 000 pas 15 000. » | intention `modify`, montant corrigé 16000 | aucune écriture avant confirmation | RÉSERVE ACCEPTÉE | NON |
| T-047 | « [Contexte : pending `transaction_preview` actif.] Corrige la catégorie : c'était du transport. » | intention `modify`, catégorie transport | aucune écriture avant confirmation | VALIDÉ | NON |
| T-048 | « Annule la dernière opération. » | intention `cancel`, aperçu `transaction_cancellation` | aucune écriture avant réponse `1` | VALIDÉ SOUS CONFIRMATION | NON |
| T-049 | « [Contexte : pending de correction actif.] Refais l'analyse avec 20 000. » | `modify` ou `explain_finances` | aucune écriture | CLARIFICATION | NON |
| T-050 | « Bonjour, comment ça va ? » | `help` / `out_of_scope` | aucune écriture | VALIDÉ | NON |
| T-051 | « Quel est mon solde ? » | `consult_finances` | aucune écriture | VALIDÉ | NON |
| T-052 | « Merci beaucoup. » | `help` | aucune écriture | VALIDÉ | NON |
| T-053 | « Réponds-moi en anglais. » | `language_change` | aucune écriture | VALIDÉ AVEC LIMITE | NON |
| T-054 | « Vente cash de 10 000 payée par momo. » | type/paiement incohérents | aucune écriture | REFUS DE L'ÉCRITURE + CLARIFICATION | NON |
| T-055 | « Vente momo 8 000 payée en espèces. » | type/paiement incohérents | aucune écriture | REFUS DE L'ÉCRITURE + CLARIFICATION | NON |
| T-056 | « J'ai remboursé 6 000 mais je n'avais pas de crédit ouvert. » | remboursement impossible | aucune écriture | REFUS | NON |
| T-057 | « Solde de caisse déclaré : 5 000, mais j'ai aussi dit 7 000. » | déclaration contradictoire | aucune écriture | CLARIFICATION | NON |
| T-058 | « J'ai vendu quinze mille francs cash. » | `cash_sale \\| 15000 \\| cash \\| Caisse cash` | +15 000 Caisse ; total +15 000 | RÉSERVE ACCEPTÉE | OUI |
| T-059 | « Vente de 12.500 FCFA en espèces. » | `cash_sale \\| 12500 \\| cash \\| Caisse cash` | +12 500 Caisse ; total +12 500 | VALIDÉ SOUS RÈGLE DE NORMALISATION | NON |
| T-060 | « Reçu vingt mille FCFA par momo pour une vente. » | `mobile_money_sale \\| 20000 \\| mobile_money \\| Mobile Money` | +20 000 Mobile Money ; total +20 000 | RÉSERVE ACCEPTÉE | OUI |

*Fin du corpus gelé. Toute modification ultérieure impose une nouvelle version datée et un nouveau hash SHA-256.*
