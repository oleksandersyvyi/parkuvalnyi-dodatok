ALTER TABLE client_sessions
    ADD COLUMN previous_refresh_token_hash text,
    ADD COLUMN rotated_at timestamptz,
    ADD CONSTRAINT client_sessions_rotation_pair CHECK ((previous_refresh_token_hash IS NULL) = (rotated_at IS NULL));

CREATE INDEX client_sessions_previous_refresh_idx ON client_sessions (previous_refresh_token_hash)
    WHERE previous_refresh_token_hash IS NOT NULL;
