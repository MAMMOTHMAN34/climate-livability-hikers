"""Validation: does the index agree with hiking seasons nobody disputes?

I want to test the index against something external: the months each
region is actually known to be walked in, listed with a stated reason in
configs/validation_seasons.csv so the test can be audited rather than taken on
trust.

Run it:
    python -m src.validate
"""

from __future__ import annotations

import pandas as pd
from scipy.stats import binomtest

from .utils import load_config, repo_root, resolve_path

MONTHS = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
          7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}


def load_expected() -> pd.DataFrame:
    """Read the expected hiking windows, one row per region."""
    path = repo_root() / "configs" / "validation_seasons.csv"
    df = pd.read_csv(path)
    df["expected"] = df["expected_months"].apply(
        lambda s: [int(m) for m in str(s).split("|")])
    df["is_contested"] = df["contested"].str.lower().eq("yes")
    return df


def evaluate(hiking_type: str = "day_hike") -> pd.DataFrame:
    """Compare the index's best month per region against the expected window."""
    cfg = load_config()
    index = pd.read_parquet(resolve_path(cfg, "processed") / "livability_index.parquet")
    index = index[index["hiking_type"] == hiking_type]

    best = index.loc[index.groupby("region_id")["livability_mean"].idxmax()]
    best = best[["region_id", "name", "month", "livability_mean"]]
    best = best.rename(columns={"month": "predicted_month"})

    report = load_expected().merge(best, on="region_id", how="inner")
    report["hit"] = report.apply(
        lambda r: r["predicted_month"] in r["expected"], axis=1)
    # How wide the window is, i.e. how easy this particular test was to pass.
    report["window_width"] = report["expected"].apply(len)
    report["chance"] = report["window_width"] / 12.0
    return report


def report(hiking_type: str = "day_hike") -> pd.DataFrame:
    res = evaluate(hiking_type)
    settled = res[~res["is_contested"]]
    contested = res[res["is_contested"]]

    hits = int(settled["hit"].sum())
    total = len(settled)
    expected_by_chance = settled["chance"].sum()

    print(f"Validation of the livability index ({hiking_type})")
    print("=" * 62)
    for _, r in settled.sort_values("hit").iterrows():
        mark = "PASS" if r["hit"] else "MISS"
        exp = "/".join(MONTHS[m] for m in r["expected"])
        print(f"  [{mark}] {r['name'][:30]:32s} "
              f"predicted {MONTHS[r['predicted_month']]}, expected {exp}")

    print("-" * 62)
    print(f"  Settled regions: {hits}/{total} correct "
          f"({hits / total:.0%})")
    print(f"  Expected by chance given these window widths: "
          f"{expected_by_chance:.1f}/{total} ({expected_by_chance / total:.0%})")

    # Is beating chance by this margin something luck would plausibly produce?
    p_chance = expected_by_chance / total
    test = binomtest(hits, total, p_chance, alternative="greater")
    print(f"  Binomial test against chance: p = {test.pvalue:.5f}")

    if len(contested):
        print("\n  Contested regions (reported, not scored):")
        for _, r in contested.iterrows():
            exp = "/".join(MONTHS[m] for m in r["expected"])
            agree = "agrees" if r["hit"] else "disagrees"
            print(f"    {r['name'][:30]:32s} predicted "
                  f"{MONTHS[r['predicted_month']]}, {agree} with {exp}")

    cfg = load_config()
    out = resolve_path(cfg, "outputs") / f"validation_report_{hiking_type}.csv"
    res.drop(columns=["expected"]).to_csv(out, index=False)
    print(f"\nSaved report to {out}")
    return res


if __name__ == "__main__":
    report("day_hike")
