"""Monthly IPCA (BCB SGS series 433) and inflation adjustment of ANAC fares.

Usage:
    python ipca.py            # (re)download the series into ipca_433.csv

Then, in analysis code:
    from anac_loader import load
    df = load(years=range(2011, 2027), real=True)   # adds fare_real
"""

import json
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "ipca_433.csv"
SGS_URL = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados"
           "?formato=json&dataInicial=01/01/2002&dataFinal={end}")


def fetch(path: Path = CACHE) -> pd.DataFrame:
    """Download the monthly IPCA % change (series 433) and cache it as CSV."""
    url = SGS_URL.format(end=date.today().strftime("%d/%m/%Y"))
    with urllib.request.urlopen(url, timeout=60) as resp:
        rows = json.load(resp)
    dates = pd.to_datetime([r["data"] for r in rows], format="%d/%m/%Y")
    df = pd.DataFrame({
        "year": dates.year.astype("int16"),
        "month": dates.month.astype("int8"),
        "ipca_pct": [float(r["valor"]) for r in rows],
    })
    df.to_csv(path, index=False)
    return df


def ipca(path: Path = CACHE, refresh: bool = False) -> pd.DataFrame:
    """Monthly IPCA with a chained price index (1.0 = Dec 2001 price level).

    Columns: year, month, ipca_pct (monthly % change), index.
    Reads the cached CSV, downloading it first if missing or refresh=True.
    """
    if refresh or not path.exists():
        df = fetch(path)
    else:
        df = pd.read_csv(path, dtype={"year": "int16", "month": "int8"})
    df = df.sort_values(["year", "month"], ignore_index=True)
    df["index"] = (1 + df["ipca_pct"] / 100).cumprod()
    return df


def deflator(base: tuple[int, int] | None = None, **kwargs) -> pd.DataFrame:
    """Factor per (year, month) that converts nominal BRL into base-month BRL.

    base defaults to the latest month in the series. real = nominal * factor.
    """
    df = ipca(**kwargs)
    if base is None:
        base = (int(df["year"].iloc[-1]), int(df["month"].iloc[-1]))
    hit = df[(df["year"] == base[0]) & (df["month"] == base[1])]
    if hit.empty:
        raise ValueError(f"No IPCA value for base month {base[0]}-{base[1]:02d}")
    df["factor"] = hit["index"].iloc[0] / df["index"]
    df.attrs["base"] = base
    return df[["year", "month", "factor"]]


def add_real_fares(df: pd.DataFrame, base: tuple[int, int] | None = None,
                   **kwargs) -> pd.DataFrame:
    """Add fare_real (fare in base-month BRL) to a frame with year/month/fare."""
    d = deflator(base, **kwargs)
    key = d["year"].astype("int32") * 100 + d["month"].astype("int32")
    factor = pd.Series(d["factor"].to_numpy(), index=key)
    df_key = df["year"].astype("int32") * 100 + df["month"].astype("int32")
    f = df_key.map(factor)
    if f.isna().any():
        missing = sorted(set(df_key[f.isna()]))
        raise ValueError(f"No IPCA data for months: {missing[:5]}...")
    df["fare_real"] = df["fare"] * f.to_numpy()
    df.attrs["real_base"] = d.attrs["base"]
    return df


if __name__ == "__main__":
    df = ipca(refresh=True)
    print(f"Saved {len(df)} months ({df['year'].iloc[0]}-{df['month'].iloc[0]:02d}"
          f" to {df['year'].iloc[-1]}-{df['month'].iloc[-1]:02d}) to {CACHE}")
