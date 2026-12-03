# Validation des budgets IA (BizSense AI)

Date de référence : 2026-12-03  
Branche : `feature/voice-assistant`  
Aucun commit, push, merge ni déploiement n'a été effectué.

## 1. Sécurité de l'environnement

- Branche courante : `feature/voice-assistant`.
- Worktree OAuth `/tmp/opencode/bizsense-oauth` non touché.
- `backend/.env` non modifié.
- Aucun reset, clean, stash ou restauration.
- PostgreSQL local utilisé via socket Unix (`/tmp/scratchpad`) pour les migrations et la concurrence.
- Aucun appel fournisseur payant.

## 2. Idempotence de la régularisation

### Risque initial

`regularize_budget` appelait successivement `release_budget` puis `consume_budget`. Une double invocation (retry, concurrence, timeout) pouvait :

- libérer deux fois la réserve ;
- consommer deux fois le coût ;
- fausser le montant final.

### Solution implémentée

- Nouvelle table `ai_budget_reservations` (migration `0032_ai_budget_reservations.py`).
- Chaque `reserve_budget` crée une réservation unique (`AIBudgetReservation`) rattachée au budget.
- Chaque réservation possède un état : `reserved`, `regularized`, `released`, `expired`.
- Les transitions sont atomiques via `UPDATE ... WHERE status = 'reserved'` (`rowcount` vérifié).
- `regularize_budget`, `release_budget` et `consume_budget` deviennent idempotents pour une même réservation.
- L'identifiant de réservation est propagé par la passerelle IA (`reservation_id`) et exposé via `budget.reservation_id`.

### Tests ajoutés

1. Deux régularisations simultanées d'une même réservation (PostgreSQL) : une seule consommation finale.
2. Deux régularisations successives : la seconde est un no-op.
3. Régularisation après libération : aucune consommation.
4. Régularisation après expiration : aucune consommation, réserve conservée.
5. Erreur pendant la régularisation : rollback puis retry réussi.
6. Vérification du montant final consommé et de l'état `regularized`.

## 3. Validation des prix IA

### Modèles vérifiés (catalogue `registry.py`)

| Modèle | Fournisseur | Type | Fonctionnalités | Statut |
|---|---|---|---|---|
| google/gemini-3.8-flash | Google | LLM | understand_message, extract_sale, analyze_financial_snapshot | available |
| anthropic/claude-haiku-5-5 | Anthropic | LLM | understand_message, analyze_financial_snapshot | available |
| google/gemini-3.5-transcribe | Google | STT | transcribe_audio | available |
| openai/gpt-transcribe | OpenAI | STT | transcribe_audio | available |
| openai/gpt-4o-mini-transcribe | OpenAI | STT | transcribe_audio | available |
| whisper-large-v3 | OpenAI/Groq | STT | transcribe_audio | available |
| google/gemini-3.5-flash-lite | Google | LLM | understand_message, extract_sale | available |
| mistral/voxtral-mini-3b-2507 | Mistral | STT | transcribe_audio | available |
| google/gemini-3.5-transcribe-live | Google | STT | aucune | unavailable (temps réel non offert) |

### État des tarifs

- Table `ai_prices` : **aucune ligne configurée** dans l'environnement local.
- Conséquence : `estimate_cost` renvoie `(None, None)` pour tout modèle.
- Les coûts restent `unavailable` ; ils ne sont jamais traités comme zéro avant l'appel fournisseur.
- Les modèles non vérifiés ou absents de la liste blanche sont refusés avant tout appel réseau.

### Inventaire par catégorie

- Prix configuré : aucun.
- Prix manquant : tous les modèles vérifiés disponibles.
- Fournisseur non configuré : aucun fournisseur n'est activé tant que `AI_GATEWAY_ALLOWED_MODELS` est vide.
- Modèle non utilisé : `google/gemini-3.5-transcribe-live` (statut unavailable).
- Modèle utilisé mais non tarifé : tous les modèles disponibles si activés.

Aucun tarif n'a été inventé.

## 4. Validation des réservations

Vérifications couvertes par les tests et l'audit du code :

- Réservation avant appel fournisseur : oui, dans `_accounting_scope` avant la requête HTTP.
- Réservation multi-périmètres : global, marchand, fonctionnalité.
- Régularisation après succès : oui.
- Libération après erreur : oui (`httpx.HTTPError`, `OSError`).
- Timeout : régularisation prudente avec le montant réservé.
- Erreur de base de données : rollback de la réserve et des quotas.
- Coût inconnu : blocage si un budget actif existe.
- Devises différentes : `AIBudgetCurrencyMismatch`.
- Budget nul : bloque tout coût positif.
- Budget désactivé (`limit_amount=None`) : aucun blocage.
- Concurrence : test PostgreSQL réussi (une seule réservation sur deux).
- Expiration des réservations : statut `expired`, aucune consommation.

