"""
Deploy Supabase schema — run once to create tables and seed data.
Usage: python3 scripts/setup_schema.py

Step 1 (required): paste backend/config/schema.sql into Supabase SQL Editor and run it.
Step 2 (this script): seeds/updates data rows and creates the storage bucket.
"""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from config.supabase_client import supabase, SUPABASE_URL
from cabinet_calculator import DEFAULT_CABINET_ITEM_RULES

SCHEMA_SQL_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "backend", "config", "schema.sql"
)
MIGRATIONS_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "backend", "config", "migrations"
)

SEED_BOX_COLORS = [
    {"key": "WhiteBirch",    "name_en": "White Birch Plywood",    "name_zh": "白桦木胶合板",     "name_es": "Contrachapado de Abedul Blanco", "hex_color": "#F5DEB3", "has_grain": False, "sort_order": 1},
    {"key": "WhiteMelamine", "name_en": "White Melamine Plywood", "name_zh": "白色三聚氰胺板",   "name_es": "Melamina Blanca",                 "hex_color": "#FAFAFA", "has_grain": False, "sort_order": 2},
]

SEED_MATERIAL_OPTIONS = [
    {"key": "MDF",       "name_en": "MDF",        "name_zh": "中密度纤维板", "name_es": "MDF",           "sort_order": 1},
    {"key": "Plywood",   "name_en": "Plywood",    "name_zh": "胶合板",       "name_es": "Contrachapado", "sort_order": 2},
    {"key": "SolidWood", "name_en": "Solid Wood", "name_zh": "实木",         "name_es": "Madera Maciza", "sort_order": 3},
]

SEED_CABINET_ITEM_RULES = [
    {
        "prefix": rule["prefix"],
        "cab_type": rule["cab_type"],
        "cab_shape": rule["cab_shape"],
        "cut_policy": rule["cut_policy"],
        "skip_reason": rule.get("skip_reason"),
        "sort_order": rule["sort_order"],
        "is_active": True,
    }
    for rule in DEFAULT_CABINET_ITEM_RULES
]

