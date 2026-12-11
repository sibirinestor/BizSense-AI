# BizSense AI — Field Intelligence Readiness Audit

**Date :** 2026-12-10
**Branche isolée :** `feat/field-intelligence`
**Commit de base :** `53fefa7`
**Statut final : C — validation interne contrôlée seulement ; pilote fermé bloqué**
**Données :** synthétiques uniquement ; aucun commerçant réel, aucune donnée financière réelle, aucun contact terrain.

---

## 1. Mission et périmètre

Cette mission vérifie si BizSense AI est **vraiment** utilisable par des commerçants de Lomé, pas seulement validé sur des scénarios synthétiques. Elle commence par un audit honnête, puis n'applique que des correctifs minimaux, reproduits, testés et **non couverts par une interdiction d'arbitrage**.

### Fait dans cette mission

- Inspection du dépôt, des branches, des commits, du worktree et des documents existants.
- Comparaison du code avec les rapports antérieurs (`BIZSENSE_INTERNAL_VALIDATION_REPORT`, `BIZSENSE_INTELLIGENCE_AUDIT`, `BIZSENSE_FINANCIAL_DECISIONS_PENDING`, `docs/validation/*`, pilot kit `docs/pilot-lome-10-15/`).
- Quatre audits read-only parallèles rendus : **financier D1/D4/D5**, **conversationnel**, **Advisor**, **canaux/UX**. Un cinquième audit **mémoire/langues** n'a pas pu rendre son rapport (limite fournisseur / free usage limit) ; ce point est marqué **non vérifié**, pas comme validé.
- Sondage direct du pipeline conversationnel, de l'extracteur et des services de confirmation/correction/annulation sur données synthétiques, base de test isolée.
- Création d'un benchmark synthétique **106 scénarios**, huit catégories, avec runner honnête `passed` / `failed` / `known_gap_failed` / `not_evaluable`, plus marquage `partial_evaluation`. Voir `BIZSENSE_FIELD_BENCHMARK.md`.
- Corrections minimales et régressions. Voir `BIZSENSE_FIELD_CONVERSATIONAL.md`, `BIZSENSE_FIELD_FINANCIAL_INTEGRITY.md`.
- Corpus livré : `backend/app/tests/corpus/field_benchmark/scenarios.json`.
- Runner livré : `backend/scripts/run_field_benchmark.py`.
- Résultat JSON : `docs/validation/FIELD_BENCHMARK_RESULTS.json`.
- Régressions terrain livrées : `backend/app/tests/test_field_intelligence_regressions.py` (21 tests).

### Explicitement interdit et non fait

- Pas de push, pas de merge, pas de PR, pas de déploiement.
- Pas de changement en production, pas de secret, pas de config sensible, pas de migration.
- Pas de contact commerçant, pas de données financières réelles sans autorisation explicite.
- Pas de changement de routage modèle ; modèles principal et secondaire inchangés ; accès LLM reste gouverné par la configuration existante, désactivé par défaut en test.
- Pas de réécriture D1/D4/D5 ; aucune convention comptable, nomenclature Mobile Money/frais ou sémantique de dates inventée.
- Pas de merge `origin/audit/business-memory` / PR36 ; conditions F1–F9, migration `0038_business_memory_facts`, sécurité, PostgreSQL, backup, retention, consentement et autorisation humaine non satisfaites.
- Pas de système secondaire ou fallback non testé proposé comme remplaçant.
- Pas de test supprimé ; les sondes temporaires ont été retirées ; les tests existants restent intacts.

---

## 2. Échelle A–D et verdict

| Niveau | Définition opérationnelle |
|---|---|
| **A — Pilote fermé autorisable** | Chaque invariant critique est prouvé ; aucun point critique reproduit restant ; conventions D1/D4/D5 arbitrées ; sécurité et canaux validés ; consentement terrain obtenu ; **aucun point critique ne bloque**. |
| **B — Pilote fermé possible sous conditions** | Aucun point critique bloquant restant sur le périmètre contraint, mais conditions contractuelles, opérationnelles, terrain ou non-critiques restent à lever. |
| **C — Validation interne contrôlée seulement** | Tests synthétiques et régressions solides ; **au moins un point critique reproduit, arbitrage ou validation terrain bloque** le pilote fermé. Usage interne supervisé possible. |
| **D — Non prêt** | Données/produit/processus insuffisants, points critiques ouverts et revenir après correctifs fondamentaux. |

