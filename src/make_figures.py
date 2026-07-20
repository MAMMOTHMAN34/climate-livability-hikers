"""Generate the static figures used in the README and the write-up.

Everything here reads the committed outputs.

Run it:
    python -m src.make_figures
"""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .utils import load_config, repo_root, resolve_path

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
INK = "#22303c"
ACCENT = "#1f77b4"
WARM = "#d62728"


def _style():
    plt.rcParams.update({
        "figure.dpi": 150,
        "savefig.dpi": 150,
        "savefig.bbox": "tight",
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.labelcolor": INK,
        "axes.edgecolor": "#c9d3da",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "text.color": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "grid.color": "#e6ecf0",
    })


def fig_heatmap(index: pd.DataFrame, out_dir):
    """Every region and month at once, ordered north to south."""
    d = index[index["hiking_type"] == "day_hike"]
    order = d.sort_values("latitude", ascending=False)["name"].unique()
    grid = d.pivot_table(index="name", columns="month",
                         values="livability_mean").reindex(order)

    fig, ax = plt.subplots(figsize=(8.4, 7.6))
    im = ax.imshow(grid.values, aspect="auto", cmap="RdYlGn",
                   vmin=float(np.nanmin(grid.values)),
                   vmax=float(np.nanmax(grid.values)))
    ax.set_xticks(range(12), MONTHS)
    ax.set_yticks(range(len(order)), order)
    ax.set_title("Hiking livability by region and month (day hike)")
    # A line where the hemisphere flips, which is the point of the ordering.
    south_start = next((i for i, n in enumerate(order)
                        if d[d["name"] == n]["latitude"].iloc[0] < 0), None)
    if south_start is not None:
        ax.axhline(south_start - 0.5, color=INK, lw=1.4, ls="--")
        ax.text(-0.4, south_start - 0.35, "southern hemisphere below",
                ha="left", va="top", fontsize=8, style="italic",
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none",
                          alpha=0.85))
    fig.colorbar(im, ax=ax, shrink=0.6, label="Livability (0 to 1)")
    fig.savefig(out_dir / "heatmap.png")
    plt.close(fig)


def fig_region_curve(index: pd.DataFrame, out_dir, region="Dolomites (Cortina)"):
    """One region's year, with the band that shows how reliable each month is."""
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    day = index[(index["name"] == region)
                & (index["hiking_type"] == "day_hike")].sort_values("month")
    exp = index[(index["name"] == region)
                & (index["hiking_type"] == "multi_week_expedition")].sort_values("month")

    ax.fill_between(range(12), day["livability_low"], day["livability_high"],
                    color=ACCENT, alpha=0.18,
                    label="10th to 90th percentile across 1995-2024")
    ax.plot(range(12), day["livability_mean"], "-o", color=ACCENT, lw=2.2,
            ms=4, label="Day hike")
    ax.plot(range(12), exp["livability_mean"], "--s", color=WARM, lw=1.8,
            ms=3.5, label="Multi-week expedition")

    best_day = int(day.loc[day["livability_mean"].idxmax(), "month"])
    best_exp = int(exp.loc[exp["livability_mean"].idxmax(), "month"])
    ax.axvline(best_day - 1, color=ACCENT, lw=0.9, alpha=0.5)
    ax.axvline(best_exp - 1, color=WARM, lw=0.9, alpha=0.5)

    ax.set_xticks(range(12), MONTHS)
    ax.set_ylabel("Livability (0 to 1)")
    ax.set_title(f"{region}: day hike peaks in {MONTHS[best_day - 1]}, "
                 f"expedition in {MONTHS[best_exp - 1]}")
    ax.grid(axis="y")
    ax.legend(frameon=False, fontsize=8, loc="lower center")
    fig.savefig(out_dir / "region_curve.png")
    plt.close(fig)


def fig_tropics(index: pd.DataFrame, out_dir, region="Kilimanjaro"):
    """The same region on the global scale and on its own scale."""
    d = index[(index["name"] == region)
              & (index["hiking_type"] == "day_hike")].sort_values("month")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.2, 3.9),
                                 constrained_layout=True)

    a1.plot(range(12), d["livability_mean"], "-o", color=ACCENT, lw=2, ms=4)
    a1.set_ylim(0, 1)
    a1.set_title("On the global scale: looks flat", fontsize=10)
    a1.set_ylabel("Livability (0 to 1)")

    a2.plot(range(12), d["livability_relative"], "-o", color=WARM, lw=2, ms=4)
    a2.set_ylim(0, 1)
    a2.set_title("On its own scale: two dry seasons appear", fontsize=10)
    a2.set_ylabel("Relative to this region's range")

    for ax in (a1, a2):
        ax.set_xticks(range(12), MONTHS, fontsize=8)
        ax.grid(axis="y")
    fig.suptitle(f"{region}: why the tropics need a second scale",
                 fontweight="bold", fontsize=12)
    fig.savefig(out_dir / "tropics_relative.png")
    plt.close(fig)


