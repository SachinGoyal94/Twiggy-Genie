"""Approved v1 catalogue identities. Descriptions are never part of the projection."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "dataset_twiggy_genie_v1"


def index(table, fields):
    rows = json.loads((ROOT / f"{table}.json").read_text(encoding="utf8"))
    return {row["id"]: {k: row[k] for k in fields} for row in rows}


RESTAURANTS = index("restaurants", ("id", "city", "name", "cuisine"))
DISHES = index("dishes", ("id", "restaurant_id", "name", "veg_type", "allergens", "jain_friendly", "spice_level"))
DISH_NAMES = sorted({d["name"].partition(" (")[0].casefold() for d in DISHES.values()}, key=lambda s: (-len(s), s))
CUISINES = {r["cuisine"].casefold() for r in RESTAURANTS.values()}


def approved(row, registry):
    expected = registry.get(row.id)
    return expected is not None and all(row.data.get(k) == v for k, v in expected.items())
