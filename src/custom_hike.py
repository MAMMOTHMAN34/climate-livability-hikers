"""Score any location on Earth.

Given a place name or a coordinate, this runs exactly the same pipeline the 26
regions go through (fetch daily ERA5, derive daylight and the wildfire proxy,
aggregate to months, score, weight) and returns the same monthly livability
table, so a user's own hike is directly comparable with the built-in regions.

The one thing that must not be re-derived is the scaling. Factor normalisation
is fitted on the reference panel and saved to data/processed/normalisation.json;
scoring a single new location against bounds fitted on its own data would make
every location look average and comparisons meaningless. So the fitted bounds
are loaded and applied, and a genuinely extreme location simply saturates at 0
or 1.

Two caveats worth knowing:
  - Each lookup is one heavy API call (roughly 30 to 60 seconds, and a real
    slice of the free daily budget).
  - The score describes the coordinate given, which for a mountain is usually
    the trailhead rather than the route.

Run it:
    python -m src.custom_hike "Ben Nevis"
"""

from __future__ import annotations

import argparse
import json

import pandas as pd
import requests

from .acquire import fetch_region, to_frame
from .build_index import combine, score_factors, summarise
from .derive import aggregate_monthly, derive_region
from .utils import load_config, resolve_path

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
MONTHS = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
          7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}


def geocode(query: str, count: int = 5) -> list[dict]:
    """Look up candidate places by name, using Open-Meteo's free geocoder.

    It returns several candidates rather than guessing, because place names are
    ambiguous and silently picking the wrong Springfield would be worse than
    asking.
    """
    resp = requests.get(GEOCODE_URL, params={
        "name": query, "count": count, "language": "en", "format": "json",
    }, timeout=30)
    resp.raise_for_status()
    return resp.json().get("results", []) or []


def load_bounds(cfg: dict) -> dict:
    """Load the factor scaling fitted on the reference panel."""
    path = resolve_path(cfg, "processed") / "normalisation.json"
    if not path.exists():
        raise SystemExit("No normalisation.json found. Run `python -m src.build_index` first.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def analyse(latitude: float, longitude: float, label: str = "My hike",
            elevation: float | None = None) -> pd.DataFrame:
    """Run the whole pipeline for one arbitrary coordinate."""
    cfg = load_config()
    payload = fetch_region(latitude, longitude, cfg)

    # aggregate_monthly and derive_region expect the same shape acquire produces,
    # so I build a one-row region descriptor rather than duplicating their logic.
    region = pd.Series({
        "region_id": "custom", "name": label,
        "latitude": latitude, "longitude": longitude,
        "elevation_m": elevation if elevation is not None else 0,
    })
    daily = to_frame(payload, region)
    monthly = aggregate_monthly(derive_region(daily))

    scored = combine(score_factors(monthly, cfg, bounds=load_bounds(cfg)), cfg)
    return summarise(scored, cfg)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score any location's hiking livability.")
    parser.add_argument("query", help="place name, or 'lat,lon'")
    parser.add_argument("--hiking-type", default="day_hike",
                        choices=["day_hike", "multi_week_expedition"])
    parser.add_argument("--pick", type=int, default=0,
                        help="which geocoding match to use (default the first)")
    args = parser.parse_args()

    if "," in args.query and all(
            part.strip().replace(".", "").replace("-", "").isdigit()
            for part in args.query.split(",", 1)):
        lat, lon = (float(x) for x in args.query.split(",", 1))
        label = f"{lat:.3f}, {lon:.3f}"
        elevation = None
    else:
        hits = geocode(args.query, count=5)
        if not hits:
            raise SystemExit(f"No place found matching '{args.query}'.")
        if args.pick >= len(hits):
            raise SystemExit(f"--pick {args.pick} but only {len(hits)} matches.")

        # Place names are badly ambiguous: "Ben Nevis" resolves to Australia
        # before Scotland. Showing the alternatives beats guessing silently.
        if len(hits) > 1:
            print(f"{len(hits)} places match '{args.query}':")
            for i, h in enumerate(hits):
                marker = "->" if i == args.pick else "  "
                place = ", ".join(x for x in [h.get("name"), h.get("admin1"),
                                              h.get("country")] if x)
                print(f" {marker} [{i}] {place} "
                      f"({h['latitude']:.3f}, {h['longitude']:.3f}, "
                      f"{h.get('elevation')}m)")
            print("     Use --pick N to choose a different one.\n")

        top = hits[args.pick]
        lat, lon = top["latitude"], top["longitude"]
        elevation = top.get("elevation")
        label = ", ".join(x for x in [top.get("name"), top.get("country")] if x)

    print("Fetching 30 years of daily ERA5, this takes a minute...")
    summary = analyse(lat, lon, label=label, elevation=elevation)
    sub = summary[summary["hiking_type"] == args.hiking_type].sort_values("month")

    print(f"\nMonthly hiking livability for {label} ({args.hiking_type}):")
    for _, r in sub.iterrows():
        bar = "#" * int(round(r["livability_mean"] * 40))
        print(f"  {MONTHS[int(r['month'])]}  {r['livability_mean']:.3f}  {bar}")
    best = sub.loc[sub["livability_mean"].idxmax()]
    print(f"\nBest month: {MONTHS[int(best['month'])]} "
          f"({best['livability_mean']:.3f}, "
          f"10th-90th pct {best['livability_low']:.2f}-{best['livability_high']:.2f})")


if __name__ == "__main__":
    main()
