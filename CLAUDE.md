# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Session context (required)

@CONTEXT.md

At the start of every session, read `CONTEXT.md` (imported above) to see what has already been done, and continue building on it. After every change, and after any project-related discussion or decision, update `CONTEXT.md`: current status, next steps, and a dated log entry. Do this without being asked.

## Project state

There is no build tooling, tests, README, or git repo. The code modules are:
- `anac_loader.py`: combines the CSVs into `~/anac_data/anac_fares.parquet` (outside OneDrive). For analysis, use `from anac_loader import load` rather than re-reading the CSVs. `load(real=True)` adds IPCA-deflated `fare_real`.
- `ipca.py`: the monthly IPCA series (cached in `ipca_433.csv`).
- `airports.py`: OurAirports metadata for every ICAO code, cached in `airports.csv`, with hand-mapped recoded airports. `add_route_info(df)` adds `distance_km` and origin/destination state and region.
- `fuel.py`: monthly jet fuel prices, cached in `fuel_fx.csv`: ANP QAV (Brazil's actual price, R$/l, no ICMS; needs `xlrd`), plus the FRED US Gulf × BCB BRL/USD proxy, both also in real BRL.
- `powerbi_build.py`: generates the finished dashboard as a PBIP (TMDL model + PBIR pages, Brazil-flag theme) in `~/anac_data/_build/pbip/`. Open it in Desktop, refresh, and save as .pbix.
- `html_export.py` + `html_template.html`: write the self-contained interactive HTML version of the dashboard to `~/anac_data/`.
- `powerbi_theme.json`: the Power BI report theme. The build guide is a Claude doc (link in `CONTEXT.md`).
- `eda_prep.py`: the route-airline-month aggregate `~/anac_data/route_month.parquet` (`load_agg()`). Data before 2010-07 is a much smaller sample (see `CONTEXT.md`). The workspace holds the raw ANAC (Agência Nacional de Aviação Civil, Brazil) domestic airfare microdata ("Tarifas Aéreas Domésticas"), meant as input for a flight price analysis project. The directory is not a git repository, and it is synced by OneDrive, so avoid writing large generated files here.
- `powerbi_export.py`: writes the Power BI star schema and analytic tables to `~/anac_data/powerbi/*.parquet` (see `CONTEXT.md`). Note that `year` is int16 in the parquet files, so cast it before arithmetic like `year*100`.

## Data layout

- `anac YYYY/YYYYMM.CSV`: one file per reference month, from 2002-01 through 2026-08 (296 files).
- Known filename anomaly: `anac 2026/202605 (1).CSV` (a duplicate-download suffix). Parse year and month from the first 6 digits of the name, or from the row columns, not from the exact filename.

## CSV format

Every file has 7 columns in the same order: year, month, airline ICAO code, origin airport ICAO, destination airport ICAO, fare, seats sold. Each row is a fare level for a route, airline, and month, weighted by the number of seats sold at that fare, so average fares must be **seat-weighted** (`sum(fare*seats)/sum(seats)`).

Several parsing details differ between files, so a loader has to normalize them:

- **Delimiter** `;`, **decimal comma** in the fare (`397,00`, `720,0`). Use `sep=';', decimal=','` in pandas.
- **The header row differs across files**, and no year range maps cleanly to one variant (it can change within a year, e.g. 2023 and 2025). Three variants exist:
  - `ANO;MES;EMPRESA;ORIGEM;DESTINO;TARIFA;ASSENTOS` (most of 2002–2025)
  - `Ano de Referência;Mês de Referência;ICAO Empresa Aérea;ICAO Aeródromo Origem;ICAO Aeródromo Destino;Tarifa-N;Assentos Comercializados` (e.g. 2020, 2022)
  - `nr_ano_referencia;nr_mes_referencia;sg_empresa_icao;sg_icao_origem;sg_icao_destino;nr_tarifa;nr_assentos` (parts of 2023–2025, all of 2026)

  Rename the columns by position instead of by name. Some files also have an extra leading index column (8 columns), and some fares use a decimal point instead of a comma.
- **Encoding differs**: some files are Latin-1/cp1252 (the accented headers), and some may start with a UTF-8 BOM. Try `utf-8-sig` first and fall back to `latin-1`.
- Airport codes are ICAO (`SBGR`, `SBSP`), not IATA. Airline codes are ICAO too (`GLO`, `AZU`, `TAM`).
- `month` is the **ticket sale month**, not the travel month. Monthly patterns are about purchase timing.
- Seats = seats sold at published adult fares (~50–60% of domestic paid passengers; excludes group, frequent-flyer/award and restricted fares). A round trip counts as two legs. Use seats as a weight for average fares and for relative mix, not as total demand: show shares (%) rather than absolute totals, and never label seats as "passengers".
- The fares are nominal BRL. Comparisons across years need inflation adjustment (e.g. IPCA).
