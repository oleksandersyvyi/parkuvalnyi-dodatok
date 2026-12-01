#!/usr/bin/env bash
set -euo pipefail

export PGOPTIONS="-c client_min_messages=warning"

: "${SEED_CLIENT_PASSWORD:?SEED_CLIENT_PASSWORD is required for seeding}"
: "${SEED_ADMIN_EMAIL:?SEED_ADMIN_EMAIL is required for seeding}"
: "${SEED_ADMIN_PASSWORD:?SEED_ADMIN_PASSWORD is required for seeding}"
: "${SEED_ENTRY_CAMERA_KEY:?SEED_ENTRY_CAMERA_KEY is required for seeding}"
: "${SEED_EXIT_CAMERA_KEY:?SEED_EXIT_CAMERA_KEY is required for seeding}"

for camera_key in "$SEED_ENTRY_CAMERA_KEY" "$SEED_EXIT_CAMERA_KEY"; do
    if [ "${#camera_key}" -lt 24 ]; then
        echo "camera keys must be at least 24 characters long" >&2
        exit 1
    fi
done

run_psql() {
    psql -X -q -v ON_ERROR_STOP=1 "$@"
}

seed_database() {
    local database="$1"
    local directory="$2"
    shift 2
    local file name applied

    run_psql -d "$database" -c "CREATE TABLE IF NOT EXISTS schema_seeds (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    run_psql -d "$database" -c "REVOKE ALL ON schema_seeds FROM PUBLIC"

    for file in "$directory"/seed/*.sql; do
        [ -e "$file" ] || continue
        name="$(basename "$file" .sql)"
        if [[ ! "$name" =~ ^[0-9]{3}_[a-z0-9_]+$ ]]; then
            echo "[$database] invalid seed name: $name" >&2
            exit 1
        fi
        applied="$(run_psql -d "$database" -tA -c "SELECT 1 FROM schema_seeds WHERE name = '$name'")"
        if [ -z "$applied" ]; then
            echo "[$database] seeding $name"
            run_psql -d "$database" --single-transaction "$@" -f "$file" -c "INSERT INTO schema_seeds (name) VALUES ('$name')"
        fi
    done
}

seed_database parking_clients /db/clients \
    -v client_password="$SEED_CLIENT_PASSWORD" \
    -v entry_camera_key="$SEED_ENTRY_CAMERA_KEY" \
    -v exit_camera_key="$SEED_EXIT_CAMERA_KEY"
seed_database parking_admins /db/admins -v admin_email="$SEED_ADMIN_EMAIL" -v admin_password="$SEED_ADMIN_PASSWORD"
