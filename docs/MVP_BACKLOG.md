# MVP Backlog — BizSense AI

**Date :** 2026-11-23  
**Statut :** Backlog de référence (documentation).  
**Source :** `MVP_AUDIT.md` + `MVP_ARCHITECTURE.md` + `SECURITY_AND_ACCESS.md`.

## 1. Légende

- **État :** `TERMINÉ` / `PARTIEL` / `SIMULÉ` / `ABSENT`.
- **Priorité :** `P0` indispensable MVP, `P1` plateforme exploitable, `P2` post-MVP.
- **Type :** `Fondation`, `Backend`, `Frontend`, `Sécurité`, `IA`, `QA`, `Docs`.

## 2. Backlog priorisé

### P0 — Cœur financier MVP

| ID | Élément | État actuel | Dépendances | Livraison | Critères d’acceptation vérifiables | Tests non-régression |
|---|---|---|---|---|---|---|
| P0-01 | Baseline & garde-fous | PARTIEL | Audit validé | Figer docs, inventaire endpoints, checklist non-régression | Docs créées ; aucun module fonctionnel supprimé ; UI provisoire non étendue | `pytest -q`, `npm test`, `npm run build` avant/après lots |
| P0-02 | Auth complète | PARTIEL | P0-01 | Forgot/reset password, vérification robuste, gestion session de base | Reset token à usage unique/expiré ; utilisateur peut se reconnecter ; messages d’erreur non sensibles | Tests auth existants + nouveaux tests reset/session |
| P0-03 | Onboarding commerce | PARTIEL | P0-02 | Création/config commerce, type, localisation, devise XOF, comptes initiaux | Nouvel utilisateur crée commerce et accède dashboard sans données démo | Tests API onboarding + e2e parcours 1-2 |
| P0-04 | Comptes financiers réels | PARTIEL | P0-03 | CRUD/lecture comptes caisse/MM/banque, solde déclaré, transferts internes | Solde théorique et déclaré distincts ; transfert interne sans entrée/sortie globale | Tests règles financières + API comptes + UI états |
| P0-05 | Dépenses métier | PARTIEL | P0-04 | CRUD dépense, catégories, distinction exploitation/stock/fournisseur/retrait perso | Une dépense diminue compte concerné ; retrait perso non classé dépense pro | Tests transactions/types + UI filtres |
| P0-06 | Ventes & encaissements | PARTIEL | P0-03,P0-04 | Vente comptant/MM/crédit, confirmation, historique détail | Vente comptant/MM augmente trésorerie ; crédit augmente créance pas trésorerie | Tests sales existants + cas crédit/remboursement |
| P0-07 | Créances & remboursements | PARTIEL | P0-06 | Clients, créances, échéances, remboursements, solde restant | Remboursement réduit créance et augmente compte ; pas nouvelle vente | Tests receivables + UI Credits live |
| P0-08 | Soldes théoriques | PARTIEL | P0-04,P0-05,P0-06,P0-07 | Service backend calcul solde théorique par compte/période | `solde initial + entrées - sorties` vérifié par tests ; pas de calcul autoritatif en frontend | Tests unitaires calcul + intégration |
| P0-09 | Déclaration solde réel & rapprochement | SIMULÉ/ABSENT | P0-08 | Déclaration par compte, clôture, écart, historique | Écart = théorique-déclaré ; aucune conclusion fraude automatique ; historique consultable | Tests API reconciliation + e2e parcours 8 |
| P0-10 | Analyse IA des écarts | PARTIEL | P0-09 | Provider RodiumAI derrière interface, entrée structurée, sortie validée | Réponse contient faits/hypothèses/manques ; aucune invention de montant ; cross-business refusé | Tests contrat IA, mocks provider, cas données insuffisantes |
| P0-11 | Résumé hebdomadaire | ABSENT | P0-08,P0-10 | Génération, persistance, historique, consultation | Rapport contient ventes/encaissements/dépenses/crédits/remboursements/écarts ; langage simple | Tests génération + API historique + UI |
| P0-12 | Fondations audit & traçabilité | ABSENT | P0-01 | `audit_logs`, instrumentation actions financières/sensibles | Création/correction/annulation/clôture génèrent événement avec acteur/date/résultat | Tests audit log + non-régression permissions |
| P0-13 | Sécurité MVP | PARTIEL | P0-02,P0-12 | Rate limit auth, CORS env, secrets prod, validation erreurs | Login bruteforce limité ; pas de secret frontend ; 401/403/404 cohérents | Tests sécurité API + smoke prod config |
| P0-14 | UI commerçant P0 cohérente | PARTIEL | P0-03..P0-11 | Dashboard/transactions/crédits/comptes/rapprochement/rapports réels | Aucun bouton mort ; états vide/erreur/indisponible ; mobile utilisable | Tests frontend + parcours e2e |

