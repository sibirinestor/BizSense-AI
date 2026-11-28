# MVP Audit — BizSense AI

**Date :** 2026-11-23  
**Statut :** Audit de référence validé par le demandeur (phase documentaire).  
**Périmètre :** dépôt `/home/nestor/Documents/Bizsense ai` (frontend racine, backend `backend/`).  
**Méthode :** inspection lecture seule du code, des migrations, des tests, des routes, des modèles, des services, du store/API frontend et des documents existants. Aucune correction fonctionnelle appliquée pendant l’audit.

## 1. Résumé exécutif

BizSense AI dispose d’une base technique réelle et cohérente pour un MVP financier : backend FastAPI/SQLAlchemy/Pydantic/Alembic, authentification JWT, isolation par propriétaire de commerce, catalogue, ventes, transactions, conversation simulée, et frontend React/Vite avec séparation explicite **mode réel / mode démo**.

Le cœur du MVP n’est cependant **pas encore complet** : les comptes financiers réels, les créances/remboursements exposés par API, le rapprochement réel, l’analyse IA financière structurée, le résumé hebdomadaire persisté, le RBAC, l’audit log, l’admin, le support et WhatsApp réel sont absents ou partiels.

**Règle appliquée :** une fonctionnalité n’est marquée `TERMINÉ` que si elle est implémentée et vérifiable par preuve de code/test/exécution. Une page existante ne suffit pas.

## 2. Preuves et contexte d’audit

| Preuve | Détail |
|---|---|
| Backend | `backend/app/main.py`, routes `auth/categories/products/sales/simulate/conversations/pending_confirmations/transactions/whatsapp_webhook` |
| Modèles | `models/merchant.py`, `finance.py`, `sales.py`, `catalog.py`, `conversation.py`, `enums.py` |
| Migrations | `0001_task1_task2_schema`, `0002_task6_catalog_categories_products`, `0003_task7_sales_and_sale_lines` |
| Services | `authorization_service.py`, `financial_rules.py`, `financial_integrity.py`, `sale_service.py`, `message_processor.py`, `confirmation_service.py`, `sale_conversation_service.py` |
| IA/extraction | `ai/sale_extraction.py` (providers `simulated` / `openai_compatible`, validation Pydantic) |
| Frontend | `src/lib/api.js`, `apiClient.js`, `adapters.js`, `store.jsx`, pages `Overview/Transactions/Credits/Reconciliation/Insights/Reports/Catalogue/Settings/WhatsApp/Auth` |
| Séparation réel/démo | `store.jsx` (`MODE_KEY=bizsense.mode`), branches `isLive` dans les pages |
| Tests backend | 15 fichiers sous `backend/app/tests` (phase 1/2/3, auth, règles financières, audit, catalog, sales, conversation, transcription) |
| Tests frontend | `src/lib/__tests__/*.test.js` ; exécution précédente session : **31/31 pass** |
| Build frontend | exécution précédente session : **`npm run build` OK** |
| Tests backend | exécution précédente session : **162 tests passés** |
| Docs existantes | `backend/README.md` uniquement ; aucun `docs/` MVP avant cette phase |

## 3. État de référence annoncé vs constat

Les éléments annoncés comme développés sont globalement présents dans le code, mais plusieurs capacités restent **partielles** au sens MVP produit (comptes financiers réels, créances nominales réelles, rapprochement réel, IA d’analyse RodiumAI, WhatsApp réel, admin/support/audit).

## 4. Tableau d’audit MVP

| Fonctionnalité | État | Preuve | Travail restant |
|---|---|---|---|
| Authentification client | **PARTIEL** | `backend/app/api/routes/auth.py`, `core/security.py`, `api/deps.py`, `src/pages/Auth.jsx`, tests `test_phase3_task2_auth_security.py` | Mot de passe oublié/réinitialisation, gestion sessions, onboarding commerce complet, email/compte plus robuste |
| Gestion des ventes | **PARTIEL** | `routes/sales.py`, `models/sales.py`, `services/sale_service.py`, migration 0003, tests task7/task8, UI Transactions/Catalogue/Overview | Règles métier complètes (crédit partiel si retenu), correction/annulation traçable, UI création/édition cohérente mobile |
| Gestion des dépenses | **PARTIEL** | `TransactionType` inclut expense/stock_purchase/supplier_payment/personal_withdrawal ; `financial_rules.py` ; UI Transactions filtre dépenses | CRUD dépense dédié, catégories dépense, distinction claire exploitation/stock/fournisseur/retrait perso |
| Créances clients | **PARTIEL** | `Customer`, `CustomerReceivable`, types `CREDIT_SALE`/`CUSTOMER_REPAYMENT` ; page Credits live affiche “Indisponible” | Endpoints clients/créances/remboursements, solde restant, échéances/retards, historique, UI réelle |
| Trésorerie | **PARTIEL** | `FinancialAccount` existe en modèle ; Overview live indique soldes non exposés | API comptes financiers, déclaration solde, transferts, historique, solde théorique par compte |
| Rapprochement financier | **SIMULÉ** (démo) / **ABSENT** (réel) | `Reconciliation.jsx` : workflow démo local ; mode live “Indisponible, backend non exposé” | Modèle clôture/écart, endpoints calcul/validation/historique, comparaison théorique vs déclaré |
| IA financière | **PARTIEL** | `ai/sale_extraction.py` extraction structurée ; Insights live = agrégations factuelles locales ; config `RODIUM_*` non câblée en analyse | Provider RodiumAI analyse, synthèse backend structurée, prompts sécurité, faits/hypothèses/manques, tests anti-hallucination |
| WhatsApp réel | **SIMULÉ** | `whatsapp_webhook.py`, `simulate.py`, `messaging/simulated.py`, UI WhatsApp affiche simulation ; README : non connecté Phase 1 | Meta Cloud API, vérification signature, mapping numéro-compte, médias/STT, idempotence, tests réels |
| Administration | **ABSENT** | Aucun modèle/route/UI/rôle admin détecté (`grep admin/support/ticket/audit_log/RBAC` négatif hors faux positifs) | RBAC, endpoints admin, UI `/admin`, gestion users/commerces, monitoring réel |
| Support | **ABSENT** | Aucun ticket/support détecté | Modèles tickets/messages internes, endpoints, UI `/support`, permissions, SLA calculés |
| Journal d’audit | **ABSENT** | Aucun modèle/service audit détecté | Audit log append-only logique, instrumentation événements sensibles, API/ UI consultation protégée |
| Sécurité | **PARTIEL** | JWT HS256, bcrypt, isolation `require_business_access`, validation Pydantic, CORS local ; secrets env | RBAC, rate limiting, reset password, audit, durcissement prod/CORS/secrets, politiques session/cookies |

