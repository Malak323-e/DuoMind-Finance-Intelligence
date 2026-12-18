#!/usr/bin/env bash
# Build only. No DNS, firewall, OCI, service startup or privileged operations.
set -euo pipefail
cd "$(dirname "$0")/.."
domain=${1:-}
if [[ ! "$domain" =~ ^[a-z0-9][a-z0-9-]{0,60}[a-z0-9]\.duckdns\.org$ ]]; then
  echo 'Usage: bash deploy/prepare.sh votre-nom.duckdns.org' >&2
  exit 2
fi
if [[ $(uname -s) != Linux || $(uname -m) != aarch64 ]]; then
  echo 'Target must be Linux ARM64' >&2
  exit 3
fi
if [[ $(id -un) != duomind || $PWD != /opt/duomind ]]; then
  echo 'Run as duomind inside /opt/duomind' >&2
  exit 4
fi
umask 027
export PYTHONDONTWRITEBYTECODE=1 NEXT_TELEMETRY_DISABLED=1
export NEXT_PUBLIC_API_URL="https://$domain"
export DUOMIND_PROFILE=public DUOMIND_CORPUS_MODE=frozen
export DUOMIND_ALLOWED_ORIGINS="$NEXT_PUBLIC_API_URL" DUOMIND_FINANCIAL_WRITING=python
unset GROQ_API_KEY SEC_USER_AGENT
for file in .env backend/.env frontend/.env*; do
  if [[ -f "$file" && "$file" != *.example ]]; then echo "Unexpected environment file $file" >&2; exit 1; fi
done
python3.12 - <<'PY'
import sqlite3,sys
assert sys.version_info[:2]==(3,12)
sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE probe USING fts5(body)")
PY
node -e 'if(process.arch!=="arm64" || process.version.split(".")[0]!=="v22") process.exit(1)'
python3.12 scripts/corpus.py
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install --only-binary=:all: -r backend/requirements.txt
backend/.venv/bin/python -m pip check
(cd backend && .venv/bin/python -c 'from main import app; assert app.openapi_url is None')
python3.12 -m venv .venv-mcp
.venv-mcp/bin/python -m pip install --only-binary=:all: -r validation-54.23/arm64-requirements-mcp.txt
.venv-mcp/bin/python -m pip check
(cd frontend && npm ci --no-audit --no-fund && npm run build)
mkdir -p backend/.cache/duomind_xbrl
printf 'DUOMIND_ALLOWED_ORIGINS=https://%s\n' "$domain" > deploy/origin.env
# Configure the proxy files only after a successful build.
for template in http https; do
  sed "s/DOMAIN_NAME/$domain/g" "deploy/$template.nginx" > "deploy/$template.conf"
done
echo 'Build complete. No services started.'
