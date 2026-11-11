\set ON_ERROR_STOP on
BEGIN;
\ir lib/helpers.sql

INSERT INTO roles (code, name) VALUES
    ('test_role', 'Тестова роль'),
    ('test_spare', 'Запасна роль');

INSERT INTO permissions (code) VALUES
    ('test.read'),
    ('test.write');

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code IN ('test.read', 'test.write')
WHERE r.code = 'test_role';

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON p.code = 'test.read'
WHERE r.code = 'test_spare';

INSERT INTO admins (id, email, password_hash, full_name, role_id, status)
SELECT a.id, a.email, 'hash', a.full_name, r.id, a.status
FROM (VALUES
    ('a1a1a1a1-0000-4000-8000-000000000001'::uuid, 'fixture.admin@test.local', 'Фікстура Адмін', 'active'),
    ('a1a1a1a1-0000-4000-8000-000000000002'::uuid, 'fixture.disabled@test.local', 'Вимкнений Адмін', 'disabled')
) AS a (id, email, full_name, status)
CROSS JOIN roles r
WHERE r.code = 'test_role';

SELECT pg_temp.expect_error('roles: invalid code is rejected', '23514',
    $$INSERT INTO roles (code, name) VALUES ('Test Role', 'X')$$);
SELECT pg_temp.expect_error('roles: duplicate code is rejected', '23505',
    $$INSERT INTO roles (code, name) VALUES ('test_role', 'X')$$);
SELECT pg_temp.expect_error('roles: blank name is rejected', '23514',
    $$INSERT INTO roles (code, name) VALUES ('test_blank', '  ')$$);
SELECT pg_temp.expect_error('roles: explicit id for identity column is rejected', '428C9',
    $$INSERT INTO roles (id, code, name) VALUES (999, 'test_ident', 'X')$$);

SELECT pg_temp.expect_error('permissions: code without dot is rejected', '23514',
    $$INSERT INTO permissions (code) VALUES ('testread')$$);
SELECT pg_temp.expect_error('permissions: uppercase code is rejected', '23514',
    $$INSERT INTO permissions (code) VALUES ('Test.Read')$$);
SELECT pg_temp.expect_error('permissions: duplicate code is rejected', '23505',
    $$INSERT INTO permissions (code) VALUES ('test.read')$$);

SELECT pg_temp.expect_error('role_permissions: duplicate pair is rejected', '23505',
    $$INSERT INTO role_permissions (role_id, permission_id)
      SELECT r.id, p.id FROM roles r, permissions p WHERE r.code = 'test_role' AND p.code = 'test.read'$$);
SELECT pg_temp.expect_error('role_permissions: unknown role is rejected', '23503',
    $$INSERT INTO role_permissions (role_id, permission_id) SELECT 32000, id FROM permissions WHERE code = 'test.read'$$);

SELECT pg_temp.assert_true('admins: email is plain text and citext is not installed',
    (SELECT data_type FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'admins' AND column_name = 'email') = 'text'
    AND NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'citext'));
