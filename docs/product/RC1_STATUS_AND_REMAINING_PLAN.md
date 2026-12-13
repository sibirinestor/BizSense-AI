# RC1 — État vérifié et plan restant

> **Incident documentaire — paquet d'audit perdu.** Les 7 audits de
> `docs/audits/intelligence/` et leur `MASTER_IMPROVEMENT_PLAN.md` ont été
> perdus lorsque le worktree temporaire a été effacé par un redémarrage
> serveur. Seul `docs/audits/intelligence/EVAL_PROTOCOLS_DRAFT.md` survit
> (commit `1499662`). Ce document **ne restaure pas** les fichiers perdus et
> **n'invente pas** leur contenu : il reconstruit l'état RC1 à partir de
> preuves vérifiables (commits, code, tests, sorties conservées).

## 1. Périmètre et méthode

- **Référence de code : `525ebf0`** (sur `acf02bd` + `ce01832`, `ad712c8`,
  `8758f33`), tête poussée sur `origin/dev` et `origin/preprod` dans cette
  tranche. La branche locale `devpreprod` est obsolète (`c6abbc1`,
  2026-12-04) et ne contient pas cette tranche.
- Le document a été rédigé pendant que le HEAD bougeait ; les tranches
  parallèles apparues pendant la rédaction (CTA catalogue, gating
  fournisseur, dettes fournisseurs, garde adversariale) ont ensuite été
  revues, testées et commitées séparément — elles sont comptées ci-dessous
  avec leurs hashes.
- Sources : `git log/show`, en-têtes et chaîne Alembic, brouillon d'évaluation,
  fichiers de tests, cache de collecte `backend/.pytest_cache/v/cache/nodeids`,
  exécutions frontend et build Vite réalisées le 2026-12-13.
- Convention : un fait non attesté est écrit **« non vérifié »**, jamais supposé.

## 2. Lots livrés

| Lot | Commits | Preuves principales | Limite explicite |
|---|---|---|---|
| Tranche immédiate (audit intelligence) | `f25b8dd`, `5990dd6`, `93eecc2` | Gardes membership/AI-analysis, restauration d'état voix, permission daily-close ; tests `test_rc1_membership_write_gaps.py`, `test_rc1_stt_empty_transcript_fallback.py` | L'audit source est perdu ; les findings ne sont pas rejoués intégralement. |
| Lot 1 — montants | `04fc262` | Parser canonique dans `backend/app/ai/sale_extraction.py` ; corpus `test_rc1_sale_amount_corpus.py` (112 nœuds collectés) | 112 nœuds paramétrés ≠ 112 scénarios métier distincts. |
| Lot 2 — conversation | `01d5319` | Cap de clarifications, reprise multi-opérations ; `test_rc1_conversation_lot2.py`, `test_rc1_clarification_safety.py` | La sélection exacte des 139 tests « conversation » n'est pas documentée. |
| Lot 4/4b — fournisseur | `026f886`, `48d806e`, `ad712c8` | `transactions.supplier_id` (migration 0043), `supplier_name` manuel idempotent ; gating central dans `apply_operation_to_accounts` (seuls achat de stock / paiement fournisseur lient un fournisseur) et `supplier_id` exposé en lecture ; `test_rc1_finance_lot4b.py`, `test_rc1_manual_supplier_link.py`, `test_rc1_supplier_gating_central.py` (6 tests) | Aucun nom de fournisseur dénormalisé exposé ; SQLite uniquement. |
| Dettes fournisseurs — API | `8758f33` | Routes `/api/suppliers` et `/api/supplier-debts` sur le service audité existant : CRUD fournisseurs, dettes, paiements idempotents (`Idempotency-Key`, rejeu 200 / conflit 409), `is_overdue` par date métier, 404 inter-commerces sans fuite ; `test_rc1_supplier_debt_api.py` (8 tests) | Backend seul : aucune UI dashboard des dettes fournisseurs dans cette tranche. |
| Garde adversariale | `525ebf0` | Clauses d'injection explicites retirées avant extraction (l'opération injectée ne devient pas confirmable) ; dépense du commerçant jamais lue comme `amount_paid` ; message mixte incomplet → clarification générique, pas de brouillon vente perteux ; `test_rc1_write_gate_adversarial.py` (11 tests) | Détection bornée aux marqueurs explicites ; la confirmation reste requise dans tous les cas. |
| Découvrabilité import | `ce01832` | CTA « Importer un fichier » sur le catalogue (mode réel) vers `/documents` ; nav mobile inchangée (grille 5 cellules pleine, `/documents` via le tiroir) | Pas de test navigateur réel. |
| Lot 5 — WhatsApp / catalogue | `4fd4ce0` | Statut WhatsApp canal-aware et greeting honnête ; `test_rc1_whatsapp_status_channels.py` | Aucune preuve d'un Baileys réel bout-en-bout. |
| Stock tracé | `a377b0a`, `91aa718` | Endpoint de mouvement tracé (perte/casse/comptage/réception), UI catalogue ; `test_rc1_stock_traced_movement.py`, `stockMovement.test.js` | Pas de preuve E2E navigateur. |
| Import documentaire | `808fd52`, `f1295c4`, `f04d4c3`, `85e0950` | Service CSV/XLSX, routes preview/import confirmé, page dashboard, entrée de navigation ; `test_rc1_document_import*.py` (14 + 6 nœuds) | Pas d'essai sur fichiers clients réels ; périmètre de formats limité au code. |
| Conditionnements | `a08323e`, `c4dab12`, `eb183d6`, `06cda5e`, `1d9c547`, `52d0364` | Migration 0044, helper de conversion, achats bot, déduction de vente, formulaire produit, affichage catalogue ; tests 4 + 27 + 6 + 6 nœuds | Aucun backfill : les produits existants restent sans conditionnement explicite. |
| Mémoire métier v1 | `125ae49` | Migration 0045, service `business_memory_service.py`, commandes texte dans `message_processor.py` ; `test_rc1_business_memory_v1.py` (14 nœuds) | Pas d'API HTTP ; pas d'injection dans le planificateur (voir §6). |
| Navigation | `aa77024`, `acf02bd` | Intentions dashboard/stock/catalogue ; `test_rc1_navigation_intents.py` (6 tests, rejoués verts dans le groupe vente/conversation) | Motif catalogue volontairement étroit (phrase complète) pour ne pas détourner une consultation. |
| Protocoles d'évaluation | `1499662` | `docs/audits/intelligence/EVAL_PROTOCOLS_DRAFT.md` | Brouillon non signé, aucun run (voir §4). |

