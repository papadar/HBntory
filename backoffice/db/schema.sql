-- HBntory database schema (PostgreSQL 16)
-- Stores users, branches and stock. Product details stay in the Product API;
-- only the SKU is recorded here.

CREATE TABLE branches (
    branch_id    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    branch_name  TEXT NOT NULL UNIQUE
);

CREATE TABLE user_types (
    user_type_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type_name    TEXT NOT NULL UNIQUE      -- 'admin', 'manager', 'staff'
);

CREATE TABLE users (
    user_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username       TEXT NOT NULL UNIQUE,     -- always lowercase (trigger + CHECK below)
    password_hash  TEXT NOT NULL,
    user_type_id   INTEGER NOT NULL REFERENCES user_types(user_type_id),
    branch_id      INTEGER REFERENCES branches(branch_id),  -- NULL for the admin only (trigger below)
    deleted_at     TIMESTAMPTZ,              -- NULL = active; set = soft-deleted
    CONSTRAINT users_username_lowercase CHECK (username = lower(username))
);

CREATE INDEX idx_users_branch ON users(branch_id);

-- Any capitals written to users.username are converted to lowercase, whoever writes them.
CREATE FUNCTION lowercase_username() RETURNS trigger AS $$
BEGIN
    NEW.username = lower(NEW.username);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_users_lowercase_username
BEFORE INSERT OR UPDATE OF username ON users
FOR EACH ROW EXECUTE FUNCTION lowercase_username();

-- As in the spec, the admin has no branch and every common user (manager, staff) has one.
-- A CHECK can't read user_types, so a trigger enforces this on every write.
CREATE FUNCTION check_user_branch() RETURNS trigger AS $$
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

CREATE TRIGGER trg_users_check_branch
BEFORE INSERT OR UPDATE OF user_type_id, branch_id ON users
FOR EACH ROW EXECUTE FUNCTION check_user_branch();

-- Failed sign-ins, kept for a short window to rate-limit password guessing.
-- Old rows are removed by the backoffice app itself. Not granted to any read-only role.
CREATE TABLE login_failures (
    failure_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_ip   TEXT NOT NULL,
    username    TEXT NOT NULL,
    failed_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_login_failures_ip_time ON login_failures(client_ip, failed_at);
CREATE INDEX idx_login_failures_ip_user_time ON login_failures(client_ip, username, failed_at);

CREATE TABLE branch_stock (
    branch_id   INTEGER NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    sku         TEXT NOT NULL,
    quantity    INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (branch_id, sku)
);

CREATE INDEX idx_branch_stock_sku ON branch_stock(sku);

CREATE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_branch_stock_updated
BEFORE UPDATE ON branch_stock
FOR EACH ROW EXECUTE FUNCTION set_updated_at();
