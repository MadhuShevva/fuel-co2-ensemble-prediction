#!/usr/bin/env bash
# Start the whole app on this computer: API on :8000 and web app on :5173.
# Development sign-in only (any name works). Nothing leaves your machine.
# Stop with Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "ERROR: $1" >&2; exit 1; }

command -v python >/dev/null || fail "python not found. Activate your virtual environment first (source .venv/bin/activate)."
command -v node >/dev/null   || fail "node not found. Install Node 20 or newer (brew install node)."
PYTHONPATH=src:backend python -c "import fastapi, uvicorn, fuelco2, fuelco2_api" 2>/dev/null \
  || fail "Python packages missing. Run: pip install -e \".[explain,stage2]\""
[ -f Models/serving/manifest.json ] \
  || fail "Models/serving/ is missing. The trained model files are not in git; copy the Models/serving folder from where you trained them."
[ -d frontend/node_modules ] || (cd frontend && npm install)

export FUELCO2_DATA_DIR="${FUELCO2_DATA_DIR:-$PWD/.local-data}"
mkdir -p "$FUELCO2_DATA_DIR"
export AUTH_MODE=dev PYTHONPATH=src:backend

python -m uvicorn fuelco2_api.app:app_factory --factory --port 8000 --log-level warning &
API=$!
(cd frontend && npx vite --port 5173 --strictPort) &
WEB=$!
trap 'kill $API $WEB 2>/dev/null || true' EXIT INT TERM

for i in $(seq 1 60); do
  curl -fsS http://localhost:8000/api/v1/sample >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS http://localhost:8000/api/v1/sample >/dev/null 2>&1 || fail "The API did not start. Run: make api, to see the error."

echo
echo "  Ready.  Open  http://localhost:5173"
echo "  Your data is kept in $FUELCO2_DATA_DIR  (delete the folder to start fresh)"
echo "  Ctrl+C stops everything."
echo
wait
