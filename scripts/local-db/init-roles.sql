-- Local-only roles that mirror production's split: the owner creates/changes tables, the app role is restricted
-- (row-level security applies to it). Passwords are throwaway development values.
CREATE ROLE predictax_owner LOGIN PASSWORD 'predictax_owner_dev' CREATEROLE;
CREATE ROLE predictax_app   LOGIN PASSWORD 'predictax_app_dev' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE predictax OWNER predictax_owner;
\connect predictax
GRANT USAGE ON SCHEMA public TO predictax_app;
ALTER SCHEMA public OWNER TO predictax_owner;
ALTER DEFAULT PRIVILEGES FOR ROLE predictax_owner IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC;

-- Local Supabase Auth (GoTrue), so local logins behave like production's. Throwaway dev password.
CREATE ROLE supabase_auth_admin LOGIN PASSWORD 'auth_dev_pw' NOINHERIT CREATEROLE;
GRANT CONNECT ON DATABASE predictax TO supabase_auth_admin;
GRANT CREATE ON DATABASE predictax TO supabase_auth_admin;
CREATE SCHEMA IF NOT EXISTS auth AUTHORIZATION supabase_auth_admin;
ALTER ROLE supabase_auth_admin SET search_path = auth;
-- GoTrue's migrations grant to Supabase's standard roles; they only need to exist (no login).
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['postgres','anon','authenticated','service_role','supabase_admin'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I NOLOGIN', r); END IF;
  END LOOP;
END $$;
