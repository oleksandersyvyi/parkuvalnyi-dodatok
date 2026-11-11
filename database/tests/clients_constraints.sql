\set ON_ERROR_STOP on
BEGIN;
\ir lib/helpers.sql

INSERT INTO clients (id, phone, email, password_hash, first_name, last_name, status) VALUES
    ('aaaaaaaa-0000-4000-8000-000000000001', '+380990000001', 'fixture.one@test.local', 'hash', 'Фікстура', 'Один', 'active'),
    ('aaaaaaaa-0000-4000-8000-000000000002', '+380990000002', NULL, 'hash', 'Фікстура', 'Два', 'blocked'),
    ('aaaaaaaa-0000-4000-8000-000000000003', '+380990000003', NULL, 'hash', 'Фікстура', 'Три', 'active'),
    ('aaaaaaaa-0000-4000-8000-000000000004', '+380990000004', NULL, 'hash', 'Фікстура', 'Чотири', 'active'),
    ('aaaaaaaa-0000-4000-8000-000000000005', '+380990000005', NULL, 'hash', 'Фікстура', 'Пʼять', 'active');

INSERT INTO parking_spots (id, code) VALUES
    ('bbbbbbbb-0000-4000-8000-000000000001', 'T-01'),
    ('bbbbbbbb-0000-4000-8000-000000000002', 'T-02'),
    ('bbbbbbbb-0000-4000-8000-000000000003', 'T-03');

INSERT INTO tariffs (id, code, name, duration_days, price_cents) VALUES
    ('cccccccc-0000-4000-8000-000000000001', 'test_month', 'Тестовий тариф', 30, 1000);

INSERT INTO gates (id, code, name) VALUES
    ('dddddddd-0000-4000-8000-000000000001', 'TEST_GATE', 'Тестові ворота'),
    ('dddddddd-0000-4000-8000-000000000002', 'TEST_GATE_B', 'Другі тестові ворота');

INSERT INTO vehicles (id, client_id, plate_number) VALUES
    ('eeeeeeee-0000-4000-8000-000000000001', 'aaaaaaaa-0000-4000-8000-000000000001', 'TT0001TT'),
    ('eeeeeeee-0000-4000-8000-000000000011', 'aaaaaaaa-0000-4000-8000-000000000002', 'TT0002BB');

INSERT INTO client_devices (id, client_id, device_uid) VALUES
    ('ffffffff-0000-4000-8000-000000000001', 'aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-1'),
    ('ffffffff-0000-4000-8000-000000000011', 'aaaaaaaa-0000-4000-8000-000000000002', 'TEST-DEVICE-B');

SELECT pg_temp.expect_error('clients: phone without plus is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('380990000010', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: too short phone is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+38099', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: too long phone is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+3809900000101234', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: phone with letters is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+38099000abcd', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: phone starting with +0 is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+0990000010', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: phone with spaces is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+380 99 000 0010', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: duplicate phone is rejected', '23505',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+380990000001', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: missing phone is rejected', '23502',
    $$INSERT INTO clients (first_name, last_name) VALUES ('A', 'B')$$);

SELECT pg_temp.assert_true('clients: email is plain text and citext is not installed',
    (SELECT data_type FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'clients' AND column_name = 'email') = 'text'
    AND NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'citext'));
SELECT pg_temp.expect_error('clients: invalid email is rejected', '23514',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000011', 'not-an-email', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: email without domain dot is rejected', '23514',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000011', 'user@localhost', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: uppercase email is rejected', '23514',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000012', 'FIXTURE.TWO@TEST.LOCAL', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: mixed-case email is rejected', '23514',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000012', 'Fixture.Two@test.local', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: changing email to uppercase is rejected', '23514',
    $$UPDATE clients SET email = upper(email) WHERE id = 'aaaaaaaa-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_error('clients: duplicate lowercase email is rejected', '23505',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000012', 'fixture.one@test.local', 'A', 'B')$$);
