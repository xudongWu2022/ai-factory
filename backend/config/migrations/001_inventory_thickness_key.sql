-- Migration 001 — make board thickness part of the inventory key.
--
-- Why: cutting is partitioned by (color, thickness) so an 18mm carcass and a
-- 15mm drawer box can share an order without sharing a sheet. The old
-- UNIQUE (board_type, color) made that unusable in practice: a raw sheet is
-- board_type 'T0-1219.2x2438.4' at BOTH thicknesses, so the shop could only
-- ever stock one of them per colour.
--
-- Safe to re-run. Existing rows keep their thickness (NULL becomes 18, which
-- is what every pre-migration row actually was).
--
-- Apply: Supabase Dashboard → SQL Editor → paste → Run.

BEGIN;

-- 1. No NULL thickness may survive: the engines read a missing thickness as
--    the 18mm carcass standard, and the key below cannot contain NULLs.
UPDATE inventory SET thickness = 18 WHERE thickness IS NULL;
ALTER TABLE inventory ALTER COLUMN thickness SET DEFAULT 18;
ALTER TABLE inventory ALTER COLUMN thickness SET NOT NULL;

-- 2. Swap the uniqueness key.
ALTER TABLE inventory DROP CONSTRAINT IF EXISTS inventory_board_type_color_uk;
ALTER TABLE inventory DROP CONSTRAINT IF EXISTS inventory_board_type_color_thickness_uk;
ALTER TABLE inventory
  ADD CONSTRAINT inventory_board_type_color_thickness_uk
  UNIQUE (board_type, color, thickness);

COMMIT;