## 5. Fonctionnalités réelles, partielles, simulées, absentes

### TERMINÉ (au sens composant technique vérifié)
- Auth API de base (register/login/verify/me) avec JWT + bcrypt.
- Isolation propriétaire/business sur ressources principales.
- Catalogue catégories/produits avec CRUD et tests.
- Ventes/lignes/confirmation/annulation avec service dédié et tests.
- Consultation transactions et mapping frontend.
- Conversation simulée assistant/WhatsApp via endpoint simulate.
- Règles financières déterministes et garde-fous de base.

### PARTIEL
- Onboarding, profil commerce, paramètres serveur.
- Dashboard KPI (agrégations locales ; pas tous les indicateurs métier MVP).
- Dépenses (types présents, UX métier incomplète).
- Créances/remboursements (modèles présents, API/UI réelle incomplète).
- Comptes financiers (modèle présent, API/UX absentes).
- Analyse IA (extraction oui, analyse financière explicative RodiumAI non).
- Sécurité (base ok, contrôles plateforme manquants).

### SIMULÉ
- WhatsApp réel (simulation explicite).
- Rapprochement réel en mode live (indisponible) ; workflow démo local.
- Insights/reports avancés démo ; en live : agrégations factuelles limitées.
- Extraction vente par défaut `simulated` (déterministe, acceptable dev/test).

### ABSENT
- RBAC complet (SUPER_ADMIN/ADMIN/SUPPORT).
- Espace Admin.
- Espace Support/Tickets.
- Journal d’audit.
- Résumé hebdomadaire persisté avec historique.
- Rapprochement réel backend.
- Comptes financiers exposés et déclarations de solde réelles.
- Endpoints créances/remboursements/client réels.

## 6. Risques majeurs

| Risque | Sévérité | Impact | Mitigation MVP |
|---|---|---|---|
| Pas de RBAC/audit/support/admin | Critique | Impossible d’exploiter plateforme de façon sûre | Introduire fondations RBAC + audit avant UI admin/support |
| Rapprochement/créances/trésorerie non réels | Critique | Cœur MVP non livrable | Prioriser chaîne financière P0 backend-first |
| IA explicative non bornée par contrat RodiumAI | Élevé | Hallucinations/invention financière | Provider interface + schéma sortie strict + faits/hypothèses/manques |
| WhatsApp présenté à tort comme réel | Élevé | Perte de confiance / risque produit | Garder libellés simulation, feature flag, tests Meta avant activation |
| Token localStorage + CORS dev | Moyen | Risque session en prod | Durcir auth/session/CORS avant déploiement |
| Mutations financières sans piste d’audit | Élevé | Non traçabilité, contestations | Audit log + règles correction/annulation |

## 7. Décisions de référence (validées pour la suite)

- Conserver l’existant fonctionnel ; pas de reset DB ; pas de refactor massif.
- Conserver provisoirement la passe UI locale non committée (AppShell/layout/pages/Overview/Transactions/format) ; **ne pas l’étendre** avant examen/validation.
- Backend source de vérité pour calculs financiers.
- IA = interprétation de résultats structurés, jamais calcul/invention.
- Démo/réel strictement séparés ; aucun état simulé présenté comme opérationnel.
- RBAC et audit fondés dès maintenant, interfaces Admin/Support en lot ultérieur.

## 8. Hors périmètre immédiat (P2 sauf décision contraire)

- WhatsApp Cloud API réel et STT production.
- Récupération automatique historiques Mobile Money.
- OCR cahiers manuscrits.
- Gestion avancée stocks.
- Alertes fournisseurs.
- Accompagnement humain assisté par IA.
- Analyses prédictives.
