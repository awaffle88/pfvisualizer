import math

import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import mplcursors

import data_loader
import stkandttkcalculator as calculator
import score_calculator as scorer

X_MAX = 300  # furthest range (studs) to graph

# (label, getter(res) -> value, lower_is_better, unit, tie tolerance)
# res is the dict returned by scorer.score_weapon(); raw values live in res["raw_stats"].
# ttk_bounds is (best, worst). Order here is the order lines appear in the tooltip.
# unit: "s" seconds (3 dp), "%" fraction shown as percent (1 dp), "1dp" 1 decimal, "2dp" at most 2 decimals.
COMPARE_METRICS = [
    ("worst case ttk", lambda r: r["raw_stats"]["ttk_bounds"][1], True,  "s", 0.0005),
    ("best case ttk",  lambda r: r["raw_stats"]["ttk_bounds"][0], True,  "s", 0.0005),
    ("expected ttk",   lambda r: r["raw_stats"]["ttk"],           True,  "s", 0.0005),
    ("handling",       lambda r: r["raw_stats"]["handling"],      False, "",  1e-9),
    ("recoil",          lambda r: r["raw_stats"]["recoil"],          False, "",    1e-9),
    ("uptime",          lambda r: r["raw_stats"]["uptime"],          False, "%",   0.005),   # fraction -> percent, 1 dp
    ("kills per mag",   lambda r: r["raw_stats"]["kills_per_mag"],   False, "1dp", 0.05),
    ("wall pen",        lambda r: r["raw_stats"]["wall_pen"],        False, "",    1e-9),
    ("muzzle velocity", lambda r: r["raw_stats"]["muzzle_velocity"], False, "",    1e-9),
    ("raw damage",      lambda r: r["raw_stats"]["raw_damage"],      False, "2dp", 0.005),  # at most 2 dp
]


def sample_score_curve(data: dict, gun_id, transitions: dict = calculator.DEFAULT_TRANSITIONS):
    """Score (0–100) and full result dict at every whole stud from 0..X_MAX."""
    xs = list(range(X_MAX + 1))
    ys = []
    results = []
    for x in xs:
        gun = scorer.build_gun(data, gun_id, x)
        weights = scorer.weights_at_distance(x, scorer.WEIGHTS_BY_DISTANCE)
        res = scorer.score_weapon(gun, weights, transitions=transitions)
        ys.append(res["score"])
        results.append((gun, res))
    return xs, ys, results


def _fmt_metric(v, unit: str) -> str:
    if unit == "s":
        return f"{v:.3f}s"
    if unit == "%":
        return f"{v * 100:.1f}%"
    if unit == "1dp":
        return f"{v:.1f}"
    if unit == "2dp":
        return f"{round(v, 2):g}"  # at most 2 decimals, no trailing zeros
    return f"{v:g}"


def _safe_get(getter, res):
    """Return the metric value, or None if missing / not a finite number."""
    try:
        v = getter(res)
    except (KeyError, IndexError, TypeError):
        return None
    if v is None or not math.isfinite(v):
        return None
    return v


def comparison_lines(res_a: dict, res_b: dict) -> list:
    """Lines describing how result A compares to result B (from A's perspective)."""
    lines = []
    for label, getter, lower_better, unit, tol in COMPARE_METRICS:
        va, vb = _safe_get(getter, res_a), _safe_get(getter, res_b)
        if va is None or vb is None:
            lines.append(f"{label}: n/a (can't kill)")
            continue
        if abs(va - vb) <= tol:
            lines.append(f"same {label}")
            continue
        better = (va < vb) if lower_better else (va > vb)
        word = "Better" if better else "Worse"
        lines.append(f"{word} {label} ({_fmt_metric(va, unit)} vs {_fmt_metric(vb, unit)})")
    return lines


def comparison_tooltip(stud, gun_a, res_a, gun_b, res_b) -> str:
    """Head-to-head tooltip shown when hovering the indicator bar."""
    text = f"Range: {stud} studs\n\n"
    text += f"{gun_a['gun_name']} score: {res_a['score']:.1f}\n"
    text += "\n".join(comparison_lines(res_a, res_b))
    text += f"\n\n{gun_b['gun_name']} score: {res_b['score']:.1f}\n"
    text += "\n".join(comparison_lines(res_b, res_a))
    return text


