#!/usr/bin/env bash
set -uo pipefail

passed=0
failed=0

run_as() {
    local role="$1" database="$2" sql="$3" fixtures="${4:-}" password=""
    case "$role" in
        clients_api) password="$CLIENTS_API_PASSWORD" ;;
        admin_api) password="$ADMIN_API_PASSWORD" ;;
        devices_api) password="$DEVICES_API_PASSWORD" ;;
    esac
    if [ -n "$fixtures" ]; then
        psql -X -q -U "$POSTGRES_USER" -d "$database" -v ON_ERROR_STOP=1 \
            -c "BEGIN" -c "$fixtures" -c "SET LOCAL ROLE $role" -c "$sql" -c "ROLLBACK" 2>&1 >/dev/null
        return
    fi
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
    expect "$verdict" "$role" "$database" "update column" "$table.$column" "UPDATE $table SET $column = DEFAULT WHERE false"
}

column_select() {
    local verdict="$1" role="$2" database="$3" table="$4" column="$5"
    expect "$verdict" "$role" "$database" "select column" "$table.$column" "SELECT $column FROM $table LIMIT 1"
}

column_insert() {
    local verdict="$1" role="$2" database="$3" table="$4" column="$5"
    expect "$verdict" "$role" "$database" "insert column" "$table.$column" "INSERT INTO $table ($column) SELECT NULL WHERE false"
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

table_privileges clients_api parking_clients gate_open_requests yes yes no no id \
    "client_id, gate_id, device_id, vehicle_id, idempotency_key, status, denial_reason, client_latitude, client_longitude, location_accuracy_m, location_captured_at, resolved_at"
for column in client_id gate_id device_id vehicle_id idempotency_key status denial_reason client_latitude client_longitude location_accuracy_m location_captured_at resolved_at; do
    column_insert yes clients_api parking_clients gate_open_requests "$column"
done
for column in id source requested_at guest_pass_id admin_id adopted_request_id; do
    column_insert no clients_api parking_clients gate_open_requests "$column"
done
for column in status denial_reason resolved_at; do
    column_update yes clients_api parking_clients gate_open_requests "$column"
done
for column in client_id gate_id device_id vehicle_id guest_pass_id admin_id adopted_request_id source idempotency_key client_latitude client_longitude location_accuracy_m location_captured_at requested_at; do
    column_update no clients_api parking_clients gate_open_requests "$column"
done
allowed "clients_api can resolve a gate request" clients_api parking_clients \
    "UPDATE gate_open_requests SET status = 'opened', resolved_at = now() WHERE id = '00000000-0000-4000-8000-000000000000'"

app_fixtures="INSERT INTO clients (id, phone, password_hash, first_name, last_name, status)
VALUES ('aaaaaaaa-0000-4000-8000-000000000911', '+380990000911', 'hash', 'App', 'Driver', 'active');
INSERT INTO gates (id, code, name)
VALUES ('dddddddd-0000-4000-8000-000000000911', 'TEST_PERMISSIONS_APP', 'App gate')"

allowed "clients_api can create an app gate request without naming source" clients_api parking_clients \
    "INSERT INTO gate_open_requests (client_id, gate_id, idempotency_key)
     VALUES ('aaaaaaaa-0000-4000-8000-000000000911', 'dddddddd-0000-4000-8000-000000000911', '12121212-0000-4000-8000-000000000911')
     RETURNING id, source, status, requested_at" \
    "$app_fixtures"
denied "clients_api cannot create a gate request marked as camera" clients_api parking_clients \
    "INSERT INTO gate_open_requests (client_id, gate_id, source)
     VALUES ('aaaaaaaa-0000-4000-8000-000000000911', 'dddddddd-0000-4000-8000-000000000911', 'camera')" \
    "$app_fixtures"
denied "clients_api cannot create a gate request even with source app named explicitly" clients_api parking_clients \
    "INSERT INTO gate_open_requests (client_id, gate_id, source)
     VALUES ('aaaaaaaa-0000-4000-8000-000000000911', 'dddddddd-0000-4000-8000-000000000911', 'app')" \
    "$app_fixtures"
denied "clients_api cannot backdate a gate request" clients_api parking_clients \
    "INSERT INTO gate_open_requests (client_id, gate_id, requested_at)
     VALUES ('aaaaaaaa-0000-4000-8000-000000000911', 'dddddddd-0000-4000-8000-000000000911', now() - interval '1 hour')" \
    "$app_fixtures"

for table in apartments gates; do
    table_privileges clients_api parking_clients "$table" yes no no no
done
table_privileges clients_api parking_clients parking_spots yes no yes no vehicle_id
column_update yes clients_api parking_clients parking_spots vehicle_id
for column in id code zone spot_type is_active apartment_id created_at updated_at; do
    column_update no clients_api parking_clients parking_spots "$column"
done

for table in gate_devices plate_recognitions; do
    table_privileges clients_api parking_clients "$table" no no no no
done
table_privileges clients_api parking_clients plate_recognition_photos no no no no recognition_id

table_privileges clients_api parking_clients guest_passes yes yes no no id "client_id, plate_number, guest_name, valid_on"
for column in client_id plate_number guest_name valid_on; do
    column_insert yes clients_api parking_clients guest_passes "$column"
done
for column in id cancelled_at created_at; do
    column_insert no clients_api parking_clients guest_passes "$column"
done
column_update yes clients_api parking_clients guest_passes cancelled_at
for column in client_id plate_number guest_name valid_on created_at; do
    column_update no clients_api parking_clients guest_passes "$column"
done

column_select yes clients_api parking_clients plate_blacklist plate_number
for column in id reason created_by created_at; do
    column_select no clients_api parking_clients plate_blacklist "$column"
done
denied "clients_api cannot add a plate to the blacklist" clients_api parking_clients \
    "INSERT INTO plate_blacklist (plate_number, reason) VALUES ('TT0911TT', 'x')"
denied "clients_api cannot remove a plate from the blacklist" clients_api parking_clients "DELETE FROM plate_blacklist WHERE false"

table_privileges clients_api parking_clients parking_presence yes yes no no id "client_id, subject, vehicle_id, plate_number, entry_request_id"
for column in client_id subject vehicle_id plate_number entry_request_id; do
    column_insert yes clients_api parking_clients parking_presence "$column"
done
for column in id guest_pass_id entered_at exit_request_id exited_at closed_by; do
    column_insert no clients_api parking_clients parking_presence "$column"
done
for column in exit_request_id exited_at closed_by; do
    column_update yes clients_api parking_clients parking_presence "$column"
done
for column in client_id subject vehicle_id guest_pass_id plate_number entry_request_id entered_at; do
    column_update no clients_api parking_clients parking_presence "$column"
done

service_tables clients_api parking_clients
expect no clients_api parking_clients "create tables in" public "CREATE TABLE permission_probe (id int)"
denied "clients_api cannot connect to parking_admins" clients_api parking_admins "SELECT 1"
denied "clients_api cannot connect to postgres" clients_api postgres "SELECT 1"

for table in clients vehicles parking_spots gates; do
    table_privileges admin_api parking_clients "$table" yes yes yes yes
done

table_privileges admin_api parking_clients apartments yes yes yes yes

for table in client_devices client_verification_codes gate_open_requests; do
    table_privileges admin_api parking_clients "$table" yes no no no
done
column_update yes admin_api parking_clients client_devices push_token
for column in client_id device_uid; do
    column_update no admin_api parking_clients client_devices "$column"
done

table_privileges admin_api parking_clients gate_devices yes yes yes yes
allowed "admin_api can register, deactivate and remove a camera" admin_api parking_clients \
    "INSERT INTO gates (id, code, name) VALUES ('dddddddd-0000-4000-8000-000000000902', 'TEST_PERMISSIONS_ADMIN', 'Admin permissions gate');
     INSERT INTO gate_devices (id, gate_id, name, api_key_hash)
     VALUES ('13131313-0000-4000-8000-000000000902', 'dddddddd-0000-4000-8000-000000000902', 'Admin permissions camera', encode(sha256('permissions-admin-camera'::bytea), 'hex'));
     UPDATE gate_devices SET is_active = false, api_key_hash = encode(sha256('permissions-admin-camera-rotated'::bytea), 'hex')
     WHERE id = '13131313-0000-4000-8000-000000000902';
     DELETE FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000902'"
table_privileges admin_api parking_clients plate_recognitions yes no no no
expect no admin_api parking_clients "truncate" plate_recognitions "TRUNCATE plate_recognitions"

for column in gate_id source admin_id status resolved_at; do
    column_insert yes admin_api parking_clients gate_open_requests "$column"
done
for column in id client_id device_id vehicle_id guest_pass_id adopted_request_id idempotency_key denial_reason client_latitude client_longitude location_accuracy_m location_captured_at requested_at; do
    column_insert no admin_api parking_clients gate_open_requests "$column"
done
for column in status resolved_at; do
    column_update yes admin_api parking_clients gate_open_requests "$column"
done
for column in client_id gate_id source admin_id adopted_request_id denial_reason requested_at; do
    column_update no admin_api parking_clients gate_open_requests "$column"
done

table_privileges admin_api parking_clients guest_passes yes no no no
table_privileges admin_api parking_clients plate_recognition_photos yes no no no recognition_id
table_privileges admin_api parking_clients plate_blacklist yes yes yes yes reason
column_update no admin_api parking_clients plate_blacklist plate_number
column_update no admin_api parking_clients plate_blacklist created_by
table_privileges admin_api parking_clients parking_presence yes no no no
for column in exited_at closed_by; do
    column_update yes admin_api parking_clients parking_presence "$column"
done
for column in client_id subject vehicle_id guest_pass_id plate_number entry_request_id entered_at exit_request_id; do
    column_update no admin_api parking_clients parking_presence "$column"
done

table_privileges admin_api parking_clients client_sessions yes no no no
column_update yes admin_api parking_clients client_sessions revoked_at
for column in client_id device_id refresh_token_hash expires_at last_used_at; do
    column_update no admin_api parking_clients client_sessions "$column"
done
allowed "admin_api can revoke client sessions" admin_api parking_clients \
    "UPDATE client_sessions SET revoked_at = now() WHERE client_id = '00000000-0000-4000-8000-000000000000' AND revoked_at IS NULL"

service_tables admin_api parking_clients
expect yes admin_api parking_clients "execute" fill_parking_spot_vehicle "SELECT fill_parking_spot_vehicle('00000000-0000-4000-8000-000000000000')"
for role in clients_api devices_api; do
    expect no "$role" parking_clients "execute" fill_parking_spot_vehicle "SELECT fill_parking_spot_vehicle('00000000-0000-4000-8000-000000000000')"
done
for role in clients_api admin_api devices_api; do
    expect no "$role" parking_clients "execute" allocate_parking_spots "SELECT allocate_parking_spots('00000000-0000-4000-8000-000000000000')"
done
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

allowed "devices_api can connect to parking_clients" devices_api parking_clients "SELECT 1"
denied "devices_api cannot connect to parking_admins" devices_api parking_admins "SELECT 1"
denied "devices_api cannot connect to postgres" devices_api postgres "SELECT 1"

table_privileges devices_api parking_clients clients yes no no no id "id, status"
for column in id status first_name last_name apartment_id; do
    column_select yes devices_api parking_clients clients "$column"
done
for column in phone email password_hash phone_verified_at failed_login_attempts locked_until last_login_at created_at updated_at; do
    column_select no devices_api parking_clients clients "$column"
done
for column in status first_name last_name apartment_id; do
    column_update no devices_api parking_clients clients "$column"
done
denied "devices_api cannot select every client column" devices_api parking_clients "SELECT * FROM clients LIMIT 1"
denied "devices_api cannot look up a client by phone" devices_api parking_clients \
    "SELECT id FROM clients WHERE phone = '+380990000901'"

table_privileges devices_api parking_clients vehicles yes no no no id "id, plate_number"
for column in id client_id plate_number; do
    column_select yes devices_api parking_clients vehicles "$column"
done
for column in brand model color created_at updated_at; do
    column_select no devices_api parking_clients vehicles "$column"
done
denied "devices_api cannot select every vehicle column" devices_api parking_clients "SELECT * FROM vehicles LIMIT 1"

table_privileges devices_api parking_clients parking_spots yes no no no vehicle_id "id, apartment_id, vehicle_id"
for column in id apartment_id vehicle_id; do
    column_select yes devices_api parking_clients parking_spots "$column"
done
for column in code zone spot_type is_active created_at updated_at; do
    column_select no devices_api parking_clients parking_spots "$column"
done
denied "devices_api cannot select every parking spot column" devices_api parking_clients "SELECT * FROM parking_spots LIMIT 1"

table_privileges devices_api parking_clients gates yes no no no

table_privileges devices_api parking_clients gate_devices yes no no no
column_update yes devices_api parking_clients gate_devices last_seen_at
for column in gate_id name kind api_key_hash is_active created_at updated_at; do
    column_update no devices_api parking_clients gate_devices "$column"
done

table_privileges devices_api parking_clients plate_recognitions yes yes no no
for column in decision reason gate_request_id; do
    column_update no devices_api parking_clients plate_recognitions "$column"
done
expect no devices_api parking_clients "truncate" plate_recognitions "TRUNCATE plate_recognitions"

expect yes devices_api parking_clients "select" gate_open_requests "SELECT id FROM gate_open_requests LIMIT 1"
expect yes devices_api parking_clients "insert into" gate_open_requests "INSERT INTO gate_open_requests (status, resolved_at) SELECT NULL, NULL WHERE false"
expect no devices_api parking_clients "update" gate_open_requests "UPDATE gate_open_requests SET id = DEFAULT WHERE false"
expect no devices_api parking_clients "delete from" gate_open_requests "DELETE FROM gate_open_requests WHERE false"
for column in id client_id gate_id vehicle_id guest_pass_id source status resolved_at adopted_request_id; do
    column_select yes devices_api parking_clients gate_open_requests "$column"
done
for column in requested_at device_id admin_id idempotency_key denial_reason client_latitude client_longitude location_accuracy_m location_captured_at; do
    column_select no devices_api parking_clients gate_open_requests "$column"
done
denied "devices_api cannot select every gate request column" devices_api parking_clients "SELECT * FROM gate_open_requests LIMIT 1"
for column in client_id gate_id vehicle_id guest_pass_id source status denial_reason resolved_at adopted_request_id; do
    column_insert yes devices_api parking_clients gate_open_requests "$column"
done
for column in id device_id admin_id idempotency_key client_latitude client_longitude location_accuracy_m location_captured_at requested_at; do
    column_insert no devices_api parking_clients gate_open_requests "$column"
done
for column in status resolved_at; do
    column_update yes devices_api parking_clients gate_open_requests "$column"
done
for column in client_id gate_id device_id vehicle_id guest_pass_id admin_id adopted_request_id source idempotency_key denial_reason client_latitude client_longitude location_accuracy_m location_captured_at requested_at; do
    column_update no devices_api parking_clients gate_open_requests "$column"
done
denied "devices_api cannot change the denial reason of a gate request" devices_api parking_clients \
    "UPDATE gate_open_requests SET denial_reason = 'rate_limited' WHERE id = '00000000-0000-4000-8000-000000000000'"

for table in client_sessions client_verification_codes apartments; do
    table_privileges devices_api parking_clients "$table" no no no no
done

for column in client_id push_token; do
    column_select yes devices_api parking_clients client_devices "$column"
done
for column in id device_uid platform model os_version app_version last_seen_at created_at updated_at; do
    column_select no devices_api parking_clients client_devices "$column"
done
table_privileges devices_api parking_clients client_devices yes no no no push_token "client_id, push_token"
denied "devices_api cannot select every client device column" devices_api parking_clients "SELECT * FROM client_devices LIMIT 1"

for column in id client_id plate_number guest_name valid_on cancelled_at created_at; do
    column_select yes devices_api parking_clients guest_passes "$column"
done
table_privileges devices_api parking_clients guest_passes yes no no no cancelled_at "client_id, plate_number"
column_update no devices_api parking_clients guest_passes cancelled_at

column_select yes devices_api parking_clients plate_blacklist plate_number
for column in id reason created_by created_at; do
    column_select no devices_api parking_clients plate_blacklist "$column"
done
table_privileges devices_api parking_clients plate_blacklist yes no no no plate_number "plate_number"

table_privileges devices_api parking_clients parking_presence yes yes no no id \
    "client_id, subject, vehicle_id, guest_pass_id, plate_number, entry_request_id"
for column in client_id subject vehicle_id guest_pass_id plate_number entry_request_id; do
    column_insert yes devices_api parking_clients parking_presence "$column"
done
for column in id entered_at exit_request_id exited_at closed_by; do
    column_insert no devices_api parking_clients parking_presence "$column"
done
for column in subject vehicle_id guest_pass_id plate_number exit_request_id exited_at closed_by; do
    column_update yes devices_api parking_clients parking_presence "$column"
done
for column in client_id entry_request_id entered_at; do
    column_update no devices_api parking_clients parking_presence "$column"
done

for column in recognition_id image; do
    column_insert yes devices_api parking_clients plate_recognition_photos "$column"
done
for column in content_type created_at; do
    column_insert no devices_api parking_clients plate_recognition_photos "$column"
done
expect no devices_api parking_clients "select" plate_recognition_photos "SELECT 1 FROM plate_recognition_photos LIMIT 1"
expect no devices_api parking_clients "delete from" plate_recognition_photos "DELETE FROM plate_recognition_photos WHERE false"

service_tables devices_api parking_clients
expect no devices_api parking_clients "create tables in" public "CREATE TABLE permission_probe (id int)"
denied "devices_api cannot switch to admin_api" devices_api parking_clients "SET ROLE admin_api"
denied "devices_api cannot switch to clients_api" devices_api parking_clients "SET ROLE clients_api"

camera_fixtures="INSERT INTO apartments (id, number) VALUES ('cccccccc-0000-4000-8000-000000000901', 9901);
INSERT INTO parking_spots (id, code, apartment_id) VALUES ('bbbbbbbb-0000-4000-8000-000000000901', 'TEST-901', 'cccccccc-0000-4000-8000-000000000901');
INSERT INTO clients (id, phone, password_hash, first_name, last_name, status, apartment_id)
VALUES ('aaaaaaaa-0000-4000-8000-000000000901', '+380990000901', 'hash', 'Camera', 'Driver', 'active', 'cccccccc-0000-4000-8000-000000000901');
INSERT INTO vehicles (id, client_id, plate_number)
VALUES ('eeeeeeee-0000-4000-8000-000000000901', 'aaaaaaaa-0000-4000-8000-000000000901', 'TT0901TT');
INSERT INTO gates (id, code, name)
VALUES ('dddddddd-0000-4000-8000-000000000901', 'TEST_PERMISSIONS_CAMERA', 'Permissions gate');
INSERT INTO gate_devices (id, gate_id, name, api_key_hash)
VALUES ('13131313-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'Permissions camera', encode(sha256('permissions-camera'::bytea), 'hex'));
INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
VALUES ('14141414-0000-4000-8000-000000000901', '13131313-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', '#?!', 0.2, 'ignored', 'unreadable_plate', now())"

open_gate_flow="DO \$flow\$
DECLARE
    v_request uuid;
BEGIN
    INSERT INTO gate_open_requests (client_id, gate_id, vehicle_id, source)
    VALUES ('aaaaaaaa-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'eeeeeeee-0000-4000-8000-000000000901', 'camera')
    RETURNING id INTO v_request;
    UPDATE gate_open_requests SET status = 'opened', resolved_at = clock_timestamp() WHERE id = v_request;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'camera request was not resolved';
    END IF;
    INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, gate_request_id, decision, captured_at)
    VALUES ('13131313-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'TT 0901 TT', 'TT0901TT', 0.97,
            'eeeeeeee-0000-4000-8000-000000000901', 'aaaaaaaa-0000-4000-8000-000000000901', v_request, 'opened', now());
    UPDATE gate_devices SET last_seen_at = now() WHERE id = '13131313-0000-4000-8000-000000000901';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'camera heartbeat was not recorded';
    END IF;
END
\$flow\$"

allowed "devices_api can authenticate a camera by its key hash" devices_api parking_clients \
    "SELECT d.id, d.is_active, g.code, g.status, g.direction FROM gate_devices d JOIN gates g ON g.id = d.gate_id
     WHERE d.api_key_hash = encode(sha256('permissions-camera'::bytea), 'hex')" \
    "$camera_fixtures"
allowed "devices_api can identify the driver of a recognized plate" devices_api parking_clients \
    "SELECT c.id, c.status, c.first_name, c.last_name FROM vehicles v JOIN clients c ON c.id = v.client_id
     WHERE v.plate_number = 'TT0901TT'
       AND EXISTS (SELECT 1 FROM parking_spots s WHERE s.vehicle_id = v.id AND s.apartment_id = c.apartment_id)" \
    "$camera_fixtures"
allowed "devices_api can check a recent opening of the same plate" devices_api parking_clients \
    "SELECT EXISTS (SELECT 1 FROM plate_recognitions WHERE gate_id = 'dddddddd-0000-4000-8000-000000000901' AND plate_number = 'TT0901TT'
                    AND decision = 'opened' AND created_at > now() - interval '30 seconds')" \
    "$camera_fixtures"
denied "devices_api cannot read the phone of a recognized driver" devices_api parking_clients \
    "SELECT c.phone FROM vehicles v JOIN clients c ON c.id = v.client_id WHERE v.plate_number = 'TT0901TT'" \
    "$camera_fixtures"
allowed "devices_api can open the gate for a recognized plate" devices_api parking_clients \
    "$open_gate_flow" \
    "$camera_fixtures"
allowed "devices_api can deny a recognized plate without a parking spot" devices_api parking_clients \
    "WITH request AS (
         INSERT INTO gate_open_requests (client_id, gate_id, vehicle_id, source, status, denial_reason, resolved_at)
         VALUES ('aaaaaaaa-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'eeeeeeee-0000-4000-8000-000000000901',
                 'camera', 'denied', 'no_parking_spot', clock_timestamp())
         RETURNING id
     )
     INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, gate_request_id, decision, reason, captured_at)
     SELECT '13131313-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'TT0901TT', 'TT0901TT', 0.95,
            'eeeeeeee-0000-4000-8000-000000000901', 'aaaaaaaa-0000-4000-8000-000000000901', request.id, 'denied', 'no_parking_spot', now()
     FROM request" \
    "$camera_fixtures"
