# Modèle de données BizSense AI

Source de vérité : modèles SQLAlchemy dans `backend/app/models/` et migrations
Alembic dans `backend/alembic/versions/` (0001 → 0010). Les identifiants sont des
UUID stockés en `String(36)`. Les montants sont des entiers en FCFA/XOF.

## Vue d'ensemble

```mermaid
erDiagram
    USERS ||--o{ BUSINESSES : possede
    USERS ||--o{ WHATSAPP_IDENTITIES : lie
    USERS ||--o{ WHATSAPP_LINK_CODES : genere

    BUSINESSES ||--o{ FINANCIAL_ACCOUNTS : possede
    BUSINESSES ||--o{ CATEGORIES : possede
    BUSINESSES ||--o{ PRODUCTS : possede
    BUSINESSES ||--o{ CUSTOMERS : possede
    BUSINESSES ||--o{ SALES : possede
    BUSINESSES ||--o{ TRANSACTIONS : possede
    BUSINESSES ||--o{ CONVERSATIONS : possede
    BUSINESSES ||--o{ AUDIT_LOGS : trace
    BUSINESSES ||--o{ ACCOUNT_BALANCE_DECLARATIONS : declare
    BUSINESSES ||--o{ DAILY_ACCOUNT_CLOSES : cloture
    BUSINESSES ||--o{ AI_FINANCIAL_ANALYSES : analyse

    CUSTOMERS ||--o{ CUSTOMER_RECEIVABLES : doit
    SALES ||--o{ SALE_LINES : contient
    SALES ||--o{ TRANSACTIONS : origine
    CUSTOMER_RECEIVABLES ||--o{ TRANSACTIONS : rembourse
    FINANCIAL_ACCOUNTS ||--o{ TRANSACTIONS : mouvemente
    FINANCIAL_ACCOUNTS ||--o{ ACCOUNT_BALANCE_DECLARATIONS : concerne
    FINANCIAL_ACCOUNTS ||--o{ DAILY_ACCOUNT_CLOSES : concerne
    DAILY_ACCOUNT_CLOSES ||--o{ AI_FINANCIAL_ANALYSES : explique
    CONVERSATIONS ||--o{ MESSAGES : contient
    CONVERSATIONS ||--o{ PENDING_CONFIRMATIONS : attend
```

## Tables

### Identité et commerce

| Table | Champs clés | Notes |
| --- | --- | --- |
| `users` | `email?`, `phone_number?`, `hashed_password`, `display_name`, `role`, `is_active`, `is_verified`, `verified_at` | E-mail et téléphone uniques quand renseignés. |
| `businesses` | `owner_user_id`, `name`, `city`, `timezone`, `currency` | Un utilisateur peut posséder plusieurs commerces. |
| `whatsapp_identities` | `user_id`, `business_id`, `wa_id`, `phone_number_id`, `is_primary` | Contrainte unique `(wa_id, phone_number_id)`. |
| `whatsapp_link_codes` | `user_id`, `business_id`, `code_hash`, `expires_at`, `used_at` | Le code en clair n'est jamais stocké (SHA-256), usage unique. |

### Catalogue

| Table | Champs clés | Notes |
| --- | --- | --- |
| `categories` | `business_id`, `name`, `is_active` | Désactivation logique, pas de suppression physique. |
| `products` | `business_id`, `category_id?`, `name`, `normalized_name`, `unit`, `purchase_price?`, `sale_price?`, `is_active` | `normalized_name` sert à la recherche et aux rapprochements. |

### Ventes

| Table | Champs clés | Notes |
| --- | --- | --- |
| `sales` | `business_id`, `customer_id?`, `sale_number`, `status`, `sale_date`, `due_date?`, `subtotal`, `discount_total`, `total_amount`, `amount_paid`, `amount_due`, `currency`, `payment_method?`, `source_channel` | Statuts : `pending_confirmation`, `confirmed`, `cancelled`. |
| `sale_lines` | `business_id`, `sale_id`, `product_id?`, `description`, `quantity`, `unit`, `unit_price`, `line_total`, `cost_price_snapshot` | Le prix d'achat est figé au moment de la vente. |

Une vente à crédit ou partiellement payée exige un `customer_id`. La confirmation crée
les transactions d'encaissement et/ou de crédit, ainsi que la créance associée.

### Trésorerie et écritures

