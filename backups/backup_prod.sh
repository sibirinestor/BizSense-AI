#!/usr/bin/env bash
# Sauvegarde quotidienne de la base de production BizSense.
#
# Enchaîne : pg_dump -> contrôle d'intégrité -> chiffrement AES-256 ->
# envoi vers Cloudflare R2 -> purge des archives de plus de KEEP_DAYS jours
# (locales et distantes).
#
# Configuration : backups/.prod.env (DATABASE_URL) et backups/.r2.env (R2_*).
# Journal : backups/logs/backup.log
set -euo pipefail

# Aucun fichier créé par ce script n'est lisible par le groupe ou les autres
# utilisateurs, y compris en cas d'échec au milieu du chiffrement.
umask 077

# cron démarre avec un PATH minimal : on force les emplacements usuels.
export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KEEP_DAYS="${KEEP_DAYS:-30}"
LOG_DIR="$HERE/logs"
LOG_FILE="$LOG_DIR/backup.log"
PYTHON="${PYTHON_BIN:-$HERE/.tools-venv/bin/python}"
PG_DUMP_BIN="${PG_DUMP_BIN:-pg_dump}"
PG_RESTORE_BIN="${PG_RESTORE_BIN:-pg_restore}"
GPG_BIN="${GPG_BIN:-gpg}"
# La passphrase ne doit jamais être stockée à côté des archives : un vol du
# répertoire de sauvegarde ne doit pas livrer la clé de déchiffrement.
PASSPHRASE_FILE="${BACKUP_PASSPHRASE_FILE:-${XDG_CONFIG_HOME:-$HOME/.config}/bizsense/backup-passphrase}"
MIN_BYTES=10000   # un dump de production vide pèserait bien moins que ça

mkdir -p "$LOG_DIR"
chmod 700 "$HERE" "$LOG_DIR"
chmod 600 "$LOG_FILE" 2>/dev/null || true

log() { printf '%s  %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" | tee -a "$LOG_FILE"; }
fail() { log "ERREUR: $*"; exit 1; }

# --- configuration ---------------------------------------------------------
for file in "$HERE/.prod.env" "$HERE/.r2.env" "$PASSPHRASE_FILE"; do
    [ -r "$file" ] || fail "fichier de configuration manquant ou illisible : $file"
done
case "$PASSPHRASE_FILE" in
    "$HERE"/*) fail "la passphrase ne doit pas être stockée dans le répertoire des sauvegardes" ;;
esac
set -a
# shellcheck disable=SC1091
. "$HERE/.prod.env"
set +a
[ -n "${DATABASE_URL:-}" ] || fail "DATABASE_URL absent de backups/.prod.env"

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BASE="bizsense-prod-$STAMP"
DUMP="$WORKDIR/$BASE.dump"
ENC="$WORKDIR/$BASE.dump.gpg"
FINAL_ENC="$HERE/$BASE.dump.gpg"
FINAL_SHA="$HERE/$BASE.dump.gpg.sha256"

# --- 1. dump ---------------------------------------------------------------
log "dump de la production vers $BASE.dump"
"$PG_DUMP_BIN" "$DATABASE_URL" \
    --format=custom --compress=9 --no-owner --no-privileges \
    --file="$DUMP" \
    >>"$LOG_FILE" 2>&1 || fail "pg_dump a échoué (base injoignable ou identifiants invalides)"

SIZE="$(stat -c%s "$DUMP")"
[ "$SIZE" -ge "$MIN_BYTES" ] || fail "dump suspect : $SIZE octets (< $MIN_BYTES)"

OBJECTS="$("$PG_RESTORE_BIN" --list "$DUMP" 2>/dev/null | grep -c '^[0-9]' || true)"
[ "${OBJECTS:-0}" -gt 30 ] || fail "dump incohérent : seulement ${OBJECTS:-0} objets listés par pg_restore"
log "dump OK : $SIZE octets, $OBJECTS objets"

# --- 2. chiffrement et vérification ---------------------------------------
"$GPG_BIN" --batch --yes --quiet --passphrase-file "$PASSPHRASE_FILE" \
    --symmetric --cipher-algo AES256 --output "$ENC" "$DUMP" \
    || fail "chiffrement gpg impossible"

# Vérifier que l'archive chiffrée est réellement déchiffrable et restaurable
# avant de supprimer le dump en clair et de publier l'archive.
VERIFY="$WORKDIR/$BASE.verify.dump"
"$GPG_BIN" --batch --quiet --passphrase-file "$PASSPHRASE_FILE" \
    --decrypt --output "$VERIFY" "$ENC" >>"$LOG_FILE" 2>&1 \
    || fail "déchiffrement de vérification impossible"
VERIFY_OBJECTS="$("$PG_RESTORE_BIN" --list "$VERIFY" 2>/dev/null | grep -c '^[0-9]' || true)"
[ "${VERIFY_OBJECTS:-0}" -gt 30 ] \
    || fail "archive chiffrée non restaurable : ${VERIFY_OBJECTS:-0} objets"
rm -f "$VERIFY"

mv "$ENC" "$FINAL_ENC"
chmod 600 "$FINAL_ENC"
sha256sum "$FINAL_ENC" > "$FINAL_SHA"
chmod 600 "$FINAL_SHA"
rm -f "$DUMP"
log "chiffré et vérifié : $(stat -c%s "$FINAL_ENC") octets"

# --- 3. envoi vers R2 ------------------------------------------------------
"$PYTHON" "$HERE/upload_r2.py" "$FINAL_ENC" "$FINAL_SHA" >>"$LOG_FILE" 2>&1 \
    || fail "envoi vers R2 impossible (voir $LOG_FILE)"

# --- 4. purge --------------------------------------------------------------
find "$HERE" -maxdepth 1 -type f -name 'bizsense-prod-*' -mtime "+$KEEP_DAYS" -print -delete \
    | sed 's/^/purge locale: /' >>"$LOG_FILE"

"$PYTHON" "$HERE/upload_r2.py" --prune-days "$KEEP_DAYS" >>"$LOG_FILE" 2>&1 \
    || fail "purge distante impossible"

log "sauvegarde terminée: $BASE"
