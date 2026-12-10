UPDATE parking_spots
SET code = regexp_replace(code, '^([A-Z]+)-0*([0-9]+)$', '\1\2')
WHERE code ~ '^[A-Z]+-[0-9]+$';

INSERT INTO apartments (number) VALUES (67), (12), (45)
ON CONFLICT (number) DO NOTHING;

UPDATE parking_spots
SET apartment_id = a.id
FROM apartments a
WHERE a.number = 67 AND parking_spots.code IN ('A7', 'A8') AND parking_spots.apartment_id IS NULL;

DO $$
DECLARE
    resident record;
BEGIN
    FOR resident IN
        SELECT plate_number, number
        FROM (VALUES (1, 'AA1234BC', 67), (2, 'KA7777AI', 12), (3, 'AI5555KO', 45)) AS r (position, plate_number, number)
        ORDER BY position
    LOOP
        UPDATE clients
        SET apartment_id = a.id
        FROM apartments a, vehicles v
        WHERE a.number = resident.number
          AND v.plate_number = resident.plate_number
          AND clients.id = v.client_id
          AND clients.apartment_id IS NULL;
    END LOOP;
END
$$;
