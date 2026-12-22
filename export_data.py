"""Precompute every gun's score curve (studs 0..X_MAX) into docs/data.json.

Run from the project root:  python export_data.py
The static site (docs/index.html) loads that JSON, so re-run this whenever
your CSVs, weights or scoring code change, then commit and push.
"""
import json
import math
from pathlib import Path

import data_loader
import stkandttkcalculator as calculator
import score_calculator as scorer

X_MAX = 300
GUN_IDS = None  # None = every gun in gun_names; or e.g. ["ak12", "g11k2"]
OUT = Path(__file__).parent / "docs" / "data.json"
CATEGORY_COLUMN = "category"  # column name in gun_names.csv that holds the weapon category


def num(v, nd=4):
    """Round to nd places; None for missing / non-numeric / non-finite values."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, nd) if math.isfinite(v) else None


def stk_inputs(data: dict, gid):
    """Return (damage_ranges DataFrame, multis dict) for a gun.

    ADJUST ME: the keys below are guesses. Point this at wherever your loader
    keeps a gun's damage-range table and its hit multipliers.
    """
    info = data_loader.get_gun_info(data, gid)
    return info["damage_ranges"], info["multis"]


def clean_category(gun) -> "str | None":
    """Category text from the gun row, or None if missing / blank / NaN."""
    v = gun.get(CATEGORY_COLUMN)
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    v = str(v).strip()
    return v if v and v.lower() not in ("nan", "none") else None


def stk_at(fn, ranges, multis, distance):
    """fn is lowest_stk or highest_stk; None if STK is undefined at this range."""
    try:
        return fn(ranges, multis, distance=distance)
    except ValueError:
        return None


def export_gun(data: dict, gun: dict) -> dict:
    gid = gun["gun_id"]
    ranges, multis = stk_inputs(data, gid)
    score, stats, cats = [], {}, {}
    for x in range(X_MAX + 1):
        g = scorer.build_gun(data, gid, x)
        w = scorer.weights_at_distance(x, scorer.WEIGHTS_BY_DISTANCE)
        res = scorer.score_weapon(g, w, transitions=calculator.DEFAULT_TRANSITIONS)
        score.append(num(res["score"]))

        raw = dict(res["raw_stats"])
        best, worst = raw.pop("ttk_bounds", (None, None))
        raw["best_ttk"], raw["worst_ttk"] = best, worst
        raw["stk_lowest"] = stk_at(calculator.lowest_stk, ranges, multis, x)
        raw["stk_highest"] = stk_at(calculator.highest_stk, ranges, multis, x)
        for k, v in raw.items():
            stats.setdefault(k, []).append(num(v))
        for k, v in res["categories"].items():
            cats.setdefault(k, []).append(num(v))

    drop_empty = lambda d: {k: v for k, v in d.items() if any(i is not None for i in v)}
    return {
        "id": gid,
        "name": gun.get("gun_name", gid),
        "category": clean_category(gun),
        "score": score,
        "stats": drop_empty(stats),
        "cats": drop_empty(cats),
    }


def main():
    data = data_loader.load_all("data")
    ids = GUN_IDS or data["gun_names"]["gun_id"].tolist()

    guns = []
    for gid in ids:
        try:
            gun = data_loader.get_gun_info(data, gid)["gun"]
            guns.append(export_gun(data, gun))
            print(f"ok    {gid}")
        except Exception as e:  # e.g. guns the scorer can't handle yet
            print(f"SKIP  {gid}: {type(e).__name__}: {e}")

    missing = [g["id"] for g in guns if not g["category"]]
    if missing:
        print(f"\nWARNING: {len(missing)} gun(s) have no '{CATEGORY_COLUMN}' value "
              f"(shown as Uncategorized): {', '.join(map(str, missing))}")

    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"x_max": X_MAX, "guns": guns}, f, separators=(",", ":"), allow_nan=False)
    print(f"\nWrote {len(guns)} guns to {OUT} ({OUT.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()