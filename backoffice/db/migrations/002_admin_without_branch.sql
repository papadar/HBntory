-- Brings a database created from an older schema.sql up to date:
--   * users.branch_id becomes optional; the admin's branch is cleared, as in the spec
--   * a trigger keeps it that way: admin has no branch, common users (manager, staff) must have one
--
-- New databases get all of this from schema.sql; this file is only for existing ones.
-- Safe to run more than once. Run from the repository root:
--   docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
--     < backoffice/db/migrations/002_admin_without_branch.sql

BEGIN;

ALTER TABLE users ALTER COLUMN branch_id DROP NOT NULL;

UPDATE users u
SET branch_id = NULL
FROM user_types t
WHERE t.user_type_id = u.user_type_id
  AND t.type_name = 'admin'
  AND u.branch_id IS NOT NULL;

CREATE OR REPLACE FUNCTION check_user_branch() RETURNS trigger AS $$
DECLARE
    is_admin BOOLEAN;
BEGIN
    SELECT type_name = 'admin' INTO is_admin
    FROM user_types WHERE user_type_id = NEW.user_type_id;

    IF is_admin AND NEW.branch_id IS NOT NULL THEN
        RAISE EXCEPTION 'The admin user has no branch: branch_id must be NULL'
            USING ERRCODE = 'check_violation';
    ELSIF NOT is_admin AND NEW.branch_id IS NULL THEN
        RAISE EXCEPTION 'Common users (manager, staff) must have a branch'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;  -- an unknown user_type_id is left to the foreign key to reject
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_users_check_branch ON users;
CREATE TRIGGER trg_users_check_branch
BEFORE INSERT OR UPDATE OF user_type_id, branch_id ON users
FOR EACH ROW EXECUTE FUNCTION check_user_branch();

COMMIT;
