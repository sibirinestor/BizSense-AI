# Audit global — BizSense AI

**Date :** 29 novembre 2026  
**Objet :** état réel du MVP avant finalisation, priorités et limites.  
**Périmètre :** dépôt local, branche `dev`, HEAD `cbfe887`. Aucun accès à la production, aucun secret affiché, aucune donnée métier supprimée.  
**Méthode :** lecture du code et des rapports, inventaire des routes, exécution des suites de référence, campagne E2E isolée, tests PostgreSQL sur une base locale dédiée.  
**Statut global :** le cœur financier et l’isolation multi-tenant sont solides et couverts. Le MVP **n’est pas encore prêt pour un pilote réel** : un défaut critique du snapshot financier, l’absence d’observabilité, les intégrations externes non validées et les garanties d’exploitation incomplètes doivent être traités.

---

## 1. Résumé exécutif

BizSense AI dispose déjà d’un backend FastAPI substantiel : authentification, RBAC, isolation par commerce, opérations financières, clôtures, rapports hebdomadaires, analyses IA à fournisseur abstrait, webhook WhatsApp signé et idempotent, back-office, tests nombreux. Le projet n’est pas un prototype vide ; il faut le finaliser, pas le reconstruire.

Les points forts vérifiés :

- **702 tests backend réussis, 17 ignorés** sur SQLite, sans échec.
- **176 tests frontend réussis**, build Vite réussi.
- **20/20 parcours E2E** rejoués sur une pile isolée, y compris ventes, dépenses, crédit, remboursement, retrait, transfert, clôtures et back-office.
- **12 tests PostgreSQL réussis** sur une base locale migrée en `0026`, dont concurrence financière et onboarding.
- **35 tables**, **26 migrations**, une seule tête Alembic : `0026_suppliers_stock`.
- Les routes privées sont protégées par authentification et RBAC ; les routes publiques sont limitées à l’inscription, la connexion, la vérification, l’OTP, le reset et l’échange d’onboarding.
- Le calcul financier est centralisé dans le backend ; l’IA reçoit un snapshot agrégé et ses sorties sont validées avant persistance.

Les blocages majeurs :

1. **Défaut critique AUD-001 (corrigé le 29/11/2026)** : une annulation inter-périodes cassait la construction du snapshot financier et donc l’analyse IA de la clôture. Correction testée, suite backend à 704 passed.
2. **Intégrations externes non validées** : Meta WhatsApp est simulé, RodiumAI est désactivé dans l’environnement courant, aucun test réel n’a été rejoué.
3. **M2 (29/11/2026)** : tests de réconciliation/bilan hebdo sur reversal inter-périodes ajoutés ; le bilan hebdo explique désormais les totaux nets négatifs liés à une annulation d’opération antérieure.
3. **Observabilité absente** : pas d’identifiant de corrélation, pas de logs structurés, pas de métrique d’exploitation ; une erreur terrain reste difficile à diagnostiquer.
4. **Exploitation** : l’outillage de sauvegarde/restauration existe et a été testé, mais aucune destination externe, aucune alerte « sauvegarde absente » et aucune restauration de la base réellement utilisée ne sont en place.
5. **Documentation partiellement périmée** : `docs/INTEGRATIONS_STATUS.md` déclare encore la sauvegarde « absente » et présente RodiumAI comme validé en réel, alors que l’environnement courant ne permet pas de le vérifier.

---

## 2. État du dépôt et preuves d’exécution

### 2.1 Dépôt

| Élément | Valeur observée |
|---|---|
| Branche | `dev` |
| HEAD | `cbfe887` |
| Fichiers modifiés ou non suivis | 227 entrées (`git status --short`) |
| Diff suivi | 120 fichiers, 4 426 insertions, 1 128 suppressions |
| Migrations | 26 révisions, tête unique `0026_suppliers_stock` |
| Routes FastAPI | 114 routes, dont 109 sous `/api` |
| Modèles / tables | 35 tables attendues en PostgreSQL |
| Frontend | React/Vite à la racine (`src/`), pas de dossier `frontend/` |

