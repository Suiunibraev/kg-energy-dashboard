DROP POLICY IF EXISTS field_owner ON field;
DROP POLICY IF EXISTS farm_owner ON farm;
DROP POLICY IF EXISTS app_user_self ON app_user;
ALTER TABLE field NO FORCE ROW LEVEL SECURITY;
ALTER TABLE field DISABLE ROW LEVEL SECURITY;
ALTER TABLE farm NO FORCE ROW LEVEL SECURITY;
ALTER TABLE farm DISABLE ROW LEVEL SECURITY;
ALTER TABLE app_user DISABLE ROW LEVEL SECURITY;
REVOKE ALL ON farm, field, app_user FROM dala_app;
REVOKE USAGE ON SCHEMA public FROM dala_app;
DROP FUNCTION IF EXISTS dala_delete_me();
DROP FUNCTION IF EXISTS dala_ensure_user(text, text);
DROP FUNCTION IF EXISTS dala_current_user();
-- The dala_app role is cluster-wide and may be shared by other databases; drop it by hand if unused.
