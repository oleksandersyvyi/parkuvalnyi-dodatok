CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TABLE roles (
    id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE CHECK (code ~ '^[a-z_]{2,32}$'),
    name        text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 100),
    description text
);

CREATE TABLE permissions (
    id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE CHECK (code ~ '^[a-z_]+\.[a-z_]+$'),
    description text
);

CREATE TABLE role_permissions (
    role_id       smallint NOT NULL REFERENCES roles (id) ON DELETE CASCADE,
    permission_id smallint NOT NULL REFERENCES permissions (id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);

CREATE INDEX role_permissions_permission_id_idx ON role_permissions (permission_id);

CREATE TABLE admins (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email                 text NOT NULL UNIQUE CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' AND email = lower(email) AND char_length(email) <= 254),
    password_hash         text NOT NULL,
    full_name             text NOT NULL CHECK (char_length(btrim(full_name)) BETWEEN 1 AND 150),
    role_id               smallint NOT NULL REFERENCES roles (id) ON DELETE RESTRICT,
    status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    failed_login_attempts integer NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    locked_until          timestamptz,
    last_login_at         timestamptz,
    created_by            uuid REFERENCES admins (id) ON DELETE SET NULL,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX admins_role_id_idx ON admins (role_id);
CREATE INDEX admins_created_by_idx ON admins (created_by);

CREATE TRIGGER admins_set_updated_at BEFORE UPDATE ON admins
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE admin_sessions (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id           uuid NOT NULL REFERENCES admins (id) ON DELETE CASCADE,
    refresh_token_hash text NOT NULL UNIQUE,
    ip_address         inet,
    user_agent         text CHECK (char_length(user_agent) <= 512),
    created_at         timestamptz NOT NULL DEFAULT now(),
    last_used_at       timestamptz,
    expires_at         timestamptz NOT NULL,
    revoked_at         timestamptz,
    CONSTRAINT admin_sessions_expiry_valid CHECK (expires_at > created_at)
);

CREATE INDEX admin_sessions_admin_id_idx ON admin_sessions (admin_id) WHERE revoked_at IS NULL;

CREATE TABLE audit_log (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    admin_id    uuid REFERENCES admins (id) ON DELETE RESTRICT,
    action      text NOT NULL CHECK (action ~ '^[a-z_]+\.[a-z_]+$'),
    target_db   text CHECK (target_db IN ('clients', 'admins')),
    entity_type text CHECK (char_length(entity_type) <= 64),
    entity_id   text CHECK (char_length(entity_id) BETWEEN 1 AND 64),
    details     jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details) = 'object'),
    ip_address  inet,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT audit_log_entity_pair CHECK ((entity_type IS NULL) = (entity_id IS NULL))
);

CREATE INDEX audit_log_admin_id_idx ON audit_log (admin_id, created_at DESC);
CREATE INDEX audit_log_entity_idx ON audit_log (target_db, entity_type, entity_id, created_at DESC);
CREATE INDEX audit_log_created_at_idx ON audit_log (created_at DESC);

CREATE OR REPLACE FUNCTION audit_log_reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only' USING ERRCODE = 'insufficient_privilege';
END;
$$;

CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_reject_change();

CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_reject_change();

CREATE VIEW admin_permissions AS
SELECT a.id AS admin_id, p.code AS permission
FROM admins a
JOIN role_permissions rp ON rp.role_id = a.role_id
JOIN permissions p ON p.id = rp.permission_id
WHERE a.status = 'active';
