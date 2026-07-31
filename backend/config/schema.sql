
-- ════════════════════════════════════════════════
-- AI Factory — Supabase Schema
-- ════════════════════════════════════════════════

-- 0. Box Colors registry (drives non-hard-coded color options)
CREATE TABLE IF NOT EXISTS box_colors (
  key text PRIMARY KEY,
  name_en text NOT NULL,
  name_zh text NOT NULL,
  name_es text NOT NULL,
  hex_color text NOT NULL DEFAULT '#FFFFFF',
  has_grain boolean NOT NULL DEFAULT true,
  sort_order int NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz DEFAULT now(),
  updated_at timestamptz DEFAULT now()
);

-- Existing registries predate grain configuration. Unknown/custom colours use
-- the safe directional default; the two white sheet goods are non-directional.
ALTER TABLE box_colors ADD COLUMN IF NOT EXISTS has_grain boolean;
UPDATE box_colors SET has_grain = false WHERE key IN ('WhiteBirch', 'WhiteMelamine');
UPDATE box_colors SET has_grain = true WHERE has_grain IS NULL;
ALTER TABLE box_colors ALTER COLUMN has_grain SET DEFAULT true;
ALTER TABLE box_colors ALTER COLUMN has_grain SET NOT NULL;

CREATE TABLE IF NOT EXISTS material_options (
  key text PRIMARY KEY,
  name_en text NOT NULL,
  name_zh text NOT NULL,
  name_es text NOT NULL,
  sort_order int NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz DEFAULT now(),
  updated_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS board_specs (
  id bigserial PRIMARY KEY,
  board_type text UNIQUE NOT NULL,
  level text NOT NULL CHECK (level IN ('T0', 'T1')),
  name text NOT NULL,
  width float NOT NULL,
  height float NOT NULL,
  thickness float NOT NULL DEFAULT 18,
  is_raw boolean NOT NULL DEFAULT false,
  is_recoverable boolean NOT NULL DEFAULT false,
  is_active boolean NOT NULL DEFAULT true,
  sort_order int NOT NULL DEFAULT 0,
  created_at timestamptz DEFAULT now(),
  updated_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cabinet_item_rules (
  id bigserial PRIMARY KEY,
  prefix text UNIQUE NOT NULL,
  cab_type text NOT NULL CHECK (cab_type IN ('base', 'wall', 'tall', 'skip')),
  cab_shape text NOT NULL DEFAULT 'standard',
  cut_policy text NOT NULL DEFAULT 'allow' CHECK (cut_policy IN ('allow', 'skip')),
  skip_reason text,
  sort_order int NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz DEFAULT now(),
  updated_at timestamptz DEFAULT now()
);

-- 1. Inventory table (replaces data/t1_inventory.xlsx)
CREATE TABLE IF NOT EXISTS inventory (
  id serial PRIMARY KEY,
  board_type text NOT NULL,
  color text NOT NULL DEFAULT 'WhiteBirch' REFERENCES box_colors(key) ON UPDATE CASCADE,
  name text NOT NULL,
  material text DEFAULT 'MDF',
  category text DEFAULT 'main' CHECK (category IN ('main', 'sub', 'aux')),
  height float NOT NULL,
  width float NOT NULL,
  -- Stock identity is (board_type, color, thickness). A 1219.2×2438.4 raw
  -- sheet carries the same board_type at 18mm and at 15mm but is a different
  -- physical board, so thickness must be part of the key — otherwise an order
  -- mixing 18mm carcasses with 15mm drawer boxes cannot stock both.
  thickness float NOT NULL DEFAULT 18,
  stock int NOT NULL DEFAULT 0,
  threshold int NOT NULL DEFAULT 10,
  unit text DEFAULT 'pcs',
  updated_at timestamptz DEFAULT now(),
  CONSTRAINT inventory_board_type_color_thickness_uk UNIQUE (board_type, color, thickness)
);

-- 2. Orders table (task queue)
CREATE TABLE IF NOT EXISTS orders (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id text UNIQUE NOT NULL,
  filename text,
  status text DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'cut_done', 'failed')),
  cut_mode text NOT NULL DEFAULT 't0_start' CHECK (cut_mode IN ('inventory_first', 't0_start')),
  cut_algorithm text NOT NULL DEFAULT 'vertical_rip_stack' CHECK (cut_algorithm IN ('efficient', 'full_sheet_stack', 'stack_efficiency', 'stack_stretcher', 'vertical_rip_stack')),
  cabinet_structure text NOT NULL DEFAULT 'v2' CHECK (cabinet_structure IN ('v1', 'v2')),
  toe_kick_height_mm float NOT NULL DEFAULT 100.6,
  trim_loss_mm float DEFAULT 5,
  cabinets_summary text,
  utilization float,
  boards_used int,
  total_parts int,
  cut_result_json jsonb,
  cut_confirmed_at timestamptz,
  t0_start_requested_at timestamptz,
  extra_boards_used jsonb DEFAULT '[]',
  file_url text,
  created_at timestamptz DEFAULT now(),
  completed_at timestamptz
);

