# M5-0.7 — Rapport de vérification des 60 cas

**Date :** 30 novembre 2026  
**Portée :** vérification documentaire et technique du corpus `M5_04`, sans appel API.  
**Verdict :** les 60 cas sont **structurellement vérifiés**, mais **non validés humainement**
et **non gelés**.

## 1. Références et empreintes initiales

| Élément | Valeur |
|---|---|
| Branche / HEAD | `dev` / `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852` |
| Corpus source | `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` |
| SHA-256 source | `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62` |
| Audit historique | `docs/M5_05_AUDIT_CORPUS_BENCHMARK.md` |
| SHA-256 audit | `abd78dd556cdce8f4eb55b2d54e7cb1463a05fb1f125b95da98d25baa0b1efb0` |
| Dossier humain | `docs/M5_07_VALIDATION_HUMAINE_CORPUS.md` |

## 2. Méthode

1. Extraction des 60 lignes du tableau principal de M5_04.
2. Contrôle des identifiants, du nombre de colonnes logiques et des doublons.
3. Lecture de chaque opération attendue et confrontation aux enums et au contrat
   `ExtractionResult` / `TransactionOperationDraft`.
4. Recalcul des impacts cash/Mobile Money/créance/stock avec
   `financial_rules.evaluate_operation` pour les 31 cas produisant une proposition.
5. Vérification que les cas incomplets ou incohérents échouent à
   `validate_operations` et ne peuvent pas devenir des écritures.
6. Contrôle de la présence des huit références LLM et des deux réserves.

## 3. Résultats des contrôles

| Contrôle | Résultat | Preuve |
|---|---|---|
| Identifiants | **60/60 uniques**, T-001 à T-060 | extraction ordonnée |
| Colonnes logiques | **60/60 à 7 cellules** | parseur masquant les `|` des code spans |
| Catégories | **15 catégories**, total 60 | M5_04 §3.1 |
| Cas avec proposition | **31** | ensemble des résultats `proposition` |
| Cas sans écriture | **29** | clarification, correction, annulation, consultation |
| Effets financiers | **31/31** conformes au code | `evaluate_operation` |
| Cas incomplets | **7/7 refusés** par `validate_operations` | T-012, T-016, T-030, T-031, T-033, T-054, T-055 |
| Références LLM | **8/8 identifiées** | T-008, T-015, T-019, T-022, T-024, T-027, T-058, T-060 |
| Réserves | **2** | T-046, T-049 |
| Validation humaine | **0/60** | colonnes `À VALIDER` |

## 4. Contrôle des montants et des effets

Les montants sont des entiers XOF positifs dans les propositions. Les cas de clarification
conservent le montant dans la fiche mais ne créent aucune écriture. Les effets calculés
incluent les transferts internes neutres, les ventes à crédit sans trésorerie, les
remboursements avec entrée et les frais Mobile Money séparés.

