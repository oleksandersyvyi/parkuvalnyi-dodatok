INSERT INTO permissions (code, description) VALUES
    ('gates.open', 'Ручне відкриття воріт'),
    ('blacklist.read', 'Перегляд чорного списку номерів'),
    ('blacklist.write', 'Керування чорним списком номерів'),
    ('presence.read', 'Перегляд авто на парковці'),
    ('presence.write', 'Закриття присутності авто на парковці')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN ('gates.open', 'blacklist.read', 'blacklist.write', 'presence.read', 'presence.write')
WHERE r.code IN ('superadmin', 'manager')
ON CONFLICT DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN ('gates.open', 'blacklist.read', 'presence.read')
WHERE r.code = 'operator'
ON CONFLICT DO NOTHING;
