#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
command -v docker >/dev/null || { echo 'Docker Engine is required.' >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo 'Docker daemon is not available.' >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo 'Docker Compose v2 is required.' >&2; exit 1; }
if [[ ! -e .env.docker-staging.local ]]; then
  umask 077
  python3 - <<'PY'
import secrets
names = ('LOCAL_STAGING_APP_PASSWORD', 'LOCAL_STAGING_ADMIN_PASSWORD',
         'LOCAL_STAGING_JWT_SECRET', 'LOCAL_STAGING_VAULT_SECRET')
with open('.env.docker-staging.local', 'x', encoding='ascii') as f:
    for name in names:
        f.write(f'{name}={secrets.token_hex(32)}\n')
PY
fi
docker compose --env-file .env.docker-staging.local -f docker-compose.local-staging.yml config --quiet
docker compose --env-file .env.docker-staging.local -f docker-compose.local-staging.yml up --build -d
echo 'Local staging: http://127.0.0.1:3100'
echo 'API readiness: http://127.0.0.1:8100/ready'