Les modifications non commitées sont antérieures à cette mission et n’ont pas été défaites. Aucun commit, push, reset, nettoyage ou déploiement n’a été effectué.

### 2.2 Tests exécutés le 29 novembre 2026

| Commande / périmètre | Résultat | Preuve |
|---|---|---|
| `pytest` backend complet, SQLite isolée (après M1/M2) | **705 passed, 17 skipped**, exit 0 | Suite exécutée ; 702 initial → +2 tests snapshot (M1) → +1 test réconciliation/bilan (M2) |
| `npm test` | **176 passed, 0 failed** | Suite exécutée dans cette session |
| `npm run build` | Réussi, build Vite en 1,86 s | Sortie Vite |
| `e2e/run.sh` sur API et base isolées | **20/20 parcours** | Ventes, dépenses, crédit, remboursement, retrait, transfert, clôtures, admin |
| PostgreSQL 16 local, migration `0026` | **35 tables**, révision correcte | Base dédiée `bizsense_audit` |
| Tests PostgreSQL concurrence + onboarding | **12 passed** | 11 tests de concurrence, 1 test d’onboarding multi-connexions |
| `alembic heads` | `0026_suppliers_stock` | Une seule tête |
| `npm audit --omit=dev` | **0 vulnérabilité signalée** | Audit npm local |

Les 17 ignorés SQLite sont cohérents avec la configuration : 11 tests de concurrence PostgreSQL, 1 test de course d’onboarding et 5 tests conditionnels de migration/identité. Ils ne constituent pas des échecs, mais ne doivent pas être présentés comme exécutés sur SQLite.

### 2.3 Ce qui n’a pas été prouvé

- Aucun message Meta WhatsApp réel : identifiants Meta absents (`WHATSAPP_PROVIDER=simulated`).
- Aucun appel RodiumAI réel dans cette session : `FINANCIAL_ANALYSIS_PROVIDER=none`, clé et modèle absents.
- Aucune transcription vocale réelle : `TRANSCRIPTION_PROVIDER=none`.
- Aucun envoi SMTP externe : `EMAIL_PROVIDER=console`.
- Aucune exécution GitHub Actions distante.
- Aucun accès à Neon, Render ou à une base de production.
- Aucun test de charge, de montée en charge ou de reprise après sinistre réel.
- Aucun audit automatisé des dépendances Python (pas de `pip-audit` dans l’environnement).

---

## 3. Architecture constatée

### 3.1 Backend

```text
FastAPI
├── /api/auth, /api/onboarding, vérification, OTP, reset
├── /api/transactions, /api/sales, /api/customers, /api/receivables
├── /api/financial-accounts, /api/reconciliations, /api/reports
├── /api/categories, /api/products
├── /api/ai/analyses, /api/ai/explain-reconciliation
├── /api/conversations, /api/pending-confirmations
├── /api/audit, /api/privacy
├── /api/admin/* (dashboard, commerçants, transactions, WhatsApp, intégrations,
│   audit, rôles, réglages, support)
├── /api/webhooks/whatsapp
└── /api/whatsapp/status
```

Le backend porte les règles financières déterministes (`financial_rules.py`, `financial_integrity.py`, `confirmation_service.py`, `receivable_service.py`). L’IA ne reçoit qu’un snapshot agrégé et minimisé (`financial_analysis_provider.py`), puis sa réponse est validée champ par champ (`financial_analysis_service.py`).

### 3.2 Frontend

Le frontend React/Vite couvre les parcours commerçant principaux : tableau de bord, opérations, catalogue, crédits, rapprochement, rapports, analyses, WhatsApp, réglages, authentification. Un espace d’administration séparé existe sous `src/admin/` avec ses propres composants, tests et routes.

Points favorables :

- CSP stricte et en-têtes de sécurité dans `public/_headers` (Cloudflare Pages) ;
- aucun `dangerouslySetInnerHTML`, aucune exécution de HTML utilisateur ;
- états de chargement, d’erreur et de déconnexion présents ;
- tests frontend sur les flux d’authentification et le client API ;
- campagne E2E responsive (390, 768, 1440 px) sans débordement horizontal.

