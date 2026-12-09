CREATE TABLE guest_passes (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id    uuid NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    plate_number text NOT NULL CHECK (plate_number ~ '^[0-9A-Z]{2,12}$'),
    guest_name   text CHECK (char_length(btrim(guest_name)) BETWEEN 1 AND 100),
    valid_on     date NOT NULL,
    cancelled_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT guest_passes_id_client_unique UNIQUE (id, client_id),
    CONSTRAINT guest_passes_cancelled_after_created CHECK (cancelled_at IS NULL OR cancelled_at >= created_at)
);

CREATE UNIQUE INDEX guest_passes_active_unique ON guest_passes (client_id, plate_number, valid_on) WHERE cancelled_at IS NULL;
CREATE INDEX guest_passes_plate_idx ON guest_passes (plate_number, valid_on) WHERE cancelled_at IS NULL;
CREATE INDEX guest_passes_client_idx ON guest_passes (client_id, valid_on DESC);

CREATE TABLE plate_blacklist (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    plate_number text NOT NULL UNIQUE CHECK (plate_number ~ '^[0-9A-Z]{2,12}$'),
    reason       text NOT NULL CHECK (char_length(btrim(reason)) BETWEEN 1 AND 200),
    created_by   uuid,
    created_at   timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE gate_open_requests ALTER COLUMN client_id DROP NOT NULL;
ALTER TABLE gate_open_requests ADD COLUMN guest_pass_id uuid;
ALTER TABLE gate_open_requests ADD COLUMN admin_id uuid;

ALTER TABLE gate_open_requests DROP CONSTRAINT gate_open_requests_source_check;
ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_source_check
    CHECK (source IN ('app', 'camera', 'admin', 'operator'));

ALTER TABLE gate_open_requests DROP CONSTRAINT gate_open_requests_denial_reason_check;
ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_denial_reason_check CHECK (denial_reason IN (
    'client_inactive',
    'no_active_subscription',
    'gate_unavailable',
    'out_of_range',
    'location_required',
    'rate_limited',
    'blacklisted',
    'already_inside'
));

ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_guest_pass_fkey
    FOREIGN KEY (guest_pass_id, client_id) REFERENCES guest_passes (id, client_id) ON DELETE RESTRICT;
ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_client_matches_source
    CHECK ((client_id IS NULL) = (source IN ('admin', 'operator')));
ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_admin_matches_source
    CHECK ((admin_id IS NOT NULL) = (source = 'admin'));
ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_guest_from_camera
    CHECK (guest_pass_id IS NULL OR (source = 'camera' AND vehicle_id IS NULL));

CREATE INDEX gate_open_requests_guest_pass_idx ON gate_open_requests (guest_pass_id);
CREATE INDEX gate_open_requests_gate_resolved_idx ON gate_open_requests (gate_id, resolved_at DESC) WHERE status = 'opened';

ALTER TABLE plate_recognitions ADD COLUMN guest_pass_id uuid;
ALTER TABLE plate_recognitions ADD CONSTRAINT plate_recognitions_guest_pass_fkey
    FOREIGN KEY (guest_pass_id, client_id) REFERENCES guest_passes (id, client_id) ON DELETE RESTRICT;
ALTER TABLE plate_recognitions ADD CONSTRAINT plate_recognitions_guest_or_vehicle
    CHECK (guest_pass_id IS NULL OR vehicle_id IS NULL);

ALTER TABLE plate_recognitions DROP CONSTRAINT plate_recognitions_reason_check;
ALTER TABLE plate_recognitions ADD CONSTRAINT plate_recognitions_reason_check CHECK (reason IN (
    'unreadable_plate',
    'low_confidence',
    'duplicate',
    'unknown_plate',
    'gate_unavailable',
    'client_inactive',
    'no_active_subscription',
    'controller_failed',
    'blacklisted',
    'already_inside'
));

CREATE INDEX plate_recognitions_guest_pass_idx ON plate_recognitions (guest_pass_id);

CREATE TABLE plate_recognition_photos (
    recognition_id uuid PRIMARY KEY REFERENCES plate_recognitions (id) ON DELETE CASCADE,
    content_type   text NOT NULL DEFAULT 'image/jpeg' CHECK (content_type = 'image/jpeg'),
    image          bytea NOT NULL CHECK (octet_length(image) BETWEEN 100 AND 524288),
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE parking_presence (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id        uuid NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    subject          text NOT NULL CHECK (subject IN ('vehicle', 'guest', 'client')),
    vehicle_id       uuid,
    guest_pass_id    uuid,
    plate_number     text CHECK (plate_number ~ '^[0-9A-Z]{2,12}$'),
    entry_request_id uuid NOT NULL REFERENCES gate_open_requests (id) ON DELETE RESTRICT,
    entered_at       timestamptz NOT NULL DEFAULT now(),
    exit_request_id  uuid REFERENCES gate_open_requests (id) ON DELETE RESTRICT,
    exited_at        timestamptz,
    closed_by        text CHECK (closed_by IN ('exit', 'admin')),
    CONSTRAINT parking_presence_vehicle_fkey FOREIGN KEY (vehicle_id, client_id)
        REFERENCES vehicles (id, client_id) ON DELETE SET NULL (vehicle_id),
    CONSTRAINT parking_presence_guest_pass_fkey FOREIGN KEY (guest_pass_id, client_id)
        REFERENCES guest_passes (id, client_id) ON DELETE RESTRICT,
    CONSTRAINT parking_presence_subject_matches CHECK (
        (subject = 'guest') = (guest_pass_id IS NOT NULL)
        AND (subject <> 'client' OR vehicle_id IS NULL)
        AND (subject <> 'guest' OR vehicle_id IS NULL)
    ),
    CONSTRAINT parking_presence_closed_matches CHECK ((exited_at IS NULL) = (closed_by IS NULL)),
    CONSTRAINT parking_presence_exit_request_matches CHECK (exit_request_id IS NULL OR closed_by = 'exit'),
    CONSTRAINT parking_presence_exit_after_entry CHECK (exited_at IS NULL OR exited_at >= entered_at)
);

CREATE UNIQUE INDEX parking_presence_vehicle_inside ON parking_presence (vehicle_id)
    WHERE exited_at IS NULL AND subject = 'vehicle' AND vehicle_id IS NOT NULL;
CREATE UNIQUE INDEX parking_presence_guest_inside ON parking_presence (guest_pass_id)
    WHERE exited_at IS NULL AND subject = 'guest';
CREATE UNIQUE INDEX parking_presence_client_inside ON parking_presence (client_id)
    WHERE exited_at IS NULL AND subject = 'client';
CREATE INDEX parking_presence_client_idx ON parking_presence (client_id, entered_at DESC);
CREATE INDEX parking_presence_inside_idx ON parking_presence (entered_at DESC) WHERE exited_at IS NULL;
CREATE INDEX parking_presence_vehicle_idx ON parking_presence (vehicle_id, client_id);
CREATE INDEX parking_presence_guest_pass_idx ON parking_presence (guest_pass_id, client_id);
CREATE INDEX parking_presence_entry_request_idx ON parking_presence (entry_request_id);
CREATE INDEX parking_presence_exit_request_idx ON parking_presence (exit_request_id);