**Verdict retenu : C.**

**Raison centrale, conforme à la règle bloquante :** plusieurs erreurs financières critiques **reproduites** restent ouvertes ou nécessitent un arbitrage humain. Aucun correctif local ne rend le système prêt pour un pilote fermé. Une seule issue critique financière, d'isolation ou d'écriture non confirmée suffit à bloquer la readiness ; ici la catégorie bloquante démontrée est **la fiabilité financière**. Aucun contournement d'écriture sans confirmation n'a été reproduit, mais cela ne compense pas une classification financière fausse.

---

## 3. Points critiques bloquants

| ID | Constat reproduit | Statut | Condition de levée |
|---|---|---|---|
| **C-F1** | « Kossi a payé 5 000. » → **dépense** 5 000, pas remboursement/vente désambiguïsée (audit conversationnel HEAD + sonde). | Ouvert, critique | Exiger clarification avant tout aperçu écrivable ; ne pas créer de dépense par défaut. Tests négatifs et positifs. |
| **C-F2** | « J'ai reçu 5 000 du client. » → **vente cash** 5 000, pas remboursement/créance désambiguïsée. | Ouvert, critique | Exiger vente ou remboursement ; ne pas supposer ; tests. |
| **C-F3** | Paiement partiel client → dépense / total réduit. | **Corrigé localement pour `n'a payé que`, `a payé une partie`, `payé X pas Y`, paiement sur dette existant** + tests ; variante **« La cliente Awa a payé 3 000 sur les 10 000 »** reste un écart connu sûr (clarification, pas écriture fausse). | Schéma paiement partiel / reste dû et convention humaine si on veut auto-enregistrer ; ne pas arbitrer D1 silencieusement. |
| **C-F4** | Correction montant payé → total écrasé. | **Corrigé pour `n'a payé que`, `a payé une partie`, `payé X pas Y`** + tests ; benchmark `cor-*` et régression. | Conserver la protection ; schéma séparé `total` / `paid` seulement si arbitré. |
| **C-F5** | Prix total vs unitaire : « 2 sacs à 18 000 pour 36 000 cash » → total 18 000. | **Corrigé** : total explicite + unitaire reconciliés ; total 36 000 enregistré + test conversationnel. | Conserver tests ; étendre aux formes orales. |
| **C-F6** | Cash / Mobile Money inversé par sous-chaîne `om`. | **Corrigé** `_contains_word` + tests `commerçant`, `tomates`, `complété`, `nom`, vrais tokens. | Conserver régressions. |
| **C-F7** | Remboursement sortant / remboursement reçu inversé en multi-opération. | **Corrigé** détection `remboursé…` sortant sans capter `m'a remboursé` / `par Koffi` + tests. | Conserver régressions ; arbitrage retour D1 reste ouvert. |
| **C-F8** | Question « il me reste combien » répondue par le stock. | **Corrigé** `_EXPECTED_BALANCE`, `_answer_stock_quantity`, `stock` vs `reste`, tests solde/stock. | Conserver régressions ; vérifier « reste du riz » etc. |
| **C-F9** | Corrections `En fait, le client n'a payé que 15 000`. | **Corrigé** + régression conversationnelle : total conservé, clarification. | Conserver régression. |
| **C-F10** | Annulations `Annule ce que je viens de dire`, `Annule`. | **Corrigé** `_is_cancellation`, `_is_pending_cancellation_rejection`, `_CANCEL_LAST_RE` + tests pending ; `test_confirmed_natural_cancellation_uses_reversal_not_delete`. | Conserver tests ; convention période D5. |
| **C-F11** | `expense_rise` déclenché sur « Pourquoi mes dépenses ont baissé ? » ; observation de hausse même sans hausse ; autres erreurs Advisor. | Ouvert, critique pour diagnostic | Corriger direction + preuves + période ; restreindre le pilote aux requêtes vérifiées. |
| **C-F12** | Divergences D1/D4/D5 : CA `Sale` vs `Transaction`, `amount_due`, retours, frais Momo, échéances. | Bloqué arbitrage humain | Humain tranche D1/D4/D5 + tests numériques ; **ne pas coder par intuition**. |
| **C-F13** | Écritures possibles sur un aperçu faux confirmé. | Aucun contournement d'écriture sans confirmation reproduit ; **mais** fausses classifications/montants vus en aperçu restent bloquantes. | Corriger reproductions ; tester confirmation explicite, correction, annulation, expiration, doublon, `business_id`. |