Réserve importante : le jeton d’accès est conservé dans `localStorage`. La CSP réduit fortement le risque XSS, mais un cookie `httpOnly` resterait préférable à moyen terme. Ce point est déjà signalé dans `apiClient.js` et ne bloque pas le pilote si la CSP est conservée.

### 3.3 Données et migrations

PostgreSQL est la cible de production ; SQLite reste le mode de test local. Les montants sont des entiers XOF. Les écritures financières sont confirmées, tracées, et les annulations passent par des écritures de reversal liées. L’audit métier est append-only et protégé contre `UPDATE`/`DELETE` par la migration `0024`.

La base de test PostgreSQL existante du conteneur `bizsense-pgtest` était restée en `0025_admin_mfa`. Elle n’a pas été utilisée comme preuve. Une base dédiée `bizsense_audit` a été créée localement, migrée en `0026`, puis utilisée pour les 12 tests PostgreSQL.

---

## 4. Constats par chantier

### Chantier A — Audit global

**Constat :** architecture cohérente, mais documentation hétérogène. Plusieurs rapports se contredisent sur les chiffres de tests et sur l’état des intégrations. Les chiffres de cette session doivent servir de référence : 702/17 backend, 176 frontend, 20/20 E2E, 12 PostgreSQL.

**Risque :** un pilote décidé sur la base d’un rapport périmé surestimerait la maturité réelle.  
**Action :** audit et plan de suivi actuels ; mettre à jour `INTEGRATIONS_STATUS.md` après chaque validation réelle.

### Chantier B — Moteur financier

**Points vérifiés :**

- vente cash : entrée de trésorerie et vente ;
- vente Mobile Money : entrée sur le compte Mobile Money ;
- vente à crédit : vente et créance, sans encaissement ;
- remboursement : entrée de trésorerie et diminution de la créance ;
- dépense, achat de stock, paiement fournisseur, retrait personnel : sorties de trésorerie ;
- transfert interne : deux mouvements de sens opposé, total inchangé ;
- frais Mobile Money : dépense catégorisée, avec agrégation spécifique dans le résumé hebdomadaire ;
- solde initial : date d’effet prise en compte dans les soldes historiques ;
- clôtures et écarts : théorique recalculé, déclaré conservé, écart explicite ;
- statuts `COMPLET`, `PARTIEL`, `INSUFFISANT` conservés.

**Défaut critique AUD-001 — annulation inter-périodes et snapshot — CORRIGÉ.**  
`_build_activity` applique correctement le signe négatif aux écritures de reversal, mais `SnapshotActivity`, `SnapshotTransactionTypeAggregate` et `SnapshotDay` imposaient `ge=0` à des agrégats qui peuvent devenir négatifs. Une annulation faite aujourd’hui d’une opération d’une période précédente produisait donc un `ValidationError` à la construction du snapshot, et l’analyse IA de la clôture échouait précisément quand l’utilisateur avait corrigé une erreur ancienne.

**Impact constaté :** indisponibilité de l’analyse de clôture alors que les soldes réels restent corrects.  
**Reproduction :** deux tests ajoutés dans `backend/app/tests/test_phase5_p0_financial_snapshot.py` (vente cash et dépense antérieures annulées dans la période). Avant correction : `ValidationError: Input should be greater than or equal to 0 [input_value=-2000]` sur `SnapshotTransactionTypeAggregate`.  
**Correction :** contraintes `ge=0` retirées uniquement des agrégats monétaires nets signés (totaux par type d’activité, par type de transaction, par jour). Conservées sur les compteurs, `gross_amount`, soldes d’ouverture/théoriques/déclarés, écarts et créances.  
**Preuve :** `test_phase5_p0_financial_snapshot.py` → **13 passed** ; suite backend complète → **705 passed, 17 skipped** (après M1/M2). Convention documentée dans `docs/FINANCIAL_RULES.md`.
**Contrat API :** aucun champ renommé ni retypé ; seules des bornes de validation internes ont été assouplies.

