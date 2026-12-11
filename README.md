# Brazil Domestic Airfare Analysis

**What actually drives the price of a flight in Brazil?** An end-to-end analysis of 83.4 million fare records published by ANAC, Brazil's civil aviation regulator, covering every domestic ticket sold at published adult fares from 2002 to August 2026.

**[→ Open the interactive dashboard](https://YOUR-USERNAME.github.io/brazil-airfare-analysis/)**

![Overview page](docs/images/01-overview.png)

---

## The headline finding

Brazilian airfares look like they rose 148% since 2011 (R$270 → R$670). Almost none of that is a real price increase.

| Adjustment | 2011 → 2025 |
|---|---|
| Nominal average fare | **+137%** |
| After inflation (IPCA) | **+8%** |
| Same routes, like-for-like | **+0.8%** |

Once you adjust for inflation and compare *the same routes year to year*, real prices are flat. The remaining gap is **route mix**: Brazilians now fly further.

- Average trip distance rose from 1,033 km to 1,303 km (+26%)
- Seats on routes under 500 km fell from 28% to 16%; routes over 1,500 km rose from 22% to 36%
- Shift-share decomposition, 2011→2025: **+R$50 total = +R$74 mix, −R$9 price, −R$15 interaction**

Long trunk routes actually got *cheaper* in real terms: Rio–São Paulo fell from R$750 to R$479.

## Other findings

**The 2022 spike was a fuel shock, not market power.** Same-route real fares jumped to 147 (2019 = 100) in March 2022. The increase was uniform across airlines (119–126), across every distance band (116–126), and was *larger* on competitive routes with 3+ carriers (123) than on monopoly routes (112) — the opposite of what price-gouging would produce. Real jet fuel rose 91% over the same window.

**Airlines price on the world oil shock, not their own fuel bill.** In both 2022 and 2026 the fare jump came in March, *before* Brazil's domestic jet fuel price (ANP QAV) moved. Fares lead QAV by one month (r = 0.67) and the contemporaneous fit is weaker.

**An open question worth stating.** Fuel rose just as much in 2026 as in 2022, but fares did not stay elevated. Pass-through differed, and seat-share data cannot explain it — that needs capacity data.

**Buying months are cheap when busy.** Tickets bought in April–May are cheapest (index 92); October and December are dearest (109–111). The correlation between monthly volume and fare is **−0.40**: heavy-buying months are *cheaper*, not more expensive. This survives a same-route control (−0.41), so it is not a mix effect.

**The market consolidated hard.** Airlines fell from 16 (2011) to 5–6. HHI rose from 2,369 to 3,536; LATAM's share went from 27% to 44%. Azul has been the most expensive carrier since 2013.

## Dashboard

Seven pages, built in Power BI and mirrored as a self-contained HTML/ECharts page so it can be viewed without a licence.

| | |
|---|---|
| ![Why fares rose](docs/images/02-why-fares-rose.png) | ![When people buy](docs/images/03-when-people-buy.png) |
| ![Airlines](docs/images/04-airlines-competition.png) | ![Route explorer](docs/images/05-route-explorer.png) |
| ![Fuel shocks](docs/images/06-fuel-shocks.png) | ![Methodology](docs/images/07-methodology.png) |

## Method

**Seat-weighted everything.** Each row is a *fare level* for a route/airline/month with the number of seats sold at that fare — not one ticket. Every average is `sum(fare × seats) / sum(seats)`.

**Inflation adjustment.** Nominal BRL deflated by monthly IPCA (BCB SGS series 433) to August 2026 BRL.

**Like-for-like price index.** Chained Törnqvist index over directional origin–destination pairs, all airlines pooled, 99.5%+ of seats matched year to year. This separates genuine price movement from route mix.

**Distance.** Great-circle distance from OurAirports coordinates; 258 ICAO codes resolved, including 14 recoded or replaced airports mapped by hand and verified by city.

**Fuel.** ANP QAV (Brazil's actual producer price, ICMS excluded) plus a FRED US Gulf Coast × BCB BRL/USD proxy, both deflated.

## Known limitations

These shape what the data can and cannot answer, and are stated on the dashboard's methodology page.

- **`month` is the sale month, not the travel month.** Monthly patterns describe *purchase* timing. Booking lead time and travel seasonality cannot be separated.
- **Seats are legs sold at published adult fares**, roughly 50–60% of domestic paid passengers. Group, frequent-flyer/award and restricted fares are excluded; a round trip counts as two legs. Used as a weight and for relative mix — never as total demand, and never labelled "passengers".
- **Coverage break at 2010-07.** Earlier months hold only ~3–6k rows against 170k–900k after. Analysis starts at 2011.
- **No stop/connection data**, so a direct-flight premium cannot be measured. Distances are straight-line O–D, not distance flown.
- An unexplained decline in total seats from 2016 (49M in 2011 → 38M in 2019) may reflect changing coverage rather than demand.

## Repository

```
anac_loader.py      # parse 296 CSVs → combined parquet (83.4M rows)
ipca.py             # monthly IPCA series (BCB SGS 433)
airports.py         # OurAirports metadata, distances, states/regions
fuel.py             # ANP QAV + FRED/BCB jet fuel proxy
eda_prep.py         # route × airline × month aggregate
powerbi_export.py   # star schema + analytic tables → parquet
powerbi_build.py    # generates the Power BI report as PBIP (TMDL + PBIR)
html_export.py      # self-contained HTML dashboard
docs/index.html     # the published dashboard
```

The 296 raw CSVs (2.5 GB) are **not** committed. Download them from [ANAC's open data portal](https://www.gov.br/anac/pt-br/assuntos/dados-e-estatisticas/microdados-de-tarifas-aereas-comercializadas) into `anac YYYY/` folders.

### Parsing notes

The source files are not uniform, and the loader normalises all of it: three different header variants that change *within* a year, a `;` delimiter with decimal commas (some files use points), an optional leading index column, and mixed Latin-1/UTF-8-BOM encodings. Columns are renamed by position, never by name.

### Reproduce

```bash
pip install pandas pyarrow requests xlrd
python anac_loader.py      # ~5 min → anac_fares.parquet
python eda_prep.py
python powerbi_export.py   # star schema → powerbi/*.parquet
python powerbi_build.py    # → PBIP, open in Power BI Desktop, refresh, save as .pbix
python html_export.py      # → self-contained HTML dashboard
```

## Validation

- All fact keys join to their dimension tables; keys verified unique
- 22 DAX measures checked against the Python figures via the local analysis engine — all match
- Power BI report validated with Microsoft's `powerbi-report-author validate` (0 errors, 0 warnings)
- Data quality: no nulls, no non-positive fares or seats; outliers ≤1.1% of seats below R$50 and ≤0.05% above R$5,000 in any year

## Sources

ANAC (Tarifas Aéreas Domésticas) · IBGE/BCB (IPCA) · ANP (jet fuel) · FRED + BCB (fuel proxy, FX) · OurAirports

---

**Stack:** Python (pandas, pyarrow) · Power BI (TMDL/PBIR, DAX) · ECharts
