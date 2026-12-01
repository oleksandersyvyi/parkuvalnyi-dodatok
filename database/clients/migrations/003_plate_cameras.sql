CREATE TABLE gate_devices (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    gate_id      uuid NOT NULL REFERENCES gates (id) ON DELETE RESTRICT,
    name         text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 100),
    kind         text NOT NULL DEFAULT 'plate_camera' CHECK (kind IN ('plate_camera')),
    api_key_hash text NOT NULL UNIQUE CHECK (api_key_hash ~ '^[0-9a-f]{64}$'),
    is_active    boolean NOT NULL DEFAULT true,
    last_seen_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX gate_devices_gate_id_idx ON gate_devices (gate_id);

CREATE TRIGGER gate_devices_set_updated_at BEFORE UPDATE ON gate_devices
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE gate_open_requests
    ADD COLUMN source text NOT NULL DEFAULT 'app' CHECK (source IN ('app', 'camera'));

CREATE TABLE plate_recognitions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id       uuid NOT NULL REFERENCES gate_devices (id) ON DELETE RESTRICT,
    gate_id         uuid NOT NULL REFERENCES gates (id) ON DELETE RESTRICT,
    raw_text        text NOT NULL CHECK (char_length(raw_text) BETWEEN 1 AND 32 AND btrim(raw_text) <> ''),
    plate_number    text CHECK (plate_number ~ '^[0-9A-Z]{2,12}$'),
    confidence      real NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    vehicle_id      uuid,
    client_id       uuid REFERENCES clients (id) ON DELETE RESTRICT,
    gate_request_id uuid REFERENCES gate_open_requests (id) ON DELETE RESTRICT,
    decision        text NOT NULL CHECK (decision IN ('opened', 'denied', 'ignored')),
    reason          text CHECK (reason IN (
        'unreadable_plate',
        'low_confidence',
        'duplicate',
        'unknown_plate',
        'gate_unavailable',
        'client_inactive',
        'no_active_subscription',
        'controller_failed'
    )),
    captured_at     timestamptz NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT plate_recognitions_vehicle_fkey FOREIGN KEY (vehicle_id, client_id)
        REFERENCES vehicles (id, client_id) ON DELETE SET NULL (vehicle_id),
    CONSTRAINT plate_recognitions_vehicle_needs_client CHECK (vehicle_id IS NULL OR client_id IS NOT NULL),
    CONSTRAINT plate_recognitions_reason_matches CHECK ((decision = 'opened') = (reason IS NULL)),
    CONSTRAINT plate_recognitions_reason_kind CHECK (
        reason IS NULL OR (decision = 'ignored') = (reason IN ('unreadable_plate', 'low_confidence', 'duplicate'))
    ),
    CONSTRAINT plate_recognitions_readable_when_decided CHECK (decision = 'ignored' OR plate_number IS NOT NULL),
    CONSTRAINT plate_recognitions_opened_has_request CHECK (decision <> 'opened' OR gate_request_id IS NOT NULL)
);

CREATE INDEX plate_recognitions_gate_idx ON plate_recognitions (gate_id, created_at DESC);
CREATE INDEX plate_recognitions_repeat_idx ON plate_recognitions (gate_id, plate_number, created_at DESC);
CREATE INDEX plate_recognitions_device_idx ON plate_recognitions (device_id, created_at DESC);
CREATE INDEX plate_recognitions_vehicle_idx ON plate_recognitions (vehicle_id);
CREATE INDEX plate_recognitions_client_idx ON plate_recognitions (client_id, created_at DESC);
CREATE INDEX plate_recognitions_request_idx ON plate_recognitions (gate_request_id);
