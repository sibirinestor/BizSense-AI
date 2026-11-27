# BizSense AI — Audit de préparation à la préproduction

> **Note de suivi (2026-11-24) :** ce rapport est un instantané antérieur aux lots de
> refactoring. Les chiffres et statuts ci-dessous (295 tests, reset absent, IA backend only,
> PostgreSQL/navigateur non testés) sont **historiques** et ne décrivent plus l'état actuel.
>
> **État actuel vérifié :** 329 tests backend, 36 frontend, build Vite ; e-mail SMTP et reset
> implémentés ; IA branchée au Web ; résumé hebdomadaire serveur ; PostgreSQL 16 et Chrome
> headless validés. Voir `docs/FINAL_VALIDATION_REPORT.md`, `docs/MVP_SUBMISSION_STATUS.md`
> et `docs/INTEGRATIONS_STATUS.md`.

**Date :** 2026-11-24
**Nature :** audit en lecture seule. Aucun fichier de code, migration, dépendance ou composant
n'a été modifié. Seul ce rapport a été créé.
**Périmètre :** `/home/nestor/Documents/Bizsense ai` (frontend React/Vite, backend FastAPI,
migrations Alembic, tests). Aucune opération Git, aucun déploiement, aucun secret manipulé.

---

## 1. Résumé exécutif

Le **noyau financier backend est solide et réellement testé** : ventes, crédits, remboursements,
dépenses, transferts, soldes théoriques, clôtures et isolation entre commerces fonctionnent, avec
idempotence et audit. Les 295 tests backend, les 36 tests frontend et le build Vite passent dans
l'environnement actuel ; j'ai reproduit un scénario financier chiffré de bout en bout avec des
résultats cohérents.

En revanche, **le produit n'est pas prêt pour une préproduction ni a fortiori une production
publique**. Les blocages ne sont pas dans le calcul financier mais dans les services périphériques
indispensables à des commerçants réels :

1. **Aucun canal de livraison de code de vérification** (e-mail/SMS) n'existe. En production, un
   nouvel utilisateur ne peut pas vérifier son compte.
2. **WhatsApp réel n'est pas opérationnel** : le webhook répond `503` ou `not_implemented` ; seul
   un canal de simulation authentifié (`/api/simulate/whatsapp`) fonctionne.
3. **Aucune récupération de mot de passe** : un commerçant qui perd son mot de passe est bloqué.
4. **Le déploiement n'est pas outillé** : `docker-compose.yml` échoue sans `backend/.env`, la stack
   fournie force `APP_ENV=development`/`DEBUG=true`, aucun TLS, aucune sauvegarde.
5. **PostgreSQL n'a jamais été exercé** : les 295 tests tournent sur SQLite.
6. **L'analyse IA n'est branchée à aucune interface** : le backend est complet, mais le frontend
   n'appelle jamais `/api/ai` et la page Analyses l'écrit explicitement.
7. **Aucune correction/annulation d'opération confirmée** : une erreur de saisie reste dans les
   comptes ; seule une vente encore en attente peut être annulée.

Une **démonstration supervisée est possible** (mode démo, ou environnement local avec un compte
pré-vérifié et des données de test). Un **pilote réel** ne l'est qu'après correction des points 1,
3, 4 et d'une décision claire sur le canal WhatsApp (point 2) et l'IA (point 6).

### Verdicts

| Niveau | Verdict | Condition principale |
| --- | --- | --- |
| Démonstration à des commerçants | **Oui, supervisée** | Mode démonstration, ou compte pré-vérifié + backend local ; ne pas promettre WhatsApp réel ni IA générative. |
| Pilote 3–5 commerces | **Conditionnel** | Livraison de vérification, récupération de mot de passe, HTTPS, sauvegardes, validation PostgreSQL, canal de saisie réel. |
| Préproduction | **Non** | Les 7 blocages ci-dessus doivent être traités et revalidés. |
| Production publique | **Non** | Préproduction stable + sécurité/exploitation, support, rétention, supervision. |

---

## 2. État réel des fonctionnalités (LOT 1)

Légende : **OK** = fonctionne et testé ; **BACKEND** = implémenté mais sans interface ; **PARTIEL** ;
**ABSENT**.

