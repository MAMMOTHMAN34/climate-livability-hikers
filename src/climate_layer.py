"""Seeing what has already shifted.

I split the 30-year record into two non-overlapping halves, 1995 to 2009 and
2010 to 2024, and measure how each region's hiking conditions differ between
them. There is deliberately no 2040 figure here. I hold ERA5 observations rather
than a climate model, and extrapolating a 30-year trend to 2040 would present a
straight line as a projection.

Three things are measured per region and hiking type:

  - Annual livability: the mean score across the year, tested between the two
    halves with a Welch t-test on the 15 annual values in each.
  - Peak month: has the best month of the year changed?
  - Season length: how many months clear the walking-season threshold.

As I run one test per region and hiking type, I apply a Benjamini-Hochberg
correction. With 50-odd tests, a handful would clear p < 0.05 by luck alone, and
reporting those as discoveries would be sloppy.

Outputs:
    data/processed/climate_shift.parquet
    outputs/climate_shift_summary.csv

Run it:
    python -m src.climate_layer
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .build_index import combine, score_factors
from .utils import load_config, resolve_path

MONTHS = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
          7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}


def benjamini_hochberg(pvals: np.ndarray, alpha: float) -> np.ndarray:
    """Which p-values survive a Benjamini-Hochberg false-discovery correction.

    Running one test per region means a few "significant" results would turn up
    by chance alone. BH controls the share of false positives among the results
    I actually report, which is the honest way to talk about a batch of tests.
    """
    n = len(pvals)
    order = np.argsort(pvals)
    ranked = pvals[order]
    # Largest k where p_(k) <= (k/n) * alpha; everything up to it is significant.
    thresholds = (np.arange(1, n + 1) / n) * alpha
    passing = ranked <= thresholds
    keep = np.zeros(n, dtype=bool)
    if passing.any():
        cutoff = np.max(np.where(passing)[0])
        keep[order[: cutoff + 1]] = True
    return keep


def per_year_scores() -> pd.DataFrame:
    """Rebuild the index at per-region-year-month resolution.

    Stage 3 saves only the 30-year average, but the whole question here is how
    the years differ, so I reuse its scoring functions rather than duplicating
    the logic.
    """
    cfg = load_config()
    panel = pd.read_parquet(resolve_path(cfg, "interim") / "monthly_panel.parquet")
    return combine(score_factors(panel, cfg), cfg)


def summarise_period(scored: pd.DataFrame, years: list[int], cfg: dict,
                     label: str) -> pd.DataFrame:
    """Annual livability, peak month and season length within one period."""
    lo, hi = years
    sub = scored[(scored["year"] >= lo) & (scored["year"] <= hi)]
    threshold = cfg["climate_layer"]["season_threshold"]

    # Monthly climatology within the period, used for peak month and season length.
    monthly = sub.groupby(["region_id", "name", "hiking_type", "month"],
                          as_index=False)["livability"].mean()
    peak = monthly.loc[monthly.groupby(["region_id", "hiking_type"])["livability"].idxmax()]
    peak = peak[["region_id", "hiking_type", "month", "livability"]].rename(
        columns={"month": f"peak_month_{label}", "livability": f"peak_score_{label}"})
    season = monthly[monthly["livability"] >= threshold].groupby(
        ["region_id", "hiking_type"], as_index=False).size().rename(
        columns={"size": f"season_months_{label}"})

    # Annual means, one value per year, which is what the t-test consumes.
    annual = sub.groupby(["region_id", "hiking_type", "year"],
                         as_index=False)["livability"].mean()
    return monthly, peak, season, annual


def build() -> pd.DataFrame:
    cfg = load_config()
    scored = per_year_scores()
    early_years = cfg["climate_layer"]["early_period"]
    late_years = cfg["climate_layer"]["late_period"]
    alpha = cfg["climate_layer"]["significance_level"]

    _, peak_e, season_e, annual_e = summarise_period(scored, early_years, cfg, "early")
    _, peak_l, season_l, annual_l = summarise_period(scored, late_years, cfg, "late")

    rows = []
    keys = annual_e[["region_id", "hiking_type"]].drop_duplicates()
    for _, k in keys.iterrows():
        rid, htype = k["region_id"], k["hiking_type"]
        a = annual_e[(annual_e.region_id == rid) & (annual_e.hiking_type == htype)]["livability"]
        b = annual_l[(annual_l.region_id == rid) & (annual_l.hiking_type == htype)]["livability"]
        t_stat, p_val = stats.ttest_ind(b, a, equal_var=False)
        rows.append({
            "region_id": rid, "hiking_type": htype,
            "annual_early": a.mean(), "annual_late": b.mean(),
            "annual_change": b.mean() - a.mean(),
            "t_stat": t_stat, "p_value": p_val,
        })
    shift = pd.DataFrame(rows)

    # Correct across every test at once, not within each hiking type separately.
    shift["significant"] = benjamini_hochberg(shift["p_value"].to_numpy(), alpha)

    for extra in (peak_e, peak_l, season_e, season_l):
        shift = shift.merge(extra, on=["region_id", "hiking_type"], how="left")
    # A region that never clears the threshold has no season, not a missing value.
    for col in ("season_months_early", "season_months_late"):
        shift[col] = shift[col].fillna(0).astype(int)

    shift["season_change"] = shift["season_months_late"] - shift["season_months_early"]
    shift["peak_shift_months"] = shift["peak_month_late"] - shift["peak_month_early"]
    # Wrap December-to-January moves so a one-month shift never reads as eleven.
    shift["peak_shift_months"] = ((shift["peak_shift_months"] + 5) % 12) - 5

    names = scored[["region_id", "name"]].drop_duplicates()
    shift = shift.merge(names, on="region_id", how="left")

    processed = resolve_path(cfg, "processed")
    shift.to_parquet(processed / "climate_shift.parquet", index=False)
    outputs = resolve_path(cfg, "outputs")
    shift.to_csv(outputs / "climate_shift_summary.csv", index=False)

    day = shift[shift.hiking_type == "day_hike"].sort_values("annual_change", ascending=False)
    n_sig = int(shift["significant"].sum())
    print(f"Compared {early_years[0]}-{early_years[1]} against "
          f"{late_years[0]}-{late_years[1]} across {shift.region_id.nunique()} regions.")
    print(f"Significant change after BH correction: {n_sig} of {len(shift)} tests.\n")
    print("Largest increases in annual livability (day hike):")
    for _, r in day.head(5).iterrows():
        star = "*" if r["significant"] else " "
        print(f" {star} {r['name'][:30]:32s} {r['annual_change']:+.4f}  "
              f"season {r['season_months_early']} -> {r['season_months_late']} months")
    print("\nLargest decreases (day hike):")
    for _, r in day.tail(5).iterrows():
        star = "*" if r["significant"] else " "
        print(f" {star} {r['name'][:30]:32s} {r['annual_change']:+.4f}  "
              f"season {r['season_months_early']} -> {r['season_months_late']} months")
    print(f"\nSaved to {processed / 'climate_shift.parquet'}")
    return shift


if __name__ == "__main__":
    build()
