# BizSense AI — Sauvegardes, restauration, monitoring, infrastructure

**Date :** 2026-12-09
**Statut :** **backup / monitoring production NON validés** ; test restauration temporaire vérifié.
**Production** non testée, non déployée, migration production interdite ; secrets production non lus / non modifiés.

## 1. Sauvegarde

### Outillage découvert

- `backend/scripts/backup_database.py` : dump PostgreSQL custom + SHA256 + `.sha256`, `--output-dir`, `--keep`, `--label`, timestamp, `status=ok`, `bytes`, `created_at`.
- `backend/scripts/verify_backup.py` : base vide + disjoint source / target + refus source==target + pg_restore + `sha256` + `alembic_version` + `_tables` + `_fingerprint`, `match`, `tables_compared`.
- `docs/BACKUP_AND_RESTORE.md`, `docs/PILOT_OPERATIONS_GUIDE`, `docs/BIZSENSE_P0_1...`.
- `.github/workflows/backup.yml` : schedule daily 03:00 UTC + dispatch ; `DATABASE_URL` secret required ; sans secret job inactif ; checksum `sha256sum -c` + `pg_restore --list`, catalogue TOC pas full restore ; artifact `.dump*`, retention 30 ; permissions `contents: read`.
- Backup **non chiffré** dans artifact GitHub si workflow utilisé. Offsite GitHub artifact **n'est pas garantie conservation entreprise**.
- Source repository `backups/`, `render.yaml`, `render.whatsapp-test.yaml`, Docker, `.github/workflows`.
- Roles/globals `pg_dumpall --globals-only`, secrets coffre, code tag, frontend rebuild, session Baileys backup session `sessionDatabaseUrl` + `WHATSAPP_SESSION...`, offsite.

### Condition `backup` bloquante

1. Destination **chiffrée hors site / hors GitHub / hors Render** non choisie.
2. Retention backup, snapshots, artifacts, secrets ; monitoring backup absente ; responsable backup + incident + runbook.
3. Restauration base réellement utilisée non testée.
4. Encryption key hors serveur, test recover key ; secret `DATABASE_URL`, `AUTH_SECRET_KEY`, IA, Meta, Baileys, Mobile Money, SMTP, PostgreSQL restore ; no production secret read.

## 2. Restauration vérifiée localement isolée

### Mission Finalization précédente

- PostgreSQL 18.7 temporaire local, source + cible vides `bizsense`, `bizsense_restore`.
- `alembic upgrade head` base test `0037_product_image_url`.
- `backup_database.py`, `verify_backup.py`, synthetic `users` + `businesses`.
- `sha256: ok`, `status=ok`, `tables_compared=45`, all match, `alembic_version`, lines counts + fingerprints.
- Cluster stoppé. Temporary dump not encrypted production artifact.
- CI says PostgreSQL 16 + backup client PostgreSQL 16 ; local test PG18 **ne remplace pas production PG16 / actual version**.

### Autre `verify_backup` check

- Restauration vide + checksum + contenu tables.

### Sauvegarde temp PR36

PR36 rebase migration renumber `0038_business_memory_facts`, `down_revision=0037_product_image_url`. Migration production non exécutée. `test_migrations_chain`, PR36 `test_business_memory`, `test_business_context`, diagnostic `59 passed`. Pas `alembic upgrade` PR36 sur base production.

## 3. Migration / versioning

- Branche actuelle `feat/ai-finalization`, migration head branche `0037_product_image_url`, no PR36.
- PR36 migration originale `0037_business_memory_facts`, collision `0037_product_image_url`.
- Temporary rebase PR36 renumber `0038`, down_revision `0037_product_image_url`.
- `test_migrations_chain` current `18 passed`, `test_migration_chain` non existe.
- CI workflow `alembic heads` must be one, `alembic upgrade head`, schema, tables, `ALEMBIC_HEAD`, PG16, full + concurrency. CI **non lancé** ici.
- `docs/BACKUP_AND_RESTORE`, `docs/DEPLOYMENT`, `docs/PRODUCTION...`, `docs/DEPLOYMENT_PROCEDURE`, `docs/RELEASE...`.
- Never overwrite all Render env vars ; render deploy not authorized ; backend Render production not redeployed.