-- Existing deployments may already have orders. Preserve historical rows as
-- efficient-algorithm runs, while defaulting new rows to Vertical Rip Stack.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS cut_algorithm text;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS trim_loss_mm float;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS cabinet_structure text;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS toe_kick_height_mm float;
ALTER TABLE orders ALTER COLUMN cut_mode SET DEFAULT 't0_start';
UPDATE orders SET cut_algorithm = 'efficient' WHERE cut_algorithm IS NULL;
UPDATE orders SET trim_loss_mm = 5 WHERE trim_loss_mm IS NULL AND cut_algorithm = 'efficient';
UPDATE orders SET trim_loss_mm = 5 WHERE trim_loss_mm IS NULL;
ALTER TABLE orders ALTER COLUMN cut_algorithm SET DEFAULT 'vertical_rip_stack';
ALTER TABLE orders ALTER COLUMN cut_algorithm SET NOT NULL;
ALTER TABLE orders ALTER COLUMN trim_loss_mm SET DEFAULT 5;
UPDATE orders SET cabinet_structure = 'v2' WHERE cabinet_structure IS NULL;
UPDATE orders SET toe_kick_height_mm = 100.6 WHERE toe_kick_height_mm IS NULL;
-- 4" is 100.6 everywhere now. Migrate orders still carrying the old 101.6 so a
-- re-run produces the same panels as a fresh order. Already-computed
-- cut_result_json is untouched; drop this line to keep historical settings.
UPDATE orders SET toe_kick_height_mm = 100.6 WHERE toe_kick_height_mm = 101.6;
ALTER TABLE orders ALTER COLUMN cabinet_structure SET DEFAULT 'v2';
ALTER TABLE orders ALTER COLUMN cabinet_structure SET NOT NULL;
ALTER TABLE orders ALTER COLUMN toe_kick_height_mm SET DEFAULT 100.6;
ALTER TABLE orders ALTER COLUMN toe_kick_height_mm SET NOT NULL;
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_cut_algorithm_check;
ALTER TABLE orders
  ADD CONSTRAINT orders_cut_algorithm_check
  CHECK (cut_algorithm IN ('efficient', 'full_sheet_stack', 'stack_efficiency', 'stack_stretcher', 'vertical_rip_stack'));
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'orders_cabinet_structure_check'
  ) THEN
    ALTER TABLE orders
      ADD CONSTRAINT orders_cabinet_structure_check
      CHECK (cabinet_structure IN ('v1', 'v2'));
  END IF;
END $$;

-- 3. BOM History table
CREATE TABLE IF NOT EXISTS bom_history (
  id serial PRIMARY KEY,
  job_id text REFERENCES orders(job_id),
  boards_used int,
  total_parts int,
  overall_utilization float,
  total_waste_mm float,
  total_cost float DEFAULT 0,
  created_at timestamptz DEFAULT now()
);

-- 4. Inventory transaction history
CREATE TABLE IF NOT EXISTS inventory_transactions (
  id bigserial PRIMARY KEY,
  order_id uuid REFERENCES orders(id) ON DELETE SET NULL,
  job_id text,
  board_type text NOT NULL,
  color text NOT NULL DEFAULT 'WhiteBirch' REFERENCES box_colors(key) ON UPDATE CASCADE,
  quantity_delta int NOT NULL,
  action text NOT NULL CHECK (
    action IN (
      'consume_stock',
      'recover_stock',
      'revert_consume',
      'revert_recover',
      'manual_adjust'
    )
  ),
  notes text,
  metadata jsonb DEFAULT '{}',
  created_at timestamptz DEFAULT now()
);

-- Auto-update updated_at on inventory changes
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_inventory_updated ON inventory;
CREATE TRIGGER trg_inventory_updated
  BEFORE UPDATE ON inventory
  FOR EACH ROW
  EXECUTE FUNCTION update_updated_at();