**Défaut latent AUD-002 — remboursements annulés dans l’historique des créances.**  
`_build_receivables` ajoute les remboursements postérieurs à la clôture sans tenir compte d’une éventuelle écriture de reversal. Aujourd’hui, l’annulation directe d’un remboursement est refusée (`related_receivable_id` non nul), donc le cas n’est pas atteignable par l’API. Il reste un risque de calcul si un futur flux d’annulation de remboursement est ajouté.  
**Décision :** ne pas modifier ce calcul tant que le flux métier n’existe pas ; documenter la dépendance et couvrir le jour où il existera.

**Réserves :**

- Les montants nets peuvent être négatifs dans une semaine où une annulation porte sur une vente antérieure. C’est mathématiquement correct ; le bilan hebdo explique désormais ces cas via `possible_causes` (M2). L’interface doit éviter de présenter cela comme une « vente négative » sans explication (M8).
- Le snapshot ne sépare pas les frais Mobile Money des autres dépenses ; le résumé hebdomadaire le fait. Cette différence est acceptable mais doit rester documentée.

### Chantier C — Conversations

Le parcours est complet : réception, identification, résolution du commerce autorisé, extraction, vérification, clarification, aperçu, confirmation explicite, écriture, réponse. Les points suivants sont couverts :

- confirmation en attente liée à une conversation et à un commerce ;
- expiration configurable ;
- idempotence par clé `pending:<id>:op:<index>` ;
- verrouillage de la ligne de confirmation avant lecture du statut ;
- rejeu d’une confirmation déjà traitée sans seconde écriture ;
- refus d’un remboursement sans créance ouverte ;
- plafond de remboursement contrôlé après verrouillage de la créance ;
- déduplication des messages WhatsApp entrants.

**Réserve :** la confirmation est liée à un message et à une conversation, mais il n’existe pas de test de charge sur des conversations concurrentes à grande échelle. Les tests PostgreSQL couvrent les cas critiques de concurrence financière, pas un volume de messages.

### Chantier D — Intelligence artificielle

**Points favorables :**

- abstraction `FinancialAnalysisProvider` et fabrique configurable ;
- fournisseur Rodium isolé, avec timeouts, erreurs typées et modèles de secours ;
- snapshot minimisé : pas d’identité client, pas de description libre, pas de détail de transaction vers le fournisseur ;
- validation stricte de la sortie : schéma, références autorisées, montants vérifiés, texte sans montants inventés ;
- mode désactivé (`none`) sans appel externe ;
- idempotence des analyses et reprise contrôlée.

**Limite :** aucun appel Rodium réel dans cette session. Le code et les tests simulés ne prouvent pas la disponibilité, le coût, la latence ou le contrat exact du modèle en production. Le document `INTEGRATIONS_STATUS.md` affirme un test réel antérieur ; cette affirmation n’est pas reproductible ici et doit être datée, tracée et revalidée avant le pilote.

### Chantier E — WhatsApp Business

**Points favorables :**

- webhook `GET` de vérification et `POST` signé par `X-Hub-Signature-256` ;
- refus `503` si le secret d’application manque ;
- filtrage sur `phone_number_id` configuré ;
- acquittement immédiat de Meta, traitement en arrière-plan ;
- revendication atomique de l’événement avant traitement ;
- reprise des événements non terminés au démarrage ;
- texte, audio, statuts de remise, messages non supportés ;
- téléchargement média limité, HTTPS, taille contrôlée ;
- aucune donnée de message dans les logs applicatifs.

**Blocage :** aucun identifiant Meta, aucun numéro réel, aucun message réel. Le fournisseur est `simulated`. Un lien `wa.me` n’est pas un chatbot opérationnel. Le statut doit rester **« prêt à configurer, non validé en réel »**.

**Risque résiduel :** le webhook acquitte avant le traitement ; si le processus s’arrête entre l’acquittement et la fin du traitement, la reprise dépend de la fenêtre de récupération et de la persistance de l’événement. Ce mécanisme est testé, mais pas en conditions Render réelles.

### Chantier F — Multilinguisme

Le français est la langue de référence. Les messages, erreurs, catégories et textes financiers sont en français. Aucune architecture de traduction complète, aucun vocabulaire Éwé/Mina validé, aucun test de locuteur n’est présent.

