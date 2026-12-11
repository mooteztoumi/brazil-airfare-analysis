"""Generate the Power BI project (PBIP) for the Brazil domestic airfare dashboard.

Usage:
    python powerbi_build.py           # writes ~/anac_data/_build/pbip/

Builds, from code:
- the semantic model (TMDL) that imports ~/anac_data/powerbi/*.parquet
  (made by powerbi_export.py), with relationships and all DAX measures;
- the report (PBIR): a Brazil-flag dark theme and every page and visual.

Open "Brazil's Domestic Airfare Dashboard.pbip" in Power BI Desktop, refresh,
then File > Save as .pbix. Validate with:
    powerbi-report-author validate <pbip>/BrazilAirfare.Report
"""

import hashlib
import json
import shutil
import uuid
from pathlib import Path

import pyarrow.parquet as pq

from anac_loader import DEFAULT_OUT

DATA_DIR = DEFAULT_OUT.parent / "powerbi"
BUILD = DEFAULT_OUT.parent / "_build"
OUT = BUILD / "pbip"
ASSETS = BUILD / "assets"
PROJECT_NAME = "Brazil's Domestic Airfare Dashboard"
REPORT = OUT / "BrazilAirfare.Report"
MODEL = OUT / "BrazilAirfare.SemanticModel"

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/"
VISUAL_SCHEMA = SCHEMA + "item/report/definition/visualContainer/2.4.0/schema.json"
PAGE_SCHEMA = SCHEMA + "item/report/definition/page/2.1.0/schema.json"
BASE_THEME = "Fluent2-CY26SU09"
VERSION_AT_IMPORT = {"visual": "2.13.0", "report": "3.4.0", "page": "2.3.1"}

# --------------------------------------------------------------------------
# Palette: Brazil's flag (verde, amarelo, azul, branco) and its declinations,
# on a dark navy canvas derived from the flag blue. Every colour has one job.
# --------------------------------------------------------------------------
CANVAS = "#061A3A"       # page canvas (flag blue, darkened)
WALL = "#04122B"         # wallpaper + sidebar
CARD = "#0C2752"         # visual cards
CARD_ALT = "#0F2D5C"     # table banding
EDGE = "#1C3F78"         # borders, gridlines
TEXT = "#F4F7FB"         # primary text (branco)
TEXT2 = "#A9B8D3"        # secondary text
TEXT3 = "#7387AA"        # muted text / "others"
GREEN = "#2ED47A"        # verde: real (inflation-adjusted) fare, the hero series
YELLOW = "#FFDF00"       # amarelo: highlights and cost shocks (fuel, increases)
BLUE = "#4C9BFF"         # azul: context / volume (nominal fare, average, seats)
CORAL = "#FF6B6B"        # fares up (bad for travellers)
AMBER = "#FFC72C"        # GOL (orange-gold brand)
FLAG_GREEN = "#009C3B"
FLAG_YELLOW = "#FFDF00"
FLAG_BLUE = "#3E7BFA"
AIRLINE_COLORS = {       # brand hue mapped to the nearest flag declination
    "Azul": BLUE, "GOL": AMBER, "LATAM": CORAL,
    "Avianca Brasil": "#A78BFA", "VOEPASS": "#5EEAD4", "Others": TEXT3,
}
BAND_COLORS = ["#1FA463", "#4CC46E", "#93D85A", "#D8E43C", YELLOW]  # short → long

W, H = 1280, 720
SIDEBAR_W = 208
X0 = 224                 # content area left edge
CW = W - X0 - 24         # content width (1032)
GAP = 16


def hexid(*parts, n=20):
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:n]


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


# ==========================================================================
# Semantic model (TMDL)
# ==========================================================================
M_TYPES = {"string": ("string", "type text"), "large_string": ("string", "type text"),
           "int8": ("int64", "Int64.Type"), "int16": ("int64", "Int64.Type"),
           "int32": ("int64", "Int64.Type"), "int64": ("int64", "Int64.Type"),
           "double": ("double", "type number"), "bool": ("boolean", "type logical"),
           "date32[day]": ("dateTime", "type date")}

HIDDEN = {
    "fact_fares": "*",
    "dim_route": {"route_key", "origin", "destination", "distance_band_order"},
    "dim_airport": {"airport_key"},
    "dim_airline": {"airline_key"},
    "an_distance_band": {"distance_band_order"},
    "an_shift_share": {"component_order"},
}
SORT_BY = {
    ("dim_date", "month_name"): "month",
    ("dim_route", "distance_band"): "distance_band_order",
    ("an_distance_band", "distance_band"): "distance_band_order",
    ("an_shift_share", "component"): "component_order",
    ("an_purchase_month", "month_name"): "month",
    ("an_fuel_monthly", "month_name"): "month",
}
DATA_CATEGORY = {("dim_airport", "lat"): "Latitude", ("dim_airport", "lon"): "Longitude",
                 ("dim_airport", "city"): "City", ("dim_airport", "state"): "StateOrProvince"}

