#!/bin/bash
# HBntory - create the read-only database user for the Product MCP Server.
# Runs automatically ONCE, when the database volume is first created
# (after 01-schema.sql has created the tables).
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- A login role that can read stock data and nothing else
    CREATE ROLE ${MCP_DB_USER} WITH LOGIN PASSWORD '${MCP_DB_PASSWORD}';

    -- Allow it to connect to our database and see the public schema
    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO ${MCP_DB_USER};
    GRANT USAGE ON SCHEMA public TO ${MCP_DB_USER};

    -- Read-only access to the two stock tables only (no users table)
    GRANT SELECT ON branches, branch_stock TO ${MCP_DB_USER};
EOSQL
