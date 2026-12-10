# SUPERADMIN — Plan de bascule (cutover) et pré-déploiement

**Date :** 2026-12-10 · Ne rien déclencher de ce plan sans validation humaine.

## 1. Séparation des lots (bloquant — avant toute fusion)

Le working tree actuel mélange **trois lots non commités** sur `HEAD ea61d20`. Ils doivent être commités séparément, dans cet ordre de revue :

| Lot | Contenu | Revue |
|---|---|---|
| **A — Super Admin** | migration 0038, `admin_extra.py`, `rbac.py` (nouvelles permissions), `admin_superadmin.py`, `admin_platform.py`, `admin_platform_service.py`, frontend admin (`AdminSubscriptions/Billing/Content/Security/GlobalSearch`, nav/routes/permissions), docs `SUPERADMIN_*`, tests `test_admin_superadmin*.py` | Cet audit |
| **B — IA / conversation / landing** | `sale_extraction.py`, `ai_gateway/*`, `ai_usage_service.py`, `conversation_*`, `answer_composer.py`, `business_intelligence_service.py`, `transaction_extraction.py`, `Landing.jsx`, `landing.css`, `index.html`, `.env.example`, tests IA associés | Revue dédiée (routage IA **inchangé** par cet audit : Haiku 5.5 principal / Gemini 3.8 Flash secondaire — aucun de ces fichiers n'a été modifié ici) |
| **C — à exclure ou committer à part** | `craft.json`, `public/media/Image collée*.png`, `src/pages/landing/`, tests/audits non suivis (`test_ai_finalization_hardening.py`, `test_audit_whatsapp_20261206.py`, `test_mission13_*.py`, `audit_mission13_runtime.py`) | Décision auteur |

**Aucun fichier backup n'est modifié dans le diff** (`git diff --name-only HEAD | grep -i backup` → vide) : le nom de branche `fix/backup-script-versioning` ne correspond à aucun changement de sauvegarde de ce lot. `backend/scripts/backup_database.py` et `verify_backup.py` existent et sont inchangés.

## 2. Bascule double source plans/annonces (détail dans `SUPERADMIN_SUBSCRIPTION_AUDIT.md`)

1. Geler les écritures JSON (`PUT /subscriptions/plans`, `PUT /content/announcements`) côté UI dès la fusion du lot A (les endpoints restent, en lecture).
2. Exécuter la migration de données JSON→tables en staging ; vérifier les compteurs.
3. Brancher l'entitlement marchand sur `business_subscriptions` **avant** tout retrait (aujourd'hui aucun consommateur marchand ne lit ni l'une ni l'autre source).
4. Passer les PUT JSON en lecture seule (410), observer ≥ 1 cycle d'exploitation, puis retirer `billing.plans` / `content.announcements` des settings.
5. Décider (produit) l'unicité de l'abonnement actif et le job d'expiration/renouvellement.

## 3. Checklist pré-déploiement

- [ ] Séparer les lots A/B/C (ci-dessus) et obtenir une revue humaine signée du diff complet.
- [ ] Rejouer `alembic upgrade head` sur un clone staging PostgreSQL (preuve : `SUPERADMIN_POSTGRES_VALIDATION.md`).
- [ ] Passer la suite hardening complète sur PostgreSQL (`BIZ_TEST_USE_POSTGRES=1`, `BIZSENSE_TEST_POSTGRES_URL=...`) — non exécutée dans cet audit (limite §5.2 du doc Postgres).
- [ ] Suite backend complète verte sur le lot A isolé (voir rapport final : résultats exacts).
- [ ] Aucune variable de secret modifiée ; `.env.example` du lot B relu séparément.
- [ ] Activer la facturation réelle uniquement via un prestataire branché (webhooks signés) ; jusque-là `provider_configured=false` doit rester affiché tel quel.
- [ ] Annonces : vérifier après fusion qu'aucun canal d'envoi n'est branché sur `platform_announcements` (aujourd'hui : stockage seul).
- [ ] Arrêter et supprimer l'instance PostgreSQL jetable `/tmp/pg_superadmin_test` de l'audit.

## 4. Rollback

- Code : revert du lot A (additif : routes/modèles/permissions nouvelles, aucun endpoint existant modifié dans son contrat).
- Données : `alembic downgrade 0037_ai_pricing_units` (drop des 3 tables, prouvé en jetable). Les plans JSON legacy n'ont jamais été touchés par 0038 et restent la source de repli tant que l'étape 4 du §2 n'est pas franchie.

## 5. Risques résiduels acceptés (avec limites)

| Risque | Sévérité | Traitement |
|---|---|---|
| Double source plans/annonces pendant la transition | Moyenne (confusion opérateur, pas de fuite) | Plan §2 |
| Deux abonnements actifs par entreprise possibles | Moyenne (ambiguïté « abonnement courant ») | Décision produit |
| Pas d'expiration automatique | Faible (statuts déclaratifs) | Job futur |
| Recherche globale sans rate limiting dédié | Faible (auth admin+MFA) | Durcir si surface croît |
| Instance PG jetable non nettoyée localement | Négligeable (hors produit) | §3, dernière case |