# (folder, name, DAX, formatString, description)
MEASURES = [
    ("Core", "Seats", "SUM ( fact_fares[seats] )", "#,0",
     "Seats sold at published adult fares (one-way legs). A weight, not passengers."),
    ("Core", "Revenue (real)", "SUM ( fact_fares[revenue_real] )", "R$ #,0", "Fare x seats, IPCA-deflated to Aug-2026 R$."),
    ("Core", "Revenue (nominal)", "SUM ( fact_fares[revenue_nominal] )", "R$ #,0", "Fare x seats in current R$."),
    ("Core", "Avg Fare (real)", "DIVIDE ( [Revenue (real)], [Seats] )", "R$ #,0", "Seat-weighted average fare, Aug-2026 R$."),
    ("Core", "Avg Fare (nominal)", "DIVIDE ( [Revenue (nominal)], [Seats] )", "R$ #,0", "Seat-weighted average fare, current R$."),
    ("Core", "Avg Fare (selected)",
     "IF ( SELECTEDVALUE ( 'Fare Basis'[Basis], \"Real R$\" ) = \"Nominal R$\", [Avg Fare (nominal)], [Avg Fare (real)] )",
     "R$ #,0", "Average fare in the basis chosen with the Fare basis slicer."),
    ("Core", "Seat Share", "DIVIDE ( [Seats], CALCULATE ( [Seats], ALLSELECTED () ) )", "0.0%", "Share of seats in the current selection."),
    ("YoY", "Avg Fare (real) PY",
     "VAR y = MAX ( dim_date[year] )\nRETURN\n    CALCULATE ( [Avg Fare (real)], REMOVEFILTERS ( dim_date ), dim_date[year] = y - 1, VALUES ( dim_date[month] ) )",
     "R$ #,0", "Same months of the previous year."),
    ("YoY", "Avg Fare (real) YoY %",
     "DIVIDE ( [Avg Fare (real)] - [Avg Fare (real) PY], [Avg Fare (real) PY] )", "+0.0%;-0.0%;0.0%", "Real change vs the same months a year earlier."),
    ("YoY", "YoY Color",
     "VAR v = [Avg Fare (real) YoY %]\nRETURN IF ( ISBLANK ( v ), \"" + TEXT2 + "\", IF ( v > 0, \"" + CORAL + "\", \"" + GREEN + "\" ) )",
     None, "Coral when fares rose, green when they fell."),
    ("YoY", "Avg Fare (real) vs 2011 %",
     "VAR base = CALCULATE ( [Avg Fare (real)], REMOVEFILTERS ( dim_date ), dim_date[year] = 2011 )\nRETURN DIVIDE ( [Avg Fare (real)] - base, base )",
     "+0%;-0%;0%", "Real change vs 2011."),
    ("Distance", "Seat-km", "SUMX ( fact_fares, fact_fares[seats] * RELATED ( dim_route[distance_km] ) )", "#,0", "Seats x great-circle distance."),
    ("Distance", "Avg Distance (km)", "DIVIDE ( [Seat-km], [Seats] )", "#,0\\ \\k\\m", "Seat-weighted average trip distance."),
    ("Distance", "Real BRL per km", "DIVIDE ( [Revenue (real)], [Seat-km] )", "R$ 0.00", "Real revenue per seat-km."),
    ("Distance", "Long-haul Share", "DIVIDE ( CALCULATE ( [Seats], dim_route[distance_km] >= 1500 ), [Seats] )", "0%", "Seats on routes of 1,500 km or more."),
    ("Distance", "N/NE Share", "DIVIDE ( CALCULATE ( [Seats], dim_route[touches_n_ne] = TRUE () ), [Seats] )", "0%", "Seats on routes touching the North or Northeast."),
    ("Airlines", "Airline Share", "DIVIDE ( [Seats], CALCULATE ( [Seats], REMOVEFILTERS ( dim_airline ) ) )", "0.0%", "Share of seats among all airlines."),
    ("Airlines", "HHI", "SUMX ( VALUES ( dim_airline[airline_key] ), ( [Airline Share] * 100 ) ^ 2 )", "#,0", "Herfindahl-Hirschman index (0-10,000)."),
    ("Airlines", "Active Airlines", "DISTINCTCOUNT ( fact_fares[airline_key] )", "0", "Airlines with any seats sold."),
    ("Airlines", "Airport Pairs", "COUNTROWS ( SUMMARIZE ( fact_fares, dim_route[pair_key] ) )", "#,0", "City pairs with seats sold (both directions combined)."),
    ("Airlines", "LATAM Share", "CALCULATE ( [Airline Share], dim_airline[group] = \"LATAM\" )", "0%", "LATAM's share of seats."),
    ("Airports", "Seats (by destination)",
     "CALCULATE ( [Seats], USERELATIONSHIP ( fact_fares[destination], dim_airport[airport_key] ) )", "#,0", "Seats counted by destination airport."),
    ("Analysis", "PI Avg Fare Index", "AVERAGE ( an_price_index[avg_fare_index] )", "0.0", "Average real fare, 2011 = 100."),
    ("Analysis", "PI Same-route Index", "AVERAGE ( an_price_index[same_route_index] )", "0.0", "Chained same-route price index, 2011 = 100."),
    ("Analysis", "PI Fare at 1000 km", "AVERAGE ( an_price_index[fare_at_1000km_real] )", "R$ #,0", "Real fare of a 1,000 km trip (log-log fit)."),
    ("Analysis", "PI Avg Fare (real)", "AVERAGE ( an_price_index[avg_fare_real] )", "R$ #,0", "Average real fare (analysis table)."),
    ("Analysis", "Same-route Index 2025",
     "CALCULATE ( [PI Same-route Index], an_price_index[year] = 2025 )", "0.0", "Same-route index in 2025 (2011 = 100)."),
    ("Analysis", "DB Seat Share", "AVERAGE ( an_distance_band[seat_share] )", "0%", "Seat share of the distance band."),
    ("Analysis", "SS Contribution", "SUM ( an_shift_share[brl_real] )", "+R$ #,0;-R$ #,0;R$ 0", "Contribution to the change in average real fare."),
    ("Analysis", "Seats Sold Index",
     "CALCULATE ( AVERAGE ( an_purchase_month[seats_sold_index] ), an_purchase_month[covid_year] = FALSE (), an_purchase_month[complete_year] = TRUE () )",
     "0", "Seats sold in the purchase month, year average = 100."),
    ("Analysis", "Fare Index (same route)",
     "CALCULATE ( AVERAGE ( an_purchase_month[same_route_fare_index] ), an_purchase_month[covid_year] = FALSE (), an_purchase_month[complete_year] = TRUE () )",
     "0", "Same-route fare in the purchase month, year average = 100."),
    ("Analysis", "PM Fare Index", "AVERAGE ( an_purchase_month[same_route_fare_index] )", "0", "Same-route fare index for one year and month."),
    ("Analysis", "Fuel Fare Index", "AVERAGE ( an_fuel_monthly[fare_same_route_idx] )", "0", "Same-route real fare vs the same month of 2019."),
    ("Analysis", "Fuel QAV Index", "AVERAGE ( an_fuel_monthly[qav_real_idx] )", "0", "Real ANP QAV jet fuel price vs the same month of 2019."),
    ("Analysis", "Fuel USGC Index", "AVERAGE ( an_fuel_monthly[usgc_real_idx] )", "0", "Import-parity jet fuel proxy vs the same month of 2019."),
    ("Analysis", "Market HHI", "AVERAGE ( an_market[hhi] )", "#,0", "HHI from the analysis table."),
    ("Titles", "Route Title",
     "\"Route \" & SELECTEDVALUE ( dim_route[pair_key], \"(several)\" ) & \"  ·  \" & FORMAT ( [Avg Distance (km)], \"#,0\" ) & \" km\"",
     None, "Heading for the route detail page."),
]


def tmdl_name(s: str) -> str:
    return s if s.replace("_", "").isalnum() else "'" + s.replace("'", "''") + "'"


def build_model():
    defn = MODEL / "definition"
    if MODEL.exists():
        shutil.rmtree(MODEL)
    (defn / "tables").mkdir(parents=True)
    write_json(MODEL / "definition.pbism", {
        "$schema": SCHEMA + "item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.2", "settings": {"qnaEnabled": False}})
    (MODEL / ".platform").write_text(json.dumps({
        "$schema": SCHEMA + "gitIntegration/platformProperties/2.1.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": "BrazilAirfare"},
        "config": {"version": "2.0", "logicalId": str(uuid.UUID(hexid("model", n=32)))}},
        indent=2), encoding="utf-8")
    (defn / "database.tmdl").write_text(
        "database " + str(uuid.UUID(hexid("db", n=32))) + "\n\tcompatibilityLevel: 1601\n",
        encoding="utf-8")
    folder = str(DATA_DIR).rstrip("\\/") + "\\"
    (defn / "expressions.tmdl").write_text(
        f'expression DataFolder = "{folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        "\tannotation PBI_ResultType = Text\n", encoding="utf-8")

    tables = []
    for path in sorted(DATA_DIR.glob("*.parquet")):
        name = path.stem
        tables.append(name)
        schema = pq.read_schema(path)
        hidden = HIDDEN.get(name, set())
        lines = [f"table {name}", ""]
        mtypes = []
        for f in schema:
            if f.name.startswith("__"):
                continue
            dtype, mtype = M_TYPES[str(f.type)]
            mtypes.append(f'{{"{f.name}", {mtype}}}')
            lines.append(f"\tcolumn {tmdl_name(f.name)}")
            lines.append(f"\t\tdataType: {dtype}")
            if hidden == "*" or f.name in hidden:
                lines.append("\t\tisHidden")
            if dtype == "dateTime":
                lines.append("\t\tformatString: yyyy-mm-dd")
            if dtype in ("int64", "double") and name != "fact_fares":
                lines.append("\t\tsummarizeBy: none")
            elif dtype in ("int64", "double"):
                lines.append("\t\tsummarizeBy: sum")
            else:
                lines.append("\t\tsummarizeBy: none")
            if (name, f.name) in DATA_CATEGORY:
                lines.append(f"\t\tdataCategory: {DATA_CATEGORY[(name, f.name)]}")
            lines.append(f"\t\tsourceColumn: {f.name}")
            if (name, f.name) in SORT_BY:
                lines.append(f"\t\tsortByColumn: {SORT_BY[(name, f.name)]}")
            lines.append("")
        lines += [
            f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet",
            f'\t\t\t\t    Source = Parquet.Document(File.Contents(DataFolder & "{name}.parquet")),',
            f"\t\t\t\t    Typed = Table.TransformColumnTypes(Source, {{{', '.join(mtypes)}}})",
            "\t\t\t\tin", "\t\t\t\t    Typed", ""]
        (defn / "tables" / f"{name}.tmdl").write_text("\n".join(lines), encoding="utf-8")

    # Disconnected slicer table for the nominal / real switch.
    tables.append("Fare Basis")
    (defn / "tables" / "Fare Basis.tmdl").write_text("\n".join([
        "table 'Fare Basis'", "",
        "\tcolumn Basis", "\t\tdataType: string", "\t\tsummarizeBy: none",
        "\t\tsourceColumn: [Basis]", "\t\tsortByColumn: 'Basis Order'", "",
        "\tcolumn 'Basis Order'", "\t\tdataType: int64", "\t\tisHidden", "\t\tsummarizeBy: none",
        "\t\tsourceColumn: [Basis Order]", "",
        "\tpartition 'Fare Basis' = calculated", "\t\tmode: import", "\t\tsource =",
        '\t\t\t\tDATATABLE ( "Basis", STRING, "Basis Order", INTEGER, { { "Real R$", 1 }, { "Nominal R$", 2 } } )',
        ""]), encoding="utf-8")

    # Measures table.
    tables.insert(0, "_Measures")
    lines = ["table _Measures", ""]
    for folder_, mname, dax, fmt, desc in MEASURES:
        lines.append(f"\t/// {desc}")
        if "\n" in dax:
            body = "\n".join("\t\t\t" + ln for ln in dax.split("\n"))
            lines.append(f"\tmeasure {tmdl_name(mname)} = ```\n{body}\n\t\t\t```")
        else:
            lines.append(f"\tmeasure {tmdl_name(mname)} = {dax}")
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        lines.append(f"\t\tdisplayFolder: {folder_}")
        lines.append("")
    lines += ["\tcolumn Dummy", "\t\tdataType: int64", "\t\tisHidden", "\t\tsummarizeBy: none",
              "\t\tsourceColumn: [Dummy]", "",
              "\tpartition _Measures = calculated", "\t\tmode: import",
              '\t\tsource = ROW ( "Dummy", 0 )', ""]
    (defn / "tables" / "_Measures.tmdl").write_text("\n".join(lines), encoding="utf-8")

    rels = [
        ("fact_date", "fact_fares.date", "dim_date.date", True),
        ("fact_route", "fact_fares.route_key", "dim_route.route_key", True),
        ("fact_airline", "fact_fares.airline_key", "dim_airline.airline_key", True),
        ("fact_origin", "fact_fares.origin", "dim_airport.airport_key", True),
        ("fact_destination", "fact_fares.destination", "dim_airport.airport_key", False),
    ]
    out = []
    for rname, frm, to, active in rels:
        out.append(f"relationship {rname}")
        if not active:
            out.append("\tisActive: false")
        out += [f"\tfromColumn: {frm}", f"\ttoColumn: {to}", ""]
    (defn / "relationships.tmdl").write_text("\n".join(out), encoding="utf-8")

    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tsourceQueryCulture: en-US", "\tdataAccessOptions", "\t\tlegacyRedirects",
             "\t\treturnErrorValuesAsNull", "",
             "annotation __PBI_TimeIntelligenceEnabled = 0", ""]
    model += [f"ref table {tmdl_name(t)}" for t in tables]
    (defn / "model.tmdl").write_text("\n".join(model) + "\n", encoding="utf-8")
    return tables


