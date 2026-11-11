CREATE EXTENSION IF NOT EXISTS pgcrypto;

INSERT INTO tariffs (code, name, duration_days, price_cents) VALUES
    ('month', 'Місячний абонемент', 30, 150000),
    ('quarter', 'Квартальний абонемент', 90, 420000),
    ('year', 'Річний абонемент', 365, 1500000);

INSERT INTO parking_spots (code, zone, spot_type)
SELECT format('A-%s', lpad(n::text, 2, '0')),
       'Рівень A',
       CASE WHEN n = 1 THEN 'disabled' WHEN n IN (2, 3) THEN 'ev' ELSE 'standard' END
FROM generate_series(1, 20) AS n;

INSERT INTO parking_spots (code, zone, spot_type)
SELECT format('B-%s', lpad(n::text, 2, '0')),
       'Рівень B',
       CASE WHEN n IN (1, 2) THEN 'large' WHEN n = 10 THEN 'motorcycle' ELSE 'standard' END
FROM generate_series(1, 10) AS n;

INSERT INTO gates (code, name, direction, status, latitude, longitude, geofence_radius_m) VALUES
    ('MAIN_ENTRY', 'Головний в''їзд', 'entry', 'active', 50.450100, 30.523400, 50),
    ('MAIN_EXIT', 'Головний виїзд', 'exit', 'active', 50.450300, 30.523900, 50),
    ('SERVICE', 'Службові ворота', 'both', 'maintenance', NULL, NULL, NULL);

INSERT INTO clients (phone, email, password_hash, first_name, last_name, status, phone_verified_at) VALUES
    ('+380501112233', 'olena.koval@example.com', crypt(:'client_password', gen_salt('bf', 10)), 'Олена', 'Коваль', 'active', now()),
    ('+380671234567', 'andrii.melnyk@example.com', crypt(:'client_password', gen_salt('bf', 10)), 'Андрій', 'Мельник', 'active', now()),
    ('+380931112244', NULL, crypt(:'client_password', gen_salt('bf', 10)), 'Ірина', 'Бондар', 'blocked', now()),
    ('+380661110000', 'taras.shevchuk@example.com', NULL, 'Тарас', 'Шевчук', 'pending', NULL);

INSERT INTO vehicles (client_id, plate_number, brand, model, color)
SELECT c.id, v.plate_number, v.brand, v.model, v.color
FROM (VALUES
    ('+380501112233', 'AA1234BC', 'Toyota', 'Corolla', 'Білий'),
    ('+380671234567', 'KA7777AI', 'Tesla', 'Model 3', 'Чорний'),
    ('+380671234567', 'BC0042HB', 'Skoda', 'Octavia', 'Сірий'),
    ('+380931112244', 'AI5555KO', 'Renault', 'Duster', 'Червоний')
) AS v (phone, plate_number, brand, model, color)
JOIN clients c ON c.phone = v.phone;

INSERT INTO subscriptions (client_id, tariff_id, parking_spot_id, starts_at, ends_at, status, price_cents, currency)
SELECT c.id, t.id, ps.id, s.starts_at, s.starts_at + make_interval(days => t.duration_days), s.status, t.price_cents, t.currency
FROM (VALUES
    ('+380501112233', 'month', 'A-05', now() - interval '10 days', 'active'),
    ('+380671234567', 'year', 'A-02', now() - interval '100 days', 'active'),
    ('+380931112244', 'month', 'B-03', now() - interval '60 days', 'active')
) AS s (phone, tariff_code, spot_code, starts_at, status)
JOIN clients c ON c.phone = s.phone
JOIN tariffs t ON t.code = s.tariff_code
JOIN parking_spots ps ON ps.code = s.spot_code;

INSERT INTO client_devices (client_id, device_uid, platform, model, os_version, app_version, last_seen_at)
SELECT c.id, d.device_uid, 'ios', d.model, d.os_version, '0.1.0', now()
FROM (VALUES
    ('+380501112233', '6F1C2B8E-2D4A-4C61-9E0B-0A7D3F5B1C11', 'iPhone 15', '18.1'),
    ('+380671234567', '9A3E7D20-5B6C-4F8A-8D21-3C4B5A6E7F22', 'iPhone 13 mini', '17.6'),
    ('+380931112244', 'C2D4E6F8-1A3B-4C5D-8E7F-9A0B1C2D3E33', 'iPhone 12', '17.5')
) AS d (phone, device_uid, model, os_version)
JOIN clients c ON c.phone = d.phone;

INSERT INTO gate_open_requests (client_id, gate_id, device_id, vehicle_id, status, denial_reason, client_latitude, client_longitude, requested_at, resolved_at)
SELECT c.id, g.id, d.id, v.id, r.status, r.denial_reason, r.lat, r.lon, now() - r.ago, CASE WHEN r.status IN ('pending', 'sent') THEN NULL ELSE now() - r.ago + interval '2 seconds' END
FROM (VALUES
    ('+380501112233', 'MAIN_ENTRY', 'AA1234BC', 'opened', NULL, 50.450120, 30.523410, interval '2 days'),
    ('+380501112233', 'MAIN_EXIT', 'AA1234BC', 'opened', NULL, 50.450290, 30.523880, interval '1 day 20 hours'),
    ('+380671234567', 'MAIN_ENTRY', 'KA7777AI', 'opened', NULL, NULL, NULL, interval '5 hours'),
    ('+380931112244', 'MAIN_ENTRY', 'AI5555KO', 'denied', 'client_inactive', 50.450110, 30.523390, interval '3 hours'),
    ('+380671234567', 'MAIN_EXIT', 'KA7777AI', 'expired', NULL, NULL, NULL, interval '1 hour')
) AS r (phone, gate_code, plate_number, status, denial_reason, lat, lon, ago)
JOIN clients c ON c.phone = r.phone
JOIN gates g ON g.code = r.gate_code
JOIN vehicles v ON v.plate_number = r.plate_number
JOIN client_devices d ON d.client_id = c.id;
