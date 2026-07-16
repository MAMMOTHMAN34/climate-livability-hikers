"""For finding the repo, reading the config,
and loading the region table.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml


def repo_root() -> Path:
    """Return the project root, i.e. the folder that holds configs/ and src/.

    This file sits in src/, so the root is its parent's parent. Resolving it
    this way means the scripts run the same whether I call them from the root
    or from inside src/.
    """
    return Path(__file__).resolve().parent.parent


def load_config(path: str | Path | None = None) -> dict:
    """Load the central YAML config as a plain dict."""
    if path is None:
        path = repo_root() / "configs" / "config.yaml"
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_regions(config: dict | None = None) -> pd.DataFrame:
    """Load the region table, with a couple of derived convenience columns."""
    if config is None:
        config = load_config()
    regions_path = repo_root() / config["paths"]["regions"]
    df = pd.read_csv(regions_path)
    # A tidy boolean is easier to reason about than the "N"/"S" string when I
    # later want to explain why southern-hemisphere seasons are flipped.
    df["is_southern"] = df["hemisphere"].str.upper().eq("S")
    return df


def resolve_path(config: dict, key: str) -> Path:
    """Turn a paths.<key> entry from the config into an absolute Path, creating
    the directory if it does not exist yet."""
    p = repo_root() / config["paths"][key]
    p.mkdir(parents=True, exist_ok=True)
    return p


if __name__ == "__main__":
    # A tiny self-check: prove the config and region table load and line up.
    cfg = load_config()
    regions = load_regions(cfg)
    print(f"Loaded {len(regions)} regions across "
          f"{regions['hemisphere'].value_counts().to_dict()} hemispheres.")
    print(f"Latitude span: {regions['latitude'].min():.1f} to "
          f"{regions['latitude'].max():.1f} degrees.")
    print(regions[["region_id", "name", "country", "latitude",
                   "longitude", "elevation_m"]].to_string(index=False))