# ==========================================================================
# PBIR helpers
# ==========================================================================
class Clr(str):
    """A hex colour, encoded as a solid fill."""


def enc(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return f"{v}L"
    if isinstance(v, float):
        s = f"{v:g}"
        return (s if "e" not in s else f"{v:f}") + "D"
    return "'" + str(v).replace("'", "''") + "'"


def lit(v):
    return {"expr": {"Literal": {"Value": enc(v)}}}


def fill(hexv):
    return {"solid": {"color": {"expr": {"Literal": {"Value": f"'{hexv}'"}}}}}


def P(**kw):
    """Formatting properties: Clr -> solid fill, dict -> as-is, else literal."""
    out = {}
    for k, v in kw.items():
        if isinstance(v, Clr):
            out[k] = fill(v)
        elif isinstance(v, dict):
            out[k] = v
        else:
            out[k] = lit(v)
    return out


def entry(selector=None, **kw):
    e = {"properties": P(**kw)}
    if selector is not None:
        e["selector"] = selector
    return e


DEFAULT = {"id": "default"}


def meas(name, table="_Measures"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def column(table, name):
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def avg_of(table, name):
    return {"Aggregation": {"Expression": column(table, name), "Function": 1}}


def qref(field):
    if "Aggregation" in field:
        q, n = qref(field["Aggregation"]["Expression"])
        return f"Avg({q})", f"Average of {n}"
    k = "Measure" if "Measure" in field else "Column"
    f = field[k]
    return f"{f['Expression']['SourceRef']['Entity']}.{f['Property']}", f["Property"]


def proj(field, display=None):
    q, n = qref(field)
    p = {"field": field, "queryRef": q, "nativeQueryRef": n}
    if display:
        p["displayName"] = display
    return p


def roles(**kw):
    return {"queryState": {k: {"projections": [proj(*x) if isinstance(x, tuple) else proj(x) for x in v]}
                           for k, v in kw.items()}}


def series_sel(field):
    return {"metadata": qref(field)[0]}


def value_sel(field, value):
    """Selector for one value of a Series column (per-category colour)."""
    lv = {"Literal": {"Value": enc(value)}}
    return {"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": field, "Right": lv}}}]}


def filt(field, cond_builder, ftype="Categorical"):
    t, c = field["Column"]["Expression"]["SourceRef"]["Entity"], field["Column"]["Property"]
    src = {"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": c}}
    cond = cond_builder(src)
    return {"name": "Filter" + hexid("flt", t, c, json.dumps(cond), n=24),
            "field": field, "type": ftype,
            "filter": {"Version": 2, "From": [{"Name": "f", "Entity": t, "Type": 0}],
                       "Where": [{"Condition": cond}]},
            "howCreated": "User"}


def _vals(values):
    return [[{"Literal": {"Value": enc(v)}}] for v in values]


def f_in(field, *values):
    return filt(field, lambda s: {"In": {"Expressions": [s], "Values": _vals(values)}})


def f_not_in(field, *values):
    return filt(field, lambda s: {"Not": {"Expression": {"In": {"Expressions": [s], "Values": _vals(values)}}}},
                "Advanced")


def f_gte(field, value):
    return filt(field, lambda s: {"Comparison": {"ComparisonKind": 2, "Left": s,
                                                 "Right": {"Literal": {"Value": enc(value)}}}}, "Advanced")


def f_topn(field, n, order_table, order_col):
    t, c = field["Column"]["Expression"]["SourceRef"]["Entity"], field["Column"]["Property"]
    return {
        "name": "Filter" + hexid("topn", t, c, n, n=24), "field": field, "type": "TopN",
        "filter": {"Version": 2, "From": [
            {"Name": "subquery", "Expression": {"Subquery": {"Query": {
                "Version": 2, "From": [{"Name": "t", "Entity": t, "Type": 0},
                                       {"Name": "o", "Entity": order_table, "Type": 0}],
                "Select": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": c}, "Name": "field"}],
                "OrderBy": [{"Direction": 2, "Expression": {"Aggregation": {
                    "Expression": {"Column": {"Expression": {"SourceRef": {"Source": "o"}}, "Property": order_col}},
                    "Function": 0}}}],
                "Top": n}}}, "Type": 2},
            {"Name": "f", "Entity": t, "Type": 0}],
            "Where": [{"Condition": {"In": {"Expressions": [
                {"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": c}}],
                "Table": {"SourceRef": {"Source": "subquery"}}}}}]},
        "howCreated": "User"}


def chrome(title=None, subtitle=None, card=True, pad=(10, 8, 12, 12)):
    vco = {"padding": [entry(top=float(pad[0]), bottom=float(pad[1]), left=float(pad[2]), right=float(pad[3]))]}
    if card:
        vco["background"] = [entry(show=True, color=Clr(CARD), transparency=0.0)]
        vco["border"] = [entry(show=True, color=Clr(EDGE), radius=10.0, width=1.0)]
    else:
        vco["background"] = [entry(show=False)]
        vco["border"] = [entry(show=False)]
    vco["dropShadow"] = [entry(show=False)]
    if title:
        vco["title"] = [entry(show=True, text=title, fontColor=Clr(TEXT), fontSize=12.0,
                              fontFamily="Segoe UI Semibold", alignment="left")]
        if subtitle:
            vco["subTitle"] = [entry(show=True, text=subtitle, fontColor=Clr(TEXT2), fontSize=9.0,
                                     fontFamily="Segoe UI", alignment="left")]
        else:
            vco["subTitle"] = [entry(show=False)]
    else:
        vco["title"] = [entry(show=False)]
    vco["visualHeader"] = [entry(show=card)]
    return vco


def axes(cat_title=None, val_title=None, cat_type=None, vstart=None, vend=None, cat_grid=True, years=False):
    cat = dict(labelColor=Clr(TEXT2), fontSize=9.0, showAxisTitle=bool(cat_title))
    if cat_grid:
        cat["gridlineShow"] = False
    if cat_title:
        cat.update(titleText=cat_title, titleColor=Clr(TEXT3), titleFontSize=9.0)
    if cat_type:
        cat["axisType"] = cat_type
    val = dict(labelColor=Clr(TEXT2), fontSize=9.0, gridlineShow=True, gridlineColor=Clr(EDGE),
               gridlineStyle="dotted", showAxisTitle=bool(val_title), labelDisplayUnits=1.0)
    if cat_type == "Scalar" or cat_title:
        cat["labelDisplayUnits"] = 1.0
    if years:
        cat.update(start=2011.0, end=2026.0)
    if val_title:
        val.update(titleText=val_title, titleColor=Clr(TEXT3), titleFontSize=9.0)
    if vstart is not None:
        val["start"] = float(vstart)
    if vend is not None:
        val["end"] = float(vend)
    return {"categoryAxis": [entry(**cat)], "valueAxis": [entry(**val)]}


