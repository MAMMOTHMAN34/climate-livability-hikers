# Climate Livability Index for Hikers

Every wilderness region generally has a window when it is genuinely pleasant to walk in, and a window when it is not. This project measures that directly from decades of climate data, and turns it into a single "livability" score for each region and month, so I can answer a simple question with evidence: when should I actually go?

I built it around 26 mountain and wilderness regions spread across both hemispheres and every latitude from the Arctic (Svalbard, 78 degrees north) to Patagonia (51 degrees south), because the best month to hike differs across regions.

## Why I built this

I hike, and planning a trip always comes down to the same two questions: which trail, and when to go. The advice online is usually subjective, and it almost never tells you what the alternative months look like.

I wanted to answer both questions from something I could check. Point at a region and see its whole year at once, with a band showing how much the weather actually varies between years, or pick a month and see where I should be hiking.

## Try it

The dashboard answers "when should I go to X", "where should I go in March",
shows every region and month at once, and will score **any coordinate on Earth**
on the same fitted scale, so you can check a hike that is not in the 26.

```bash
streamlit run src/app.py
python -m src.custom_hike "Zermatt"     # or: python -m src.custom_hike "56.7969,-5.0036"
```

## Where the data comes from

All the climate data is ERA5 reanalysis, covering 1995 to 2024, the standard 30-year window the WMO uses for climate normals. I pull it through the Open-Meteo historical API, which serves ERA5 as simple per-coordinate data.

Two of the seven factors are not downloaded at all. Daylight hours are pure astronomy, computed from each region's latitude and the date. Wildfire risk is a proxy I derive from temperature, precipitation and dryness, because a real fire-danger index needs inputs that are not in the base reanalysis.

## How it works

| Stage | What I do | Module |
|-------|-----------|--------|
| **0 Scaffold** | Define the 26 regions with coordinates, elevation and hiking type in `configs/regions.csv`, and the central `configs/config.yaml` every stage shares | `src/utils.py` |
| **1 Acquire** | Pull the daily ERA5 record per region from Open-Meteo (temperature, precipitation, wind, snow) | `src/acquire.py` |
| **2 Derive** | Add daylight hours and a wildfire proxy, then aggregate to a tidy monthly panel across all regions | `src/derive.py` |
| **3 Index** | Normalise each factor, weight it by hiking type (day hike vs multi-week expedition), and attach uncertainty bands from year-to-year variability | `src/build_index.py` |
| **4 Validate** | Check the best months against hiking seasons nobody disputes, scored against a chance baseline | `src/validate.py` |
| **5 Climate layer** | Compare 1995-2009 with 2010-2024, and report the underlying temperature, snow and rainfall changes alongside the index | `src/climate_layer.py` |
| **6 Dashboard** | Region explorer, trip planner, heatmap, and a lookup for any coordinate on Earth | `src/app.py`, `src/custom_hike.py` |

## Results

Everything below is produced end-to-end by the scripts in `src/`, on 9,360 region-month observations covering 26 regions across 30 years. The full write-up, with the method and the caveats, is in [docs/writeup.md](docs/writeup.md).

First, the sanity check: The index picks the right month in **24 of 25 regions** whose season is not in dispute, against a chance baseline of **29%** given how wide those windows are (p < 0.00001). The expected months and my reason for each are in `configs/validation_seasons.csv`.

### 1. Latitude decides the best month

![Livability by region and month](figures/heatmap.png)

Ordering the regions north to south turns the whole dataset into one clean diagonal. The northern regions peak in July and August, and the six southern ones peak in February, six months out of phase. Nothing in the model was told about hemispheres.

### 2. Two kinds of hiker get two different answers

![Dolomites monthly livability](figures/region_curve.png)

A day hiker picks their day, so comfort dominates. An expedition is committed for weeks and cannot dodge bad weather, so reliability, snow and wind dominate. Weighting the two accordingly changes the recommended month in **12 of 26 regions**. The shaded band is the 10th to 90th percentile across thirty years, so a wide band means the month is a gamble, which is a different warning from a low score.

### 3. The tropics need a second scale

![Kilimanjaro on two scales](figures/tropics_relative.png)

Kilimanjaro spans only 0.44 to 0.54 across the whole year, so on the global scale it looks seasonless. Rescaled onto its own range, this appears: a July peak, a second peak in February, and troughs in April and November. Those are its two dry seasons either side of the long and short rains, and the dashboard carries both views.

### 4. The climate warmed, and the index barely noticed

![Warming against livability change](figures/warming_vs_livability.png)

**18 of 26 regions warmed significantly** between 1995-2009 and 2010-2024, averaging **+0.65C**, with Svalbard at **+2.02C**, which is Arctic amplification behaving as it should. However, none of the 52 livability tests is significant. Warming moves a cold region towards the comfort band and a warm one away from it, so the effects partly cancel and six other factors dilute what remains.

### 5. My most striking finding turned out to be a data problem

![The Khumbu discontinuity](figures/khumbu_discontinuity.png)

The first version of this analysis had the Khumbu's walking season collapsing from 10 months to 6. Khumbu rainfall sat between 1,245mm and 1,940mm every year to 2016, then tripled in 2017 and stayed there, and **10 of 26 regions shifted by more than 40%** at the same moment, gaining on steep slopes and losing in sheltered valleys. That is what happens when a weather model is given a finer grid and starts to see mountains properly. I had never pinned a reanalysis model, so the archive was blending sources. Pinning `models=era5` removes the step completely.

## Layout

```
configs/   regions.csv, validation_seasons.csv, config.yaml (every judgement call lives here)
src/       acquire / derive / build_index / validate / climate_layer / custom_hike / app
data/      raw (gitignored, reproducible), interim, processed
outputs/   best months, validation report, climate shift and drivers
```

## Stack

Python ; pandas ; NumPy ; SciPy ; Plotly ; Streamlit
