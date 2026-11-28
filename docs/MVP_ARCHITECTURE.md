# MVP Architecture — BizSense AI

**Date :** 2026-11-23  
**Statut :** Cible d’architecture MVP (documentation, pas d’implémentation dans cette phase).  
**Base :** audit validé du dépôt actuel.

## 1. Principes non négociables

1. **Le backend calcule, l’IA explique.** Aucun solde, total, bénéfice, écart ou transaction n’est inventé par l’IA.
2. **Données réelles / démo séparées.** Aucun mélange en UI, API, exports ou analytics.
3. **Isolation par commerce.** Toute ressource métier est scopée `business_id` et contrôlée par autorisation serveur.
4. **RBAC serveur.** Les rôles sont appliqués au backend sur chaque endpoint sensible ; le frontend ne fait que refléter.
5. **Traçabilité financière.** Les opérations confirmées ne sont pas modifiées silencieusement ; corrections/annulations passent par mécanisme auditable.
6. **Pas de simulation présentée comme réelle.** WhatsApp, IA, monitoring, STT : état explicite.

## 2. Architecture globale

```text
[Site public] ----\
                   \
[Espace Commerçant] ----> [Frontend React/Vite] ----> [FastAPI API]
[Espace Admin]      ----/          |                      |
[Espace Support] ---/              |                      +-- Auth/RBAC
                                   |                      +-- Services métier financiers
                                   |                      +-- Services IA (provider abstrait)
                                   |                      +-- Audit/Notifications/Monitoring
                                   |                      +-- Intégrations (WhatsApp/STT)
                                   |
                                   +-- Mode démo local (isolé, explicite)

[FastAPI] -> [SQLAlchemy] -> [SQLite dev / PostgreSQL prod]
[FastAPI] -> [RodiumAI provider] (analyse structurée uniquement)
[FastAPI] -> [Meta WhatsApp Cloud / STT] (P2 ou P1 selon readiness, jamais simulé comme réel)
```

## 3. Espaces produit

| Espace | Objectif | Utilisateurs | État cible MVP |
|---|---|---|---|
| Public | Présenter BizSense, convertir, informer | Visiteurs | P1 (landing + pages légales/contact) |
| Commerçant | Gérer activité quotidienne et comprendre finances | Propriétaire/gérant | P0 cœur financier |
| Administrateur | Superviser plateforme, comptes, rôles, audit | SUPER_ADMIN/ADMIN | P1 (fondations P0) |
| Support | Traiter demandes sans accès excessif aux données | SUPPORT | P1 (fondations P0) |

### 3.1 Espace public
- Routes publiques : `/`, `/connexion`, `/inscription`, `/contact`, `/aide`, `/confidentialite`, `/conditions`.
- CTA uniquement vers fonctionnalités disponibles ou clairement “à venir”.
- Aucun témoignage/logo/stat inventé.

### 3.2 Espace commerçant
- Routes : dashboard, transactions, ventes, dépenses, crédits, comptes/solde, rapprochement, analyses, rapports, assistant, paramètres.
- Mobile-first, langage simple, états chargement/vide/erreur/indisponible.
- Toute action sensible confirmée.

### 3.3 Espace administrateur
- Routes : `/espace-pilotage/login`, `/espace-pilotage/dashboard`, `/espace-pilotage/merchants`, `/espace-pilotage/transactions`, `/espace-pilotage/whatsapp`, `/espace-pilotage/integrations`, `/espace-pilotage/audit-logs`, `/espace-pilotage/roles`, `/espace-pilotage/settings`. La base est configurable au build (`VITE_ADMIN_BASE_PATH`) ; `/admin` n'est plus utilisée.
- Accès par RBAC strict ; actions sensibles journalisées.

### 3.4 Espace support
- Routes : `/support/login`, `/support/dashboard`, `/support/tickets/:id`, `/support/kb`.
- Accès minimal aux données commerçant, uniquement pour résoudre ticket ; consultations exceptionnelles tracées.

## 4. Modules backend cibles

