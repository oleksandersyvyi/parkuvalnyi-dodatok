#!/usr/bin/env bash
set -euo pipefail

export PGOPTIONS="-c client_min_messages=warning"

run_psql() {
    psql -X -q -v ON_ERROR_STOP=1 "$@"
}

migrate_database() {
    local database="$1"
    local directory="$2"
    local file version applied

    run_psql -d "$database" -c "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"

    for file in "$directory"/migrations/*.sql; do
        [ -e "$file" ] || continue
        version="$(basename "$file" .sql)"
        if [[ ! "$version" =~ ^[0-9]{3}_[a-z0-9_]+$ ]]; then
            echo "[$database] invalid migration name: $version" >&2
            exit 1
        fi
        applied="$(run_psql -d "$database" -tA -c "SELECT 1 FROM schema_migrations WHERE version = '$version'")"
        if [ -z "$applied" ]; then
            echo "[$database] applying $version"
            run_psql -d "$database" --single-transaction -f "$file" -c "INSERT INTO schema_migrations (version) VALUES ('$version')"
        fi
    done

    run_psql -d "$database" --single-transaction -f "$directory/grants.sql"
    echo "[$database] up to date"
}

migrate_database parking_clients /db/clients
migrate_database parking_admins /db/admins