| Parcours | Écrans | Endpoints | Services | Modèles | Tests | État / lacunes |
| --- | --- | --- | --- | --- | --- | --- |
| Inscription | `Auth.jsx` | `POST /api/auth/register` | `auth.py`, `security.py` | `User`, `Business` | `test_phase3_task2_auth_security`, `test_phase5_p0_auth_verification` | **OK en dev** (jeton renvoyé). **Production bloquée** : jeton non livrable. |
| Vérification | `Auth.jsx` (écran dédié) | `POST /api/auth/verify`, `POST /api/auth/resend-verification` | `auth.py` | `User.verified_at` | idem (7 tests) | **OK** : cooldown 60 s, expiration, anti-énumération. Rendu non testé en navigateur. |
| Connexion | `Auth.jsx`, `store.jsx` | `POST /api/auth/login`, `GET /api/auth/me` | `auth.py`, `deps.py` | `User` | `test_phase3_task2` | **OK**. Erreurs réseau et `verification_required` gérées. |
| Récupération de compte | — | — | — | — | — | **ABSENT** : aucune route mot de passe oublié/reset. |
| Création du commerce | automatique à l'inscription | — | `auth.py` | `Business` | inscription | **PARTIEL** : création automatique, aucun écran/route de modification du profil commerce. |
| Comptes financiers | `Reconciliation.jsx` (live) | `GET/POST/PATCH /api/financial-accounts`, `GET/POST .../declarations` | `financial_account_service` | `FinancialAccount`, `AccountBalanceDeclaration` | `test_phase4_p0_accounts` (7) | **OK**. L'endpoint de déclaration existe mais l'UI passe par la clôture. |
| Enregistrement des ventes | `WhatsApp.jsx` (chat live), `Overview.jsx` (ventes en attente) | `POST /api/simulate/whatsapp`, `POST /api/sales`, `POST /api/sales/{id}/confirm` | `message_processor`, `sale_conversation_service`, `sale_service` | `Sale`, `SaleLine` | `test_phase3_task7_sales`, `test_phase3_task8_sale_conversation` | **PARTIEL** : possible via assistant web simulé, pas via WhatsApp réel ni formulaire dédié. |
| Enregistrement des dépenses | assistant | `POST /api/simulate/whatsapp` | `confirmation_service`, `financial_rules` | `Transaction`, `PendingConfirmation` | `test_phase3_financial_audit` | **PARTIEL** : pas de formulaire direct ; dépend de la compréhension du texte. |
| Ventes à crédit | assistant, `Credits.jsx` | idem + `GET /api/receivables` | `sale_service`, `receivable_service` | `Sale`, `CustomerReceivable` | `test_phase4_p0_receivables` (9) | **OK**. Client requis, créance liée à la vente. |
| Remboursements | `Credits.jsx`, modal | `POST /api/receivables/{id}/repayments` | `receivable_service` | `Transaction`, `CustomerReceivable` | idem + audit financier | **OK** : idempotence, plafond au reste dû, mise à jour atomique. |
| Déclarations de soldes | clôture `Reconciliation.jsx` | `POST /api/financial-accounts/{id}/declarations` (non utilisée par l'UI), `POST /api/reconciliations` | `financial_account_service`, `reconciliation_service` | `AccountBalanceDeclaration`, `DailyAccountClose` | `test_phase4_p0_reconciliation` (9) | **OK** côté clôture ; la déclaration isolée est **BACKEND**. |
| Rapprochement financier | `Reconciliation.jsx` | `GET /api/reconciliations/preview`, `POST /api/reconciliations`, `GET /api/reconciliations` | `reconciliation_service`, `financial_integrity` | `DailyAccountClose` | idem | **OK** : théorique recalculé, écart conservé, clôture immuable. |
| Analyse IA | `Insights.jsx` (agrégats locaux) | `POST /api/ai/explain-reconciliation`, `GET /api/ai/analyses` | `financial_snapshot_service`, `financial_analysis_service`, provider Rodium | `AIFinancialAnalysis` | `test_phase5_p0_ai_analysis` (21), `..._idempotency` (5), `..._rodium_contract` (10) | **BACKEND uniquement** : le frontend n'appelle aucun endpoint IA. |
| Historique des opérations | `Transactions.jsx` | `GET /api/transactions` | — | `Transaction` | tests d'audit/isolation | **OK**, mais liste non paginée. |
| Rapports et synthèses | `Reports.jsx`, `Overview.jsx` | agrégations client sur `GET /api/transactions` | `metrics.js` | — | `metrics.test.js`, `adapters.test.js` | **OK** pour des agrégats factuels ; pas de rapport serveur ni d'export serveur. |

### Constats transverses du LOT 1

- Le frontend n'utilise que : auth, produits, catégories, ventes (lecture/confirmation/annulation),
  transactions (lecture), assistant simulé, comptes, créances, clôtures. **Aucun appel** à
  `/api/ai`, `/api/audit`, `/api/customers`, ni à la création directe de transaction.
- Les créations de dépenses, stock, retrait et transfert passent **exclusivement** par le texte
  compris par l'assistant. Il n'existe ni formulaire dédié ni endpoint de création directe.
- `GET /api/transactions` et `GET /api/sales` renvoient **tout l'historique** sans pagination
  (`backend/app/api/routes/transactions.py:20`), et le frontend agrège côté navigateur.

---

## 3. Vérifications réellement exécutées (LOT 3 et LOT 5 pour les tests)

| Commande | Résultat observé |
| --- | --- |
| `cd backend && BIZ_TEST_DB_PATH=/tmp/... .venv/bin/python -m pytest -p no:warnings` | **295 passed in 88.58s**, exit 0 |
| `npm test` | **36 tests, 36 pass, 0 fail** |
| `npm run build` | **succès**, `✓ built in 1.25s` |
| `alembic heads` | **un seul head** : `0008_p0_ai_analyses` |
| Démarrage FastAPI via `TestClient` sur base neuve | migrations 0001→0008 appliquées, `/health`, register/verify/login OK |
| `npm audit --omit=dev` | **0 vulnérabilité** signalée |
| `pip check` | **No broken requirements found** |
| `docker compose config` | **échec** : `env file .../backend/.env not found` |
| Scénario financier chiffré (script temporaire, base `/tmp`) | cohérent, voir §4 |
| Provider Rodium réel | **non exécuté** : aucune clé/configuration |
| PostgreSQL | **non exécuté** : aucun serveur lancé |
| Navigateur / responsive / accessibilité | **non exécuté** : aucun test navigateur, aucune capture rejouée |
| Couverture de code | **non mesurée** : aucun outil de couverture configuré |

**Limite importante :** 295 tests SQLite ne valident pas PostgreSQL, ni le rendu réel, ni les
intégrations externes. Tests automatisés ≠ validation terrain.

### Scénario financier chiffré exécuté

Base temporaire, utilisateur vérifié, écritures via les services réels :

1. Vente cash **10 000 FCFA** payée intégralement.
2. Vente à crédit **5 000 FCFA** (client Kofi), non payée.
3. Remboursement cash **2 000 FCFA**, puis **rejeu avec la même clé** : aucun second mouvement.
4. Dépense cash **1 500 FCFA** (transport).
5. Achat de stock **500 FCFA** en Mobile Money.
6. Retrait personnel **1 000 FCFA** cash (non compté comme dépense professionnelle).
7. Transfert interne cash → Mobile Money **1 000 FCFA**.
8. Déclaration/clôture cash : **9 400 FCFA** comptés.

Résultats observés :

| Indicateur | Valeur |
| --- | --- |
| Solde cash théorique | **8 500 FCFA** (10 000 + 2 000 − 1 500 − 1 000 − 1 000) |
| Solde Mobile Money théorique | **500 FCFA** (−500 + 1 000) |
| Contrôle d'intégrité `audit_business_balances` | **consistent = True**, écarts 0 |
| Théorique clôture | **8 500 FCFA**, déclaré **9 400**, écart **+900** |
| Snapshot : ventes | **15 000** (10 000 cash + 5 000 crédit) |
| Snapshot : remboursements | **2 000** (non recomptés dans les ventes) |
| Snapshot : dépenses / stock / retrait | **1 500 / 500 / 1 000** |
| Snapshot : encaissements / décaissements | **13 000 / 4 000** (le transfert interne apparaît des deux côtés), net **9 000** |
| Créance restante | **3 000 FCFA**, 1 créance ouverte |
| Double confirmation d'une opération en attente | 2e appel refusé, **1 seule ligne** en base |

**Conclusion financière :** pas de double comptage observé sur ventes, remboursements, dépenses,
transferts et clôtures ; les entiers XOF sont respectés ; l'isolation est testée. Le transfert
interne gonfle artificiellement `inflow_total`/`outflow_total` du snapshot, mais le net reste juste
et le frontend ne l'utilise pas comme vente.

---

## 4. Problèmes bloquants

### B1 — Aucun canal de livraison du code de vérification — **CRITIQUE (production)**

- **Preuve** : `backend/app/api/routes/auth.py:97` et `:234` ne renvoient le jeton qu'en
  `dev/development/test/local`. Aucune dépendance e-mail/SMS dans `backend/requirements.txt` ;
  aucune trace d'SMTP, SendGrid, Resend, Mailgun ou Twilio dans `backend/app`.
- **Impact** : en production, l'inscription crée un compte non vérifié, le jeton n'est ni exposé ni
  envoyé ; l'utilisateur ne peut jamais activer son compte. L'onboarding commerçant est impossible.
- **Correction recommandée** : intégrer un fournisseur transactionnel, envoyer un **code court**
  (pas le JWT complet), journaliser l'envoi, prévoir expiration, renvoi et support. Tester la
  livraison réelle, pas seulement la génération du jeton.

### B2 — WhatsApp Cloud API non opérationnelle — **CRITIQUE (promesse produit / pilote)**

- **Preuve** : `backend/app/api/routes/whatsapp_webhook.py:14-37`. En mode non `cloud` : `503`.
  En mode `cloud`, le `POST` répond `{"status": "not_implemented"}` et aucune vérification de
  signature n'est exécutée. L'UI (`src/pages/WhatsApp.jsx:100-118`) affiche explicitement
  « Simulation · WhatsApp Cloud API non connecté ».
- **Impact** : le canal d'enregistrement annoncé n'existe pas réellement. Un commerçant ne peut
  saisir ses opérations que via le chat web authentifié, pas depuis WhatsApp.
- **Correction recommandée** : soit implémenter réception, vérification de signature, déduplication
  par `message_id`, envoi et gestion des erreurs ; soit repositionner le produit sur « assistant
  web » avant le pilote. Ne pas présenter WhatsApp comme opérationnel sans preuve d'un message
  réel reçu et traité.

### B3 — Aucune récupération de mot de passe — **ÉLEVÉE (pilote)**

- **Preuve** : `backend/app/api/routes/auth.py` n'expose que `register`, `login`, `verify`,
  `resend-verification`, `me`. Aucune route `forgot-password`/`reset-password`, aucune table de
  jetons de reset.
- **Impact** : perte définitive d'accès pour un commerçant ; dépendance à une intervention manuelle
  en base. Inacceptable en pilote.
- **Correction recommandée** : jeton à usage unique, courte durée, stocké haché, invalidation après
  usage, rate limiting, audit, révocation des sessions.

### B4 — Déploiement non préparable en l'état — **CRITIQUE (préproduction)**

- **Preuve** : `docker-compose.yml:22-31` monte `./backend/.env` **absent** ; `docker compose config`
  échoue. `APP_ENV: development` et `DEBUG` par défaut `true`. Aucun reverse proxy/TLS, aucun
  certificat, aucune politique de sauvegarde/restauration, aucun healthcheck applicatif beyond
  `/health`.
- **Impact** : impossible de déployer proprement ; si `APP_ENV=development` est utilisé en ligne,
  le jeton de vérification est exposé dans la réponse API (`auth.py:97`). Fuite de données et
  comptes non maîtrisés.
- **Correction recommandée** : fichiers d'environnement par environnement, `APP_ENV=production`,
  `DEBUG=false`, CORS explicite, TLS terminé par un proxy, sauvegardes chiffrées testées,
  restauration documentée, secrets hors dépôt.

### B5 — PostgreSQL jamais validé — **ÉLEVÉE (préproduction)**

- **Preuve** : `backend/app/tests/conftest.py:7-12` force SQLite. Aucun test PostgreSQL, aucun
  service lancé pendant l'audit. Le verrouillage `with_for_update` n'est utilisé que sur
  PostgreSQL (`receivable_service.py:86`, `confirmation_service.py:50`).
- **Impact** : les sémantiques de concurrence, les types, les index et les migrations peuvent
  différer en production. Les 295 tests ne prouvent pas le comportement PostgreSQL.
- **Correction recommandée** : exécuter la suite et les migrations sur PostgreSQL 16, tester la
  concurrence réelle (deux confirmations simultanées, deux remboursements, deux clôtures), puis
  documenter les résultats.

### B6 — L'analyse IA n'est branchée à aucune interface — **ÉLEVÉE (démonstration / valeur produit)**

- **Preuve** : aucune occurrence de `/api/ai` ou `explain-reconciliation` dans `src`. La page
  `src/pages/Insights.jsx:106-111` affiche : « Aucun endpoint d'analyse ou de recommandation n'est
  exposé par le backend » et « Le suivi des crédits et des remboursements n'est pas disponible en
  mode réel » — cette dernière phrase est d'ailleurs devenue fausse depuis P0.
- **Impact** : la fonctionnalité phare « Analyses IA » n'est pas utilisable par un commerçant. Le
  backend, les tests de contrat et l'idempotence existent, mais rien n'est visible ni actionnable.
- **Correction recommandée** : soit brancher un écran d'analyse sur une clôture (bouton, états
  `processing/failed/stale`, affichage des faits et hypothèses), soit retirer la promesse IA de la
  démonstration. Tester aussi un appel Rodium réel avec une clé de test.

