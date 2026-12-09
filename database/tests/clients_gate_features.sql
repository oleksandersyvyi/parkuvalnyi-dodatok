\set ON_ERROR_STOP on
BEGIN;
\ir lib/helpers.sql

INSERT INTO clients (id, phone, password_hash, first_name, last_name, status) VALUES
    ('aaaaaaaa-0000-4000-8000-000000000201', '+380990000201', 'hash', 'Гість', 'Господар', 'active'),
    ('aaaaaaaa-0000-4000-8000-000000000202', '+380990000202', 'hash', 'Інший', 'Клієнт', 'active');

INSERT INTO gates (id, code, name, direction) VALUES
    ('dddddddd-0000-4000-8000-000000000201', 'TEST_FEATURE_IN', 'Тестовий в’їзд', 'entry'),
    ('dddddddd-0000-4000-8000-000000000202', 'TEST_FEATURE_OUT', 'Тестовий виїзд', 'exit');

INSERT INTO vehicles (id, client_id, plate_number) VALUES
    ('eeeeeeee-0000-4000-8000-000000000201', 'aaaaaaaa-0000-4000-8000-000000000201', 'TF0201TF'),
    ('eeeeeeee-0000-4000-8000-000000000202', 'aaaaaaaa-0000-4000-8000-000000000202', 'TF0202TF');