SELECT pg_temp.expect_error('clients: email longer than 254 characters is rejected', '23514',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000012', repeat('a', 244) || '@test.local', 'A', 'B')$$);
SELECT pg_temp.expect_ok('clients: email of exactly 254 characters is allowed',
    $$INSERT INTO clients (phone, email, first_name, last_name) VALUES ('+380990000019', repeat('a', 243) || '@test.local', 'A', 'B')$$);
SELECT pg_temp.expect_ok('clients: several clients without email are allowed',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+380990000014', 'A', 'B'), ('+380990000015', 'C', 'D')$$);

SELECT pg_temp.expect_error('clients: active client without password is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name, status) VALUES ('+380990000016', 'A', 'B', 'active')$$);
SELECT pg_temp.expect_ok('clients: pending client without password is allowed',
    $$INSERT INTO clients (phone, first_name, last_name, status) VALUES ('+380990000013', 'A', 'B', 'pending')$$);
SELECT pg_temp.assert_true('clients: default status is pending',
    (SELECT status FROM clients WHERE phone = '+380990000014') = 'pending');
SELECT pg_temp.expect_error('clients: activating client without password is rejected', '23514',
    $$UPDATE clients SET status = 'active' WHERE phone = '+380990000013'$$);
SELECT pg_temp.expect_ok('clients: blocking client without password is allowed',
    $$UPDATE clients SET status = 'blocked' WHERE phone = '+380990000013'$$);
SELECT pg_temp.expect_error('clients: unknown status is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name, status) VALUES ('+380990000017', 'A', 'B', 'deleted')$$);
SELECT pg_temp.expect_error('clients: blank first name is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+380990000018', '   ', 'B')$$);
SELECT pg_temp.expect_error('clients: too long last name is rejected', '23514',
    $$INSERT INTO clients (phone, first_name, last_name) VALUES ('+380990000018', 'A', repeat('x', 101))$$);
SELECT pg_temp.expect_error('clients: negative failed_login_attempts is rejected', '23514',
    $$UPDATE clients SET failed_login_attempts = -1 WHERE id = 'aaaaaaaa-0000-4000-8000-000000000001'$$);

SELECT pg_temp.expect_error('vehicles: lowercase latin plate is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'aa1234bc')$$);
SELECT pg_temp.expect_error('vehicles: plate with spaces is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'AA 1234 BC')$$);
SELECT pg_temp.expect_error('vehicles: plate with dash is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'AA-1234')$$);
SELECT pg_temp.expect_error('vehicles: one-character plate is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'A')$$);
SELECT pg_temp.expect_error('vehicles: 13-character plate is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'ABCDEFGHIJKLM')$$);
SELECT pg_temp.expect_error('vehicles: uppercase cyrillic plate is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'АА1234ВС')$$);
SELECT pg_temp.expect_error('vehicles: lowercase cyrillic plate is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'аа1234вс')$$);
SELECT pg_temp.expect_error('vehicles: ukrainian-specific letters are rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'ІЇЄҐ1234')$$);
SELECT pg_temp.expect_error('vehicles: latin plate with a single cyrillic homoglyph is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'AА1234BC')$$);
SELECT pg_temp.expect_ok('vehicles: uppercase latin plate is allowed',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'AB1234CD')$$);
SELECT pg_temp.expect_ok('vehicles: two-character plate is allowed',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'A1')$$);
SELECT pg_temp.expect_ok('vehicles: twelve-character plate is allowed',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'ABCDEFGH1234')$$);
SELECT pg_temp.expect_error('vehicles: duplicate plate is rejected', '23505',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'TT0001TT')$$);
SELECT pg_temp.expect_error('vehicles: unknown client is rejected', '23503',
    $$INSERT INTO vehicles (client_id, plate_number) VALUES ('00000000-0000-4000-8000-000000000000', 'TT0009TT')$$);
SELECT pg_temp.expect_error('vehicles: too long brand is rejected', '23514',
    $$INSERT INTO vehicles (client_id, plate_number, brand) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'TT0010TT', repeat('x', 51))$$);

SELECT pg_temp.expect_error('parking_spots: lowercase code is rejected', '23514',
    $$INSERT INTO parking_spots (code) VALUES ('t-99')$$);
SELECT pg_temp.expect_error('parking_spots: unknown spot type is rejected', '23514',
    $$INSERT INTO parking_spots (code, spot_type) VALUES ('T-98', 'truck')$$);
SELECT pg_temp.expect_error('parking_spots: duplicate code is rejected', '23505',
    $$INSERT INTO parking_spots (code) VALUES ('T-01')$$);

SELECT pg_temp.expect_error('tariffs: zero duration is rejected', '23514',
    $$INSERT INTO tariffs (code, name, duration_days, price_cents) VALUES ('test_zero', 'X', 0, 100)$$);
SELECT pg_temp.expect_error('tariffs: negative price is rejected', '23514',
    $$INSERT INTO tariffs (code, name, duration_days, price_cents) VALUES ('test_neg', 'X', 30, -1)$$);
SELECT pg_temp.expect_error('tariffs: lowercase currency is rejected', '23514',
    $$INSERT INTO tariffs (code, name, duration_days, price_cents, currency) VALUES ('test_cur', 'X', 30, 100, 'uah')$$);
SELECT pg_temp.expect_error('tariffs: invalid code is rejected', '23514',
    $$INSERT INTO tariffs (code, name, duration_days, price_cents) VALUES ('Month!', 'X', 30, 100)$$);
SELECT pg_temp.expect_error('tariffs: duplicate code is rejected', '23505',
    $$INSERT INTO tariffs (code, name, duration_days, price_cents) VALUES ('test_month', 'X', 30, 100)$$);

SELECT pg_temp.expect_error('subscriptions: ends_at before starts_at is rejected', '23514',
    $$INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '2030-02-01', '2030-01-01', 1000)$$);
SELECT pg_temp.expect_error('subscriptions: zero-length period is rejected', '23514',
    $$INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '2030-01-01', '2030-01-01', 1000)$$);
SELECT pg_temp.expect_error('subscriptions: negative price is rejected', '23514',
    $$INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '2030-01-01', '2030-02-01', -1)$$);
SELECT pg_temp.expect_error('subscriptions: unknown status is rejected', '23514',
    $$INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents, status) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '2030-01-01', '2030-02-01', 1000, 'expired')$$);
SELECT pg_temp.expect_error('subscriptions: lowercase currency is rejected', '23514',
    $$INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents, currency) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '2030-01-01', '2030-02-01', 1000, 'uah')$$);
SELECT pg_temp.expect_error('subscriptions: unknown tariff is rejected', '23503',
    $$INSERT INTO subscriptions (client_id, tariff_id, starts_at, ends_at, price_cents) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000000', '2030-01-01', '2030-02-01', 1000)$$);

SELECT pg_temp.expect_ok('subscriptions: base subscription on spot T-01 is allowed',
    $$INSERT INTO subscriptions (id, client_id, tariff_id, parking_spot_id, starts_at, ends_at, price_cents)
      VALUES ('99999999-0000-4000-8000-000000000001', 'aaaaaaaa-0000-4000-8000-000000000001', 'cccccccc-0000-4000-8000-000000000001', 'bbbbbbbb-0000-4000-8000-000000000001', '2030-01-01', '2030-02-01', 1000)$$);
SELECT pg_temp.expect_constraint('subscriptions: overlapping period on same spot is rejected', 'subscriptions_spot_no_overlap',
    $$INSERT INTO subscriptions (client_id, parking_spot_id, starts_at, ends_at, price_cents)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'bbbbbbbb-0000-4000-8000-000000000001', '2030-01-15', '2030-03-01', 1000)$$);
