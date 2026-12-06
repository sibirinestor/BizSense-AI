# Mission 12 — Fiabilité financière

## 1. Distinctions vérifiées

| Concept | Définition dans BizSense AI | Source de vérité |
|---|---|---|
| Chiffre d'affaires | Ventes confirmées (payées + à crédit) sur la période | `Transaction` type sale, status confirmed |
| Encaissements | Montants effectivement reçus (cash + mobile money) | `amount_paid` des ventes confirmées |
| Ventes à crédit | Part non payée d'une vente (reste dû) | `receivables.outstanding` |
| Dépenses | Sorties d'argent confirmées | `Transaction` type expense, status confirmed |
| Remboursements | Entrées liées à un crédit client | `Transaction` type refund |
| Transferts internes | Mouvements entre caisse et Mobile Money (ne sont ni revenu ni dépense) | `Transaction` type transfer |
| Solde de caisse | Encaissements cash − dépenses cash − transferts sortants + transferts entrants | calcul déterministe |
| Solde Mobile Money | Idem sur le compte mobile | calcul déterministe |
| Marge / bénéfice | Chiffre d'affaires − coût des marchandises (si coût connu) − dépenses | `financial_snapshot_service` |

## 2. Garanties respectées

- **Aucune donnée inventée** : les réponses analytiques (`answer_general_question_with_ai`, `answer_business_question_with_ai`) ne reçoivent que le snapshot calculé par le backend ; le provider IA ne peut pas inventer de montant.
- **Aucune écriture sans confirmation** : toute opération passe par un `PendingConfirmation` ; l'utilisateur doit répondre 1/confirmer/oui/ok/valider. Les boutons interactifs sont liés à l'aperçu courant (namespace `confirm:{pending_id}`).
- **Annulation avec audit** : l'opération annulée reste dans l'historique avec le statut « annulée » ; les soldes sont recalculés.
- **Transferts internes non comptés comme revenu** : distinction explicite dans `transaction_service` et le snapshot.
- **Crédits et remboursements tracés** : `receivables` séparés du chiffre d'affaires encaissé.
- **Idempotence** : un message WhatsApp dupliqué ne crée pas de doublon (clé `external_message_id` / `get_message_by_external_id`).
- **Isolation par business** : chaque numéro est mappé à un `business_id` ; aucune donnée cross-business.
- **Montants négatifs refusés** : `has_negative_amount` / `INVALID_AMOUNT_MESSAGE`.
- **Extraction déterministe** : `SimulatedTransactionExtractor` (et l'extracteur LLM en prod) ne calcule pas de montants ; ils viennent du texte utilisateur.

## 3. Risques résiduels

- Le coût des marchandises (COGS) n'est pas toujours renseigné → la marge peut être « à confirmer » si les données manquent. Le bot l'indique via `data_quality.missing`.
- La trésorerie théorique vs montant déclaré peut diverger (écart de caisse) ; le bot signale l'écart sans conclure.
- Les opérations créées avant confirmation d'un pending expiré sont perdues (comportement voulu : `SALE_PENDING_EXPIRED_MESSAGE`).
- Aucun rapprochement bancaire automatique (hors périmètre).

## 4. Verdict

La fiabilité financière est **solide pour une démo et un pilote limité** : calculs déterministes, confirmation obligatoire, audit trail, isolation. La marge reste dépendante de la qualité des données saisies (coût des marchandises).
PY