allowed "devices_api can journal an unreadable plate" devices_api parking_clients \
    "INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
     VALUES ('13131313-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', '#?!', 0.2, 'ignored', 'unreadable_plate', now())
     RETURNING id, created_at" \
    "$camera_fixtures"
denied "devices_api cannot create a gate request with a chosen id" devices_api parking_clients \
    "INSERT INTO gate_open_requests (id, client_id, gate_id, source, status, denial_reason, resolved_at)
     VALUES ('77777777-0000-4000-8000-000000000901', 'aaaaaaaa-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'camera', 'denied', 'gate_unavailable', clock_timestamp())" \
    "$camera_fixtures"
denied "devices_api cannot deactivate a camera" devices_api parking_clients \
    "UPDATE gate_devices SET is_active = false WHERE id = '13131313-0000-4000-8000-000000000901'" \
    "$camera_fixtures"
denied "devices_api cannot replace a camera key hash" devices_api parking_clients \
    "UPDATE gate_devices SET api_key_hash = encode(sha256('permissions-camera-stolen'::bytea), 'hex') WHERE id = '13131313-0000-4000-8000-000000000901'" \
    "$camera_fixtures"
denied "devices_api cannot rewrite a recognition" devices_api parking_clients \
    "UPDATE plate_recognitions SET decision = 'denied', reason = 'duplicate' WHERE id = '14141414-0000-4000-8000-000000000901'" \
    "$camera_fixtures"
denied "devices_api cannot delete a recognition" devices_api parking_clients \
    "DELETE FROM plate_recognitions WHERE id = '14141414-0000-4000-8000-000000000901'" \
    "$camera_fixtures"

guest_fixtures="$camera_fixtures;
INSERT INTO guest_passes (id, client_id, plate_number, valid_on)
VALUES ('15151515-0000-4000-8000-000000000901', 'aaaaaaaa-0000-4000-8000-000000000901', 'GG0901GG', current_date)"

guest_flow="DO \$flow\$
DECLARE
    v_request uuid;
    v_recognition uuid;
BEGIN
    INSERT INTO gate_open_requests (client_id, gate_id, guest_pass_id, source)
    VALUES ('aaaaaaaa-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', '15151515-0000-4000-8000-000000000901', 'camera')
    RETURNING id INTO v_request;
    UPDATE gate_open_requests SET status = 'opened', resolved_at = clock_timestamp() WHERE id = v_request;
    INSERT INTO parking_presence (client_id, subject, guest_pass_id, plate_number, entry_request_id)
    VALUES ('aaaaaaaa-0000-4000-8000-000000000901', 'guest', '15151515-0000-4000-8000-000000000901', 'GG0901GG', v_request);
    INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, client_id, guest_pass_id, gate_request_id, decision, captured_at)
    VALUES ('13131313-0000-4000-8000-000000000901', 'dddddddd-0000-4000-8000-000000000901', 'GG 0901 GG', 'GG0901GG', 0.97,
            'aaaaaaaa-0000-4000-8000-000000000901', '15151515-0000-4000-8000-000000000901', v_request, 'opened', now())
    RETURNING id INTO v_recognition;
    INSERT INTO plate_recognition_photos (recognition_id, image) VALUES (v_recognition, decode(repeat('ff', 200), 'hex'));
    UPDATE parking_presence SET exited_at = clock_timestamp(), closed_by = 'exit', exit_request_id = v_request
    WHERE guest_pass_id = '15151515-0000-4000-8000-000000000901' AND exited_at IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'guest presence was not closed';
    END IF;
