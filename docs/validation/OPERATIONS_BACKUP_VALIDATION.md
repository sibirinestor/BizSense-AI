# Sauvegardes + restauration + monitoring + exploitation

**Date :** 2026-12-09
**Statut :** technical local test + repo inspection ; **production backup / monitoring / restore `NON VALIDÉ`.**

## Baseline

`docs/BIZSENSE_BACKUP_MONITORING_REPORT.md`, `docs/BACKUP_AND_RESTORE.md`, `docs/DEPLOYMENT.md`, `docs/DEPLOYMENT_PROCEDURE.md`, `docs/PRODUCTION...`. `docs/BIZSENSE_PREPILOT`.

Repo root `backups/`, `render.yaml`, `render.whatsapp-test`, `.github/workflows`, `.github/workflows/ci`, `.github/workflows/backup`, `docker-compose`. Backend scripts.

## Ce qui est prouvé localement

### `backup_database.py`

`pg_dump` custom `--format=custom`, `--no-owner`, `--no-privileges`, timestamped dump + `.sha256`, SHA256, `sha256sum`, `_output`, `--output-dir`, `--keep`, `--label`.

### `verify_backup.py`

- checksum.
- `pg_restore`.
- `alembic_version`, revision check.
- `_tables`, `_fingerprint`, `_normalize`, `_pg_env`.
- count + hash content per table + `match`.
- `tables_compared`.
- source / target safety disjoint + `_fail`, empty target + `clean`.
- refus source==target.

### Test exécuté `3280e13`

PostgreSQL 18.7 temp + PG18 `pg_dump`, isolated source + target `bizsense`, `bizsense_restore`. `alembic upgrade head`, synthetic `users`, `businesses`. `alembic_version=0037_product_image_url`. `tables_compared=45`, `match=true`, checksum + lines + content. `status=ok`. `users=1`, `businesses=1`. Source no production. Stop cluster.

**45 tables current** verified then. Print current `alembic` list `0037`. PR36 `0038_business_memory_facts` only temp + not merged + not applied.

**CI inspection** `.github/workflows/ci.yml` **PostgreSQL 16** + `pg_dump` client 16 + `pg_dump` server match + full + concurrency + `alembic`. CI backup `.github/workflows/backup.yml` client 16 + `pg_restore`.

**Production readiness + security + migration test run this session** `test_production_readiness`, `test_security_audit_regression`, `test_migrations_chain`, `test_phase12`, `test_phase13`, `test_ai`, `test_backup`.

---

# Sauvegarde GitHub + offsite + encrypted + retention

`backup.yml` actual schedule + `DATABASE_URL`. `artifact` `.dump*`, retention 30. But workflow **artifact non chiffré par ce script**, pas offsite chiffré garanti. GitHub artifact availability + retention not enterprise. **Offsite chiffré + retention + key recovery + monitoring not chosen.**

Proposer `age` + `gpg`, `s3`, `rclone`, `SFTP`, `S3`, `Azure`, `GCS`, `Cloudflare`, `Backblaze`, destination hors GitHub / Render. Encryption key hors serveur + recover. Checksum + `sha256`. Human choice required, no purchase.

**Roles/globals** `pg_dumpall --globals-only`, secrets coffre, env `AUTH_SECRET_KEY`, `RODIUM`, `AI`, `META`, `BAILEYS`, `MOBILE`, `SMTP`, `POSTGRES`, `DATABASE_URL`, `WHATSAPP`, `COOKIE`, `JWT`. `render` env `render.yaml` no overwrite.

**Autres données** `session`, `Baileys`, `WHATSAPP_SESSION`, `sessionDatabaseUrl`, `sessionBackup`, `messages`, `audio`, consent + retention + legal.

---

# Retention + RPO + RTO + SLA

**Not invented.** No RPO / RTO measured. Frequency scheduled backup daily 03 UTC `backup.yml`, but actual active + destination + success unknown. Pilot `docs/pilot` retention `à valider`. Retention proposal only if human.

# Monitoring

## Code présent

- `/health`, `/healthz`, `/`.
- `app/main`, `observability`, `request_id`, `correlation_id`.
- `job_runs`.
- `notification_monitoring`, `notification_orchestrator`, `notification_worker`, `recover`, `retry`.
- `Audit`, `Admin`, `logs`, `admin_supervision`.
- `_redact`, `_sanitize`, `audit_redaction`, `admin_pii`, `_mask`, `_safe`.
- `AIUsage`, `budget`, `provider`, `latency`.
- WA `/health`, `linked`, `state`, `sessionBackup`, `enabled`.
- `render`, `render monitoring`, `render logs`.
- `test_production`, `test_security`, `test_admin`.

**Logs interdits** content / secrets / tokens / passwords / `api_key`, audio / prompt / personal data, conversation.

**Monitoring conditions** backup failed + fresh + checksum + restauration + size + offsite + key + `DATABASE_URL`, `pg_dump` version + server match + disk + `job_runs`, `correlation`, `request`, `schedule`, `worker`, notification retry + error + provider + quota + `whatsapp linked`.

**Not verified** actual alerts + `render` + Sentry + Grafana + production `CI` + `CDN` + external.

---

# CI / CD + staging + migration + rollback

`.github/workflows/ci.yml`, backend + frontend + Docker + `pip-audit`, `npm audit`. CI **not run** + no push.

## Migration checks current

`alembic heads`, `alembic upgrade`, `_migrations`, `test_migrations_chain`, `test_migration_*`. Current head `0037_product_image_url`.

**No production migration**.

**Staging** separate environment + DB + secrets + `render` + `render whatsapp`, backup + restore + retention + consent + monitor + allowed model + `AI` + `WhatsApp` + web + WA + real + tests + smoke + rollback.

**Conditions staging** `DATABASE_URL`, `RENDER`, `RENDER_API`, `render` token hors dépôt, backup key, `CI`, `test`, env séparé, secrets not production.

## Rollback

- application version + commit + image.
- migration `downgrade` vs restore backup ; verify `down_revision` + `upgrade`.
- DB restore verified + verify + reconciliation + cut-over.
- `correct_transaction`, `reversal`, original retained ; no delete.
- financial pause + kill switch + confirmation + `_handle_turn`, no auto retry.
- proactive + WA pause + session restore + event replay + `outcome`.
- incident + consent + `forget`, `expired`.

## Conditions restore test base réellement utilisée

1. backup récent vérifié.
2. target restore disjoint + empty + permissions + roles + extensions + PG version.
3. Source + target no production overwrite.
4. Restore + `alembic` + `verify_backup`.
5. Financial + source reconciliation + `audit`.
6. Backup drill schedule + monitoring + retention + key + offsite + RPO/RTO.
7. PR36 `business_memory_facts` table included if future.

# Final condition pilote

Backup weakness **blocks**. Requirement no `READY FOR CLOSED PILOT` unless `backup`, `restore`, `monitoring`, `no anomaly`, `no unconfirmed`, `no leak`, etc. Current `NOT READY`.
