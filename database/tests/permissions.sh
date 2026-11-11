#!/usr/bin/env bash
set -uo pipefail

passed=0
failed=0

run_as() {
    local role="$1" database="$2" sql="$3" password=""
    case "$role" in
        clients_api) password="$CLIENTS_API_PASSWORD" ;;
        admin_api) password="$ADMIN_API_PASSWORD" ;;
    esac
    PGPASSWORD="$password" psql -X -q -h 127.0.0.1 -U "$role" -d "$database" -v ON_ERROR_STOP=1 \
        -c "BEGIN" -c "$sql" -c "ROLLBACK" 2>&1 >/dev/null
}

allowed() {
    local label="$1" output
    shift
    if output="$(run_as "$@")"; then
        echo "ok: $label"
        passed=$((passed + 1))
    else
        echo "fail: $label (unexpected error: ${output//$'\n'/ })"
        failed=$((failed + 1))
    fi
}

denied() {
    local label="$1" output
    shift
    if output="$(run_as "$@")"; then
        echo "fail: $label (statement succeeded)"
        failed=$((failed + 1))
    elif [[ "$output" == *"permission denied"* ]]; then
        echo "ok: $label"
        passed=$((passed + 1))
    else
        echo "fail: $label (unexpected error: ${output//$'\n'/ })"
        failed=$((failed + 1))
    fi
}

expect() {
    local verdict="$1" role="$2" database="$3" action="$4" target="$5" sql="$6"
    if [ "$verdict" = "yes" ]; then
        allowed "$role can $action $database.$target" "$role" "$database" "$sql"
    else
        denied "$role cannot $action $database.$target" "$role" "$database" "$sql"
    fi
}

table_privileges() {
    local role="$1" database="$2" table="$3" can_select="$4" can_insert="$5" can_update="$6" can_delete="$7"
    local update_column="${8:-id}" insert_columns="${9:-}"
    local insert_sql="INSERT INTO $table SELECT * FROM $table WHERE false"
    if [ -n "$insert_columns" ]; then
        insert_sql="INSERT INTO $table ($insert_columns) SELECT $insert_columns FROM $table WHERE false"
    fi
    expect "$can_select" "$role" "$database" "select" "$table" "SELECT 1 FROM $table LIMIT 1"
    expect "$can_insert" "$role" "$database" "insert into" "$table" "$insert_sql"
    expect "$can_update" "$role" "$database" "update" "$table" "UPDATE $table SET $update_column = $update_column WHERE false"
    expect "$can_delete" "$role" "$database" "delete from" "$table" "DELETE FROM $table WHERE false"
}

column_update() {
    local verdict="$1" role="$2" database="$3" table="$4" column="$5"
    expect "$verdict" "$role" "$database" "update column" "$table.$column" "UPDATE $table SET $column = $column WHERE false"
}

table_exists() {
    local database="$1" table="$2"
    [ "$(psql -X -q -tA -U "$POSTGRES_USER" -d "$database" -c "SELECT to_regclass('public.$table') IS NOT NULL" 2>/dev/null)" = "t" ]
}

service_tables() {
    local role="$1" database="$2" table
    for table in schema_migrations schema_seeds; do
        if table_exists "$database" "$table"; then
            expect no "$role" "$database" "select" "$table" "SELECT 1 FROM $table LIMIT 1"
            expect no "$role" "$database" "insert into" "$table" "INSERT INTO $table SELECT * FROM $table WHERE false"
        else
            echo "fail: $database.$table does not exist"
            failed=$((failed + 1))
        fi
    done
}

table_privileges clients_api parking_clients clients yes no no no
for column in email first_name last_name password_hash phone_verified_at failed_login_attempts locked_until last_login_at; do
    column_update yes clients_api parking_clients clients "$column"
done
for column in status phone created_at updated_at; do
    column_update no clients_api parking_clients clients "$column"
done
allowed "clients_api can record a failed login" clients_api parking_clients \
    "UPDATE clients SET failed_login_attempts = failed_login_attempts + 1, locked_until = now() + interval '15 minutes' WHERE id = '00000000-0000-4000-8000-000000000000'"
