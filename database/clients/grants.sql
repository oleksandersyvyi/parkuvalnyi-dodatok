REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, clients_api, admin_api;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, clients_api, admin_api;

GRANT USAGE ON SCHEMA public TO clients_api, admin_api;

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

GRANT SELECT, INSERT ON gate_open_requests TO clients_api;
GRANT UPDATE (status, denial_reason, resolved_at) ON gate_open_requests TO clients_api;

GRANT SELECT ON
    subscriptions,
    tariffs,
    parking_spots,
    gates,
    active_subscriptions
TO clients_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    clients,
    vehicles,
    parking_spots,
    tariffs,
    gates
TO admin_api;

GRANT SELECT, INSERT, UPDATE ON subscriptions TO admin_api;

GRANT SELECT ON
    client_devices,
    client_verification_codes,
    gate_open_requests,
    active_subscriptions
TO admin_api;

GRANT SELECT, UPDATE (revoked_at) ON client_sessions TO admin_api;