| Module | Responsabilité | Existe aujourd’hui | Cible |
|---|---|---|---|
| `auth` | identité, sessions/JWT, reset, vérification | Partiel | P0 |
| `users` | profil utilisateur, statut | Partiel | P0/P1 |
| `businesses` | commerce, configuration, onboarding | Partiel | P0 |
| `rbac` | rôles, permissions, enforcement | Absent | P0 fondation, P1 UI |
| `catalog` | catégories/produits | Réel | P0 maintenir |
| `sales` | ventes, lignes, confirmation, annulation | Réel/partiel | P0 |
| `transactions` | opérations financières | Réel/partiel | P0 |
| `customers_receivables` | clients, crédits, remboursements | Partiel modèle | P0 |
| `financial_accounts` | caisse/MM/banque, soldes déclarés, transferts | Partiel modèle | P0 |
| `reconciliation` | théorique vs déclaré, écarts, clôtures | Absent réel | P0 |
| `analytics` | agrégats, comparaisons, rapports | Partiel local | P0/P1 |
| `ai` | extraction, analyse explicative structurée | Partiel extraction | P0/P1 |
| `whatsapp` | webhook, envoi/réception, médias | Simulé/partiel | P2/P1 selon readiness |
| `support` | tickets, messages, notes internes | Absent | P1 |
| `admin` | gestion plateforme | Absent | P1 |
| `audit` | journal événements sensibles | Absent | P0 fondation |
| `notifications` | rappels/résumés | Partiel local | P1 |

## 5. Modèle de données cible (delta par rapport à l’existant)

### 5.1 Existant à conserver
- `users`, `businesses`, `whatsapp_identities`, `financial_accounts`, `customers`, `customer_receivables`, `transactions`, `pending_confirmations`, `categories`, `products`, `sales`, `sale_lines`, `conversations`, `messages`.

### 5.2 Ajouts P0 (fondations)
| Table / évolution | But | Migration |
|---|---|---|
| `users.role` ou table `user_roles` + `roles` + `permissions` | RBAC serveur | Alembic additive, défaut `MERCHANT_OWNER` |
| `audit_logs` | trace actions sensibles | Nouvelle table append-only logique |
| `financial_account_snapshots` ou `balance_declarations` | solde déclaré par compte/date | Nouvelle table |
| `reconciliations` + `reconciliation_items` | clôture, écart, notes, statut | Nouvelles tables |
| `transactions_corrections` / champs `replaces_transaction_id`, `correction_reason`, `corrected_by` | traçabilité corrections | Additive, contrainte métier |
| `weekly_reports` | résumé hebdomadaire persisté | Nouvelle table |
| `password_reset_tokens` / `email_verification_tokens` si absents | auth complète | Nouvelles tables |

### 5.3 Ajouts P1
| Table | But |
|---|---|
| `support_tickets`, `support_ticket_messages`, `support_ticket_internal_notes` | Support |
| `admin_actions` (ou via `audit_logs` + type) | Actions admin |
| `notification_preferences`, `notification_deliveries` | Préférences serveur |
| `service_health_checks` / logs monitoring | Monitoring |

### 5.4 Règles de schéma
- Montants en entiers XOF (`Integer`) ou type décimal maîtrisé ; pas de float JS pour calcul autoritatif.
- `business_id` indexé sur toutes tables métier.
- Contraintes d’unicité/idempotence pour webhooks et confirmations.
- Soft-delete/statut pour comptes/users/commerces quand nécessaire ; jamais supprimer l’historique financier sans politique explicite.

## 6. Chaîne financière cible (P0)

```text
Vente/Dépense/Crédit/Remboursement/Retrait/Transfert
    -> validation schéma + règles métier backend
    -> écriture transaction(s) atomique(s)
    -> mise à jour projections/soldes théoriques
    -> déclaration solde réel par compte (utilisateur)
    -> rapprochement = théorique - déclaré
    -> synthèse structurée (faits, écarts, opérations candidates, données manquantes)
    -> IA explicative (texte) sans modifier les chiffres
```

