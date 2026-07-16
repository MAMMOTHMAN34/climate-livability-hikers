# Climate Livability Index for Hikers

Every wilderness region has a window when it is genuinely pleasant to walk in, and a window when it is not. This project measures that directly from decades of climate data, and turns it into a single "livability" score for each region and month, so I can answer a simple question with evidence: when should I actually go?

I built it around 26 mountain and wilderness regions spread across both hemispheres and every latitude from the Arctic (Svalbard, 78 degrees north) to Patagonia (51 degrees south), because the whole point is that the best month to hike depends entirely on where on Earth you are standing.

## Why I built this

I wanted a project that sits where my two subjects meet: the data science of turning messy physical measurements into one honest, defensible index, and the economics habit of being explicit about weights, trade-offs and uncertainty rather than hiding them. Hiking is the excuse, but the real content is index construction done carefully.

It also points somewhere I care about. The polar and high-latitude regions here (Svalbard, the Icelandic Highlands, Jotunheimen) are exactly the kind of environment groups like the British Antarctic Survey work in, so the same method that ranks hiking months is a small step towards the climate-window analysis those environments need.

## Where the data comes from

All the climate data is ERA5 reanalysis, the standard modern record of what the atmosphere actually did, going back to 1950. I pull it through the Open-Meteo historical API, which serves ERA5 as simple per-coordinate data with no account or key required, which keeps the whole pipeline reproducible by anyone who clones the repo.

Two of the seven factors are not downloaded at all. Daylight hours are pure astronomy, computed from each region's latitude and the date. Wildfire risk is a proxy I derive from temperature, precipitation and dryness, because a real fire-danger index needs inputs that are not in the base reanalysis.

## How it works

The pipeline runs as a chain of small stages, one module each, so every step is easy to read and rerun on its own.

| Stage | What I do | Module |
|-------|-----------|--------|
| **0 Scaffold** | Define the 26 regions with coordinates, elevation and hiking type in `configs/regions.csv`, and the central `configs/config.yaml` every stage shares | `src/utils.py` |
| **1 Acquire** | Pull the full daily ERA5 record per region from Open-Meteo (temperature, precipitation, wind, snow, radiation) | `src/acquire.py` |
| **2 Derive** | Add daylight hours and a wildfire proxy, then aggregate to a tidy monthly panel across all regions | `src/derive.py` |
| **3 Index** | Normalise each factor, weight it by hiking type (day hike vs multi-week expedition), and attach uncertainty bands from year-to-year variability | `src/build_index.py` |
| **4 Climate layer** | Compare a 2010 baseline against the recent record to show how the good-weather windows have already shifted | `src/climate_layer.py` |
| **5 Dashboard** | Wrap it all in a Streamlit app and write up the data-driven hiking guide | `src/app.py` |

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.utils   # Stage 0 self-check: prints the 26 loaded regions
```
