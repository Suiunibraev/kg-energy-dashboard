#!/usr/bin/env bash
# One command for local development: FastAPI on :8000 and Next.js on :3000.
#   ./scripts/dev.sh        (or: npm run dev / make dev from the repo root)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ ! -d "$ROOT/frontend/node_modules" ]; then
  (cd "$ROOT/frontend" && npm install)
fi
python -c "import fastapi, uvicorn" 2>/dev/null || pip install -r "$ROOT/backend/requirements-dev.txt"

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

(cd "$ROOT/backend" && uvicorn app.main:app --reload --port 8000 --reload-dir app --reload-dir ../energy_dashboard) &
(cd "$ROOT/frontend" && BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8000}" npm run dev) &
echo "Web: http://localhost:3000   API docs: http://localhost:8000/docs   Legacy Streamlit: streamlit run app.py"
wait