SELECT pg_temp.expect_constraint('subscriptions: contained period on same spot is rejected', 'subscriptions_spot_no_overlap',
    $$INSERT INTO subscriptions (client_id, parking_spot_id, starts_at, ends_at, price_cents)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'bbbbbbbb-0000-4000-8000-000000000001', '2030-01-10', '2030-01-20', 1000)$$);
SELECT pg_temp.expect_constraint('subscriptions: overlapping suspended subscription is rejected', 'subscriptions_spot_no_overlap',
    $$INSERT INTO subscriptions (client_id, parking_spot_id, starts_at, ends_at, price_cents, status)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'bbbbbbbb-0000-4000-8000-000000000001', '2030-01-15', '2030-03-01', 1000, 'suspended')$$);
SELECT pg_temp.expect_ok('subscriptions: overlapping cancelled subscription is allowed',
    $$INSERT INTO subscriptions (id, client_id, parking_spot_id, starts_at, ends_at, price_cents, status)
      VALUES ('99999999-0000-4000-8000-000000000002', 'aaaaaaaa-0000-4000-8000-000000000002', 'bbbbbbbb-0000-4000-8000-000000000001', '2030-01-15', '2030-03-01', 1000, 'cancelled')$$);
SELECT pg_temp.expect_ok('subscriptions: adjacent period on same spot is allowed',
    $$INSERT INTO subscriptions (id, client_id, parking_spot_id, starts_at, ends_at, price_cents)
      VALUES ('99999999-0000-4000-8000-000000000003', 'aaaaaaaa-0000-4000-8000-000000000002', 'bbbbbbbb-0000-4000-8000-000000000001', '2030-02-01', '2030-03-01', 1000)$$);
SELECT pg_temp.expect_constraint('subscriptions: reactivating overlapping cancelled subscription is rejected', 'subscriptions_spot_no_overlap',
    $$UPDATE subscriptions SET status = 'active' WHERE id = '99999999-0000-4000-8000-000000000002'$$);
SELECT pg_temp.expect_constraint('subscriptions: extending period into a neighbour is rejected', 'subscriptions_spot_no_overlap',
    $$UPDATE subscriptions SET ends_at = '2030-02-15' WHERE id = '99999999-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_ok('subscriptions: same period on a different spot is allowed',
    $$INSERT INTO subscriptions (client_id, parking_spot_id, starts_at, ends_at, price_cents)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'bbbbbbbb-0000-4000-8000-000000000002', '2030-01-01', '2030-02-01', 1000)$$);
SELECT pg_temp.expect_ok('subscriptions: overlapping subscriptions without a spot are allowed',
    $$INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '2030-01-01', '2030-02-01', 1000),
             ('aaaaaaaa-0000-4000-8000-000000000002', '2030-01-01', '2030-02-01', 1000)$$);

SELECT pg_temp.expect_constraint('gates: latitude without longitude is rejected', 'gates_coordinates_pair',
    $$INSERT INTO gates (code, name, latitude, geofence_radius_m) VALUES ('TEST_G2', 'X', 50.45, 50)$$);
SELECT pg_temp.expect_constraint('gates: longitude without latitude is rejected', 'gates_coordinates_pair',
    $$INSERT INTO gates (code, name, longitude) VALUES ('TEST_G2', 'X', 30.52)$$);
SELECT pg_temp.expect_constraint('gates: coordinates without geofence radius are rejected', 'gates_geofence_complete',
    $$INSERT INTO gates (code, name, latitude, longitude) VALUES ('TEST_G2', 'X', 50.45, 30.52)$$);
SELECT pg_temp.expect_constraint('gates: geofence radius without coordinates is rejected', 'gates_geofence_complete',
    $$INSERT INTO gates (code, name, geofence_radius_m) VALUES ('TEST_G2', 'X', 50)$$);
SELECT pg_temp.expect_constraint('gates: latitude out of range is rejected', 'gates_latitude_check',
    $$INSERT INTO gates (code, name, latitude, longitude, geofence_radius_m) VALUES ('TEST_G2', 'X', 91, 30.52, 50)$$);
SELECT pg_temp.expect_constraint('gates: longitude out of range is rejected', 'gates_longitude_check',
    $$INSERT INTO gates (code, name, latitude, longitude, geofence_radius_m) VALUES ('TEST_G2', 'X', 50.45, 181, 50)$$);
SELECT pg_temp.expect_constraint('gates: non-positive geofence radius is rejected', 'gates_geofence_radius_m_check',
    $$INSERT INTO gates (code, name, latitude, longitude, geofence_radius_m) VALUES ('TEST_G2', 'X', 50.45, 30.52, 0)$$);
SELECT pg_temp.expect_error('gates: lowercase code is rejected', '23514',
    $$INSERT INTO gates (code, name) VALUES ('main', 'X')$$);
SELECT pg_temp.expect_error('gates: unknown direction is rejected', '23514',
    $$INSERT INTO gates (code, name, direction) VALUES ('TEST_G2', 'X', 'sideways')$$);
SELECT pg_temp.expect_error('gates: unknown status is rejected', '23514',
    $$INSERT INTO gates (code, name, status) VALUES ('TEST_G2', 'X', 'broken')$$);
SELECT pg_temp.expect_error('gates: duplicate code is rejected', '23505',
    $$INSERT INTO gates (code, name) VALUES ('TEST_GATE', 'X')$$);
