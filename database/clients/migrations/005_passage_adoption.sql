ALTER TABLE gate_open_requests
    ADD COLUMN adopted_request_id uuid REFERENCES gate_open_requests (id) ON DELETE RESTRICT;

ALTER TABLE gate_open_requests ADD CONSTRAINT gate_open_requests_adopted_from_camera CHECK (
    adopted_request_id IS NULL OR (source = 'camera' AND adopted_request_id <> id)
);

CREATE INDEX gate_open_requests_adopted_idx ON gate_open_requests (adopted_request_id)
    WHERE adopted_request_id IS NOT NULL;
