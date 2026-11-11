REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, admin_api;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, admin_api;

GRANT USAGE ON SCHEMA public TO admin_api;

GRANT SELECT ON
    roles,
    permissions,
    role_permissions,
    admin_permissions
TO admin_api;

GRANT SELECT, INSERT, UPDATE ON admins TO admin_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON admin_sessions TO admin_api;

GRANT SELECT, INSERT ON audit_log TO admin_api;

GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO admin_api;
