-- Add directional-grain configuration to an existing box-colour registry.
-- Unknown/custom colours default to directional grain for production safety.
ALTER TABLE box_colors ADD COLUMN IF NOT EXISTS has_grain boolean;

UPDATE box_colors
SET has_grain = false
WHERE key IN ('WhiteBirch', 'WhiteMelamine');

UPDATE box_colors
SET has_grain = true
WHERE has_grain IS NULL;

ALTER TABLE box_colors ALTER COLUMN has_grain SET DEFAULT true;
ALTER TABLE box_colors ALTER COLUMN has_grain SET NOT NULL;
