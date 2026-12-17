-- Brings a database created from an older schema.sql up to date:
--   * usernames are stored in lowercase (existing ones are converted)
--   * the login_failures table used to rate-limit sign-ins
--
-- New databases get all of this from schema.sql; this file is only for existing ones.
-- Safe to run more than once. Run from the repository root:
--   docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
--     < backoffice/db/migrations/001_lowercase_usernames_and_login_failures.sql

BEGIN;

-- Stop if two accounts would end up with the same name (for example "Sam" and "sam").
-- The app already refuses such names, so this should never fire; if it does, rename one first.
DO $$
DECLARE
    clashes TEXT;
BEGIN
    SELECT string_agg(names, '; ') INTO clashes
    FROM (
        SELECT string_agg(username, ', ' ORDER BY username) AS names
        FROM users
        GROUP BY lower(username)
        HAVING count(*) > 1
    ) AS duplicate_groups;

    IF clashes IS NOT NULL THEN
        RAISE EXCEPTION 'These usernames differ only by case, rename all but one of each first: %', clashes;
    END IF;
END
$$;

UPDATE users SET username = lower(username) WHERE username <> lower(username);

CREATE OR REPLACE FUNCTION lowercase_username() RETURNS trigger AS $$
BEGIN
    NEW.username = lower(NEW.username);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_users_lowercase_username ON users;
CREATE TRIGGER trg_users_lowercase_username
BEFORE INSERT OR UPDATE OF username ON users
FOR EACH ROW EXECUTE FUNCTION lowercase_username();

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_username_lowercase;
ALTER TABLE users ADD CONSTRAINT users_username_lowercase CHECK (username = lower(username));

CREATE TABLE IF NOT EXISTS login_failures (
    failure_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_ip   TEXT NOT NULL,
    username    TEXT NOT NULL,
    failed_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_login_failures_ip_time ON login_failures(client_ip, failed_at);
CREATE INDEX IF NOT EXISTS idx_login_failures_ip_user_time ON login_failures(client_ip, username, failed_at);

COMMIT;