DROP TRIGGER IF EXISTS trg_box_colors_updated ON box_colors;
CREATE TRIGGER trg_box_colors_updated
  BEFORE UPDATE ON box_colors
  FOR EACH ROW
  EXECUTE FUNCTION update_updated_at();

DROP TRIGGER IF EXISTS trg_material_options_updated ON material_options;
CREATE TRIGGER trg_material_options_updated
  BEFORE UPDATE ON material_options
  FOR EACH ROW
  EXECUTE FUNCTION update_updated_at();

DROP TRIGGER IF EXISTS trg_board_specs_updated ON board_specs;
CREATE TRIGGER trg_board_specs_updated
  BEFORE UPDATE ON board_specs
  FOR EACH ROW
  EXECUTE FUNCTION update_updated_at();

DROP TRIGGER IF EXISTS trg_cabinet_item_rules_updated ON cabinet_item_rules;
CREATE TRIGGER trg_cabinet_item_rules_updated
  BEFORE UPDATE ON cabinet_item_rules
  FOR EACH ROW
  EXECUTE FUNCTION update_updated_at();

-- Enable RLS but allow all for now (will tighten later with auth)
ALTER TABLE inventory ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE bom_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE box_colors ENABLE ROW LEVEL SECURITY;
ALTER TABLE material_options ENABLE ROW LEVEL SECURITY;
ALTER TABLE board_specs ENABLE ROW LEVEL SECURITY;
ALTER TABLE cabinet_item_rules ENABLE ROW LEVEL SECURITY;

-- Permissive policies (open for development)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_inventory') THEN
    CREATE POLICY allow_all_inventory ON inventory FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_orders') THEN
    CREATE POLICY allow_all_orders ON orders FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_bom') THEN
    CREATE POLICY allow_all_bom ON bom_history FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_inventory_transactions') THEN
    CREATE POLICY allow_all_inventory_transactions ON inventory_transactions FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_box_colors') THEN
    CREATE POLICY allow_all_box_colors ON box_colors FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_material_options') THEN
    CREATE POLICY allow_all_material_options ON material_options FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_board_specs') THEN
    CREATE POLICY allow_all_board_specs ON board_specs FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_cabinet_item_rules') THEN
    CREATE POLICY allow_all_cabinet_item_rules ON cabinet_item_rules FOR ALL USING (true) WITH CHECK (true);
  END IF;
END $$;

-- ════════════════════════════════════════════════
-- Seed Data
-- ════════════════════════════════════════════════

-- Box Colors
INSERT INTO box_colors (key, name_en, name_zh, name_es, hex_color, has_grain, sort_order)
VALUES
  ('WhiteBirch',    'White Birch Plywood',   '白桦木胶合板',   'Contrachapado de Abedul Blanco', '#F5DEB3', false, 1),
  ('WhiteMelamine', 'White Melamine Plywood', '白色三聚氰胺板', 'Melamina Blanca',                '#FAFAFA', false, 2)
ON CONFLICT (key) DO UPDATE SET has_grain = EXCLUDED.has_grain;

-- Material Options
INSERT INTO material_options (key, name_en, name_zh, name_es, sort_order)
VALUES
  ('MDF',       'MDF',        '中密度纤维板', 'MDF',           1),
  ('Plywood',   'Plywood',    '胶合板',       'Contrachapado', 2),
  ('SolidWood', 'Solid Wood', '实木',         'Madera Maciza', 3)
ON CONFLICT (key) DO NOTHING;

