"""Load development data: user types, branches, one admin user, sample stock.

Safe to run more than once: existing rows are left unchanged.
"""
import os
import sys
from pathlib import Path

import psycopg
from argon2 import PasswordHasher
from dotenv import load_dotenv

USER_TYPES = ("admin", "manager", "staff")
BRANCHES = ("Melbourne CBD", "Geelong")
SKUS = ("HB-MON-2102", "HB-KBD-4101")  # both exist in the Product API
QUANTITY = 5


def require(name):
    value = os.getenv(name)
    if not value:
        sys.exit(f"Missing {name}. Add it to your .env file.")
    return value


def main():
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    admin_password = require("ADMIN_PASSWORD")

    # One transaction: everything is committed, or nothing is.
    with psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=require("POSTGRES_DB"),
        user=require("POSTGRES_USER"),
        password=require("POSTGRES_PASSWORD"),
    ) as conn:
        for type_name in USER_TYPES:
            conn.execute(
                "INSERT INTO user_types (type_name) VALUES (%s) "
                "ON CONFLICT (type_name) DO NOTHING",
                (type_name,),
            )

        for branch_name in BRANCHES:
            conn.execute(
                "INSERT INTO branches (branch_name) VALUES (%s) "
                "ON CONFLICT (branch_name) DO NOTHING",
                (branch_name,),
            )
            for sku in SKUS:
                conn.execute(
                    "INSERT INTO branch_stock (branch_id, sku, quantity) "
                    "SELECT branch_id, %s, %s FROM branches "
                    "WHERE branch_name = %s "
                    "ON CONFLICT (branch_id, sku) DO NOTHING",
                    (sku, QUANTITY, branch_name),
                )

        # PasswordHasher uses Argon2id by default and salts each hash.
        password_hash = PasswordHasher().hash(admin_password)
        conn.execute(
            "INSERT INTO users "
            "(username, password_hash, user_type_id, branch_id) "
            "SELECT 'admin', %s, t.user_type_id, b.branch_id "  # usernames are lowercase
            "FROM user_types t, branches b "
            "WHERE t.type_name = 'admin' AND b.branch_name = %s "
            "ON CONFLICT (username) DO NOTHING",
            (password_hash, BRANCHES[0]),
        )

    print("Seed complete.")


if __name__ == "__main__":
    main()
