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
    username       TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    user_type_id   INTEGER NOT NULL REFERENCES user_types(user_type_id),
    branch_id      INTEGER NOT NULL REFERENCES branches(branch_id),
    deleted_at     TIMESTAMPTZ               -- NULL = active; set = soft-deleted
);

CREATE INDEX idx_users_branch ON users(branch_id);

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