END
\$flow\$"

allowed "devices_api can find a guest pass for a recognized plate" devices_api parking_clients     "SELECT id, client_id, guest_name FROM guest_passes WHERE plate_number = 'GG0901GG' AND valid_on = current_date AND cancelled_at IS NULL"     "$guest_fixtures"
allowed "devices_api can let a guest in and out with a photo" devices_api parking_clients     "$guest_flow"     "$guest_fixtures"
allowed "devices_api can check the blacklist" devices_api parking_clients     "SELECT plate_number FROM plate_blacklist WHERE plate_number IN ('TT0901TT', 'GG0901GG')"     "$guest_fixtures"
allowed "devices_api can list recent openings of its gate" devices_api parking_clients     "SELECT r.id, r.source, r.resolved_at, c.first_name, c.last_name, v.plate_number, g.plate_number, g.guest_name
     FROM gate_open_requests r
     LEFT JOIN clients c ON c.id = r.client_id
     LEFT JOIN vehicles v ON v.id = r.vehicle_id
     LEFT JOIN guest_passes g ON g.id = r.guest_pass_id
     WHERE r.gate_id = 'dddddddd-0000-4000-8000-000000000901' AND r.status = 'opened' AND r.resolved_at > clock_timestamp() - interval '15 seconds'"     "$guest_fixtures"
