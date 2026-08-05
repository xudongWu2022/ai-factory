-- Add the material-optimized Vertical Rip variant without changing the
-- Efficient, Stack Efficiency, or exact-dimension Vertical Rip algorithms.
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_cut_algorithm_check;
ALTER TABLE orders
  ADD CONSTRAINT orders_cut_algorithm_check
  CHECK (cut_algorithm IN (
    'efficient',
    'full_sheet_stack',
    'stack_efficiency',
    'stack_stretcher',
    'vertical_rip_stack'
  ));

ALTER TABLE orders
  ALTER COLUMN cut_algorithm SET DEFAULT 'vertical_rip_stack';