def fig_warming(shift: pd.DataFrame, drivers: pd.DataFrame, out_dir):
    """Warming is real and significant; livability barely moves."""
    d = shift[shift["hiking_type"] == "day_hike"][["region_id", "name",
                                                   "annual_change", "significant"]]
    m = d.merge(drivers[["region_id", "temp_mean_change", "temp_mean_significant"]],
                on="region_id")

    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    sig = m[m["temp_mean_significant"]]
    non = m[~m["temp_mean_significant"]]
    ax.scatter(non["temp_mean_change"], non["annual_change"], s=38,
               facecolor="white", edgecolor="#9aa8b2", zorder=3,
               label="Warming not significant")
    ax.scatter(sig["temp_mean_change"], sig["annual_change"], s=44,
               color=WARM, zorder=4, label="Warming significant")
    ax.axhline(0, color=INK, lw=0.9)
    ax.axvline(0, color=INK, lw=0.9, alpha=0.4)

    # Label only the extremes, and flip the label inwards on the right-hand
    # side so nothing runs off the canvas.
    notable = pd.concat([m.nlargest(3, "temp_mean_change"),
                         m.nlargest(2, "annual_change"),
                         m.nsmallest(1, "annual_change")]).drop_duplicates("region_id")
    x_hi = m["temp_mean_change"].max()
    for _, r in notable.iterrows():
        right = r["temp_mean_change"] > 0.65 * x_hi
        ax.annotate(r["name"].split(" (")[0],
                    (r["temp_mean_change"], r["annual_change"]),
                    textcoords="offset points",
                    xytext=(-8, 6) if right else (8, 4),
                    ha="right" if right else "left", fontsize=8)
    ax.set_xlim(-0.08, x_hi * 1.15)

    ax.set_xlabel("Change in mean temperature, 2010-2024 vs 1995-2009 (C)")
    ax.set_ylabel("Change in annual livability")
    n_warm = int(drivers["temp_mean_significant"].sum())
    ax.set_title(f"{n_warm} of {len(drivers)} regions warmed significantly, "
                 f"yet livability hardly moves\n"
                 f"(none of the 52 livability tests is significant)")
    ax.grid(alpha=0.5)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.savefig(out_dir / "warming_vs_livability.png")
    plt.close(fig)


def fig_discontinuity(out_dir):
    """The 2017 step that looked like climate change and was a model change."""
    path = repo_root() / "outputs" / "khumbu_discontinuity.csv"
    if not path.exists():
        print("  (skipping discontinuity figure, outputs/khumbu_discontinuity.csv missing)")
        return
    d = pd.read_csv(path)

    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    ax.plot(d["year"], d["blended_default_mm"], "-o", color=WARM, lw=2, ms=4,
            label="Archive default (blended models)")
    ax.plot(d["year"], d["era5_pinned_mm"], "-o", color=ACCENT, lw=2, ms=4,
            label="ERA5 pinned")
    ax.axvline(2016.5, color=INK, ls="--", lw=1.2)
    ax.annotate("model switch", (2016.5, d["blended_default_mm"].max()),
                textcoords="offset points", xytext=(8, -8), fontsize=8,
                style="italic")
    ax.set_xlabel("Year")
    ax.set_ylabel("Annual precipitation (mm)")
    ax.set_title("Khumbu: a data artefact that looked like climate change\n"
                 "rainfall appears to triple in 2017, until the model is pinned")
    ax.grid(alpha=0.5)
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(out_dir / "khumbu_discontinuity.png")
    plt.close(fig)


def main():
    _style()
    cfg = load_config()
    processed = resolve_path(cfg, "processed")
    index = pd.read_parquet(processed / "livability_index.parquet")
    shift = pd.read_parquet(processed / "climate_shift.parquet")
    drivers = pd.read_parquet(processed / "driver_shifts.parquet")
    out_dir = resolve_path(cfg, "figures")

    fig_heatmap(index, out_dir)
    fig_region_curve(index, out_dir)
    fig_tropics(index, out_dir)
    fig_warming(shift, drivers, out_dir)
    fig_discontinuity(out_dir)
    print(f"Saved figures to {out_dir}")
    for p in sorted(out_dir.glob("*.png")):
        print(f"  {p.name}")


if __name__ == "__main__":
    main()