allowed "devices_api can read push tokens of a driver" devices_api parking_clients     "SELECT push_token FROM client_devices WHERE client_id = 'aaaaaaaa-0000-4000-8000-000000000901' AND push_token IS NOT NULL"     "$guest_fixtures"
allowed "devices_api can open its gate as an operator" devices_api parking_clients     "INSERT INTO gate_open_requests (gate_id, source) VALUES ('dddddddd-0000-4000-8000-000000000901', 'operator') RETURNING id"     "$guest_fixtures"
denied "devices_api cannot open a gate on behalf of an admin" devices_api parking_clients     "INSERT INTO gate_open_requests (gate_id, source, admin_id)
     VALUES ('dddddddd-0000-4000-8000-000000000901', 'admin', '00000000-0000-4000-8000-000000000000')"     "$guest_fixtures"
denied "devices_api cannot read stored photos" devices_api parking_clients     "SELECT image FROM plate_recognition_photos LIMIT 1"     "$guest_fixtures"
allowed "admin_api can open a gate manually" admin_api parking_clients     "WITH request AS (
         INSERT INTO gate_open_requests (gate_id, source, admin_id)
         VALUES ('dddddddd-0000-4000-8000-000000000901', 'admin', '00000000-0000-4000-8000-000000000000')
         RETURNING id
     )
     UPDATE gate_open_requests SET status = 'opened', resolved_at = clock_timestamp() WHERE id IN (SELECT id FROM request)"     "$guest_fixtures"
allowed "clients_api can create and cancel a guest pass" clients_api parking_clients     "WITH created AS (
         INSERT INTO guest_passes (client_id, plate_number, guest_name, valid_on)
         VALUES ('aaaaaaaa-0000-4000-8000-000000000901', 'GG0902GG', 'Guest', current_date + 1)
         RETURNING id
     )
     UPDATE guest_passes SET cancelled_at = now() WHERE id IN (SELECT id FROM created)"     "$guest_fixtures"
denied "clients_api cannot backdate a guest pass" clients_api parking_clients     "INSERT INTO guest_passes (client_id, plate_number, valid_on, created_at)
     VALUES ('aaaaaaaa-0000-4000-8000-000000000901', 'GG0903GG', current_date, now() - interval '1 day')"     "$guest_fixtures"

echo "summary: $passed passed, $failed failed"
[ "$failed" -eq 0 ]