## 3. Migrations 0043–0045

| Révision | Contenu | Additif ? | Exécution réelle |
|---|---|---|---|
| `0043_transactions_supplier_id` | Colonne nullable `transactions.supplier_id`, FK `suppliers.id` `ON DELETE SET NULL`, index ; aucun backfill | Oui | Non prouvée |
| `0044_product_packaging` | `products.purchase_unit`, `sale_unit`, `units_per_package`, tous nullables ; aucun backfill | Oui | Non prouvée |
| `0045_business_memory_facts` | Table neuve `business_memory_facts` (FK business CASCADE, user SET NULL), index ; unicité du fait actif appliquée par le service, pas par index partiel | Oui | Non prouvée |

- **Chaîne linéaire, tête unique** : 44 révisions ; `0045_business_memory_facts`
  descend de `0044_product_packaging`, qui descend de
  `0043_transactions_supplier_id`, elle-même chaînée à `0042`. Vérifié par
  lecture AST et par `alembic -c alembic.ini heads` → `0045_business_memory_facts (head)`.
  Le test `test_alembic_single_head_0045_chained_on_0044` (ligne 351) encode
  cette attente.
- **Aucune exécution sur une base réelle n'est attestée** dans cette tranche.
  Les seules exécutions tracées par le dépôt sont des tests sur SQLite
  temporaire : `backend/app/tests/test_migrations_chain.py` documente
  explicitement « toujours sur une base SQLite temporaire isolée ».
- **Conséquence** : la tête distante Render/PostgreSQL reste **non vérifiée** ;
  ne pas conclure que 0043–0045 y sont appliquées.

## 4. Protocoles d'évaluation — statut

`EVAL_PROTOCOLS_DRAFT.md` est un **BROUILLON NON SIGNÉ** : bloc de signatures
vide, version et date `TBD`, hash de corpus et commit à figer à la signature.
Aucun seuil n'est validé ; tous les seuils sont **proposés**.

Faits vérifiés dans le brouillon et le dépôt :

- 50 références texte dans `backend/eval/stt_corpus.json` (40 FR, 5 « ee »,
  5 mina), **0 fichier audio suivi**.
- `backend/eval/stt_eval.py` est un harnais hors ligne : il consomme un JSON
  de résultats produit à l'extérieur et n'appelle aucun fournisseur.
- **Aucune métrique ASR mesurée** ; Rodium et Groq n'ont jamais été comparés
  sur les mêmes fichiers.
- **Mina et éwé ne sont pas opérationnels** (`UNAVAILABLE_LOCALES` dans
  `assistant_language.py`) : la préférence est enregistrable, l'indice STT
  reste limité à `fr`/`en`.
- **Bloquant fournisseur** : la rétention audio chez Rodium/Groq/OpenAI est
  inconnue dans le dépôt ; aucun envoi réel avant résolution écrite.