### P1 — Plateforme exploitable

| ID | Élément | État actuel | Dépendances | Livraison | Critères d’acceptation | Tests |
|---|---|---|---|---|---|---|
| P1-01 | RBAC complet | ABSENT | P0-12 | Rôles `SUPER_ADMIN/ADMIN/SUPPORT/MERCHANT_*`, permissions backend | Chaque endpoint sensible vérifie rôle/permission ; UI reflète sans être source | Tests matrice permissions |
| P1-02 | Espace Admin | ABSENT | P1-01 | Dashboard, users, businesses, admins, audit, monitoring | Admin voit métriques réelles ou “indisponible” ; actions sensibles confirmées/loguées | Tests API/UI admin |
| P1-03 | Espace Support | ABSENT | P1-01,P0-12 | Tickets, statuts, messages, notes internes, KB | Notes internes invisibles client ; accès données minimisé et tracé | Tests API/UI support |
| P1-04 | Journal d’audit UI | ABSENT | P0-12,P1-01 | Consultation/filtre/export contrôlé | Audit non modifiable/supprimable via UI standard ; filtres date/auteur/action | Tests intégration audit |
| P1-05 | Monitoring réel | ABSENT | P1-02 | Checks API/DB/IA/WhatsApp/jobs | Aucun statut vert sans check réel ; échecs visibles | Tests health checks/mocks |
| P1-06 | Notifications préférences serveur | PARTIEL | P0-11 | Préférences persistées, livraison traçable | Préférence modifiée en DB et respectée par job | Tests API + job |
| P1-07 | Site public | ABSENT | P0-14 | Landing, FAQ, contact, légal | Responsive, pas de stats/témoignages inventés, CTA réels | Tests UI/accessibilité de base |
| P1-08 | Documentation exploitation | PARTIEL | P0/P1 livrés | Setup, env, run, deploy, limites, runbook | Un dev peut lancer localement avec docs | Smoke doc checklist |

### P2 — Évolutions post-MVP

| ID | Élément | État actuel | Dépendances | Critère d’activation |
|---|---|---|---|---|
| P2-01 | WhatsApp Cloud API réel | SIMULÉ | P0 stable, P1 monitoring/audit | Webhook signé, idempotent, tests Meta réels |
| P2-02 | STT production | PARTIEL/SIMULÉ | P2-01 ou upload média sécurisé | Transcription testée, pas d’enregistrement auto sans confirmation |
| P2-03 | Historique Mobile Money auto | ABSENT | Partenariats/API opérateurs | Données vérifiables, consentement, traçabilité |
| P2-04 | OCR cahiers manuscrits | ABSENT | Pipeline ingestion sécurisé | Précision évaluée, validation humaine |
| P2-05 | Stocks avancés | ABSENT | Catalogue/ventes stabilisés | Inventaire, alertes seuil, COGS |
| P2-06 | Alertes fournisseurs | ABSENT | Stocks/transactions | Règles explicites, notifications opt-in |
| P2-07 | Accompagnement humain assisté IA | ABSENT | Support + RBAC + audit | Consentement, traçabilité, limites claires |
| P2-08 | Analyses prédictives | ABSENT | Données historiques suffisantes | Modèles évalués, incertitude affichée |

## 3. Dépendances critiques