### 6.1 Règles métier à faire respecter
- Vente comptant : +ventes, +encaissements, +compte concerné.
- Vente Mobile Money : +ventes, +compte Mobile Money.
- Vente à crédit : +ventes, +créances, **pas** de trésorerie immédiate.
- Remboursement : -créance, +compte concerné, **pas** une nouvelle vente.
- Dépense : -compte concerné.
- Paiement fournisseur : pas de double comptage si achat déjà comptabilisé.
- Achat stock : pas automatiquement charge d’exploitation.
- Retrait personnel : -trésorerie, pas dépense professionnelle.
- Transfert interne : -compte source, +compte destination, pas d’entrée/sortie globale.
- Bénéfice net : “données insuffisantes” si COGS/charges/périmètre incomplets.

## 7. Architecture IA cible

### 7.1 Composants
- `AIProvider` interface (extract, summarize, explain_reconciliation, explain_weekly).
- `RodiumAIProvider` implémentation réelle (env vars uniquement backend).
- `SimulatedAIProvider`/fixtures pour tests/dev, **jamais** présenté comme réel.
- `StructuredFinancialSnapshot` : entrée IA calculée backend.
- `AIExplanation` : sortie validée (facts, hypotheses, missing_data, confidence_limits, references).

### 7.2 Contrat de sécurité IA
- Entrée : données du commerce courant uniquement, minimisées.
- Sortie : JSON/schema validé avant affichage.
- Interdits : inventer montants/opérations, modifier soldes, conclure fraude, accéder cross-business.
- Journalisation technique sans données sensibles brutes inutiles.

## 8. API cible (haute niveau)

### 8.1 Existant à maintenir
- `/api/auth/*`, `/api/products`, `/api/categories`, `/api/sales`, `/api/transactions`, `/api/conversations`, `/api/pending_confirmations`, `/api/simulate/whatsapp`, `/api/webhooks/whatsapp`.

### 8.2 P0 à ajouter
- `/api/business/onboarding`, `/api/business/me`
- `/api/financial-accounts`, `/api/financial-accounts/{id}/balance-declarations`
- `/api/customers`, `/api/receivables`, `/api/receivables/{id}/repayments`
- `/api/reconciliations`, `/api/reconciliations/preview`, `/api/reconciliations/history`
- `/api/reports/weekly`, `/api/reports/weekly/history`
- `/api/ai/explain-reconciliation`, `/api/ai/explain-weekly` (ou endpoint analyse unifié)
- `/api/auth/forgot-password`, `/api/auth/reset-password`, `/api/auth/sessions`

### 8.3 P1 à ajouter
- `/api/admin/*` (users, businesses, roles, audit, monitoring, settings)
- `/api/support/*` (tickets, messages, internal-notes, kb)
- `/api/notifications/preferences`

## 9. Frontend cible

### 9.1 Organisation
- `src/app`/router par espaces et guards.
- `src/features/<domain>` : API, hooks, composants, schémas UI.
- `src/components/ui` : design system partagé.
- `src/lib` : client API, auth, formatters, adapters purs.

### 9.2 Guards
- `PublicOnly`, `Authenticated`, `RequireRole`, `RequireBusiness`.
- Redirection explicite vers accès refusé / connexion / onboarding.

### 9.3 États UI obligatoires
- Chargement, succès, erreur, vide, accès refusé, données indisponibles, confirmation action sensible.

## 10. Observabilité, audit, monitoring

- `audit_logs` pour actions sensibles (auth, rôles, suspensions, paramètres, corrections financières, exports/support exceptionnel).
- Logs techniques structurés (sans secrets/PII inutiles).
- Monitoring réel : DB, API, IA, WhatsApp, jobs ; statut “inconnu/indisponible” si non vérifié.

## 11. Stratégie de migration et compatibilité

- Migrations Alembic **additives** d’abord ; backfill ensuite ; contraintes strictes en dernier.
- Ne pas casser endpoints existants utilisés par le frontend.
- Versionner les contrats API si rupture nécessaire.
- Conserver SQLite dev ; valider PostgreSQL via `DATABASE_URL` avant release.

## 12. Non-objectifs architecture (pour préserver le MVP)

- Pas de microservices.
- Pas de refactor massif du frontend.
- Pas d’event sourcing complet.
- Pas d’IA autonome exécutant des écritures financières.
- Pas d’intégrations externes “préparées” présentées comme actives.
