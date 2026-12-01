#!/usr/bin/env bash
set -euo pipefail

: "${CLIENTS_API_PASSWORD:?CLIENTS_API_PASSWORD is required}"
: "${ADMIN_API_PASSWORD:?ADMIN_API_PASSWORD is required}"
: "${DEVICES_API_PASSWORD:?DEVICES_API_PASSWORD is required}"

psql -X -q -v ON_ERROR_STOP=1 -d postgres \
    -v clients_api_password="$CLIENTS_API_PASSWORD" \
    -v admin_api_password="$ADMIN_API_PASSWORD" \
    -v devices_api_password="$DEVICES_API_PASSWORD" \
    -f /db/scripts/bootstrap.sql

bash /db/scripts/migrate.sh

if [ "${SEED_DATA:-false}" = "true" ]; then
    bash /db/scripts/seed.sh
fi

echo "database setup complete"