```text
P0-01 -> P0-02 -> P0-03 -> P0-04 -> P0-05/P0-06 -> P0-07 -> P0-08 -> P0-09 -> P0-10 -> P0-11
                  \-> P0-12 -> P0-13
P0-12 + P0-02 -> P1-01 -> P1-02/P1-03 -> P1-04/P1-05
P2-01 -> P2-02
```

## 4. Migrations prévues (additives)

| Migration | Contenu | Priorité | Risque |
|---|---|---|---|
| M004_rbac_foundation | rôles/permissions/user_roles ou champ rôle + contraintes | P0/P1 | Moyen |
| M005_audit_logs | table audit_logs indexée | P0 | Faible |
| M006_financial_accounts_ops | colonnes/statuts comptes, index, contraintes | P0 | Moyen |
| M007_balance_declarations_reconciliations | déclarations, clôtures, écarts | P0 | Moyen |
| M008_receivables_repayments | échéance, statut, lien remboursement/transaction | P0 | Moyen |
| M009_transaction_corrections | traçabilité correction/remplacement | P0 | Élevé (métier) |
| M010_weekly_reports | rapports persistés | P0 | Faible |
| M011_auth_tokens | reset/verification/session tokens | P0 | Moyen |
| M012_support_tickets | tickets/messages/notes internes | P1 | Moyen |

> Toute migration financière doit être testée sur SQLite dev et validée sur PostgreSQL avant merge.

## 5. Plan de tests de non-régression

### Backend
- Auth : register/login/verify/reset/session, 401/403/404.
- Isolation : aucun accès cross-business (IDOR) sur toutes ressources.
- Financier : règles 10 règles métier obligatoires + transferts + corrections.
- Rapprochement : théorique/déclaré/écart/historique.
- IA : schéma sortie, données insuffisantes, refus invention, isolation commerce.
- Audit : événement créé pour actions sensibles.

### Frontend
- Navigation/guards par rôle.
- Formulaires : validation, erreurs serveur, états vide/chargement.
- Mode démo/réel : aucun mélange visuel ou données.
- Boutons : aucun CTA mort.

### E2E (P0)
1. Créer compte.
2. Créer commerce.
3. Enregistrer vente.
4. Enregistrer dépense.
5. Enregistrer vente à crédit.
6. Recevoir remboursement.
7. Déclarer solde.
8. Consulter écarts.
9. Demander analyse IA.
10. Consulter résumé hebdomadaire.
11. Contacter support (P1 si endpoint absent, sinon stub tracé).

## 6. Premier lot recommandé (après validation)

**Lot P0-A — Fondations financières réelles (backend-first, sans UI admin/support)**

1. **P0-01** Finaliser baseline docs + checklist non-régression.  
2. **P0-12/P0-13 (socle)** : modèle `audit_logs`, instrumentation minimale, CORS/env durcis, rate limit auth.  
3. **P0-04** Comptes financiers API + déclarations de solde.  
4. **P0-08** Service solde théorique backend (source unique).  
5. **P0-07** Créances/remboursements API réelles.  
6. **P0-09** Rapprochement API réel (aperçu + clôture + historique).  
7. **P0-14 (partiel)** Brancher UI commerçant existante sur ces endpoints, en conservant états “Indisponible” tant que non prêt.

**Pourquoi ce lot :** il débloque la chaîne financière cœur MVP, réduit le risque de calculs frontend divergents, et crée les fondations nécessaires à l’IA explicative fiable.

## 7. Bilan d’exécution du lot P0-A — Socle financier réel

**Statut : terminé (A1 à A5).** Chaîne couverte : ventes → dépenses → créances/remboursements → comptes financiers → soldes théoriques → déclarations → clôture journalière → historique.

### 7.1 Migrations additives (head `0007_p0_daily_closes`)

| Migration | Contenu | Réversible |
|---|---|---|
| `0004_p0_foundations` | rôles, `audit_logs`, index | oui |
| `0005_p0_accounts_declarations` | comptes financiers, déclarations de solde | oui |
| `0006_p0_receivable_sale_link` | `Sale.due_date`, `CustomerReceivable.sale_id` | oui |
| `0007_p0_daily_closes` | clôtures journalières par compte | oui |

