# BizSense AI P0-1 — Correction des créances (D3 uniquement) : rapport final

Base : `origin/dev` @ `2e6d83c47bc94d3434ea44ea4dbcf41ecc70bcc6`
(worktree persistant `tmp/worktrees/p0-1-receivables-d3`, branche
`feat/p0-1-receivables-d3`). Le worktree d’audit initial sous `/tmp` a été
perdu au redémarrage du serveur ; l’implémentation y avait été intégralement
exécutée et testée avant la coupure, puis réappliquée à l’identique dans ce
worktree (tests ciblés relancés après reconstruction, §8).
Références : `docs/BIZSENSE_ADVISOR_AUDIT.md`,
`docs/BIZSENSE_FINANCIAL_CONSISTENCY_PLAN.md`,
`docs/BIZSENSE_FINANCIAL_DECISIONS.md` (D3 validée techniquement).

Décisions appliquées : **G1 OUI** (alias legacy `partial` en lecture seule),
**G2 OPTION COMPLÈTE sans refactoring large**, **G3 exclusion silencieuse des
encours avec traçabilité technique**. Périmètre strict respecté : D1, D4, D5,
règles de CA, retours, reversals, frais MM, écrivains financiers, snapshots
historiques, modèles IA, configurations et migrations **non modifiés**.
Aucun commit, push, PR ou déploiement n’a été effectué dans la session historique P0-1. État actualisé : le correctif P0-1 est committé dans `bf4f12c`, intégré dans `3280e13` ; rien n’a été pushed / mergé / déployé pour cette mission.

---

## 1. Validation préalable (Partie B) — compatible, aucune contradiction majeure

| Contrôle | Résultat |
|---|---|
| G1 compatible | Aucun écrivain ne produit `partial` ; l’alias ne vit que dans le helper de lecture. Tests §8 prouvent qu’aucun flux ne l’écrit. |
| G2 compatible | `ReceivableRead` exposait déjà `status` + `outstanding_amount` + `is_overdue`. Ajout **additif** de `is_open`/`is_inconsistent` calculés côté backend : aucun contrat cassé, aucune migration. Le frontend ne contient aucune liste de statuts. |
| G3 compatible | Le helper exclut les incohérentes et les diagnostique (`assess_receivable`, `has_inconsistent_receivable_state`) ; aucune publication nouvelle dans les agrégats. |
| Helper pur | `receivable_rules.py` n’importe que des modules standard (dataclasses, Decimal, Mapping) : aucun accès DB, aucun effet de bord, déterministe, testable hors requêtes. |
| Écrivains / snapshots intacts | `receivable_service.py`, `confirmation_service.py`, `sale_service.py`, `financial_snapshot_service.py` : **zéro modification** dans le diff. |
| Migration | Aucune nécessaire : statuts et montants existants suffisent ; l’inventaire n’a révélé aucun statut vivant hors du vocabulaire connu. |

## 2. Inventaire appliqué (rappel des faits qui fondent l’implémentation)

- **Statuts écrits** (créances clients) : `open` à la création,
  `partially_paid` après remboursement partiel, `settled` à solde nul —
  `confirmation_service.py:118-139,351-382`, `receivable_service.py:175-202`.
  Aucune transition nominale ne rouvre une créance soldée.
- **`partial`** : uniquement deux filtres de lecture historiques ; aucun écrivain,
  aucune donnée de test. Alias legacy de lecture (G1), jamais écrit.
- **Transitions** : création `open` (`outstanding = original`) → remboursements
  plafonnés au reste, décrément atomique, statut recalculé ; le canal
  conversationnel vise la plus ancienne créance ouverte du client.
- **Divergence centrale** : `Sale.amount_due` est figé à l’émission
  (`sale_service.py:97-110`) et n’est jamais mis à jour par un remboursement ;
  `outstanding_amount` est la seule source vivante du reste.
- **Consommateurs divergents avant correction** : BI excluait
  `partially_paid` (A3) ; weekly comptait tout reste > 0 sans statut ;
  le frontend ignorait le statut backend.

## 3. Architecture du helper central

Nouveau module `backend/app/services/receivable_rules.py` :