**Lacunes connues sûres mais bloquantes usage terrain** (aucune écriture fausse observée) : `J'ai vendu X et Y` / multi-lignes ; `J'ai vendu…, le client a payé…` ; `La cliente Awa a payé…sur…` ; `Kossi paiera demain` D5 ; `Supprime la dernière vente` ; `J'ai pris…` ambigu ; `J'ai envoyé…` source manquante ; `Frais de transfert…` ; questions de diagnostic non couvertes. Voir `BIZSENSE_FIELD_BENCHMARK.md` (17 `known_gap_failed`).

---

## 4. Ce qui est **prouvé**

### Invariants de sécurité / d'écriture

- **Aucune écriture sans confirmation explicite.** Le pipeline crée un `PendingConfirmation` / `sale_preview`, reformule, demande `1. Confirmer`, `2. Modifier`, `3. Annuler` ; `confirm_pending` / `handle_sale_confirmation` n'écrivent qu'après confirmation.
- **Backend comme source de vérité.** Les montants proviennent d'extraction validée + calculs backend ; le LLM, quand activé, est en lecture seule, réponses ancrées sur résultats d'outils ; jamais d'écriture LLM.
- **Pas de conversion silencieuse d'un manque en zéro.** Extraction rejette montant absent/ambigu/négatif ; inventory et marge renvoient « ? » / `None` / non calculable ; document `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`.
- **Pas d'invention.** Produit inconnu non supposé, client non inventé, moyen de paiement `unknown`, coût manquant rendant marge non calculable, suggestions non chiffrées contrôlées.
- **`business_id` strict.** Requêtes services filtrées par commerce ; tests `backend/app/tests/test_phase16_multi_tenant_isolation.py`, tests pending/Advisor, vérifications Advisor `business_id`. Aucune fuite reproduite dans cette mission. Preuve externe de sécurité complète reste condition de pilote.
- **Corrections / annulation.** `apply_correction`, `cancel_pending`, `cancel_transaction`, `correct_transaction` cadrés ; reversal inverse effets sans double comptage ; originale conservée ; idempotence pending + voix ; `reversal_of_id`. Conventions de période / retour restent D1/D5.
- **Confidentialité.** Aucun secret lu ; aucune donnée production ; aucune PII réelle ; scénarios synthétiques. Voir `BIZSENSE_FIELD_CHANNELS_UX.md`.

### Tests exécutés

- Suite ciblée terrain + extracteur + conversation + vente + multi-opérations + corpus + **20 régressions** : verts.
- Régressions spécifiques ajoutées pour chaque correctif appliqué (direction, paiement partiel, total/unitaire, paiement méthode, corrections, annulations, solde/stock).
- Suite backend complète : **`1719 passed`, `19 skipped`, `0 failed`, code retour `EXIT=0`.** Commande `cd backend && python -m pytest -q --disable-warnings`, venv projet, `PYTHONPATH=.`. Sur base `53fefa7`, ajout `+21` régressions terrain.
- Benchmark `python scripts/run_field_benchmark.py --out ../docs/validation/FIELD_BENCHMARK_RESULTS.json`.
- Frontend / gateway : non modifiés dans cette mission ; derniers résultats checkpoint **277 / 37** ; non re-exécutés ici sauf mention contraire. Prior backend checkpoint `1698 passed, 19 skipped` à `53fefa7`, **remplacé par mesure actuelle `1719 passed, 19 skipped, 0 failed`**.

---

## 5. Ce qui est **synthétique**, **non testé**, **inconnu** ou **non arbitré**

