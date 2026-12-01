# BizSense AI — Checklist de préproduction

État au 2026-11-29. Chaque case cochée correspond à une vérification réellement
exécutée sur cet environnement (voir `docs/RAPPORT_FINAL_STABILISATION_BIZSENSE_AI.md`).
Les cases vides sont **à faire** : elles exigent des identifiants, un environnement
managé ou une décision de l'équipe.

Légende : `[x]` vérifié ici · `[ ]` à faire · `[~]` partiel / dépend d'un externe.

---

## 1. Configuration

- [x] Variables d'environnement documentées (`backend/.env.example`, `.env.example`).
- [x]`APP_ENV`, `DATABASE_URL`, `CORS_ORIGINS` lues par `app/core/config.py`.
- [x] CORS : refus d'un `*` ou d'une liste vide quand `APP_ENV=production`
      (`validate_runtime_security`).
- [~] Secret d'authentification : généré en développement, **obligatoire** en production.
- [ ] URL backend / frontend de préproduction figées et vérifiées par un déploiement réel.
- [ ] Gestion des secrets par le fournisseur (Render/Neon) — non testée ici.
- [~] Fournisseur IA : `FINANCIAL_ANALYSIS_PROVIDER=none` par défaut ; aucune clé réelle testée.
- [~] WhatsApp : `WHATSAPP_PROVIDER=simulated` par défaut ; aucun compte Meta testé.
- [~] Audio : `TRANSCRIPTION_PROVIDER=none` par défaut ; aucun fournisseur réel testé.
- [ ] Cookies `httpOnly` à la place du jeton en `localStorage` (amélioration P2).

## 2. Base de données

- [x] Chaîne Alembic complète `0001 → 0025` vérifiée sur **PostgreSQL 16** vierge.
- [x] Downgrade puis upgrade de `0023`, `0024`, `0025` vérifiés.
- [x] Contraintes d'intégrité : unicité `(business_id, account_type)`,
      clé étrangère `reversal_of_id`, journal d'audit non modifiable.
- [x] Migrations tolérantes aux bases partielles/historiques (garde d'existence).
- [~] Index : couverts par les migrations existantes ; aucun audit d'index dédié.
- [x] Isolation multi-tenant vérifiée par tests API (`business_id` contrôlé côté serveur).
- [x] Sauvegarde réelle + restauration dans une base isolée : 30 tables comparées, identiques.
- [x] Révision Alembic restaurée avec le contenu (`0025_admin_mfa`).
- [ ] Sauvegarde chiffrée (`gpg`) et rotation vérifiées **sur la vraie production**.
- [ ] Politique de rétention validée par le responsable produit.

## 3. Application

- [x] Suite backend complète : **700 réussis, 1 ignoré, code de sortie 0**.
- [x] Suite frontend : **173 réussis, 0 échec**.
- [x] Build de production Vite réussi (`npm run build`).
- [x] Parcours navigateur réels : **12/12** (commerçant + Super Admin, 390/768/1440 px).
- [x] Tests PostgreSQL de concurrence : **11/11** sur PostgreSQL 16 réel.
- [x] Tests d'isolation multi-tenant côté API (`test_security_audit_regression.py`).
- [x] Mesures de performance réelles (p50/p95/p99) sur PostgreSQL.
- [x] Aucune erreur 5xx observée pendant les parcours E2E.
- [ ] Test de charge au-delà de 25 clients simultanés (ressources de la machine limitées).
- [ ] Test de bascule/rétablissement sur une panne PostgreSQL réelle (managée).

## 4. Exploitation

- [x] Procédure de migration (`scripts/migrate.py`, `alembic upgrade head`).
- [x] Sonde de vie `/health` et de disponibilité `/health/ready` (vérifie base, schéma,
      secret d'auth, WhatsApp, IA, e-mail, URL frontend).
- [x] Script de sauvegarde vérifiable (`scripts/backup_database.py`, SHA-256).
- [x] Script de restauration vérifiée (`scripts/verify_backup.py`, comparaison ligne à ligne).
- [~] Procédure de déploiement : `render.yaml` + `Dockerfile` présents, **non exécutés ici**.
- [~] Procédure de rollback : downgrade Alembic testé ; rollback applicatif non testé.
- [ ] Correlation ID / journal structuré : **absent** du middleware (amélioration P3).
- [ ] Alerting (erreurs, latence, saturation) : non configuré.
- [ ] Runbook d'incident : à rédiger avec l'exploitant.

## 5. Avant d'ouvrir aux commerçants

- [ ] Compte Meta WhatsApp Business validé, webhook public en HTTPS vérifié.
- [ ] Un aller-retour WhatsApp réel (texte + vocal + confirmation) exécuté.
- [ ] Fournisseur IA réel branché et vérifié sur des questions de vérité terrain.
- [ ] Traductions relues par un locuteur natif (Mina / Éwé) si annoncées.
- [ ] Consentement et politique de confidentialité validés juridiquement.
- [ ] Formation courte des commerçants pilotes et support joignable.
