"""Export the dashboard as one self-contained interactive HTML file.

Usage:
    python html_export.py     # writes ~/anac_data/Brazil's Domestic Airfare Dashboard.html

Reads the Power BI export (~/anac_data/powerbi/*.parquet) and mirrors the
Power BI report: same pages, numbers, theme and colour logic. ECharts and a
simplified Brazil state map are embedded, so the file works offline.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from anac_loader import DEFAULT_OUT
from powerbi_build import (AIRLINE_COLORS, AMBER, BAND_COLORS, BLUE, CANVAS, CARD, CARD_ALT, CORAL,
                           EDGE, FLAG_BLUE, FLAG_GREEN, FLAG_YELLOW, GREEN, TEXT, TEXT2, TEXT3, WALL,
                           YELLOW)

D = DEFAULT_OUT.parent / "powerbi"
WEB = DEFAULT_OUT.parent / "_build" / "web"
OUT = DEFAULT_OUT.parent / "Brazil's Domestic Airfare Dashboard.html"
GROUPS = ["LATAM", "GOL", "Azul", "Avianca Brasil", "VOEPASS", "Others"]


def r(x, n=1):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def load():
    t = {p.stem: pd.read_parquet(p) for p in D.glob("*.parquet")}
    f = t["fact_fares"].merge(t["dim_route"][["route_key", "pair_key", "distance_km", "origin_region",
                                               "touches_n_ne"]], on="route_key")
    f = f.merge(t["dim_airline"][["airline_key", "group"]], on="airline_key")
    d = pd.to_datetime(f["date"])
    f["year"], f["month"] = d.dt.year, d.dt.month
    f["skm"] = f["seats"] * f["distance_km"]
    return t, f


def kpis(f):
    out = {}
    last = f[f.year == f.year.max()].month.max()
    for y, g in f.groupby("year"):
        s = g.seats.sum()
        prev = f[(f.year == y - 1) & (f.month.isin(g.month.unique()))]
        fr = g.revenue_real.sum() / s
        py = prev.revenue_real.sum() / prev.seats.sum() if len(prev) else None
        sh = g.groupby("airline_key").seats.sum() / s * 100
        gs = g.groupby("group").seats.sum() / s
        out[int(y)] = {
            "fare_real": r(fr, 0), "fare_nom": r(g.revenue_nominal.sum() / s, 0),
            "yoy": r(fr / py - 1, 4) if py else None,
            "dist": r(g.skm.sum() / s, 0), "longhaul": r(g[g.distance_km >= 1500].seats.sum() / s, 4),
            "brlkm": r(g.revenue_real.sum() / g.skm.sum(), 3), "nne": r(g[g.touches_n_ne].seats.sum() / s, 4),
            "hhi": r((sh ** 2).sum(), 0), "airlines": int(g.airline_key.nunique()),
            "latam": r(gs.get("LATAM", 0), 4), "pairs": int(g.pair_key.nunique()),
            "partial": bool(y == f.year.max() and last < 12),
        }
    return out


def build_data():
    t, f = load()
    data = {"kpi": kpis(f)}
    m = f.groupby(["year", "month"])[["seats", "revenue_real", "revenue_nominal"]].sum().reset_index()
    data["monthly"] = [[f"{a}-{b:02d}", r(c / s, 0), r(n / s, 0)]
                       for a, b, s, c, n in m[["year", "month", "seats", "revenue_real", "revenue_nominal"]].itertuples(index=False)]
    pi = t["an_price_index"]
    data["pi"] = [[int(a.year), r(a.avg_fare_index), r(a.same_route_index), r(a.fare_at_1000km_real, 0),
                   r(a.avg_fare_real, 0)] for a in pi.itertuples()]
    b = t["an_distance_band"].sort_values(["year", "distance_band_order"])
    data["bands"] = {"labels": list(b.drop_duplicates("distance_band_order").distance_band),
                     "rows": [[int(a.year), int(a.distance_band_order), r(a.seat_share * 100, 1)] for a in b.itertuples()]}
    ss = t["an_shift_share"].sort_values("component_order")
    data["ss"] = {c: [[a.component, r(a.brl_real, 1)] for a in g.itertuples()] for c, g in ss.groupby("comparison", sort=False)}
    pm = t["an_purchase_month"]
    prof = pm[(~pm.covid_year) & (pm.complete_year)].groupby("month")[["seats_sold_index", "same_route_fare_index"]].mean()
    data["pm_profile"] = [[int(k), r(v.seats_sold_index, 0), r(v.same_route_fare_index, 0)] for k, v in prof.iterrows()]
    data["heat"] = [[int(a.year), int(a.month), r(a.same_route_fare_index, 0)] for a in pm.itertuples()]
    fu = t["an_fuel_monthly"]
    fu = fu[fu.year >= 2019]
    data["fuel"] = [[f"{a.year}-{a.month:02d}", r(a.fare_same_route_idx, 0), r(a.qav_real_idx, 0)] for a in fu.itertuples()]
    data["market"] = [[int(a.year), r(a.hhi, 0)] for a in t["an_market"].itertuples()]
    gs = f.groupby(["year", "group"])[["seats", "revenue_real"]].sum().reset_index()
    tot = gs.groupby("year").seats.transform("sum")
    data["share"] = [[int(a.year), a.group, r(a.seats / tt * 100, 2), r(a.revenue_real / a.seats, 0)]
                     for a, tt in zip(gs.itertuples(), tot)]
    # routes: top 200 pairs per year (union), by year x origin region x group
    top = set()
    for y, g in f.groupby("year"):
        top |= set(g.groupby("pair_key").seats.sum().nlargest(200).index)
    fr = f[f.pair_key.isin(top)]
    last_month = f[f.year == f.year.max()].month.max()
    rows = fr.groupby(["year", "origin_region", "group", "pair_key"]).agg(
        seats=("seats", "sum"), rev=("revenue_real", "sum"), skm=("skm", "sum")).reset_index()
    ytd = fr[(fr.year == f.year.max() - 1) & (fr.month <= last_month)].groupby(
        ["origin_region", "group", "pair_key"]).agg(seats=("seats", "sum"), rev=("revenue_real", "sum")).reset_index()
    data["routes"] = [[int(a.year), a.origin_region, a.group, a.pair_key, int(a.seats), int(a.rev), int(a.skm)]
                      for a in rows.itertuples()]
    data["routes_py_ytd"] = [[a.origin_region, a.group, a.pair_key, int(a.seats), int(a.rev)] for a in ytd.itertuples()]
    tot_y = f.groupby("year").seats.sum()
    tot_rg = f.groupby(["year", "origin_region", "group"]).seats.sum().reset_index()
    data["totals"] = [[int(a.year), a.origin_region, a.group, int(a.seats)] for a in tot_rg.itertuples()]
    data["pair_counts"] = [[int(y), a, g, int(n)] for (y, a, g), n in
                           f.groupby(["year", "origin_region", "group"]).pair_key.nunique().items()]
    # airports for the map
    ap = t["dim_airport"].set_index("airport_key")
    a = f.groupby(["year", "origin", "group"]).agg(seats=("seats", "sum"), rev=("revenue_real", "sum")).reset_index()
    a = a[a.origin.isin(ap.index)]
    data["airports"] = {k: [r(ap.lon[k], 3), r(ap.lat[k], 3), ap.label[k], ap.region[k]] for k in a.origin.unique()}
    data["ap_rows"] = [[int(x.year), x.origin, x.group, int(x.seats), int(x.rev)] for x in a.itertuples()]
    data["colors"] = {"airlines": AIRLINE_COLORS, "bands": BAND_COLORS}
    data["groups"] = GROUPS
    return data


def brazil_geo():
    g = json.loads((WEB / "br.json").read_text(encoding="utf-8"))

    def simp(ring):
        out, last = [], None
        for x, y in ring:
            p = (round(x, 2), round(y, 2))
            if p != last:
                out.append(list(p))
                last = p
        return out if len(out) >= 4 else [list(map(lambda v: round(v, 2), pt)) for pt in ring]

    for ft in g["features"]:
        geom = ft["geometry"]
        if geom["type"] == "Polygon":
            geom["coordinates"] = [simp(rg) for rg in geom["coordinates"]]
        else:
            geom["coordinates"] = [[simp(rg) for rg in poly] for poly in geom["coordinates"]]
        ft["properties"] = {"name": ft["properties"]["sigla"]}
    return g


TEMPLATE = Path(__file__).with_name("html_template.html")


def main():
    data = build_data()
    html = TEMPLATE.read_text(encoding="utf-8")
    palette = dict(CANVAS=CANVAS, WALL=WALL, CARD=CARD, CARD_ALT=CARD_ALT, EDGE=EDGE, TEXT=TEXT, TEXT2=TEXT2,
                   TEXT3=TEXT3, GREEN=GREEN, YELLOW=YELLOW, BLUE=BLUE, CORAL=CORAL, AMBER=AMBER,
                   FLAG_GREEN=FLAG_GREEN, FLAG_YELLOW=FLAG_YELLOW, FLAG_BLUE=FLAG_BLUE)
    for k, v in palette.items():
        html = html.replace("{{" + k + "}}", v)
    html = html.replace("/*ECHARTS*/", (WEB / "echarts.min.js").read_text(encoding="utf-8"))
    html = html.replace("/*DATA*/", "const DATA = " + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";")
    html = html.replace("/*GEO*/", "const BR_GEO = " + json.dumps(brazil_geo(), separators=(",", ":")) + ";")
    OUT.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
