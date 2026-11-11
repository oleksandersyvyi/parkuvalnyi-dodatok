CREATE EXTENSION IF NOT EXISTS pgcrypto;

INSERT INTO roles (code, name, description) VALUES
    ('superadmin', 'Суперадміністратор', 'Повний доступ до системи'),
    ('manager', 'Менеджер', 'Керування клієнтами, абонементами, тарифами та місцями'),
    ('operator', 'Оператор', 'Перегляд клієнтів, воріт та історії відкриттів');

INSERT INTO permissions (code, description) VALUES
    ('clients.read', 'Перегляд клієнтів'),
    ('clients.write', 'Створення та редагування клієнтів'),
    ('vehicles.read', 'Перегляд автомобілів'),
    ('vehicles.write', 'Редагування автомобілів'),
    ('subscriptions.read', 'Перегляд абонементів'),
    ('subscriptions.write', 'Створення та редагування абонементів'),
    ('tariffs.read', 'Перегляд тарифів'),
    ('tariffs.write', 'Редагування тарифів'),
    ('spots.read', 'Перегляд паркомісць'),
    ('spots.write', 'Редагування паркомісць'),
    ('gates.read', 'Перегляд воріт'),
    ('gates.write', 'Редагування воріт'),
    ('gate_requests.read', 'Перегляд історії відкриття воріт'),
    ('admins.read', 'Перегляд адміністраторів'),
    ('admins.write', 'Керування адміністраторами'),
    ('audit.read', 'Перегляд журналу дій');

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
CROSS JOIN permissions p
WHERE r.code = 'superadmin';

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'clients.read', 'clients.write',
    'vehicles.read', 'vehicles.write',
    'subscriptions.read', 'subscriptions.write',
    'tariffs.read', 'tariffs.write',
    'spots.read', 'spots.write',
    'gates.read', 'gate_requests.read',
    'audit.read'
)
WHERE r.code = 'manager';

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN (
    'clients.read', 'vehicles.read', 'subscriptions.read',
    'tariffs.read', 'spots.read', 'gates.read', 'gate_requests.read'
)
WHERE r.code = 'operator';

INSERT INTO admins (email, password_hash, full_name, role_id)
SELECT lower(:'admin_email'), crypt(:'admin_password', gen_salt('bf', 12)), 'Головний адміністратор', r.id
FROM roles r
WHERE r.code = 'superadmin';

INSERT INTO admins (email, password_hash, full_name, role_id, created_by)
SELECT a.email, crypt(:'admin_password', gen_salt('bf', 12)), a.full_name, r.id, root.id
FROM (VALUES
    ('manager@parking.example.com', 'Марія Ткаченко', 'manager'),
    ('operator@parking.example.com', 'Олег Савченко', 'operator')
) AS a (email, full_name, role_code)
JOIN roles r ON r.code = a.role_code
CROSS JOIN (SELECT id FROM admins WHERE email = lower(:'admin_email')) AS root;

INSERT INTO audit_log (admin_id, action, target_db, details)
VALUES (NULL, 'system.seed', 'admins', jsonb_build_object('source', 'seed/001_demo.sql'));
