# Super Admin BizSense — Architecture (audit réel)

## Périmètre audité
- Backend: FastAPI (`backend/app/api/routes/admin_*.py`, services `backend/app/services/admin_*`).
- Frontend: React/Vite (`src/admin/*`), router base configurable (`VITE_ADMIN_BASE_PATH`, défaut `/espace-pilotage`).
- Auth admin: login séparé (`/api/admin/auth/*`), cookie HttpOnly + CSRF, jeton admin non partagé avec l'espace marchand, MFA TOTP optionnelle puis obligatoire selon l'enrôlement, version de session (`admin_token_version`).
- RBAC: `backend/app/core/rbac.py` + overrides DB (`role_permission_overrides`) uniquement pour permissions admin délégables. Permissions non délégables: `ADMIN_ROLE_MANAGE`, `ADMIN_SETTINGS_WRITE`, `ADMIN_PII_PHONE_READ`, `ADMIN_CONVERSATION_READ`.
- Audit: `record_audit` écrit dans `audit_logs` (métadonnées redactées). Les actions sensibles (statut marchand, lecture PII, lecture conversation, paramètres, quotas IA) sont journalisées.
- Données: PostgreSQL/SQLite via SQLAlchemy. Aucune donnée de facturation/abonnement prestataire n'existe dans le schéma (`no subscription/stripe/payment model` trouvé).

## Modules existants (réels)
- Vue générale: `/api/admin/dashboard` (agrégats réels marchands/transactions/erreurs 24h/séries 7j).
- Commerçants: liste/détail/statut/sécurité/admin-actions/lecture téléphone masquée + révélation auditée.
- Entreprises: liste/détail, compteur transactions, identités WhatsApp masquées.
- Transactions: liste/détail (lecture seule, pas de mutation financière).
- IA: analytics, usage, quotas, budgets, prix, readiness, coût réel rapproché, réconciliation maintenance (SUPER_ADMIN write).
- WhatsApp: statut/config masquée, conversations listées, lecture conversation auditée + motif.
- Intégrations/Monitoring: états réels (`configured/not_configured/available/configured_unverified/unavailable`), monitoring DB+schema sans métriques inventées.
- Audit logs: liste filtrable/paginée.
- Rôles: comptes admin/support, overrides délégables, révocation sessions, refus création/promotion SUPER_ADMIN via API.
- Paramètres: clés autorisées non secrètes (`platform_settings`) lues au runtime.
- Support: tickets/commentaires.

## Lacunes adressées par ce lot
- Overview enrichi (comparaisons de période réelles, activité récente, alertes déduites des signaux existants; revenus/coûts abonnement = non configuré car aucun prestataire).
- Recherche globale backend permission-aware (users/businesses/transactions/tickets/audit) sans exposition de secrets/PII.
- Gestion abonnements/offres configurable (plans stockés en DB, pas de paiement simulé). Facturation: état honnête "non configuré" + rapports revenus abonnements = 0 réel.
- Centre contenu (annonces/bannières/maintenance message) via paramètres/notifications internes; pas d'envoi externe sans confirmation.
- Exports CSV backend permissionnés (agrégats, sans PII).
- Vue entreprise détaillée (onglets) et navigation/recherche UI.
- Documentation permissions/API/sécurité/roadmap/rapport de tests.