-- Cabinet Item Rules: longest prefix wins. Only standard + allow rows are cut.
INSERT INTO cabinet_item_rules (prefix, cab_type, cab_shape, cut_policy, skip_reason, sort_order)
VALUES
  ('WAC', 'wall', 'special_diagonal_corner', 'skip', 'Corner wall cabinet requires custom BOM', 10),
  ('WBC', 'wall', 'special_blind_corner', 'skip', 'Blind corner wall cabinet requires custom BOM', 20),
  ('WDC', 'wall', 'special_diagonal_corner', 'skip', 'Diagonal corner wall cabinet requires custom BOM', 30),
  ('WES', 'wall', 'special_end_shelf', 'skip', 'Wall end shelf requires custom BOM', 40),
  ('WOS', 'wall', 'special_open_shelf', 'skip', 'Wall open shelf requires custom BOM', 50),
  ('WM', 'wall', 'special_microwave', 'skip', 'Wall microwave cabinet requires custom BOM', 60),
  ('RFW', 'wall', 'standard', 'allow', NULL, 100),
  ('WSL', 'wall', 'standard', 'allow', NULL, 110),
  ('WBF', 'wall', 'standard', 'allow', NULL, 120),
  ('W', 'wall', 'standard', 'allow', NULL, 1000),
  ('CSB', 'base', 'special_corner_sink', 'skip', 'Corner sink base requires custom BOM', 200),
  ('BCB', 'base', 'special_blind_corner', 'skip', 'Blind corner base requires custom BOM', 210),
  ('LSCB', 'base', 'special_lazy_susan', 'skip', 'Lazy Susan corner base requires custom BOM', 220),
  ('ESB', 'base', 'special_end_shelf', 'skip', 'Base end shelf requires custom BOM', 230),
  ('OSB', 'base', 'special_open_shelf', 'skip', 'Base open shelf requires custom BOM', 240),
  ('MB', 'base', 'special_microwave', 'skip', 'Base microwave cabinet requires custom BOM', 250),
  ('TCDRB', 'base', 'standard', 'allow', NULL, 300),
  ('TCFDB', 'base', 'standard', 'allow', NULL, 310),
  ('FDRSB', 'base', 'standard', 'allow', NULL, 320),
  ('1DRSB', 'base', 'standard', 'allow', NULL, 330),
  ('1DRB', 'base', 'standard', 'allow', NULL, 340),
  ('2DRB', 'base', 'standard', 'allow', NULL, 350),
  ('3DRB', 'base', 'standard', 'allow', NULL, 360),
  ('4DB', 'base', 'standard', 'allow', NULL, 370),
  ('2CDB', 'base', 'standard', 'allow', NULL, 380),
  ('1CDB', 'base', 'standard', 'allow', NULL, 390),
  ('FDB', 'base', 'standard', 'allow', NULL, 400),
  ('SPB', 'base', 'standard', 'allow', NULL, 410),
  ('VFB', 'base', 'standard', 'allow', NULL, 420),
  ('VSB', 'base', 'standard', 'allow', NULL, 430),
  ('VF2D', 'base', 'standard', 'allow', NULL, 440),
  ('V2D', 'base', 'standard', 'allow', NULL, 450),
  ('V3D', 'base', 'standard', 'allow', NULL, 460),
  ('V4D', 'base', 'standard', 'allow', NULL, 470),
  ('VKD', 'base', 'standard', 'allow', NULL, 480),
  ('VF', 'base', 'standard', 'allow', NULL, 490),
  ('V', 'base', 'standard', 'allow', NULL, 500),
  ('B', 'base', 'standard', 'allow', NULL, 1000),
  ('SO', 'tall', 'standard', 'allow', NULL, 600),
  ('DO', 'tall', 'standard', 'allow', NULL, 610),
  ('TP', 'tall', 'standard', 'allow', NULL, 620),
  -- Tall panel items: longer prefixes win over generic 'TP' rule above.
  ('TP1275',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 621),
  ('TP1296',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 622),
  ('TP2572',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 623),
  ('TP2584',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 624),
  ('TP2590',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 625),
  ('TP2594',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 626),
  ('TP2596',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 627),
  ('TP25108', 'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 628),
  ('TP3296',  'skip', 'filler_panel', 'skip', 'Tall panel is not a cabinet box', 629),
  ('FLOATING-SHELF', 'skip', 'accessory', 'skip', 'Floating shelf is not a cabinet box', 700),
  ('DWP', 'skip', 'filler_panel', 'skip', 'Decorative panel is not a cabinet box', 710),
  ('RFP', 'skip', 'filler_panel', 'skip', 'Refrigerator panel is not a cabinet box', 720),
  ('BF', 'skip', 'filler_panel', 'skip', 'Base filler is not a cabinet box', 730),
  ('BP', 'skip', 'filler_panel', 'skip', 'Base panel is not a cabinet box', 740),
  ('TF', 'skip', 'filler_panel', 'skip', 'Tall filler is not a cabinet box', 750),
  ('WF', 'skip', 'filler_panel', 'skip', 'Wall filler is not a cabinet box', 760),
  ('WP', 'skip', 'filler_panel', 'skip', 'Wall panel is not a cabinet box', 770),
  ('VP', 'skip', 'filler_panel', 'skip', 'Vanity panel/filler is not a cabinet box', 780),
  ('IP', 'skip', 'panel', 'skip', 'Panel item is not a cabinet box', 790),
  ('RT', 'skip', 'accessory', 'skip', 'Roll out tray is not a cabinet box', 800),
  ('TK', 'skip', 'accessory', 'skip', 'Toe kick is not a cabinet box', 810)
ON CONFLICT (prefix) DO UPDATE SET
  cab_type = EXCLUDED.cab_type,
  cab_shape = EXCLUDED.cab_shape,
  cut_policy = EXCLUDED.cut_policy,
  skip_reason = EXCLUDED.skip_reason,
  sort_order = EXCLUDED.sort_order,
  is_active = true;

-- Board Specs (edge-band corrected widths; the 拉条 strip is non-recoverable)
-- 100.6 = 4" − 1mm edge band. There is no 101.6 board type: no engine ever
-- recovered a strip that narrow (recovery floors at min_recoverable_width=200
-- and only rips 608.6/303.8), so the old T1-101.6 spec row is dropped below.
INSERT INTO board_specs (board_type, level, name, width, height, thickness, is_raw, is_recoverable, sort_order)
VALUES
  ('T0-1219.2x2438.4', 'T0', 'T0 Full Sheet',          1219.2, 2438.4, 18, true,  false, 0),
  ('T1-303.8x2438.4',  'T1', 'T1 Recovered 303.8mm',   303.8,  2438.4, 18, false, true,  10),
  ('T1-608.6x2438.4',  'T1', 'T1 Recovered 608.6mm',   608.6,  2438.4, 18, false, true,  20),
  ('T1-100.6x2438.4',  'T1', 'T1 Recovered 100.6mm',   100.6,  2438.4, 18, false, false, 30),
  ('T1-285.8x2438.4',  'T1', 'T1 Recovered 285.8mm',   285.8,  2438.4, 18, false, true,  40),
  ('T1-264.8x2438.4',  'T1', 'T1 Recovered 264.8mm',   264.8,  2438.4, 18, false, true,  50),
  ('T1-590.6x2438.4',  'T1', 'T1 Recovered 590.6mm',   590.6,  2438.4, 18, false, true,  60),
  ('T1-569.6x2438.4',  'T1', 'T1 Recovered 569.6mm',   569.6,  2438.4, 18, false, true,  70),
  ('T1-762x2438.4',    'T1', 'T1 Recovered 762mm',      762.0,  2438.4, 18, false, true,  80),
  ('T1-838.2x2438.4',  'T1', 'T1 Recovered 838.2mm',    838.2,  2438.4, 18, false, true,  90)
ON CONFLICT (board_type) DO UPDATE SET
  name = EXCLUDED.name,
  width = EXCLUDED.width,
  height = EXCLUDED.height,
  thickness = EXCLUDED.thickness,
  is_raw = EXCLUDED.is_raw,
  is_recoverable = EXCLUDED.is_recoverable,
  is_active = true,
  sort_order = EXCLUDED.sort_order;

-- Inventory: cross-join board_specs × production colors to seed all rows
WITH production_colors AS (
  SELECT key AS color FROM box_colors WHERE key IN ('WhiteBirch', 'WhiteMelamine')
),
sizes AS (
  SELECT board_type, width, height, name
  FROM board_specs
  WHERE is_active = true
)
INSERT INTO inventory (
  board_type, color, name, material, category,
  height, width, thickness, stock, threshold, unit
)
SELECT
  sizes.board_type,
  production_colors.color,
  sizes.name,
  'MDF',
  'main',
  sizes.height,
  sizes.width,
  18,
  0,
  CASE WHEN sizes.board_type LIKE 'T0-%' THEN 10 ELSE 5 END,
  'pcs'
FROM production_colors
CROSS JOIN sizes
ON CONFLICT (board_type, color, thickness) DO NOTHING;

-- ════════════════════════════════════════════════
-- Cutting Stats (per-part records written on cut confirm)
-- ════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS cutting_stats (
  id bigserial PRIMARY KEY,
  job_id text REFERENCES orders(job_id) ON DELETE CASCADE,
  board_type text NOT NULL,
  t2_height float NOT NULL,
  t2_width float NOT NULL,
  component text DEFAULT '',
  cab_id text DEFAULT '',
  quantity int NOT NULL DEFAULT 1,
  created_at timestamptz DEFAULT now()
);

ALTER TABLE cutting_stats ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'allow_all_cutting_stats') THEN
    CREATE POLICY allow_all_cutting_stats ON cutting_stats FOR ALL USING (true) WITH CHECK (true);
  END IF;
END $$;
