#!/usr/bin/env bash
# Prepare a fresh checkout (cloud thread or laptop) to run every DALA check, then report what is ready.
#
#   bash scripts/dala/bootstrap.sh
#
# Installs only what the repository's own requirement and lock files name. It needs no secret, calls no
# deployment, and changes nothing in the working tree. On Linux as root (the cloud container) it also
# installs the system libraries Playwright WebKit needs; set DALA_SKIP_SYSTEM_DEPS=1 to skip that.
# A failed step is reported and the script carries on, so the final report shows everything missing.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 2
step() { echo "[bootstrap] $*"; }

step "backend packages"
python3 -m pip install -q --disable-pip-version-check -r backend/requirements-dev.txt -r requirements-dev.txt ||
  step "WARNING: pip install failed"

step "frontend packages"
if [ frontend/node_modules/.package-lock.json -nt frontend/package-lock.json ]; then
  step "frontend/node_modules is up to date"
else
  (cd frontend && npm ci --no-audit --no-fund) || step "WARNING: npm ci failed"
fi

step "browsers (Chromium and Playwright WebKit)"
if [ "$(uname -s)" = Linux ] && [ "$(id -u)" = 0 ] && [ "${DALA_SKIP_SYSTEM_DEPS:-0}" != 1 ]; then
  (cd frontend && npx playwright install-deps webkit >/dev/null) || step "WARNING: WebKit system libraries not installed"
fi
(cd frontend && npx playwright install chromium webkit) || step "WARNING: browser download failed"

step "report"
exec python3 scripts/dala/check_environment.py "$@"
