"""Load development data: user types, branches, one admin user, sample stock.

Stock covers every active product in the Product API:
- each product gets 1-10 units in a branch that carries it;
- about a quarter of products are in stock in one branch only; the other branch
  holds a 0 row (it normally carries the product but is sold out);
- laptops add up to at least MIN_LAPTOPS units across the branches.

The quantities come from a fixed random seed, so everyone gets the same sample
data for the same catalogue.

Safe to run more than once: existing rows are left unchanged.

The Product API is read on the host's published port (http://localhost:5001).
Set SEED_PRODUCT_API_URL to use another address. PRODUCT_API_URL in .env is the
address inside Docker, so it isn't used here.
"""
import json
import os
import random
import sys
from pathlib import Path
from urllib.request import urlopen

import psycopg
from argon2 import PasswordHasher
from dotenv import load_dotenv

USER_TYPES = ("admin", "manager", "staff")
BRANCHES = ("Melbourne CBD", "Geelong")

MIN_QUANTITY, MAX_QUANTITY = 1, 10
ONE_BRANCH_SHARE = 0.25   # share of products in stock in one branch only
LAPTOP_CATEGORY = "Laptops"
MIN_LAPTOPS = 6           # laptop units in stock across all branches
RANDOM_SEED = 2026        # change it to get a different, still repeatable, layout

PAGE_SIZE = 100
MAX_PAGES = 100
TIMEOUT = 10  # seconds


def require(name):
    value = os.getenv(name)
    if not value:
        sys.exit(f"Missing {name}. Add it to your .env file.")
    return value


def fetch_products(base_url):
    """Every active product as {"sku": ..., "category": ...}, sorted by SKU.

    The API hides discontinued products by default, so they are never stocked.
    """
    base = base_url.rstrip("/")
    products, offset = {}, 0
    try:
        for _ in range(MAX_PAGES):
            url = f"{base}/api/v1/products?limit={PAGE_SIZE}&offset={offset}"
            with urlopen(url, timeout=TIMEOUT) as response:
                data = json.load(response)
            results = data["results"]
            for product in results:
                sku = product.get("sku")
                if isinstance(sku, str) and sku.strip():
                    products[sku.strip().upper()] = product.get("category") or ""
            offset += len(results)
            if not results or offset >= data["count"]:
                break
        else:
            sys.exit(f"The Product API catalogue did not end after {MAX_PAGES} pages.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        sys.exit(
            f"Could not read the Product API at {base} ({error}).\n"
            "Start it with `docker compose up -d product-api`, or set SEED_PRODUCT_API_URL."
        )
    if not products:
        sys.exit(f"The Product API at {base} returned no products.")
    return [{"sku": sku, "category": products[sku]} for sku in sorted(products)]


def plan_stock(products, branches, rng):
    """Return {(branch, sku): quantity} for every product in every branch.

    A quantity of 0 means the branch carries the product but has none in stock.
    """
    if len(branches) < 2:
        sys.exit("The stock plan needs at least two branches.")
    laptops = [p["sku"] for p in products if p["category"] == LAPTOP_CATEGORY]
    if not laptops:
        sys.exit(f"The Product API has no products in the {LAPTOP_CATEGORY!r} category.")

    plan = {}
    for product in products:
        stocked = list(branches)
        if rng.random() < ONE_BRANCH_SHARE:
            stocked = [rng.choice(branches)]
        for branch in branches:
            in_stock = branch in stocked
            plan[branch, product["sku"]] = rng.randint(MIN_QUANTITY, MAX_QUANTITY) if in_stock else 0

    # Every branch should be missing at least one product that the other branches have.
    for branch in branches:
        if not any(qty == 0 for (b, _), qty in plan.items() if b == branch):
            # Only take a product every branch has, so it stays in stock somewhere.
            everywhere = [p["sku"] for p in products
                          if all(plan[b, p["sku"]] > 0 for b in branches)]
            candidates = [sku for sku in everywhere if sku not in laptops] or everywhere
            if candidates:
                plan[branch, rng.choice(candidates)] = 0

    # Top up laptops, one unit at a time, until there are at least MIN_LAPTOPS in stock.
    laptop_rows = [key for key in plan if key[1] in laptops and plan[key] > 0]
    if not laptop_rows:  # every laptop ended up at 0: stock the first one in the first branch
        laptop_rows = [(branches[0], laptops[0])]
        plan[laptop_rows[0]] = MIN_QUANTITY
    while sum(plan[key] for key in laptop_rows) < MIN_LAPTOPS:
        room = [key for key in laptop_rows if plan[key] < MAX_QUANTITY]
        if not room:
            sys.exit(f"Cannot reach {MIN_LAPTOPS} laptops with at most {MAX_QUANTITY} per row.")
        plan[rng.choice(room)] += 1

    return plan


def main():
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    admin_password = require("ADMIN_PASSWORD")
    api_url = os.getenv("SEED_PRODUCT_API_URL", "http://localhost:5001")

    # Read the catalogue first, so an unreachable API leaves the database untouched.
    products = fetch_products(api_url)
    plan = plan_stock(products, BRANCHES, random.Random(RANDOM_SEED))
    laptops = {p["sku"] for p in products if p["category"] == LAPTOP_CATEGORY}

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

        added = 0
        with conn.cursor() as cur:
            for (branch_name, sku), quantity in sorted(plan.items()):
                cur.execute(
                    "INSERT INTO branch_stock (branch_id, sku, quantity) "
                    "SELECT branch_id, %s, %s FROM branches "
                    "WHERE branch_name = %s "
                    "ON CONFLICT (branch_id, sku) DO NOTHING",
                    (sku, quantity, branch_name),
                )
                added += cur.rowcount

        # PasswordHasher uses Argon2id by default and salts each hash.
        password_hash = PasswordHasher().hash(admin_password)
        # The admin has no branch (branch_id stays NULL), as in the spec.
        conn.execute(
            "INSERT INTO users (username, password_hash, user_type_id) "
            "SELECT 'admin', %s, user_type_id "  # usernames are lowercase
            "FROM user_types WHERE type_name = 'admin' "
            "ON CONFLICT (username) DO NOTHING",
            (password_hash,),
        )

        # Rows that already existed were kept, so check what the database really holds.
        laptop_units = conn.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM branch_stock WHERE sku = ANY(%s)",
            (sorted(laptops),),
        ).fetchone()[0]

    print(f"Seed complete: {len(products)} products, {added} new stock rows "
          f"({len(plan) - added} already present). Laptops in stock: {laptop_units}.")
    if laptop_units < MIN_LAPTOPS:
        print(f"Warning: fewer than {MIN_LAPTOPS} laptops in stock because existing rows were "
              "kept. Reset the database (docker compose down -v) and seed again.")


if __name__ == "__main__":
    main()
