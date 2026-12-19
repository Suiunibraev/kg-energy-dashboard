-- 0002 least-privilege application role and row-level isolation.
-- The API connects as a login role that is a member of dala_app and runs every request as
--   SET LOCAL ROLE dala_app; SELECT set_config('dala.user_id', '<uuid>', true);
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dala_app') THEN
    CREATE ROLE dala_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
END $$;

CREATE FUNCTION dala_current_user() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('dala.user_id', true), '')::uuid $$;

-- Users are created only through this function (verified issuer + subject from the token).
CREATE FUNCTION dala_ensure_user(p_issuer text, p_subject text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE uid uuid;
BEGIN
  IF p_issuer IS NULL OR p_subject IS NULL OR length(p_subject) = 0 OR length(p_subject) > 255 THEN
    RAISE EXCEPTION 'invalid identity';
  END IF;
  INSERT INTO app_user (issuer, subject) VALUES (p_issuer, p_subject)
  ON CONFLICT (issuer, subject) DO NOTHING;
  SELECT id INTO uid FROM app_user WHERE issuer = p_issuer AND subject = p_subject;
  RETURN uid;
END $$;
REVOKE ALL ON FUNCTION dala_ensure_user(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION dala_ensure_user(text, text) TO dala_app;

-- "Delete my data": removes the user row, which cascades to farms and fields.
CREATE FUNCTION dala_delete_me() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF dala_current_user() IS NULL THEN RAISE EXCEPTION 'no user'; END IF;
  DELETE FROM app_user WHERE id = dala_current_user();
END $$;
REVOKE ALL ON FUNCTION dala_delete_me() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION dala_delete_me() TO dala_app;

GRANT USAGE ON SCHEMA public TO dala_app;
GRANT SELECT ON app_user TO dala_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON farm, field TO dala_app;
REVOKE UPDATE (owner_id, id, created_at) ON farm FROM dala_app;
REVOKE UPDATE (owner_id, id, created_at, schema_version) ON field FROM dala_app;

ALTER TABLE app_user ENABLE ROW LEVEL SECURITY;
-- app_user is not FORCEd: its owner runs the two SECURITY DEFINER functions above. dala_app is not
-- the owner, so the policy below always applies to the API.
ALTER TABLE farm ENABLE ROW LEVEL SECURITY;
ALTER TABLE farm FORCE ROW LEVEL SECURITY;
ALTER TABLE field ENABLE ROW LEVEL SECURITY;
ALTER TABLE field FORCE ROW LEVEL SECURITY;

CREATE POLICY app_user_self ON app_user FOR SELECT TO dala_app USING (id = dala_current_user());
CREATE POLICY farm_owner ON farm FOR ALL TO dala_app
  USING (owner_id = dala_current_user()) WITH CHECK (owner_id = dala_current_user());
CREATE POLICY field_owner ON field FOR ALL TO dala_app
  USING (owner_id = dala_current_user()) WITH CHECK (owner_id = dala_current_user());
