"""Export the Power BI star schema and analytic tables as Parquet.

Usage:
    python powerbi_export.py              # writes ~/anac_data/powerbi/*.parquet

Needs ~/anac_data/route_month.parquet (python eda_prep.py) and the cached
airports.csv, ipca_433.csv and fuel_fx.csv.

Star schema (import into Power BI, relationships on the *_key columns):
    fact_fares      route x airline x sale month, 2011-01 onward
    dim_date        one row per sale month (date = 1st of month)
    dim_route       directional O-D route, with distance and region info
    dim_airport     airports (role-playing: origin active, destination inactive)
    dim_airline     airline names and groups

Analytic tables (precomputed in Python because they're awkward in DAX):
    an_price_index      annual average vs same-route index, distance, fare@1000km
    an_distance_band    annual seat share and real fare by distance band
    an_shift_share      average-fare change split into mix / price / interaction
    an_purchase_month   seats-sold vs fare index by sale month, each year
    an_fuel_monthly     same-route fare vs QAV / USGC fuel, vs same month of 2019
    an_market           annual HHI, airline count, routes, average distance

All money is BRL. *_real columns are IPCA-deflated to the latest IPCA month.
Seats = seats sold at published adult fares (one-way legs), not passengers.
"""

import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

from airports import airports, haversine_km
from anac_loader import DEFAULT_OUT
from eda_prep import load_agg
from fuel import fuel
from ipca import deflator, ipca

OUT_DIR = DEFAULT_OUT.parent / "powerbi"
START_YEAR = 2011
BASE_YEAR = 2019  # reference year for the monthly same-route indices

BANDS = [0, 500, 1000, 1500, 2500, np.inf]
BAND_LABELS = ["< 500 km", "500–1,000 km", "1,000–1,500 km",
               "1,500–2,500 km", "2,500+ km"]
REGION_NAMES = {"N": "North", "NE": "Northeast", "CO": "Center-West",
                "SE": "Southeast", "S": "South"}
SLOT_AIRPORTS = {"SBSP", "SBRJ"}  # Congonhas, Santos Dumont
COVID = ((2020, 3), (2021, 7))   # first month to last month, inclusive

# Airline ICAO code -> (name, group). Groups merge airlines that were absorbed.
AIRLINES = {
    "TAM": ("LATAM Airlines Brasil", "LATAM"),
    "GLO": ("GOL Linhas Aéreas", "GOL"),
    "AZU": ("Azul Linhas Aéreas", "Azul"),
    "ONE": ("Avianca Brasil", "Avianca Brasil"),
    "WEB": ("Webjet", "GOL"),
    "TIB": ("TRIP Linhas Aéreas", "Azul"),
    "PTB": ("Passaredo / VOEPASS", "VOEPASS"),
    "PAM": ("MAP Linhas Aéreas", "Others"),
    "IPM": ("Itapemirim Transportes Aéreos", "Others"),
    "SLX": ("Sete Linhas Aéreas", "Others"),
    "PTN": ("Pantanal Linhas Aéreas", "Others"),
    "NHG": ("NHT Linhas Aéreas", "Others"),
    "PLY": ("Puma Air", "Others"),
    "ABJ": ("Abaeté Aviação", "Others"),
    "OWT": ("Two Flex", "Others"),
    "MSQ": ("META Linhas Aéreas", "Others"),
    "TIM": ("TEAM Linhas Aéreas", "Others"),
}


def month_date(year, month) -> pd.Series:
    return pd.to_datetime(pd.DataFrame({"year": year, "month": month,
                                        "day": 1})).dt.date


def tidy_city(city: str) -> str:
    """'Rio De Janeiro' -> 'Rio de Janeiro' (OurAirports capitalization varies)."""
    if not isinstance(city, str):
        return city
    return re.sub(r"(?<=\s)(De|Do|Da|Dos|Das|D')(?=\s)",
                  lambda m: m.group(1).lower(), city)


def wmean_log(df: pd.DataFrame, weight: str, logratio: str) -> float:
    return float(np.exp((df[weight] * df[logratio]).sum() / df[weight].sum()))


# ---------------------------------------------------------------- dimensions

def build_dim_airport() -> pd.DataFrame:
    ap = airports()
    ap = ap[ap["source"] != "missing"].copy()
    ap["city"] = ap["city"].map(tidy_city)
    ap["iata"] = ap["iata"].fillna(ap["icao"])
    ap["region_name"] = ap["region"].map(REGION_NAMES)
    ap["label"] = ap["city"] + " (" + ap["iata"] + ")"
    ap = ap.rename(columns={"icao": "airport_key"})
    return ap[["airport_key", "iata", "name", "city", "state", "region",
               "region_name", "lat", "lon", "label"]]