def legend(show=True, pos="Top"):
    return {"legend": [entry(show=show, position=pos, labelColor=Clr(TEXT2), fontSize=9.0)]}


def refline(value, name, color=TEXT3):
    return {"y1AxisReferenceLine": [entry(
        {"id": "1"}, show=True, displayName=name, value=float(value), lineColor=Clr(color),
        style="dashed", width=1.0, transparency=20.0, position="back",
        dataLabelShow=True, dataLabelText="Name", dataLabelColor=Clr(color),
        dataLabelHorizontalPosition="right", dataLabelVerticalPosition="above")]}


def series_styles(fields_colors, width=2.5, markers=False):
    dp = [entry(series_sel(f), fill=Clr(c)) for f, c in fields_colors]
    ls = [entry(strokeWidth=float(width), showMarker=markers, markerSize=4.0, lineChartType="linear")]
    return {"dataPoint": dp, "lineStyles": ls}


def merge(*dicts):
    out = {}
    for d in dicts:
        for k, v in d.items():
            out.setdefault(k, []).extend(v)
    return out


# ==========================================================================
# Pages
# ==========================================================================
class Page:
    def __init__(self, key, display, hidden=False):
        self.key, self.display, self.hidden = key, display, hidden
        self.name = hexid("page", key)
        self.visuals, self.interactions, self.binding, self.filters = [], [], None, []
        self.z = 1000

    def add(self, key, vtype, x, y, w, h, query=None, objects=None, vco=None,
            filters=None, sort=None, extra=None, how=None):
        name = hexid(self.key, key)
        visual = {"visualType": vtype}
        if query:
            visual["query"] = query
            if sort:
                field, direction = sort
                visual["query"]["sortDefinition"] = {"sort": [{"field": field, "direction": direction}],
                                                     "isDefaultSort": False}
        if objects:
            visual["objects"] = objects
        if vco:
            visual["visualContainerObjects"] = vco
        if extra:
            visual.update(extra)
        v = {"$schema": VISUAL_SCHEMA, "name": name,
             "position": {"x": round(x, 2), "y": y, "z": self.z, "height": h, "width": round(w, 2),
                          "tabOrder": self.z},
             "visual": visual}
        if filters:
            v["filterConfig"] = {"filters": filters}
        if how:
            v["howCreated"] = how
        self.z += 1000
        self.visuals.append(v)
        return name

    def no_filter(self, source, *targets):
        for t in targets:
            self.interactions.append({"source": source, "target": t, "type": "NoFilter"})

    def json(self):
        p = {"$schema": PAGE_SCHEMA, "name": self.name, "displayName": self.display,
             "displayOption": "FitToPage", "height": H, "width": W,
             "objects": {
                 "background": [entry(color=Clr(CANVAS), transparency=0.0)],
                 "outspace": [entry(color=Clr(WALL), transparency=0.0)],
                 "outspacePane": [entry(backgroundColor=Clr("#0A2148"), foregroundColor=Clr(TEXT),
                                        border=True, borderColor=Clr(EDGE), checkboxAndApplyColor=Clr(GREEN),
                                        inputBoxColor=Clr(CARD), titleSize=12.0)],
                 "filterCard": [entry({"id": "Applied"}, backgroundColor=Clr("#12305F"), foregroundColor=Clr(TEXT),
                                      border=True, borderColor=Clr(EDGE), inputBoxColor=Clr(CARD)),
                                entry({"id": "Available"}, backgroundColor=Clr(CARD), foregroundColor=Clr(TEXT),
                                      border=True, borderColor=Clr(EDGE), inputBoxColor=Clr(CARD))]}}
        if self.filters:
            p["filterConfig"] = {"filters": self.filters}
        if self.binding:
            p["pageBinding"] = self.binding
        if self.hidden:
            p["visibility"] = "HiddenInViewMode"
        if self.interactions:
            p["visualInteractions"] = self.interactions
        return p


def textbox(page, key, x, y, w, h, paragraphs, card=False):
    paras = []
    for para in paragraphs:
        runs = []
        for text, size, color, bold in para:
            style = {"fontFamily": "Segoe UI Semibold" if bold else "Segoe UI",
                     "fontSize": f"{size}pt", "color": color}
            if bold:
                style["fontWeight"] = "bold"
            runs.append({"value": text, "textStyle": style})
        paras.append({"textRuns": runs, "horizontalTextAlignment": "left"})
    pad = (14, 12, 16, 16) if card else (0, 0, 0, 0)
    return page.add(key, "textbox", x, y, w, h,
                    objects={"general": [{"properties": {"paragraphs": paras}}]},
                    vco=chrome(card=card, pad=pad))


def shape(page, key, x, y, w, h, color):
    return page.add(key, "shape", x, y, w, h, objects={
        "shape": [entry(DEFAULT, tileShape="rectangle")],
        "fill": [entry(DEFAULT, show=True, fillColor=Clr(color), transparency=0.0)],
        "outline": [entry(DEFAULT, show=False)]},
        vco={"background": [entry(show=False)], "border": [entry(show=False)],
             "padding": [entry(top=0.0, bottom=0.0, left=0.0, right=0.0)],
             "title": [entry(show=False)], "visualHeader": [entry(show=False)],
             "dropShadow": [entry(show=False)]})


def header(page, title, subtitle):
    textbox(page, "title", X0, 12, CW, 40, [[(title, 19, TEXT, True)]])
    textbox(page, "subtitle", X0, 50, CW, 32, [[(subtitle, 10, TEXT2, False)]])


def kpi(page, key, x, y, w, measure, label, accent, h=88, color_measure=None):
    value = dict(fontSize=22.0, fontFamily="Segoe UI Semibold", horizontalAlignment="left", labelDisplayUnits=1.0)
    if color_measure:
        value["fontColor"] = {"solid": {"color": {"expr": meas(color_measure)}}}
    else:
        value["fontColor"] = Clr(TEXT)
    return page.add(key, "cardVisual", x, y, w, h, query=roles(Data=[meas(measure)]), objects={
        "value": [entry(DEFAULT, **value)],
        "label": [entry(DEFAULT, show=True, text=label, fontColor=Clr(TEXT2), fontSize=10.0,
                        horizontalAlignment="left")],
        "accentBar": [entry(DEFAULT, show=True, position="Left", color=Clr(accent), width=4.0)],
        "outline": [entry(DEFAULT, show=False)],
        "padding": [entry(DEFAULT, paddingUniform=8.0)],
        "layout": [entry(DEFAULT, paddingUniform=0.0)],
    }, vco=chrome(pad=(8, 8, 8, 8)))


def slicer(page, key, x, y, w, h, field, title, mode="Dropdown", default=None, sync=None, single=True):
    objects = {
        "data": [entry(mode=mode)],
        "header": [entry(show=True, text=title, fontColor=Clr(TEXT2), textSize=9.0)],
        "items": [entry(fontColor=Clr(TEXT), background=Clr(CARD), textSize=10.0)],
        "selection": [entry(singleSelect=single, selectAllCheckboxEnabled=not single, strictSingleSelect=single)],
    }
    if default is not None:
        t, c = field["Column"]["Expression"]["SourceRef"]["Entity"], field["Column"]["Property"]
        objects["general"] = [{"properties": {"filter": {"filter": {
            "Version": 2, "From": [{"Name": "s", "Entity": t, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": c}}],
                "Values": [[{"Literal": {"Value": enc(default)}}]]}}}]}}}}]
    extra = {"syncGroup": {"groupName": sync, "fieldChanges": True, "filterChanges": True}} if sync else None
    return page.add(key, "slicer", x, y, w, h, query=roles(Values=[field]), objects=objects,
                    vco=chrome(card=False, pad=(4, 4, 4, 4)), extra=extra)


PAGE_ORDER = ["overview", "why", "when", "airlines", "routes", "fuel", "method"]