```python
CANONICAL_OPEN_RECEIVABLE_STATUSES = ("open", "partially_paid")
LEGACY_OPEN_RECEIVABLE_STATUSES = ("partial",)            # lecture seule (G1)
OPEN_RECEIVABLE_STATUSES = CANONICAL_... + LEGACY_...     # requêtes SQL
SETTLED_RECEIVABLE_STATUS = "settled"

@dataclass(frozen=True)
class ReceivableAssessment:
    status, source_outstanding_amount, canonical_remaining_amount,
    is_open, is_settled, is_inconsistent, reason

def assess_receivable_state(status, outstanding_amount) -> ReceivableAssessment
def assess_receivable(row) -> ReceivableAssessment        # ORM ou mapping
def is_open_receivable(row) -> bool
def receivable_remaining(row) -> int                      # contribution canonique
def has_inconsistent_receivable_state(row) -> bool        # diagnostic G3
def sum_open_receivables(rows) -> int
```

Le helper ne lit jamais `Sale.amount_due`, n’ouvre aucune session, n’écrit
rien, et ne promeut jamais un statut.

## 4. Règles métier effectivement implémentées

| # | Cas | Résultat du helper |
|---|---|---|
| 1 | `open`, reste > 0 | Ouverte, contribution = reste |
| 2 | `partially_paid`, reste > 0 | Ouverte, contribution = reste (**le bug BI est corrigé par ce cas**) |
| 3 | `partial` (legacy), reste > 0 | Ouverte en lecture défensive (`open_legacy_alias`), jamais écrite |
| 4 | `settled`, reste = 0 | Soldée, contribution 0, cohérente |
| 5 | `settled`, reste > 0 | **Incohérente**, exclue des encours, source inchangée |
| 6 | Statut inconnu / absent | **Incohérente**, exclue |
| 7 | Reste = 0 (tout statut ouvert) | Non incluse ; anomalie de statut signalée (`open_status_with_zero_outstanding`) |
| 8 | Reste < 0 | **Incohérente**, contribution 0 (jamais négative), source inchangée |
| 9 | Reste absent / non interprétable | `source_outstanding_amount = None`, exclue, motif explicite — **aucune valeur inventée** |

La normalisation (`strip().lower()`) est défensive : les écrivains posent des
minuscules. Les amounts booléens/fractionnaires non intégraux sont rejetés
comme non interprétables ; les `Decimal`/`float` intégraux sont acceptés.

## 5. Fichiers modifiés

| Fichier | Changement |
|---|---|
| `backend/app/services/receivable_rules.py` | **Nouveau** — helper central (§3) |
| `backend/app/services/business_intelligence_service.py` | `_receivables_summary` filtre par `is_open_receivable` et somme `receivable_remaining` ; prédicats temporels **inchangés** |
| `backend/app/services/business_advisor.py` | `_receivables` utilise `OPEN_RECEIVABLE_STATUSES` (top + total) ; aucun autre changement |
| `backend/app/services/weekly_summary_service.py` | Lignes filtrées par le helper avant `open_count`/`total_outstanding` et le prédicat d’échéance inchangé |
| `backend/app/schemas/receivable.py` | `ReceivableRead` expose en additif `is_open`/`is_inconsistent` calculés par le helper (validator `after`) |
| `src/lib/adapters.js` | `adaptReceivable` conserve `backendStatus` et `isOpen` (booléen backend ou `null`) ; statut d’affichage inchangé |
| `src/lib/store.jsx` | `creditsStats` exclut les lignes `isOpen === false` ; les lignes démo sans drapeau gardent la règle montant > 0 |
| `backend/app/tests/test_p0_1_receivables_consistency.py` | **Nouveau** — 12 tests (§7) |
| `src/lib/__tests__/adapters.test.js` | Assertions `backendStatus`/`isOpen` + test des drapeaux backend |
| `docs/BIZSENSE_P0_1_RECEIVABLES_REPORT.md` | Présent rapport |

Non modifiés (vérifié par diff) : `receivable_service.py`,
`confirmation_service.py`, `sale_service.py`, `sale_conversation_service.py`,
`financial_snapshot_service.py`, `financial_rules.py`, modèles, migrations,
configurations, modèles IA.

## 6. Consommateurs harmonisés

| Consommateur | Avant | Après |
|---|---|---|
| BI quotidienne/mensuelle, alertes, proactif (via BI) | `partially_paid` exclue des encours et des retards | Incluse via le helper ; échéances inchangées |
| Advisor santé / « qui me doit ? » / outil planner `get_receivables` | Déjà conforme (littéraux locaux) | Même règle, source unique `OPEN_RECEIVABLE_STATUSES` |
| Weekly + API `/api/reports/weekly-summary` | Tout reste > 0 compté, y compris `settled` incohérent | Seules les ouvertes canoniques/legacy comptent |
| API `/api/receivables` | Ligne brute | Ligne brute **+ `is_open`/`is_inconsistent` backend** (additif) |
| Frontend Crédits/dashboard | Actif = montant > 0 (statut ignoré) | Actif = montant > 0 **et** non exclu par le backend ; aucune liste de statuts en TS |
| Snapshot historique | Reconstruction par événements | **Inchangé** : le statut courant n’est jamais utilisé pour l’historique |