- Seule formulation autorisée : « Protocoles d'évaluation rédigés et en
  attente de signature ; aucun résultat mesuré ne peut encore être revendiqué. »

## 5. Preuves de tests

| Suite | Résultat | Preuve / réserve | Rejoué ici |
|---|---|---|---|
| Backend RC1 | **377 tests** (rapporté) | Sortie de tranche antérieure non conservée ; le cache local recense **378** nœuds `test_rc1_` | Non |
| Conversation | **139 tests** (rapporté) | Sélection exacte non documentée ; le cache recense 155 nœuds dont le chemin contient « conversation » | Non |
| Post-fix impactés | **71 tests** (rapporté) | Sélection non documentée ; aucun artefact conservé | Non |
| Navigation | **6 tests** (rapporté) | 6 `def test_` dans le fichier et 6 nœuds au cache | Non |
| Fournisseur + dettes (gating central, manuel, lot4b, API dettes, phase2 confirmation/intégration) | **54 passed**, exit 0 | Rejoué par l'orchestrateur après `ad712c8`/`8758f33` (SQLite) | Oui |
| Vente/conversation (corpus montants, phase3 tâche 8, transcript, clarification, navigation, lot2) | **167 passed**, exit 0 | Rejoué après `525ebf0` (SQLite) | Oui |
| Pipeline conversation (phase3 tâche 3, liens sociaux/site, planner, gardes contenues) | **82 passed**, exit 0 | Rejoué après `525ebf0` (SQLite) | Oui |
| Adversarial write-gate | **11 passed**, exit 0 | Rejoué après correctifs `525ebf0` ; deux constats initiaux (injection promue en opération, dépense relise en paiement) corrigés puis reverrouillés | Oui |
| Frontend (contrôle orchestrateur, après `ce01832`) | **335/335**, build OK | `index-C7xm3vdU.js` produit localement | Oui |
| Frontend | **335/335**, 18 suites | Premier run : `# pass 335`, `# fail 0`, ~6,9 s | Oui |
| Frontend (contrôle) | **330/331**, 1 échec de chargement | `ERR_MODULE_NOT_FOUND: Cannot find package 'react'` ; `node_modules` avait disparu du worktree (artefact d'environnement, pas régression code) | Oui |
| Build Vite | Succès en 16,21 s | `index-C7xm3vdU.js` produit dans `/tmp/opencode/rc1-dist` | Oui |

Les runs frontend de rédaction ont eu lieu dans un worktree non stérile
(commit parallèle et modifications non commitées) : ils ne constituent pas
une certification du code à cet instant. Le contrôle orchestrateur
postérieur à `ce01832` (335/335, build `index-C7xm3vdU.js`) est consigné au
tableau ci-dessus.

**Recoupements possibles.** Les suites backend ci-dessus peuvent partager des
tests (mêmes cas exécutés dans plusieurs sélections) ; leurs totaux ne
s'additionnent pas et ne forment pas 377 + 139 + 71 + 6.

**Écart 377/378** : la collecte locale compte un nœud RC1 de plus que le
résultat rapporté. La cause (sélection, paramétrage ou test ajouté) n'est pas
établie ; **377 n'est donc pas confirmé par la collecte locale** dans cette
passe. Les 139 et 71 ne sont pas non plus vérifiables faute de commande et de
sortie conservées.

**Suite complète — ne pas surinterpréter.** Un run a atteint 100 % sans échec
visible, mais **le code de sortie n'a pas été capturé**. Un rerun a expiré
après 40 minutes. **Aucune preuve de « suite complète exit 0 » n'existe** ;
ne pas l'affirmer.

**SQLite ≠ PostgreSQL ≠ environnement réel.** Les suites backend et la chaîne
Alembic tournent sur SQLite temporaire. Aucun test PostgreSQL, Render, réseau
WhatsApp réel ou fournisseur STT réel n'est attesté ici.

## 6. Tranches restantes et blocages

| Chantier | État | Preuve / limite | Prochaine action |
|---|---|---|---|
| Déploiement backend Render | **Non prouvé** | `render.yaml` (staging) : `autoDeployTrigger: "off"` ; aucun état distant accessible | Déployer manuellement, vérifier santé et logs |
| Tête Alembic distante | **Non prouvée** | Aucune connexion à PostgreSQL/Render dans cette tranche | Lire `alembic current` sur l'environnement cible, comparer à `0045` |
| Cloudflare Pages | **Non vérifié** | Le build local observé donne `index-C7xm3vdU.js` ; ni `index-BE6Z-BXF.js` (servi) ni `index-DU8GLeoF.js` (annoncé local) n'est observé lors de ce build. Hypothèse d'un réglage de branche/build, non vérifiée | Vérifier branche/build du projet Pages, comparer le hash réellement servi |
| WhatsApp Baileys réel | **Absent** | `docs/validation/CHANNELS_VALIDATION.md` liste la chaîne réelle comme non validée ; le gateway décrit des checks hors ligne sans socket | Session isolée, allowlist, QR approuvé, envoi/réception réels tracés |
| Corpus et mesures ASR | **Bloqué** | 50 textes, 0 audio ; rétention fournisseur inconnue | Signer §1, constituer le corpus consenti, résoudre la rétention |
| Mémoire v1 — API/planificateur | **Non fait** | Aucune route mémoire ; `business_context_service.py` dit la mémoire « pas active sur cette branche » ; aucun usage dans le planificateur | API HTTP et injection planner post-RC1, sous protocole |
| Gating fournisseur central | **Livré (`ad712c8`)** | `apply_operation_to_accounts` ne lie un fournisseur que pour achat de stock / paiement fournisseur ; `TransactionRead.supplier_id` additif ; 54 tests fournisseur/dettes/phase2 verts | tranche suivante éventuelle : assertion via `confirm_pending` (chemin bot) au-delà de la primitive testée |
| Rapport mensuel/custom | **Non fait** | `Reports.jsx` calcule via `monthStats`/`monthlySnapshot` ; `reportsApi` n'expose que `weeklySummary` ; l'endpoint backend `/api/intelligence/reports/monthly` existe mais n'est pas appelé ; aucun mode custom trouvé dans ce fichier | Brancher l'UI sur le snapshot backend, traiter la période custom |
| Frais MoMo brut/net | **Partiel — non structuré** | `mobile_money_fee_total` agrégé et `MobileMoneyDraft.fee_amount` existent ; aucune ventilation brut/net structurée par transaction/opérateur n'est attestée — non vérifié | Décision produit, champs et migration dédiés |
| Dettes fournisseurs — API | **Livré backend (`8758f33`)** | Routes enregistrées dans `main.py`, sérialisation explicite, idempotence auditée ; 8 tests API verts | UI dashboard dettes fournisseurs non faite ; pas de preuve distante |
| Marge/COGS | **Décision produit requise** | Calcul existant `_gross_margin` sur `cost_price_snapshot` (`business_intelligence_service.py:171`) ; politique COGS (coûts manquants, historique) non tranchée — non vérifié | Arbitrer la politique avant extension |
| Gate 0 | **Refusé (rapporté)** | Aucun artefact retrouvé dans les sources inspectées ; non vérifié | Documenter critères, propriétaire et décision |
| Historique `main` | **Disjoint — bloquant** | `git merge-base acf02bd origin/main` échoue ; `origin/main` = `077f5e7` | Définir la stratégie de réconciliation avant toute fusion |

## 7. Comment vérifier

```bash
cd /tmp/opencode/rc1-recovery

# Ancrage et branches
git log --oneline -3 acf02bd
git branch -r --contains acf02bd        # attendu : origin/dev, origin/preprod
git merge-base acf02bd origin/main || echo "historique disjoint"

# Tête Alembic (lecture des scripts, pas de connexion DB)
cd backend
"/home/nestor/Documents/Bizsense ai/backend/.venv/bin/python" \
  -m alembic -c alembic.ini heads

# Tests backend ciblés (SQLite temporaire)
"/home/nestor/Documents/Bizsense ai/backend/.venv/bin/python" \
  -m pytest app/tests/test_rc1_navigation_intents.py \
             app/tests/test_rc1_business_memory_v1.py \
             app/tests/test_rc1_supplier_gating_central.py \
             app/tests/test_rc1_supplier_debt_api.py \
             app/tests/test_rc1_write_gate_adversarial.py -q

# Frontend (node_modules absent au moment de la rédaction)
cd /tmp/opencode/rc1-recovery
npm ci
npm test
npm run build -- --outDir /tmp/opencode/rc1-dist
```

Pour toute suite complète, **capturer le code de sortie et la durée** :
`time npm test; echo "exit=$?"`. Sans cela, le résultat n'est pas une preuve.

## 8. Discipline des revendications

Tant que les protocoles ne sont pas signés puis exécutés, interdiction de
revendiquer : prise en charge opérationnelle mina/éwé ; score WER/CER ou
classement Rodium/Groq ; exactitude vocale ≥ 95 % ; preuve WhatsApp Baileys
réelle ; déploiement Render/Cloudflare de production ; preuve d'intégrité de
confirmation au-delà des tests code ; suite complète « exit 0 ».

Faits non vérifiés dans ce document : état réel Render/Cloudflare, tête
Alembic distante, exécution réelle WhatsApp/ASR, refus Gate 0, sorties
exactes 377/139/71, décision marge/COGS, UI dettes fournisseurs, couverture
`confirm_pending` du gating fournisseur (primitive testée, pas l'appelant bot).
