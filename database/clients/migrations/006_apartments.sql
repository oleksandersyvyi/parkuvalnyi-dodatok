CREATE TABLE apartments (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    number     integer NOT NULL UNIQUE CHECK (number BETWEEN 1 AND 9999),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER apartments_set_updated_at BEFORE UPDATE ON apartments
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE clients ADD COLUMN apartment_id uuid REFERENCES apartments (id) ON DELETE RESTRICT;
CREATE INDEX clients_apartment_id_idx ON clients (apartment_id);

ALTER TABLE parking_spots ADD COLUMN apartment_id uuid REFERENCES apartments (id) ON DELETE RESTRICT;
ALTER TABLE parking_spots ADD COLUMN vehicle_id uuid REFERENCES vehicles (id) ON DELETE SET NULL;
CREATE INDEX parking_spots_apartment_id_idx ON parking_spots (apartment_id);
ALTER TABLE parking_spots ADD CONSTRAINT parking_spots_vehicle_unique UNIQUE (vehicle_id);
ALTER TABLE parking_spots ADD CONSTRAINT parking_spots_vehicle_needs_apartment
    CHECK (vehicle_id IS NULL OR apartment_id IS NOT NULL);

CREATE FUNCTION check_parking_spot_vehicle() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.vehicle_id IS NOT NULL AND NOT EXISTS (
        SELECT 1
        FROM vehicles v
        JOIN clients c ON c.id = v.client_id
        WHERE v.id = NEW.vehicle_id AND c.apartment_id = NEW.apartment_id
    ) THEN
        RAISE EXCEPTION 'vehicle % does not belong to apartment of parking spot %', NEW.vehicle_id, NEW.code
            USING ERRCODE = 'check_violation', CONSTRAINT = 'parking_spots_vehicle_of_apartment';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER parking_spots_check_vehicle BEFORE INSERT OR UPDATE OF vehicle_id, apartment_id ON parking_spots
    FOR EACH ROW EXECUTE FUNCTION check_parking_spot_vehicle();

CREATE FUNCTION parking_spots_per_apartment() RETURNS integer
LANGUAGE sql IMMUTABLE AS $$ SELECT 2 $$;

CREATE FUNCTION check_parking_spot_apartment() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.apartment_id IS NOT NULL AND (TG_OP = 'INSERT' OR OLD.apartment_id IS DISTINCT FROM NEW.apartment_id) THEN
        PERFORM 1 FROM apartments WHERE id = NEW.apartment_id FOR NO KEY UPDATE;
        IF (SELECT count(*) FROM parking_spots WHERE apartment_id = NEW.apartment_id AND id <> NEW.id)
           >= parking_spots_per_apartment() THEN
            RAISE EXCEPTION 'apartment already has % parking spots', parking_spots_per_apartment()
                USING ERRCODE = 'check_violation', CONSTRAINT = 'parking_spots_apartment_limit';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER parking_spots_check_apartment BEFORE INSERT OR UPDATE OF apartment_id ON parking_spots
    FOR EACH ROW EXECUTE FUNCTION check_parking_spot_apartment();

CREATE FUNCTION fill_parking_spot_vehicle(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    empty_spot uuid;
BEGIN
    PERFORM 1 FROM apartments WHERE id = target FOR NO KEY UPDATE;
    FOR empty_spot IN
        SELECT id
        FROM parking_spots
        WHERE apartment_id = target AND vehicle_id IS NULL
        ORDER BY substring(code FROM '^[A-Z]*'), char_length(code), code
    LOOP
        UPDATE parking_spots
        SET vehicle_id = (
            SELECT v.id
            FROM vehicles v
            JOIN clients c ON c.id = v.client_id
            WHERE c.apartment_id = target
              AND NOT EXISTS (SELECT 1 FROM parking_spots taken WHERE taken.vehicle_id = v.id)
            ORDER BY v.created_at, v.id
            LIMIT 1
        )
        WHERE id = empty_spot;
    END LOOP;
END;
$$;

CREATE FUNCTION allocate_parking_spots(target uuid) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    missing integer;
BEGIN
    PERFORM 1 FROM apartments WHERE id = target FOR NO KEY UPDATE;
    missing := parking_spots_per_apartment() - (SELECT count(*) FROM parking_spots WHERE apartment_id = target);
    IF missing > 0 THEN
        UPDATE parking_spots
        SET apartment_id = target
        WHERE id IN (
            SELECT id
            FROM parking_spots
            WHERE apartment_id IS NULL AND is_active AND spot_type = 'standard'
            ORDER BY substring(code FROM '^[A-Z]*'), char_length(code), code
            LIMIT missing
            FOR UPDATE SKIP LOCKED
        );
    END IF;
    PERFORM fill_parking_spot_vehicle(target);
    RETURN (SELECT count(*) FROM parking_spots WHERE apartment_id = target);
END;
$$;

CREATE FUNCTION clients_apartment_changed() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.apartment_id IS NOT NULL THEN
            PERFORM fill_parking_spot_vehicle(OLD.apartment_id);
        END IF;
        RETURN NULL;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.apartment_id IS DISTINCT FROM NEW.apartment_id THEN
        IF OLD.apartment_id IS NOT NULL THEN
            UPDATE parking_spots
            SET vehicle_id = NULL
            WHERE apartment_id = OLD.apartment_id
              AND vehicle_id IN (SELECT id FROM vehicles WHERE client_id = NEW.id);
        END IF;
        PERFORM 1 FROM apartments WHERE id IN (OLD.apartment_id, NEW.apartment_id) ORDER BY id FOR NO KEY UPDATE;
        IF OLD.apartment_id IS NOT NULL THEN
            UPDATE parking_spots
            SET vehicle_id = NULL
            WHERE apartment_id = OLD.apartment_id
              AND vehicle_id IN (SELECT id FROM vehicles WHERE client_id = NEW.id);
            PERFORM fill_parking_spot_vehicle(OLD.apartment_id);
        END IF;
    END IF;
    IF NEW.apartment_id IS NOT NULL AND (TG_OP = 'INSERT' OR OLD.apartment_id IS DISTINCT FROM NEW.apartment_id) THEN
        PERFORM allocate_parking_spots(NEW.apartment_id);
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER clients_allocate_parking_spot AFTER INSERT OR UPDATE OF apartment_id OR DELETE ON clients
    FOR EACH ROW EXECUTE FUNCTION clients_apartment_changed();

CREATE FUNCTION vehicles_parking_changed() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    owner_id uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.client_id ELSE NEW.client_id END;
    target uuid;
BEGIN
    SELECT apartment_id INTO target FROM clients WHERE id = owner_id;
    IF target IS NOT NULL THEN
        PERFORM fill_parking_spot_vehicle(target);
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER vehicles_fill_parking_spot AFTER INSERT OR DELETE ON vehicles
    FOR EACH ROW EXECUTE FUNCTION vehicles_parking_changed();

REVOKE ALL ON FUNCTION check_parking_spot_vehicle() FROM PUBLIC;
REVOKE ALL ON FUNCTION parking_spots_per_apartment() FROM PUBLIC;
REVOKE ALL ON FUNCTION check_parking_spot_apartment() FROM PUBLIC;
REVOKE ALL ON FUNCTION fill_parking_spot_vehicle(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION allocate_parking_spots(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION clients_apartment_changed() FROM PUBLIC;
REVOKE ALL ON FUNCTION vehicles_parking_changed() FROM PUBLIC;

ALTER TABLE gate_open_requests DROP CONSTRAINT gate_open_requests_denial_reason_check;
UPDATE gate_open_requests SET denial_reason = 'no_parking_spot' WHERE denial_reason = 'no_active_subscription';
ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_denial_reason_check CHECK (denial_reason IN (
    'client_inactive',
    'no_parking_spot',
    'gate_unavailable',
    'out_of_range',
    'location_required',
    'rate_limited',
    'blacklisted',
    'already_inside'
));

ALTER TABLE plate_recognitions DROP CONSTRAINT plate_recognitions_reason_check;
UPDATE plate_recognitions SET reason = 'no_parking_spot' WHERE reason = 'no_active_subscription';
ALTER TABLE plate_recognitions ADD CONSTRAINT plate_recognitions_reason_check CHECK (reason IN (
    'unreadable_plate',
    'low_confidence',
    'duplicate',
    'unknown_plate',
    'gate_unavailable',
    'client_inactive',
    'no_parking_spot',
    'controller_failed',
    'blacklisted',
    'already_inside'
));

DROP VIEW active_subscriptions;
DROP TABLE subscriptions;
DROP TABLE tariffs;
