\set ON_ERROR_STOP on
BEGIN;
\ir lib/helpers.sql

INSERT INTO clients (id, phone, password_hash, first_name, last_name, status) VALUES
    ('aaaaaaaa-0000-4000-8000-000000000101', '+380990000101', 'hash', 'Камера', 'Один', 'active'),
    ('aaaaaaaa-0000-4000-8000-000000000102', '+380990000102', 'hash', 'Камера', 'Два', 'active'),
    ('aaaaaaaa-0000-4000-8000-000000000103', '+380990000103', 'hash', 'Камера', 'Три', 'active');

INSERT INTO gates (id, code, name, direction) VALUES
    ('dddddddd-0000-4000-8000-000000000101', 'TEST_CAM_IN', 'Тестовий вʼїзд', 'entry'),
    ('dddddddd-0000-4000-8000-000000000102', 'TEST_CAM_OUT', 'Тестовий виїзд', 'exit'),
    ('dddddddd-0000-4000-8000-000000000103', 'TEST_CAM_SPARE', 'Запасні ворота', 'both');

INSERT INTO vehicles (id, client_id, plate_number) VALUES
    ('eeeeeeee-0000-4000-8000-000000000101', 'aaaaaaaa-0000-4000-8000-000000000101', 'TC0101TC'),
    ('eeeeeeee-0000-4000-8000-000000000102', 'aaaaaaaa-0000-4000-8000-000000000102', 'TC0102TC'),
    ('eeeeeeee-0000-4000-8000-000000000103', 'aaaaaaaa-0000-4000-8000-000000000103', 'TC0103TC');

INSERT INTO gate_devices (id, gate_id, name, api_key_hash) VALUES
    ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'Камера вʼїзду', encode(sha256('test-camera-in'::bytea), 'hex')),
    ('13131313-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000102', 'Камера виїзду', encode(sha256('test-camera-out'::bytea), 'hex'));

