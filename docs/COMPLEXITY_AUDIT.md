# Audit de complexité — BizSense AI

**Date :** 2026-11-23  
**Périmètre inspecté :** `/home/nestor/Documents/Bizsense ai` (frontend racine `src/`, backend `backend/app/`, migrations `backend/alembic/versions/`, docs, tests, configuration).  
**Mode :** audit en lecture seule. Aucun code source, test, migration, configuration, base de données ou dépendance n'a été modifié.  
**Méthode :** inspection de l'arborescence, comptage `wc -l`, `grep` sur routes/imports/symboles, lecture ciblée des fichiers structurants, comparaison avec les docs existantes. Les tests n'ont pas été ré-exécutés pendant cet audit ; les constats de couverture s'appuient sur le code de test présent et des exécutions antérieures documentées dans le dépôt.

---

## 1. Résumé exécutif

BizSense AI n'est pas un projet "mal codé". Son noyau financier backend est plutôt solide : règles financières déterministes, confirmation atomique, idempotence, isolation par commerce, audit log, verrouillage PostgreSQL et clôtures immuables. La complexité la plus coûteuse ne vient pas du métier financier de base, mais de **couches accumulées autour du MVP**.

Les trois principales sources de complexité évitable sont :

1. **Le double mode démo/live dans le frontend.** Le store, les pages et les composants portent des branches `isLive`/démo, des données de démonstration et une logique de période archivée partiellement morte. `src/lib/store.jsx` fait 916 lignes et `isCurrentWeek` est codé en dur à `true` (`src/lib/store.jsx:761`), alors que plusieurs branches `!isCurrentWeek` existent dans les pages.
2. **Une pile d'analyse IA backend non consommée par le frontend.** Les endpoints `/api/ai/*` existent, mais `src/lib/api.js` et les pages ne les appellent pas. La page `Insights.jsx` affiche même qu'aucun endpoint d'analyse n'est exposé. Cette capacité représente ~3 815 lignes de code applicatif + tests dédiés (services, schémas, provider, route, tests) pour un bénéfice MVP non visible.
3. **Duplication et frontières floues dans le backend.** `_resolve_business_id` est dupliqué dans 8 routers, des utilitaires financiers/temps sont recopiés, des services importent des fonctions privées d'autres services, et deux pipelines de confirmation coexistent (transaction générique vs brouillon de vente conversationnel).

La question centrale reçoit une réponse nuancée : **il ne faut pas reconstruire BizSense AI**. Il faut **geler l'extension**, **simplifier le frontend**, **réduire la duplication backend à faible risque**, et **reporter explicitement les capacités non-MVP** avant d'ajouter de nouvelles couches.

**Verdict global : sur-ingénierie notable pour le stade MVP, avec un noyau financier à préserver.**

---

## 2. Mesure réelle du projet

### 2.1 Inventaire quantitatif

| Indicateur | Valeur mesurée | Preuve / méthode |
|---|---:|---|
| Fichiers Python backend (`backend/app`, hors `__pycache__`/venv) | 103 | `find backend/app -name '*.py' ... | wc -l` |
| Lignes Python backend (`backend/app`) | 17 197 | `wc -l` sur les 103 fichiers |
| Lignes Python backend hors tests | 10 893 | `wc -l` sur `backend/app` hors `tests/` |
| Lignes tests backend | 6 304 | `wc -l backend/app/tests/*.py` |
| Fichiers frontend source (`src`, js/jsx/css) | 38 | `find src -name '*.js' -o -name '*.jsx' -o -name '*.css'` |
| Lignes frontend source (`src`) | 12 634 | `wc -l` sur `src` |
| Fichiers tests frontend | 3 | `src/lib/__tests__/*.test.js` |
| Lignes tests frontend | 604 | `wc -l` sur les tests frontend |
| Total Python hors `node_modules`/venv/dist/pycache | 18 036 | `find . -name '*.py' ... | wc -l` |
| Routers API | 16 | fichiers dans `backend/app/api/routes/` |
| Endpoints HTTP déclarés (`@router.*`) | 48 | `grep -rn "@router\." backend/app/api/routes | wc -l` |
| Modèles SQLAlchemy (`__tablename__`) | 19 | `grep -rn "__tablename__" backend/app/models` |
| Migrations Alembic | 8 | `backend/alembic/versions/0001..0008` |
| Services backend (`backend/app/services`) | 18 | fichiers `.py` hors `__init__`/pycache |
| Schémas Pydantic (`backend/app/schemas`) | 10 | fichiers `.py` |
| Pages frontend | 10 | `src/pages/*.jsx` |
| Composants frontend | 9 | `src/components/**/*.jsx` |
| Fichiers CSS | 5 | `src/styles/*.css`, 3 984 lignes |
| Dépendances Python déclarées | 15 | `backend/requirements.txt` entrées non vides |
| Dépendances runtime frontend | 2 | `package.json`: `react`, `react-dom` |
| Dépendances dev frontend | 2 | `vite`, `@vitejs/plugin-react` |