SELECT pg_temp.expect_error('admins: invalid email is rejected', '23514',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT 'not-an-email', 'hash', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: uppercase email is rejected', '23514',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT 'FIXTURE.ADMIN@TEST.LOCAL', 'hash', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: mixed-case email is rejected', '23514',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT 'Other.Admin@test.local', 'hash', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: changing email to uppercase is rejected', '23514',
    $$UPDATE admins SET email = upper(email) WHERE id = 'a1a1a1a1-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_error('admins: duplicate lowercase email is rejected', '23505',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT 'fixture.admin@test.local', 'hash', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: email longer than 254 characters is rejected', '23514',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT repeat('a', 244) || '@test.local', 'hash', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_ok('admins: email of exactly 254 characters is allowed',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT repeat('a', 243) || '@test.local', 'hash', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: missing password hash is rejected', '23502',
    $$INSERT INTO admins (email, full_name, role_id) SELECT 'nopass@test.local', 'X', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: unknown status is rejected', '23514',
    $$INSERT INTO admins (email, password_hash, full_name, role_id, status) SELECT 'status@test.local', 'hash', 'X', id, 'blocked' FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: blank full name is rejected', '23514',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) SELECT 'blank@test.local', 'hash', '   ', id FROM roles WHERE code = 'test_role'$$);
SELECT pg_temp.expect_error('admins: unknown role is rejected', '23503',
    $$INSERT INTO admins (email, password_hash, full_name, role_id) VALUES ('norole@test.local', 'hash', 'X', 32000)$$);
SELECT pg_temp.expect_error('admins: missing role is rejected', '23502',
    $$INSERT INTO admins (email, password_hash, full_name) VALUES ('norole@test.local', 'hash', 'X')$$);
SELECT pg_temp.expect_error('admins: negative failed login attempts is rejected', '23514',
    $$UPDATE admins SET failed_login_attempts = -1 WHERE id = 'a1a1a1a1-0000-4000-8000-000000000001'$$);
SELECT pg_temp.assert_true('admins: default status is active',
    (SELECT status FROM admins WHERE id = 'a1a1a1a1-0000-4000-8000-000000000001') = 'active');

SELECT pg_temp.assert_true('admin_permissions: active admin sees all role permissions',
    (SELECT array_agg(permission ORDER BY permission) FROM admin_permissions WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000001') = ARRAY['test.read', 'test.write']);
SELECT pg_temp.assert_true('admin_permissions: disabled admin is excluded',
    NOT EXISTS (SELECT 1 FROM admin_permissions WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000002'));

DO $do$
BEGIN
    INSERT INTO admins (id, email, password_hash, full_name, role_id)
    SELECT 'a1a1a1a1-0000-4000-8000-000000000010', 'toggle@test.local', 'hash', 'Перемикач', id FROM roles WHERE code = 'test_spare';
    PERFORM pg_temp.assert_true('admin_permissions: newly created admin inherits role permissions',
        (SELECT array_agg(permission) FROM admin_permissions WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000010') = ARRAY['test.read']);
    UPDATE admins SET status = 'disabled' WHERE id = 'a1a1a1a1-0000-4000-8000-000000000010';
    PERFORM pg_temp.assert_true('admin_permissions: disabling admin removes permissions',
        NOT EXISTS (SELECT 1 FROM admin_permissions WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000010'));
    UPDATE admins SET status = 'active', role_id = (SELECT id FROM roles WHERE code = 'test_role') WHERE id = 'a1a1a1a1-0000-4000-8000-000000000010';
    PERFORM pg_temp.assert_true('admin_permissions: changing role changes permissions',
        (SELECT count(*) FROM admin_permissions WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000010') = 2);
END
$do$;

SELECT pg_temp.expect_error('admin_sessions: expiry not after creation is rejected', '23514',
    $$INSERT INTO admin_sessions (admin_id, refresh_token_hash, expires_at) VALUES ('a1a1a1a1-0000-4000-8000-000000000001', 'admin-token-0', now())$$);
SELECT pg_temp.expect_ok('admin_sessions: valid session is allowed',
    $$INSERT INTO admin_sessions (admin_id, refresh_token_hash, ip_address, expires_at) VALUES ('a1a1a1a1-0000-4000-8000-000000000001', 'admin-token-1', '192.168.1.10', now() + interval '1 day')$$);
SELECT pg_temp.expect_error('admin_sessions: duplicate refresh token hash is rejected', '23505',
    $$INSERT INTO admin_sessions (admin_id, refresh_token_hash, expires_at) VALUES ('a1a1a1a1-0000-4000-8000-000000000002', 'admin-token-1', now() + interval '1 day')$$);
SELECT pg_temp.expect_error('admin_sessions: unknown admin is rejected', '23503',
    $$INSERT INTO admin_sessions (admin_id, refresh_token_hash, expires_at) VALUES ('00000000-0000-4000-8000-000000000000', 'admin-token-9', now() + interval '1 day')$$);

SELECT pg_temp.expect_error('audit_log: invalid action format is rejected', '23514',
    $$INSERT INTO audit_log (action) VALUES ('Login')$$);
SELECT pg_temp.expect_error('audit_log: non-object details are rejected', '23514',
    $$INSERT INTO audit_log (action, details) VALUES ('test.action', '[]'::jsonb)$$);
SELECT pg_temp.expect_error('audit_log: entity_type without entity_id is rejected', '23514',
    $$INSERT INTO audit_log (action, entity_type) VALUES ('test.action', 'client')$$);
SELECT pg_temp.expect_error('audit_log: entity_id without entity_type is rejected', '23514',
    $$INSERT INTO audit_log (action, entity_id) VALUES ('test.action', 'aaaaaaaa-0000-4000-8000-000000000001')$$);
SELECT pg_temp.expect_constraint('audit_log: empty entity_id is rejected', 'audit_log_entity_id_check',
    $$INSERT INTO audit_log (action, entity_type, entity_id) VALUES ('test.action', 'role', '')$$);
SELECT pg_temp.expect_constraint('audit_log: entity_id longer than 64 characters is rejected', 'audit_log_entity_id_check',
    $$INSERT INTO audit_log (action, entity_type, entity_id) VALUES ('test.action', 'role', repeat('x', 65))$$);
SELECT pg_temp.expect_ok('audit_log: numeric entity_id for smallint keys is allowed',
    $$INSERT INTO audit_log (action, target_db, entity_type, entity_id) VALUES ('roles.update', 'admins', 'role', '3')$$);
SELECT pg_temp.expect_ok('audit_log: entity_id of exactly 64 characters is allowed',
    $$INSERT INTO audit_log (action, entity_type, entity_id) VALUES ('test.action', 'gate', repeat('G', 64))$$);
SELECT pg_temp.assert_true('audit_log: entity_id column is text',
    (SELECT data_type FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'audit_log' AND column_name = 'entity_id') = 'text');
SELECT pg_temp.expect_error('audit_log: unknown target_db is rejected', '23514',
    $$INSERT INTO audit_log (action, target_db) VALUES ('test.action', 'billing')$$);
SELECT pg_temp.expect_error('audit_log: unknown admin is rejected', '23503',
    $$INSERT INTO audit_log (admin_id, action) VALUES ('00000000-0000-4000-8000-000000000000', 'test.action')$$);
SELECT pg_temp.expect_error('audit_log: explicit id for identity column is rejected', '428C9',
    $$INSERT INTO audit_log (id, action) VALUES (1, 'test.action')$$);
SELECT pg_temp.expect_ok('audit_log: valid entry is allowed',
    $$INSERT INTO audit_log (admin_id, action, target_db, entity_type, entity_id, details, ip_address)
      VALUES ('a1a1a1a1-0000-4000-8000-000000000001', 'clients.update', 'clients', 'client', 'aaaaaaaa-0000-4000-8000-000000000001', '{"field": "status"}', '10.0.0.5')$$);
SELECT pg_temp.expect_ok('audit_log: system entry without admin is allowed',
    $$INSERT INTO audit_log (action) VALUES ('test.defaults')$$);
SELECT pg_temp.assert_true('audit_log: details default to empty object and created_at to now',
    (SELECT details = '{}'::jsonb AND created_at = now() AND admin_id IS NULL FROM audit_log WHERE action = 'test.defaults'));
SELECT pg_temp.expect_error('audit_log: update is rejected even for superuser', '42501',
    $$UPDATE audit_log SET action = 'test.changed' WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_error('audit_log: delete is rejected even for superuser', '42501',
    $$DELETE FROM audit_log WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000001'$$);
SELECT pg_temp.expect_error('audit_log: truncate is rejected even for superuser', '42501',
    $$TRUNCATE audit_log$$);
SELECT pg_temp.assert_true('audit_log: entry survives rejected modifications',
    EXISTS (SELECT 1 FROM audit_log WHERE admin_id = 'a1a1a1a1-0000-4000-8000-000000000001' AND action = 'clients.update'));
SELECT pg_temp.expect_error('restrict: deleting admin with audit entries is rejected', '23503',
    $$DELETE FROM admins WHERE id = 'a1a1a1a1-0000-4000-8000-000000000001'$$);

SELECT pg_temp.assert_true('updated_at: every table with updated_at has a BEFORE UPDATE row trigger calling set_updated_at',
    NOT EXISTS (
        SELECT 1
        FROM information_schema.columns col
        JOIN information_schema.tables t
          ON t.table_schema = col.table_schema
         AND t.table_name = col.table_name
         AND t.table_type = 'BASE TABLE'
        WHERE col.table_schema = 'public'
          AND col.column_name = 'updated_at'
          AND NOT EXISTS (
              SELECT 1
              FROM pg_trigger tg
              JOIN pg_proc p ON p.oid = tg.tgfoid
              WHERE tg.tgrelid = format('public.%I', col.table_name)::regclass
                AND p.proname = 'set_updated_at'
                AND NOT tg.tgisinternal
                AND tg.tgtype & 1 = 1
                AND tg.tgtype & 2 = 2
                AND tg.tgtype & 16 = 16
          )
    ));

DO $do$
DECLARE
    v_created timestamptz;
    v_updated timestamptz;
BEGIN
    INSERT INTO admins (id, email, password_hash, full_name, role_id, created_at, updated_at)
    SELECT 'a1a1a1a1-0000-4000-8000-000000000009', 'time@test.local', 'hash', 'Час', id, now() - interval '1 day', now() - interval '1 day'
    FROM roles WHERE code = 'test_role';
    UPDATE admins SET full_name = 'Оновлено' WHERE id = 'a1a1a1a1-0000-4000-8000-000000000009';
    SELECT created_at, updated_at INTO v_created, v_updated FROM admins WHERE id = 'a1a1a1a1-0000-4000-8000-000000000009';
    PERFORM pg_temp.assert_true('updated_at: update bumps admins.updated_at', v_updated = now());
    PERFORM pg_temp.assert_true('updated_at: update keeps admins.created_at', v_created = now() - interval '1 day');
END
$do$;

DO $do$
BEGIN
    INSERT INTO admins (id, email, password_hash, full_name, role_id)
    SELECT 'a1a1a1a1-0000-4000-8000-000000000003', 'creator@test.local', 'hash', 'Творець', id FROM roles WHERE code = 'test_role';
    INSERT INTO admins (id, email, password_hash, full_name, role_id, created_by)
    SELECT 'a1a1a1a1-0000-4000-8000-000000000004', 'created@test.local', 'hash', 'Створений', id, 'a1a1a1a1-0000-4000-8000-000000000003' FROM roles WHERE code = 'test_role';
    INSERT INTO admin_sessions (admin_id, refresh_token_hash, expires_at)
    VALUES ('a1a1a1a1-0000-4000-8000-000000000003', 'admin-token-3', now() + interval '1 day');

    DELETE FROM admins WHERE id = 'a1a1a1a1-0000-4000-8000-000000000003';

    PERFORM pg_temp.assert_true('set null: deleting creator clears created_by',
        EXISTS (SELECT 1 FROM admins WHERE id = 'a1a1a1a1-0000-4000-8000-000000000004' AND created_by IS NULL));
    PERFORM pg_temp.assert_true('cascade: deleting admin removes sessions',
        NOT EXISTS (SELECT 1 FROM admin_sessions WHERE refresh_token_hash = 'admin-token-3'));
END
$do$;

SELECT pg_temp.expect_error('restrict: deleting role with admins is rejected', '23503',
    $$DELETE FROM roles WHERE code = 'test_role'$$);

DO $do$
DECLARE
    v_role smallint;
BEGIN
    DELETE FROM admins WHERE id = 'a1a1a1a1-0000-4000-8000-000000000010';
    SELECT id INTO v_role FROM roles WHERE code = 'test_spare';
    DELETE FROM roles WHERE id = v_role;
    PERFORM pg_temp.assert_true('cascade: deleting role removes its role_permissions',
        NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = v_role));
    DELETE FROM permissions WHERE code = 'test.write';
    PERFORM pg_temp.assert_true('cascade: deleting permission removes it from roles',
        (SELECT count(*) FROM role_permissions rp JOIN roles r ON r.id = rp.role_id WHERE r.code = 'test_role') = 1);
    PERFORM pg_temp.assert_true('cascade: deleted permission disappears from admin_permissions',
        NOT EXISTS (SELECT 1 FROM admin_permissions WHERE permission = 'test.write'));
END
$do$;

SELECT pg_temp.finish();
ROLLBACK;