**Décision :** ne pas déclarer l’anglais ou l’Éwé/Mina disponibles. Préparer plus tard une couche de libellés et un vocabulaire métier validé ; ne pas traduire automatiquement les termes financiers.

### Chantier G — Observabilité

**Constat :** plan détaillé présent (`docs/PLAN_OBSERVABILITE.md`), code absent. Les logs sont textuels, sans `request_id`, sans format JSON, sans latence ni métrique applicative. Les health checks sont bons : liveness `/health`, readiness `/health/ready` avec base, schéma et intégrations, sans secret.

**Impact pilote :** un commerçant signale une erreur, mais l’équipe ne peut pas relier la réponse HTTP à une trace serveur. Les webhooks bloqués et les analyses IA échouées ne sont pas alertés.

**Action :** implémenter au minimum le lot O1/O2 du plan (request ID, logs JSON, gestionnaire d’erreurs global, `X-Request-ID`) avant le pilote. Les métriques peuvent suivre.

### Chantier H — Sécurité et qualité

**Points favorables :**

- mots de passe bcrypt, jetons JWT signés, expiration bornée à 24 h ;
- révocation par empreinte de mot de passe et version de session ;
- jetons admin distincts des jetons commerçants ;
- RBAC serveur sur les routes sensibles ;
- isolation multi-tenant testée sur les listes, filtres, accès directs et mutations ;
- limitation de débit partagée en base pour connexion, inscription, OTP, onboarding et MFA admin ;
- validation stricte des entrées, plafonds de montants et de listes ;
- CORS explicite en production, wildcard refusé ;
- taille maximale du corps HTTP ;
- en-têtes `nosniff`, `Referrer-Policy`, `Cache-Control: no-store` sur `/api` ;
- CSP et HSTS côté Cloudflare Pages ;
- webhooks signés et idempotents ;
- journal d’audit append-only ;
- aucun secret dans les exemples de configuration suivis.

**Réserves :**

- `CORS_ORIGINS` ajoute toujours deux origines Render codées en dur, même si le frontend est servi ailleurs. Sans cookies, l’impact est limité, mais la liste devrait être entièrement pilotée par la configuration.
- Le jeton en `localStorage` reste exposé en cas de XSS ; la CSP actuelle est la principale protection.
- `npm audit` ne couvre pas les dépendances Python ; aucun `pip-audit` n’a été exécuté.
- L’inscription d’un e-mail existant renvoie encore `409`, ce qui permet une énumération de comptes. C’est documenté et non bloquant pour un pilote fermé, mais à corriger avant une ouverture large.
- Les limiteurs de débit par IP dépendent de `FORWARDED_ALLOW_IPS` ; une mauvaise configuration derrière un proxy peut soit globaliser la limite, soit la contourner. La valeur doit être vérifiée par hébergeur.

### Chantier I — Frontend

Les parcours principaux sont couverts par 176 tests et 20 parcours E2E. L’interface est responsive et les états d’erreur existent. Aucun défaut bloquant n’a été détecté dans le périmètre testé.

**Réserves :**

- pas de test d’accessibilité automatisé (contrastes, navigation clavier, lecteur d’écran) ;
- pas de test E2E dans GitHub Actions : la campagne est locale ;
- les textes doivent expliquer les montants négatifs issus d’annulations, sinon l’utilisateur peut croire à une erreur.

### Chantier J — Tests globaux

La couverture est bonne pour le MVP : backend, frontend, E2E, PostgreSQL et concurrence. Les tests utilisent des bases isolées et des données fictives.

**Lacunes :**

- pas de test de régression inter-périodes du snapshot (AUD-001) ;
- pas de test E2E dans la CI ;
- pas de test de charge ;
- pas de test de reprise après sinistre ;
- pas de test réel Meta/Rodium/SMTP ;
- la CI GitHub n’a pas été exécutée à distance.

### Chantier K — Préparation au déploiement

**Points favorables :**

