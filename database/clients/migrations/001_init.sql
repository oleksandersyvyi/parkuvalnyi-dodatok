CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TABLE clients (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    phone                 text NOT NULL UNIQUE CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),
    email                 text UNIQUE CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' AND email = lower(email) AND char_length(email) <= 254),
    password_hash         text,
    first_name            text NOT NULL CHECK (char_length(btrim(first_name)) BETWEEN 1 AND 100),
    last_name             text NOT NULL CHECK (char_length(btrim(last_name)) BETWEEN 1 AND 100),
    status                text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'active', 'blocked')),
    phone_verified_at     timestamptz,
    failed_login_attempts integer NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    locked_until          timestamptz,
    last_login_at         timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT clients_active_requires_password CHECK (status <> 'active' OR password_hash IS NOT NULL)
);

CREATE TRIGGER clients_set_updated_at BEFORE UPDATE ON clients
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE vehicles (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id    uuid NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    plate_number text NOT NULL UNIQUE CHECK (plate_number ~ '^[0-9A-Z]{2,12}$'),
    brand        text CHECK (char_length(brand) <= 50),
    model        text CHECK (char_length(model) <= 50),
    color        text CHECK (char_length(color) <= 30),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT vehicles_id_client_unique UNIQUE (id, client_id)
);

CREATE INDEX vehicles_client_id_idx ON vehicles (client_id);

CREATE TRIGGER vehicles_set_updated_at BEFORE UPDATE ON vehicles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE parking_spots (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code       text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9-]{1,16}$'),
    zone       text CHECK (char_length(zone) <= 50),
    spot_type  text NOT NULL DEFAULT 'standard' CHECK (spot_type IN ('standard', 'disabled', 'ev', 'motorcycle', 'large')),
    is_active  boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER parking_spots_set_updated_at BEFORE UPDATE ON parking_spots
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE tariffs (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code          text NOT NULL UNIQUE CHECK (code ~ '^[a-z0-9_]{2,32}$'),
    name          text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 100),
    duration_days integer NOT NULL CHECK (duration_days > 0),
    price_cents   integer NOT NULL CHECK (price_cents >= 0),
    currency      char(3) NOT NULL DEFAULT 'UAH' CHECK (currency ~ '^[A-Z]{3}$'),
    is_active     boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER tariffs_set_updated_at BEFORE UPDATE ON tariffs
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE subscriptions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id       uuid NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    tariff_id       uuid REFERENCES tariffs (id) ON DELETE RESTRICT,
    parking_spot_id uuid REFERENCES parking_spots (id) ON DELETE RESTRICT,
    starts_at       timestamptz NOT NULL,
    ends_at         timestamptz NOT NULL,
    status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'cancelled')),
    price_cents     integer NOT NULL CHECK (price_cents >= 0),
    currency        char(3) NOT NULL DEFAULT 'UAH' CHECK (currency ~ '^[A-Z]{3}$'),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT subscriptions_period_valid CHECK (ends_at > starts_at),
    CONSTRAINT subscriptions_spot_no_overlap EXCLUDE USING gist (
        parking_spot_id WITH =,
        tstzrange(starts_at, ends_at) WITH &&
    ) WHERE (parking_spot_id IS NOT NULL AND status <> 'cancelled')
);

CREATE INDEX subscriptions_client_id_idx ON subscriptions (client_id, ends_at DESC);
CREATE INDEX subscriptions_tariff_id_idx ON subscriptions (tariff_id);
CREATE INDEX subscriptions_parking_spot_id_idx ON subscriptions (parking_spot_id);

CREATE TRIGGER subscriptions_set_updated_at BEFORE UPDATE ON subscriptions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE gates (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code              text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9_-]{1,32}$'),
    name              text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 100),
    direction         text NOT NULL DEFAULT 'both' CHECK (direction IN ('entry', 'exit', 'both')),
    status            text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'maintenance', 'disabled')),
    latitude          numeric(9, 6) CHECK (latitude BETWEEN -90 AND 90),
    longitude         numeric(9, 6) CHECK (longitude BETWEEN -180 AND 180),
    geofence_radius_m integer CHECK (geofence_radius_m > 0),
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT gates_coordinates_pair CHECK ((latitude IS NULL) = (longitude IS NULL)),
    CONSTRAINT gates_geofence_complete CHECK ((latitude IS NULL) = (geofence_radius_m IS NULL))
);

CREATE TRIGGER gates_set_updated_at BEFORE UPDATE ON gates
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE client_devices (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id    uuid NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    device_uid   text NOT NULL CHECK (char_length(device_uid) BETWEEN 1 AND 128),
    platform     text NOT NULL DEFAULT 'ios' CHECK (platform IN ('ios', 'android')),
    model        text CHECK (char_length(model) <= 64),
    os_version   text CHECK (char_length(os_version) <= 32),
    app_version  text CHECK (char_length(app_version) <= 32),
    push_token   text CHECK (char_length(push_token) BETWEEN 1 AND 512),
    last_seen_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT client_devices_client_device_unique UNIQUE (client_id, device_uid),
    CONSTRAINT client_devices_id_client_unique UNIQUE (id, client_id)
);