SEED_BOARD_SPECS = [
    {"board_type": "T0-1219.2x2438.4", "level": "T0", "name": "T0 Full Sheet", "width": 1219.2, "height": 2438.4, "thickness": 18, "is_raw": True, "is_recoverable": False, "sort_order": 0},
    {"board_type": "T1-303.8x2438.4", "level": "T1", "name": "T1 Recovered 303.8mm", "width": 303.8, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 10},
    {"board_type": "T1-608.6x2438.4", "level": "T1", "name": "T1 Recovered 608.6mm", "width": 608.6, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 20},
    # 拉条 strip (4" − 1mm edge band); non-recoverable, the shop does not stock it.
    {"board_type": "T1-100.6x2438.4", "level": "T1", "name": "T1 Recovered 100.6mm", "width": 100.6, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": False, "sort_order": 29},
    {"board_type": "T1-285.8x2438.4", "level": "T1", "name": "T1 Recovered 285.8mm", "width": 285.8, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 40},
    {"board_type": "T1-264.8x2438.4", "level": "T1", "name": "T1 Recovered 264.8mm", "width": 264.8, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 50},
    {"board_type": "T1-590.6x2438.4", "level": "T1", "name": "T1 Recovered 590.6mm", "width": 590.6, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 60},
    {"board_type": "T1-569.6x2438.4", "level": "T1", "name": "T1 Recovered 569.6mm", "width": 569.6, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 70},
    {"board_type": "T1-762x2438.4", "level": "T1", "name": "T1 Recovered 762mm", "width": 762.0, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 80},
    {"board_type": "T1-838.2x2438.4", "level": "T1", "name": "T1 Recovered 838.2mm", "width": 838.2, "height": 2438.4, "thickness": 18, "is_raw": False, "is_recoverable": True, "sort_order": 90},
]

SEED_INVENTORY = [
    {
        "board_type": "T0-1219x2438",
        "color": "WhiteBirch",
        "name": "T0 Full Sheet",
        "material": "MDF",
        "category": "main",
        "height": 2438.4,
        "width": 1219.2,
        "thickness": 18,
        "stock": 50,
        "threshold": 10,
        "unit": "pcs",
    },
    {
        "board_type": "T1-303.8x2438",
        "color": "WhiteBirch",
        "name": "T1 Wall Stock (12\" - 1mm)",
        "material": "MDF",
        "category": "main",
        "height": 2438.4,
        "width": 303.8,
        "thickness": 18,
        "stock": 100,
        "threshold": 30,
        "unit": "pcs",
    },
    {
        "board_type": "T1-608.6x2438",
        "color": "WhiteBirch",
        "name": "T1 Base/Tall Stock (24\" - 1mm)",
        "material": "MDF",
        "category": "main",
        "height": 2438.4,
        "width": 608.6,
        "thickness": 18,
        "stock": 100,
        "threshold": 30,
        "unit": "pcs",
    },
    {
        "board_type": "S001-EdgeBand",
        "color": "WhiteBirch",
        "name": "Edge Banding 1mm White",
        "material": "PVC",
        "category": "sub",
        "height": 100000,
        "width": 22,
        "thickness": 1,
        "stock": 12,
        "threshold": 20,
        "unit": "rolls",
    },
    {
        "board_type": "A001-Hinge",
        "color": "WhiteBirch",
        "name": "Soft Close Hinge",
        "material": "Steel",
        "category": "aux",
        "height": 0,
        "width": 0,
        "thickness": 0,
        "stock": 1250,
        "threshold": 500,
        "unit": "pcs",
    },
]

COMMON_RECOVERY_WIDTHS = [303.8, 608.6, 285.8, 264.8, 590.6, 569.6, 762.0, 838.2]


def _width_code(width: float) -> str:
    text = f"{float(width):.1f}"
    return text[:-2] if text.endswith(".0") else text


for seed_color in ("WhiteBirch", "WhiteMelamine"):
    SEED_INVENTORY.append({
        "board_type": "T0-1219.2x2438.4",
        "color": seed_color,
        "name": "T0 Full Sheet",
        "material": "MDF",
        "category": "main",
        "height": 2438.4,
        "width": 1219.2,
        "thickness": 18,
        "stock": 0,
        "threshold": 10,
        "unit": "pcs",
    })
    for seed_width in COMMON_RECOVERY_WIDTHS:
        SEED_INVENTORY.append({
            "board_type": f"T1-{_width_code(seed_width)}x2438.4",
            "color": seed_color,
            "name": f"T1 Recovered {_width_code(seed_width)}mm",
            "material": "MDF",
            "category": "main",
            "height": 2438.4,
            "width": seed_width,
            "thickness": 18,
            "stock": 0,
            "threshold": 5,
            "unit": "pcs",
        })


def run():
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    
    # Execute SQL schema via Supabase's REST SQL endpoint
    print("📦 Deploying schema to Supabase...")
    
    print("⚡ Step 1 — deploy the schema SQL (if not done yet):")
    print(f"   Open {SCHEMA_SQL_PATH}")
    print("   Paste its contents into Supabase Dashboard → SQL Editor → Run")
    print()

    # An already-deployed database needs the incremental migrations instead of
    # a full schema re-run; schema.sql is CREATE-IF-NOT-EXISTS and will not
    # alter an existing table.
    if os.path.isdir(MIGRATIONS_DIR):
        migrations = sorted(f for f in os.listdir(MIGRATIONS_DIR) if f.endswith(".sql"))
        if migrations:
            print("⚡ Step 1b — for an EXISTING database, apply migrations in order:")
            for name in migrations:
                print(f"   {os.path.join(MIGRATIONS_DIR, name)}")
            print("   Each is idempotent; paste into SQL Editor → Run")
            print()
    
    # Test connectivity
    print("🔗 Testing Supabase connection...")
    try:
        # Seed box_colors first (idempotent upsert)
        print("📝 Seeding box_colors registry...")
        try:
            supabase.table("box_colors").upsert(SEED_BOX_COLORS, on_conflict="key").execute()
            print(f"✅ Box colors registry ready ({len(SEED_BOX_COLORS)} default colors)")
        except Exception as bc_err:
            print(f"⚠️  Box colors upsert failed (table may not exist yet): {bc_err}")

        print("📝 Seeding material options...")
        try:
            supabase.table("material_options").upsert(SEED_MATERIAL_OPTIONS, on_conflict="key").execute()
            print(f"✅ Material options ready ({len(SEED_MATERIAL_OPTIONS)} default materials)")
        except Exception as mat_err:
            print(f"⚠️  Material options upsert failed (table may not exist yet): {mat_err}")

        print("📝 Seeding cabinet item rules...")
        try:
            supabase.table("cabinet_item_rules").upsert(SEED_CABINET_ITEM_RULES, on_conflict="prefix").execute()
            print(f"✅ Cabinet item rules ready ({len(SEED_CABINET_ITEM_RULES)} default rules)")
        except Exception as rule_err:
            print(f"⚠️  Cabinet item rules upsert failed (table may not exist yet): {rule_err}")

        print("📝 Seeding board specs...")
        try:
            supabase.table("board_specs").upsert(SEED_BOARD_SPECS, on_conflict="board_type").execute()
            print(f"✅ Board specs ready ({len(SEED_BOARD_SPECS)} default specs)")
        except Exception as spec_err:
            print(f"⚠️  Board specs upsert failed (table may not exist yet): {spec_err}")

        result = supabase.table("inventory").select("*").execute()
        print(f"✅ Connected! inventory table has {len(result.data)} rows")

        if len(result.data) == 0:
            print("📝 Seeding initial inventory data...")
            result = supabase.table("inventory").insert(SEED_INVENTORY).execute()
            print(f"✅ Seeded {len(result.data)} inventory items")
        else:
            print("ℹ️  Inventory already has data, skipping seed")

    except Exception as e:
        err_msg = str(e)
        if "relation" in err_msg and "does not exist" in err_msg:
            print(f"⚠️  Table doesn't exist yet. Please run the SQL schema first:")
            print(f"   Open: {SUPABASE_URL.replace('.co', '.co')}/project/default/sql")
            print(f"   Paste contents of: {sql_path}")
        else:
            print(f"❌ Error: {e}")

    # Create storage bucket for order files
    print("\n📦 Ensuring 'order-files' storage bucket exists...")
    try:
        supabase.storage.create_bucket(
            "order-files",
            options={"public": True, "allowed_mime_types": [
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "application/vnd.ms-excel",
            ]},
        )
        print("✅ Created 'order-files' bucket")
    except Exception as e:
        if "already exists" in str(e).lower() or "Duplicate" in str(e):
            print("ℹ️  'order-files' bucket already exists")
        else:
            print(f"⚠️  Could not create bucket: {e}")
            print("   Please create it manually in Supabase Dashboard → Storage")


if __name__ == "__main__":
    run()