def build_dim_route(fact: pd.DataFrame, dim_airport: pd.DataFrame) -> pd.DataFrame:
    r = fact[["route_key", "origin", "destination"]].drop_duplicates("route_key")
    ap = dim_airport.set_index("airport_key")
    for side, p in (("origin", "origin_"), ("destination", "dest_")):
        cols = ap[["iata", "city", "state", "region", "lat", "lon"]].add_prefix(p)
        r = r.join(cols, on=side)
    r["distance_km"] = haversine_km(r["origin_lat"], r["origin_lon"],
                                    r["dest_lat"], r["dest_lon"]).round(0)
    r["distance_band"] = pd.cut(r["distance_km"], BANDS, labels=BAND_LABELS,
                                right=False).astype(str)
    r["distance_band_order"] = pd.cut(r["distance_km"], BANDS, labels=False,
                                      right=False)
    r["route_label"] = (r["origin_city"] + " (" + r["origin_iata"] + ") → "
                        + r["dest_city"] + " (" + r["dest_iata"] + ")")
    # Undirected pair, so A→B and B→A can be combined in visuals.
    a, b = r["origin_iata"], r["dest_iata"]
    r["pair_key"] = np.where(a < b, a + "–" + b, b + "–" + a)
    r["region_pair"] = np.where(
        r["origin_region"] <= r["dest_region"],
        r["origin_region"] + "–" + r["dest_region"],
        r["dest_region"] + "–" + r["origin_region"])
    r["touches_n_ne"] = (r["origin_region"].isin(["N", "NE"])
                         | r["dest_region"].isin(["N", "NE"]))
    r["slot_airport"] = (r["origin"].isin(SLOT_AIRPORTS)
                         | r["destination"].isin(SLOT_AIRPORTS))
    r = r.drop(columns=["origin_lat", "origin_lon", "dest_lat", "dest_lon"])
    return r


def build_dim_airline(fact: pd.DataFrame) -> pd.DataFrame:
    g = fact.groupby("airline_key").agg(first_date=("date", "min"),
                                        last_date=("date", "max"))
    g = g.reset_index()
    g["name"] = g["airline_key"].map(lambda c: AIRLINES.get(c, (c, ""))[0])
    g["group"] = g["airline_key"].map(lambda c: AIRLINES.get(c, ("", "Others"))[1])
    g["is_big_three"] = g["airline_key"].isin(["TAM", "GLO", "AZU"])
    return g