def sidebar(page):
    shape(page, "sb_bg", 0, 0, SIDEBAR_W, H, WALL)
    textbox(page, "sb_brand", 16, 14, 180, 58, [
        [("BRASIL  ·  ANAC", 8, GREEN, True)],
        [("Domestic Airfare", 16, TEXT, True)]])
    shape(page, "sb_g", 16, 74, 56, 4, FLAG_GREEN)
    shape(page, "sb_y", 72, 74, 56, 4, FLAG_YELLOW)
    shape(page, "sb_b", 128, 74, 64, 4, FLAG_BLUE)
    page.add("sb_nav", "pageNavigator", 8, 92, 192, 300, objects={
        "layout": [entry(orientation=1.0, cellPadding=4)],
        "pages": [entry(showHiddenPages=False, showTooltipPages=False)],
        "shape": [entry(tileShape="rectangleRounded", rectangleRoundedCurve=6)],
        "text": [entry(DEFAULT, show=True, fontColor=Clr(TEXT2), fontSize=11.0, fontFamily="Segoe UI",
                       horizontalAlignment="left", leftMargin=14),
                 entry({"id": "hover"}, fontColor=Clr(TEXT)),
                 entry({"id": "selected"}, fontColor=Clr(TEXT), bold=True)],
        "fill": [entry(DEFAULT, show=True, fillColor=Clr(WALL), transparency=0.0),
                 entry({"id": "hover"}, show=True, fillColor=Clr(CARD), transparency=0.0),
                 entry({"id": "selected"}, show=True, fillColor=Clr("#12305F"), transparency=0.0)],
        "accentBar": [entry(DEFAULT, show=False),
                      entry({"id": "selected"}, show=True, position="Left", color=Clr(GREEN), width=4.0)],
        "outline": [entry(DEFAULT, show=False)],
    }, vco=chrome(card=False, pad=(0, 0, 0, 0)), how="InsertVisualButton")
    year = slicer(page, "sb_year", 12, 404, 184, 80, column("dim_date", "year"),
                  "Year  (cards, map, table)", default=2025, sync="year")
    basis = slicer(page, "sb_basis", 12, 492, 184, 80, column("Fare Basis", "Basis"),
                   "Fare basis", default="Real R$", sync="basis")
    textbox(page, "sb_note", 16, 588, 180, 120, [
        [("Seats = seats sold at published adult fares (one-way legs), not passengers. "
          "Month = purchase month. Real = IPCA-adjusted, Aug-2026 R$. 2026 = Jan–Aug.", 7.5, TEXT3, False)],
        [("Sources: ANAC, IBGE/BCB, ANP, FRED, OurAirports.", 7.5, TEXT3, False)]])
    return year, basis


def card_w(n):
    return (CW - GAP * (n - 1)) / n


