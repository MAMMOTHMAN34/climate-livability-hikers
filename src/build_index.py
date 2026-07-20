"""Turning the monthly panel into the livability index.

Every factor is scored onto a common 0 to 1 scale where 1 always means "good for
hiking", then combined with the hiking-type weights from the config. Two choices I made:

1. Normalisation is GLOBAL, across all regions and months at once. That way, a
   score means the same thing in Svalbard as in Kilimanjaro, which is what makes
   "which region in which month" answerable.

2. The index is computed per region, YEAR and month, and only then averaged over
   the 30 years. Thus, the uncertainty band comes from the year-to-year
   variation. A month whose weather is
   reliable gets a tight band; a fickle one gets a wide band, which is exactly
   the information a hiker planning a trip actually wants.

Outputs:
    data/processed/livability_index.parquet  (region x month x hiking type)
    outputs/best_months.csv                  (the headline answer per region)

Run it:
    python -m src.build_index
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .utils import load_config, resolve_path


def temperature_score(temp: pd.Series, cfg: dict) -> pd.Series:
    """Flat-topped comfort curve: 1.0 inside the ideal band, decaying outside.

    Inside [ideal_low, ideal_high] the score is a flat 1.0, because a hiker
    genuinely cannot tell 13C from 16C. Outside it, the score falls off as a
    Gaussian shoulder, so the penalty grows gently at first and then sharply,
    which matches how discomfort actually scales with temperature.
    """
    c = cfg["index"]["temperature_comfort"]
    lo, hi = c["ideal_low"], c["ideal_high"]
    cold_scale, heat_scale = c["cold_scale"], c["heat_scale"]

    score = pd.Series(1.0, index=temp.index)
    too_cold = temp < lo
    too_hot = temp > hi
    score[too_cold] = np.exp(-(((lo - temp[too_cold]) / cold_scale) ** 2))
    score[too_hot] = np.exp(-(((temp[too_hot] - hi) / heat_scale) ** 2))
    return score


def _raw_factor_series(df: pd.DataFrame) -> dict:
    """The raw (un-normalised) series behind each scaled factor.

    Kept in one place so fitting the bounds and applying them cannot drift apart.
    """
    return {
        "temperature_variance": df["temp_std"],
        "wet_days": df["wet_days"],
        "log_rain": np.log1p(df["precip_total"]),
        "wind": df["wind_mean"],
        "snow": df["snow_days"],
        "wildfire": df["wildfire_proxy"],
    }


def fit_bounds(df: pd.DataFrame, cfg: dict) -> dict:
    """Fit the percentile bounds used to scale every factor.

    These are deliberately saved to disk. Scoring a brand-new location (a user's
    own hike, say) has to reuse the bounds fitted on the reference panel; if it
    recomputed them from that one location's data, every place would score about
    the same and nothing would be comparable to anything.
    """
    lo_pct, hi_pct = cfg["index"]["normalise_percentiles"]
    bounds = {}
    for name, series in _raw_factor_series(df).items():
        lo, hi = np.percentile(series.dropna(), [lo_pct, hi_pct])
        bounds[name] = [float(lo), float(hi)]
    return bounds


def _apply_bounds(series: pd.Series, bounds: list, higher_is_better: bool) -> pd.Series:
    """Scale a factor onto 0 to 1 using already-fitted bounds.

    Clipping to the fitted percentiles means one freak month cannot compress
    everyone else into a narrow band, and an out-of-sample location simply
    saturates at 0 or 1 rather than distorting the scale.
    """
    lo, hi = bounds
    if hi == lo:  # degenerate, everything identical
        return pd.Series(0.5, index=series.index)
    scaled = ((series.clip(lo, hi) - lo) / (hi - lo)).clip(0.0, 1.0)
    return scaled if higher_is_better else 1.0 - scaled


def score_factors(panel: pd.DataFrame, cfg: dict,
                  bounds: dict | None = None) -> pd.DataFrame:
    """Add a 0 to 1 score column for each of the seven factors.

    In every case 1.0 means "good for hiking", so the weighted sum is readable
    without having to remember which way round any individual factor runs.

    Pass `bounds` to score against previously fitted scaling (needed for any
    location outside the reference panel); leave it None to fit on this data.
    """
    df = panel.copy()
    if bounds is None:
        bounds = fit_bounds(df, cfg)
    raw = _raw_factor_series(df)

    # Temperature: peaked comfort curve, not a simple stretch.
    df["temperature_score"] = temperature_score(df["temp_mean"], cfg)

    # Steady weather beats swingy weather, so less within-month variation scores better.
    df["temperature_variance_score"] = _apply_bounds(
        raw["temperature_variance"], bounds["temperature_variance"], False)

    # Rain needs more care than the rest. Scoring raw monthly totals on a linear
    # global scale badly under-penalises moderately wet places, because the scale
    # gets set by the genuine extremes (Fiordland's rainfall is in another
    # league), which left the index ranking the Drakensberg's soaking February
    # above its bone-dry July. Two changes fix it:
    #   - wet days: bounded 0 to 31 and linear, and much closer to what actually
    #     ruins a walk, namely how many days it rains on you rather than the depth.
    #   - log rainfall: rainfall is roughly log-normal, so logging it stops the
    #     extreme tail from compressing everyone else into the top of the scale.
    wet_day_score = _apply_bounds(raw["wet_days"], bounds["wet_days"], False)
    log_rain_score = _apply_bounds(raw["log_rain"], bounds["log_rain"], False)
    df["precipitation_score"] = 0.5 * wet_day_score + 0.5 * log_rain_score

    df["wind_score"] = _apply_bounds(raw["wind"], bounds["wind"], False)
    df["snow_score"] = _apply_bounds(raw["snow"], bounds["snow"], False)
    df["wildfire_score"] = _apply_bounds(raw["wildfire"], bounds["wildfire"], False)

    # Daylight helps until you have plenty of it, then stops mattering. Saturating
    # avoids handing the Arctic summer an unbeatable advantage it has not earned.
    sat = cfg["index"]["daylight_saturation_hours"]
    df["daylight_score"] = (df["daylight_hours"] / sat).clip(0.0, 1.0)

    return df


def combine(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Apply each hiking type's weights to get one livability score per row."""
    frames = []
    for hike_type, weights in cfg["index"]["hiking_types"].items():
        total_weight = sum(weights.values())
        score = sum(df[f"{factor}_score"] * w for factor, w in weights.items())
        out = df[["region_id", "name", "latitude", "year", "month"]].copy()
        out["hiking_type"] = hike_type
        # Divide through so the score sits on 0 to 1 even if the weights in the
        # config do not happen to add to exactly 1.
        out["livability"] = score / total_weight
        frames.append(out)
    return pd.concat(frames, ignore_index=True)