- Benchmark **106 scénarios synthétiques**, pas 106 scénarios terrain ; aucune validation par vrai commerçant ; `known_gap_failed` = échecs connus, pas couverture ; `partial_evaluation` = contrôle partiel.
- Lomé / pilote : pilot kit inspecté ; aucun test terrain, aucun consentement merchant, aucun appel WhatsApp réel post-mission, aucun voice réel consenti.
- Langues : **French only** ; accents synthétiques ; oralité synthétique ; Lomé accents non mesurés au niveau transcription ; **Mina/Gen** et **Éwé** indisponibles / non validés ; aucune expression Mina/Éwé inventée.
- Voice : STT/TTS, WER, bruit, débit, noms propres, nombres, formats réels **non mesurés**.
- LLM : provider réel **non appelé** ; qualité modèles configurés non re-mesurée ; routage inchangé ; coûts/caps réels non mesurés dans cette mission.
- Channels : WhatsApp Cloud, Baileys, hybride, 24 h, templates, session, QR, reconnexion, médias, timeouts, double voie, dashboard E2E restent conditions ; checkpoint `linked=true/connected` ne prouve pas E2E.
- **D1/D4/D5 NON ARBITRÉS** : CA ventes/retours/reversal, frais/commissions Mobile Money, dates/échéances/fuseaux, corrections/reversal période. Aucune convention choisie.
- **PR36 Business Memory absent de HEAD** ; `origin/audit/business-memory` / `0038` non mergé ; F1–F9 etc. non satisfaits.
- Business Memory absent de HEAD ; pas de migration.

---

## 6. Changements appliqués (minimaux, sans D1/D4/D5)

Fichiers source modifiés :

1. `backend/app/services/transaction_extraction.py`
   - matching moyen de paiement par **mot entier**, pas sous-chaîne `om` ;
   - garde-fou paiement partiel client + faux client ;
   - variante `payé X pas Y` ; `a payé une partie` ; `n'a payé que` ; `sur sa dette` routing existant ;
   - direction remboursement sortant multi-opération ; protection `m'a` / `par`.
2. `backend/app/services/confirmation_service.py`
   - `apply_correction` refuse de remplacer le total d'une vente par montant payé / paiement partiel ; message de clarification ; corrections `montant`, `Non ce n'était pas X mais Y`, `montant X` préservées.
3. `backend/app/services/message_processor.py`
   - annulations naturelles + `annuler/annule/cancel ce que je viens de dire`, `ce que j'ai dit`, `mon dernier message`, `ma dernière phrase`, `la dernière opération/vente…`, `annule`, sans toucher opération confirmée.
4. `backend/app/services/assistant_insights.py`
   - `il me reste combien`, `combien il me reste`, `me reste combien`, solde vs stock ; exclusions stock ; liste stock uniquement si demandée ; no-match conservatif.
5. `backend/app/ai/sale_extraction.py`
   - `pour X` / `au total` / `total` + `X au total` explicite ; suffix paiement + ponctuation ; extraire unitaire + total ; `_resolve_line_total_hint` choisit total si présent ; jamais silencieusement unitaire.

**Aucun changement** dans les formules financières D1/D4/D5, schémas, migrations, frontend, gateway, modèles, permissions, secrets, production.

---

## 7. Conditions minimales pour un premier pilote fermé

### Conditions produit bloquantes

1. **Fermer les classes reproduites C-F1/C-F2** : phrases où l'argent reçu ou payé ne permet pas de distinguer vente / remboursement / paiement partiel / dépense / paiement fournisseur ; refuser clarification avant aperçu écrivable. Pas d'auto-classification par défaut.
2. **Support paiement partiel / reste dû** ou restriction contractuelle explicite « pilote piloté : toute vente partielle passe en clarification, jamais auto-enregistrement ». Si auto-enregistrement, schéma `total` / `paid` + reste + client + moyen + échéance **human-approved**.
3. **Corrections robustes** : montant total vs montant payé vs prix unitaire vs prix total ; paid-vs-total ; sujet client vs boutique ; type ; moyen ; date ; catégorie ; client/fournisseur ; annulation naturelle ; annulation confirmée avec reversal + convention période.
4. **Multi-opérations / multi-lignes** minimal : énumérations `et`, `,`, virgules, `tout cash`, `chacun`, `pour X`, `montant payé`, `reste dû`, opérations dans la même phrase, clarification sans boucle.
5. **Advisor** : corriger `expense_rise` sur baisse ; `activity_drop` direction réelle ; `cash_drop` mesure vs variation ; `cash_gap` source `cash_gap` ; périodes ; zéro vs donnée manquante ; `profitability`/`affordability` limités marge brute vs bénéfice net. Sinon **restreindre pilote aux questions vérifiées**.
6. **Canaux pilote** : choisir WhatsApp Cloud **ou** Baileys, **pas hybride**, sans double voie ; tester session, doublon, timeout, reprise, 24 h si Cloud, template si hors fenêtre, correction UI/WhatsApp, confirmation explicite, annulation, expiration, dashboard refresh, message long, erreur réseau.
7. **Web si utilisé** : `PendingPreview` `operation.type` → `transaction_type` ; refresh `TextAssistant.confirm` ; correction UI ; aperçu filtré `conversation_id`/`channel` ; payé/comptant ; formulaire vente sémantique.
8. **Gateway** : synchroniser version (`53fefa7` cible vs checkpoint `2e6d83c`) ; vérifier `session-backup` Dec 9 ; mode simple ; test double voie.