denied "clients_api cannot activate itself" clients_api parking_clients \
    "UPDATE clients SET status = 'active' WHERE id = '00000000-0000-4000-8000-000000000000'"

for table in vehicles client_devices client_sessions; do
    table_privileges clients_api parking_clients "$table" yes yes yes yes
done

table_privileges clients_api parking_clients client_verification_codes yes yes yes no

table_privileges clients_api parking_clients gate_open_requests yes yes no no
for column in status denial_reason resolved_at; do
    column_update yes clients_api parking_clients gate_open_requests "$column"
done
for column in client_id gate_id device_id vehicle_id idempotency_key client_latitude client_longitude location_accuracy_m location_captured_at requested_at; do
    column_update no clients_api parking_clients gate_open_requests "$column"
done
allowed "clients_api can resolve a gate request" clients_api parking_clients \
    "UPDATE gate_open_requests SET status = 'opened', resolved_at = now() WHERE id = '00000000-0000-4000-8000-000000000000'"

for table in subscriptions tariffs parking_spots gates; do
    table_privileges clients_api parking_clients "$table" yes no no no
done

expect yes clients_api parking_clients "select" active_subscriptions "SELECT 1 FROM active_subscriptions LIMIT 1"
service_tables clients_api parking_clients
expect no clients_api parking_clients "create tables in" public "CREATE TABLE permission_probe (id int)"
denied "clients_api cannot connect to parking_admins" clients_api parking_admins "SELECT 1"
denied "clients_api cannot connect to postgres" clients_api postgres "SELECT 1"

for table in clients vehicles parking_spots tariffs gates; do
    table_privileges admin_api parking_clients "$table" yes yes yes yes
done

table_privileges admin_api parking_clients subscriptions yes yes yes no

for table in client_devices client_verification_codes gate_open_requests; do
    table_privileges admin_api parking_clients "$table" yes no no no
done

table_privileges admin_api parking_clients client_sessions yes no no no
column_update yes admin_api parking_clients client_sessions revoked_at
for column in client_id device_id refresh_token_hash expires_at last_used_at; do
    column_update no admin_api parking_clients client_sessions "$column"
done
allowed "admin_api can revoke client sessions" admin_api parking_clients \
    "UPDATE client_sessions SET revoked_at = now() WHERE client_id = '00000000-0000-4000-8000-000000000000' AND revoked_at IS NULL"

expect yes admin_api parking_clients "select" active_subscriptions "SELECT 1 FROM active_subscriptions LIMIT 1"
service_tables admin_api parking_clients
expect no admin_api parking_clients "create tables in" public "CREATE TABLE permission_probe (id int)"

table_privileges admin_api parking_admins roles yes no no no code "code, name"
table_privileges admin_api parking_admins permissions yes no no no code "code"
table_privileges admin_api parking_admins role_permissions yes no no no role_id
expect yes admin_api parking_admins "select" admin_permissions "SELECT 1 FROM admin_permissions LIMIT 1"
table_privileges admin_api parking_admins admins yes yes yes no
table_privileges admin_api parking_admins admin_sessions yes yes yes yes

expect yes admin_api parking_admins "select" audit_log "SELECT 1 FROM audit_log LIMIT 1"
expect yes admin_api parking_admins "insert into" audit_log "INSERT INTO audit_log (action, target_db, entity_type, entity_id) VALUES ('test.permission', 'admins', 'role', '1')"
expect no admin_api parking_admins "update" audit_log "UPDATE audit_log SET action = action WHERE false"
expect no admin_api parking_admins "delete from" audit_log "DELETE FROM audit_log WHERE false"
expect no admin_api parking_admins "truncate" audit_log "TRUNCATE audit_log"

service_tables admin_api parking_admins
expect no admin_api parking_admins "create tables in" public "CREATE TABLE permission_probe (id int)"
denied "admin_api cannot connect to postgres" admin_api postgres "SELECT 1"

echo "summary: $passed passed, $failed failed"
[ "$failed" -eq 0 ]