SELECT pg_temp.expect_ok('gates: gate with full geofence is allowed',
    $$INSERT INTO gates (code, name, latitude, longitude, geofence_radius_m) VALUES ('TEST_G3', 'X', -33.868800, 151.209300, 25)$$);
SELECT pg_temp.expect_ok('gates: gate without any location is allowed',
    $$INSERT INTO gates (code, name) VALUES ('TEST_G4', 'X')$$);
SELECT pg_temp.expect_constraint('gates: removing radius from a located gate is rejected', 'gates_geofence_complete',
    $$UPDATE gates SET geofence_radius_m = NULL WHERE code = 'TEST_G3'$$);
SELECT pg_temp.expect_ok('gates: clearing the whole location at once is allowed',
    $$UPDATE gates SET latitude = NULL, longitude = NULL, geofence_radius_m = NULL WHERE code = 'TEST_G3'$$);

SELECT pg_temp.expect_ok('gate requests: pending request with own device and vehicle is allowed',
    $$INSERT INTO gate_open_requests (id, client_id, gate_id, device_id, vehicle_id)
      VALUES ('77777777-0000-4000-8000-000000000001', 'aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'ffffffff-0000-4000-8000-000000000001', 'eeeeeeee-0000-4000-8000-000000000001')$$);
SELECT pg_temp.assert_true('gate requests: default status is pending and unresolved',
    (SELECT status = 'pending' AND resolved_at IS NULL AND requested_at = now() AND idempotency_key IS NULL
     FROM gate_open_requests WHERE id = '77777777-0000-4000-8000-000000000001'));
SELECT pg_temp.expect_constraint('gate requests: another client''s device is rejected', 'gate_open_requests_device_fkey',
    $$INSERT INTO gate_open_requests (client_id, gate_id, device_id, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'dddddddd-0000-4000-8000-000000000002', 'ffffffff-0000-4000-8000-000000000001', 'failed', now())$$);
SELECT pg_temp.expect_constraint('gate requests: another client''s vehicle is rejected', 'gate_open_requests_vehicle_fkey',
    $$INSERT INTO gate_open_requests (client_id, gate_id, vehicle_id, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'dddddddd-0000-4000-8000-000000000002', 'eeeeeeee-0000-4000-8000-000000000001', 'failed', now())$$);
SELECT pg_temp.expect_constraint('gate requests: unknown device is rejected', 'gate_open_requests_device_fkey',
    $$INSERT INTO gate_open_requests (client_id, gate_id, device_id, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000000', 'failed', now())$$);
SELECT pg_temp.expect_ok('gate requests: second client with own device and vehicle is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, device_id, vehicle_id, status, denial_reason, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'dddddddd-0000-4000-8000-000000000002', 'ffffffff-0000-4000-8000-000000000011', 'eeeeeeee-0000-4000-8000-000000000011', 'denied', 'client_inactive', now())$$);
SELECT pg_temp.expect_constraint('gate requests: switching to another client''s vehicle on update is rejected', 'gate_open_requests_vehicle_fkey',
    $$UPDATE gate_open_requests SET vehicle_id = 'eeeeeeee-0000-4000-8000-000000000011' WHERE id = '77777777-0000-4000-8000-000000000001'$$);

SELECT pg_temp.expect_constraint('gate requests: denied without reason is rejected', 'gate_open_requests_denial_reason_matches',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'denied', now())$$);
SELECT pg_temp.expect_constraint('gate requests: reason on non-denied status is rejected', 'gate_open_requests_denial_reason_matches',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, denial_reason, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', 'out_of_range', now())$$);
SELECT pg_temp.expect_constraint('gate requests: opened without resolved_at is rejected', 'gate_open_requests_resolved_matches',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened')$$);
SELECT pg_temp.expect_constraint('gate requests: pending with resolved_at is rejected', 'gate_open_requests_resolved_matches',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'pending', now())$$);
SELECT pg_temp.expect_constraint('gate requests: sent with resolved_at is rejected', 'gate_open_requests_resolved_matches',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'sent', now())$$);
SELECT pg_temp.expect_constraint('gate requests: resolved_at before requested_at is rejected', 'gate_open_requests_resolved_after_request',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, requested_at, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), now() - interval '1 minute')$$);
SELECT pg_temp.expect_error('gate requests: unknown status is rejected', '23514',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'closed', now())$$);
SELECT pg_temp.expect_error('gate requests: unknown denial reason is rejected', '23514',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, denial_reason, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'denied', 'bad_weather', now())$$);
SELECT pg_temp.expect_constraint('gate requests: latitude without longitude is rejected', 'gate_open_requests_coordinates_pair',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.45)$$);
SELECT pg_temp.expect_constraint('gate requests: latitude out of range is rejected', 'gate_open_requests_client_latitude_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), -91, 30.52)$$);
SELECT pg_temp.expect_constraint('gate requests: unknown gate is rejected', 'gate_open_requests_gate_id_fkey',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000000', 'opened', now())$$);

SELECT pg_temp.expect_constraint('gate requests: negative location accuracy is rejected', 'gate_open_requests_location_accuracy_m_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude, location_accuracy_m)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.45, 30.52, -1)$$);
SELECT pg_temp.expect_constraint('gate requests: NaN location accuracy is rejected', 'gate_open_requests_location_accuracy_m_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude, location_accuracy_m)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.45, 30.52, 'NaN'::real)$$);
SELECT pg_temp.expect_constraint('gate requests: infinite location accuracy is rejected', 'gate_open_requests_location_accuracy_m_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude, location_accuracy_m)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.45, 30.52, 'Infinity'::real)$$);
SELECT pg_temp.expect_ok('gate requests: zero location accuracy is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude, location_accuracy_m)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.45, 30.52, 0)$$);
SELECT pg_temp.expect_ok('gate requests: fractional location accuracy is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude, location_accuracy_m)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.45, 30.52, 12.5::real)$$);
SELECT pg_temp.expect_constraint('gate requests: accuracy without coordinates is rejected', 'gate_open_requests_location_meta_requires_coordinates',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, location_accuracy_m)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 10)$$);
SELECT pg_temp.expect_constraint('gate requests: captured_at without coordinates is rejected', 'gate_open_requests_location_meta_requires_coordinates',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, location_captured_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), now())$$);
SELECT pg_temp.expect_ok('gate requests: full location fix with accuracy and capture time is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude, location_accuracy_m, location_captured_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.450100, 30.523400, 12.5, now() - interval '3 seconds')$$);
SELECT pg_temp.expect_ok('gate requests: coordinates without accuracy metadata are allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at, client_latitude, client_longitude)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'opened', now(), 50.450100, 30.523400)$$);
SELECT pg_temp.expect_constraint('gate requests: dropping coordinates while keeping accuracy is rejected', 'gate_open_requests_location_meta_requires_coordinates',
    $$UPDATE gate_open_requests SET client_latitude = NULL, client_longitude = NULL WHERE location_accuracy_m = 12.5 AND client_id = 'aaaaaaaa-0000-4000-8000-000000000001'$$);

SELECT pg_temp.expect_ok('gate requests: request with idempotency key is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, idempotency_key, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', '12121212-0000-4000-8000-000000000001', 'opened', now())$$);
SELECT pg_temp.expect_constraint('gate requests: duplicate idempotency key for the same client is rejected', 'gate_open_requests_idempotency_unique',
    $$INSERT INTO gate_open_requests (client_id, gate_id, idempotency_key, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000002', '12121212-0000-4000-8000-000000000001', 'opened', now())$$);
SELECT pg_temp.expect_ok('gate requests: same idempotency key for another client is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, idempotency_key, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'dddddddd-0000-4000-8000-000000000001', '12121212-0000-4000-8000-000000000001', 'opened', now())$$);
SELECT pg_temp.expect_ok('gate requests: requests without idempotency key are not constrained',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'failed', now()),
             ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'expired', now())$$);

SELECT pg_temp.expect_constraint('gate requests: second pending request to the same gate is rejected', 'gate_open_requests_in_flight_unique',
    $$INSERT INTO gate_open_requests (client_id, gate_id) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001')$$);
SELECT pg_temp.expect_constraint('gate requests: sent request while another is pending is rejected', 'gate_open_requests_in_flight_unique',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001', 'sent')$$);
SELECT pg_temp.expect_ok('gate requests: pending request to another gate is allowed',
    $$INSERT INTO gate_open_requests (id, client_id, gate_id) VALUES ('77777777-0000-4000-8000-000000000002', 'aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000002')$$);
SELECT pg_temp.expect_ok('gate requests: pending request from another client to the same gate is allowed',
    $$INSERT INTO gate_open_requests (id, client_id, gate_id) VALUES ('77777777-0000-4000-8000-000000000003', 'aaaaaaaa-0000-4000-8000-000000000002', 'dddddddd-0000-4000-8000-000000000001')$$);
SELECT pg_temp.expect_constraint('gate requests: resolving pending request without resolved_at is rejected', 'gate_open_requests_resolved_matches',
    $$UPDATE gate_open_requests SET status = 'opened' WHERE id = '77777777-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_ok('gate requests: moving pending request to sent is allowed',
    $$UPDATE gate_open_requests SET status = 'sent' WHERE id = '77777777-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_constraint('gate requests: sent request still blocks a new pending one', 'gate_open_requests_in_flight_unique',
    $$INSERT INTO gate_open_requests (client_id, gate_id) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001')$$);
SELECT pg_temp.expect_ok('gate requests: resolving sent request as opened is allowed',
    $$UPDATE gate_open_requests SET status = 'opened', resolved_at = now() WHERE id = '77777777-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_ok('gate requests: new pending request after resolution is allowed',
    $$INSERT INTO gate_open_requests (id, client_id, gate_id) VALUES ('77777777-0000-4000-8000-000000000004', 'aaaaaaaa-0000-4000-8000-000000000001', 'dddddddd-0000-4000-8000-000000000001')$$);
SELECT pg_temp.expect_constraint('gate requests: reopening a resolved request while another is in flight is rejected', 'gate_open_requests_in_flight_unique',
    $$UPDATE gate_open_requests SET status = 'pending', resolved_at = NULL WHERE id = '77777777-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_ok('gate requests: expiring the in-flight request is allowed',
    $$UPDATE gate_open_requests SET status = 'expired', resolved_at = now() WHERE id = '77777777-0000-4000-8000-000000000004'$$);

SELECT pg_temp.expect_error('client_devices: duplicate device for same client is rejected', '23505',
    $$INSERT INTO client_devices (client_id, device_uid) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-1')$$);
SELECT pg_temp.expect_ok('client_devices: same device uid for another client is allowed',
    $$INSERT INTO client_devices (client_id, device_uid) VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'TEST-DEVICE-1')$$);
SELECT pg_temp.expect_error('client_devices: unknown platform is rejected', '23514',
    $$INSERT INTO client_devices (client_id, device_uid, platform) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-9', 'windows')$$);
SELECT pg_temp.expect_error('client_devices: empty device uid is rejected', '23514',
    $$INSERT INTO client_devices (client_id, device_uid) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', '')$$);
SELECT pg_temp.expect_ok('client_devices: device with push token is allowed',
    $$INSERT INTO client_devices (client_id, device_uid, push_token) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-P1', 'push-token-1')$$);
SELECT pg_temp.expect_constraint('client_devices: duplicate push token is rejected', 'client_devices_push_token_unique',
    $$INSERT INTO client_devices (client_id, device_uid, push_token) VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'TEST-DEVICE-P2', 'push-token-1')$$);
SELECT pg_temp.expect_ok('client_devices: several devices without push token are allowed',
    $$INSERT INTO client_devices (client_id, device_uid) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-N1'), ('aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-N2')$$);
SELECT pg_temp.expect_error('client_devices: empty push token is rejected', '23514',
    $$INSERT INTO client_devices (client_id, device_uid, push_token) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'TEST-DEVICE-P3', '')$$);
SELECT pg_temp.expect_constraint('client_devices: assigning a used push token to another device is rejected', 'client_devices_push_token_unique',
    $$UPDATE client_devices SET push_token = 'push-token-1' WHERE device_uid = 'TEST-DEVICE-N1'$$);
SELECT pg_temp.expect_ok('client_devices: clearing a push token is allowed',
    $$UPDATE client_devices SET push_token = NULL WHERE push_token = 'push-token-1'$$);
SELECT pg_temp.expect_ok('client_devices: cleared push token can be reused by another device',
    $$UPDATE client_devices SET push_token = 'push-token-1' WHERE device_uid = 'TEST-DEVICE-N1'$$);

SELECT pg_temp.expect_error('client_sessions: expiry not after creation is rejected', '23514',
    $$INSERT INTO client_sessions (client_id, refresh_token_hash, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'token-hash-0', now())$$);
SELECT pg_temp.expect_ok('client_sessions: valid session on own device is allowed',
    $$INSERT INTO client_sessions (client_id, device_id, refresh_token_hash, ip_address, expires_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'ffffffff-0000-4000-8000-000000000001', 'token-hash-1', '10.0.0.1', now() + interval '30 days')$$);
SELECT pg_temp.expect_ok('client_sessions: session without device is allowed',
    $$INSERT INTO client_sessions (client_id, refresh_token_hash, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'token-hash-5', now() + interval '30 days')$$);
SELECT pg_temp.expect_constraint('client_sessions: another client''s device is rejected', 'client_sessions_device_fkey',
    $$INSERT INTO client_sessions (client_id, device_id, refresh_token_hash, expires_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'ffffffff-0000-4000-8000-000000000001', 'token-hash-6', now() + interval '30 days')$$);
SELECT pg_temp.expect_error('client_sessions: duplicate refresh token hash is rejected', '23505',
    $$INSERT INTO client_sessions (client_id, refresh_token_hash, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000002', 'token-hash-1', now() + interval '30 days')$$);
SELECT pg_temp.expect_error('client_sessions: invalid ip address is rejected', '22P02',
    $$INSERT INTO client_sessions (client_id, refresh_token_hash, ip_address, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'token-hash-2', 'not-an-ip', now() + interval '1 day')$$);

SELECT pg_temp.expect_error('verification codes: unknown purpose is rejected', '23514',
    $$INSERT INTO client_verification_codes (client_id, purpose, code_hash, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'login', 'h', now() + interval '10 minutes')$$);
SELECT pg_temp.expect_error('verification codes: negative attempts are rejected', '23514',
    $$INSERT INTO client_verification_codes (client_id, purpose, code_hash, attempts, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'password_reset', 'h', -1, now() + interval '10 minutes')$$);
SELECT pg_temp.expect_error('verification codes: expiry not after creation is rejected', '23514',
    $$INSERT INTO client_verification_codes (client_id, purpose, code_hash, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'password_reset', 'h', now() - interval '1 minute')$$);
SELECT pg_temp.expect_ok('verification codes: valid code is allowed',
    $$INSERT INTO client_verification_codes (client_id, purpose, code_hash, expires_at) VALUES ('aaaaaaaa-0000-4000-8000-000000000001', 'activation', 'h', now() + interval '10 minutes')$$);

DO $do$
BEGIN
    INSERT INTO clients (id, phone, password_hash, first_name, last_name, status) VALUES
        ('aaaaaaaa-0000-4000-8000-000000000021', '+380990000021', 'hash', 'Вид', 'Активний', 'active'),
        ('aaaaaaaa-0000-4000-8000-000000000022', '+380990000022', 'hash', 'Вид', 'Заблокований', 'blocked'),
        ('aaaaaaaa-0000-4000-8000-000000000023', '+380990000023', NULL, 'Вид', 'Очікує', 'pending');

    INSERT INTO subscriptions (id, client_id, starts_at, ends_at, status, price_cents) VALUES
        ('66666666-0000-4000-8000-000000000001', 'aaaaaaaa-0000-4000-8000-000000000021', now() - interval '1 day', now() + interval '1 day', 'active', 100),
        ('66666666-0000-4000-8000-000000000002', 'aaaaaaaa-0000-4000-8000-000000000022', now() - interval '1 day', now() + interval '1 day', 'active', 100),
        ('66666666-0000-4000-8000-000000000003', 'aaaaaaaa-0000-4000-8000-000000000021', now() - interval '10 days', now() - interval '1 day', 'active', 100),
        ('66666666-0000-4000-8000-000000000004', 'aaaaaaaa-0000-4000-8000-000000000021', now() + interval '1 day', now() + interval '10 days', 'active', 100),
        ('66666666-0000-4000-8000-000000000005', 'aaaaaaaa-0000-4000-8000-000000000021', now() - interval '1 day', now() + interval '1 day', 'suspended', 100),
        ('66666666-0000-4000-8000-000000000006', 'aaaaaaaa-0000-4000-8000-000000000021', now() - interval '1 day', now() + interval '1 day', 'cancelled', 100),
        ('66666666-0000-4000-8000-000000000007', 'aaaaaaaa-0000-4000-8000-000000000021', now() - interval '1 day', now(), 'active', 100),
        ('66666666-0000-4000-8000-000000000008', 'aaaaaaaa-0000-4000-8000-000000000021', now(), now() + interval '1 day', 'active', 100),
        ('66666666-0000-4000-8000-000000000009', 'aaaaaaaa-0000-4000-8000-000000000023', now() - interval '1 day', now() + interval '1 day', 'active', 100);

    PERFORM pg_temp.assert_true('active_subscriptions: current active subscription is included',
        EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000001'));
    PERFORM pg_temp.assert_true('active_subscriptions: blocked client is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000002'));
    PERFORM pg_temp.assert_true('active_subscriptions: expired subscription is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000003'));
    PERFORM pg_temp.assert_true('active_subscriptions: future subscription is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000004'));
    PERFORM pg_temp.assert_true('active_subscriptions: suspended subscription is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000005'));
    PERFORM pg_temp.assert_true('active_subscriptions: cancelled subscription is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000006'));
    PERFORM pg_temp.assert_true('active_subscriptions: subscription ending exactly now is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000007'));
    PERFORM pg_temp.assert_true('active_subscriptions: subscription starting exactly now is included',
        EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000008'));
    PERFORM pg_temp.assert_true('active_subscriptions: pending client is excluded',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE id = '66666666-0000-4000-8000-000000000009'));

    UPDATE clients SET status = 'blocked' WHERE id = 'aaaaaaaa-0000-4000-8000-000000000021';
    PERFORM pg_temp.assert_true('active_subscriptions: blocking a client removes access immediately',
        NOT EXISTS (SELECT 1 FROM active_subscriptions WHERE client_id = 'aaaaaaaa-0000-4000-8000-000000000021'));
END
$do$;

SELECT pg_temp.assert_true('updated_at: every table with updated_at has a BEFORE UPDATE row trigger calling set_updated_at',
    NOT EXISTS (
        SELECT 1
        FROM information_schema.columns col
        JOIN information_schema.tables t
          ON t.table_schema = col.table_schema
         AND t.table_name = col.table_name
         AND t.table_type = 'BASE TABLE'
        WHERE col.table_schema = 'public'
          AND col.column_name = 'updated_at'
          AND NOT EXISTS (
              SELECT 1
              FROM pg_trigger tg
              JOIN pg_proc p ON p.oid = tg.tgfoid
              WHERE tg.tgrelid = format('public.%I', col.table_name)::regclass
                AND p.proname = 'set_updated_at'
                AND NOT tg.tgisinternal
                AND tg.tgtype & 1 = 1
                AND tg.tgtype & 2 = 2
                AND tg.tgtype & 16 = 16
          )
    ));

DO $do$
DECLARE
    v_created timestamptz;
    v_updated timestamptz;
BEGIN
    INSERT INTO clients (id, phone, first_name, last_name, created_at, updated_at)
    VALUES ('aaaaaaaa-0000-4000-8000-000000000009', '+380990000009', 'Час', 'Тест', now() - interval '1 day', now() - interval '1 day');
    UPDATE clients SET first_name = 'Оновлено' WHERE id = 'aaaaaaaa-0000-4000-8000-000000000009';
    SELECT created_at, updated_at INTO v_created, v_updated FROM clients WHERE id = 'aaaaaaaa-0000-4000-8000-000000000009';
    PERFORM pg_temp.assert_true('updated_at: update bumps clients.updated_at', v_updated = now());
    PERFORM pg_temp.assert_true('updated_at: update keeps clients.created_at', v_created = now() - interval '1 day');

    INSERT INTO gates (id, code, name, created_at, updated_at)
    VALUES ('dddddddd-0000-4000-8000-000000000009', 'TEST_TS', 'Час', now() - interval '1 day', now() - interval '1 day');
    UPDATE gates SET status = 'maintenance' WHERE id = 'dddddddd-0000-4000-8000-000000000009';
    SELECT updated_at INTO v_updated FROM gates WHERE id = 'dddddddd-0000-4000-8000-000000000009';
    PERFORM pg_temp.assert_true('updated_at: update bumps gates.updated_at', v_updated = now());

    UPDATE subscriptions SET updated_at = now() - interval '1 day' WHERE id = '99999999-0000-4000-8000-000000000001';
    SELECT updated_at INTO v_updated FROM subscriptions WHERE id = '99999999-0000-4000-8000-000000000001';
    PERFORM pg_temp.assert_true('updated_at: explicit updated_at is overridden by trigger', v_updated = now());
END
$do$;

DO $do$
DECLARE
    v_client constant uuid := 'aaaaaaaa-0000-4000-8000-000000000003';
BEGIN
    INSERT INTO vehicles (client_id, plate_number) VALUES (v_client, 'TT0003TT');
    INSERT INTO client_devices (id, client_id, device_uid) VALUES ('ffffffff-0000-4000-8000-000000000003', v_client, 'TEST-DEVICE-3');
    INSERT INTO client_sessions (client_id, device_id, refresh_token_hash, expires_at) VALUES (v_client, 'ffffffff-0000-4000-8000-000000000003', 'token-hash-3', now() + interval '1 day');
    INSERT INTO client_sessions (client_id, refresh_token_hash, expires_at) VALUES (v_client, 'token-hash-3b', now() + interval '1 day');
    INSERT INTO client_verification_codes (client_id, purpose, code_hash, expires_at) VALUES (v_client, 'password_reset', 'h', now() + interval '10 minutes');

    DELETE FROM clients WHERE id = v_client;

    PERFORM pg_temp.assert_true('cascade: deleting client without history removes the client', NOT EXISTS (SELECT 1 FROM clients WHERE id = v_client));
    PERFORM pg_temp.assert_true('cascade: deleting client removes vehicles', NOT EXISTS (SELECT 1 FROM vehicles WHERE client_id = v_client));
    PERFORM pg_temp.assert_true('cascade: deleting client removes devices', NOT EXISTS (SELECT 1 FROM client_devices WHERE client_id = v_client));
    PERFORM pg_temp.assert_true('cascade: deleting client removes sessions', NOT EXISTS (SELECT 1 FROM client_sessions WHERE client_id = v_client));
    PERFORM pg_temp.assert_true('cascade: deleting client removes verification codes', NOT EXISTS (SELECT 1 FROM client_verification_codes WHERE client_id = v_client));
END
$do$;

INSERT INTO subscriptions (client_id, starts_at, ends_at, price_cents)
VALUES ('aaaaaaaa-0000-4000-8000-000000000004', '2030-01-01', '2030-02-01', 1000);

INSERT INTO gate_open_requests (client_id, gate_id, status, resolved_at)
VALUES ('aaaaaaaa-0000-4000-8000-000000000005', 'dddddddd-0000-4000-8000-000000000001', 'opened', now());

SELECT pg_temp.expect_constraint('restrict: deleting client with subscriptions is rejected', 'subscriptions_client_id_fkey',
    $$DELETE FROM clients WHERE id = 'aaaaaaaa-0000-4000-8000-000000000004'$$);
SELECT pg_temp.expect_constraint('restrict: deleting client with gate requests is rejected', 'gate_open_requests_client_id_fkey',
    $$DELETE FROM clients WHERE id = 'aaaaaaaa-0000-4000-8000-000000000005'$$);
SELECT pg_temp.assert_true('restrict: rejected client deletion keeps the history',
    EXISTS (SELECT 1 FROM subscriptions WHERE client_id = 'aaaaaaaa-0000-4000-8000-000000000004')
    AND EXISTS (SELECT 1 FROM gate_open_requests WHERE client_id = 'aaaaaaaa-0000-4000-8000-000000000005'));

DO $do$
DECLARE
    v_client constant uuid := 'aaaaaaaa-0000-4000-8000-000000000001';
    v_request uuid;
BEGIN
    INSERT INTO vehicles (id, client_id, plate_number) VALUES ('eeeeeeee-0000-4000-8000-000000000002', v_client, 'TT0002TT');
    INSERT INTO client_devices (id, client_id, device_uid) VALUES ('ffffffff-0000-4000-8000-000000000002', v_client, 'TEST-DEVICE-2');
    INSERT INTO client_sessions (client_id, device_id, refresh_token_hash, expires_at) VALUES (v_client, 'ffffffff-0000-4000-8000-000000000002', 'token-hash-4', now() + interval '1 day');
    INSERT INTO gate_open_requests (client_id, gate_id, device_id, vehicle_id, status, resolved_at)
    VALUES (v_client, 'dddddddd-0000-4000-8000-000000000001', 'ffffffff-0000-4000-8000-000000000002', 'eeeeeeee-0000-4000-8000-000000000002', 'failed', now())
    RETURNING id INTO v_request;

    DELETE FROM client_devices WHERE id = 'ffffffff-0000-4000-8000-000000000002';
    DELETE FROM vehicles WHERE id = 'eeeeeeee-0000-4000-8000-000000000002';

    PERFORM pg_temp.assert_true('set null: deleting device keeps gate request with null device_id and same client',
        EXISTS (SELECT 1 FROM gate_open_requests WHERE id = v_request AND device_id IS NULL AND client_id = v_client));
    PERFORM pg_temp.assert_true('set null: deleting vehicle keeps gate request with null vehicle_id and same client',
        EXISTS (SELECT 1 FROM gate_open_requests WHERE id = v_request AND vehicle_id IS NULL AND client_id = v_client));
    PERFORM pg_temp.assert_true('cascade: deleting device removes its sessions',
        NOT EXISTS (SELECT 1 FROM client_sessions WHERE refresh_token_hash = 'token-hash-4'));
END
$do$;

SELECT pg_temp.expect_constraint('vehicles: reassigning a vehicle with gate history to another client is rejected', 'gate_open_requests_vehicle_fkey',
    $$UPDATE vehicles SET client_id = 'aaaaaaaa-0000-4000-8000-000000000002' WHERE id = 'eeeeeeee-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_error('client_devices: reassigning a device with history to another client is rejected', '23503',
    $$UPDATE client_devices SET client_id = 'aaaaaaaa-0000-4000-8000-000000000002', device_uid = 'TEST-DEVICE-MOVED' WHERE id = 'ffffffff-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_ok('client_devices: reassigning a device without history is allowed',
    $$UPDATE client_devices SET client_id = 'aaaaaaaa-0000-4000-8000-000000000002' WHERE device_uid = 'TEST-DEVICE-N2'$$);

SELECT pg_temp.expect_constraint('restrict: deleting gate with requests is rejected', 'gate_open_requests_gate_id_fkey',
    $$DELETE FROM gates WHERE id = 'dddddddd-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_ok('restrict: deleting gate without requests is allowed',
    $$DELETE FROM gates WHERE code IN ('TEST_G3', 'TEST_G4')$$);
SELECT pg_temp.expect_constraint('restrict: deleting tariff used by subscription is rejected', 'subscriptions_tariff_id_fkey',
    $$DELETE FROM tariffs WHERE id = 'cccccccc-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_constraint('restrict: deleting spot used by subscription is rejected', 'subscriptions_parking_spot_id_fkey',
    $$DELETE FROM parking_spots WHERE id = 'bbbbbbbb-0000-4000-8000-000000000001'$$);

SELECT pg_temp.finish();
ROLLBACK;