Aucune table ni colonne existante n’a été supprimée. Aucune base locale n’a été réinitialisée.

### 7.2 Fichiers principaux par sous-lot

- **A1 — Identité, RBAC, audit** : `models/enums.py`, `models/merchant.py`, `models/audit.py`, `core/rbac.py`, `core/rate_limit.py`, `core/config.py`, `services/audit_service.py`, `api/routes/auth.py`, `api/routes/audit.py`, `api/deps.py`, `main.py`.
- **A2 — Comptes et déclarations** : `models/accounting.py`, `services/financial_integrity.py`, `services/financial_account_service.py`, `schemas/financial_account.py`, `api/routes/financial_accounts.py`.
- **A3 — Créances et remboursements** : `models/finance.py`, `models/sales.py`, `services/receivable_service.py`, `services/confirmation_service.py`, `services/sale_service.py`, `schemas/receivable.py`, `api/routes/customers.py`, `api/routes/receivables.py`.
- **A4 — Rapprochement** : `services/reconciliation_service.py`, `schemas/reconciliation.py`, `api/routes/reconciliations.py`.
- **A5 — Branchement UI réelle** : `src/lib/adapters.js`, `src/lib/format.js`, `src/lib/api.js`, `src/lib/store.jsx`, `src/components/modals.jsx`, `src/pages/Credits.jsx`, `src/pages/Reconciliation.jsx`, `src/pages/Overview.jsx`.

### 7.3 Tests exécutés et résultats réels

Frontend (`npm test`) :

- 34 tests, 34 passés, 0 échec (`adapters`, `apiClient`, `metrics`).
- `npm run build` : succès, 61 modules transformés.

Backend (`.venv/bin/python -m pytest … -q`) :

- `test_phase4_p0_foundations.py` : 7 passés.
- `test_phase4_p0_accounts.py` : 7 passés.
- `test_phase4_p0_receivables.py` : 9 passés.
- `test_phase4_p0_reconciliation.py` : 9 passés.
- Non-régression `test_phase3_financial_audit.py` : 20 passés.
- Non-régression `test_phase3_task7_sales.py` : 21 passés.
- **Total : 73 passés, 0 échec.**

Migration legacy jusqu’au head `0007_p0_daily_closes` : passée (exécutée lors du sous-lot A4).

### 7.4 Comportement UI réel branché

- **Crédits** : liste des créances réelles (reste dû calculé par le backend), filtres, statut de retard, remboursement partiel ou total via `POST /api/receivables/{id}/repayments` avec `Idempotency-Key`.
- **Rapprochement** : initialisation caisse + Mobile Money, solde théorique backend, clôture par compte et par jour avec `Idempotency-Key`, écart conservé, historique en lecture seule.
- **Vue d’ensemble** : soldes théoriques par compte, crédits réels, aucune valeur inventée si les comptes ne sont pas initialisés.
- **Démo/réel** : le mode démonstration reste isolé ; les actions de démonstration ne modifient jamais les données réelles.

### 7.5 Risques et limites restants

- P0 limité au rôle `MERCHANT_OWNER` ; les membres de commerce et les rôles Admin/Support financiers restent en P1.
- Un compte par type en P0 (`cash`, `mobile_money`) ; le service accepte l’extension bancaire en P1, sans UI.
- La création réelle de ventes à crédit partiellement payées reste portée par l’assistant/API ; le Web ne crée pas d’écriture directe.
- L’initialisation des comptes se fait avec un solde d’ouverture à 0 : le premier comptage réel enregistre l’écart comme déclaration, sans le masquer.
- Si les endpoints financiers échouent (rôle sans droit finance, backend partiel), le tableau de bord continue de charger ventes/catalogue et affiche une bannière `financeError` au lieu de valeurs inventées.
- Les dates de clôture utilisent la date locale du navigateur ; les remboursements envoient `occurred_at` à midi local pour éviter un décalage de jour.