- Dockerfile backend, image sans `.env`, `--proxy-headers` ;
- `render.yaml`, health check `/health/ready`, migration avant trafic ;
- documentation de déploiement, rollback, migrations expand/contract ;
- scripts `backup_database.py` et `verify_backup.py` ;
- workflow de sauvegarde planifiée ;
- guide d’environnement et checklist préproduction.

**Blocages :**

- aucune destination de sauvegarde chiffrée hors GitHub/Render ;
- aucune alerte de sauvegarde absente ;
- aucune restauration rejouée sur la base réellement utilisée ;
- aucun test réel des fournisseurs externes ;
- aucune preuve d’exécution CI distante ;
- `INTEGRATIONS_STATUS.md` est périmé sur la sauvegarde et Rodium.

---

## 5. Registre priorisé des constats

| ID | Sévérité | Constat | Preuve | Impact | Traitement |
|---|---|---|---|---|---|
| AUD-001 | **P0** | Les agrégats du snapshot refusent les valeurs négatives produites par un reversal inter-périodes | `financial_snapshot_service._build_activity` + `schemas/financial_analysis.py` (`ge=0`) | Analyse de clôture indisponible après correction d’une opération ancienne | Corriger les schémas, ajouter un test de régression |
| AUD-002 | P1 | `_build_receivables` ne signe pas les reversals de remboursement | `financial_snapshot_service._build_receivables` | Solde historique faux si un flux d’annulation de remboursement est ajouté | Documenter ; corriger avec le futur flux |
| AUD-003 | **P0** | WhatsApp Meta non testé en réel | `WHATSAPP_PROVIDER=simulated`, secrets absents | Le canal principal de la promesse produit n’est pas prouvé | Configurer un numéro test Meta et exécuter la recette |
| AUD-004 | **P0** | RodiumAI non testé dans cette session | `FINANCIAL_ANALYSIS_PROVIDER=none`, clé/modèle absents | Analyse IA non prouvée en réel | Revalider avec clé et modèle, documenter date et résultat |
| AUD-005 | **P0** | Observabilité non implémentée | `PLAN_OBSERVABILITE.md`, aucun middleware de corrélation | Diagnostic terrain difficile, erreurs non traçables | Implémenter request ID, logs JSON, erreur globale |
| AUD-006 | **P0** | Sauvegarde hors site et restauration réelle absentes | `BACKUP_AND_RESTORE.md`, scripts présents, destination non configurée | Perte de données non récupérable en cas d’incident | Configurer destination chiffrée, alerte et exercice de restauration |
| AUD-007 | P1 | Documentation d’intégration périmée | `INTEGRATIONS_STATUS.md` déclare sauvegarde absente et Rodium validé | Décisions prises sur des faits faux | Mettre à jour avec dates et preuves |
| AUD-008 | P1 | Pas d’audit automatisé des dépendances Python | `npm audit` seul exécuté | Vulnérabilité backend non détectée | Ajouter `pip-audit` en CI, corriger les alertes |
| AUD-009 | P1 | CI distante non exécutée | Aucun run GitHub disponible | Le workflow peut échouer hors local | Pousser par une personne autorisée et vérifier |
| AUD-010 | P2 | Origines Render codées en dur dans CORS | `main.py`, `PRODUCTION_WEB_ORIGINS` | Liste d’origines inutile ou obsolète | Piloter entièrement par `CORS_ORIGINS` |
| AUD-011 | P2 | Jeton en `localStorage` | `apiClient.js`, `store.jsx` | Vol de jeton en cas de XSS | Étudier cookie `httpOnly` + CSRF |
| AUD-012 | P2 | Énumération d’e-mail à l’inscription | Réponse `409` documentée | Fuite d’existence de compte | Réponse générique avant ouverture large |
| AUD-013 | P2 | Pas d’E2E en CI | `.github/workflows/ci.yml` | Régression UI non détectée automatiquement | Ajouter un job E2E isolé |
| AUD-014 | P2 | Pas de test d’accessibilité | Aucun outil dédié | Barrière pour certains utilisateurs | Ajouter axe-core ou équivalent |
| AUD-015 | P2 | `on_event` FastAPI déprécié | `main.py` | Dette de framework | Migrer vers `lifespan` |
| AUD-016 | P2 | Listes sans pagination au-delà des limites fixes | Routes de collection | Croissance mémoire et latence | Pagination avant montée en charge |

