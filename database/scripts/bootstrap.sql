SELECT 'CREATE ROLE clients_api' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'clients_api') \gexec
SELECT 'CREATE ROLE admin_api' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'admin_api') \gexec
SELECT 'CREATE ROLE devices_api' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'devices_api') \gexec

ALTER ROLE clients_api LOGIN PASSWORD :'clients_api_password';
ALTER ROLE admin_api LOGIN PASSWORD :'admin_api_password';
ALTER ROLE devices_api LOGIN PASSWORD :'devices_api_password';

SELECT 'CREATE DATABASE parking_clients ENCODING ''UTF8'' TEMPLATE template0' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'parking_clients') \gexec
SELECT 'CREATE DATABASE parking_admins ENCODING ''UTF8'' TEMPLATE template0' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'parking_admins') \gexec

REVOKE ALL ON DATABASE parking_clients FROM PUBLIC;
REVOKE ALL ON DATABASE parking_admins FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;

GRANT CONNECT ON DATABASE parking_clients TO clients_api, admin_api, devices_api;
GRANT CONNECT ON DATABASE parking_admins TO admin_api;