| ID | Montant(s) | Paiement(s) | Effet calculé | Contrôle |
|---|---|---|---|---|
| T-001 | 15 000 | cash | Ventes +15 000 ; Caisse +15 000 ; Trésorerie +15 000 | OK — proposition |
| T-002 | 8 500 | cash | Ventes +8 500 ; Caisse +8 500 ; Trésorerie +8 500 | OK — proposition |
| T-003 | 22 000 | cash | Ventes +22 000 ; Caisse +22 000 ; Trésorerie +22 000 | OK — proposition |
| T-004 | 3 200 | cash | Ventes +3 200 ; Caisse +3 200 ; Trésorerie +3 200 | OK — proposition |
| T-005 | 47 500 | cash | Ventes +47 500 ; Caisse +47 500 ; Trésorerie +47 500 | OK — proposition |
| T-006 | 12 000 | mobile_money | Ventes +12 000 ; Mobile Money +12 000 ; Trésorerie +12 000 | OK — proposition |
| T-007 | 9 500 | mobile_money | Ventes +9 500 ; Mobile Money +9 500 ; Trésorerie +9 500 | OK — proposition |
| T-008 | 30 000 | mobile_money | Ventes +30 000 ; Mobile Money +30 000 ; Trésorerie +30 000 | OK — proposition ; réf. LLM |
| T-009 | 6 800 | mobile_money | Ventes +6 800 ; Mobile Money +6 800 ; Trésorerie +6 800 | OK — proposition |
| T-010 | 5 000 | unknown | Ventes +5 000 ; Créance +5 000 ; Trésorerie 0 | OK — proposition |
| T-011 | 18 000 | unknown | Ventes +18 000 ; Créance +18 000 ; Trésorerie 0 | OK — proposition |
| T-012 | 7 500 | unknown | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-013 | 4 000 | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-014 | 2 000 | cash | Caisse +2 000 ; Créance -2 000 ; Trésorerie +2 000 | OK — proposition |
| T-015 | 5 000 | mobile_money | Mobile Money +5 000 ; Créance -5 000 ; Trésorerie +5 000 | OK — proposition ; réf. LLM |
| T-016 | 3 000 | unknown | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-017 | 12 000 | unknown | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-018 | 12 500 | cash | Caisse -12 500 ; Trésorerie -12 500 | OK — proposition |
| T-019 | 4 000 | cash | Caisse -4 000 ; Trésorerie -4 000 | OK — proposition ; réf. LLM |
| T-020 | 25 000 | cash | Caisse -25 000 ; Stock +25 000 ; Trésorerie -25 000 | OK — proposition |
| T-021 | 15 000 | mobile_money | Mobile Money -15 000 ; Trésorerie -15 000 | OK — proposition |
| T-022 | 300 | mobile_money | Mobile Money -300 ; Trésorerie -300 | OK — proposition ; réf. LLM |
| T-023 | 250 | cash | Caisse -250 ; Trésorerie -250 | OK — proposition |
| T-024 | 500 | mobile_money | Mobile Money -500 ; Trésorerie -500 | OK — proposition ; réf. LLM |
| T-025 | 10 000 | cash | Caisse -10 000 ; Trésorerie -10 000 | OK — proposition |
| T-026 | 7 500 | mobile_money | Mobile Money -7 500 ; Trésorerie -7 500 | OK — proposition |
| T-027 | 3 000 | cash | Caisse -3 000 ; Trésorerie -3 000 | OK — proposition ; réf. LLM |
| T-028 | 20 000 | unknown | Caisse -20 000 ; Mobile Money +20 000 ; Trésorerie 0 | OK — proposition |
| T-029 | 15 000 | unknown | Caisse +15 000 ; Mobile Money -15 000 ; Trésorerie 0 | OK — proposition |
| T-030 | 5 000 | unknown | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-031 | 45 000 ; 12 500 ; 5 000 | à préciser ; à préciser ; unknown | Aucune écriture ; si clarifié : vente 45 000 selon paiement, dépense -12 500, crédit +5 000 en créance | OK — aucune écriture |
| T-032 | 30 000 ; 4 000 | cash ; cash | Ventes +30 000 ; Caisse +34 000 ; Créance -4 000 ; Trésorerie +34 000 | OK — proposition |
| T-033 | 18 000 ; 2 000 ; 5 000 | mobile_money ; à préciser ; à préciser | Aucune écriture ; si clarifié : Mobile Money +18 000, dépense -2 000, retrait -5 000 | OK — aucune écriture |
| T-034 | 10 000 ; 3 000 | unknown ; cash | Ventes +10 000 ; Caisse +3 000 ; Créance +7 000 ; Trésorerie +3 000 | OK — proposition |
| T-035 | 8 000 ; 6 000 | unknown ; mobile_money | Ventes +6 000 ; Caisse -8 000 ; Mobile Money +14 000 ; Trésorerie +6 000 | OK — proposition |
| T-036 | 15 000 | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-037 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-038 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-039 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-040 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-041 | 18 000 | cash | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-042 | 2 500 | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-043 | 7 000 | cash + mobile_money (à répartir) | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-044 | 4 000 | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-045 | 10 000 | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-046 | 16 000 (correction) | — | Aucune écriture ; mise à jour du brouillon en attente | RÉSERVE — formulation |
| T-047 | — | — | Aucune écriture ; mise à jour du brouillon en attente | OK — aucune écriture |
| T-048 | — | — | Aucune écriture ; aperçu d’annulation | OK — aucune écriture |
| T-049 | 20 000 (potentiel) | — | Aucune écriture ; clarification | RÉSERVE — pending |
| T-050 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-051 | — | — | Aucune écriture ; réponse déterministe | OK — aucune écriture |
| T-052 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-053 | — | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-054 | 10 000 | cash / mobile_money contradictoires | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-055 | 8 000 | mobile_money / cash contradictoires | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-056 | 6 000 | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-057 | 5 000 / 7 000 contradictoires | — | Aucune écriture ; soldes inchangés | OK — aucune écriture |
| T-058 | 15 000 | cash | Ventes +15 000 ; Caisse +15 000 ; Trésorerie +15 000 | OK — proposition ; réf. LLM |
| T-059 | 12 500 | cash | Ventes +12 500 ; Caisse +12 500 ; Trésorerie +12 500 | OK — proposition |
| T-060 | 20 000 | mobile_money | Ventes +20 000 ; Mobile Money +20 000 ; Trésorerie +20 000 | OK — proposition ; réf. LLM |

