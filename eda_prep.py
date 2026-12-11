"""Build the route-airline-month aggregate used for exploratory analysis.

Usage:
    python eda_prep.py        # writes ~/anac_data/route_month.parquet

Each output row is one (year, month, airline, origin, destination) with
seats, nominal revenue (sum fare*seats) and real revenue (Aug-2026 BRL by
default). Seat-weighted fares are revenue / seats. 2010-07 onward only
(see the coverage break in CONTEXT.md).
"""

import time
from pathlib import Path

import pandas as pd
import pyarrow as pa

from anac_loader import DEFAULT_OUT, load

OUT = DEFAULT_OUT.parent / "route_month.parquet"
KEYS = ["year", "month", "airline", "origin", "destination"]


def build(out: Path = OUT) -> pd.DataFrame:
    parts = []
    start = time.time()
    for year in range(2010, 2027):
        df = load(years=[year], real=True)
        if year == 2010:
            df = df[df["month"] >= 7]
        df["rev"] = df["fare"] * df["seats"]
        df["rev_real"] = df["fare_real"] * df["seats"]
        t = pa.Table.from_pandas(df[KEYS + ["seats", "rev", "rev_real"]],
                                 preserve_index=False)
        g = t.group_by(KEYS).aggregate([("seats", "sum"), ("rev", "sum"),
                                        ("rev_real", "sum")]).to_pandas()
        g.columns = [c.removesuffix("_sum") for c in g.columns]
        parts.append(g)
        print(f"{year}: {len(df):>10,} rows -> {len(g):>7,}  "
              f"({time.time() - start:.0f}s)", flush=True)
    agg = pd.concat(parts, ignore_index=True)
    agg["seats"] = agg["seats"].astype("int64")
    agg.to_parquet(out, compression="zstd", index=False)
    print(f"Wrote {len(agg):,} rows to {out}")
    return agg


def load_agg(path: Path = OUT) -> pd.DataFrame:
    return pd.read_parquet(path)


if __name__ == "__main__":
    build()
