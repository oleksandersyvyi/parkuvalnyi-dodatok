REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, clients_api, admin_api, devices_api;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, clients_api, admin_api, devices_api;

GRANT USAGE ON SCHEMA public TO clients_api, admin_api, devices_api;

GRANT SELECT ON clients TO clients_api;
GRANT UPDATE (
    email,
    first_name,
    last_name,
    password_hash,
    phone_verified_at,
    failed_login_attempts,
    locked_until,
    last_login_at
) ON clients TO clients_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    vehicles,
    client_devices,
    client_sessions
TO clients_api;

GRANT SELECT, INSERT, UPDATE ON client_verification_codes TO clients_api;

GRANT SELECT ON gate_open_requests TO clients_api;
GRANT INSERT (
    client_id,
    gate_id,
    device_id,
    vehicle_id,
    idempotency_key,
    status,
    denial_reason,
    client_latitude,
    client_longitude,
    location_accuracy_m,
    location_captured_at,
    resolved_at
) ON gate_open_requests TO clients_api;
GRANT UPDATE (status, denial_reason, resolved_at) ON gate_open_requests TO clients_api;

GRANT SELECT ON guest_passes TO clients_api;
GRANT INSERT (client_id, plate_number, guest_name, valid_on) ON guest_passes TO clients_api;
GRANT UPDATE (cancelled_at) ON guest_passes TO clients_api;

GRANT SELECT (plate_number) ON plate_blacklist TO clients_api;

GRANT SELECT ON parking_presence TO clients_api;
GRANT INSERT (client_id, subject, vehicle_id, plate_number, entry_request_id) ON parking_presence TO clients_api;
GRANT UPDATE (exit_request_id, exited_at, closed_by) ON parking_presence TO clients_api;

GRANT SELECT ON
    apartments,
    parking_spots,
    gates
TO clients_api;
GRANT UPDATE (vehicle_id) ON parking_spots TO clients_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    clients,
    vehicles,
    parking_spots,
    gates
TO admin_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON apartments TO admin_api;
GRANT EXECUTE ON FUNCTION fill_parking_spot_vehicle(uuid) TO admin_api;

GRANT SELECT ON
    client_devices,
    client_verification_codes,
    gate_open_requests,
    guest_passes,
    plate_recognition_photos
TO admin_api;

GRANT INSERT (gate_id, source, admin_id, status, resolved_at) ON gate_open_requests TO admin_api;
GRANT UPDATE (status, resolved_at) ON gate_open_requests TO admin_api;

GRANT SELECT, INSERT, DELETE ON plate_blacklist TO admin_api;
GRANT UPDATE (reason) ON plate_blacklist TO admin_api;

GRANT SELECT ON parking_presence TO admin_api;
GRANT UPDATE (exited_at, closed_by) ON parking_presence TO admin_api;

GRANT SELECT, UPDATE (revoked_at) ON client_sessions TO admin_api;
GRANT UPDATE (push_token) ON client_devices TO admin_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON gate_devices TO admin_api;
GRANT SELECT ON plate_recognitions TO admin_api;

GRANT SELECT (id, status, first_name, last_name, apartment_id) ON clients TO devices_api;
GRANT SELECT (id, client_id, plate_number) ON vehicles TO devices_api;
GRANT SELECT (id, apartment_id, vehicle_id) ON parking_spots TO devices_api;
GRANT SELECT ON gates, gate_devices TO devices_api;
GRANT UPDATE (last_seen_at) ON gate_devices TO devices_api;

GRANT SELECT, INSERT ON plate_recognitions TO devices_api;

GRANT SELECT (id, client_id, gate_id, vehicle_id, guest_pass_id, source, status, resolved_at, adopted_request_id) ON gate_open_requests TO devices_api;
GRANT INSERT (client_id, gate_id, vehicle_id, guest_pass_id, source, status, denial_reason, resolved_at, adopted_request_id) ON gate_open_requests TO devices_api;
GRANT UPDATE (status, resolved_at) ON gate_open_requests TO devices_api;

GRANT SELECT (id, client_id, plate_number, guest_name, valid_on, cancelled_at, created_at) ON guest_passes TO devices_api;
GRANT SELECT (plate_number) ON plate_blacklist TO devices_api;
GRANT SELECT (client_id, push_token) ON client_devices TO devices_api;

GRANT SELECT ON parking_presence TO devices_api;
GRANT INSERT (client_id, subject, vehicle_id, guest_pass_id, plate_number, entry_request_id) ON parking_presence TO devices_api;
GRANT UPDATE (subject, vehicle_id, guest_pass_id, plate_number, exit_request_id, exited_at, closed_by) ON parking_presence TO devices_api;

GRANT INSERT (recognition_id, image) ON plate_recognition_photos TO devices_api;
