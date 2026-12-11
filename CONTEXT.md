# Project context log

Running record of what has been done in this project, decisions made, and open next steps. Newest entries first. Update this file after every change or project-related discussion.

## Current status

- Raw data: 296 monthly ANAC CSVs (2002-01 to 2026-08) in `anac YYYY/`, 2.5 GB.
- `anac_loader.py` builds the combined dataset and provides `load(years=..., columns=...)` for analysis.
- **Combined dataset is built**: `C:\Users\moota\anac_data\anac_fares.parquet` (the loader's default path, outside OneDrive). 83,382,282 rows, 305 MB, zstd. Rebuild with `python anac_loader.py` (about 5 min).
- Columns: `year` int16, `month` int8, `airline`, `origin`, `destination` (ICAO strings), `fare` float64 (nominal BRL), `seats` int32.
- **Airport metadata available**: `airports.py` builds `airports.csv` (259 codes, from OurAirports: name, city, state, region N/NE/CO/SE/S, lat/lon). 244 match directly. 14 were recoded or replaced airports, mapped by hand and checked by city (e.g. SJTC→Bauru/Arealva SBAE, SBQV/SBVC are the old and new Vitória da Conquista airports). Only SBGS (6 seats in total) is unmatched. `add_route_info(df)` adds great-circle `distance_km` plus origin/dest state and region. Check: SBRJ–SBSP comes out at 365 km.
- **Real fares available**: `ipca.py` holds the monthly IPCA (BCB SGS 433, 2002-01 to 2026-08) cached in `ipca_433.csv`. `load(..., real=True)` adds `fare_real` in base-month BRL. The base defaults to the latest IPCA month (currently 2026-08); pass `base=(year, month)` to change it. Refresh the series with `python ipca.py`.

- **Git repository initialised (2026-12-11)**: `main` branch, first commit `d44d5f8`. `.gitignore` excludes the 2.5 GB of raw CSVs, `*.parquet`, `_build/`, `powerbi/`, `*.pbix`/`*.pbip` and `__pycache__`, but keeps the small lookup caches (`airports.csv`, `ipca_433.csv`, `fuel_fx.csv`). Tracked: 25 files, 7.9 MB. `README.md` is the portfolio write-up; `docs/index.html` is the HTML dashboard, ready for GitHub Pages; `docs/images/*.png` are the 7 page screenshots. **Pushed to GitHub**: https://github.com/mooteztoumi/brazil-airfare-analysis (public, `origin/main`). Dashboard URL (once Pages is on): https://mooteztoumi.github.io/brazil-airfare-analysis/

## Data findings (from validating the build)

- Clean: no nulls, no fare or seats <= 0. Fare ranges from 0.02 to 14,973.90 BRL (median 535). Seats per row range from 1 to 63,399 (median 2).
- **Coverage break at 2010-07.** Before it, each month has about 3–6k rows, about 30 origin airports, about 14M seats/year, and coarse fare levels (mean 223 seats/row). From 2010-07 on, each month has 170k–900k rows, 110–180 origin airports, 20–54M seats/year, and fine fare levels (mean 22 seats/row). Pre-2010-07 data is a limited sample of main routes, so don't compare it directly with later years. Default analysis window: 2010-07 onward, or 2011+ for full years.
- Nominal seat-weighted average fare (BRL): 2011 270, 2015 321, 2019 413, 2020 365, 2021 476, 2022 626, 2025 640, 2026 (Jan–Aug) 670. These are not inflation-adjusted.
- COVID dip is visible: 2020-04/05 had about 110k rows vs about 330k before.
- Real seat-weighted average fare (Aug-2026 BRL): 2011 620, 2013 654 (peak of the early decade), 2015–2018 about 555–568 (low point), 2019 604, 2020 517 (COVID), 2021 616, **2022 750 (peak)**, 2023 720, 2024 691, 2025 669, 2026 (Jan–Aug) 675. Real fares in 2025–26 are only about 8% above 2011. The nominal rise is mostly inflation, apart from the 2022 spike.
- Airline count fell from 16 (2010–11) to 5–6 (2022+) as the market consolidated.

## EDA findings (round 1, 2011+, real Aug-2026 BRL)

- **Mix, not price, drives the long-run rise.** A chained same-route price index (Törnqvist over directional O-D pairs, all airlines pooled, about 99.5%+ of seats matched year to year; 2011 = 100) runs 103.6 in 2013, 85.5 in 2017, 93.5 in 2019, 76.2 in 2020, 89.4 in 2021, 110.3 in 2022, 103.0 in 2024, 100.8 in 2025 and 101.2 in 2026. The raw average reaches 108–109 in 2025–26. Like-for-like real prices are flat compared with 2011, and the gap comes from demand shifting to pricier (longer, Northeast) routes. On the 2022 spike: the average rose 21% but same-route prices rose 10%.
- **Distance explains the mix shift.** The seat-weighted average O-D distance rose from 1,033 km (2011) to 1,176 (2019) and 1,303 (2025), +26%. The share of seats on routes under 500 km fell from 28% to 16%, and the share on routes over 1,500 km rose from 22% to 36%. Seats on routes touching the North or Northeast went from 41% to 50%. A seat-weighted log-log fit of route fare on distance gives an elasticity of about 0.33–0.42 (a route twice as long costs about 30–35% more). **Real fare at a fixed 1,000 km: 617 (2011), 578 (2019), 702 (2022), 614 (2025), 625 (2026)**, so like-for-like prices are flat. Shift-share over distance bands, 2011→2025: total +50 BRL = mix +74, within-band price −9, interaction −15. For 2011→2022: +130 = mix +68, price +78, interaction −16. Real BRL per km fell from 0.60 to 0.51 because longer trips are cheaper per km. Long routes got cheaper: the 1.5–2.5k km band went 917→823 and the 2.5k+ band 1,176→1,011, while routes under 500 km stayed flat at 470→469. Caveat: the distance is straight-line O-D, not the distance flown, and connecting itineraries fly further.
- **The 2022 spike** (method: same route, same sale month vs 2019, real, weighted by 2019 revenue; monthly table in `~/anac_data/spike_monthly.csv`):
  - **Timing**: fares were at 102–103 in 2022-01/02 and **jumped to 147 in 2022-03**. They stayed at 112–137 for the rest of 2022, eased to 93–96 in 2023-04/05, and rose again to 126–143 in 2023-H2. Annual: 2021 91, 2022 122, 2023 121, 2024 113, 2025 111.
  - **Fuel lines up**: the real-BRL jet fuel proxy (`fuel.py`) went from 120 in 2021 to 191 in 2022 (peak 240 in 2022-06) to 144 in 2023. The jump is in 2022-03 for both fuel (195) and fares. The fare-fuel correlation is 0.64 at lag 0, falling to 0.50 at a 6-month lag, so fares react within the same sale month. Rough check: with fuel at about 30–40% of airline costs (an assumption, not verified), +91% fuel implies about +27–36% unit cost, against +22% fares. The BRL was not the driver: it was weaker than in 2019 (~131) but stable through 2021–22. The move came from USD fuel prices (179).
  - **Broad-based, with no single driver**: by airline, AZU 122, GLO 126, TAM 119. By distance, every band is at 116–126. Routes with 3+ airlines in 2019 rose more (123) than single-airline routes (112). Congonhas/SDU routes 119, others 122. A common cost shock fits this pattern, and market power does not.
  - **2026 counter-test, rechecked with ANP QAV** (Brazil's actual producer/importer jet fuel price, excluding ICMS; `fuel.py` → `qav_real`). Real QAV vs the same month of 2019: 2022 averaged 180 (Apr–Jul 174–218); 2026 reached **175–196 in Apr–May 2026**, as high as 2022. QAV follows the USGC proxy about one month later (2026-03: proxy 181, QAV 127). Its level runs 7–30% above the proxy, without the 2023 break I suspected. **So the earlier idea that Petrobras's pricing kept Brazil's fuel cost down is rejected.** Fuel rose as much in 2026 as in 2022, but fares did not stay up: 2026-04/05 fares were 102/93 against 119–121 in 2022-04/05. They picked up again in Jul–Aug 2026 (113, 123).
  - **Both shocks start with a March fare jump before Brazilian fuel moves**: 2022-03 fares 147 with QAV flat (157 vs 158 in February), and 2026-03 fares 138 with QAV only at 127. Airlines priced on the world oil shock, not on their current fuel bill. Fare–QAV correlation: 0.67 with fares leading by one month, 0.63 at lag 0, 0.52 at a 3-month lag. Month-to-month fit is weak (log-log elasticity about 0.18, R² 0.07, n = 61, COVID months excluded), because purchase-month noise is large. Fuel explains the direction of the spikes, not month-to-month fares.
  - **Open question: why the pass-through differed (2022 high and lasting, 2026 short)**. Hypotheses to test: the post-COVID demand rebound and limited capacity in 2022, and changes in airline finances or capacity since then (GOL's and Azul's Chapter 11 cases). Seat *shares* can't show capacity. That needs ANAC's statistical database (flights and seats offered).
- **Big trunk routes got cheaper in real terms**: SBRJ–SBSP 750 → 479 (2011 → 2025), SBBR–SBSP 617 → 388, SBFL–SBSP 536 → 358, SBCT–SBSP 521 → 365. Long Congonhas–Northeast routes grew a lot (SBSP–SBSV seat share 0.37% → 1.54%, SBRF–SBSP 0.13% → 1.22%).
- **Market structure**: GLO, TAM (LATAM) and AZU hold about 100% of seats from 2020 on. Exits and mergers: WEB (Webjet) into GOL in 2012, TIB (TRIP) into Azul in 2013, ONE (Avianca Brasil) exited in 2019. The HHI (Herfindahl-Hirschman concentration index) rose from 2,369 (2011) to 3,536 (2026). TAM's share climbed from 27% to 44%. Real fare by airline in 2025: AZU 711, TAM 691, GLO 600. AZU has been the priciest since 2013.
- **How do fares change by purchase month?** `month` is the **sale month**, not the travel month (confirmed by the user from ANAC's metadata). Any "seasonality" in this data is about when tickets are bought. Profile below as an index where the yearly average = 100, averaged over 2011–19 and 2022–25 (COVID years 2020–21 excluded). Fares are cheapest when bought in Apr–May (92) and most expensive in Oct (109) and Dec (110–111). Seats sold peak in Nov (111) and May (106) and are lowest in Dec (83) and Feb (87). **Heavy-buying months tend to be cheaper, not more expensive**: the correlation between monthly seats and fare is −0.40 overall, −0.50 for 2011–19, and only −0.16 for 2022–25 (2022 +0.27, 2023 +0.12). The same-route version gives the same result (−0.41), so this is not a route-mix effect. Exceptions: Nov is the top sales month but still has the 3rd-highest fare, and Dec has the fewest sales and the highest fare. Limitation: without travel dates, we can't separate booking lead time from the travel season a purchase is for. Monthly table saved to `~/anac_data/purchase_month.csv`.
- **Routes**: 4,753 undirected pairs in 2025. The top 231 carry 80% of seats and the top 100 carry 62%.
- **COVID**: seats in 2020-04/05 were about 15% of 2019. Real fares fell to about 376–458 in 2020-04 to 07 and recovered by 2021-08.
- **Outliers are negligible**: any year has ≤1.1% of seats below 50 BRL and ≤0.05% above 5,000 BRL. Blips: 2011 (1% of seats below 50) and 2012-03 GLO (209k seats below 10 BRL, probably a promotion). Seat-weighted real median: 492 (2011), 588 (2022), 524 (2026). Fares below 5 BRL are all GLO.
- **What `seats` means (ANAC metadata, from the user)**: only general-public adult fares. Excluded: group tickets, frequent-flyer/award tickets, and discounted fares not open to the public (likely staff and corporate deals). Round trips are split into one-way legs, so a seat is **a leg sold, not a person**. Standard wording: *Seats = seats sold at published adult fares (~50–60% of domestic paid passengers; excludes group, frequent-flyer/award and restricted fares). Used as a weight for average fares and for relative mix, not as total demand.* Rules: always weight fares by seats, show shares (%) rather than absolute seat totals, and never label seats as "passengers". Still unexplained: the drop in seat totals from 2016 on (49M in 2011, 38M in 2019). It could be a change in coverage, such as a growing award or corporate share, rather than demand.

## Project deliverable (decided 2026-10-01)

**A Power BI dashboard.** The user wants to practise Power BI and get a visually polished result. Proposed structure (not yet confirmed in detail):
- Python exports a star schema into `~/anac_data/powerbi/` (Parquet). Fact: route × airline × sale month (about 2M rows) with seats, revenue_nominal, revenue_real. Dimensions: Date (sale month), Airport (city, state, region, lat/lon), Airline, Route (distance, band). Monthly tables: IPCA, fuel (QAV, USGC). Precomputed analytic tables for things that are hard in DAX: same-route price index, fare at fixed distance, the fuel comparison.
- DAX: seat-weighted fare = DIVIDE(SUM(rev), SUM(seats)); a nominal/real toggle via field parameter; YoY with time intelligence.
- Pages (draft): 1 Overview/KPIs; 2 Why fares rose (mix vs price, distance); 3 Purchase month; 4 Airlines and competition; 5 Route explorer (map and drill-through); 6 Fuel shocks (2022 vs 2026). Plus a methodology/caveats page (the seats definition, sale month, nominal vs real).

## Power BI data (built)

`python powerbi_export.py` (8 s) writes Parquet files to `C:/Users/moota/anac_data/powerbi/` (zstd, dates as date32). It needs `route_month.parquet` (from `eda_prep.py`) and the cached `airports.csv`, `ipca_433.csv` and `fuel_fx.csv`. Window: 2011-01 onward. Validated: all fact keys join to their dimension tables, keys are unique, and the numbers match the EDA (real average 2011 620, 2022 750, 2025 669; shift-share 2011→2025 +49.7 = mix +74.0, price −8.9, interaction −15.5).
- `fact_fares` (1.93M rows, 29 MB): date, route_key (`SBSP-SBRJ`, directional), origin, destination, airline_key, seats, revenue_nominal, revenue_real. 6 rows (6 seats) with the unmatched SBGS airport are dropped.
- `dim_date` (188 months): year, quarter, month, month_name, year_month, period (Pre-COVID ≤ 2020-02, COVID 2020-03..2021-07, Post-COVID), IPCA month %, index, real_factor.
- `dim_route` (19,241): origin/dest IATA, city, state, region, distance_km, distance_band (+ order), route_label (`São Paulo (CGH) → Rio de Janeiro (SDU)`), pair_key (undirected, `CGH–SDU`), region_pair, touches_n_ne, slot_airport (CGH/SDU).
- `dim_airport` (258): airport_key (ICAO), iata (falls back to ICAO), name, city (capitalization tidied), state, region, region_name, lat, lon, label. Role-playing: link it to fact origin (active) and destination (inactive).
- `dim_airline` (22): name, group (WEB→GOL, TIB→Azul), first/last date, is_big_three. FYW, CQB, SBA, SUL and NRA are unidentified (<0.01% of seats), so their code is used as the name.
- Analytic tables: `an_price_index` (annual avg vs same-route index, avg distance, BRL/km, fare@1000km), `an_distance_band`, `an_shift_share` (5 comparisons × 4 components), `an_purchase_month` (seats-sold, avg-fare and same-route indices by sale month, each year), `an_fuel_monthly` (QAV/USGC/FX levels and indices vs the same month of 2019, plus the same-route fare index vs 2019; 2026-09 has fuel only), `an_market` (HHI, airlines ≥1%, airport pairs, origin airports).

## Finished dashboard (built 2026-10-02)

Built by Claude at the user's request. The user still plans to practise building their own version later.
- **`C:\Users\moota\anac_data\Brazil's Domestic Airfare Dashboard.pbix`** (51 MB, data included): 7 pages + a hidden Route detail drill-through, 129 visuals, 37 measures, Brazil-flag dark theme. Data reloads from `~/anac_data/powerbi/*.parquet` via the `DataFolder` parameter (Home → Refresh).
- **`C:\Users\moota\anac_data\Brazil's Domestic Airfare Dashboard.html`** (3.7 MB, self-contained, works offline): the same 7 pages in ECharts, plus a route-detail popup. Power BI cannot export HTML, so this is a faithful rebuild from the same data. Its route explorer covers the top 200 city pairs per year.
- The user's own learning file `Brazil Airfare Dashboard.pbix` was not touched.
- **Rebuild**: `python powerbi_export.py` → `python powerbi_build.py` (writes the PBIP to `~/anac_data/_build/pbip/`) → open `Brazil's Domestic Airfare Dashboard.pbip` in Desktop, Refresh, File → Save as .pbix. HTML: `python html_export.py` (needs `~/anac_data/_build/web/echarts.min.js` and `br.json`).
- **Colour logic**: green #2ED47A = real fare (hero series); blue #4C9BFF = context/volume (nominal, averages, seats); yellow #FFDF00 = cost shocks and highlights (fuel, increases); coral #FF6B6B = fares up. Airlines use brand hues mapped to flag declinations: Azul blue, GOL gold #FFC72C, LATAM coral. Canvas #061A3A, cards #0C2752, sidebar #04122B. Distance bands use a green → yellow ramp.
- **Verified**: Microsoft's `powerbi-report-author validate` (0 errors, 0 warnings); 22 DAX checks against the Python numbers via the local engine (all match); screenshots of every page in Desktop and headless Edge.
- **Design changes vs the build guide**: Year is a single-select dropdown in a left sidebar, synced across pages, driving cards, map and table; full-history charts ignore it. Fare basis is a disconnected table + `Avg Fare (selected)` measure instead of a field parameter. Navigation is a vertical page navigator.

## Next steps

1. Enable GitHub Pages (Settings > Pages > Deploy from a branch > `main` > `/docs`) and check the dashboard loads.
2. The user reviews the dashboard and asks for changes. Edit `powerbi_build.py` / `html_template.html` and rebuild.
2. The user continues practising Power BI with their own file (build guide doc).
3. Optional analysis: AZU's premium on shared routes; capacity data (ANAC statistical database) to explain 2022 vs 2026.

## Log

### 2026-12-11 (2)

User published the repo from VS Code (Publish Branch): https://github.com/mooteztoumi/brazil-airfare-analysis, public, 3 commits, README and images render. README demo link set to the user's username (`mooteztoumi`). GitHub Pages URL not live yet when checked (Pages not enabled, or still deploying).

### 2026-12-11

Prepared the project for GitHub (user is a beginner; Claude did the setup).
- Found an existing `git init` with all 296 raw CSVs staged (2.5 GB) and no commit. Cleared the index and rebuilt it behind a new `.gitignore`. Tracked size went 2.5 GB -> 7.9 MB.
- Note: deletion had to be enabled for this folder so git could remove its own `.git/*.lock` files; without it every git command fails with "File exists".
- Copied `~/anac_data/Brazil's Domestic Airfare Dashboard.html` to `docs/index.html` (3.6 MB) so GitHub Pages can serve it as a live demo. The 49 MB `.pbix` was deliberately left out of the repo.
- Captured 7 full-page screenshots of the HTML dashboard (headless Chromium, 1600x1000 @2x) into `docs/images/`. No console errors on any page.
- Wrote `README.md`: headline finding (nominal +137% vs like-for-like +0.8%), the 2022 fuel shock evidence, purchase-month correlation, market concentration, method, limitations, repo map and reproduce steps.
- Set local git identity to Mootez / mootaztoumi07@gmail.com; renamed branch `master` -> `main`.
- **Open**: the README's demo link still contains the `YOUR-USERNAME` placeholder; replace it after the GitHub username is known. Push + GitHub Pages ("Deploy from branch" -> `main` -> `/docs`) still to do.


### 2026-10-02 (8)
- The user asked Claude to build the whole dashboard and export it as HTML. Delivered both files (see Finished dashboard). The path given ("mootaz127_kingtoumi\anac_data") doesn't exist; used the real `C:\Users\moota\anac_data`. "Airfaire" in the requested name was taken as "Airfare".
- Method: `powerbi_build.py` generates PBIP (TMDL model + PBIR report) from code. The visual format was learned from Microsoft's skills-for-fabric references and the `@microsoft/powerbi-report-authoring-cli` (installed with a portable Node.js in `~/anac_data/_build/node`; the npm prefix was reset afterwards). Desktop was driven via its local Analysis Services engine (`Microsoft.PowerBI.AdomdClient.dll`: TMSL refresh + DAX checks) and UI Automation (page switching, File → Save as). Helper scripts live in `~/anac_data/_build/`.
- Fixed during review: card values auto-abbreviated (1K km), single-select region/airline slicers, Azure Map lat/lon needing Average aggregation, crowded year axes, the heatmap totals column, the drill-through back button, and an HTML `id="close"` clash with `window.close`.

### 2026-10-02 (7)
- Renaming worked on card 5 after choosing **Show selected field** on the `Fare basis` field (field parameters offer "Show selected field" = the measure's value vs "Show values of selected field" = the parameter's text). Keep "Show selected field" for cards and charts. Advised checking that the label survives a nominal/real toggle, with a title fallback if not.

### 2026-10-02 (6)
- The user couldn't find the field well to rename a card's field. Explained: Visualizations pane → **Build visual** tab (first icon) → Fields well → field's dropdown arrow → Rename for this visual (or double-click). Alternative: category label off + title with custom text.

### 2026-10-02 (5)
- Clarified that page 1 KPI tiles use the **Card** visual, not the KPI visual (which needs a trend axis and target). Classic Card recommended over Card (new) for one value per visual.

### 2026-10-02 (4)
- The Fare basis slicer was recreated with Option A (the field-parameter table still existed). Page 1 build continues.

### 2026-10-02 (3)
- The user deleted the Fare basis slicer. Explained how to recreate it: a Slicer visual with the `Fare basis` column of the field-parameter table. If the table itself was deleted, recreate it with Modeling → New parameter → Fields.

### 2026-10-02 (2)
- Gave a visual-by-visual walkthrough of page 1 (Overview) on the 1280×720 grid (24 px margin, 16 px gaps): header text boxes, then slicers top right. Design change from the guide: the Year slicer is a **single-select dropdown (default 2025)** that drives only the 4 KPI cards (Edit interactions = None on charts), because the YoY/PY measures need a single year. The charts always show the full history. 4 cards (Fare basis / real YoY % / same-route index 2025 / avg distance), hero line chart (avg_fare_index vs same_route_index, constant line 100, Y 70–125), monthly Fare basis trend, footer caveat. Checks for 2025: R$ 669, −3.1%, 100.8, 1,303 km; nominal R$ 640.

### 2026-10-02
- All 24 measures are done. Gave click-by-click theme import steps (View → Themes → Browse for themes → `powerbi_theme.json`), checks for whether it applied, canvas setup (16:9, gridlines, snap to grid), and what to do if the import fails.

### 2026-10-01 (19)
- The user spotted that groups 4 and 5 shared the `Airlines` folder. Changed group 5 (`Seats (by destination)`) to its own `Airports` folder. Corrected the folder count: Core, YoY, Distance, Airlines, Airports, Helpers, Titles = 7.

### 2026-10-01 (18)
- The core measures are formatted (R$ shows) and in the Core folder. Gave click-by-click steps for all remaining measures (YoY, Fare basis, Distance, Airlines, Destination, Helpers, Titles), each with its format, display folder and check value. Check values computed from the export: YoY 2022 +21.7%; vs 2011 in 2025 +8.0%; N/NE share 41.0%/50.3%; active airlines 2011 16, 2019 7, 2025 6; airport pairs 2011 3,317, 2025 4,752; HHI 2,369/3,483.
- Saved a memory: the user wants detailed click-by-click steps.

### 2026-10-01 (17)
- The user went back to format the core measures and set up display folders. Gave steps: Measure tools ribbon (Currency R$, 0 decimals; Percentage 1 decimal; whole number with separator) or a Custom format string `R$ #,0` in Model view properties; Display folder via Model view Properties (multi-select, backslash for subfolders).

### 2026-10-01 (16)
- The user's check table matches the Python values, so the model is correct. Next: the remaining measure groups (YoY, Fare basis field parameter, distance, airlines), with expected values for checking: YoY 2022 +21.7%; avg distance 2011 1,033 / 2025 1,303 km; long-haul share 22% / 36%; BRL/km 0.60 / 0.51; HHI 2,369 / 3,483.

### 2026-10-01 (15)
- Gave steps for the check table visual (dim_date[year] + Avg Fare (real)/(nominal)), with expected values and how to diagnose wrong numbers (same value every row = missing date relationship; year summed = Summarization not set).

### 2026-10-01 (14)
- The user asked whether to enter the core measures in one formula bar. Answer: one measure per New measure (the formula bar holds a single measure). Mentioned DAX query view (DEFINE MEASURE + Update model) as the batch alternative.

### 2026-10-01 (13)
- Explained how to create the `_Measures` table (Enter data → Load → add a measure → then delete Column1). Answered the earlier questions on hiding columns and Summarization.
- New user preference: end every answer with a suggested next step and/or a progress question (saved to memory).

### 2026-10-01 (12)
- Walked the user through Sort by column and Summarization. Corrected guide step 7: Don't summarize only on year/month/quarter. Value columns in the `an_*` tables get **Average**, because Don't summarize on chart values is awkward and a sum would be wrong.

### 2026-10-01 (11)
- Confirmed cause: the duplicated `dim_airline` query pointed to the wrong Parquet file. The user fixed it, and the relationships step is moving forward.

### 2026-10-01 (10)
- The user couldn't find `dim_airline[airline_key]` in Power BI. Checked the file: `dim_airline.parquet` does contain `airline_key` (string), as does `fact_fares`. So the cause is on the Power BI side: most likely the duplicated query points to the wrong file, or the relationship was already auto-created. Gave diagnostic steps.

### 2026-10-01 (9)
- The user's diagnosis was right: Manage relationships stays greyed out while only one table is in the model, and dragging doesn't work either. Fix: load all 11 Parquet files (duplicate the first query and change the file name), then Close & Apply.

### 2026-10-01 (8)
- The user found Manage relationships greyed out. Cause: no tables loaded into the model (still in Power Query, or Enable load is off). Gave step-by-step fixes and added a troubleshooting note to the build guide under the relationships table.

### 2026-10-01 (7)
- Scope decided: **2011 onward only** (option 1). The 2002–2010 long-view page was dropped.
- Wrote the build guide as a Claude doc: https://claude.ai/code/artifact/e39c678a-3b1b-4c2d-a979-9930785d31c0. It covers import via a `DataFolder` parameter with `Parquet.Document`, 5 relationships (destination inactive), DAX measures (YoY uses plain year filters because `dim_date` is monthly, so no date table is marked), a `Fare basis` field parameter, theme, 7 page specs plus Route detail drill-through, and a polish checklist.
- Added `powerbi_theme.json` (project folder): palette primary #0F4C81, highlight #F2A900, context #9AA5B1, fuel #6B4E16; airline colours LATAM #B3123E, GOL #F27405, Azul #1E6FD9; Segoe UI; grey canvas with white rounded cards.
- Open question in a doc comment: does the user have a work/school account for the Power BI service, or will they share via PDF and screenshots?

### 2026-10-01 (6)
- The user asked whether the project covers only 2011+ or all data since 2002. Answer: currently 2011+, because of the 2010-07 coverage break (before that, the data is a small sample of about 30 airports with coarse fare levels and isn't comparable). Option offered: an optional "long view" page for 2002–2026 limited to the main routes in both periods, clearly labelled. The user hasn't decided yet.

### 2026-10-01 (5)
- Wrote and ran `powerbi_export.py` (star schema + 6 analytic tables, see Power BI data). Added `iata` to `airports.csv`. Fixed an int16 overflow (`year*100`) that labelled every month Pre-COVID. `ipca.py` already casts to int32.

### 2026-10-01 (4)
- Added ANP QAV prices to `fuel.py`: weekly producer/importer weighted average for Brazil, 2002-01 to 2026-09, from two ANP .xls files. Installed `xlrd` (pip) to read them.
- Rechecked pass-through. 2026 fuel rose as much as 2022 in actual Brazilian prices, so the Petrobras-pricing explanation is rejected. Both shocks start with a March fare jump before QAV moves. Why 2026 pass-through was shorter is still open.
- **The user chose a Power BI dashboard as the deliverable** (to practise Power BI, with a polished look). Proposed the star-schema export and page structure (see Project deliverable).

### 2026-10-01 (3)
- Analysed the 2022 spike in depth. Added `fuel.py` and `fuel_fx.csv`: FRED MJFUELUSGULF (USD/gal) × BCB SGS 3698 (BRL/USD), deflated by IPCA. Findings under EDA findings: the spike starts in 2022-03 together with fuel, is broad across airlines, distances and competition levels, and pass-through in 2026 is much weaker.

### 2026-10-01 (2)
- Added `airports.py` and `airports.csv` (OurAirports, 259 codes, 14 hand-mapped recoded airports, 1 unmatched with 6 seats). Matching on gps_code was rejected because old codes get reused for other airports.
- Measured the route-mix effect with distance: the average trip got 26% longer, and fares at a fixed distance are flat in real terms (see EDA findings). Updated the module list in `CLAUDE.md`.

### 2026-10-01
- The user provided ANAC's metadata on coverage: only published adult fares, and a seat = one leg sold. Group, award and restricted fares are excluded. Adopted their standard wording and rules (weight by seats, show shares not totals, never "passengers") in EDA findings and in `CLAUDE.md`. Both open documentation questions (sale month, coverage) are now resolved.

### 2026-09-30 (6)
- The user confirmed from ANAC's metadata that year and month are the **ticket sale** month, regardless of flight date. The question was renamed from seasonality to "How do fares change by purchase month?"
- Compared seats sold with average fare by sale month: raw fare, plus a same-route fare index within each year (Törnqvist-style, weighted by each route's annual revenue). Result: a negative relationship (heavy-buying months are cheaper), weaker since 2022. Details under EDA findings.

### 2026-09-30 (5)
- Started the EDA. Added `eda_prep.py`, which builds `~/anac_data/route_month.parquet`: 1.98M rows, one per (year, month, airline, origin, destination), from 2010-07 on, with seats, nominal revenue and real revenue. Build time 35 s. Load it with `from eda_prep import load_agg`.
- Ran round 1: fare distribution and outliers, airline shares, fares and HHI, route counts, seasonality, same-route price index, top routes, COVID monthly. Results are under EDA findings. The analysis ran as inline scripts; there's no saved notebook yet.

### 2026-09-30 (4)
- The user asked why the exploratory analysis comes next. Rationale: the end deliverable isn't decided, and the analysis is what decides it. It also finds data traps (outlier fares, fare levels weighted by seats, routes that come and go) before any model or dashboard is built, and the national average hides mix effects (route, airline, month). No code changes.

### 2026-09-30 (3)
- Added `ipca.py`. It downloads IPCA series 433 from the BCB SGS API (via urllib, no new dependencies) into `ipca_433.csv` (296 months, about 5 KB) and builds a chained index and per-month deflator. `add_real_fares(df, base)` adds `fare_real`.
- `anac_loader.load()` gained `real=False, base=None`. When `columns` is given, it adds year/month/fare automatically.
- Validated: annual compounded IPCA matches official IBGE figures (2021 10.06%, 2022 5.78% vs 5.79% from rounding, 2023 4.62%, 2024 4.83%). `load(2011–2026, real=True)` returned 81.9M rows with no missing `fare_real`, in about 3 s.
- Computed annual real fares (see Data findings).

### 2026-09-30 (2)
- Deleted the stale `anac_fares.parquet.tmp` (42 MB, from an interrupted earlier run) and reran the build. It completed with no errors: 296 files, 83.4M rows, 288 s.
- Changed `anac_loader.py`: `DEFAULT_OUT` is now `~/anac_data/anac_fares.parquet` (outside OneDrive), and `build()` creates the parent directory. Verified that `load(years=[2026])` returns 6,521,956 rows.
- Validated the dataset and found the 2010-07 coverage break (see Data findings).

### 2026-09-30 (1)
- Reviewed the project state. Found `CLAUDE.md`, `anac_loader.py`, and an unfinished `anac_fares.parquet.tmp` from an earlier session with no recorded history.
- The loader handles two quirks not in the original notes: some CSVs have an extra leading index column (8 columns), and some fares use a decimal point instead of a comma.
- Created this `CONTEXT.md` and linked it from `CLAUDE.md` so every new session starts from it. User rule: record every change and project topic here.