INSERT INTO gate_open_requests (id, client_id, gate_id, vehicle_id, source, status, denial_reason, resolved_at) VALUES
    ('77777777-0000-4000-8000-000000000101', 'aaaaaaaa-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'eeeeeeee-0000-4000-8000-000000000101', 'camera', 'opened', NULL, now()),
    ('77777777-0000-4000-8000-000000000102', 'aaaaaaaa-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'eeeeeeee-0000-4000-8000-000000000101', 'camera', 'denied', 'no_active_subscription', now());

SELECT pg_temp.expect_ok('gate_devices: second camera on the same gate is allowed',
    $$INSERT INTO gate_devices (id, gate_id, name, api_key_hash)
      VALUES ('13131313-0000-4000-8000-000000000103', 'dddddddd-0000-4000-8000-000000000101', 'Друга камера', encode(sha256('test-camera-extra'::bytea), 'hex'))$$);
SELECT pg_temp.assert_true('gate_devices: new camera is an active plate camera that was never seen',
    (SELECT kind = 'plate_camera' AND is_active AND last_seen_at IS NULL AND created_at = now() AND updated_at = now()
     FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000103'));
SELECT pg_temp.expect_constraint('gate_devices: duplicate id is rejected', 'gate_devices_pkey',
    $$INSERT INTO gate_devices (id, gate_id, name, api_key_hash)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'X', encode(sha256('test-camera-pk'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: unknown kind is rejected', 'gate_devices_kind_check',
    $$INSERT INTO gate_devices (gate_id, name, kind, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', 'rfid_reader', encode(sha256('test-kind'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: uppercase kind is rejected', 'gate_devices_kind_check',
    $$INSERT INTO gate_devices (gate_id, name, kind, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', 'PLATE_CAMERA', encode(sha256('test-kind'::bytea), 'hex'))$$);
SELECT pg_temp.expect_error('gate_devices: missing kind is rejected', '23502',
    $$INSERT INTO gate_devices (gate_id, name, kind, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', NULL, encode(sha256('test-kind'::bytea), 'hex'))$$);

SELECT pg_temp.expect_constraint('gate_devices: empty name is rejected', 'gate_devices_name_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', '', encode(sha256('test-name'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: blank name is rejected', 'gate_devices_name_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', '   ', encode(sha256('test-name'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: name longer than 100 characters is rejected', 'gate_devices_name_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', repeat('к', 101), encode(sha256('test-name'::bytea), 'hex'))$$);
SELECT pg_temp.expect_ok('gate_devices: name of 100 characters is allowed',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000103', repeat('к', 100), encode(sha256('test-name-100'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: renaming a camera to a blank name is rejected', 'gate_devices_name_check',
    $$UPDATE gate_devices SET name = ' ' WHERE id = '13131313-0000-4000-8000-000000000101'$$);
SELECT pg_temp.expect_error('gate_devices: missing name is rejected', '23502',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', NULL, encode(sha256('test-name'::bytea), 'hex'))$$);

SELECT pg_temp.expect_constraint('gate_devices: unknown gate is rejected', 'gate_devices_gate_id_fkey',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('00000000-0000-4000-8000-000000000000', 'X', encode(sha256('test-gate'::bytea), 'hex'))$$);
SELECT pg_temp.expect_error('gate_devices: missing gate is rejected', '23502',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES (NULL, 'X', encode(sha256('test-gate'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: moving a camera to an unknown gate is rejected', 'gate_devices_gate_id_fkey',
    $$UPDATE gate_devices SET gate_id = '00000000-0000-4000-8000-000000000000' WHERE id = '13131313-0000-4000-8000-000000000101'$$);

SELECT pg_temp.expect_constraint('gate_devices: uppercase key hash is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', upper(encode(sha256('test-upper'::bytea), 'hex')))$$);
SELECT pg_temp.expect_constraint('gate_devices: key hash of 63 characters is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', left(encode(sha256('test-short'::bytea), 'hex'), 63))$$);
SELECT pg_temp.expect_constraint('gate_devices: key hash of 65 characters is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', encode(sha256('test-long'::bytea), 'hex') || '0')$$);
SELECT pg_temp.expect_constraint('gate_devices: md5 key hash is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', md5('test-md5'))$$);
SELECT pg_temp.expect_constraint('gate_devices: non-hex key hash is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', repeat('g', 64))$$);
SELECT pg_temp.expect_constraint('gate_devices: raw api key instead of its hash is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', 'camera-secret-key')$$);
SELECT pg_temp.expect_constraint('gate_devices: key hash with a trailing newline is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', encode(sha256('test-newline'::bytea), 'hex') || E'\n')$$);
SELECT pg_temp.expect_constraint('gate_devices: empty key hash is rejected', 'gate_devices_api_key_hash_check',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', '')$$);
SELECT pg_temp.expect_error('gate_devices: missing key hash is rejected', '23502',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000101', 'X', NULL)$$);
SELECT pg_temp.expect_constraint('gate_devices: duplicate key hash is rejected', 'gate_devices_api_key_hash_key',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000103', 'X', encode(sha256('test-camera-in'::bytea), 'hex'))$$);
SELECT pg_temp.expect_constraint('gate_devices: reusing another camera''s key hash on update is rejected', 'gate_devices_api_key_hash_key',
    $$UPDATE gate_devices SET api_key_hash = encode(sha256('test-camera-in'::bytea), 'hex') WHERE id = '13131313-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_ok('gate_devices: rotating a key hash is allowed',
    $$UPDATE gate_devices SET api_key_hash = encode(sha256('test-camera-out-rotated'::bytea), 'hex') WHERE id = '13131313-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_ok('gate_devices: a rotated-out key hash can be reused by another camera',
    $$INSERT INTO gate_devices (gate_id, name, api_key_hash) VALUES ('dddddddd-0000-4000-8000-000000000103', 'X', encode(sha256('test-camera-out'::bytea), 'hex'))$$);

DO $do$
DECLARE
    v_created timestamptz;
    v_updated timestamptz;
BEGIN
    INSERT INTO gate_devices (id, gate_id, name, api_key_hash, created_at, updated_at)
    VALUES ('13131313-0000-4000-8000-000000000109', 'dddddddd-0000-4000-8000-000000000101', 'Камера часу', encode(sha256('test-camera-time'::bytea), 'hex'), now() - interval '1 day', now() - interval '1 day');
    UPDATE gate_devices SET last_seen_at = now() WHERE id = '13131313-0000-4000-8000-000000000109';
    SELECT created_at, updated_at INTO v_created, v_updated FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000109';
    PERFORM pg_temp.assert_true('updated_at: heartbeat bumps gate_devices.updated_at', v_updated = now());
    PERFORM pg_temp.assert_true('updated_at: heartbeat keeps gate_devices.created_at', v_created = now() - interval '1 day');

    UPDATE gate_devices SET is_active = false, updated_at = now() - interval '1 hour' WHERE id = '13131313-0000-4000-8000-000000000109';
    SELECT updated_at INTO v_updated FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000109';
    PERFORM pg_temp.assert_true('updated_at: explicit gate_devices.updated_at is overridden by trigger', v_updated = now());
    PERFORM pg_temp.assert_true('gate_devices: deactivating a camera keeps it in place',
        EXISTS (SELECT 1 FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000109' AND NOT is_active));
END
$do$;

SELECT pg_temp.expect_ok('gate requests: request without source is allowed',
    $$INSERT INTO gate_open_requests (id, client_id, gate_id, status, resolved_at)
      VALUES ('77777777-0000-4000-8000-000000000103', 'aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', 'failed', now())$$);
SELECT pg_temp.assert_true('gate requests: default source is app',
    (SELECT source FROM gate_open_requests WHERE id = '77777777-0000-4000-8000-000000000103') = 'app');
SELECT pg_temp.expect_ok('gate requests: camera source is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, denial_reason, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', 'camera', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_ok('gate requests: explicit app source is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', 'app', 'expired', now())$$);
SELECT pg_temp.expect_constraint('gate requests: unknown source is rejected', 'gate_open_requests_source_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', 'sms', 'failed', now())$$);
SELECT pg_temp.expect_constraint('gate requests: uppercase source is rejected', 'gate_open_requests_source_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', 'CAMERA', 'failed', now())$$);
SELECT pg_temp.expect_constraint('gate requests: empty source is rejected', 'gate_open_requests_source_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', '', 'failed', now())$$);
SELECT pg_temp.expect_error('gate requests: null source is rejected', '23502',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000101', NULL, 'failed', now())$$);
SELECT pg_temp.expect_constraint('gate requests: changing source to an unknown value is rejected', 'gate_open_requests_source_check',
    $$UPDATE gate_open_requests SET source = 'manual' WHERE id = '77777777-0000-4000-8000-000000000103'$$);

SELECT pg_temp.expect_ok('plate_recognitions: opened recognition with vehicle, client and gate request is allowed',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, gate_request_id, decision, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000101', '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC 0101 TC', 'TC0101TC', 0.97,
              'eeeeeeee-0000-4000-8000-000000000101', 'aaaaaaaa-0000-4000-8000-000000000101', '77777777-0000-4000-8000-000000000101', 'opened', now() - interval '2 seconds')$$);
SELECT pg_temp.assert_true('plate_recognitions: created_at defaults to now and captured_at is kept as sent',
    (SELECT created_at = now() AND captured_at = now() - interval '2 seconds' AND reason IS NULL
     FROM plate_recognitions WHERE id = '14141414-0000-4000-8000-000000000101'));
SELECT pg_temp.expect_ok('plate_recognitions: denied recognition linked to a denied gate request is allowed',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, gate_request_id, decision, reason, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000102', '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.95,
              'eeeeeeee-0000-4000-8000-000000000101', 'aaaaaaaa-0000-4000-8000-000000000101', '77777777-0000-4000-8000-000000000102', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: unknown plate is denied without vehicle, client and gate request',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000105', '13131313-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000102', 'TC9999TC', 'TC9999TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: denied recognitions with own vehicle and client but without gate request are allowed',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, decision, reason, captured_at) VALUES
        ('14141414-0000-4000-8000-000000000103', '13131313-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000102', 'TC0102TC', 'TC0102TC', 0.93,
         'eeeeeeee-0000-4000-8000-000000000102', 'aaaaaaaa-0000-4000-8000-000000000102', 'denied', 'no_active_subscription', now()),
        ('14141414-0000-4000-8000-000000000104', '13131313-0000-4000-8000-000000000102', 'dddddddd-0000-4000-8000-000000000102', 'TC0103TC', 'TC0103TC', 0.91,
         'eeeeeeee-0000-4000-8000-000000000103', 'aaaaaaaa-0000-4000-8000-000000000103', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: client without a vehicle is allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, client_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'aaaaaaaa-0000-4000-8000-000000000101', 'denied', 'client_inactive', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: unreadable plate is ignored without plate number',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000106', '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '#?!', 0.2, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: ignored recognition may keep a readable plate',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000107', '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.4, 'ignored', 'low_confidence', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: the same plate can be journaled repeatedly at one gate',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.96, 'ignored', 'duplicate', now()),
             ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.96, 'ignored', 'duplicate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: every denial reason is allowed for a denied decision',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      SELECT '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', r.reason, now()
      FROM unnest(ARRAY['unknown_plate', 'gate_unavailable', 'client_inactive', 'no_active_subscription', 'controller_failed']) AS r (reason)$$);
SELECT pg_temp.expect_ok('plate_recognitions: every ignore reason is allowed for an ignored decision',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      SELECT '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'ignored', r.reason, now()
      FROM unnest(ARRAY['unreadable_plate', 'low_confidence', 'duplicate']) AS r (reason)$$);
SELECT pg_temp.expect_constraint('plate_recognitions: duplicate id is rejected', 'plate_recognitions_pkey',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000101', '13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'unknown_plate', now())$$);

SELECT pg_temp.expect_constraint('plate_recognitions: unknown camera is rejected', 'plate_recognitions_device_id_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('00000000-0000-4000-8000-000000000000', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_error('plate_recognitions: missing camera is rejected', '23502',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES (NULL, 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: unknown gate is rejected', 'plate_recognitions_gate_id_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', '00000000-0000-4000-8000-000000000000', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_error('plate_recognitions: missing gate is rejected', '23502',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', NULL, 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: unknown vehicle is rejected', 'plate_recognitions_vehicle_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9,
              '00000000-0000-4000-8000-000000000000', 'aaaaaaaa-0000-4000-8000-000000000101', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: another client''s vehicle is rejected', 'plate_recognitions_vehicle_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9,
              'eeeeeeee-0000-4000-8000-000000000101', 'aaaaaaaa-0000-4000-8000-000000000102', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: vehicle without a client is rejected', 'plate_recognitions_vehicle_needs_client',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9,
              'eeeeeeee-0000-4000-8000-000000000101', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: unknown vehicle without a client is rejected', 'plate_recognitions_vehicle_needs_client',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9,
              '00000000-0000-4000-8000-000000000000', 'denied', 'no_active_subscription', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: switching to another client''s vehicle on update is rejected', 'plate_recognitions_vehicle_fkey',
    $$UPDATE plate_recognitions SET vehicle_id = 'eeeeeeee-0000-4000-8000-000000000102' WHERE id = '14141414-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: switching to another client while keeping the vehicle is rejected', 'plate_recognitions_vehicle_fkey',
    $$UPDATE plate_recognitions SET client_id = 'aaaaaaaa-0000-4000-8000-000000000102' WHERE id = '14141414-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: clearing the client of a recognition with a vehicle is rejected', 'plate_recognitions_vehicle_needs_client',
    $$UPDATE plate_recognitions SET client_id = NULL WHERE id = '14141414-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: unknown client is rejected', 'plate_recognitions_client_id_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, client_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, '00000000-0000-4000-8000-000000000000', 'denied', 'client_inactive', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: unknown gate request is rejected', 'plate_recognitions_gate_request_id_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, gate_request_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, '00000000-0000-4000-8000-000000000000', 'denied', 'controller_failed', now())$$);

SELECT pg_temp.expect_constraint('plate_recognitions: empty raw text is rejected', 'plate_recognitions_raw_text_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '', 0.1, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: single-space raw text is rejected', 'plate_recognitions_raw_text_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', ' ', 0.1, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: whitespace-only raw text of 32 characters is rejected', 'plate_recognitions_raw_text_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', repeat(' ', 32), 0.1, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: raw text with surrounding spaces is allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '  TC0101TC  ', 'TC0101TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: blanking the raw text on update is rejected', 'plate_recognitions_raw_text_check',
    $$UPDATE plate_recognitions SET raw_text = '   ' WHERE id = '14141414-0000-4000-8000-000000000106'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: raw text longer than 32 characters is rejected', 'plate_recognitions_raw_text_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', repeat('X', 33), 0.1, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: raw text of 32 characters is allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', repeat('X', 32), 0.1, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: raw text length is counted in characters, not bytes',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', repeat('Ж', 32), 0.1, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_error('plate_recognitions: missing raw text is rejected', '23502',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', NULL, 0.1, 'ignored', 'unreadable_plate', now())$$);

SELECT pg_temp.expect_constraint('plate_recognitions: lowercase plate number is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'tc0101tc', 'tc0101tc', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: plate number with spaces is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC 0101 TC', 'TC 0101 TC', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: plate number with dash is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC-0101', 'TC-0101', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: cyrillic plate number is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'ТС0101ТС', 'ТС0101ТС', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: one-character plate number is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'T', 'T', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: 13-character plate number is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'ABCDEFGHIJKLM', 'ABCDEFGHIJKLM', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: empty plate number is rejected', 'plate_recognitions_plate_number_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '??', '', 0.9, 'ignored', 'unreadable_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: two-character plate number is allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'A1', 'A1', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: twelve-character plate number is allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'ABCDEFGH1234', 'ABCDEFGH1234', 0.9, 'denied', 'unknown_plate', now())$$);

SELECT pg_temp.expect_constraint('plate_recognitions: negative confidence is rejected', 'plate_recognitions_confidence_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', -0.01, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: confidence above one is rejected', 'plate_recognitions_confidence_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 1.01, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: NaN confidence is rejected', 'plate_recognitions_confidence_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 'NaN'::real, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: infinite confidence is rejected', 'plate_recognitions_confidence_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 'Infinity'::real, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: negative infinite confidence is rejected', 'plate_recognitions_confidence_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', '-Infinity'::real, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_ok('plate_recognitions: confidence bounds zero and one are allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0, 'ignored', 'low_confidence', now()),
             ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 1, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_error('plate_recognitions: missing confidence is rejected', '23502',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', NULL, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_error('plate_recognitions: missing captured_at is rejected', '23502',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'unknown_plate', NULL)$$);

SELECT pg_temp.expect_constraint('plate_recognitions: unknown decision is rejected', 'plate_recognitions_decision_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'closed', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: uppercase decision is rejected', 'plate_recognitions_decision_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'DENIED', 'unknown_plate', now())$$);
SELECT pg_temp.expect_error('plate_recognitions: missing decision is rejected', '23502',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, NULL, 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: gate request reason that is not a camera reason is rejected', 'plate_recognitions_reason_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'out_of_range', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: unknown reason is rejected', 'plate_recognitions_reason_check',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', 'bad_weather', now())$$);

DO $do$
DECLARE
    v_reason text;
BEGIN
    FOREACH v_reason IN ARRAY ARRAY['unreadable_plate', 'low_confidence', 'duplicate'] LOOP
        PERFORM pg_temp.expect_constraint(format('plate_recognitions: denied decision with ignore reason %s is rejected', v_reason), 'plate_recognitions_reason_kind',
            format($sql$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
                        VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', %L, now())$sql$, v_reason));
    END LOOP;
    FOREACH v_reason IN ARRAY ARRAY['unknown_plate', 'gate_unavailable', 'client_inactive', 'no_active_subscription', 'controller_failed'] LOOP
        PERFORM pg_temp.expect_constraint(format('plate_recognitions: ignored decision with denial reason %s is rejected', v_reason), 'plate_recognitions_reason_kind',
            format($sql$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
                        VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'ignored', %L, now())$sql$, v_reason));
    END LOOP;
END
$do$;
SELECT pg_temp.expect_constraint('plate_recognitions: turning an ignored recognition into a denial with its ignore reason is rejected', 'plate_recognitions_reason_kind',
    $$UPDATE plate_recognitions SET decision = 'denied' WHERE id = '14141414-0000-4000-8000-000000000107'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: giving a denial an ignore reason on update is rejected', 'plate_recognitions_reason_kind',
    $$UPDATE plate_recognitions SET reason = 'duplicate' WHERE id = '14141414-0000-4000-8000-000000000105'$$);
SELECT pg_temp.expect_ok('plate_recognitions: turning an ignored recognition into a denial with a denial reason is allowed',
    $$UPDATE plate_recognitions SET decision = 'denied', reason = 'unknown_plate' WHERE id = '14141414-0000-4000-8000-000000000107'$$);

SELECT pg_temp.expect_constraint('plate_recognitions: opened recognition with a reason is rejected', 'plate_recognitions_reason_matches',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, gate_request_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, '77777777-0000-4000-8000-000000000101', 'opened', 'controller_failed', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: denied recognition without a reason is rejected', 'plate_recognitions_reason_matches',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9, 'denied', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: ignored recognition without a reason is rejected', 'plate_recognitions_reason_matches',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '#?!', 0.1, 'ignored', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: clearing the reason of a denied recognition is rejected', 'plate_recognitions_reason_matches',
    $$UPDATE plate_recognitions SET reason = NULL WHERE id = '14141414-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: adding a reason to an opened recognition is rejected', 'plate_recognitions_reason_matches',
    $$UPDATE plate_recognitions SET reason = 'controller_failed' WHERE id = '14141414-0000-4000-8000-000000000101'$$);

SELECT pg_temp.expect_constraint('plate_recognitions: opened recognition without a plate number is rejected', 'plate_recognitions_readable_when_decided',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, gate_request_id, decision, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '#?!', 0.9, '77777777-0000-4000-8000-000000000101', 'opened', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: denied recognition without a plate number is rejected', 'plate_recognitions_readable_when_decided',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', '#?!', 0.9, 'denied', 'unknown_plate', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: clearing the plate number of a denied recognition is rejected', 'plate_recognitions_readable_when_decided',
    $$UPDATE plate_recognitions SET plate_number = NULL WHERE id = '14141414-0000-4000-8000-000000000105'$$);

SELECT pg_temp.expect_constraint('plate_recognitions: opened recognition without a gate request is rejected', 'plate_recognitions_opened_has_request',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, decision, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000101', 'dddddddd-0000-4000-8000-000000000101', 'TC0101TC', 'TC0101TC', 0.9,
              'eeeeeeee-0000-4000-8000-000000000101', 'aaaaaaaa-0000-4000-8000-000000000101', 'opened', now())$$);
SELECT pg_temp.expect_constraint('plate_recognitions: detaching the gate request from an opened recognition is rejected', 'plate_recognitions_opened_has_request',
    $$UPDATE plate_recognitions SET gate_request_id = NULL WHERE id = '14141414-0000-4000-8000-000000000101'$$);
SELECT pg_temp.expect_constraint('plate_recognitions: turning a denial without gate request into opened is rejected', 'plate_recognitions_opened_has_request',
    $$UPDATE plate_recognitions SET decision = 'opened', reason = NULL WHERE id = '14141414-0000-4000-8000-000000000105'$$);

SELECT pg_temp.expect_constraint('vehicles: reassigning a vehicle with recognitions to another client is rejected', 'plate_recognitions_vehicle_fkey',
    $$UPDATE vehicles SET client_id = 'aaaaaaaa-0000-4000-8000-000000000101' WHERE id = 'eeeeeeee-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_ok('set null: deleting a vehicle with recognitions is allowed',
    $$DELETE FROM vehicles WHERE id = 'eeeeeeee-0000-4000-8000-000000000102'$$);
SELECT pg_temp.assert_true('set null: deleting a vehicle keeps its recognition with null vehicle_id and same client',
    EXISTS (SELECT 1 FROM plate_recognitions
            WHERE id = '14141414-0000-4000-8000-000000000103' AND vehicle_id IS NULL
              AND client_id = 'aaaaaaaa-0000-4000-8000-000000000102' AND plate_number = 'TC0102TC'
              AND decision = 'denied' AND reason = 'no_active_subscription'));

SELECT pg_temp.expect_constraint('restrict: deleting a client with recognitions is rejected', 'plate_recognitions_client_id_fkey',
    $$DELETE FROM clients WHERE id = 'aaaaaaaa-0000-4000-8000-000000000103'$$);
SELECT pg_temp.assert_true('restrict: rejected client deletion keeps the client, the vehicle and the recognition links',
    EXISTS (SELECT 1 FROM clients WHERE id = 'aaaaaaaa-0000-4000-8000-000000000103')
    AND EXISTS (SELECT 1 FROM vehicles WHERE id = 'eeeeeeee-0000-4000-8000-000000000103')
    AND EXISTS (SELECT 1 FROM plate_recognitions
                WHERE id = '14141414-0000-4000-8000-000000000104'
                  AND vehicle_id = 'eeeeeeee-0000-4000-8000-000000000103' AND client_id = 'aaaaaaaa-0000-4000-8000-000000000103'));
SELECT pg_temp.assert_true('restrict: no recognition keeps a vehicle that is missing or owned by another client',
    NOT EXISTS (SELECT 1 FROM plate_recognitions r
                WHERE r.vehicle_id IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM vehicles v WHERE v.id = r.vehicle_id AND v.client_id = r.client_id)));

SELECT pg_temp.expect_constraint('restrict: deleting the gate request of a denied recognition is rejected', 'plate_recognitions_gate_request_id_fkey',
    $$DELETE FROM gate_open_requests WHERE id = '77777777-0000-4000-8000-000000000102'$$);
SELECT pg_temp.expect_constraint('restrict: deleting the gate request of an opened recognition is rejected', 'plate_recognitions_gate_request_id_fkey',
    $$DELETE FROM gate_open_requests WHERE id = '77777777-0000-4000-8000-000000000101'$$);
SELECT pg_temp.expect_ok('restrict: deleting a gate request without recognitions is allowed',
    $$DELETE FROM gate_open_requests WHERE id = '77777777-0000-4000-8000-000000000103'$$);

SELECT pg_temp.expect_constraint('restrict: deleting a camera with recognitions is rejected', 'plate_recognitions_device_id_fkey',
    $$DELETE FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000101'$$);
SELECT pg_temp.expect_ok('gate_devices: moving an unused camera to another gate is allowed',
    $$UPDATE gate_devices SET gate_id = 'dddddddd-0000-4000-8000-000000000103' WHERE id = '13131313-0000-4000-8000-000000000103'$$);
SELECT pg_temp.expect_constraint('restrict: deleting a gate with a camera is rejected', 'gate_devices_gate_id_fkey',
    $$DELETE FROM gates WHERE id = 'dddddddd-0000-4000-8000-000000000103'$$);
SELECT pg_temp.expect_ok('restrict: deleting cameras without recognitions is allowed',
    $$DELETE FROM gate_devices WHERE gate_id = 'dddddddd-0000-4000-8000-000000000103'$$);
SELECT pg_temp.expect_ok('restrict: deleting a gate without cameras, recognitions or requests is allowed',
    $$DELETE FROM gates WHERE id = 'dddddddd-0000-4000-8000-000000000103'$$);
SELECT pg_temp.expect_ok('gate_devices: moving a camera with recognitions to another gate is allowed',
    $$UPDATE gate_devices SET gate_id = 'dddddddd-0000-4000-8000-000000000101' WHERE id = '13131313-0000-4000-8000-000000000102'$$);
SELECT pg_temp.assert_true('gate_devices: moved camera keeps the gate of its past recognitions',
    (SELECT gate_id FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000102') = 'dddddddd-0000-4000-8000-000000000101'
    AND NOT EXISTS (SELECT 1 FROM plate_recognitions WHERE device_id = '13131313-0000-4000-8000-000000000102' AND gate_id <> 'dddddddd-0000-4000-8000-000000000102'));
SELECT pg_temp.expect_constraint('restrict: deleting a gate that only keeps recognitions is rejected', 'plate_recognitions_gate_id_fkey',
    $$DELETE FROM gates WHERE id = 'dddddddd-0000-4000-8000-000000000102'$$);
SELECT pg_temp.assert_true('restrict: rejected deletions keep cameras, gates and the journal',
    EXISTS (SELECT 1 FROM gate_devices WHERE id = '13131313-0000-4000-8000-000000000101')
    AND EXISTS (SELECT 1 FROM gates WHERE id = 'dddddddd-0000-4000-8000-000000000102')
    AND (SELECT count(*) FROM gate_open_requests WHERE id IN ('77777777-0000-4000-8000-000000000101', '77777777-0000-4000-8000-000000000102')) = 2
    AND (SELECT count(*) FROM plate_recognitions WHERE gate_request_id IN ('77777777-0000-4000-8000-000000000101', '77777777-0000-4000-8000-000000000102')) = 2
    AND (SELECT count(*) FROM plate_recognitions WHERE gate_id = 'dddddddd-0000-4000-8000-000000000102') = 3);

SELECT pg_temp.assert_true('foreign keys: camera, gate, client, gate request and gate_devices.gate_id are ON DELETE RESTRICT',
    (SELECT count(*) FROM pg_constraint
     WHERE contype = 'f' AND confdeltype = 'r'
       AND (conrelid, conname) IN (('gate_devices'::regclass, 'gate_devices_gate_id_fkey'),
                                   ('plate_recognitions'::regclass, 'plate_recognitions_device_id_fkey'),
                                   ('plate_recognitions'::regclass, 'plate_recognitions_gate_id_fkey'),
                                   ('plate_recognitions'::regclass, 'plate_recognitions_client_id_fkey'),
                                   ('plate_recognitions'::regclass, 'plate_recognitions_gate_request_id_fkey'))) = 5);
SELECT pg_temp.assert_true('foreign keys: recognition vehicle is a (vehicle_id, client_id) key that only nulls vehicle_id on delete',
    (SELECT confdeltype = 'n'
            AND confrelid = 'vehicles'::regclass
            AND ARRAY(SELECT a.attname::text FROM unnest(conkey) WITH ORDINALITY AS k (attnum, n)
                      JOIN pg_attribute a ON a.attrelid = conrelid AND a.attnum = k.attnum ORDER BY k.n) = ARRAY['vehicle_id', 'client_id']
            AND ARRAY(SELECT a.attname::text FROM unnest(confdelsetcols) AS k (attnum)
                      JOIN pg_attribute a ON a.attrelid = conrelid AND a.attnum = k.attnum) = ARRAY['vehicle_id']
     FROM pg_constraint
     WHERE conrelid = 'plate_recognitions'::regclass AND conname = 'plate_recognitions_vehicle_fkey' AND contype = 'f'));
SELECT pg_temp.assert_true('foreign keys: plate_recognitions has exactly the five expected foreign keys',
    (SELECT count(*) FROM pg_constraint WHERE conrelid = 'plate_recognitions'::regclass AND contype = 'f') = 5);

SELECT pg_temp.finish();
ROLLBACK;