## 7. Comparaison avant/après des encours

Jeu de référence du test `test_reference_dataset_bi_before_and_canonical_after` :
R1 `open` 10 000 ; R2 `partially_paid` 4 000 ; R3 `settled` 0 ; R4 legacy
`partial` 2 500 ; R5 `settled` incohérent 3 000 ; R6 statut inconnu 2 000.

| | Avant | Après |
|---|---:|---:|
| BI (ancien filtre `open|partial`) | **12 500** | 16 500 |
| Advisor | 16 500 | 16 500 |
| Weekly (ancien filtre montant seul) | 21 500 | 16 500 |
| **Encours canonique (R1+R2+R4)** | — | **16 500** |

La différence BI de **+4 000 FCFA** est exactement R2 : la créance
partiellement remboursée (reste 4 000) que l’ancien filtre `("open","partial")`
excluait. Aucun forcing : le test recalcule l’ancienne formule sur les mêmes
lignes et obtient 12 500.

Traçabilité G3 sur ce jeu : 2 incohérentes exclues (R5 `settled` à reste
positif, R6 statut inconnu), détectées par `has_inconsistent_receivable_state`
et exposées ligne à ligne par `is_inconsistent` dans l’API. Aucune ligne
n’est modifiée, supprimée ou reclassée.

## 8. Résultats de tous les tests

Commandes exécutées avec le venv du dépôt principal
(`backend/.venv/bin/python`), SQLite de test temporaire dédié. Les suites
complètes ont été exécutées sur l’implémentation identique avant la coupure
du worktree `/tmp` ; les suites ciblées ci-dessous ont été **relancées avec
succès après reconstruction** dans le présent worktree.

| Suite | Commande | Résultat |
|---|---|---|
| Nouveau ciblé P0-1 | `python -m pytest app/tests/test_p0_1_receivables_consistency.py -o addopts='' -q` (dans `backend/`) | **12 passed** |
| Non-régression ciblée existante (10 fichiers : receivables, sales, financial audit, BI, weekly ×2, snapshot, planner, WhatsApp clarity, financial rules) | `python -m pytest -o addopts='' -q <les 10 fichiers listés au §8 du plan>` | **150 passed** (relancé après reconstruction) |
| Frontend ciblé | `node --test src/lib/__tests__/adapters.test.js` | **12 passed** (relancé après reconstruction) |
| Frontend complète | `npm test` (avec `node_modules` du dépôt principal lié temporairement dans le worktree d’audit dépourvu de dépendances, lien retiré ensuite ; sans dépendances, un seul fichier échouait sur `react` manquant, hors code) | **275 passed, 0 fail** |
| Backend complète | `python -m pytest -o addopts='' -q` (dans `backend/`) | **1425 passed, 19 skipped, 0 failed** (1444 collectés) |

Couverture des 10 cas exigés : vente intégralement à crédit, vente partiellement
payée, paiement partiel + second paiement, remboursement partiel, remboursement
intégral, soldée avec `Sale.amount_due` historique non nul (asserté figé à
10 000 pendant que l’encours tombe à 0), legacy `partial` (lecture +
aucune écriture : les flux réels ne produisent que les 3 statuts canoniques),
reste nul, négatif/incohérent (helper + intégration), plusieurs créances même
client (plus ancienne sélectionnée, total compté une fois). S’y ajoutent :
statut inconnu, amount absent (helper), parité BI/advisor/weekly à chaque
étape, non-double-comptage des retards (échéance hier : 1 comptage), API
`is_open`/`is_inconsistent`, snapshot inchangé (suite snapshot verte sans
modification du service), helper sans écriture (lignes identiques avant/après
les lectures).

Note de test : le cas retard utilise un `now` naive pour le résumé BI car
SQLite rend `due_date` naive — contournement propre au test, aucun prédicat
temporel du code n’a été modifié pour cela (D5 intacte).

## 9. Vérification des douze invariants financiers

