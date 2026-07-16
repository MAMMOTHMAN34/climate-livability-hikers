"""Deriving the factors and build the monthly panel.

The raw files from acquire.py hold daily temperature, precipitation, snowfall and
wind per region. This stage adds the two factors that are not in the raw data,
daylight hours and a wildfire proxy, and then aggregates everything to one tidy
row per region, year and month. Keeping the year dimension (rather than
collapsing straight to a 12-month climatology) is deliberate: Stage 3 needs the
year-to-year spread for its uncertainty bands, and Stage 4 needs it for trends.

Output: data/interim/monthly_panel.parquet

Run it:
    python -m src.derive
"""

from __future__ import annotations

import glob

import numpy as np
import pandas as pd

from .utils import load_config, resolve_path


def daylight_hours(latitude: float, day_of_year: np.ndarray) -> np.ndarray:
    """Length of daylight in hours from latitude and day-of-year.

    This is the standard sunrise-to-sunset day length from solar geometry. I use
    it rather than a sunrise/sunset library for one reason: the poles. At high
    latitudes the sun can stay up or down for weeks, and clamping the hour-angle
    cosine to [-1, 1] gives a clean 24 hours (polar day) or 0 hours (polar night)
    exactly where it should, with no special cases and no exceptions to catch.
    """
    lat = np.radians(latitude)
    # Solar declination through the year, a well-worn approximation good to a
    # fraction of a degree, which is far finer than a monthly index needs.
    decl = np.radians(-23.44) * np.cos(2 * np.pi / 365.0 * (day_of_year + 10))
    cos_hour_angle = -np.tan(lat) * np.tan(decl)
    cos_hour_angle = np.clip(cos_hour_angle, -1.0, 1.0)
    half_day = np.arccos(cos_hour_angle)  # radians from noon to sunset
    return 2.0 * half_day * 24.0 / (2.0 * np.pi)


def wildfire_proxy(df: pd.DataFrame) -> pd.Series:
    """A transparent heat-dryness-wind proxy for wildfire risk, per day.

    This is a proxy, not a calibrated fire-danger index. A proper index (say the
    Canadian FWI or the Hot-Dry-Windy index) needs humidity, which I traded away
    to keep each API call inside the free budget. What I can build honestly from
    what I have is a monotone combination of the three drivers I do hold:

      - heat:    only days warm enough to matter contribute (max temp above 10C).
      - dryness: falls as recent rain accumulates, via a 30-day trailing total.
      - wind:    a mild multiplier, since wind spreads fire.

    The absolute scale is arbitrary; only the ordering matters, because Stage 3
    normalises every factor onto a common 0 to 1 range anyway.
    """
    precip_30d = df["precipitation_sum"].rolling(30, min_periods=1).sum()
    heat = (df["temperature_2m_max"] - 10.0).clip(lower=0.0)
    dryness = 1.0 / (1.0 + precip_30d)             # high when the last month was dry
    wind_factor = 1.0 + df["windspeed_10m_max"] / 50.0
    return heat * dryness * wind_factor


def derive_region(df: pd.DataFrame) -> pd.DataFrame:
    """Add per-day derived columns to one region's daily frame, in date order."""
    df = df.sort_values("date").reset_index(drop=True)
    doy = df["date"].dt.dayofyear.to_numpy()
    df["daylight_hours"] = daylight_hours(df["latitude"].iloc[0], doy)
    df["diurnal_range"] = df["temperature_2m_max"] - df["temperature_2m_min"]
    df["wildfire_proxy"] = wildfire_proxy(df)
    return df


def aggregate_monthly(df: pd.DataFrame) -> pd.DataFrame:
    """Collapse one region's daily frame to a row per (year, month)."""
    df = df.copy()
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    df["is_wet_day"] = df["precipitation_sum"] > 1.0     # 1mm is the usual "wet day" cut
    df["is_snow_day"] = df["snowfall_sum"] > 0.0

    keys = ["region_id", "name", "latitude", "longitude",
            "config_elevation_m", "api_elevation_m", "year", "month"]
    grouped = df.groupby(keys, as_index=False).agg(
        n_days=("date", "size"),
        temp_mean=("temperature_2m_mean", "mean"),
        temp_max_mean=("temperature_2m_max", "mean"),
        temp_min_mean=("temperature_2m_min", "mean"),
        temp_std=("temperature_2m_mean", "std"),      # within-month day-to-day swing
        diurnal_range=("diurnal_range", "mean"),
        precip_total=("precipitation_sum", "sum"),
        wet_days=("is_wet_day", "sum"),
        snowfall_total=("snowfall_sum", "sum"),
        snow_days=("is_snow_day", "sum"),
        wind_mean=("windspeed_10m_max", "mean"),
        wind_max=("windspeed_10m_max", "max"),
        daylight_hours=("daylight_hours", "mean"),
        wildfire_proxy=("wildfire_proxy", "mean"),
    )
    return grouped


def build_panel() -> pd.DataFrame:
    cfg = load_config()
    raw_dir = resolve_path(cfg, "raw")
    files = sorted(glob.glob(str(raw_dir / "*.parquet")))
    if not files:
        raise SystemExit("No raw files found. Run `python -m src.acquire` first.")

    panels = []
    for f in files:
        daily = pd.read_parquet(f)
        panels.append(aggregate_monthly(derive_region(daily)))

    panel = pd.concat(panels, ignore_index=True)
    panel = panel.sort_values(["region_id", "year", "month"]).reset_index(drop=True)

    interim_dir = resolve_path(cfg, "interim")
    out_path = interim_dir / "monthly_panel.parquet"
    panel.to_parquet(out_path, index=False)
    print(f"Built monthly panel: {panel.shape[0]} rows across "
          f"{panel['region_id'].nunique()} regions, {len(files)} raw file(s).")
    print(f"Saved to {out_path}")
    return panel


if __name__ == "__main__":
    build_panel()