def summarise(scored: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Average each region-month over the 30 years, keeping the spread."""
    lo_pct, hi_pct = cfg["index"]["uncertainty_percentiles"]
    grouped = scored.groupby(["region_id", "name", "latitude", "hiking_type", "month"])
    summary = grouped["livability"].agg(
        livability_mean="mean",
        livability_std="std",
        livability_low=lambda s: np.percentile(s, lo_pct),
        livability_high=lambda s: np.percentile(s, hi_pct),
    ).reset_index()

    # A second, within-region view. The absolute score answers "how good is this
    # region-month compared with everywhere else", which is what makes regions
    # comparable. But it hides seasonality wherever the absolute range is narrow:
    # the Cordillera Blanca spans only 0.10 across the year, so its very real
    # wet/dry season is invisible on the global scale even though it is exactly
    # what a hiker needs to see. Rescaling each region onto its own 0 to 1 range
    # answers the different question "when is this place at its best".
    summary["livability_relative"] = summary.groupby(
        ["region_id", "hiking_type"])["livability_mean"].transform(
        lambda s: (s - s.min()) / (s.max() - s.min()) if s.max() > s.min()
        else pd.Series(1.0, index=s.index))
    return summary


def best_months(summary: pd.DataFrame) -> pd.DataFrame:
    """The headline answer: the best month for each region and hiking type."""
    idx = summary.groupby(["region_id", "hiking_type"])["livability_mean"].idxmax()
    best = summary.loc[idx].copy()
    best = best.sort_values(["hiking_type", "livability_mean"], ascending=[True, False])
    return best


def build() -> pd.DataFrame:
    cfg = load_config()
    interim = resolve_path(cfg, "interim")
    panel = pd.read_parquet(interim / "monthly_panel.parquet")

    # Fit the scaling on the reference panel and keep it, so a location outside
    # the panel can be scored on exactly the same yardstick later.
    bounds = fit_bounds(panel, cfg)
    scored = combine(score_factors(panel, cfg, bounds=bounds), cfg)
    summary = summarise(scored, cfg)

    processed = resolve_path(cfg, "processed")
    with open(processed / "normalisation.json", "w", encoding="utf-8") as f:
        json.dump(bounds, f, indent=2)
    summary.to_parquet(processed / "livability_index.parquet", index=False)

    outputs = resolve_path(cfg, "outputs")
    best = best_months(summary)
    best.to_csv(outputs / "best_months.csv", index=False)

    print(f"Built livability index: {summary.shape[0]} rows "
          f"({summary['region_id'].nunique()} regions x 12 months x "
          f"{summary['hiking_type'].nunique()} hiking types).")
    print(f"Saved index to {processed / 'livability_index.parquet'}")
    print(f"Saved best months to {outputs / 'best_months.csv'}")
    return summary


if __name__ == "__main__":
    build()