> **Lecture des chiffres :** le chiffre "~25 000 lignes" communiqué est plausible si on inclut code, tests, styles, config et documentation. Le code source applicatif mesuré est plus proche de **~23 527 lignes** pour `backend/app` + `src` (17 197 + 12 634), hors docs/config générée volumineuse. Les métriques ci-dessous distinguent code métier, UI, tests et infrastructure.

### 2.2 Répartition par nature

| Nature | Estimation mesurée | Commentaire |
|---|---:|---|
| Backend applicatif hors tests | 10 893 | API, services, modèles, schémas, core, db |
| Tests backend | 6 304 | forte densité sur finance/sécurité/IA |
| Frontend JS/JSX | 8 650 | pages, composants, store, lib, data |
| Frontend CSS | 3 984 | surtout `pages.css` (2 318) |
| Config / infra / docs | non compté comme "code métier" | README, docs, Docker, Alembic env, package/requirements |

### 2.3 Fichiers les plus volumineux (signal, pas verdict)

| Fichier | Lignes | Zone | Signal |
|---|---:|---|---|
| `src/styles/pages.css` | 2 318 | UI | concentration de styles ; risque de dette CSS |
| `backend/app/services/sale_conversation_service.py` | 1 091 | Backend | orchestration conversationnelle dense |
| `src/lib/store.jsx` | 916 | Frontend | état global monolithique, double mode |
| `backend/app/services/financial_analysis_service.py` | 726 | Backend | IA non consommée côté UI |
| `backend/app/services/financial_snapshot_service.py` | 670 | Backend | snapshot IA spécialisé |
| `backend/app/services/message_processor.py` | 667 | Backend | pipeline assistant |
| `backend/app/services/confirmation_service.py` | 604 | Backend | cœur transactionnel sensible |
| `src/pages/Reconciliation.jsx` | 587 | Frontend | écran riche, beaucoup d'état local |
| `backend/app/ai/sale_extraction.py` | 585 | Backend | extraction IA/heuristique |
| `src/pages/Overview.jsx` | 506 | Frontend | agrégations et branches live/démo |

### 2.4 Complexité structurelle visible

| Zone | Observation | Preuve |
|---|---|---|
| Fonctions backend les plus longues | `financial_analysis_service.analyze_reconciliation_gap` ~95 lignes, `message_processor.process_inbound_message` ~90, `confirmation_service.confirm_pending` ~90, `sale_conversation_service.confirm_sale_draft` ~88 | comptage heuristique par indentation AST (`ast`) |
| Frontend gros composants/pages | 7 pages/composants > 400 lignes | `wc -l src/pages src/components` |
| Duplication backend | `_resolve_business_id` défini dans 8 routers ; `utcnow` dans 17 fichiers ; `require_business_access` appelé 41 fois | `grep` |
| Branches de mode frontend | `isLive` apparaît 46 fois dans `src` (14 fichiers) | `grep -rn "isLive" src` |
| Endpoints IA sans client frontend | 3 endpoints `/api/ai/*`, 0 référence dans `src/lib/api.js` ou `src/pages` | `grep` |

---

## 3. Analyse backend

### Constat B-01 — Pile d'analyse IA orpheline par rapport au MVP visible

- **Description :** Le backend expose une capacité complète d'analyse IA (snapshot, provider, validation, persistance, endpoints), mais le frontend ne la consomme pas.
- **Fichier/module concerné :** `backend/app/api/routes/ai_analyses.py`, `backend/app/services/financial_analysis_service.py`, `backend/app/services/financial_snapshot_service.py`, `backend/app/services/financial_analysis_provider.py`, `backend/app/services/financial_analysis_provider_factory.py`, `backend/app/services/providers/rodium_financial_provider.py`, `backend/app/schemas/financial_analysis.py`, `src/lib/api.js`, `src/pages/Insights.jsx`.
- **Preuve concrète :** 3 endpoints `@router.*` dans `ai_analyses.py`; `grep` ne trouve aucune référence `aiAnalyses`, `/api/ai`, `explain-reconciliation` dans `src/lib/api.js` ou `src/pages`; `Insights.jsx` affiche "Aucun endpoint d'analyse ou de recommandation n'est exposé par le backend dans cette version." Le fournisseur par défaut est `financial_analysis_provider = "none"` (`backend/app/core/config.py:27`).
- **Niveau de sévérité :** Élevé.
- **Impact :** complexité de maintenance, surface d'API et de tests à maintenir, risque de dérive documentaire, coût cognitif pour les nouveaux développeurs.
- **Recommandation :** classer la pile IA comme **POST-MVP / feature-gated**. Ne pas supprimer brutalement ; geler l'extension, documenter son statut, et ne la câbler au frontend qu'après décision produit. Si conservée, simplifier la fabrique et rendre l'orchestration async native.