| # | Invariant | État P0-1 |
|---|---|---|
| I1 | Périmètre confirmé/XOF/business | Inchangé (requêtes scopées existantes) ; le helper ne traverse jamais les commerces |
| I2 | Une écriture = un bucket | Chaque ligne de créance est classée une fois (ouverte/fermée/incohérente) |
| I3 | Signes reversals/corrections | Hors périmètre, inchangés ; le helper refuse toute contribution négative |
| I4 | Reste = `original − remboursements signés liés` | Vérifié par les transitions nominales (écrivains inchangés) et les cas 3–6 |
| I5 | Pas de double représentation | `Sale.amount_due` jamais lu comme reste (test cas 6) ; parité sans addition Sale+créance |
| I6 | Activité ≠ trésorerie | Inchangé (weekly filtre les créances, pas les flux) |
| I7 | Natures séparées | Périmètre créances uniquement ; apports/retours/frais non touchés |
| I8 | Transferts neutres | Inchangé |
| I9 | Échéances disjointes | **Reporté à D5 par construction** : prédicats inchangés, le chevauchement BI retard/échéance-du-jour préexiste et n’est ni créé ni résorbé ici |
| I10 | Manque ≠ zéro | Helper : montant absent → `source = None` + motif, jamais inventé |
| I11 | Temps explicite | Bornes et snapshot inchangés |
| I12 | Définitions versionnées | Commentaires de code + présent rapport ; rapports persistés non réécrits |

## 10. Absence de migration et d’écriture financière

- **Aucune migration** : ni modèle, ni `backend/alembic/` touchés (diff vérifié).
- **Aucune écriture ajoutée** : le helper est pur (aucune session, aucun flush) ;
  les seuls changements backend sont des filtres de lecture et deux champs de
  schéma calculés. Test dédié : statuts et montants inchangés après lectures.
- **Aucun statut écrit** en dehors des trois canoniques par les flux testés ;
  `partial` n’est jamais créé ni promu.

## 11. Limites restantes

1. **Volumes réels inconnus** : aucun accès production dans cette mission ;
   l’existence de lignes `partial` ou incohérentes en base réelle reste à
   mesurer avant déploiement (comptage lecture seule autorisé séparément).
2. **Alias legacy en lecture seule** : une éventuelle ligne `partial` serait
   comptée dans les encours mais son remboursement resterait refusé par
   l’admission actuelle (`open`/`partially_paid` seuls) — décision de
   migration/admission séparée si le volume le justifie.
3. **Incohérences exclues sans alerte agrégée** : la traçabilité est la
  classification du helper + les champs API par ligne ; aucun compteur
   d’incohérences n’est publié dans les rapports (G3 : pas de nouvelle interface).
4. **Liste Crédits** : une ligne incohérente `settled` à reste > 0 s’affiche
   toujours côté frontend avec son montant (statut d’affichage inchangé, D5),
   mais elle est exclue des statistiques d’encours.
5. **`creditsStats`** : le prédicat `isOpen !== false` est couvert via
   l’adapter et la suite complète ; `store.jsx` n’est pas importé par les
   tests node existants (JSX/React), donc pas de test unitaire direct du sélecteur.
6. **Snapshot signe** : la reconstruction des remboursements post-clôture
   conserve son comportement actuel (non signé) — chantier P0-2, inchangé ici.

## 12. Recommandation pour P0-2

**GO pour P0-2** (prochaine mission séparée, non commencée) : le socle D3 est
fermé — les trois consommateurs backend partagent une règle testée, le bug
`partially_paid` est corrigé, les incohérentes sont exclues et diagnostiquables,
et les suites complète backend/frontend sont vertes. P0-2 (signes des reversals
dans les ventilations et le snapshot) peut s’appuyer sur le helper et les
fixtures de parité créés ici. Aucune condition D3 ne reste ouverte, hors les
limites documentées §11 (volumes réels, admission legacy, surface d’alerte),
qui relèvent d’autorisations séparées.

---

## Bilan final

- **IMPLÉMENTATION : TERMINÉE** (D3 uniquement, diff borné listé en §5)
- **TESTS : VERTS** (12 nouveaux + 150 ciblés existants + backend complète
  1425 passed/19 skipped + frontend complète 275 passed)
- **P0-1 : GO**
- **P0-2 : GO** (mission séparée, non commencée automatiquement)

*Bilan historique P0-1 : aucun commit, push, PR ou déploiement effectué dans cette session ; le correctif est committé dans `bf4f12c`, intégré dans `3280e13`. PR #36 non touchée. Aucun accès à une base de production. État actualisé par la validation pré-pilote interne.*
