# Super Admin BizSense AI — Fonctionnalités

Inventaire fondé sur le code réel (branche `fix/backup-script-versioning`, audit + implémentation additifs).

Légende : **Implémenté** / **Partiel** / **Non implémenté** / **Bloqué (décision produit ou dépendance)**.

## 1. Tableau de bord
- **Implémenté** : KPI existants (commerçants, commerces, transactions, conversations, activité 7j, statuts, signaux). Endpoint enrichi `GET /api/admin/superadmin/overview?days=` (comparaisons période/précédent, nouveaux/actifs sur période, volume confirmé, plans actifs, alertes dérivées des incidents réels, activité récente audit+inscriptions).
- **Implémenté (UI)** : filtre période + carte « Vue d’ensemble (période) » sur le dashboard, export CSV agrégats (bouton, permission `admin:report:read`).
- **Partiel** : revenus d’abonnement / coûts WhatsApp facturés affichés comme `not_configured` (aucune source réelle). Coûts IA renvoyés vers le module Supervision IA (données mesurées existantes).

## 2. Gestion des utilisateurs
- **Implémenté** : liste/recherche/filtres/pagination, détail, suspension/réactivation avec motif, audit, masquage PII, révélation téléphone motifée+auditée (`admin:pii:phone:read`, non délégable).
- **Implémenté (additif)** : `POST /api/admin/superadmin/merchants/{user_id}/revoke-sessions` (motif obligatoire, incrémente versions de jeton, audité).
- **Partiel** : historique connexions côté UI détaillé limité aux événements d’audit existants ; pas de « reset password » admin direct (flux marchand existant séparé).

## 3. Gestion des entreprises
- **Implémenté** : liste/recherche/pagination, détail existant, endpoint détail consolidé `GET /api/admin/superadmin/businesses/{business_id}` (général, owner masqué, activité, abonnements, note IA/WhatsApp, historique audit). Aucune modification de transaction financière.
- **Partiel** : UI onglets dédiée par entreprise non ajoutée (endpoint prêt) ; duplication/fusion/notes internes non implémentées.

## 4. Abonnements
- **Implémenté** : modèles `SubscriptionPlan` + `BusinessSubscription` (migration 0038), API `GET/POST/PATCH /api/admin/superadmin/plans`, `GET/POST /api/admin/superadmin/subscriptions` (pagination), motif obligatoire pour assignation, sources `manual|trial|comp` uniquement, audit des créations/mises à jour/assignations. UI `/espace-pilotage/subscriptions`.
- **Partiel** : suspension/upgrade/downgrade via nouvelle assignation (pas de workflow de changement automatique). Expiration calculée à l’assignation ; pas de job d’expiration automatique.

## 5. Facturation & paiements
- **Implémenté (honnête)** : `GET /api/admin/superadmin/billing` + page Facturation. Affiche `provider_configured=false`, compteurs d’abonnements assignés, montant assigné actifs (pas un encaissement). Aucun paiement simulé.
- **Bloqué** : prestataire de paiement absent du code (aucun Stripe/checkout/webhook). Paiements réels, factures PDF, relances, webhooks signés = décision produit + intégration.

## 6. Supervision IA
- **Implémenté (existant, non modifié)** : dashboard IA, usage, quotas, budgets, readiness, coûts estimés/réels, maintenance/réconciliation, ledger. Modèles principaux conservés (Claude Haiku 5.5 principal, Gemini 3.8 Flash secondaire) dans les réglages existants.
- **Partiel** : coût par utilisateur/entreprise agrégé disponible via filtres IA existants (`merchant_id`) ; la page entreprise renvoie vers Supervision IA (pas de double calcul inventé).

## 7. Supervision WhatsApp
- **Implémenté (existant)** : statut intégration, conversations (accès motifé), messages, santé webhook/provider. UI existante.
- **Partiel** : file d’attente/temps de réponse moyens non instrumentés comme métriques dédiées ; coûts WhatsApp non ingérés.

## 8. Gestion système
- **Implémenté (existant)** : health/readiness, monitoring, intégrations, jobs background visibles. Pas de changement des routes sensibles.
- **Partiel** : redémarrage/maintenance depuis UI non exposé (action dangereuse ; maintenance flag existant en settings).

## 9. Audit & sécurité
- **Implémenté** : journal d’audit consultable/filtrable, export, redaction, audit des refus RBAC, `GET /api/admin/security/summary`, page Sécurité, MFA admin, cookies HttpOnly+CSRF, sessions révocables.
- **Partiel** : blocage IP/gestion sessions avancée globale non exposé (rate limiting déjà présent côté auth) ; alertes sécurité email/Slack non branchées.

## 10. Support admin
- **Implémenté (existant)** : tickets support, commentaires, statuts/priorités, notes via audit. Permission `admin:support:manage` ajoutée (support).
- **Partiel** : prise de contrôle de compte non implémentée (sensible) ; SLA/notifications non configurés.

## 11. Contenu / configuration
- **Implémenté** : paramètres plateforme (`PlatformSetting`) existants ; annonces `PlatformAnnouncement` + API + UI (draft/published/archived, stockage local, aucun envoi externe).
- **Partiel** : pages d’aide/FAQ/versioning éditorial non ajoutés ; publication = état local.

## 12. Rôles & permissions
- **Implémenté** : RBAC backend (`require_admin_permission`), rôles `super_admin|admin|support`, overrides délégables, permissions sensibles non délégables (incl. subscription_write/content_write). UI rôles existante.
- **Implémenté** : nouvelles permissions ajoutées au catalogue/labels/nav.

## 13. Rapports / exports
- **Implémenté** : export CSV backend `GET /api/admin/superadmin/exports/report.csv?days=` (agrégats uniquement, sans PII, audité) ; export CSV client existant sur Rapports.
- **Partiel** : PDF/XLSX non implémentés (pas de dépendance). Planification d’envoi non implémentée.

## 14. Recherche globale
- **Implémenté** : `GET /api/admin/search?q=` (permission-aware : marchands/commerces/transactions/tickets/audits selon permissions). Champ de recherche dans le header admin.
- **Partiel** : pas de page résultats dédiée ; pas de recherche messages WhatsApp (donnée sensible, accès motifé existant séparément).

## 15. Notifications / alertes
- **Implémenté** : alertes dérivées de signaux réels sur l’overview (incidents) ; incidents/monitoring existants.
- **Partiel** : centre de notifications admin persistant, webhooks Slack/email non branchés.

## 16. Paramètres avancés
- **Implémenté** : page paramètres existante (clés autorisées, MFA, secrets masqués côté API). Feature flags limites via budgets IA/plans.
- **Partiel** : maintenance mode déjà en clé de setting ; pas de switch global d’infrastructure.

## 17. Mobile / UX / UI
- **Implémenté** : réutilisation du shell/composants admin existants (responsive, sidebar, tables, états vides/erreur/skeleton). Pas de redesign global risqué.
- **Partiel** : actions rapides contextuelles et vue mobile spécifique non enrichies au-delà de l’existant.

## 18. Qualité / tests
- **Implémenté** : tests backend superadmin ajoutés (`test_admin_superadmin.py`) + régression suites admin existantes ciblées. Tests front admin existants passent après adaptation navigation.
- **Partiel** : pas de tests E2E navigateur ajoutés (coût/lourdeur) ; couverture centrée sur contrôles d’accès et contrats API.