def build_dim_date(fact: pd.DataFrame) -> pd.DataFrame:
    d = ipca()
    d = d[d["year"] >= START_YEAR].merge(deflator(), on=["year", "month"])
    last = fact["date"].max()
    d["date"] = month_date(d["year"], d["month"])
    d = d[d["date"] <= last].copy()
    d["quarter"] = (d["month"] - 1) // 3 + 1
    d["month_name"] = pd.to_datetime(d["date"]).dt.strftime("%b")
    d["year_month"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m")
    ym = d["year"].astype("int32") * 100 + d["month"].astype("int32")
    lo, hi = (COVID[0][0] * 100 + COVID[0][1], COVID[1][0] * 100 + COVID[1][1])
    d["period"] = np.select([ym < lo, ym <= hi], ["Pre-COVID", "COVID"],
                            "Post-COVID")
    d = d.rename(columns={"ipca_pct": "ipca_month_pct", "index": "ipca_index",
                          "factor": "real_factor"})
    return d[["date", "year", "quarter", "month", "month_name", "year_month",
              "period", "ipca_month_pct", "ipca_index", "real_factor"]]


# ---------------------------------------------------------------- analytics

def same_route_chain(r: pd.DataFrame) -> pd.Series:
    """Chained annual Törnqvist index over directional routes (start = 100)."""
    years = sorted(r["year"].unique())
    idx = [100.0]
    for y0, y1 in zip(years, years[1:]):
        p = r[r["year"] == y0].merge(r[r["year"] == y1],
                                     on=["origin", "destination"],
                                     suffixes=("0", "1"))
        p["w"] = (p["rev_real0"] / p["rev_real0"].sum()
                  + p["rev_real1"] / p["rev_real1"].sum()) / 2
        p["lr"] = np.log(p["fare1"] / p["fare0"])
        idx.append(idx[-1] * wmean_log(p, "w", "lr"))
    return pd.Series(idx, index=years)


def fare_at_distance(r: pd.DataFrame, km: float = 1000) -> pd.Series:
    """Seat-weighted log-log fit of route fare on distance, per year."""
    out = {}
    for y, g in r.groupby("year"):
        w = np.sqrt(g["seats"].to_numpy())
        X = np.c_[np.ones(len(g)), np.log(g["distance_km"])]
        beta = np.linalg.lstsq(X * w[:, None], np.log(g["fare"]) * w,
                               rcond=None)[0]
        out[y] = np.exp(beta[0] + beta[1] * np.log(km))
    return pd.Series(out)


def build_analytics(agg: pd.DataFrame, dim_route: pd.DataFrame) -> dict:
    a = agg.merge(dim_route[["origin", "destination", "distance_km",
                             "distance_band", "distance_band_order"]],
                  on=["origin", "destination"], how="left")
    a = a.dropna(subset=["distance_km"])
    out = {}

    # Annual route level (airlines pooled).
    r = a.groupby(["year", "origin", "destination"]).agg(
        seats=("seats", "sum"), rev_real=("rev_real", "sum"),
        distance_km=("distance_km", "first")).reset_index()
    r["fare"] = r["rev_real"] / r["seats"]
    y = a.assign(skm=a["seats"] * a["distance_km"]).groupby("year")[
        ["seats", "rev", "rev_real", "skm"]].sum()
    pi = pd.DataFrame({
        "year": y.index,
        "avg_fare_nominal": y["rev"] / y["seats"],
        "avg_fare_real": y["rev_real"] / y["seats"],
        "avg_distance_km": y["skm"] / y["seats"],
        "real_brl_per_km": y["rev_real"] / y["skm"],
    })
    pi["avg_fare_index"] = pi["avg_fare_real"] / pi["avg_fare_real"].iloc[0] * 100
    pi["same_route_index"] = same_route_chain(r).to_numpy()
    pi["fare_at_1000km_real"] = fare_at_distance(r[r["distance_km"] > 50]).to_numpy()
    pi["complete_year"] = pi["year"].map(
        a.groupby("year")["month"].nunique().eq(12))
    out["an_price_index"] = pi.round(2)

    # Distance bands.
    b = a.groupby(["year", "distance_band", "distance_band_order"],
                  observed=True)[["seats", "rev_real"]].sum().reset_index()
    b["seat_share"] = b["seats"] / b.groupby("year")["seats"].transform("sum")
    b["fare_real"] = b["rev_real"] / b["seats"]
    out["an_distance_band"] = b[["year", "distance_band", "distance_band_order",
                                 "seat_share", "fare_real"]].round(4)

    # Shift-share over distance bands.
    s = b.pivot(index="year", columns="distance_band", values="seat_share")
    f = b.pivot(index="year", columns="distance_band", values="fare_real")
    avg = pi.set_index("year")["avg_fare_real"]
    rows = []
    for y0, y1 in [(2011, 2019), (2011, 2022), (2011, 2025), (2019, 2022),
                   (2019, 2025)]:
        mix = ((s.loc[y1] - s.loc[y0]) * f.loc[y0]).sum()
        price = (s.loc[y0] * (f.loc[y1] - f.loc[y0])).sum()
        total = avg[y1] - avg[y0]
        label = f"{y0} → {y1}"
        for order, (comp, v) in enumerate([
                ("Route mix (distance)", mix), ("Price at same distance", price),
                ("Interaction", total - mix - price), ("Total change", total)]):
            rows.append({"comparison": label, "from_year": y0, "to_year": y1,
                         "component": comp, "component_order": order,
                         "brl_real": round(v, 2)})
    out["an_shift_share"] = pd.DataFrame(rows)

    # Monthly same-route index vs the same month of BASE_YEAR.
    m = a.groupby(["year", "month", "origin", "destination"])[
        ["rev_real", "seats"]].sum().reset_index()
    m["fare"] = m["rev_real"] / m["seats"]
    base = m[m["year"] == BASE_YEAR][["month", "origin", "destination",
                                      "fare", "rev_real"]]
    mm = m.merge(base, on=["month", "origin", "destination"],
                 suffixes=("", "_base"))
    mm["lr"] = np.log(mm["fare"] / mm["fare_base"])
    same_vs_base = mm.groupby(["year", "month"]).apply(
        lambda g: 100 * wmean_log(g, "rev_real_base", "lr"),
        include_groups=False).rename("fare_same_route_idx")

    # Same-route index within each year (for purchase-month analysis).
    ann = m.groupby(["year", "origin", "destination"])[["rev_real", "seats"]].sum()
    ann["fare_year"] = ann["rev_real"] / ann["seats"]
    mw = m.join(ann[["fare_year", "rev_real"]].rename(
        columns={"rev_real": "w"}), on=["year", "origin", "destination"])
    mw["lr"] = np.log(mw["fare"] / mw["fare_year"])
    within = mw.groupby(["year", "month"]).apply(
        lambda g: wmean_log(g, "w", "lr"), include_groups=False)

    t = a.groupby(["year", "month"])[["rev_real", "seats"]].sum()
    t["fare"] = t["rev_real"] / t["seats"]
    pm = pd.DataFrame({
        "seats_sold_index": t["seats"] / t.groupby(level=0)["seats"].transform("mean") * 100,
        "avg_fare_index": t["fare"] / t.groupby(level=0)["fare"].transform("mean") * 100,
        "same_route_fare_index": within / within.groupby(level=0).transform("mean") * 100,
        "avg_fare_real": t["fare"],
    }).reset_index()
    pm["date"] = month_date(pm["year"], pm["month"])
    pm["month_name"] = pd.to_datetime(pm["date"]).dt.strftime("%b")
    pm["complete_year"] = pm["year"].map(pm.groupby("year")["month"].nunique().eq(12))
    pm["covid_year"] = pm["year"].isin([2020, 2021])
    out["an_purchase_month"] = pm.round(2)

    # Fuel vs fares.
    fu = fuel().set_index(["year", "month"])
    fb = fu.loc[BASE_YEAR]

    def vs_base(col):
        return fu[col] / fu.index.get_level_values(1).map(fb[col]).to_numpy() * 100

    fm = pd.DataFrame({
        "qav_brl_litre": fu["qav_brl_l"], "qav_real_brl_litre": fu["qav_real"],
        "usgc_usd_gallon": fu["jet_usd_gal"], "brl_usd": fu["brl_usd"],
        "qav_real_idx": vs_base("qav_real"),
        "usgc_real_idx": vs_base("jet_brl_real"),
        "brl_usd_idx": vs_base("brl_usd"),
    })
    fm = fm.join(same_vs_base, how="left").reset_index()
    fm = fm[fm["year"] >= START_YEAR]
    fm["date"] = month_date(fm["year"], fm["month"])
    fm["month_name"] = pd.to_datetime(fm["date"]).dt.strftime("%b")
    out["an_fuel_monthly"] = fm.round(3)

    # Market structure.
    sh = a.groupby(["year", "airline"])["seats"].sum()
    sh = sh / sh.groupby(level=0).transform("sum") * 100
    pairs = a.assign(p=np.where(a["origin"] < a["destination"],
                                a["origin"] + a["destination"],
                                a["destination"] + a["origin"]))
    mk = pd.DataFrame({
        "hhi": (sh ** 2).groupby(level=0).sum(),
        "airlines_1pct": (sh >= 1).groupby(level=0).sum(),
        "airport_pairs": pairs.groupby("year")["p"].nunique(),
        "origin_airports": a.groupby("year")["origin"].nunique(),
    }).reset_index()
    out["an_market"] = mk.round(1)
    return out


# ---------------------------------------------------------------- main

def main(out_dir: Path = OUT_DIR) -> None:
    start = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    agg = load_agg()
    agg = agg[agg["year"] >= START_YEAR].copy()

    fact = pd.DataFrame({
        "date": month_date(agg["year"], agg["month"]),
        "route_key": agg["origin"] + "-" + agg["destination"],
        "origin": agg["origin"],
        "destination": agg["destination"],
        "airline_key": agg["airline"],
        "seats": agg["seats"].astype("int64"),
        "revenue_nominal": agg["rev"].round(2),
        "revenue_real": agg["rev_real"].round(2),
    })
    dim_airport = build_dim_airport()
    known = set(dim_airport["airport_key"])
    unknown = ~(fact["origin"].isin(known) & fact["destination"].isin(known))
    if unknown.any():
        print(f"Dropping {unknown.sum()} fact rows "
              f"({fact.loc[unknown, 'seats'].sum()} seats) with unknown airports")
        fact = fact[~unknown]
        agg = agg[~unknown.to_numpy()]

    tables = {
        "fact_fares": fact,
        "dim_date": build_dim_date(fact),
        "dim_route": build_dim_route(fact, dim_airport),
        "dim_airport": dim_airport,
        "dim_airline": build_dim_airline(fact),
    }
    tables.update(build_analytics(agg, tables["dim_route"]))

    for name, df in tables.items():
        path = out_dir / f"{name}.parquet"
        df.to_parquet(path, index=False, compression="zstd")
        print(f"{name:<20} {len(df):>10,} rows  {path.stat().st_size / 1e6:6.1f} MB")
    print(f"Done in {time.time() - start:.0f}s -> {out_dir}")


if __name__ == "__main__":
    main()
