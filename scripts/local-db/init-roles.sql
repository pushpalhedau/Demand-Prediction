-- Local-only roles that mirror production's split: the owner creates/changes tables, the app role is restricted
-- (row-level security applies to it). Passwords are throwaway development values.
CREATE ROLE predictax_owner LOGIN PASSWORD 'predictax_owner_dev' CREATEROLE;
CREATE ROLE predictax_app   LOGIN PASSWORD 'predictax_app_dev' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE predictax OWNER predictax_owner;
\connect predictax
GRANT USAGE ON SCHEMA public TO predictax_app;
ALTER SCHEMA public OWNER TO predictax_owner;
ALTER DEFAULT PRIVILEGES FOR ROLE predictax_owner IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC;
