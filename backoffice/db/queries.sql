-- Reference queries for the backoffice service. NOT run automatically.
-- Replace the example values with bound parameters in application code.

-- Set an absolute quantity (e.g. after a stocktake)
INSERT INTO branch_stock (branch_id, sku, quantity)
VALUES (1, 'HB-MON-2102', 25)
ON CONFLICT (branch_id, sku)
DO UPDATE SET quantity = EXCLUDED.quantity, updated_at = now();

-- Receive stock (positive amounts only)
INSERT INTO branch_stock (branch_id, sku, quantity)
VALUES (1, 'HB-MON-2102', 5)
ON CONFLICT (branch_id, sku)
DO UPDATE SET quantity = branch_stock.quantity + EXCLUDED.quantity,
              updated_at = now();

-- Remove stock (e.g. 2 sold). An upsert with a negative quantity fails the
-- CHECK constraint even when the row exists, so use UPDATE.
-- "UPDATE 0" means the item is not stocked or there is not enough of it.
UPDATE branch_stock
SET quantity = quantity - 2
WHERE branch_id = 1 AND sku = 'HB-MON-2102' AND quantity >= 2;
