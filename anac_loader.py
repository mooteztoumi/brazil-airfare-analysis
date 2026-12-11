"""Combine the monthly ANAC domestic airfare CSVs into one Parquet dataset.

Usage:
    python anac_loader.py                 # writes ~/anac_data/anac_fares.parquet
    python anac_loader.py --out other.parquet

Then, in analysis code:
    from anac_loader import load
    df = load(years=range(2019, 2027))
    df = load(years=range(2011, 2027), real=True)  # + fare_real (see ipca.py)
"""

import argparse
import re
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent
# Outside the project folder so OneDrive doesn't sync the ~300 MB output.
DEFAULT_OUT = Path.home() / "anac_data" / "anac_fares.parquet"

COLUMNS = ["year", "month", "airline", "origin", "destination", "fare", "seats"]
SCHEMA = pa.schema([
    ("year", pa.int16()),
    ("month", pa.int8()),
    ("airline", pa.string()),
    ("origin", pa.string()),
    ("destination", pa.string()),
    ("fare", pa.float64()),
    ("seats", pa.int32()),
])

FILENAME_RE = re.compile(r"^(\d{4})(\d{2})")


def find_files(root: Path = ROOT) -> dict[tuple[int, int], Path]:
    """Map (year, month) -> CSV path, parsed from the filename's first 6 digits."""
    files: dict[tuple[int, int], Path] = {}
    for path in sorted(root.glob("anac */*.CSV")):
        m = FILENAME_RE.match(path.name)
        if not m:
            raise ValueError(f"Unexpected filename: {path}")
        key = (int(m.group(1)), int(m.group(2)))
        if key in files:
            raise ValueError(f"Two files for {key}: {files[key]} and {path}")
        files[key] = path
    return files


def read_month(path: Path, year: int, month: int) -> pd.DataFrame:
    """Read one monthly CSV and normalize it to COLUMNS / SCHEMA.

    Headers differ between files (three naming variants), so columns are taken
    by position. Some files carry an extra leading row-index column. Fares use
    a decimal comma in most files and a decimal point in others.
    Data values are ASCII, so latin-1 decodes every file (a UTF-8 BOM only
    affects the header, which is discarded).
    """
    raw = pd.read_csv(path, sep=";", dtype=str, encoding="latin-1",
                      engine="pyarrow")
    if raw.shape[1] == 8:
        raw = raw.iloc[:, 1:]
    if raw.shape[1] != 7:
        raise ValueError(f"{path}: expected 7 columns, got {raw.shape[1]}")
    raw.columns = COLUMNS

    df = pd.DataFrame({
        "year": pd.to_numeric(raw["year"], errors="raise").astype("int16"),
        "month": pd.to_numeric(raw["month"], errors="raise").astype("int8"),
        "airline": raw["airline"].str.strip(),
        "origin": raw["origin"].str.strip(),
        "destination": raw["destination"].str.strip(),
        "fare": pd.to_numeric(raw["fare"].str.replace(",", ".", regex=False),
                              errors="raise"),
        "seats": pd.to_numeric(raw["seats"], errors="raise").astype("int32"),
    })

    bad = (df["year"] != year) | (df["month"] != month)
    if bad.any():
        raise ValueError(f"{path}: {bad.sum()} rows don't match {year}-{month:02d}")
    if df[["airline", "origin", "destination"]].isna().any().any():
        raise ValueError(f"{path}: missing airline/origin/destination values")
    return df


def build(out: Path = DEFAULT_OUT) -> None:
    files = find_files()
    keys = sorted(files)
    expected = {(y, m) for y in range(keys[0][0], keys[-1][0] + 1)
                for m in range(1, 13)
                if (y, m) >= keys[0] and (y, m) <= keys[-1]}
    missing = sorted(expected - set(keys))
    if missing:
        print(f"Warning: missing months: {missing}", file=sys.stderr)

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    total = 0
    start = time.time()
    with pq.ParquetWriter(tmp, SCHEMA, compression="zstd") as writer:
        for i, (year, month) in enumerate(keys, 1):
            df = read_month(files[(year, month)], year, month)
            writer.write_table(pa.Table.from_pandas(df, schema=SCHEMA,
                                                    preserve_index=False))
            total += len(df)
            print(f"[{i}/{len(keys)}] {year}-{month:02d}: {len(df):>9,} rows",
                  flush=True)
    tmp.replace(out)
    print(f"Wrote {total:,} rows from {len(keys)} files to {out} "
          f"({out.stat().st_size / 1e6:,.0f} MB, {time.time() - start:.0f}s)")


def load(path: Path = DEFAULT_OUT, years=None, columns=None,
         real: bool = False, base: tuple[int, int] | None = None) -> pd.DataFrame:
    """Load the combined dataset, optionally only some years/columns.

    real=True adds fare_real: the fare in IPCA-deflated BRL of the base month
    (year, month), which defaults to the latest month of the IPCA series.
    """
    filters = [("year", "in", list(years))] if years is not None else None
    if real and columns is not None:
        columns = list(dict.fromkeys([*columns, "year", "month", "fare"]))
    df = pd.read_parquet(path, columns=columns, filters=filters)
    if real:
        from ipca import add_real_fares
        df = add_real_fares(df, base)
    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    build(parser.parse_args().out)
