# Rapport d'audit BizSense AI — 2026-11-25

**Périmètre :** dépôt `/home/nestor/Documents/Bizsense ai`, branche `dev`.
**Méthode :** lecture directe du code backend, des routes, modèles, migrations, services,
tests, pages/composants frontend, `render.yaml`, `docker-compose.yml`, `Dockerfile`,
README et documents existants. Aucun test n'est déclaré réussi sans exécution observée.
**Nature :** audit technique interne, pas un audit externe certifié.

---

## 1. Synthèse

BizSense AI est un MVP technique cohérent : backend FastAPI + SQLAlchemy + Alembic
(10 migrations), frontend React 18 + Vite, déploiement Render préparé. Le cœur financier
est réel et testé : ventes, créances, remboursements idempotents, comptes, clôtures,
rapports, analyses IA explicatives et webhook WhatsApp signé/dédupliqué.

Deux blocages P0 ont été identifiés puis corrigés pendant cette phase :

1. **Secrets par défaut partagés** (`AUTH_SECRET_KEY=change-me-in-production`,
   `WHATSAPP_VERIFY_TOKEN=change-me`) : un déploiement mal configuré pouvait accepter des
   jetons forgeables.
2. **Aucune création d'opération depuis le Web réel** : la modale Live renvoyait vers
   l'assistant au lieu d'écrire via l'API métier.

État vérifié après corrections : **409 tests backend passés** (`pytest`, 116 s, code 0)
et **37 tests frontend passés** (`node --test`), build Vite réussi.

---

## 2. Architecture observée

```text
BizSense AI
├── src/                         React 18 + Vite (frontend à la racine)
│   ├── pages/                   Auth, Overview, Transactions, Catalogue, Credits,
│   │                            Reconciliation, Insights, Reports, WhatsApp, Settings
│   ├── components/              AppShell, ui, modals, MoneyChart, Icon, Archived
│   └── lib/                     api, apiClient, store, adapters, metrics, format
├── backend/app/
│   ├── api/routes/              auth, health, privacy, products, categories, sales,
│   │                            customers, receivables, financial_accounts,
│   │                            transactions, reconciliations, reports, ai_analyses,
│   │                            conversations, simulate, whatsapp_webhook,
│   │                            whatsapp_status, audit
│   ├── services/                financial_rules, financial_integrity,
│   │                            financial_account_service, reconciliation_service,
│   │                            sale_service, confirmation_service,
│   │                            transaction_service, receivable_service,
│   │                            weekly_summary_service, financial_analysis_service
│   └── models/                  merchant, finance, sales, catalog, accounting,
│                                ai_analysis, audit, conversation
├── backend/alembic/versions/    0001 → 0010
├── render.yaml                  backend Docker + site statique
└── docker-compose.yml           PostgreSQL + backend
```

**Technologies :** React 18.3, Vite 5, FastAPI, SQLAlchemy 2, Alembic, bcrypt, JWT HS256,
SQLite en développement/test, PostgreSQL 16 pour le déploiement.

---

## 3. Constats par axe

### 3.1 Sécurité (P0)

| Constat | Preuve | Statut |
| --- | --- | --- |
| Secret JWT par défaut public | `backend/app/core/config.py` : `auth_secret_key = "change-me-in-production"` | **Corrigé** |
| Jeton de vérification WhatsApp par défaut public | même fichier : `whatsapp_verify_token = "change-me"` | **Corrigé** |
| Contrôles production existants mais non appliqués aux défauts de dev | `backend/app/main.py` : `validate_runtime_security()` | Conservés et renforcés par des défauts vides |
| JWT stocké en `localStorage` | `src/lib/apiClient.js` (`bizsense.auth.token`) | **P2 ouvert** : risque XSS, cookie `httpOnly` recommandé en production |
| Énumération possible à l'inscription | message `Email already registered` | **P2 ouvert** : réponse générique recommandée |

### 3.2 Parcours financier (P0/P1)

| Domaine | État observé | Statut |
| --- | --- | --- |
| Ventes | `POST /api/sales`, confirmation, annulation, lignes et totaux calculés côté backend | Réel |
| Créances / remboursements | `/api/customers`, `/api/receivables`, remboursement idempotent avec contrôle du reste dû | Réel |
| Comptes / clôtures | Comptes cash et mobile money, déclarations, clôtures quotidiennes, rapport | Réel |
| Création d'opération Web | La modale Live affichait « le Web ne crée pas d'écriture directement » | **Corrigé** : `POST /api/transactions` + formulaire Live |
| Correction / annulation | `POST /api/transactions/{id}/correct|cancel`, audit avant/après | Réel |
| Analyses IA | Explication d'une clôture via provider configurable ; repli explicite si absent | Réel, provider externe non validé sans clé |

### 3.3 Assistant et WhatsApp (P1)

- Webhook Meta : vérification de signature, filtre `phone_number_id`, déduplication,
  rejeu après redémarrage — testé avec transports simulés.
- Aucun test avec un compte Meta réel : identifiants absents. Le mode par défaut reste
  `simulated`.