### Constat B-02 — Duplication de la résolution tenant dans les routers

- **Description :** La résolution du `business_id` effectif est recopiée route par route au lieu d'être centralisée dans une dépendance.
- **Fichier/module concerné :** `backend/app/api/routes/sales.py`, `categories.py`, `products.py`, `receivables.py`, `reconciliations.py`, `customers.py`, `financial_accounts.py`, `ai_analyses.py` (8 fichiers).
- **Preuve concrète :** `grep -rln "_resolve_business_id" backend/app/api/routes` retourne 8 fichiers de routes. `require_business_access` est appelé 41 fois dans `backend/app`.
- **Niveau de sévérité :** Élevé.
- **Impact :** risque de divergence de sécurité lors d'un nouvel endpoint, duplication de tests, coût de changement élevé.
- **Recommandation :** extraire une dépendance FastAPI commune (ex. `resolve_business_scope`) qui encapsule "utilisateur vérifié + business IDs autorisés + business_id demandé + agrégation multi-commerce". Migration incrémentale, route par route, avec tests d'autorisation.

### Constat B-03 — Imports de fonctions privées entre services

- **Description :** Des services dépendent de détails internes d'autres services, ce qui crée un couplage caché.
- **Fichier/module concerné :** `backend/app/services/sale_service.py:18`, `backend/app/services/sale_conversation_service.py:49-51`, `backend/app/services/confirmation_service.py`.
- **Preuve concrète :** `sale_service.py` importe `_apply_operation_to_accounts` depuis `confirmation_service`; `sale_conversation_service.py` importe `_compute_line_total` et `_recompute_totals` depuis `sale_service`.
- **Niveau de sévérité :** Moyen.
- **Impact :** refactors risqués, contrat interne implicite, difficulté à tester/raisonner sur les limites de module.
- **Recommandation :** déplacer ces primitives dans des modules domaine publics (`account_mutations.py`, `sale_math.py`) ou les rendre explicitement publiques avec tests.

### Constat B-04 — Deux pipelines de confirmation coexistent

- **Description :** Le système a un pipeline générique de confirmations de transactions et un pipeline conversationnel de brouillons de vente.
- **Fichier/module concerné :** `backend/app/services/confirmation_service.py`, `backend/app/services/sale_conversation_service.py`, `backend/app/services/message_processor.py`.
- **Preuve concrète :** `confirmation_service.py` (604 lignes) gère pending confirmations génériques ; `sale_conversation_service.py` (1 091 lignes) gère drafts/clarification/correction/confirmation ; `message_processor.py` (667 lignes) orchestre les deux.
- **Niveau de sévérité :** Moyen.
- **Impact :** charge cognitive élevée, risque de divergence fonctionnelle, difficulté à garantir des invariants identiques sur tous les chemins.
- **Recommandation :** ne pas fusionner à l'aveugle. D'abord documenter la frontière contractuelle, puis ajouter des tests d'intégration croisés. Une consolidation n'est justifiée que si elle réduit les chemins sans toucher aux invariants financiers.

### Constat B-05 — Utilitaires et constantes dupliqués