## 5. Constats détaillés

### 5.1 Conformité au contrat

- `ExtractionResult.operations` est bien une liste de `TransactionOperationDraft`.
- `IntentResult` n’est pas implémenté et n’est pas utilisé comme schéma de sortie.
- `payment_method=unknown` est accepté dans un brouillon mais refusé par
  `validate_operations` pour les types à impact trésorerie ; aucun brouillon incomplet
  n’est écrit.
- `T-031` utilise `cash_sale` comme placeholder lorsque le paiement d’une vente est
  inconnu ; cette valeur n’est pas une écriture validée.
- La notation source `inconnu` de T-016/T-017 correspond au contrat `unknown`.

### 5.2 Points de vigilance

- **T-046** : formulation originale conservée, variante testable proposée, réserve maintenue.
- **T-049** : pending `transaction_preview` requis ; sans lui, aucune correction ne peut
  être déterminée.
- **Huit références LLM** : elles ne mesurent pas la reproductibilité de l’extracteur
  déterministe.
- **M5_04 §2.1** mentionne encore RodiumAI comme « canal optionnel », alors que la décision
  M5-0.7 le retient comme fournisseur d’accès principal. Contradiction documentaire à
  corriger dans une passe autorisée.
- **M5_03 §9** signale une incohérence de volume dans M5-0.1 (5 000 opérations/mois
  contre 50 000 pour 100 × 500) et précise ne pas la corriger dans sa mission. Dette
  documentaire ouverte, sans contradiction avec la décision RodiumAI.

## 6. État Git avant/après

| Élément | Avant | Après |
|---|---|---|
| Branche | `dev` | `dev` (inchangée) |
| HEAD | `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852` | `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852` (inchangé) |
| Entrées `git status --short` | 278 | 283 |
| Commit / push / déploiement | aucun | aucun |

Les trois livrables M5-0.7 sont non suivis :

- `docs/M5_07_VALIDATION_HUMAINE_CORPUS.md` (enrichi) ;
- `docs/M5_07_RAPPORT_VERIFICATION_CORPUS.md` (nouveau) ;
- `docs/M5_07_PROCEDURE_GEL_CORPUS.md` (nouveau).

L’écart de 278 à 283 ne peut pas être attribué intégralement à cette mission :
`M5_01`, `M5_02`, `M5_03` et `M5_07_ARCHITECTURE_RODIUMAI.md` ont été modifiés ou créés
par un autre processus pendant la session. Aucun de ces documents n’a été écrasé.

### Empreintes finales

| Fichier | SHA-256 |
|---|---|
| `M5_04_PROTOCOLE_BENCHMARK_IA.md` | `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62` |
| `M5_07_VALIDATION_HUMAINE_CORPUS.md` | `57246a5557412e0b91e4bba476fe33d7efb3708b05b2f10d7467ff1553fa0f71` |
| `M5_07_RAPPORT_VERIFICATION_CORPUS.md` | non auto-référencé (le présent document) |
| `M5_07_PROCEDURE_GEL_CORPUS.md` | `ac362159ee4ed08faec603a4c94c37b62c5b169bfad3f9c4896fb17592d2ca29` |

## 7. Conclusion

Le corpus est **vérifié structurellement et comptablement** pour les 60 cas. Il n’est
**pas validé humainement**, **pas gelé** et **pas autorisé pour un benchmark**. Les 31
propositions produisent les effets attendus ; les 29 cas sans écriture restent sans effet
sur les soldes.

*Aucun code applicatif, aucun appel API, aucun benchmark, aucun coût fournisseur,*
*aucune validation simulée, aucun commit, push ou déploiement.*