CREATE UNIQUE INDEX client_devices_push_token_unique ON client_devices (push_token) WHERE push_token IS NOT NULL;

CREATE TRIGGER client_devices_set_updated_at BEFORE UPDATE ON client_devices
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE client_sessions (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id          uuid NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    device_id          uuid,
    refresh_token_hash text NOT NULL UNIQUE,
    ip_address         inet,
    user_agent         text CHECK (char_length(user_agent) <= 512),
    created_at         timestamptz NOT NULL DEFAULT now(),
    last_used_at       timestamptz,
    expires_at         timestamptz NOT NULL,
    revoked_at         timestamptz,
    CONSTRAINT client_sessions_expiry_valid CHECK (expires_at > created_at),
    CONSTRAINT client_sessions_device_fkey FOREIGN KEY (device_id, client_id)
        REFERENCES client_devices (id, client_id) ON DELETE CASCADE
);

CREATE INDEX client_sessions_client_id_idx ON client_sessions (client_id) WHERE revoked_at IS NULL;
CREATE INDEX client_sessions_device_id_idx ON client_sessions (device_id, client_id);

CREATE TABLE client_verification_codes (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id   uuid NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    purpose     text NOT NULL CHECK (purpose IN ('activation', 'phone_verification', 'password_reset')),
    code_hash   text NOT NULL,
    attempts    integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    expires_at  timestamptz NOT NULL,
    consumed_at timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT client_verification_codes_expiry_valid CHECK (expires_at > created_at)
);

CREATE INDEX client_verification_codes_lookup_idx ON client_verification_codes (client_id, purpose) WHERE consumed_at IS NULL;

CREATE TABLE gate_open_requests (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id            uuid NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    gate_id              uuid NOT NULL REFERENCES gates (id) ON DELETE RESTRICT,
    device_id            uuid,
    vehicle_id           uuid,
    idempotency_key      uuid,
    status               text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'opened', 'denied', 'failed', 'expired')),
    denial_reason        text CHECK (denial_reason IN ('client_inactive', 'no_active_subscription', 'gate_unavailable', 'out_of_range', 'rate_limited')),
    client_latitude      numeric(9, 6) CHECK (client_latitude BETWEEN -90 AND 90),
    client_longitude     numeric(9, 6) CHECK (client_longitude BETWEEN -180 AND 180),
    location_accuracy_m  real CHECK (location_accuracy_m >= 0 AND location_accuracy_m < 'Infinity'::real),
    location_captured_at timestamptz,
    requested_at         timestamptz NOT NULL DEFAULT now(),
    resolved_at          timestamptz,
    CONSTRAINT gate_open_requests_device_fkey FOREIGN KEY (device_id, client_id)
        REFERENCES client_devices (id, client_id) ON DELETE SET NULL (device_id),
    CONSTRAINT gate_open_requests_vehicle_fkey FOREIGN KEY (vehicle_id, client_id)
        REFERENCES vehicles (id, client_id) ON DELETE SET NULL (vehicle_id),
    CONSTRAINT gate_open_requests_denial_reason_matches CHECK ((status = 'denied') = (denial_reason IS NOT NULL)),
    CONSTRAINT gate_open_requests_resolved_matches CHECK ((status IN ('pending', 'sent')) = (resolved_at IS NULL)),
    CONSTRAINT gate_open_requests_resolved_after_request CHECK (resolved_at IS NULL OR resolved_at >= requested_at),
    CONSTRAINT gate_open_requests_coordinates_pair CHECK ((client_latitude IS NULL) = (client_longitude IS NULL)),
    CONSTRAINT gate_open_requests_location_meta_requires_coordinates CHECK (
        client_latitude IS NOT NULL OR (location_accuracy_m IS NULL AND location_captured_at IS NULL)
    )
);

CREATE INDEX gate_open_requests_client_id_idx ON gate_open_requests (client_id, requested_at DESC);
CREATE INDEX gate_open_requests_gate_id_idx ON gate_open_requests (gate_id, requested_at DESC);
CREATE INDEX gate_open_requests_device_id_idx ON gate_open_requests (device_id);
CREATE INDEX gate_open_requests_vehicle_id_idx ON gate_open_requests (vehicle_id);
CREATE INDEX gate_open_requests_unresolved_idx ON gate_open_requests (requested_at) WHERE status IN ('pending', 'sent');
CREATE UNIQUE INDEX gate_open_requests_idempotency_unique ON gate_open_requests (client_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX gate_open_requests_in_flight_unique ON gate_open_requests (client_id, gate_id) WHERE status IN ('pending', 'sent');

CREATE VIEW active_subscriptions AS
SELECT s.*
FROM subscriptions s
JOIN clients c ON c.id = s.client_id
WHERE s.status = 'active'
  AND c.status = 'active'
  AND s.starts_at <= now()
  AND s.ends_at > now();