---

## 6. Sécurité : vérifications ciblées

### 6.1 Authentification et sessions

- bcrypt avec sel ;
- JWT HS256, `sub`, `iat`, `exp`, type, version, `jti` ;
- expiration maximale 24 h ;
- révocation après reset par empreinte du hash ;
- jetons admin de type distinct et versionnés ;
- utilisateur inactif refusé ;
- vérification e-mail ou téléphone prouvé avant les routes sensibles.

### 6.2 Autorisations et isolation

- permissions RBAC serveur sur les routes financières et admin ;
- helper `scope_to_authorized_businesses` pour les listes ;
- vérification du `business_id` avant mutation ;
- accès direct par identifiant filtré par commerce ;
- test dédié d’isolation multi-tenant ;
- boucle sur les commerces autorisés pour les ressources mono-commerce, sans requête globale.

### 6.3 Webhooks et intégrations

- signature HMAC vérifiée avant lecture du JSON ;
- refus si le secret est absent ;
- déduplication atomique par identifiant de message ;
- filtrage du numéro Meta ;
- téléchargement média HTTPS, taille plafonnée ;
- aucune réponse fournisseur brute journalisée.

### 6.4 Exposition des secrets

- `.env` ignoré par Git ;
- sauvegardes et logs de sauvegarde ignorés ;
- `backups/` non suivi ;
- `/health/ready` ne renvoie que des booléens ;
- les erreurs d’intégration sont typées sans clé ;
- `hide_parameters=True` pour SQLAlchemy ;
- aucun secret affiché pendant cet audit.

### 6.5 Risques résiduels

- jeton navigateur en `localStorage` ;
- énumération d’e-mail à l’inscription ;
- absence d’audit Python des dépendances ;
- CORS avec origines codées en dur ;
- dépendance à la configuration proxy pour les limiteurs par IP ;
- pas de test de pénétration externe.

---

## 7. Tests : couverture et angles morts

### 7.1 Couvert

- règles financières et soldes ;
- corrections et annulations ;
- clôtures et rapports ;
- créances et remboursements ;
- idempotence des confirmations et des analyses ;
- webhooks WhatsApp simulés, signatures, doublons, reprise ;
- onboarding, OTP, reset, vérification ;
- RBAC et isolation multi-tenant ;
- admin, support, audit ;
- frontend, client API, sessions ;
- E2E des parcours commerçant et admin ;
- concurrence PostgreSQL ;
- migrations et readiness.

### 7.2 Non couvert

- annulation inter-périodes dans le snapshot (AUD-001) ;
- appels réels Meta, Rodium, SMTP ;
- charge et latence ;
- reprise après sinistre ;
- accessibilité ;
- audit de dépendances Python ;
- CI distante ;
- restauration de la base réellement utilisée.

---

## 8. Conclusion et condition de passage au pilote

Le socle est suffisamment avancé pour ne pas être reconstruit. La priorité n’est pas d’ajouter des fonctionnalités, mais de fermer les risques qui empêchent de faire confiance au système en conditions réelles.

**Conditions minimales avant pilote :**

1. Corriger AUD-001 et prouver le snapshot inter-périodes par un test.
2. Implémenter l’observabilité minimale (request ID, logs structurés, erreur globale).
3. Configurer et tester réellement Meta WhatsApp avec un numéro de test.
4. Revalider RodiumAI avec une clé et un modèle, ou assumer un mode dégradé explicite.
5. Configurer une sauvegarde chiffrée hors site, une alerte et un exercice de restauration.
6. Mettre à jour la documentation d’intégration avec des preuves datées.
7. Exécuter la CI sur GitHub et conserver le résultat.
8. Rejouer backend, frontend, build, E2E et PostgreSQL après les corrections.

Tant que les points 1 à 7 ne sont pas satisfaits, le statut correct est **« en cours de finalisation »**, pas **« prêt pour pilote »**.
