# When Should I Actually Go? A Data-Driven Hiking Guide

Every wilderness region has an ideal visiting period, and most hiking advice about that period is
rarely checked. As such, this project uses 30 years of climate reanalysis to find out 
when is each region at its best, how confident can we be, and if that period changed?

The output is a single **livability score** for every region and month, built
from seven weather factors, weighted by what kind of walking you intend to do,
and carrying an uncertainty band drawn from three decades of year-to-year
variation. It covers **26 mountain and wilderness regions** from Svalbard at 78
degrees north to Torres del Paine at 51 degrees south.

## Data & coverage

| Source | Window | Granularity |
|--------|--------|-------------|
| [ERA5 reanalysis](https://www.ecmwf.int/en/forecasts/dataset/ecmwf-reanalysis-v5) via the [Open-Meteo archive](https://open-meteo.com/en/docs/historical-weather-api) | 1995-2024 | daily, per coordinate |

ERA5 is the standard modern record of what the atmosphere actually did. I reach
it through Open-Meteo, which serves it per coordinate with no account or key.
The window is **1995 to 2024**, the 30-year period the WMO uses for climate normals, which is both
the methodological convention and, as it happens, what fits inside the free
API's daily budget.

Five daily variables come down from the API (maximum and minimum temperature,
precipitation, snowfall and maximum wind speed). Two of the seven factors are
not downloaded at all. **Daylight hours** are computed from each
region's latitude and the date, which handles Svalbard's polar day and polar
night cleanly. **Wildfire risk** is a proxy I derive from heat, a 30-day trailing dryness term and wind.
It stays a proxy, since a calibrated fire-danger index needs humidity, which I traded away
to keep each API call inside budget.

## How it works

| Stage | What happens | Output |
|-------|--------------|--------|
| **Acquire** | Pull the daily ERA5 record per region, with the model pinned | one file per region |
| **Derive** | Add daylight and the wildfire proxy, aggregate to months | monthly panel |
| **Index** | Score seven factors 0 to 1, weight by hiking type, add bands | livability index |
| **Validate** | Test best months against seasons nobody disputes | validation report |
| **Climate layer** | Compare 1995-2009 with 2010-2024 | shift and drivers |
| **App** | Region explorer, trip planner, heatmap, custom lookup | Streamlit dashboard |

Six of the seven factors run one way (more rain, wind, snow underfoot or fire
risk is worse; more daylight is better, up to a saturation point of 14 hours,
beyond which extra light buys a walker nothing). **Temperature is the
exception** and gets a flat-topped comfort curve instead: a score of 1.0 across
a comfortable band of 10 to 18C in daily mean terms, falling away as a Gaussian
shoulder on each side. Treating temperature as "more is better" would have
ranked Kilimanjaro's hottest month as its finest.

Normalisation is deliberately **global**, across all regions and months at once,
so a score means the same thing in Svalbard as in the Andes.

## Results

Everything below is produced end-to-end by the scripts in `src/`, on 9,360
region-month observations covering 26 regions across 30 years.

### 1. Latitude is the main driver for the best month

![Livability by region and month, ordered north to south](../figures/heatmap.png)

Ordering the regions north to south turns the heatmap into a single clean
diagonal. The northern regions peak in July and August; the six southern ones
(Patagonia, Fiordland, Cradle Mountain, the Drakensberg, the Cordillera Blanca)
peak in February, exactly six months out of phase.

The strongest single region-months anywhere in the set are **Corsica's GR20 in
June (0.854)**, the **Khumbu in October (0.846)** and the **Sierra Nevada in
August (0.836)**. Svalbard in July reaches **0.824**, which surprised me until I
looked at why: a mean of 6.7C, almost no rain, and 24 hours of daylight, so on
the factors this index measures, an Arctic July is excellent walking
weather.

### 2. The index recovers hiking seasons it was never told about

The obvious failure mode for a composite index is that the output always looks
plausible, so I tested it against something external: the months each region is
actually known to be walked in, listed with a stated reason in
`configs/validation_seasons.csv`.

It gets **24 of 25 regions right (96%)**, against a chance baseline of **29%**
given how wide those windows are, at **p < 0.00001**. It picks **October for the Khumbu**, the
classic post-monsoon Everest window, having inferred the Nepalese monsoon purely
from precipitation. It picks the dry seasons for **Kilimanjaro** and the
**Cordillera Blanca**, both of which are cooler than those regions' warmest
months.

The one miss is worth explaining. For the **Japanese Alps** the index picks May,
while the real season runs July to October. Its reading of the weather is sound.
June and July are Japan's rainy season, and it marks July down for 372mm of
rain. The trouble is where I put the coordinate. It sits on the Kamikochi valley
floor at 1,500m, which is clear of snow by May. The paths people actually walk
are up at 3,000m, and those stay buried until July. The index is describing the
bottom of the mountain. It is also a close call. The top six months fall within
0.019 of each other, well inside the uncertainty band, so May and high summer are near enough tied.

The lesson is that one coordinate cannot speak for a whole mountain. Wherever
the trailhead sits far below the route, the score follows the trailhead.

I also flag the **Drakensberg** as contested and score it separately. The index
prefers warm, wet February; a good deal of guidance prefers the dry autumn
shoulder. Since the model does not represent thunderstorm or lightning risk,
which is the real argument against Drakensberg summer, I record the disagreement
and leave the weights alone.

### 3. Two kinds of hikers, two different answers

![The Dolomites through the year, for both kinds of walking](../figures/region_curve.png)

A day hiker chooses their day, so what matters is whether a typical day is
pleasant; they simply stay home when it looks grim. An expedition is committed
for weeks and cannot dodge anything, so reliability, snow underfoot and exposure
to wind dominate, and the comfort of any single day matters much less. Weighting
the two profiles accordingly changes the recommended month in **12 of 26
regions**.

The Dolomites show this clearly: **September for a day hike, August for
an expedition**. September days are milder and drier, but August is the more
dependable month to be out in continuously.

The uncertainty bands carry real information here too. The widest band in the
whole dataset is the **Dolomites in November (0.53 to 0.76)**, meaning November
there is a gamble, swinging between fine late autumn and early winter depending
on the year. A wide band is a different warning from a low score, and the
dashboard shows both.

### 4. In the tropics, the scale itself has to change

![Kilimanjaro on the global scale and on its own](../figures/tropics_relative.png)

The global scale that makes regions comparable also flattens the tropics.
Kilimanjaro spans only 0.44 to 0.54 across the entire year, so on the absolute
scale it looks seasonless. The range is simply a narrow one.

Rescaling each region onto its own 0 to 1 range recovers the structure, and what
appears is **bimodal**:

```
month:      Jan   Feb   Mar   Apr   May   Jun   Jul   Aug   Sep   Oct   Nov   Dec
relative:  0.45  0.60  0.22  0.00  0.19  0.79  1.00  0.77  0.60  0.35  0.09  0.11
```

A July peak, a secondary February peak, and troughs in April and November. Those
are Kilimanjaro's two dry seasons either side of the long and short rains,
completely invisible a moment earlier. The two views answer different questions,
so the dashboard carries both.

### 5. The climate warmed measurably but the index barely noticed

![Warming against change in livability](../figures/warming_vs_livability.png)

Splitting the record into two non-overlapping halves, 1995-2009 against
2010-2024, **18 of 26 regions show statistically significant warming** after a
Benjamini-Hochberg correction, averaging **+0.65C**. Svalbard leads at **+2.02C**,
which is Arctic amplification behaving exactly as the literature says it should
and a good sign the underlying data is sound.

However, **none of the 52 livability tests is significant**. The composite absorbs
the warming almost entirely.

This is the most interesting result in the project, and it falls out of how the
index is built. Warming moves a cold region *towards* the comfort band and a
warm region *away* from it, so the Alps and Svalbard improve slightly while
warmer regions decline slightly, and the effects partially cancel. Add six other
factors diluting temperature's weight and a real climate signal nets out to
nothing. Reporting the null result on its own would have been a half-truth, so
the climate module now reports the driver decomposition alongside it.

There is deliberately no 2040 projection. I hold observations, and extrapolating
a thirty-year trend to 2040 would dress a straight line up as a forecast. Proper
projections need CMIP6 ensembles under emissions scenarios.

### 6. My most striking finding turned out to be a data problem

![Khumbu annual rainfall, blended default against ERA5 pinned](../figures/khumbu_discontinuity.png)

The first version of the climate layer produced this result: the Khumbu's
walking season collapsing from **10 months to 6**. None of it was real.

Chasing it down, Khumbu's annual rainfall sat between 1,245mm and 1,940mm every
year from 1995 to 2016, then jumped to between 3,827mm and 4,967mm from 2017
onwards and stayed there. Snowfall did the same, 127cm in 2016 and 1,149cm in
2017. Across the whole set, **10 of 26 regions shifted by more than 40%** at the same moment:
steep windward terrain gained (Khumbu 2.95x, Snowdonia 1.91x) while sheltered valleys lost (Zermatt 0.68x).
More rain on slopes and less in valleys is what happens when a weather model is given a
**finer grid** and starts to see the mountains properly.

The cause was that I had never pinned a reanalysis model, so the archive was
serving a blend that switches to a higher-resolution source around 2017. Pinning
`models=era5` removes the discontinuity completely: Khumbu's 2017 figure drops
from 4,328mm to 1,421mm, in line with the years either side. After re-pulling all
26 regions, **no region shows a step**, every ratio sitting between 0.98 and 1.15.

## What I would not claim

The wildfire term is a heat-dryness-wind proxy, and without humidity it should
be read as a relative ordering. Each region is one coordinate, so the score
describes a point, usually a trailhead, while the route may climb well above it,
which is precisely how the Japanese Alps slipped through. 30 years is enough
for a stable climatology but modest for trend detection, so the absence of a
significant shift in livability is partly a statement about statistical power.