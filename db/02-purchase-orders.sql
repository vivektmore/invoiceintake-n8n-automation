-- Synthetic purchase orders.
INSERT INTO purchase_orders (po_number, supplier, amount, is_open) VALUES
    ('PO-4101', 'Northstar Timber', 25000, true),
    ('PO-4102', 'Harbor Concrete', 40000, true),
    ('PO-4103', 'Brightline Electrical', 18000, true),
    ('PO-4104', 'Copperfield Plumbing', 12000, true),
    ('PO-4105', 'Ridgeway Tool Hire', 3000, true),
    ('PO-4106', 'Harbor Concrete', 9000, false);
