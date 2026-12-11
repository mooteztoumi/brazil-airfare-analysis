"""Airport metadata (OurAirports) and route distances for the ANAC codes.

Usage:
    python airports.py        # (re)build airports.csv from OurAirports

Then, in analysis code:
    from airports import add_route_info
    df = add_route_info(df)   # + distance_km, origin/destination state & region

airports.csv has one row per ICAO code in the fare data: icao, name, city,
state (UF), region (N/NE/CO/SE/S), lat, lon, source, iata.
"""

import io
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from anac_loader import DEFAULT_OUT

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "airports.csv"
OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"

REGIONS = {
    "N": ["AC", "AM", "AP", "PA", "RO", "RR", "TO"],
    "NE": ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
    "CO": ["DF", "GO", "MS", "MT"],
    "SE": ["ES", "MG", "RJ", "SP"],
    "S": ["PR", "RS", "SC"],
}
STATE_REGION = {uf: r for r, ufs in REGIONS.items() for uf in ufs}

# Codes in the fare data that OurAirports lists under another ident (the
# airport was recoded or replaced). Matching these by gps_code is unsafe
# because old codes get reused, e.g. SJTC is now a farm strip in MS.
MANUAL = {
    "SBQV": "BR-1961",  # Vitória da Conquista, old airport (closed 2019)
    "SBVC": "BR-0569",  # Vitória da Conquista, new airport (2019)
    "SBFE": "SDIY",     # Feira de Santana
    "SSGG": "SBGU",     # Guarapuava
    "SWIQ": "SBMC",     # Minaçu
    "SNBA": "SBBT",     # Barretos
    "SJZA": "BR-0263",  # Cajazeiras
    "SJTC": "SBAE",     # Bauru/Arealva
    "SBRG": "SJRG",     # Rio Grande
    "SSTE": "SBTR",     # Torres
    "SBFC": "SIMK",     # Franca
    "SNRJ": "SJOH",     # Juruti
    "SSBZ": "SBBZ",     # Búzios
    "SDWQ": "BR-ALT",   # Alenquer
}


def data_codes(path: Path = DEFAULT_OUT) -> list[str]:
    """All airport codes used as origin or destination in the fare data."""
    t = pq.read_table(path, columns=["origin", "destination"])
    codes = set(pc.unique(t["origin"]).to_pylist())
    codes |= set(pc.unique(t["destination"]).to_pylist())
    return sorted(codes)


def build(path: Path = CACHE) -> pd.DataFrame:
    with urllib.request.urlopen(OURAIRPORTS_URL, timeout=120) as resp:
        ap = pd.read_csv(io.BytesIO(resp.read()), keep_default_na=False,
                         na_values=[""])
    ap = ap.set_index("ident")
    rows = []
    for code in data_codes():
        ident, source = code, "ident"
        if code in MANUAL:
            ident, source = MANUAL[code], "manual"
        elif code not in ap.index:
            rows.append({"icao": code, "source": "missing"})
            continue
        r = ap.loc[ident]
        uf = r["iso_region"].removeprefix("BR-")
        rows.append({
            "icao": code, "iata": r["iata_code"], "name": r["name"],
            "city": r["municipality"],
            "state": uf, "region": STATE_REGION.get(uf),
            "lat": r["latitude_deg"], "lon": r["longitude_deg"],
            "source": source,
        })
    df = pd.DataFrame(rows)
    df.to_csv(path, index=False)
    return df


def airports(path: Path = CACHE, refresh: bool = False) -> pd.DataFrame:
    if refresh or not path.exists():
        return build(path)
    return pd.read_csv(path)


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * np.arcsin(np.sqrt(h))


def add_route_info(df: pd.DataFrame) -> pd.DataFrame:
    """Add distance_km (great-circle) and origin/destination state and region.

    Unknown airports (a handful, <0.01% of seats) get NaN distance.
    """
    ap = airports().set_index("icao")
    for side in ("origin", "destination"):
        p = side[0]  # o_ / d_ prefix
        info = ap.loc[:, ["state", "region", "lat", "lon"]].add_prefix(p + "_")
        df = df.join(info, on=side)
    df["distance_km"] = haversine_km(df["o_lat"], df["o_lon"],
                                     df["d_lat"], df["d_lon"])
    df = df.drop(columns=["o_lat", "o_lon", "d_lat", "d_lon"])
    df = df.rename(columns={"o_state": "origin_state",
                            "o_region": "origin_region",
                            "d_state": "dest_state", "d_region": "dest_region"})
    return df


if __name__ == "__main__":
    df = build()
    print(df["source"].value_counts().to_string())
    print(f"Saved {len(df)} airports to {CACHE}")