Aucun appel fournisseur payant ne peut contourner un budget actif : la réservation a lieu avant la requête HTTP et l'exception `AIBudgetExceeded` est levée avant l'appel.

## 5. Tests exécutés

| Suite | Environnement | Résultat |
|---|---|---|
| `test_ai_budgets.py` | SQLite | 29 passed, 2 skipped |
| `test_ai_budgets.py` | PostgreSQL (`BIZ_TEST_USE_POSTGRES=1`) | 31 passed (incl. concurrence) |
| `test_ai_gateway.py` | SQLite | 44 passed |
| `test_admin_ai_usage.py` | SQLite | 20 passed |
| Concurrence PostgreSQL budgets | PostgreSQL | passed |
| Concurrence PostgreSQL régularisation | PostgreSQL | passed |
| Migration `alembic upgrade head` | PostgreSQL neuf | réussie (0001 → 0032) |
| `npm test` | frontend | 234 passed |
| `npm run build` | frontend | succès |
| `git diff --check` | — | sans erreur |

La suite backend complète n'a pas été exécutée intégralement dans cet environnement ; seules les suites ciblées ci-dessus sont déclarées validées.

## 6. Endpoints existants pour le futur Super Admin (AI Control Center)

### Budgets

- `GET /api/admin/ai-budgets` : liste des budgets de la période courante (global, marchands, fonctionnalités) avec statut.
- `PUT /api/admin/ai-budgets` : création/mise à jour d'un budget mensuel (audité, `ADMIN_SETTINGS_WRITE`).

### Tarifs

- `GET /api/admin/ai-prices` : grille tarifaire versionnée.
- `PUT /api/admin/ai-prices` : publication d'un tarif versionné (audité).

### Modèles et quotas

- `GET /api/admin/ai-models` : politique de modèles effective (liste blanche, statut de vérification).
- `GET /api/admin/ai-quotas` : quotas de la période.
- `PATCH /api/admin/ai-quotas` : modification d'un quota (audité).

### Usage et analytique

- `GET /api/admin/analytics/ai-usage` : synthèse d'usage IA.
- `GET /api/admin/analytics/ai-analysis` : analyse financière IA.

### Permissions

- Lecture : `ADMIN_DASHBOARD_READ`.
- Écriture : `ADMIN_SETTINGS_WRITE` (non délégable, réservé aux super admins).

## 7. Fonctionnalités nécessaires au futur AI Control Center

| Fonctionnalité | Endpoints existants | Endpoints à créer |
|---|---|---|
| Vue globale des budgets | `GET /api/admin/ai-budgets` | Agrégation multi-périodes |
| Budgets par fournisseur | aucun | `GET /api/admin/ai-budgets?scope=provider` ou dérivé des modèles |
| Budgets par modèle | aucun | Budget au niveau modèle (scope étendu) |
| Budgets par commerçant | `PUT /api/admin/ai-budgets` (scope merchant) | Liste filtrée par marchand |
| Budgets par fonctionnalité | `PUT /api/admin/ai-budgets` (scope feature) | Liste filtrée par fonctionnalité |
| Réservations en cours | aucun | `GET /api/admin/ai-budget-reservations?status=reserved` |
| Consommation réelle et estimée | `GET /api/admin/analytics/ai-usage` | Détail par réservation |
| Alertes | aucun | `GET /api/admin/ai-budget-alerts` |
| Dépassements | statut dans `budget_status` | Historique des dépassements |
| Coûts inconnus | aucun | Rapport des appels avec coût `unavailable` |
| Modèles non tarifés | aucun | `GET /api/admin/ai-prices/gaps` |
| Historique des modifications | audit interne (`record_audit`) | `GET /api/admin/audit?resource_type=ai_budget` |
| Gestion des seuils | `PUT /api/admin/ai-budgets` | Interface de seuils dédiée |

## 8. Risques résiduels

- Aucun tarif configuré : les coûts restent indisponibles tant que le Super Admin ne publie pas de grille.
- La régularisation idempotente dépend de la conservation de l'identifiant de réservation ; un processus qui redémarre perd la référence en mémoire mais la ligne de réservation persiste et peut être retrouvée par requête si l'identifiant est stocké (à compléter pour une reprise complète après crash).
- La suite backend complète n'a pas été exécutée intégralement.
- Les budgets sont mensuels et calés sur le fuseau configuré ; un changement de fuseau en cours de mois n'est pas pris en charge rétroactivement.

## 9. État de préparation à l'intégration

- Backend : prêt pour l'intégration dans le Super Admin, sous réserve de la publication des tarifs.
- Frontend : section budgets déjà présente dans `src/admin/pages/AdminAI.jsx` et `src/admin/api/adminApi.js`.
- Migrations : chaîne linéaire jusqu'à `0032`, validée sur PostgreSQL neuf.
- Production : non déclarée prête tant que la suite backend complète n'est pas validée et qu'aucun tarif n'est publié.