def build_pages():
    pages = {}
    year_f, date_f = column("dim_date", "year"), column("dim_date", "date")
    pi_year = column("an_price_index", "year")
    grp = column("dim_airline", "group")
    groups = ["LATAM", "GOL", "Azul", "Avianca Brasil", "VOEPASS", "Others"]
    cw4, cw2 = card_w(4), card_w(2)
    kx = [X0 + i * (cw4 + GAP) for i in range(4)]

    # ---------------------------------------------------------------- 1 Overview
    p = Page("overview", "Overview")
    year, basis = sidebar(p)
    header(p, "Same routes, same real fares as 2011",
           "The average real fare is up 8% since 2011 only because Brazilians now fly longer trips. "
           "Like-for-like prices are flat. Switch year and fare basis on the left.")
    kpi(p, "k1", kx[0], 88, cw4, "Avg Fare (selected)", "Average fare", GREEN)
    kpi(p, "k2", kx[1], 88, cw4, "Avg Fare (real) YoY %", "Real change vs previous year", YELLOW,
        color_measure="YoY Color")
    kpi(p, "k3", kx[2], 88, cw4, "Same-route Index 2025", "Same-route index, 2025", GREEN)
    kpi(p, "k4", kx[3], 88, cw4, "Avg Distance (km)", "Average trip distance", BLUE)
    a, s = meas("PI Avg Fare Index"), meas("PI Same-route Index")
    p.add("hero", "lineChart", X0, 192, 620, 512,
          query=roles(Category=[pi_year], Y=[(a, "Average fare (all trips)"), (s, "Same routes (like-for-like)")]),
          objects=merge(axes(cat_type="Categorical", val_title="Index, 2011 = 100", vstart=70, vend=125),
                        legend(), series_styles([(a, BLUE), (s, GREEN)], width=3, markers=True),
                        refline(100, "2011 level")),
          vco=chrome("Average fare vs like-for-like price · real, 2011 = 100",
                     "The gap between the lines is the route-mix effect: longer trips, not higher prices"))
    sel = meas("Avg Fare (selected)")
    t1 = p.add("trend", "lineChart", X0 + 636, 192, 396, 248,
               query=roles(Category=[date_f], Y=[(sel, "Average fare")]),
               objects=merge(axes(cat_type="Scalar", val_title="R$ per seat"), legend(False),
                             series_styles([(sel, GREEN)], width=1.8)),
               vco=chrome("Monthly average fare", "By purchase month · selected fare basis"))
    nom, real = meas("Avg Fare (nominal)"), meas("Avg Fare (real)")
    t2 = p.add("infl", "lineChart", X0 + 636, 456, 396, 248,
               query=roles(Category=[year_f], Y=[(nom, "Nominal R$"), (real, "Real (Aug-2026 R$)")]),
               objects=merge(axes(cat_type="Scalar", val_title="R$ per seat", years=True), legend(),
                             series_styles([(nom, BLUE), (real, GREEN)], width=2.5, markers=True)),
               vco=chrome("Inflation explains the nominal rise", "Average fare per year, nominal vs real"))
    p.no_filter(year, t1, t2)
    pages[p.key] = p

    # ---------------------------------------------------------------- 2 Why fares rose
    p = Page("why", "Why fares rose")
    year, basis = sidebar(p)
    header(p, "Trips got 26% longer — at a fixed distance, prices barely moved",
           "2011 → 2025: the average real fare rose R$50. Longer routes added R$74; "
           "prices at the same distance fell R$9 (interaction −R$15).")
    kpi(p, "k1", kx[0], 88, cw4, "Avg Distance (km)", "Average trip distance", BLUE)
    kpi(p, "k2", kx[1], 88, cw4, "Long-haul Share", "Seats on 1,500 km+ routes", YELLOW)
    kpi(p, "k3", kx[2], 88, cw4, "Real BRL per km", "Real fare per km", GREEN)
    comp = slicer(p, "comp", kx[3], 88, cw4, 88, column("an_shift_share", "comparison"),
                  "Waterfall comparison", default="2011 → 2025")
    ss = meas("SS Contribution")
    p.add("wf", "waterfallChart", X0, 192, cw2, 248,
          query=roles(Category=[column("an_shift_share", "component")], Y=[(ss, "Change in average real fare")]),
          objects=merge(axes(cat_grid=False), legend(False),
                        {"sentimentColors": [entry(increaseFill=Clr(YELLOW), decreaseFill=Clr(GREEN),
                                                   totalFill=Clr(BLUE))],
                         "labels": [entry(show=True, color=Clr(TEXT), fontSize=9.0)]}),
          vco=chrome("What moved the average fare (real R$)", "Route mix vs price at the same distance"),
          filters=[f_not_in(column("an_shift_share", "component"), "Total change")],
          sort=(column("an_shift_share", "component"), "Ascending"))
    band = column("an_distance_band", "distance_band")
    bands = ["< 500 km", "500–1,000 km", "1,000–1,500 km", "1,500–2,500 km", "2,500+ km"]
    b = p.add("bands", "hundredPercentStackedColumnChart", X0 + cw2 + GAP, 192, cw2, 248,
              query=roles(Category=[column("an_distance_band", "year")], Series=[band],
                          Y=[(meas("DB Seat Share"), "Seat share")]),
              objects=merge(axes(cat_type="Categorical"), legend(),
                            {"dataPoint": [entry(value_sel(band, bb), fill=Clr(c)) for bb, c in zip(bands, BAND_COLORS)]}),
              vco=chrome("Seat share by trip distance", "Short trips gave way to long ones"))
    f1000, avg = meas("PI Fare at 1000 km"), meas("PI Avg Fare (real)")
    f = p.add("fixed", "lineChart", X0, 456, cw2, 248,
              query=roles(Category=[pi_year], Y=[(f1000, "Fare of a 1,000 km trip"), (avg, "Average fare")]),
              objects=merge(axes(cat_type="Categorical", val_title="Real R$"), legend(),
                            series_styles([(f1000, GREEN), (avg, BLUE)], width=2.5, markers=True)),
              vco=chrome("At a fixed distance, the real fare is flat", "Real R$ (Aug-2026)"))
    sc = p.add("scatter", "scatterChart", X0 + cw2 + GAP, 456, cw2, 248,
               query=roles(Category=[column("dim_route", "pair_key")], X=[(meas("Avg Distance (km)"), "Distance")],
                           Y=[(meas("Avg Fare (real)"), "Average real fare")], Size=[(meas("Seats"), "Seats sold")]),
               objects=merge(axes(cat_title="Distance (km)", val_title="Real R$"), legend(False),
                             {"dataPoint": [entry(defaultColor=Clr(GREEN))],
                              "markers": [entry(transparency=35.0)]}),
               vco=chrome("Top 150 city pairs: fare vs distance", "Selected year · bubble size = seats sold"),
               filters=[f_topn(column("dim_route", "pair_key"), 150, "fact_fares", "seats")])
    p.no_filter(comp, sc, b, f)
    pages[p.key] = p

    # ---------------------------------------------------------------- 3 When people buy
    p = Page("when", "When people buy")
    sidebar(p)
    header(p, "Busy buying months are cheaper; December is the dearest",
           "Month = when the ticket was SOLD, not flown. Index: each year's average = 100 "
           "(averaged over 2011–19 and 2022–25; COVID years excluded).")
    mn = column("an_purchase_month", "month_name")
    seats_i, fare_i = meas("Seats Sold Index"), meas("Fare Index (same route)")
    p.add("combo", "lineClusteredColumnComboChart", X0, 88, CW, 248,
          query=roles(Category=[mn], Y=[(seats_i, "Seats sold (index)")], Y2=[(fare_i, "Same-route fare (index)")]),
          objects=merge(axes(cat_type="Categorical"), legend(),
                        {"dataPoint": [entry(series_sel(seats_i), fill=Clr(BLUE)),
                                       entry(series_sel(fare_i), fill=Clr(GREEN))],
                         "lineStyles": [entry(strokeWidth=3.0, showMarker=True, markerSize=6.0)],
                         "labels": [entry(show=True, color=Clr(TEXT), fontSize=8.0),
                                    entry(series_sel(seats_i), show=False)]}),
          vco=chrome("Seats sold vs same-route fare, by purchase month",
                     "May: 2nd-busiest month and among the cheapest · December: fewest sales, highest fares"))
    pm = meas("PM Fare Index")
    ref = qref(pm)[0]

    def grad(stops):
        return {"solid": {"color": {"expr": {"FillRule": {
            "Input": {"SelectRef": {"ExpressionName": ref}},
            "FillRule": {"linearGradient3": {**stops,
                         "nullColoringStrategy": {"strategy": {"Literal": {"Value": "'noColor'"}}}}}}}}}}

    def stop(color, value=None):
        s = {"color": {"Literal": {"Value": f"'{color}'"}}}
        if value is not None:
            s["value"] = {"Literal": {"Value": f"{value}D"}}
        return s

    back = grad({"min": stop(BLUE), "mid": stop(CARD, 100), "max": stop(YELLOW)})
    fore = grad({"min": stop(TEXT, 80), "mid": stop(TEXT, 106), "max": stop(WALL, 107)})
    p.add("heat", "pivotTable", X0, 352, CW, 352,
          query=roles(Rows=[column("an_purchase_month", "year")], Columns=[mn], Values=[(pm, "Index")]),
          objects={
              "values": [entry(fontColorPrimary=Clr(TEXT), fontColorSecondary=Clr(TEXT),
                               backColorPrimary=Clr(CARD), backColorSecondary=Clr(CARD), fontSize=8.0),
                         {"properties": {"backColor": back, "fontColor": fore},
                          "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": ref}}],
              "columnHeaders": [entry(fontColor=Clr(TEXT2), backColor=Clr(CARD), fontSize=9.0,
                                      columnAdjustment="growToFit", autoSizeColumnWidth=True, alignment="Center")],
              "rowHeaders": [entry(fontColor=Clr(TEXT2), backColor=Clr(CARD), fontSize=9.0)],
              "grid": [entry(gridHorizontal=False, gridVertical=False, rowPadding=0.0, outlineColor=Clr(CARD))],
              "subTotals": [entry(rowSubtotals=False, columnSubtotals=False)],
          },
          vco={**chrome("Same-route fare index by year and purchase month",
                        "Blue = cheaper than that year's average · yellow = dearer"),
               "stylePreset": [entry(name="None")]})
    pages[p.key] = p

    # ---------------------------------------------------------------- 4 Airlines
    p = Page("airlines", "Airlines & competition")
    year, basis = sidebar(p)
    header(p, "Three airlines carry nearly every seat; LATAM grew from 27% to 44%",
           "Webjet merged into GOL (2012), TRIP into Azul (2013), Avianca Brasil exited (2019). "
           "An HHI above 2,500 means a highly concentrated market.")
    kpi(p, "k1", kx[0], 88, cw4, "HHI", "Market concentration (HHI)", YELLOW)
    kpi(p, "k2", kx[1], 88, cw4, "Active Airlines", "Airlines selling seats", BLUE)
    kpi(p, "k3", kx[2], 88, cw4, "LATAM Share", "LATAM seat share", CORAL)
    kpi(p, "k4", kx[3], 88, cw4, "Avg Fare (real)", "Average real fare", GREEN)
    area = p.add("share", "hundredPercentStackedAreaChart", X0, 192, 620, 512,
                 query=roles(Category=[year_f], Series=[grp], Y=[(meas("Seats"), "Seats sold")]),
                 objects=merge(axes(cat_type="Categorical"), legend(),
                               {"dataPoint": [entry(value_sel(grp, g), fill=Clr(AIRLINE_COLORS[g])) for g in groups]}),
                 vco=chrome("Seat share by airline group", "Seats sold at published adult fares, % of each year"))
    hhi = meas("Market HHI")
    p.add("hhi", "lineChart", X0 + 636, 192, 396, 248,
          query=roles(Category=[column("an_market", "year")], Y=[(hhi, "HHI")]),
          objects=merge(axes(cat_type="Scalar", vstart=0, vend=4000, years=True), legend(False),
                        series_styles([(hhi, YELLOW)], width=3, markers=True),
                        refline(2500, "Highly concentrated", CORAL)),
          vco=chrome("Market concentration (HHI)", "0 = perfect competition · 10,000 = monopoly"))
    fares = p.add("fares", "lineChart", X0 + 636, 456, 396, 248,
                  query=roles(Category=[year_f], Series=[grp], Y=[(meas("Avg Fare (real)"), "Average real fare")]),
                  objects=merge(axes(cat_type="Scalar", val_title="Real R$", years=True), legend(),
                                {"dataPoint": [entry(value_sel(grp, g), fill=Clr(AIRLINE_COLORS[g])) for g in groups[:3]],
                                 "lineStyles": [entry(strokeWidth=2.5, showMarker=False)]}),
                  vco=chrome("Average real fare by airline", "Not adjusted for route mix"),
                  filters=[f_in(column("dim_airline", "is_big_three"), True)])
    p.no_filter(year, area, fares)
    pages[p.key] = p

    # ---------------------------------------------------------------- 5 Routes
    p = Page("routes", "Route explorer")
    year, basis = sidebar(p)
    header(p, "Route explorer — where Brazil flies and what it costs",
           "Bubbles = origin airports sized by seats sold in the selected year. "
           "Right-click a city pair in the table → Drill through → Route detail.")
    slicer(p, "region", kx[0], 88, cw4, 88, column("dim_route", "origin_region"), "Origin region", single=False)
    slicer(p, "group", kx[1], 88, cw4, 88, grp, "Airline group", single=False)
    kpi(p, "k1", kx[2], 88, cw4, "Avg Fare (real)", "Average real fare · selection", GREEN)
    kpi(p, "k2", kx[3], 88, cw4, "Airport Pairs", "City pairs served · selection", BLUE)
    p.add("map", "azureMap", X0, 192, cw2, 512,
          query=roles(Category=[(column("dim_airport", "label"), "Airport")],
                      Y=[avg_of("dim_airport", "lat")], X=[avg_of("dim_airport", "lon")],
                      Size=[(meas("Seats"), "Seats sold")], Tooltips=[(meas("Avg Fare (real)"), "Average real fare")]),
          objects={"mapControls": [entry(defaultStyle="night", autoZoom=True, showLabels=True,
                                         showStylePicker=False, geocodingCulture="pt-BR")],
                   "bubbleLayer": [entry(show=True, sizeByValue=True, fillColor=Clr(GREEN),
                                         strokeColor=Clr(TEXT), bubbleStrokeWidth=1,
                                         minBubbleRadius=3, maxRadius=28)],
                   "dataPoint": [entry(fill=Clr(GREEN))],
                   "legend": [entry(show=False)]},
          vco=chrome("Origin airports", "Selected year and filters"))
    pair = column("dim_route", "pair_key")
    p.add("table", "tableEx", X0 + cw2 + GAP, 192, cw2, 512,
          query=roles(Values=[(pair, "City pair"), (meas("Seat Share"), "Seat share"),
                              (meas("Avg Fare (real)"), "Real fare"), (meas("Avg Fare (real) YoY %"), "YoY"),
                              (meas("Avg Distance (km)"), "Distance")]),
          sort=(meas("Seat Share"), "Descending"),
          objects={
              "values": [entry(fontColorPrimary=Clr(TEXT), fontColorSecondary=Clr(TEXT),
                               backColorPrimary=Clr(CARD), backColorSecondary=Clr(CARD_ALT), fontSize=9.0)],
              "columnHeaders": [entry(fontColor=Clr(TEXT2), backColor=Clr("#12305F"), fontSize=9.0, bold=True,
                                      columnAdjustment="growToFit", autoSizeColumnWidth=True)],
              "grid": [entry(gridHorizontal=False, gridVertical=False, rowPadding=3.0, outlineColor=Clr(EDGE))],
              "total": [entry(totals=False)]},
          vco={**chrome("City pairs (both directions)", "Sorted by seat share · selected year"),
               "stylePreset": [entry(name="None")]})
    pages[p.key] = p

    # ---------------------------------------------------------------- 6 Fuel
    p = Page("fuel", "Fuel shocks")
    sidebar(p)
    header(p, "Same fuel shock, different response: 2022 fares stayed high, 2026 fell back",
           "Index: same month of 2019 = 100, real terms. In March of both years fares jumped before "
           "Brazil's own jet-fuel price (ANP QAV) moved.")
    fy, fd, fm = (column("an_fuel_monthly", "year"), column("an_fuel_monthly", "date"),
                  column("an_fuel_monthly", "month_name"))
    fare_f, qav = meas("Fuel Fare Index"), meas("Fuel QAV Index")
    p.add("hero", "lineChart", X0, 88, CW, 316,
          query=roles(Category=[fd], Y=[(fare_f, "Same-route real fare"), (qav, "Jet fuel (ANP QAV, real)")]),
          objects=merge(axes(cat_type="Scalar", val_title="Index, same month of 2019 = 100"), legend(),
                        series_styles([(fare_f, GREEN), (qav, YELLOW)], width=2.2), refline(100, "2019 level")),
          vco=chrome("Same-route real fare vs real jet-fuel price, 2019 – 2026"),
          filters=[f_gte(fy, 2019)])
    for i, (yr, sub) in enumerate([(2022, "Fuel stayed high and so did fares (Apr–Dec 112–137)"),
                                   (2026, "Fuel as high as 2022 (Apr–May 175–196); fares fell back to 93–102")]):
        p.add(f"z{yr}", "lineChart", X0 + i * (cw2 + GAP), 420, cw2, 284,
              query=roles(Category=[fm], Y=[(fare_f, "Same-route real fare"), (qav, "Jet fuel (QAV)")]),
              objects=merge(axes(cat_type="Categorical", vstart=60, vend=220), legend(),
                            series_styles([(fare_f, GREEN), (qav, YELLOW)], width=2.5, markers=True),
                            refline(100, "2019 level")),
              vco=chrome(f"{yr}", sub), filters=[f_in(fy, yr)])
    pages[p.key] = p

    # ---------------------------------------------------------------- 7 Methodology
    p = Page("method", "Methodology")
    sidebar(p)
    header(p, "Methodology, sources and caveats",
           "How every number on these pages was built, and what the data can and cannot say.")

    def block(title, lines):
        return ([[(title, 11, GREEN, True)]] + [[(ln, 9, TEXT, False)] for ln in lines] + [[(" ", 5, TEXT, False)]])

    textbox(p, "m1", X0, 88, cw2, 616,
            block("The data", [
                "ANAC Tarifas Aéreas Domésticas: every published adult fare sold for domestic flights, "
                "by airline, origin, destination and month, weighted by seats sold. 2011-01 to 2026-08.",
                "Data before July 2010 is a small sample and is excluded."]) +
            block("Definitions", [
                "Seats = seats sold at published adult fares (about 50–60% of domestic paid passengers; excludes "
                "group, frequent-flyer/award and restricted fares). A round trip counts as two one-way legs. "
                "Seats are a weight and a share, never total demand or passengers.",
                "Month = the month the ticket was SOLD, not the month of travel.",
                "Real = deflated with IPCA (BCB SGS 433) to August-2026 R$. Nominal = current R$.",
                "Distance = great-circle distance between origin and destination airports (OurAirports)."]) +
            block("Colour logic (the Brazilian flag)", [
                "Green (verde) = the real, inflation-adjusted fare: the hero series on every page.",
                "Blue (azul) = context and volume: nominal fares, averages, seats sold, cheaper-than-average cells.",
                "Yellow (amarelo) = cost shocks and highlights: jet fuel, increases, dearer-than-average cells.",
                "Coral = fares going up. Airlines keep their brand hue: Azul blue, GOL gold, LATAM coral."]),
            card=True)
    textbox(p, "m2", X0 + cw2 + GAP, 88, cw2, 616,
            block("Methods", [
                "Average fare = Σ(fare × seats) / Σ seats.",
                "Same-route index: chained Törnqvist index over origin–destination routes, all airlines pooled "
                "(2011 = 100). It removes the effect of changes in which routes people fly.",
                "Fare at 1,000 km: seat-weighted log-log fit of route fare on distance, per year.",
                "Shift-share: change in average fare split into route mix (distance bands), price within bands, "
                "and interaction.",
                "Purchase-month and fuel indices compare each route with itself in the same month "
                "(year average = 100, or the same month of 2019 = 100)."]) +
            block("Sources and limits", [
                "ANAC (fares), IBGE/BCB (IPCA, BRL/USD), ANP (QAV jet fuel producer price, excl. ICMS), "
                "FRED (US Gulf jet fuel), OurAirports (coordinates).",
                "No travel dates and no capacity (seats offered) data. Fare differences between airlines are not "
                "adjusted for route mix. 2026 covers January–August only."]),
            card=True)
    pages[p.key] = p

    # ---------------------------------------------------------------- Route detail (drillthrough)
    p = Page("detail", "Route detail", hidden=True)
    year, basis = sidebar(p)
    fname = "Filter" + hexid("drill", "pair_key", n=24)
    p.filters = [{"name": fname, "field": column("dim_route", "pair_key"), "type": "Categorical",
                  "howCreated": "Drillthrough"}]
    p.binding = {"name": "Pod", "type": "Drillthrough", "parameters": [
        {"name": "Param_" + fname, "boundFilter": fname, "fieldExpr": column("dim_route", "pair_key")}]}
    p.add("title", "cardVisual", X0, 12, CW - 140, 64, query=roles(Data=[meas("Route Title")]), objects={
        "value": [entry(DEFAULT, fontSize=19.0, fontColor=Clr(TEXT), fontFamily="Segoe UI Semibold",
                        horizontalAlignment="left")],
        "label": [entry(DEFAULT, show=False)], "outline": [entry(DEFAULT, show=False)],
        "fillCustom": [entry(DEFAULT, show=False)],
        "padding": [entry(DEFAULT, paddingUniform=0.0)], "layout": [entry(DEFAULT, paddingUniform=0.0)]},
        vco=chrome(card=False, pad=(0, 0, 0, 0)))
    p.add("back", "actionButton", W - 24 - 120, 18, 120, 48, objects={
        "text": [entry(show=True), entry(DEFAULT, text="← Back", fontSize=11.0, fontColor=Clr(TEXT),
                                         horizontalAlignment="center")],
        "icon": [entry(show=False), entry(DEFAULT, placement="left")],
        "fill": [entry(show=True), entry(DEFAULT, fillColor=Clr("#12305F"), transparency=0.0)],
        "outline": [entry(show=False)],
        "shape": [entry(tileShape="rectangleRounded", roundEdge=8), entry(DEFAULT, tileShape="rectangleRounded")]},
        vco={"background": [entry(show=False)], "border": [entry(show=False)],
             "visualLink": [entry(show=True, type="Back")]},
        extra={"drillFilterOtherVisuals": True}, how="InsertVisualButton")
    kpi(p, "k1", kx[0], 88, cw4, "Avg Fare (real)", "Average real fare", GREEN)
    kpi(p, "k2", kx[1], 88, cw4, "Avg Fare (real) YoY %", "Real change vs previous year", YELLOW,
        color_measure="YoY Color")
    kpi(p, "k3", kx[2], 88, cw4, "Active Airlines", "Airlines on this route", BLUE)
    kpi(p, "k4", kx[3], 88, cw4, "Avg Fare (real) vs 2011 %", "Real fare vs 2011", CORAL)
    rl = p.add("line", "lineChart", X0, 192, 620, 512,
               query=roles(Category=[date_f], Series=[grp], Y=[(meas("Avg Fare (real)"), "Average real fare")]),
               objects=merge(axes(cat_type="Scalar", val_title="Real R$"), legend(),
                             {"dataPoint": [entry(value_sel(grp, g), fill=Clr(AIRLINE_COLORS[g])) for g in groups],
                              "lineStyles": [entry(strokeWidth=1.6, showMarker=False)]}),
               vco=chrome("Monthly real fare by airline", "Purchase month · all years"))
    rs = p.add("mix", "hundredPercentStackedAreaChart", X0 + 636, 192, 396, 512,
               query=roles(Category=[year_f], Series=[grp], Y=[(meas("Seats"), "Seats sold")]),
               objects=merge(axes(cat_type="Scalar", years=True), legend(),
                             {"dataPoint": [entry(value_sel(grp, g), fill=Clr(AIRLINE_COLORS[g])) for g in groups]}),
               vco=chrome("Airline share on this route", "% of seats sold per year"))
    p.no_filter(year, rl, rs)
    pages[p.key] = p
    return pages