## 4. Monitoring / observabilité / CI

### Code + tests

- `app/main.py`, observability, request IDs, logs redacted `_sanitize_description`, `audit_redaction`, `admin_pii`.
- `/health`, `/healthz`, `/`, backend production readiness `test_production_readiness`, `test_security_audit_regression`, `test_production_readiness`, `test_phase12b`, `test_admin`.
- `job_runs`, `notification_monitoring`, `notification_worker`, `notification_orchestrator`, recover stuck, retries, scheduled recaps.
- `notification_worker`, `render`, scheduled jobs.
- `test_production_readiness`, `test_security_audit_regression`, `test_migrations_chain`, `test_ai_budgets`, `test_admin_ai_usage`.
- CI `.github/workflows/ci.yml` backend + frontend + docker + pip-audit + npm audit ; not run.
- WA gateway health `/health`, `/healthz`, `/`, `ok`, `linked`, `state`, `enabled`, `pairingPhone`, `sessionBackup`, `pairingQr`.

### Tests ciblés

`test_production_readiness`, `test_security_audit_regression`, `test_migrations_chain` : **18 passed**. `test_production_readiness`, `test_security`, `test_migrations_chain`, backend full. `npm test` + `npm run build`; WA gateway `npm test` + typecheck.

### Monitoring pilote requis

- health endpoints live + readiness DB + migration version + WA `linked`, `state`, `sessionBackup`.
- logs `request_id`, `correlation_id`, `source_message_id`, `business_id`, feature, provider, model, cost, latency, error type, `AIBudgetExceeded`, `budget_exceeded`, confirmation `in_progress`, `outcome_unknown`.
- Pas contenu message / secret / personal data / prompts / audio / token.
- Backup freshness + checksum + restauration mensuelle + retention + disk + DB connections + `pg_dump` version server match + backup target inaccessible + job failed + offsite copy + monitoring absente alert.
- `AIUsage`, quotas, budgets, provider error, rate limits, latency, `render`, worker restart, notification retry, session backup.
- SLA / RPO / RTO non inventés.

### Statut externe

**Non vérifié** : secret GitHub `DATABASE_URL`, Render logs / metrics / alerts, Sentry, Grafana, `CI` actual run, CDN, production health, `render` deploy history, external backups, encrypted offsite, scheduled backup currently active, production database version, session backup.

## 5. Rollback / incident

Préparer avant pilote :

1. **Application rollback** version précédente commit + image + environnement + feature flag si disponible + render deploy manual.
2. **Migration rollback** alembic downgrade vs restore backup ; vérifier `downgrade`, `down_revision`, no destructive downgrade ; PR36 memory downgrade droppe table + perte mémoire documentée.
3. **Database restore** base vide + restore + verify + `alembic` + reconciliation + cut-over ; test sur base réellement utilisée.
4. **WhatsApp** pause bot + revoke invite + suspend notifications + session backup + event dedup replay risk + `outcome_unknown` no auto retry.
5. **Financier** pause new writes + stop bot + verify confirmation + reconciliation + reversal not delete + audit + backup + incident.
6. **Secrets** revoke / rotate responsable séparé, no secrets exposure.
7. **Consent** pause proactive + delete / correct memory if PR36 after retention review + inform.

## Conditions `READY FOR CLOSED PILOT`

Sauf aucune anomalie financière critique + aucune écriture non confirmée + aucune fuite, backup faible **bloque**. Requis : backup chiffré hors site + retention + monitoring + runbook + responsable + restauration base utilisée + migration test + production staging + backup restore production test.

**Verdict : `NOT READY` backup / monitoring production.**