- **Description :** Des fonctions utilitaires et constantes métier sont recopiées dans plusieurs modules.
- **Fichier/module concerné :** usages multiples dans `backend/app/services/` et `backend/app/`.
- **Preuve concrète :** `utcnow` défini dans 17 fichiers ; `_normalize_name` répété dans `products.py`, `confirmation_service.py`, `schemas/catalog.py` (grep) ; `_parse_amount` répété dans extraction/confirmation/AI ; ensembles de types inflow/outflow dupliqués entre `financial_integrity.py` et `financial_snapshot_service.py` (constaté dans l'audit précédent et cohérent avec la structure actuelle).
- **Niveau de sévérité :** Moyen.
- **Impact :** risque de divergence silencieuse, surtout pour les règles financières et les conversions de temps.
- **Recommandation :** centraliser les constantes financières dans `financial_rules.py`/enums, les helpers de temps dans `core/time.py`, et les helpers de parsing/normalisation dans des modules utilitaires dédiés.

### Constat B-06 — Modèle `WebhookEvent` mort / non migré

- **Description :** `WebhookEvent` existe dans les modèles mais ne fait pas partie du schéma Alembic.
- **Fichier/module concerné :** `backend/app/models/conversation.py` (déclaration), `backend/app/models/__init__.py` (export), `backend/alembic/versions/*`.
- **Preuve concrète :** `grep -rn "WebhookEvent|webhook_events" backend/alembic/versions` retourne 0. Le webhook Cloud est un stub (`backend/app/api/routes/whatsapp_webhook.py` expose un comportement non implémenté).
- **Niveau de sévérité :** Faible à Moyen.
- **Impact :** dérive modèle/schéma, confusion sur la capacité webhook réelle, dette de migration.
- **Recommandation :** décision explicite : soit supprimer le modèle mort avec stratégie de migration propre, soit le marquer clairement "réservé post-MVP" et aligner le schéma si nécessaire. Ne pas le laisser dans un état ambigu.

### Constat B-07 — `asyncio.run` dans le chemin de service IA

- **Description :** Le service IA utilise `asyncio.run` pour exécuter un provider potentiellement async.
- **Fichier/module concerné :** `backend/app/services/financial_analysis_service.py:609`.
- **Preuve concrète :** `grep -n "asyncio.run" backend/app/services/financial_analysis_service.py` renvoie `609:                result = asyncio.run(result)`.
- **Niveau de sévérité :** Moyen (élevé si la capacité IA devient active en production).
- **Impact :** risque d'incompatibilité avec boucle d'événement active, complexité runtime inutile.
- **Recommandation :** si l'IA est conservée, rendre le chemin entièrement async (`async def` endpoint + `await`). Si elle reste post-MVP, geler ce chemin et éviter d'étendre son usage.

---

## 4. Analyse frontend

### Constat F-01 — Store monolithique avec double mode démo/live

- **Description :** Le store global concentre auth, bootstrap live, données démo, sélection de période, dérivations métier et actions.
- **Fichier/module concerné :** `src/lib/store.jsx`, `src/data/demo.js`, toutes les pages consommant `useStore`.
- **Preuve concrète :** `store.jsx` fait 916 lignes ; `isLive` apparaît 46 fois dans `src`; 17+ consommateurs de `useStore` (audit précédent, cohérent avec la structure). La démo est importée depuis `src/data/demo.js` (272 lignes).
- **Niveau de sévérité :** Élevé.
- **Impact :** re-rendus larges, couplage fort, complexité d'onboarding, risque de régression transverse.
- **Recommandation :** séparer au minimum les contextes `auth/session`, `liveData`, `demoData`, `uiState`; mémoïser la valeur de contexte. Idéalement, isoler la démo derrière une route ou un flag de build.

### Constat F-02 — Logique de période/archivage partiellement morte

- **Description :** L'UI expose une sélection de période, mais l'état expose `isCurrentWeek: true` en dur, rendant des branches d'archive inaccessibles ou incohérentes.
- **Fichier/module concerné :** `src/lib/store.jsx:761`, `src/components/AppShell.jsx`, `src/pages/Overview.jsx`, `Transactions.jsx`, `Credits.jsx`, `Insights.jsx`, `Reconciliation.jsx`, `Reports.jsx`.
- **Preuve concrète :** `store.jsx:761` contient `isCurrentWeek: true,`; plusieurs pages testent `!isCurrentWeek` ou ont des branches d'archive. La sélection de période dispatch des actions mais la valeur exposée ne reflète pas cet état.
- **Niveau de sévérité :** Élevé.
- **Impact :** fonctionnalité trompeuse, branches mortes, bugs UX latents, coût de maintenance.
- **Recommandation :** arbitrage produit. **Option MVP recommandée :** supprimer la sélection de semaine démo/archives et les branches associées. **Option alternative :** implémenter réellement `isCurrentWeek` et couvrir par tests.

### Constat F-03 — Composants frontend probablement morts

- **Description :** Certains composants existent mais ne sont pas référencés par d'autres fichiers source JS/JSX.
- **Fichier/module concerné :** `src/components/FormScreen.jsx` (22), `src/components/forms/TransactionForm.jsx` (217), `src/components/PeriodSelect.jsx` (59).
- **Preuve concrète :** `grep -rln "FormScreen|TransactionForm|PeriodSelect" src --include='*.js' --include='*.jsx'` ne retourne aucune référence hors leurs propres fichiers.
- **Niveau de sévérité :** Faible.
- **Impact :** bruit, maintenance inutile, confusion pour les nouveaux développeurs.
- **Recommandation :** vérifier absence d'import dynamique/chaîne puis supprimer. Si doute, déplacer dans un dossier `legacy/` temporaire avant suppression définitive.

### Constat F-04 — Perte de sémantique métier dans les adaptateurs

- **Description :** L'adaptateur frontend mappe plusieurs types backend distincts vers des types UI génériques.
- **Fichier/module concerné :** `src/lib/adapters.js:11-17`.
- **Preuve concrète :** `stock_purchase`, `supplier_payment`, `personal_withdrawal` sont mappés vers `expense`; `cash_balance_declaration` et `mobile_money_balance_declaration` vers `adjustment`. Les labels UI ne distinguent pas finement ces cas.
- **Niveau de sévérité :** Moyen (Élevé si on s'appuie sur ces agrégats pour pilotage financier).
- **Impact :** perte d'information métier, analytics biaisées, UX moins explicite.
- **Recommandation :** conserver `backendType` comme source primaire ; utiliser `uiType` seulement pour regroupements visuels secondaires. Ajouter des labels explicites par type backend.

### Constat F-05 — Pages volumineuses et état local dense

- **Description :** Plusieurs pages dépassent 400-500 lignes avec état local, fetch, dérivations et rendu.
- **Fichier/module concerné :** `src/pages/Reconciliation.jsx` (587), `Overview.jsx` (506), `Credits.jsx` (478), `WhatsApp.jsx` (466), `Settings.jsx` (448), `Catalogue.jsx` (445).
- **Preuve concrète :** comptage `wc -l`.
- **Niveau de sévérité :** Moyen.
- **Impact :** lisibilité réduite, risque de régression lors des modifications, tests UI difficiles.
- **Recommandation :** ne pas fragmenter artificiellement. Extraire uniquement les blocs à responsabilité claire (panneaux, formulaires, hooks de chargement) lorsque le fichier change. Prioriser `Reconciliation`, `Overview`, `WhatsApp`.

### Constat F-06 — Documentation/UI stale sur les capacités réelles

- **Description :** Certaines docs et textes UI décrivent des capacités comme absentes alors qu'elles existent partiellement côté backend.
- **Fichier/module concerné :** `README.md`, `docs/MVP_AUDIT.md`, `src/pages/Insights.jsx`.
- **Preuve concrète :** `Insights.jsx` affirme qu'aucun endpoint d'analyse n'est exposé, alors que `/api/ai/*` existe. `README.md`/`MVP_AUDIT.md` ont historiquement présenté des capacités comme absentes ; ils doivent être alignés avec le code réel et le statut MVP.
- **Niveau de sévérité :** Moyen.
- **Impact :** mauvaises décisions produit, onboarding trompeur, audits futurs faussés.
- **Recommandation :** maintenir une source de vérité unique : `docs/MVP_CODE_MAP.md` + README court aligné. Marquer clairement "backend présent / frontend absent / post-MVP".

---

## 5. Analyse de l'architecture

### Constat A-01 — Architecture backend globalement proportionnée, surface produit disproportionnée

- **Description :** Le backend suit une architecture modulaire compréhensible (routes -> services -> modèles/schémas), mais la surface fonctionnelle exposée dépasse ce que le MVP UI supporte.
- **Fichier/module concerné :** `backend/app/main.py`, `backend/app/api/routes/*`, `backend/app/services/*`.
- **Preuve concrète :** 16 routers, 48 endpoints, 19 modèles, 8 migrations, 18 services. Des capacités avancées (IA, audit, rapprochement, RBAC) existent sans équivalent produit complet.
- **Niveau de sévérité :** Moyen.
- **Impact :** maintenance plus large que la valeur MVP livrée.
- **Recommandation :** distinguer "noyau MVP" et "extensions". Geler les extensions sans consommateur.

### Constat A-02 — Frontières de module correctes mais affaiblies par les helpers privés partagés

- **Description :** Les services sont bien séparés par nom, mais certains partagent des internals.
- **Fichier/module concerné :** `sale_service.py`, `sale_conversation_service.py`, `confirmation_service.py`.
- **Preuve concrète :** imports de `_apply_operation_to_accounts`, `_compute_line_total`, `_recompute_totals`.
- **Niveau de sévérité :** Moyen.
- **Impact :** refactor fragile, encapsulation faible.
- **Recommandation :** introduire des modules domaine explicites pour les primitives partagées.

### Constat A-03 — RBAC présent mais inégalement appliqué

- **Description :** La matrice RBAC existe, mais tous les endpoints ne l'utilisent pas de manière homogène.
- **Fichier/module concerné :** `backend/app/core/rbac.py`, `backend/app/api/routes/*`.
- **Preuve concrète :** `require_permission` est utilisé dans 6 routers (`ai_analyses`, `audit`, `customers`, `financial_accounts`, `receivables`, `reconciliations`), tandis que d'autres routes reposent surtout sur auth + scope business.
- **Niveau de sévérité :** Moyen.
- **Impact :** complexité de sécurité partielle ; difficile de savoir quel modèle d'autorisation est canonique.
- **Recommandation :** choisir un modèle simple et documenté : soit RBAC complet partout, soit RBAC limité aux rôles réellement supportés avec règle claire "merchant-owner authentifié + tenant scope". Ne pas garder un entre-deux implicite.

### Constat A-04 — Multi-tenant solide mais implémenté manuellement

- **Description :** L'isolation tenant est un point fort, mais son implémentation est répétée.
- **Fichier/module concerné :** `backend/app/services/authorization_service.py`, routers.
- **Preuve concrète :** `require_business_access` central existe, mais la résolution de business_id et les patterns de liste sont recopiés dans 8 routers.
- **Niveau de sévérité :** Moyen (sécurité si dérive).
- **Impact :** bon niveau de sécurité actuel, mais maintenance risquée.
- **Recommandation :** centraliser le wiring FastAPI sans affaiblir les contrôles.

---

## 6. Analyse des dépendances

### 6.1 Backend

| Dépendance | Rôle | Usage observé | Statut |
|---|---|---|---|
| fastapi | API HTTP | routes, dépendances | Nécessaire |
| uvicorn | serveur ASGI | exécution app | Nécessaire |
| sqlalchemy | ORM/DB | modèles, requêtes | Nécessaire |
| alembic | migrations | schéma DB | Nécessaire |
| pydantic / pydantic-settings | validation/config | schémas, settings | Nécessaire |
| psycopg | driver PostgreSQL | prod DB | Nécessaire |
| python-dotenv | env | config locale | Utile |
| httpx | client HTTP | provider Rodium/transcription | Utile mais lié à capacités étendues |
| PyJWT | JWT | auth | Nécessaire |
| bcrypt | hash mot de passe | auth | Nécessaire |
| python-multipart | formulaires/upload | API | Utile |
| pytest / pytest-cov | tests | suite backend | Nécessaire dev |
| openai | SDK OpenAI | extraction/transcription optionnelle | Étendu / à confirmer |

**Constat D-01 — Dépendances globalement saines, peu de bloat.**  
- **Sévérité :** Faible.  
- **Preuve :** 15 dépendances déclarées dans `backend/requirements.txt`.  
- **Impact :** faible surface de supply-chain.  
- **Recommandation :** ne pas ajouter de dépendances. Évaluer `openai` et `httpx` seulement si les capacités IA/transcription sont confirmées comme MVP.

### 6.2 Frontend

| Dépendance | Type | Statut |
|---|---|---|
| react | runtime | Nécessaire |
| react-dom | runtime | Nécessaire |
| vite | dev | Nécessaire |
| @vitejs/plugin-react | dev | Nécessaire |

**Constat D-02 — Frontend volontairement léger.**  
- **Sévérité :** Positif / Faible.  
- **Preuve :** `package.json`.  
- **Impact :** faible complexité de build et dépendances.  
- **Recommandation :** conserver cette simplicité ; ne pas introduire de state manager/router lourd sans besoin avéré.

---

## 7. Analyse des tests

### 7.1 Mesure

| Suite | Fichiers | Lignes | Fonctions test approx. |
|---|---:|---:|---:|
| Backend | 20 + conftest | 6 304 | 241 |
| Frontend | 3 | 604 | 14 |

### 7.2 Points forts

- Bonne couverture des invariants sensibles : règles financières, intégrité des soldes, idempotence, auth, RBAC, clôtures, créances, comptes, conversation.
- Les tests backend sont un actif majeur et ne doivent pas être sacrifiés dans une simplification.

### 7.3 Constats

**Constat T-01 — Déséquilibre backend/frontend.**  
- **Fichier/module :** `backend/app/tests/*`, `src/lib/__tests__/*`.  
- **Preuve :** 241 tests backend vs 3 fichiers frontend. Pas de tests de composants/pages.  
- **Sévérité :** Moyen.  
- **Impact :** régressions UI/store non détectées.  
- **Recommandation :** ajouter quelques tests ciblés sur store/adapters/pages critiques avant refactor frontend. Ne pas viser une couverture UI exhaustive.

**Constat T-02 — Coût de test élevé pour capacité IA non exposée.**  
- **Fichier/module :** `backend/app/tests/test_phase5_p0_ai_analysis.py`, `test_phase5_p0_financial_analysis_provider.py`, `test_phase5_p0_financial_snapshot.py`.  
- **Preuve :** ~1 714 lignes cumulées pour la pile IA.  
- **Sévérité :** Faible à Moyen.  
- **Impact :** coût CI/maintenance si la fonctionnalité reste hors MVP.  
- **Recommandation :** ne pas supprimer ces tests tant que le code existe. Si l'IA est gelée, les marquer comme suite "extended/post-mvp" dans la CI.

**Constat T-03 — Peu de tests d'autorisation route-par-route.**  
- **Fichier/module :** routes backend.  
- **Preuve :** `_resolve_business_id` dupliqué dans 8 routers ; pas de matrice visible systématique de tests de tenant-scope par endpoint.  
- **Sévérité :** Moyen.  
- **Impact :** risque de régression lors de la centralisation du scope.  
- **Recommandation :** avant S-06, ajouter tests d'accès inter-tenant pour chaque router touché.

---

## 8. Fonctionnalités hors MVP

| Fonctionnalité / module | Statut | Justification | Preuve | Recommandation |
|---|---|---|---|---|
| Auth, isolation tenant, audit de base | SECURITY/RELIABILITY | indispensables à la confiance | `auth.py`, `authorization_service.py`, `audit_service.py` | Conserver |
| Catalogue, ventes, transactions, confirmations | CORE MVP | cœur du produit | routes/services/pages correspondants | Conserver |
| Comptes financiers, déclarations, rapprochement | SUPPORTING / MVP étendu | utiles au pilotage caisse/mobile money | `financial_accounts`, `reconciliations`, pages dédiées | Conserver, simplifier UX |
| Créances et remboursements | CORE MVP (selon périmètre donné) | explicitement inclus dans le périmètre | `receivables`, `Credits.jsx` | Conserver |
| Assistant WhatsApp simulé | SUPPORTING | canal MVP déclaré | `simulate/whatsapp`, `WhatsApp.jsx`, `message_processor.py` | Conserver |
| Webhook WhatsApp Cloud | POST-MVP | stub non implémenté | `whatsapp_webhook.py` renvoie non implémenté | Geler/masquer |
| Analyse IA externe (Rodium) | POST-MVP | aucun consommateur frontend, provider `none` | `ai_analyses.py`, `financial_analysis_service.py`, pas de ref dans `src` | Geler, feature-flag ou retirer après décision |
| Snapshot financier IA + minimisation | POST-MVP | support IA uniquement | `financial_snapshot_service.py`, `minimization.py` | Conserver seulement si IA conservée |
| Transcription OpenAI réelle | UNCERTAIN | capacité technique, valeur MVP à confirmer | `transcription_service.py`, config | Garder derrière config, ne pas étendre |
| Mode démo produit complet | UNCERTAIN | utile onboarding, coûteux en maintenance | `store.jsx`, `demo.js`, branches `isLive` | Décision produit |
| Sélection de période démo / archive | POST-MVP ou UNUSED | `isCurrentWeek` hardcodé, branches mortes | `store.jsx:761`, branches `!isCurrentWeek` | Supprimer ou implémenter réellement |
| `WebhookEvent` model | UNUSED/REDUNDANT | non migré, non utilisé | absence dans migrations | Retirer ou formaliser |

---

## 9. Complexité nécessaire versus complexité évitable

### Complexité nécessaire (à préserver)

| Zone | Pourquoi nécessaire | Preuve |
|---|---|---|
| Règles financières déterministes | éviter calculs incohérents de caisse/mobile money/crédit | `financial_rules.py`, tests `test_financial_rules.py` |
| Confirmation atomique + idempotence | éviter doubles écritures et états partiels | `confirmation_service.py`, `Idempotency-Key`, migrations/idempotence |
| Isolation multi-tenant | éviter fuite de données entre commerces | `authorization_service.py`, `require_business_access` |
| Audit log | traçabilité des opérations sensibles | `audit_service.py`, `models/audit.py`, routes audit |
| Verrouillage PostgreSQL / clôtures immuables | intégrité en concurrence et historique fiable | `DailyAccountClose`, services reconciliation/accounts |
| Tests financiers | filet de sécurité contre régressions coûteuses | 6 304 lignes de tests backend |

### Complexité évitable (à réduire)

| Zone | Pourquoi évitable | Gain attendu |
|---|---|---|
| Double mode démo/live dans les mêmes pages | multiplie branches et états | lisibilité, moins de régressions UI |
| Période démo/archivage non fonctionnelle | UI trompeuse et code mort | simplification store/pages |
| Pile IA sans consommateur | maintenance sans valeur MVP visible | réduction surface mentale et CI |
| Duplication `_resolve_business_id` | même règle recopiée 8 fois | sécurité et maintenance |
| Helpers privés partagés entre services | couplage caché | refactors plus sûrs |
| Utilitaires dupliqués | risque de divergence | cohérence |
| Composants frontend morts | bruit | clarté |
| Docs/UI stales | décisions faussées | alignement produit |

---

## 10. Score détaillé

| Axe | Score /10 | Justification fondée sur preuves |
|---|---:|---|
| Simplicité backend | 6/10 | Noyau métier clair, mais plusieurs services >600 lignes, duplication tenant, helpers privés partagés, pile IA orpheline. |
| Simplicité frontend | 4.5/10 | Store 916 lignes, 46 occurrences `isLive`, pages 400-587 lignes, branches d'archive mortes, composants morts. |
| Simplicité architecture | 6/10 | Architecture modulaire compréhensible, mais surface fonctionnelle plus large que le MVP réellement exposé. |
| Maintenabilité | 5.5/10 | Tests backend solides, mais forte charge cognitive sur store, conversation, IA et duplication route-level. |
| Lisibilité | 5.5/10 | Nommage globalement bon ; fichiers volumineux et branches de mode nuisent à la lecture. |
| Cohérence des modules | 5/10 | Bons domaines séparés, mais incohérences docs/UI/capacités réelles et frontières internes poreuses. |
| Proportionnalité au MVP | 4/10 | Beaucoup de capacités "enterprise-lite" ou post-MVP (IA, webhook stub, RBAC partiel, démo complexe) pour un MVP commerçant. |
| Facilité de prise en main par un développeur | 5/10 | Un dev comprend le backend métier avec effort raisonnable, mais le frontend et le statut réel des fonctionnalités sont déroutants. |

**Moyenne simple : 5.2 / 10.**

---

## 11. Verdict final

**Verdict : sur-ingénierie notable pour le MVP, avec un noyau financier sain à préserver.**

BizSense AI ne souffre pas d'un problème de "trop de code" en soi ; il souffre d'un **écart entre la complexité livrée et la complexité effectivement nécessaire au MVP actuel**. Le backend financier mérite d'être conservé. Les simplifications les plus rentables sont des **retraits de branches mortes, gels de capacités non consommées, et centralisations à faible risque**, pas une réécriture.

---

## 12. Principaux risques de maintenance

| Risque | Probabilité | Impact | Zone | Atténuation |
|---|---|---|---|---|
| Régression sécurité lors d'un nouvel endpoint | Moyenne | Élevé | routes backend | centraliser le scope tenant + tests route-par-route |
| Divergence entre comportement réel et docs/UI | Élevée | Moyen | README, docs, Insights, démo | aligner docs sur le code, marquer post-MVP |
| Régression frontend lors d'un changement de store | Élevée | Moyen | `store.jsx`, pages | extraire contextes/sélecteurs, ajouter tests ciblés |
| Coût de maintenance d'une IA non utilisée | Moyenne | Moyen | pile IA | geler, feature-flag, documenter statut |
| Bug financier par duplication de règles/utilitaires | Faible à Moyenne | Élevé | services financiers | centraliser constantes/helpers, conserver tests financiers |
| Difficulté d'onboarding dev | Élevée | Moyen | ensemble repo | MVP code map, suppression dead code, clarifier statuts |

---

## 13. Réponses aux 5 questions de décision

### 1. Pourquoi BizSense AI contient-il environ 25 000 lignes ?
Parce qu'il combine un noyau MVP réel (auth, catalogue, ventes, transactions, créances, rapprochement), un backend financier relativement rigoureux (tests, audit, idempotence, RBAC, migrations), et des couches additionnelles non entièrement exposées ou partiellement mortes (démo/live, IA, webhook stub, branches d'archive, docs).

### 2. Quelle proportion de cette complexité est réellement nécessaire ?
Environ **60-70%** est nécessaire ou justifiable pour un MVP financier fiable (noyau métier, sécurité, intégrité, tests critiques). **30-40%** est évitable, prématurée, ou mal exposée (démo complexe, IA orpheline, duplication, code mort, docs stales). Estimation qualitative, pas une mesure de refactor.

### 3. Quels modules sont trop complexes pour le MVP ?
- `src/lib/store.jsx` (double mode + état global monolithique).
- `src/pages/Reconciliation.jsx`, `Overview.jsx`, `WhatsApp.jsx` (pages denses).
- `backend/app/services/sale_conversation_service.py` et `message_processor.py` (orchestration conversationnelle dense, mais proche du cœur ; simplifier avec prudence).
- La pile `financial_analysis_*` (trop complète pour un MVP non câblé).

### 4. Quelles simplifications apporteraient le plus de valeur avec le moins de risque ?
1. Supprimer composants morts et branches mortes évidentes.
2. Aligner docs/UI sur les capacités réelles.
3. Décider et simplifier la démo/période (`isCurrentWeek`, archive).
4. Centraliser `_resolve_business_id` avec tests de tenant.
5. Geler la pile IA sans l'étendre.

### 5. Faut-il simplifier BizSense AI avant de terminer le MVP, et si oui, par quoi commencer ?
**Oui, mais sélectivement.** Il ne faut pas lancer une refonte. Il faut faire un **nettoyage de cadrage** avant d'ajouter des fonctionnalités :

1. **P0 — Cadrage et dead code :** supprimer composants morts, corriger docs/UI stales, trancher le sort de la démo/archive.
2. **P1 — Sécurité maintenable :** centraliser le scope tenant avec tests route-par-route.
3. **P1 — Cohérence métier frontend :** rendre les adaptateurs explicites sur les types backend.
4. **P2 — Gel IA :** ne pas étendre la pile IA tant qu'elle n'a pas de consommateur produit.

> **Recommandation franche :** ne reconstruisez pas. Stabilisez le périmètre MVP, retirez le bruit, et ne gardez dans le chemin critique que les capacités réellement utilisées par les commerçants et protégées par des tests.