INSERT INTO permissions (code, description) VALUES
    ('apartments.read', 'Перегляд квартир і закріплених паркомісць'),
    ('apartments.write', 'Перепризначення паркомісць квартирам')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN ('apartments.read', 'apartments.write')
WHERE r.code IN ('superadmin', 'manager')
ON CONFLICT DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code = 'apartments.read'
WHERE r.code = 'operator'
ON CONFLICT DO NOTHING;

DELETE FROM permissions
WHERE code IN ('subscriptions.read', 'subscriptions.write', 'tariffs.read', 'tariffs.write');

UPDATE roles
SET description = 'Керування мешканцями, квартирами та паркомісцями'
WHERE code = 'manager';
