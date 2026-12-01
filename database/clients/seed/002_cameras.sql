CREATE EXTENSION IF NOT EXISTS pgcrypto;

INSERT INTO gate_devices (gate_id, name, api_key_hash)
SELECT g.id, d.name, encode(digest(d.api_key, 'sha256'), 'hex')
FROM (VALUES
    ('MAIN_ENTRY', 'Камера головного в’їзду', :'entry_camera_key'),
    ('MAIN_EXIT', 'Камера головного виїзду', :'exit_camera_key')
) AS d (gate_code, name, api_key)
JOIN gates g ON g.code = d.gate_code;