def plot_score(
    data: dict,
    gun_list: list,
    transitions: dict = calculator.DEFAULT_TRANSITIONS,
    tie_margin: float = 0.25,
):
    """
    Plots overall weapon score across 0..X_MAX studs, coloring segments by
    whichever weapon leads at that distance, with interactive mplcursors hover.
    Hovering a score line shows raw stats; hovering the indicator bar shows a
    head-to-head comparison of the first two guns.
    """
    ax = plt.gca()

    lines = []      # (matplotlib line, gun dict)
    curves = {}     # gun_id -> list of scores, index = stud
    details = {}    # gun_id -> list of (gun_at_dist, score_result), index = stud

    for gun in gun_list:
        gid = gun["gun_id"]
        xs, ys, res_list = sample_score_curve(data, gid, transitions=transitions)
        curves[gid] = ys
        details[gid] = res_list
        line, = ax.plot(xs, ys, label=gun["gun_name"], linewidth=5)
        lines.append((line, gun))

    # Color each 1-stud segment by whichever gun has the higher score at that range
    INDICATOR_Y = 97.0  # Pinned near the top of the 0–105 y-axis
    indicator_artists = []

    if len(gun_list) >= 2:
        id1, id2 = gun_list[0]["gun_id"], gun_list[1]["gun_id"]
        c1, c2 = lines[0][0].get_color(), lines[1][0].get_color()

        indicator_segments = {}
        for start in range(X_MAX):
            end = start + 1
            s1, s2 = curves[id1][start], curves[id2][start]
            if abs(s1 - s2) <= tie_margin:
                color = "gray"
            elif s1 > s2:
                color = c1
            else:
                color = c2

            indicator_segments.setdefault(color, []).append(
                [[start, INDICATOR_Y], [end, INDICATOR_Y]]
            )

        for color, segs in indicator_segments.items():
            lc = LineCollection(segs, colors=color, linewidths=6)
            ax.add_collection(lc)
            indicator_artists.append(lc)

    ax.set_xlabel("Range (studs)")
    ax.set_ylabel("Score (0–100)")
    ax.set_title("Weapon Score vs. Range")
    ax.set_xlim(0, X_MAX)
    ax.set_ylim(0, 105)
    ax.legend()

    hoverable = [line for line, _ in lines] + indicator_artists
    cursor = mplcursors.cursor(hoverable, hover=True)
    guide_line = ax.axvline(x=0, linewidth=1, linestyle="--", visible=False)

    @cursor.connect("add")
    def on_add(sel):
        x, _ = sel.target
        guide_line.set_xdata([x, x])
        guide_line.set_visible(True)

        if sel.artist in indicator_artists:
            # Segment [n, n+1] is colored using the scores at stud n
            stud = max(0, min(X_MAX - 1, int(x)))
            g1, r1 = details[gun_list[0]["gun_id"]][stud]
            g2, r2 = details[gun_list[1]["gun_id"]][stud]
            text = comparison_tooltip(stud, g1, r1, g2, r2)
        else:
            stud = max(0, min(X_MAX, round(x)))
            text = f"Range: {stud} studs\n\n"
            for _, gun in lines:
                gid = gun["gun_id"]
                gun_at_dist, res = details[gid][stud]
                text += scorer.format_hover_tooltip(gun_at_dist, res) + "\n\n"

        sel.annotation.set_text(text.strip())
        plt.gcf().canvas.draw_idle()

    def on_mouse_move(event):
        was_visible = guide_line.get_visible()
        hovering = False
        if event.inaxes == ax:
            hovering = any(a.contains(event)[0] for a in hoverable)
            if hovering:
                guide_line.set_xdata([event.xdata, event.xdata])
        guide_line.set_visible(hovering)
        if hovering or was_visible:
            plt.gcf().canvas.draw_idle()

    plt.gcf().canvas.mpl_connect("motion_notify_event", on_mouse_move)
    plt.show()


if __name__ == "__main__":
    data = data_loader.load_all("data")

    # Replace with any two valid assault rifle gun_ids from your dataset
    GUN_IDS = [
        "ak12", "g11k2"
    ]

    gun_list = [data_loader.get_gun_info(data, gid)["gun"] for gid in GUN_IDS]

    plt.figure(figsize=(11, 6))
    plot_score(data, gun_list)