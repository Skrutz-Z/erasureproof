#!/usr/bin/env sh
# Set up if needed, then start ErasureProof at http://127.0.0.1:8000
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -e "./backend"
if [ ! -f frontend/dist/index.html ]; then
  (cd frontend && npm ci && npm run build)
fi
echo "ErasureProof is starting at http://127.0.0.1:8000 (Ctrl+C to stop)"
exec .venv/bin/erasureproof serve