- Transcription audio : abstraction `none | simulated | openai` testée avec transport
  simulé ; aucun audio réel transcrit sans clé.

### 3.4 Frontend et UX (P1/P2)

- Mode Live et mode démonstration correctement séparés ; les données de démonstration ne
  sont jamais écrites dans la base.
- La page Transactions lisait l'API mais ne permettait pas de créer une opération en Live.
  **Corrigé** par le formulaire connecté.
- Le mode Live n'expose que la semaine courante (`isCurrentWeek: true` dans le store) :
  limitation fonctionnelle P2, pas une régression.
- Police `Plus Jakarta Sans` chargée depuis Google Fonts : dépendance externe à documenter
  côté confidentialité/CSP (P2).
- Certains libellés de types restent génériques dans les vues historiques ; les nouveaux
  types sont mappés dans `src/lib/adapters.js`.

### 3.5 Documentation et exploitation (P1)

- README racine présent et globalement exact, mais :
  - le décompte de tests était obsolète ;
  - la doc des endpoints et du modèle de données manquait ;
  - la phrase sur `VITE_API_URL` ne décrivait pas le repli Render réel.
  **Corrigé.**
- `backend/.env.example` ne documentait pas `AUTH_SECRET_KEY`. **Corrigé.**
- `render.yaml` utilise `sync: false` pour les secrets ; `APP_ENV=staging` n'active pas les
  contrôles production. À passer en `production` pour un déploiement réel.

---

## 4. Priorisation

| Priorité | Action | État |
| --- | --- | --- |
| P0-01 | Supprimer les secrets par défaut partagés ; génération éphémère en dev ; refus en production | Fait |
| P0-02 | Ajouter `POST /api/transactions` validé, idempotent, atomique et audité | Fait |
| P1-01 | Formulaire Live de création de vente/dépense/crédit | Fait |
| P1-02 | Documentation `docs/ENDPOINTS.md` et `docs/DATAMODEL.md` | Fait |
| P1-03 | Scénario E2E API de création → solde → audit → correction | Fait (tests backend) |
| P2-01 | JWT en cookie `httpOnly` + CSP | Ouvert |
| P2-02 | Réponses d'inscription génériques | Ouvert |
| P2-03 | Archivage des semaines en mode Live | Ouvert |
| P3 | Monitoring, rate limiting partagé, scheduler WhatsApp | Post-MVP |

---

## 5. Corrections appliquées et preuves

### P0-01 — Secrets

- `auth_secret_key` et `whatsapp_verify_token` ont désormais une valeur par défaut vide.
- `get_settings()` génère une valeur éphémère (`secrets.token_urlsafe(32)`) uniquement
  hors production. En production, une valeur vide reste vide et
  `validate_runtime_security()` refuse le démarrage.
- `backend/.env.example` documente la génération locale et l'obligation en production.

### P0-02 — Création d'opération

- `TransactionCreate` valide le type, le montant, la devise, le moyen de paiement et la
  direction d'un transfert.
- `create_manual_transaction()` applique le mouvement de compte, écrit la transaction et
  l'audit dans une transaction SQL unique.
- `POST /api/transactions` exige `Idempotency-Key` ; un rejeu renvoie `200` sans doubler
  le solde, une clé réutilisée pour un autre montant renvoie `409`.
- Types à flux dédié refusés (`credit_sale`, `customer_repayment`, déclarations).

### P1 — Frontend

- La modale « Ajouter une transaction » crée réellement :
  - une vente cash ou mobile money ;
  - une dépense cash ou mobile money ;
  - un crédit client via client + vente + confirmation.
- Les soldes affichés proviennent toujours du backend après rafraîchissement.

### Preuves d'exécution

```text
Backend : 409 passed in 116.22s (pytest, code 0, BIZ_TEST_DB_PATH isolé)
Frontend : 37 tests passés (node --test)
Build    : vite build réussi (61 modules)
```

---

## 6. Limites de l'audit

- Pas de test avec un compte Meta, un SMTP réel ou une clé RodiumAI : ces intégrations sont
  validées avec des transports simulés et des tests unitaires, pas en conditions réelles.
- Pas d'audit de sécurité externe (pénétration) ni de test de charge.
- La suite backend tourne sur SQLite ; PostgreSQL est documenté comme validé sur un
  parcours manuel, pas rejoué dans cette session.
- Le rendu visuel n'a pas été revu par un designer humain ; le build et les tests
  automatisés ne remplacent pas une revue UX.

---

## 7. Prochaines actions recommandées

1. Passer `APP_ENV=production` sur Render et renseigner tous les secrets `sync: false`.
2. Ajouter un scénario E2E navigateur (Playwright) sur le formulaire Live.
3. Traiter les P2 sécurité : cookie `httpOnly`, CSP, réponses d'inscription génériques.
4. Rejouer le parcours complet sur PostgreSQL avant la démonstration.
5. Mettre à jour le canevas Phase 3 avec les chiffres et captures de cette version.