| Table | Champs clés | Notes |
| --- | --- | --- |
| `financial_accounts` | `business_id`, `name`, `account_type`, `provider?`, `currency`, `opening_balance`, `current_balance` | `account_type` : `cash` ou `mobile_money`. |
| `transactions` | `business_id`, `account_id?`, `counter_account_id?`, `customer_id?`, `related_receivable_id?`, `sale_id?`, `type`, `status`, `amount`, `currency`, `payment_method`, `category?`, `description?`, `occurred_at`, `source_message_id?`, `idempotency_key?` | Contrainte unique `(business_id, idempotency_key)` ; `amount > 0`. |
| `customers` | `business_id`, `name`, `normalized_name`, `phone_number?` | Unicité logique par nom normalisé et commerce. |
| `customer_receivables` | `business_id`, `customer_id`, `sale_id?`, `original_amount`, `outstanding_amount`, `currency`, `due_date?`, `status` | Statuts : `open`, `partially_paid`, `settled`. |
| `account_balance_declarations` | `business_id`, `account_id`, `declared_balance`, `theoretical_balance`, `difference`, `declared_at`, `source`, `idempotency_key` | Snapshot immuable ; ne modifie jamais le solde. |
| `daily_account_closes` | `business_id`, `account_id`, `declaration_id?`, `close_date`, `theoretical_balance`, `declared_balance`, `difference`, `status`, `idempotency_key` | Une clôture par commerce/compte/date. |

Types de transaction : `cash_sale`, `mobile_money_sale`, `credit_sale`, `expense`,
`stock_purchase`, `supplier_payment`, `customer_repayment`, `personal_withdrawal`,
`internal_transfer`, `cash_balance_declaration`, `mobile_money_balance_declaration`.

Statuts de transaction : `pending_confirmation`, `confirmed`, `cancelled`, `corrected`.

### Assistant et intégrations

| Table | Champs clés | Notes |
| --- | --- | --- |
| `conversations` | `business_id`, `channel`, `channel_user_id`, `state`, `state_expires_at`, `last_message_at` | Unique `(business_id, channel, channel_user_id)`. |
| `messages` | `conversation_id`, `business_id`, `direction`, `message_type`, `status`, `external_message_id?`, `body_text?`, `media_id?`, `media_mime_type?`, `transcription_text?`, `raw_payload?` | Unique `(conversation_id, external_message_id)`. |
| `pending_confirmations` | `business_id`, `conversation_id`, `kind`, `status`, `payload` (JSON), `confirmation_prompt`, `expires_at`, `resolved_at` | Statuts : `pending`, `confirmed`, `cancelled`, `expired`. |
| `webhook_events` | `provider`, `idempotency_key`, `event_type`, `payload`, `status`, `error_message`, `received_at`, `processed_at` | Unique `(provider, idempotency_key)` ; rejeu après redémarrage. |

### Audit et analyses IA

| Table | Champs clés | Notes |
| --- | --- | --- |
| `audit_logs` | `business_id?`, `actor_user_id?`, `actor_role`, `action`, `resource_type`, `resource_id?`, `status`, `ip_address?`, `user_agent?`, `metadata_json`, `created_at` | Journal append-only ; aucune route de mise à jour/suppression. |
| `ai_financial_analyses` | `business_id`, `analysis_type`, `close_id`, `account_id?`, `period_start`, `period_end`, `status`, `provider?`, `model?`, `snapshot_hash`, `snapshot_json`, `result_json?`, `confidence?`, `idempotency_key` | Le snapshot figé est conservé avec l'analyse. |

## Invariants financiers

1. **Le backend est seul juge des montants.** Les providers IA produisent du texte et des
   explications ; `financial_rules.py` et les services calculent les impacts.
2. **Double vérification des soldes.** `financial_accounts.current_balance` est mis à jour
   par les écritures, et `financial_integrity.py` recalcule un solde théorique depuis les
   transactions confirmées. Un écart est un signal d'alerte, pas une correction silencieuse.
3. **Pas de suppression d'écriture financière.** Une correction ou une annulation crée un
   nouvel état tracé (`corrected`/`cancelled`) et une ligne d'audit avec avant/après.
4. **Idempotence.** Transactions manuelles, remboursements, déclarations, clôtures et
   analyses IA sont protégés par une clé unique par commerce.
5. **Isolation multi-tenant.** Chaque requête vérifie l'appartenance du commerce ; les
   ressources d'un autre commerce renvoient `404`.
6. **Devise.** Le MVP n'accepte que `XOF` ; les montants sont des entiers, sans flottants.

## Migrations

```bash
cd backend
.venv/bin/alembic upgrade head
```

Les migrations sont testées sur SQLite (suite automatisée) et PostgreSQL 16
(parcours de validation documenté). Ne modifiez pas une migration déjà appliquée :
ajoutez une nouvelle révision.
