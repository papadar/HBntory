-- HBntory - TEST stock data for developing and testing the MCP stock tools.
-- Not production data. Safe to run more than once.
-- Run with:
--   docker compose exec -T db psql -U hbntory_app -d hbntory < product_mcp_server/db/test_stock.sql

-- Three branches (Melbourne CBD and Geelong match Aladar's seed.py)
INSERT INTO branches (branch_name)
VALUES ('Melbourne CBD'), ('Geelong'), ('Ballarat')
ON CONFLICT (branch_name) DO NOTHING;

-- Stock per branch and SKU (SKUs are real products in the Product API)
INSERT INTO branch_stock (branch_id, sku, quantity)
SELECT b.branch_id, v.sku, v.quantity
FROM (VALUES
    ('Melbourne CBD', 'HB-LAP-1001', 5),
    ('Melbourne CBD', 'HB-KBD-4101', 10),
    ('Melbourne CBD', 'HB-MSE-4201', 8),
    ('Melbourne CBD', 'HB-MON-2102', 3),
    ('Melbourne CBD', 'HB-HDS-5301', 0),
    ('Geelong',       'HB-LAP-1001', 2),
    ('Geelong',       'HB-KBD-4101', 4),
    ('Geelong',       'HB-MSE-4201', 12),
    ('Geelong',       'HB-MON-2102', 6),
    ('Geelong',       'HB-CAM-5101', 7),
    ('Ballarat',      'HB-LAP-1001', 0),
    ('Ballarat',      'HB-KBD-4101', 15),
    ('Ballarat',      'HB-MSE-4201', 2),
    ('Ballarat',      'HB-SSD-7101', 9)
) AS v(branch_name, sku, quantity)
JOIN branches b ON b.branch_name = v.branch_name
ON CONFLICT (branch_id, sku) DO UPDATE SET quantity = EXCLUDED.quantity;