# ==========================================================================
# Theme and report shell
# ==========================================================================
def theme(name):
    def s(c):
        return {"solid": {"color": c}}
    slicer_style = {"*": {"header": [{"fontColor": s(TEXT2), "textSize": 9, "fontFamily": "Segoe UI Semibold"}],
                          "items": [{"fontColor": s(TEXT), "background": s(CARD), "textSize": 10}]}}
    return {
        "$schema": "https://raw.githubusercontent.com/microsoft/powerbi-desktop-samples/main/"
                   "Report%20Theme%20JSON%20Schema/reportThemeSchema-2.157.json",
        "name": name,
        "dataColors": [BLUE, GREEN, YELLOW, CORAL, AMBER, "#A78BFA", "#5EEAD4", TEXT3, "#93D85A", TEXT],
        "good": GREEN, "neutral": YELLOW, "bad": CORAL,
        "maximum": YELLOW, "center": CARD, "minimum": BLUE, "null": TEXT3,
        "foreground": TEXT, "foregroundNeutralSecondary": TEXT2, "foregroundNeutralTertiary": TEXT3,
        "background": CARD, "backgroundLight": EDGE, "backgroundNeutral": "#16335F",
        "tableAccent": GREEN,
        "textClasses": {
            "callout": {"fontSize": 22, "fontFace": "Segoe UI Semibold", "color": TEXT},
            "title": {"fontSize": 12, "fontFace": "Segoe UI Semibold", "color": TEXT},
            "header": {"fontSize": 12, "fontFace": "Segoe UI Semibold", "color": TEXT},
            "label": {"fontSize": 10, "fontFace": "Segoe UI", "color": "#C9D4E8"},
        },
        "visualStyles": {
            "*": {"*": {
                "background": [{"show": True, "color": s(CARD), "transparency": 0}],
                "border": [{"show": True, "color": s(EDGE), "radius": 10, "width": 1}],
                "title": [{"show": True, "fontColor": s(TEXT), "fontSize": 12, "fontFamily": "Segoe UI Semibold"}],
                "subTitle": [{"fontColor": s(TEXT2), "fontSize": 9}],
                "dropShadow": [{"show": False}],
                "padding": [{"top": 10, "bottom": 8, "left": 12, "right": 12}],
                "visualHeader": [{"background": s(CARD), "foreground": s(TEXT2), "border": s(CARD)}],
                "categoryAxis": [{"labelColor": s(TEXT2), "titleColor": s(TEXT3), "gridlineShow": False}],
                "valueAxis": [{"labelColor": s(TEXT2), "titleColor": s(TEXT3), "gridlineColor": s(EDGE),
                               "gridlineStyle": "dotted"}],
                "legend": [{"labelColor": s(TEXT2), "fontSize": 9}],
            }},
            "page": {"*": {"background": [{"color": s(CANVAS), "transparency": 0}],
                           "outspace": [{"color": s(WALL), "transparency": 0}]}},
            "slicer": slicer_style, "filterSlicer": slicer_style,
            "tableEx": {"*": {"values": [{"backColorPrimary": s(CARD), "backColorSecondary": s(CARD_ALT),
                                          "fontColorPrimary": s(TEXT), "fontColorSecondary": s(TEXT)}],
                              "columnHeaders": [{"backColor": s("#12305F"), "fontColor": s(TEXT2)}]}},
            "pivotTable": {"*": {"values": [{"backColorPrimary": s(CARD), "backColorSecondary": s(CARD),
                                             "fontColorPrimary": s(TEXT), "fontColorSecondary": s(TEXT)}],
                                 "columnHeaders": [{"backColor": s(CARD), "fontColor": s(TEXT2)}],
                                 "rowHeaders": [{"backColor": s(CARD), "fontColor": s(TEXT2)}]}},
        },
    }