### B7 — Aucune correction/annulation d'une opération confirmée — **ÉLEVÉE (pilote financier)**

- **Preuve** : `backend/app/services/sale_service.py:373-376` refuse l'annulation d'une vente
  confirmée ; aucun endpoint de correction/contre-écriture. Le schéma prévoit
  `TransactionStatus.CORRECTED`, mais aucun flux ne le produit.
- **Impact** : une vente, une dépense ou un remboursement erroné reste définitivement dans les
  soldes. Pour un commerçant, c'est un motif de perte de confiance immédiate.
- **Correction recommandée** : flux explicite de correction (contre-écriture ou remplacement
  audité), jamais de suppression silencieuse, avec lien vers l'opération d'origine et audit.

---

## 5. Risques importants (non bloquants mais à traiter avant pilote)

### R1 — Erreur pré-appel mal classée pour le provider désactivé — **MOYENNE**

- **Preuve** : `financial_analysis_service.py:830-836` positionne `external_call_attempted = True`
  avant `resolved_provider.analyze(...)`. Le provider `none` lève `FinancialAnalysisDisabled` sans
  aucun appel réseau, mais le code le reclasse en `provider_error` (`:854-856`).
- **Constat observé** : avec la configuration par défaut (`FINANCIAL_ANALYSIS_PROVIDER=none`), un
  appel réel renvoie **503 `provider_error`**, pas `provider_disabled`.
