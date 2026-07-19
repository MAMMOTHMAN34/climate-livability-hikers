"""Acquiring the daily ERA5 record for every region.

I pull each region's full daily history in a single call to the Open-Meteo
historical archive (which serves ERA5 under the hood) and save
one Parquet file per region in data/raw/. Those raw files are gitignored: they
are large and fully reproducible from configs/regions.csv, so only the small
derived panels later in the pipeline get committed.

Run it:
    python -m src.acquire                 # all regions, skipping any already saved
    python -m src.acquire --region svalbard   # just one, handy for a quick look
    python -m src.acquire --force         # re-pull everything from scratch
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta

import pandas as pd
import requests
from tqdm import tqdm

from .utils import load_config, load_regions, resolve_path

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def _seconds_to_next_hour() -> int:
    """Seconds from now until just past the top of the next hour.

    Open-Meteo's hourly budget resets on the clock hour, so this is exactly how
    long I need to sit out an 'Hourly ... limit exceeded' before trying again.
    """
    now = datetime.now()
    nxt = (now + timedelta(hours=1)).replace(minute=0, second=30, microsecond=0)
    return int((nxt - now).total_seconds())


def fetch_region(lat: float, lon: float, cfg: dict) -> dict:
    """Call the archive API once for one coordinate and return the parsed JSON.

    I retry on transient failures (network blips, the API's own rate limiting)
    with a widening backoff, because a single dropped call should not sink a run
    across 26 regions. A 4xx that is not rate limiting is a real mistake on my
    side (a bad variable name, say), so I raise it immediately rather than
    hammering the API.
    """
    acq = cfg["acquire"]
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": acq["start_date"],
        "end_date": acq["end_date"],
        "daily": ",".join(acq["daily_variables"]),
        "timezone": acq["timezone"],
        # Without this the archive blends models and puts a 2017 step in the
        # record. See the note in configs/config.yaml.
        "models": acq["model"],
    }

    cooldown = acq.get("rate_limit_cooldown_seconds", 60)
    last_error: Exception | None = None
    for attempt in range(acq["max_retries"]):
        try:
            resp = requests.get(ARCHIVE_URL, params=params, timeout=120)
            # 429 means a weighted budget is spent. Which one matters: the API
            # tells me in the body, and each resets on a different clock.
            if resp.status_code == 429:
                reason = ""
                try:
                    reason = resp.json().get("reason", "")
                except ValueError:
                    reason = resp.text
                low = reason.lower()
                if "dai" in low or "tomorrow" in low:
                    # The daily budget is gone. Waiting will not help today, and
                    # the run is resume-safe (saved regions are skipped), so I
                    # stop cleanly and let the user pick it up tomorrow.
                    raise SystemExit(
                        "Open-Meteo daily budget is exhausted. Regions saved so "
                        "far are kept; rerun `python -m src.acquire` tomorrow to "
                        "finish the rest.")
                if "hour" in low:
                    wait = _seconds_to_next_hour()
                else:  # minutely, or an unlabelled limit
                    wait = int(resp.headers.get("Retry-After", cooldown))
                last_error = requests.HTTPError(f"429: {reason}")
                time.sleep(max(wait, 1))
                continue
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            # Ordinary network blips recover fast: 1, 2, 4, 8 second waits.
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Failed to fetch ({lat}, {lon}) after "
                       f"{acq['max_retries']} attempts: {last_error}")


def to_frame(payload: dict, region: pd.Series) -> pd.DataFrame:
    """Turn one API response into a tidy daily DataFrame tagged with its region.

    The API hands back the daily block as a dict of equal-length parallel arrays
    (one per variable, plus 'time'), which is exactly a DataFrame waiting to be
    built. I attach the region identity and the API's own elevation so every row
    can stand on its own once all regions are concatenated downstream.
    """
    daily = payload["daily"]
    df = pd.DataFrame(daily)
    df["date"] = pd.to_datetime(df.pop("time"))

    # I no longer ask the API for daily mean temperature (it costs budget), so I
    # reconstruct it as the midpoint of the daily max and min. That is the
    # standard station-style daily mean and is plenty for a monthly climatology.
    df["temperature_2m_mean"] = (
        df["temperature_2m_max"] + df["temperature_2m_min"]) / 2.0

    # Region identity, carried on every row for painless concatenation later.
    df.insert(0, "region_id", region["region_id"])
    df.insert(1, "name", region["name"])
    df["latitude"] = region["latitude"]
    df["longitude"] = region["longitude"]
    df["config_elevation_m"] = region["elevation_m"]
    # The API resolves its own grid-cell elevation; keeping it lets me sanity
    # check my hand-picked figures and understand any temperature offset.
    df["api_elevation_m"] = payload.get("elevation")
    return df


def acquire_all(force: bool = False, only_region: str | None = None) -> None:
    cfg = load_config()
    regions = load_regions(cfg)
    if only_region is not None:
        regions = regions[regions["region_id"] == only_region]
        if regions.empty:
            raise SystemExit(f"No region with id '{only_region}' in the table.")

    raw_dir = resolve_path(cfg, "raw")
    pause = cfg["acquire"]["request_pause_seconds"]

    saved, skipped = 0, 0
    for _, region in tqdm(list(regions.iterrows()), desc="Regions", unit="region"):
        out_path = raw_dir / f"{region['region_id']}.parquet"
        if out_path.exists() and not force:
            skipped += 1
            continue

        payload = fetch_region(region["latitude"], region["longitude"], cfg)
        df = to_frame(payload, region)
        df.to_parquet(out_path, index=False)
        saved += 1

        # A short breather between regions keeps me well inside the free tier.
        time.sleep(pause)

    print(f"Done. Saved {saved} region file(s), skipped {skipped} already present.")
    print(f"Raw files live in {raw_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1: pull ERA5 daily data per region.")
    parser.add_argument("--force", action="store_true",
                        help="re-pull and overwrite regions already saved")
    parser.add_argument("--region", default=None,
                        help="acquire a single region by its region_id")
    args = parser.parse_args()
    acquire_all(force=args.force, only_region=args.region)


if __name__ == "__main__":
    main()