def build_report():
    if REPORT.exists():
        shutil.rmtree(REPORT)
    d = REPORT / "definition"
    write_json(REPORT / ".platform", {
        "$schema": SCHEMA + "gitIntegration/platformProperties/2.1.0/schema.json",
        "metadata": {"type": "Report", "displayName": "BrazilAirfare"},
        "config": {"version": "2.0", "logicalId": str(uuid.UUID(hexid("report", n=32)))}})
    write_json(REPORT / "definition.pbir", {
        "$schema": SCHEMA + "item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0", "datasetReference": {"byPath": {"path": "../BrazilAirfare.SemanticModel"}}})
    write_json(d / "version.json", {
        "$schema": SCHEMA + "item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    theme_name = "BrazilFlag-" + hexid("theme", json.dumps(theme("x"), sort_keys=True), n=8) + ".json"
    res = REPORT / "StaticResources"
    (res / "SharedResources" / "BaseThemes").mkdir(parents=True)
    shutil.copy(ASSETS / f"{BASE_THEME}.json", res / "SharedResources" / "BaseThemes" / f"{BASE_THEME}.json")
    write_json(res / "RegisteredResources" / theme_name, theme(theme_name))
    write_json(d / "report.json", {
        "$schema": SCHEMA + "item/report/definition/report/3.3.0/schema.json",
        "themeCollection": {
            "baseTheme": {"name": BASE_THEME, "reportVersionAtImport": VERSION_AT_IMPORT, "type": "SharedResources"},
            "customTheme": {"name": theme_name, "reportVersionAtImport": VERSION_AT_IMPORT,
                            "type": "RegisteredResources"}},
        "objects": {"section": [{"properties": {"verticalAlignment": lit("Middle")}}]},
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources",
             "items": [{"name": BASE_THEME, "path": f"BaseThemes/{BASE_THEME}.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources",
             "items": [{"name": theme_name, "path": theme_name, "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized",
                     "defaultDrillFilterOtherVisuals": True, "allowChangeFilterTypes": True,
                     "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True}})
    pages = build_pages()
    order = PAGE_ORDER + ["detail"]
    for key in order:
        pg = pages[key]
        base = d / "pages" / pg.name
        write_json(base / "page.json", pg.json())
        for v in pg.visuals:
            write_json(base / "visuals" / v["name"] / "visual.json", v)
    write_json(d / "pages" / "pages.json", {
        "$schema": SCHEMA + "item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder": [pages[k].name for k in order], "activePageName": pages["overview"].name})
    return pages


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.pbip"):
        f.unlink()
    write_json(OUT / f"{PROJECT_NAME}.pbip", {
        "$schema": SCHEMA + "pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
        "artifacts": [{"report": {"path": "BrazilAirfare.Report"}}],
        "settings": {"enableAutoRecovery": True}})
    tables = build_model()
    pages = build_report()
    n = sum(len(p.visuals) for p in pages.values())
    print(f"Model: {len(tables)} tables, {len(MEASURES)} measures")
    print(f"Report: {len(pages)} pages, {n} visuals -> {OUT}")


if __name__ == "__main__":
    main()