- **Impact** : l'analyse est enregistrée comme « issue incertaine » ; la même clé ne peut plus être
  reprise après activation du provider, contrairement à la logique documentée. L'audit est
  trompeur pour l'exploitation.
- **Correction recommandée** : ne passer le drapeau à `True` qu'autour de l'appel `analyze`, et
  traiter `provider_disabled`/`configuration_error` comme pré-appel. Ajouter un test avec le
  provider `none` réel (absent aujourd'hui de `test_phase5_p0_ai_idempotency.py`).

### R2 — L'assistant ne répond pas aux questions et un aperçu en attente bloque la conversation — **MOYENNE**

- **Preuve observée** : sur une conversation neuve, « Combien ai-je vendu aujourd'hui ? » reçoit
  « Quel est le montant exact en FCFA de l'opération ? » (état `awaiting_clarification`). Avec un
  aperçu en attente, la même question reçoit « Je n'ai pas compris ta réponse. Réponds avec 1 pour
  confirmer… ».
- **Impact** : l'UI propose pourtant cet exemple (`src/pages/WhatsApp.jsx:26-31`) et affirme que
  l'assistant « répond avec vos données ». Un commerçant sera déçu dès la première question.
- **Correction recommandée** : soit implémenter les intentions de consultation (ventes du jour,
  solde, crédits), soit retirer ces exemples et clarifier que l'assistant enregistre uniquement.

### R3 — Session JWT en `localStorage`, sans révocation — **MOYENNE**

- **Preuve** : `src/lib/apiClient.js:16-19`, `src/pages/Auth.jsx:459`. JWT HS256, expiration 24 h,
  aucun refresh token, aucune liste de révocation ; le logout supprime le jeton côté client
  seulement (`store.jsx`).
- **Impact** : XSS ⇒ vol de session ; un jeton volé reste valide jusqu'à expiration ; impossible de
  déconnecter toutes les sessions après incident.
- **Correction recommandée** : cookies `httpOnly`/`Secure`/`SameSite`, protection CSRF, rotation ou
  révocation côté serveur.

### R4 — Rate limiting et cooldown en mémoire — **MOYENNE**

- **Preuve** : `backend/app/core/rate_limit.py:10-13` ; `auth.py:25` et `:202` utilisent des
  dictionnaires process-local. Aucune limite sur `register`, `verify` ni sur l'assistant.
- **Impact** : contournement par redémarrage ou par plusieurs workers ; pas de protection
  distribuée contre le brute force ou le spam d'inscriptions.
- **Correction recommandée** : stockage partagé (base ou cache), limitation par IP et par compte,
  audit des blocages.

### R5 — Absence de rétention, sauvegarde et suppression de données — **MOYENNE**

- **Preuve** : aucune politique dans le dépôt ; `docker-compose.yml` ne définit qu'un volume
  PostgreSQL ; aucun script de sauvegarde/restauration ; aucune route d'export/suppression de
  données personnelles. Les audits contiennent des noms clients (`customer.create`).
- **Impact** : perte de données irréversible, obligations de confidentialité non couvertes, pas de
  réponse à une demande de suppression.
- **Correction recommandée** : sauvegardes chiffrées + restauration testée, durée de conservation,
  export/suppression par commerce, minimisation des métadonnées d'audit.

### R6 — Listes non paginées et agrégations côté navigateur — **MOYENNE**

- **Preuve** : `transactions.py:20` et `sales.py:50+` renvoient tout ; `store.jsx` charge toutes les
  transactions puis calcule les métriques. Aucune limite temporelle par défaut.
- **Impact** : temps de chargement et mémoire croissants ; à 10 000+ transactions, l'expérience se
  dégrade et le navigateur devient le point de calcul financier.
- **Correction recommandée** : pagination/curseur, filtres de période serveur, agrégats backend
  pour les rapports.

### R7 — Fuseau horaire des journées figé en UTC — **MOYENNE (si expansion hors UTC)**

- **Preuve** : `reconciliation_service.py:27-39` construit les bornes de journée en UTC et compare
  `date.today()` serveur ; `Business.timezone` existe mais n'est pas utilisé pour les bornes.
- **Impact** : exact pour `Africa/Lome` (UTC+0, cible actuelle) ; faux pour un commerce à UTC+1 ou
  au-delà (transactions du soir rattachées au mauvais jour).
- **Correction recommandée** : calculer les bornes dans le fuseau du commerce et tester des cas
  limites.

### R8 — Soldes négatifs possibles et pas de suivi de stock — **MOYENNE/FAIBLE**

- **Preuve** : aucune contrainte sur `FinancialAccount.current_balance` ; un achat de stock ou une
  dépense peut rendre un compte négatif sans avertissement. Les achats de stock ne mettent pas à
  jour de quantité en stock ; seul `cost_price_snapshot` est conservé.
- **Impact** : chiffres affichés parfois négatifs, pas de valorisation de stock ni de marge. Le
  produit ne prétend pas calculer de bénéfice, ce qui est correct, mais un commerçant peut
  s'attendre à un stock.
- **Correction recommandée** : avertir/valider les soldes négatifs, ou documenter explicitement ;
  décider si le stock est hors périmètre MVP.

### R9 — Hygiène de test et absence de CI — **MOYENNE**

- **Preuve** : `backend/app/tests/test_bizsense.db` est un artefact binaire présent dans le dépôt ;
  `.gitignore` n'ignore pas `*.db`. Aucun fichier CI (`.github`, GitLab CI, etc.), aucun lint,
  aucun typecheck, aucune mesure de couverture.
- **Impact** : résultats non reproductibles automatiquement, risque de committer des données de
  test, régressions détectées tard.
- **Correction recommandée** : supprimer/ignorer l'artefact, exécuter backend + frontend + build en
  CI, mesurer la couverture, ajouter lint/format.

### R10 — Documentation qui ne reflète plus le code — **FAIBLE**

- **Preuve** : `README.md:88-105` déclare encore « Crédits clients : pas d'endpoint », « Rapprochement :
  pas de clôture », « Analyses IA : aucun endpoint » ; `docs/SECURITY_AND_ACCESS.md:30` affirme
  qu'il n'y a « pas de RBAC formel » alors que `core/rbac.py` existe et protège les routes.
- **Impact** : un repreneur ou un opérateur peut sous-estimer ou surestimer les capacités.
- **Correction recommandée** : mettre à jour README et doc sécurité à chaque lot.

### R11 — Incohérence de configuration WhatsApp — **FAIBLE**

- **Preuve** : `main.py` vérifie le secret si `WHATSAPP_PROVIDER == "meta"`, tandis que
  `whatsapp_webhook.py` n'accepte que `"cloud"`.
- **Impact** : configuration « meta » passe la validation de démarrage mais le webhook reste `503`.
- **Correction recommandée** : une seule valeur canonique et une validation cohérente.

### R12 — Confirmation concurrente d'une vente — **FAIBLE**

- **Preuve** : `confirm_sale` lit puis insère sans verrou sur `Sale` ; la contrainte d'unicité des
  clés d'idempotence empêche le doublon, mais l'`IntegrityError` n'est pas convertie en réponse
  propre.
- **Impact** : pas de double mouvement, mais une requête concurrente peut renvoyer 500.
- **Correction recommandée** : verrouiller la vente (`SELECT ... FOR UPDATE`) ou intercepter
  l'unicité et rejouer l'état confirmé.

---

## 6. Améliorations secondaires

- **Accessibilité** : les tableaux n'utilisent aucun `scope` sur les 44 `<th>` recensés ; ajouter
  `scope="col"`, un lien d'évitement, et vérifier le focus des modales.
- **États de chargement** : `Overview` et `Transactions` ont des squelettes ; `Credits`,
  `Reports`, `Catalogue` et `Reconciliation` n'en ont pas toujours.
- **Tests frontend** : uniquement des tests unitaires de `lib/`. Aucun test DOM/React, aucun test
  du parcours de vérification, des modales, des formulaires ou du responsive.
- **Nettoyage** : `src/components/FormScreen.jsx` et `PeriodSelect.jsx` ne sont importés nulle part ;
  helpers de tests backend dupliqués ; blocs d'erreur provider dupliqués.
- **Observabilité** : logs non structurés, pas de corrélation de requête, pas de métriques, pas
  d'alerte sur échecs provider ou clôtures incohérentes.
- **Sécurité HTTP** : aucune CSP/HSTS, aucun `X-Content-Type-Options`; à traiter au niveau du
  reverse proxy.
- **Performance IA** : appel provider synchrone (via `asyncio.run`) dans un endpoint synchrone ;
  acceptable en pilote, à passer en tâche asynchrone avant montée en charge.
- **API** : `/api/auth/register` répond 200 et non 201 ; quelques incohérences de codes/messages.

---

## 7. Scénarios de validation commerçant (à rejouer avec de vrais utilisateurs)

1. **Création et activation** — compte neuf, e-mail réel, code reçu, compte activé, reconnexion.
   *Critère* : le code arrive réellement (pas seulement en dev), expire, et le renvoi respecte le
   cooldown.
2. **Première journée de caisse** — vente cash 10 000, dépense 1 500, clôture déclarée 8 500.
   *Attendu* : théorique 8 500, écart 0.
3. **Vente à crédit** — vente 5 000 à Kofi, visible dans Crédits, reste dû 5 000.
4. **Remboursement partiel** — 2 000 encaissés, reste 3 000, transaction liée à la vente, rejeu
   sans doublon.
5. **Erreur de saisie** — dépense 15 000 au lieu de 1 500. *Critère* : le commerçant peut corriger
   sans intervention technique (aujourd'hui : impossible).
6. **Transfert interne** — 1 000 cash → Mobile Money : soldes déplacés, total inchangé.
7. **Rapprochement avec écart** — déclarer 9 400 pour un théorique 8 500 : écart +900 conservé,
   note enregistrée, historique immuable.
8. **Question à l'assistant** — « Combien ai-je vendu aujourd'hui ? ». *Critère* : réponse chiffrée
   correcte (aujourd'hui : demande un montant d'opération).
9. **Coupure réseau** — perdre la connexion pendant une confirmation, vérifier qu'aucun doublon
   n'apparaît et que l'état se recharge correctement.
10. **Isolation** — deux commerces, vérifier qu'aucun ne voit les données de l'autre (déjà couvert
    par tests, à rejouer en réel).

---

## 8. Plan de correction priorisé

### P0 — avant toute donnée financière réelle

1. Livraison de vérification (e-mail ou SMS) + tests de livraison réelle (B1).
2. Récupération de mot de passe avec jetons à usage unique (B3).
3. Environnement de préproduction : `.env` réel, `APP_ENV=production`, `DEBUG=false`, CORS
   explicite, TLS, sauvegardes chiffrées et restauration testée (B4).
4. Validation PostgreSQL 16 : migrations, suite complète, concurrence réelle (B5).
5. Décision produit sur WhatsApp : l'implémenter réellement ou repositionner sur l'assistant web
   (B2).
6. Flux de correction/contre-écriture audité (B7).

### P1 — avant pilote 3–5 commerces

7. Brancher ou retirer la promesse « Analyses IA » (B6) ; tester Rodium réel.
8. Corriger la classification pré-appel du provider (R1) et son test.
9. Répondre aux questions de consultation ou retirer les exemples trompeurs (R2).
10. Rate limiting partagé et limitation des inscriptions (R4).
11. Politique de rétention/sauvegarde/export/suppression (R5).
12. Pagination et agrégats serveur (R6).
13. Supervision minimale : logs structurés, alerte sur échecs provider et incohérences de clôture.

### P2 — avant production publique

14. Cookies `httpOnly` + CSRF, révocation de session (R3).
15. CI complète (backend, frontend, build, lint, couverture), suppression de l'artefact de test (R9).
16. CSP/HSTS, durcissement du proxy, tests de charge.
17. Accessibilité et tests navigateur des parcours critiques.
18. Mise à jour de la documentation (R10) et cohérence de configuration (R11).

---

## 9. Réponse finale

**BizSense AI est-il prêt à être présenté à de vrais commerçants ?**

**Oui pour une démonstration supervisée, non pour une utilisation autonome avec des données
financières réelles.**

Conditions de la démonstration :

- utiliser le **mode démonstration** (données fictives) ou un **compte pré-vérifié** sur un
  environnement local/staging avec des données de test ;
- ne pas présenter WhatsApp comme connecté : dire explicitement qu'il s'agit d'une simulation web ;
- ne pas présenter les « Analyses IA » comme génératives : la page actuelle expose des agrégats
  factuels, pas le moteur Rodium ;
- ne pas laisser un commerçant saisir seul ses vraies opérations sans sauvegarde, sans correction
  possible et sans récupération de mot de passe.

Le socle financier mérite la démonstration. Les services qui font d'un logiciel un outil de
production — vérification livrée, récupération de compte, exploitation, sauvegardes, canal de
saisie réel — ne sont pas encore là. C'est la frontière exacte entre « démo crédible » et
« pilote ».
