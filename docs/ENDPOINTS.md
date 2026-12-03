# API BizSense AI — endpoints

Document de référence des routes réellement exposées par `backend/app/main.py`.
La spécification interactive reste disponible sur `/docs` (Swagger) et `/redoc`.

## Conventions

- **Base locale** : `http://127.0.0.1:8000`
- **Authentification** : session `HttpOnly` + jeton CSRF pour le navigateur, ou
  `Authorization: Bearer <JWT>` pour un client non navigateur, sur toutes les routes `/api/*`,
  sauf `POST /api/auth/register` et `POST /api/auth/login`.
- **Pagination** : les listes `transactions`, `sales`, `products`, `customers` et
  `conversations` acceptent `limit` (1 à 500, défaut 200) et `offset` (≥ 0). La réponse reste une
  liste JSON. Un `limit` hors bornes renvoie `422`.
- **Portée commerce** : la plupart des routes acceptent `?business_id=<id>`. Sans ce
  paramètre, le premier commerce possédé par l'utilisateur est utilisé. Un commerce qui
  n'appartient pas à l'utilisateur renvoie `404` (pas de fuite d'existence).
- **Rôles** : le propriétaire (`merchant_owner`) possède `finance:read`, `finance:write`,
  `reconciliation:read`, `reconciliation:write`, `audit:read`, `ai_analysis:read` et
  `ai_analysis:write`. Les rôles admin/support n'ont pas accès aux finances marchand.
- **Idempotence** : les écritures sensibles exigent un en-tête `Idempotency-Key`
  (8 à 255 caractères). Un rejeu identique renvoie l'écriture existante ; une clé
  réutilisée pour une autre opération renvoie `409`.
- **Erreurs** : `400` requête métier invalide, `401` jeton absent/invalide, `403` compte
  non vérifié ou permission refusée, `404` ressource hors périmètre, `409` conflit
  d'état ou d'idempotence, `422` validation Pydantic.

## Santé et pages publiques

| Méthode | Route | Description |
| --- | --- | --- |
| `GET` | `/health` | Vivacité du service. |
| `GET` | `/health/ready` | Diagnostic sans secret : base, secret auth, WhatsApp, Rodium, transcription, e-mail, URL frontend, contact privacy. |
| `GET` | `/privacy` | Politique de confidentialité publique (texte HTML). |

## Authentification

| Méthode | Route | Corps principal |
| --- | --- | --- |
| `POST` | `/api/auth/register` | `email`, `password`, `display_name?`, `phone_number?`, `business_name?` |
| `POST` | `/api/auth/login` | `email`, `password` |
| `POST` | `/api/auth/verify` | `token` |
| `POST` | `/api/auth/resend-verification` | `email` |
| `POST` | `/api/auth/forgot-password` | `email` |
| `POST` | `/api/auth/reset-password` | `token`, `new_password` |
| `GET` | `/api/auth/me` | — (renvoie utilisateur et `business_ids`) |
| `PATCH` | `/api/auth/me/preferences` | `display_name?`, `preferred_locale?` (`fr`, `en`, `ewe`, `mina`) ; renvoie le statut réel de la langue |

En développement, `register` peut renvoyer `verification_token` pour faciliter les tests.
En production, le jeton n'est jamais renvoyé : l'e-mail SMTP est obligatoire.

## Catalogue

| Méthode | Route | Description |
| --- | --- | --- |
| `GET` | `/api/categories` | Liste des catégories du commerce. |
| `POST` | `/api/categories` | Crée une catégorie (`name`). |
| `PATCH` | `/api/categories/{id}` | Renomme une catégorie. |
| `DELETE` | `/api/categories/{id}` | Désactive une catégorie. |
| `GET` | `/api/products` | Liste les produits (`include_inactive=true` pour tout voir ; `limit`, `offset`). |
| `POST` | `/api/products` | Crée un produit (`name`, `unit`, `sale_price?`, `purchase_price?`, `category_id?`). |
| `GET` | `/api/products/{id}` | Détail d'un produit. |
| `PATCH` | `/api/products/{id}` | Met à jour un produit. |
| `DELETE` | `/api/products/{id}` | Désactive un produit. |

## Ventes

| Méthode | Route | Description |
| --- | --- | --- |
| `POST` | `/api/sales` | Crée une vente en attente (`lines[]`, `amount_paid`, `payment_method?`, `customer_id?`, `sale_date?`, `due_date?`, `discount_total?`, `notes?`). |
| `GET` | `/api/sales` | Liste les ventes (`limit`, `offset`). |
| `GET` | `/api/sales/{id}` | Détail d'une vente avec ses lignes. |
| `PATCH` | `/api/sales/{id}` | Modifie une vente encore en attente. |
| `POST` | `/api/sales/{id}/confirm` | Confirme la vente : crée les transactions et, si reste dû, la créance. |
| `POST` | `/api/sales/{id}/cancel` | Annule une vente non confirmée. |

Une vente partiellement ou totalement à crédit exige `customer_id` (ou un client créé
au préalable). Le frontend Live crée le client si nécessaire, puis la vente et sa
confirmation, sans calcul financier côté navigateur.

## Transactions

| Méthode | Route | Description |
| --- | --- | --- |
| `POST` | `/api/transactions` | Crée une opération confirmée simple (voir ci-dessous). |
| `GET` | `/api/transactions` | Liste les opérations du commerce (`limit`, `offset`). |
| `GET` | `/api/transactions/{id}` | Détail d'une opération. |
| `POST` | `/api/transactions/{id}/correct` | Corrige montant/catégorie/description avec motif obligatoire. |
| `POST` | `/api/transactions/{id}/cancel` | Annule une opération isolée avec motif obligatoire. |

### `POST /api/transactions`

En-tête obligatoire : `Idempotency-Key`.

Types acceptés : `cash_sale`, `mobile_money_sale`, `expense`, `stock_purchase`,
`supplier_payment`, `personal_withdrawal`, `internal_transfer`.

Types refusés (flux dédié) : `credit_sale` (→ `/api/sales`),
`customer_repayment` (→ `/api/receivables/{id}/repayments`), déclarations de solde
(→ `/api/financial-accounts/{id}/declarations`).

```json
{
  "transaction_type": "cash_sale",
  "amount": 5000,
  "currency": "XOF",
  "payment_method": "cash",
  "category": "vente",
  "description": "Vente comptoir",
  "occurred_at": "2026-11-25T12:00:00Z"
}
```

Réponse `201` : `TransactionRead` (`id`, `business_id`, `account_id`, `type`, `status`,
`amount`, `currency`, `payment_method`, `category`, `description`, `occurred_at`,
`idempotency_key`, `created_at`, `updated_at`).

Le backend, dans une seule transaction :

1. valide l'opération avec les règles déterministes (`financial_rules.py`) ;
2. applique le mouvement au compte cash ou mobile money (créé au besoin) ;
3. écrit la transaction confirmée ;
4. écrit une entrée d'audit `transaction.create`.

Un rejeu avec la même clé renvoie `200` et l'écriture existante, sans doubler le solde.
Les types `internal_transfer` exigent `source_account` et `destination_account`
(`cash` ou `mobile_money`).

## Comptes financiers et rapprochement

| Méthode | Route | Description |
| --- | --- | --- |
| `GET` | `/api/financial-accounts` | Comptes avec solde enregistré, solde théorique et écart. |
| `POST` | `/api/financial-accounts` | Crée un compte (`account_type`: `cash` ou `mobile_money`, `opening_balance`, `name?`). |
| `GET` | `/api/financial-accounts/{id}` | Détail d'un compte. |
| `PATCH` | `/api/financial-accounts/{id}` | Met à jour nom/provider. |
| `GET` | `/api/financial-accounts/{id}/declarations` | Historique des soldes déclarés. |
| `POST` | `/api/financial-accounts/{id}/declarations` | Déclare un solde réel (`declared_balance`, `Idempotency-Key`). |
| `GET` | `/api/reconciliations` | Liste des clôtures quotidiennes. |
| `GET` | `/api/reconciliations/preview` | Aperçu (`account_id`, `close_date`). |
| `GET` | `/api/reconciliations/report` | Rapport de rapprochement sur une période. |
| `POST` | `/api/reconciliations` | Clôture un compte pour une date (`Idempotency-Key`). |
| `GET` | `/api/reconciliations/{id}` | Détail d'une clôture. |

## Clients et créances

| Méthode | Route | Description |
| --- | --- | --- |
| `GET` | `/api/customers` | Liste les clients (`search?` sur le nom, `limit`, `offset`). |
| `POST` | `/api/customers` | Crée un client (`name`, `phone_number?`). |
| `GET` | `/api/receivables` | Liste les créances (`status?`). |
| `GET` | `/api/receivables/{id}` | Détail d'une créance. |
| `POST` | `/api/receivables/{id}/repayments` | Encaissement partiel/total (`amount`, `payment_method`, `occurred_at?`, `Idempotency-Key`). |

Le remboursement ne peut jamais dépasser le reste dû ni solder une créance inexistante.

## Rapports, audit et analyses

| Méthode | Route | Description |
| --- | --- | --- |
| `GET` | `/api/reports/weekly-summary` | Synthèse hebdomadaire (`week_start?`). |
| `GET` | `/api/audit` | Journal d'audit filtrable (`action?`, `resource_type?`, `limit?`). |
| `POST` | `/api/ai/explain-reconciliation` | Analyse IA d'une clôture (`close_id`, `Idempotency-Key`). |
| `GET` | `/api/ai/analyses` | Historique des analyses (`limit?`). |
| `GET` | `/api/ai/analyses/{id}` | Analyse persistée avec son snapshot. |

L'IA explique les chiffres calculés par le backend ; elle ne valide jamais une
transaction et ne recalcule pas les soldes.

## Assistant et WhatsApp

| Méthode | Route | Description |
| --- | --- | --- |
| `POST` | `/api/simulate/whatsapp` | Message texte entrant simulé, authentifié (`from_number`, `text`). |
| `GET` | `/api/conversations` | Conversations du commerce (`limit`, `offset`). |
| `GET` | `/api/conversations/{id}` | Messages d'une conversation (`messages_limit`, 1 à 500, défaut 200). |
| `POST` | `/api/assistant/voice/turn` | Tour vocal authentifié : audio multipart + `Idempotency-Key`, renvoie transcription, réponse et confirmation éventuelle. |
| `GET` | `/api/pending-confirmations` | Confirmations en attente (`status`, `business_id`, `conversation_id`). |
| `GET` | `/api/pending-confirmations/{id}` | Détail d'une confirmation. |
| `POST` | `/api/pending-confirmations/{id}/confirm` | Confirme l'aperçu (`finance:write`), enregistre l'opération via le service de confirmation. |
| `POST` | `/api/pending-confirmations/{id}/cancel` | Annule l'aperçu sans aucune écriture financière. |
| `GET` | `/api/whatsapp/status` | État du canal, sans secret. |
| `POST` | `/api/whatsapp/link-code` | Code temporaire à usage unique pour lier un numéro. |
| `DELETE` | `/api/whatsapp/link` | Délie le numéro WhatsApp. |
| `GET` | `/webhooks/whatsapp` | Vérification Meta (`hub.mode`, `hub.verify_token`, `hub.challenge`). |
| `POST` | `/webhooks/whatsapp` | Réception signée (`X-Hub-Signature-256`), dédupliquée. |
| `GET` | `/webhook/whatsapp` | Même route, alias singulier (URL souvent saisie dans Meta). |
| `POST` | `/webhook/whatsapp` | Même route, alias singulier, signature et déduplication identiques. |
| `GET`/`POST` | `/api/webhooks/whatsapp`, `/api/webhook/whatsapp` | Variantes accessibles via le proxy Pages. |

Le webhook n'utilise pas le JWT : il vérifie la signature Meta avec
`WHATSAPP_APP_SECRET`, filtre le `phone_number_id` et déduplique par identifiant
d'événement. Sans configuration Meta complète, le canal reste `simulated`.

## Administration

Toutes les routes ci-dessous exigent une session administrateur et une permission `ADMIN_*`
dédiée ; les réponses ne contiennent aucun secret.

| Méthode | Route | Description |
| --- | --- | --- |
| `GET` | `/api/admin/ai-models` | Politique de modèles : catalogue vérifié, allowlist active, statut par capacité et provider configuré. Aucune clé n'est renvoyée. |
| `GET` | `/api/admin/ai-prices` | Tarifs versionnés publiés par modèle et par unité. |
| `PUT` | `/api/admin/ai-prices` | Publie une nouvelle version de tarifs (permission non délégable). |
| `GET` | `/api/admin/ai-quotas` | Quotas mensuels par commerce et par fonctionnalité. |
| `PATCH` | `/api/admin/ai-quotas` | Met à jour une limite de quota. |
| `GET` | `/api/admin/settings` | Réglages plateforme (maintenance, confidentialité, devise, fuseau, langue, CGU). |
| `PATCH` | `/api/admin/settings` | Met à jour les réglages ; les secrets d'infrastructure restent en variables d'environnement. |
| `GET` | `/api/admin/roles` | Rôles et permissions. |
| `PUT` | `/api/admin/roles/permissions` | Attribue des permissions. |

Un coût IA reste `unavailable` tant qu'aucun tarif n'est publié : aucune valeur n'est inventée.