INSERT INTO gate_devices (id, gate_id, name, api_key_hash) VALUES
    ('13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'Камера', encode(sha256('test-feature-camera'::bytea), 'hex'));

INSERT INTO guest_passes (id, client_id, plate_number, guest_name, valid_on) VALUES
    ('15151515-0000-4000-8000-000000000201', 'aaaaaaaa-0000-4000-8000-000000000201', 'GF0201GF', 'Олена', current_date),
    ('15151515-0000-4000-8000-000000000202', 'aaaaaaaa-0000-4000-8000-000000000202', 'GF0202GF', NULL, current_date);

INSERT INTO gate_open_requests (id, client_id, gate_id, vehicle_id, source, status, resolved_at) VALUES
    ('77777777-0000-4000-8000-000000000201', 'aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'eeeeeeee-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp()),
    ('77777777-0000-4000-8000-000000000202', 'aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000202', 'eeeeeeee-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp());

SELECT pg_temp.expect_ok('guest passes: pass without a name is allowed',
    $$INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF0203GF', current_date + 1)$$);
SELECT pg_temp.assert_true('guest passes: new pass is not cancelled and stamped now',
    (SELECT cancelled_at IS NULL AND created_at = now() FROM guest_passes WHERE plate_number = 'GF0203GF'));
SELECT pg_temp.expect_constraint('guest passes: lowercase plate is rejected', 'guest_passes_plate_number_check',
    $$INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'gf0204gf', current_date)$$);
SELECT pg_temp.expect_constraint('guest passes: plate with spaces is rejected', 'guest_passes_plate_number_check',
    $$INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF 0204 GF', current_date)$$);
SELECT pg_temp.expect_constraint('guest passes: blank guest name is rejected', 'guest_passes_guest_name_check',
    $$INSERT INTO guest_passes (client_id, plate_number, guest_name, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF0204GF', '  ', current_date)$$);
SELECT pg_temp.expect_constraint('guest passes: guest name over 100 characters is rejected', 'guest_passes_guest_name_check',
    $$INSERT INTO guest_passes (client_id, plate_number, guest_name, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF0204GF', repeat('я', 101), current_date)$$);
SELECT pg_temp.expect_error('guest passes: missing date is rejected', '23502',
    $$INSERT INTO guest_passes (client_id, plate_number) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF0204GF')$$);
SELECT pg_temp.expect_constraint('guest passes: unknown client is rejected', 'guest_passes_client_id_fkey',
    $$INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('00000000-0000-4000-8000-000000000000', 'GF0204GF', current_date)$$);
SELECT pg_temp.expect_constraint('guest passes: second active pass for the same plate and day is rejected', 'guest_passes_active_unique',
    $$INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF0201GF', current_date)$$);
SELECT pg_temp.expect_ok('guest passes: another client may invite the same plate on the same day',
    $$INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000202', 'GF0201GF', current_date)$$);
SELECT pg_temp.expect_constraint('guest passes: cancellation before creation is rejected', 'guest_passes_cancelled_after_created',
    $$UPDATE guest_passes SET cancelled_at = now() - interval '1 minute' WHERE id = '15151515-0000-4000-8000-000000000202'$$);
SELECT pg_temp.expect_ok('guest passes: a cancelled pass frees the plate for the same day',
    $$UPDATE guest_passes SET cancelled_at = now() WHERE plate_number = 'GF0203GF';
      INSERT INTO guest_passes (client_id, plate_number, valid_on) VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'GF0203GF', current_date + 1)$$);

SELECT pg_temp.expect_ok('blacklist: plate is added',
    $$INSERT INTO plate_blacklist (plate_number, reason) VALUES ('BL0201BL', 'Порушення')$$);
SELECT pg_temp.expect_constraint('blacklist: duplicate plate is rejected', 'plate_blacklist_plate_number_key',
    $$INSERT INTO plate_blacklist (plate_number, reason) VALUES ('BL0201BL', 'Ще раз')$$);
SELECT pg_temp.expect_constraint('blacklist: invalid plate is rejected', 'plate_blacklist_plate_number_check',
    $$INSERT INTO plate_blacklist (plate_number, reason) VALUES ('BL-0201', 'x')$$);
SELECT pg_temp.expect_constraint('blacklist: blank reason is rejected', 'plate_blacklist_reason_check',
    $$INSERT INTO plate_blacklist (plate_number, reason) VALUES ('BL0202BL', ' ')$$);
SELECT pg_temp.expect_constraint('blacklist: reason over 200 characters is rejected', 'plate_blacklist_reason_check',
    $$INSERT INTO plate_blacklist (plate_number, reason) VALUES ('BL0202BL', repeat('x', 201))$$);
SELECT pg_temp.expect_error('blacklist: missing reason is rejected', '23502',
    $$INSERT INTO plate_blacklist (plate_number) VALUES ('BL0202BL')$$);

SELECT pg_temp.expect_ok('gate requests: admin opening without a client is allowed',
    $$INSERT INTO gate_open_requests (gate_id, source, admin_id, status, resolved_at)
      VALUES ('dddddddd-0000-4000-8000-000000000201', 'admin', '00000000-0000-4000-8000-000000000201', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_ok('gate requests: operator opening without a client is allowed',
    $$INSERT INTO gate_open_requests (gate_id, source, status, resolved_at)
      VALUES ('dddddddd-0000-4000-8000-000000000201', 'operator', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: admin opening needs the admin', 'gate_open_requests_admin_matches_source',
    $$INSERT INTO gate_open_requests (gate_id, source, status, resolved_at)
      VALUES ('dddddddd-0000-4000-8000-000000000201', 'admin', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: operator opening cannot name an admin', 'gate_open_requests_admin_matches_source',
    $$INSERT INTO gate_open_requests (gate_id, source, admin_id, status, resolved_at)
      VALUES ('dddddddd-0000-4000-8000-000000000201', 'operator', '00000000-0000-4000-8000-000000000201', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: admin opening cannot belong to a client', 'gate_open_requests_client_matches_source',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, admin_id, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'admin', '00000000-0000-4000-8000-000000000201', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: app opening needs a client', 'gate_open_requests_client_matches_source',
    $$INSERT INTO gate_open_requests (gate_id, source, status, resolved_at)
      VALUES ('dddddddd-0000-4000-8000-000000000201', 'app', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: camera opening needs a client', 'gate_open_requests_client_matches_source',
    $$INSERT INTO gate_open_requests (gate_id, source, status, resolved_at)
      VALUES ('dddddddd-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: unknown source is still rejected', 'gate_open_requests_source_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'remote', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_ok('gate requests: camera opening for a guest is allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, guest_pass_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', '15151515-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: guest pass of another client is rejected', 'gate_open_requests_guest_pass_fkey',
    $$INSERT INTO gate_open_requests (client_id, gate_id, guest_pass_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000202', 'dddddddd-0000-4000-8000-000000000201', '15151515-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: app opening cannot use a guest pass', 'gate_open_requests_guest_from_camera',
    $$INSERT INTO gate_open_requests (client_id, gate_id, guest_pass_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', '15151515-0000-4000-8000-000000000201', 'app', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: guest opening cannot name a vehicle', 'gate_open_requests_guest_from_camera',
    $$INSERT INTO gate_open_requests (client_id, gate_id, vehicle_id, guest_pass_id, source, status, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'eeeeeeee-0000-4000-8000-000000000201', '15151515-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: used guest pass cannot be deleted', 'gate_open_requests_guest_pass_fkey',
    $$DELETE FROM guest_passes WHERE id = '15151515-0000-4000-8000-000000000201'$$);
SELECT pg_temp.expect_ok('gate requests: new denial reasons are allowed',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, denial_reason, resolved_at) VALUES
        ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'denied', 'location_required', clock_timestamp()),
        ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'denied', 'blacklisted', clock_timestamp()),
        ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'denied', 'already_inside', clock_timestamp())$$);
SELECT pg_temp.expect_constraint('gate requests: unknown denial reason is rejected', 'gate_open_requests_denial_reason_check',
    $$INSERT INTO gate_open_requests (client_id, gate_id, status, denial_reason, resolved_at)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'denied', 'too_late', clock_timestamp())$$);

SELECT pg_temp.expect_ok('recognitions: guest recognition is allowed',
    $$INSERT INTO plate_recognitions (id, device_id, gate_id, raw_text, plate_number, confidence, client_id, guest_pass_id, gate_request_id, decision, captured_at)
      VALUES ('14141414-0000-4000-8000-000000000201', '13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'GF0201GF', 'GF0201GF', 0.9,
              'aaaaaaaa-0000-4000-8000-000000000201', '15151515-0000-4000-8000-000000000201', '77777777-0000-4000-8000-000000000201', 'opened', now())$$);
SELECT pg_temp.expect_constraint('recognitions: guest and vehicle together are rejected', 'plate_recognitions_guest_or_vehicle',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, vehicle_id, client_id, guest_pass_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'GF0201GF', 'GF0201GF', 0.9,
              'eeeeeeee-0000-4000-8000-000000000201', 'aaaaaaaa-0000-4000-8000-000000000201', '15151515-0000-4000-8000-000000000201', 'denied', 'blacklisted', now())$$);
SELECT pg_temp.expect_constraint('recognitions: guest pass of another client is rejected', 'plate_recognitions_guest_pass_fkey',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, client_id, guest_pass_id, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'GF0201GF', 'GF0201GF', 0.9,
              'aaaaaaaa-0000-4000-8000-000000000202', '15151515-0000-4000-8000-000000000201', 'denied', 'blacklisted', now())$$);
SELECT pg_temp.expect_ok('recognitions: blacklisted and already inside reasons are allowed',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at) VALUES
        ('13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'BL0201BL', 'BL0201BL', 0.9, 'denied', 'blacklisted', now()),
        ('13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'TF0201TF', 'TF0201TF', 0.9, 'denied', 'already_inside', now())$$);
SELECT pg_temp.expect_constraint('recognitions: blacklisted cannot be an ignore reason', 'plate_recognitions_reason_kind',
    $$INSERT INTO plate_recognitions (device_id, gate_id, raw_text, plate_number, confidence, decision, reason, captured_at)
      VALUES ('13131313-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'BL0201BL', 'BL0201BL', 0.9, 'ignored', 'blacklisted', now())$$);

SELECT pg_temp.expect_ok('photos: jpeg photo is stored',
    $$INSERT INTO plate_recognition_photos (recognition_id, image) VALUES ('14141414-0000-4000-8000-000000000201', decode(repeat('ff', 200), 'hex'))$$);
SELECT pg_temp.assert_true('photos: content type defaults to jpeg',
    (SELECT content_type = 'image/jpeg' FROM plate_recognition_photos WHERE recognition_id = '14141414-0000-4000-8000-000000000201'));
SELECT pg_temp.expect_constraint('photos: second photo for the same recognition is rejected', 'plate_recognition_photos_pkey',
    $$INSERT INTO plate_recognition_photos (recognition_id, image) VALUES ('14141414-0000-4000-8000-000000000201', decode(repeat('ff', 200), 'hex'))$$);
SELECT pg_temp.expect_constraint('photos: tiny image is rejected', 'plate_recognition_photos_image_check',
    $$INSERT INTO plate_recognition_photos (recognition_id, image)
      SELECT id, decode('ffd8', 'hex') FROM plate_recognitions WHERE reason = 'blacklisted' AND gate_id = 'dddddddd-0000-4000-8000-000000000201' LIMIT 1$$);
SELECT pg_temp.expect_constraint('photos: image over 512 KiB is rejected', 'plate_recognition_photos_image_check',
    $$INSERT INTO plate_recognition_photos (recognition_id, image)
      SELECT id, decode(repeat('ff', 524289), 'hex') FROM plate_recognitions WHERE reason = 'blacklisted' AND gate_id = 'dddddddd-0000-4000-8000-000000000201' LIMIT 1$$);
SELECT pg_temp.expect_constraint('photos: png content type is rejected', 'plate_recognition_photos_content_type_check',
    $$INSERT INTO plate_recognition_photos (recognition_id, content_type, image)
      SELECT id, 'image/png', decode(repeat('ff', 200), 'hex') FROM plate_recognitions WHERE reason = 'blacklisted' AND gate_id = 'dddddddd-0000-4000-8000-000000000201' LIMIT 1$$);
SELECT pg_temp.expect_constraint('photos: unknown recognition is rejected', 'plate_recognition_photos_recognition_id_fkey',
    $$INSERT INTO plate_recognition_photos (recognition_id, image) VALUES ('00000000-0000-4000-8000-000000000000', decode(repeat('ff', 200), 'hex'))$$);

SELECT pg_temp.expect_ok('presence: vehicle entry is recorded',
    $$INSERT INTO parking_presence (id, client_id, subject, vehicle_id, plate_number, entry_request_id)
      VALUES ('16161616-0000-4000-8000-000000000201', 'aaaaaaaa-0000-4000-8000-000000000201', 'vehicle', 'eeeeeeee-0000-4000-8000-000000000201', 'TF0201TF', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: the same vehicle cannot be inside twice', 'parking_presence_vehicle_inside',
    $$INSERT INTO parking_presence (client_id, subject, vehicle_id, plate_number, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'vehicle', 'eeeeeeee-0000-4000-8000-000000000201', 'TF0201TF', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: vehicle of another client is rejected', 'parking_presence_vehicle_fkey',
    $$INSERT INTO parking_presence (client_id, subject, vehicle_id, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'vehicle', 'eeeeeeee-0000-4000-8000-000000000202', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_ok('presence: guest and client entries are recorded',
    $$INSERT INTO parking_presence (client_id, subject, guest_pass_id, plate_number, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'guest', '15151515-0000-4000-8000-000000000201', 'GF0201GF', '77777777-0000-4000-8000-000000000201');
      INSERT INTO parking_presence (client_id, subject, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'client', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: the same guest cannot be inside twice', 'parking_presence_guest_inside',
    $$INSERT INTO parking_presence (client_id, subject, guest_pass_id, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'guest', '15151515-0000-4000-8000-000000000201', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: the same client cannot be inside twice without a vehicle', 'parking_presence_client_inside',
    $$INSERT INTO parking_presence (client_id, subject, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'client', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: guest entry needs a guest pass', 'parking_presence_subject_matches',
    $$INSERT INTO parking_presence (client_id, subject, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000202', 'guest', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: client entry cannot name a vehicle', 'parking_presence_subject_matches',
    $$INSERT INTO parking_presence (client_id, subject, vehicle_id, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000202', 'client', 'eeeeeeee-0000-4000-8000-000000000202', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: vehicle entry cannot carry a guest pass', 'parking_presence_subject_matches',
    $$INSERT INTO parking_presence (client_id, subject, vehicle_id, guest_pass_id, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000202', 'vehicle', 'eeeeeeee-0000-4000-8000-000000000202', '15151515-0000-4000-8000-000000000202', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: unknown subject is rejected', 'parking_presence_subject_check',
    $$INSERT INTO parking_presence (client_id, subject, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000202', 'bike', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_constraint('presence: exit without a closing reason is rejected', 'parking_presence_closed_matches',
    $$UPDATE parking_presence SET exited_at = clock_timestamp() WHERE id = '16161616-0000-4000-8000-000000000201'$$);
SELECT pg_temp.expect_constraint('presence: admin close cannot carry an exit request', 'parking_presence_exit_request_matches',
    $$UPDATE parking_presence SET exited_at = clock_timestamp(), closed_by = 'admin', exit_request_id = '77777777-0000-4000-8000-000000000202'
      WHERE id = '16161616-0000-4000-8000-000000000201'$$);
SELECT pg_temp.expect_constraint('presence: exit before entry is rejected', 'parking_presence_exit_after_entry',
    $$UPDATE parking_presence SET exited_at = entered_at - interval '1 second', closed_by = 'exit' WHERE id = '16161616-0000-4000-8000-000000000201'$$);
SELECT pg_temp.expect_ok('presence: vehicle exit is recorded and the vehicle may enter again',
    $$UPDATE parking_presence SET exited_at = clock_timestamp(), closed_by = 'exit', exit_request_id = '77777777-0000-4000-8000-000000000202'
      WHERE id = '16161616-0000-4000-8000-000000000201';
      INSERT INTO parking_presence (client_id, subject, vehicle_id, plate_number, entry_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'vehicle', 'eeeeeeee-0000-4000-8000-000000000201', 'TF0201TF', '77777777-0000-4000-8000-000000000201')$$);
SELECT pg_temp.expect_ok('presence: deleting a vehicle keeps its history',
    $$DELETE FROM vehicles WHERE id = 'eeeeeeee-0000-4000-8000-000000000201'$$);
SELECT pg_temp.assert_true('presence: history rows lose only the vehicle link',
    (SELECT count(*) = 2 AND bool_and(vehicle_id IS NULL AND plate_number = 'TF0201TF')
     FROM parking_presence WHERE subject = 'vehicle' AND client_id = 'aaaaaaaa-0000-4000-8000-000000000201'));
SELECT pg_temp.expect_constraint('presence: entry request that is referenced cannot be deleted', 'parking_presence_entry_request_id_fkey',
    $$DELETE FROM plate_recognitions WHERE gate_request_id = '77777777-0000-4000-8000-000000000201';
      DELETE FROM gate_open_requests WHERE id = '77777777-0000-4000-8000-000000000201'$$);

INSERT INTO gate_open_requests (id, client_id, gate_id, source, status, resolved_at) VALUES
    ('eeeeeeee-0000-4000-8000-000000000291', 'aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'app', 'opened', clock_timestamp());
SELECT pg_temp.expect_ok('gate requests: camera opening can adopt an app opening',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at, adopted_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp(),
              'eeeeeeee-0000-4000-8000-000000000291')$$);
SELECT pg_temp.expect_constraint('gate requests: only camera openings adopt', 'gate_open_requests_adopted_from_camera',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at, adopted_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'app', 'opened', clock_timestamp(),
              'eeeeeeee-0000-4000-8000-000000000291')$$);
SELECT pg_temp.expect_constraint('gate requests: an opening cannot adopt itself', 'gate_open_requests_adopted_from_camera',
    $$INSERT INTO gate_open_requests (id, client_id, gate_id, source, status, resolved_at, adopted_request_id)
      VALUES ('eeeeeeee-0000-4000-8000-000000000292', 'aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp(),
              'eeeeeeee-0000-4000-8000-000000000292')$$);
SELECT pg_temp.expect_constraint('gate requests: adopted opening must exist', 'gate_open_requests_adopted_request_id_fkey',
    $$INSERT INTO gate_open_requests (client_id, gate_id, source, status, resolved_at, adopted_request_id)
      VALUES ('aaaaaaaa-0000-4000-8000-000000000201', 'dddddddd-0000-4000-8000-000000000201', 'camera', 'opened', clock_timestamp(),
              'eeeeeeee-0000-4000-8000-000000000299')$$);

SELECT pg_temp.finish();
ROLLBACK;