### Conditions arbitrage humain

9. **D1** : CA ventes/retours/reversal/corrections, source `Sale` vs `Transaction`, `outstanding_amount`, `amount_due`, retours partiels/totaux, période reversal.
10. **D4** : définition « dépenses » ; commissions/frais Mobile Money (`commission momo`, `frais_retrait`, `frais_transfert`, `frais_mobile_money`, `frais de transfert`, `frais de retrait`, `frais déduits`), brut/net, classification, reversal, responsable.
11. **D5** : `occurred_at`, `recorded_at`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `Africa/Lome`, `overdue`, `due_today`, crédit sans échéance, `partial`, corrections/annulation période close, date future multi-op.
12. Confirmer French-only pilote ; si Mina/Gen/Éwé requis, contrôles natifs ; accents Lomé ; WER ; voice sample consenti. Hors pilote French-only sinon.
13. **Arbitrage financier au-delà D1/D4/D5** : propriétaire, retraits, apports, fournisseurs, stock, remboursements sortants, ventes à crédit, renouvellements, marge, charges, coûts.

### Conditions terrain / pilote

14. Scénario **docs/pilot-lome-10-15/** rejoué sur données **synthétiques puis consenties** ; pilote **closed**, liste boutiques, périmètre French, formation `1/2/3`, menu, clarification, correction, annulation, expiration, support.
15. Source pilote + convention comptable SYSCOHADA si exigée ; stock + prix produit valides ; coûts pour marge si testée ; due_date pour créances si testée ; mobile money réel consenti.
16. Consentement commerçant, RGPD + local, conservation, suppression, PII audio, journaux, screenshots, transcriptions, retention, accès, droit retrait, responsabilité, confidentialité, propriété, incident.
17. Sécurité : `business_id`, cross-tenant adversarial, IDOR, session, rate limits, webhook signatures, internal token, backups, secrets, **PostgreSQL** tests, restore, rollback, monitoring, alerts, logs sans secrets/PII.
18. Budgets LLM/STT/TTS et mesure coût réel, latence, disponibilité, transcription erreurs, couverture, rate limits, circuit breakers, fallback explicite ; si LLM activé.
19. Production read-only checks, déploiement **séparément autorisé**, backup, migration check (si séparée autorisée), no silent patches, human supervision, stop/rollback.

### Conditions PR36

- Non pilote Business Memory sauf **merge explicite** après F1–F9, `0038_business_memory_facts`, migration + reconstruction + historique + clôtures + backup + retention + consentement + retrieval + `business_id`, **PostgreSQL**, security review, full test, autorisation humaine.

---

## 8. Verdict condensé

- **Financier :** correctifs ciblés livrés pour erreurs reproduites non D1/D4/D5 ; **points critiques restants**.
- **Conversationnel :** pipeline confirmation-first solide ; langage naturel non fiable sur classes ambiguës ; French synthetic only.
- **Advisor :** calculs sourcés mais diagnostic direction/précision incomplet ; restrict si non corrigé.
- **Canaux :** web/WhatsApp/voice même cœur ; canaux non prouvés réels ; dual inbound / session / gateway risques.
- **Benchmark :** voir compteurs réels du rapport JSON ; pas de validation merchant.
- **Sécurité `business_id`, confirmation, no-invention, no auto-write :** prouvés par code + tests existants + régressions ; verification exhaustive pilote restante.
- **D1/D4/D5 :** NON ARBITRÉS.
- **PR36 :** NON MERGE.
- **Niveau : C.**

Détails : `BIZSENSE_FIELD_CONVERSATIONAL.md`, `BIZSENSE_FIELD_FINANCIAL_INTEGRITY.md`, `BIZSENSE_FIELD_CHANNELS_UX.md`, `BIZSENSE_FIELD_BENCHMARK.md`, `BIZSENSE_FIELD_ROADMAP.md`.
