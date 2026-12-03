#!/usr/bin/env bash
# Lance les parcours navigateur sur une pile locale isolée :
# fixture SQLite jetable + API FastAPI (8011) + Vite (5180).
# Aucune donnée réelle, aucun service externe.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-/home/nestor/.venv-nexa/bin/python}"
API_PORT="${E2E_API_PORT:-8011}"
WEB_PORT="${E2E_WEB_PORT:-5180}"
DB_PATH="${E2E_DB_PATH:-/dev/shm/e2e_biz.db}"
API="http://127.0.0.1:${API_PORT}"
WEB="http://127.0.0.1:${WEB_PORT}"

# Libère les ports de test : seuls les processus qui écoutent sur CES ports
# (pile E2E précédente) sont arrêtés. Aucun autre service n'est touché.
for port in "$API_PORT" "$WEB_PORT"; do
  pids=$(ss -ltnp 2>/dev/null | awk -v p=":$port" '$4 ~ p {match($0, /pid=[0-9]+/); if (RSTART) print substr($0, RSTART + 4, RLENGTH - 4)}')
  if [ -n "$pids" ]; then kill $pids 2>/dev/null || true; sleep 1; fi
done

"$ROOT/e2e/prepare-fixture.sh" >/dev/null

cd "$ROOT/backend"
DATABASE_URL="sqlite:///${DB_PATH}" APP_ENV=development DB_AUTO_MIGRATE=false \
  CORS_ORIGINS="${WEB},http://localhost:${WEB_PORT}" \
  TRANSCRIPTION_PROVIDER=simulated \
  TRANSCRIPTION_SIMULATED_TEXT="J'ai payé 5000 FCFA de transport en espèces." \
  "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" \
  >/tmp/e2e-api.log 2>&1 &
API_PID=$!

cd "$ROOT"
VITE_API_BASE_URL="$API" npx vite --host 127.0.0.1 --port "$WEB_PORT" --strictPort \
  >/tmp/e2e-web.log 2>&1 &
WEB_PID=$!

cleanup() {
  kill "$API_PID" "$WEB_PID" 2>/dev/null || true
  wait "$API_PID" "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 40); do
  if curl -sf "$API/health" >/dev/null && curl -sf "$WEB/" >/dev/null; then break; fi
  sleep 0.5
done

E2E_BASE_URL="$WEB" node "$ROOT/e2e/pilot-e2e.mjs"
