"""Stage 5: the interactive dashboard.

The app is built around the two questions a hiker actually asks, because they
need different views of the same numbers:

  - "When should I go to the Dolomites?"  -> Region explorer
  - "Where should I go in March?"         -> Trip planner

The absolute/relative toggle matters more than it sounds. Absolute scores compare
regions with each other; relative scores rescale each region onto its own range,
which is the only way the tropics show any seasonality at all.

Run it:
    streamlit run src/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st

# `streamlit run src/app.py` executes this as a script rather than a package
# module, so relative imports would fail. Putting the repo root on the path lets
# the same file work both ways.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.build_index import score_factors  # noqa: E402
from src.utils import load_config, resolve_path  # noqa: E402

MONTHS = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
          7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}
FACTORS = ["temperature", "precipitation", "daylight", "wind",
           "snow", "wildfire", "temperature_variance"]


@st.cache_data
def load_data():
    cfg = load_config()
    processed = resolve_path(cfg, "processed")
    index = pd.read_parquet(processed / "livability_index.parquet")
    shift = pd.read_parquet(processed / "climate_shift.parquet")
    drivers = pd.read_parquet(processed / "driver_shifts.parquet")
    panel = pd.read_parquet(resolve_path(cfg, "interim") / "monthly_panel.parquet")
    # Factor scores are cheap to recompute and let the app explain WHY a month
    # scores as it does, rather than just asserting a number.
    factors = score_factors(panel, cfg)
    factor_cols = [f"{f}_score" for f in FACTORS]
    factors = factors.groupby(["region_id", "month"], as_index=False)[factor_cols].mean()
    return cfg, index, shift, drivers, factors


def region_explorer(index, shift, drivers, factors, hiking_type, use_relative):
    st.subheader("When should I go?")
    names = sorted(index["name"].unique())
    default = names.index("Dolomites (Cortina)") if "Dolomites (Cortina)" in names else 0
    name = st.selectbox("Region", names, index=default)

    sub = index[(index["name"] == name) & (index["hiking_type"] == hiking_type)]
    sub = sub.sort_values("month")
    value_col = "livability_relative" if use_relative else "livability_mean"

    best = sub.loc[sub[value_col].idxmax()]
    c1, c2, c3 = st.columns(3)
    c1.metric("Best month", MONTHS[int(best["month"])])
    c2.metric("Score", f"{best[value_col]:.2f}")
    rid = sub["region_id"].iloc[0]
    d = drivers[drivers["region_id"] == rid]
    if len(d):
        warmed = d["temp_mean_change"].iloc[0]
        sig = "significant" if bool(d["temp_mean_significant"].iloc[0]) else "not significant"
        c3.metric("Warming since 1995-2009", f"{warmed:+.2f}C", help=f"Statistically {sig}")

    fig = go.Figure()
    if not use_relative:
        # The uncertainty band comes from 30 years of real year-to-year variation,
        # so a wide band genuinely means "this month is a gamble here".
        fig.add_trace(go.Scatter(
            x=[MONTHS[m] for m in sub["month"]] + [MONTHS[m] for m in sub["month"][::-1]],
            y=list(sub["livability_high"]) + list(sub["livability_low"][::-1]),
            fill="toself", fillcolor="rgba(31,119,180,0.18)",
            line=dict(color="rgba(255,255,255,0)"), hoverinfo="skip",
            name="10th-90th percentile"))
    fig.add_trace(go.Scatter(
        x=[MONTHS[m] for m in sub["month"]], y=sub[value_col],
        mode="lines+markers", line=dict(width=3), name="Livability"))
    fig.update_layout(
        yaxis_title="Relative livability" if use_relative else "Livability (0 to 1)",
        xaxis_title="", height=380, margin=dict(t=10, b=10))
    st.plotly_chart(fig, use_container_width=True)
    if not use_relative:
        st.caption("Shaded band is the 10th to 90th percentile across 1995-2024. "
                   "A wide band means the month is unreliable, not just average.")

    st.markdown("**Why that month scores as it does**")
    month = st.select_slider("Month", options=list(range(1, 13)),
                             value=int(best["month"]), format_func=lambda m: MONTHS[m])
    f = factors[(factors["region_id"] == rid) & (factors["month"] == month)]
    if len(f):
        breakdown = pd.DataFrame({
            "factor": [x.replace("_", " ") for x in FACTORS],
            "score": [float(f[f"{x}_score"].iloc[0]) for x in FACTORS],
        }).sort_values("score")
        bar = px.bar(breakdown, x="score", y="factor", orientation="h",
                     range_x=[0, 1], height=300)
        bar.update_layout(margin=dict(t=10, b=10), xaxis_title="1.0 = good for hiking")
        st.plotly_chart(bar, use_container_width=True)


def trip_planner(index, hiking_type, use_relative):
    st.subheader("Where should I go?")
    month = st.select_slider("Month", options=list(range(1, 13)), value=7,
                             format_func=lambda m: MONTHS[m])
    value_col = "livability_relative" if use_relative else "livability_mean"

    sub = index[(index["month"] == month) & (index["hiking_type"] == hiking_type)]
    sub = sub.sort_values(value_col, ascending=False)
    if use_relative:
        st.caption("Relative mode ranks regions by how close this month is to "
                   "that region's own best, not by absolute conditions.")

    fig = px.bar(sub.head(15), x=value_col, y="name", orientation="h", height=460)
    fig.update_layout(yaxis=dict(autorange="reversed"), margin=dict(t=10, b=10),
                      xaxis_title="Livability", yaxis_title="")
    st.plotly_chart(fig, use_container_width=True)

    show = sub[["name", "livability_mean", "livability_low",
                "livability_high", "livability_relative"]].copy()
    show.columns = ["Region", "Score", "10th pct", "90th pct", "Relative"]
    st.dataframe(show.round(3), use_container_width=True, hide_index=True)


def global_view(index, hiking_type, use_relative):
    st.subheader("Every region, every month")
    value_col = "livability_relative" if use_relative else "livability_mean"
    sub = index[index["hiking_type"] == hiking_type]
    # Order by latitude so the hemisphere flip is visible as a pattern, which is
    # the single clearest thing in the whole dataset.
    order = sub.sort_values("latitude", ascending=False)["name"].unique()
    grid = sub.pivot_table(index="name", columns="month", values=value_col)
    grid = grid.reindex(order)
    grid.columns = [MONTHS[m] for m in grid.columns]
    fig = px.imshow(grid, aspect="auto", color_continuous_scale="RdYlGn",
                    labels=dict(color="Livability"), height=640)
    fig.update_layout(margin=dict(t=10, b=10), xaxis_title="", yaxis_title="")
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Regions ordered north to south. The southern-hemisphere regions "
               "at the bottom are six months out of phase with those at the top.")


def main():
    st.set_page_config(page_title="Climate Livability Index for Hikers",
                       layout="wide")
    st.title("Climate Livability Index for Hikers")
    st.caption("Thirty years of ERA5 reanalysis (1995-2024) turned into a "
               "monthly hiking livability score for 26 wilderness regions.")

    cfg, index, shift, drivers, factors = load_data()

    with st.sidebar:
        st.header("Settings")
        hiking_type = st.radio(
            "Hiking type", ["day_hike", "multi_week_expedition"],
            format_func=lambda s: "Day hike" if s == "day_hike" else "Multi-week expedition",
            help="A day hiker picks their day, so comfort dominates. An "
                 "expedition is committed for weeks, so reliability, snow and "
                 "wind dominate.")
        use_relative = st.toggle(
            "Relative to each region's own range", value=False,
            help="Absolute scores compare regions with one another. Relative "
                 "scores rescale each region onto its own range, which is the "
                 "only way seasonality shows up in the tropics.")
        st.divider()
        n_warm = int(drivers["temp_mean_significant"].sum())
        st.metric("Regions significantly warmed", f"{n_warm}/{len(drivers)}")
        st.caption(f"Mean {drivers['temp_mean_change'].mean():+.2f}C, comparing "
                   "2010-2024 with 1995-2009.")

    tab1, tab2, tab3 = st.tabs(["When should I go?", "Where should I go?",
                                "Every region"])
    with tab1:
        region_explorer(index, shift, drivers, factors, hiking_type, use_relative)
    with tab2:
        trip_planner(index, hiking_type, use_relative)
    with tab3:
        global_view(index, hiking_type, use_relative)


main()
