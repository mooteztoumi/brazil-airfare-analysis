"""Monthly jet fuel prices: Brazil's actual QAV price and an import proxy.

Usage:
    python fuel.py            # (re)download into fuel_fx.csv (needs xlrd)

Sources:
- ANP weekly weighted-average QAV (querosene de aviação) price charged by
  producers and importers, Brazil column, R$/litre, excluding ICMS. Monthly
  value = mean of the weeks starting in that month. This is the main series.
- FRED MJFUELUSGULF (US Gulf Coast jet fuel, USD/gal) x BCB SGS 3698 (BRL/USD
  monthly average): an import-parity proxy, kept for comparison.

    from fuel import fuel
    f = fuel()   # year, month, qav_brl_l, qav_real, jet_usd_gal, brl_usd,
                 # jet_brl_gal, jet_brl_real
"""

import io
import json
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

from ipca import deflator

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "fuel_fx.csv"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=MJFUELUSGULF"
ANP_URLS = [
    "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/"
    "precos/ppidp/precos-ponderados-semanais-2002-2012.xls",
    "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/"
    "precos/ppidp/precos-medios-ponderados-semanais-2013.xls",
]
FX_URL = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.3698/dados"
          "?formato=json&dataInicial=01/01/2002&dataFinal={end}")


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read()


def anp_qav() -> pd.DataFrame:
    """Monthly ANP QAV producer/importer price, Brazil, R$/litre (no ICMS)."""
    weeks = []
    for url in ANP_URLS:
        raw = pd.read_excel(io.BytesIO(_get(url)), header=None, skiprows=9)
        q = raw[raw[0].astype(str).str.startswith("Querosene de Avia")]
        weeks.append(pd.DataFrame({
            "start": pd.to_datetime(q[1]),
            "price": pd.to_numeric(q[8], errors="coerce"),  # Brasil column
        }))
    w = pd.concat(weeks).dropna().drop_duplicates("start")
    m = w.groupby([w["start"].dt.year, w["start"].dt.month])["price"].mean()
    m.index.names = ["year", "month"]
    return m.rename("qav_brl_l").reset_index()


def fetch(path: Path = CACHE) -> pd.DataFrame:
    jet = pd.read_csv(io.BytesIO(_get(FRED_URL)))
    d = pd.to_datetime(jet["observation_date"])
    jet = pd.DataFrame({"year": d.dt.year, "month": d.dt.month,
                        "jet_usd_gal": jet["MJFUELUSGULF"]})
    fx = json.loads(_get(FX_URL.format(end=date.today().strftime("%d/%m/%Y"))))
    d = pd.to_datetime([r["data"] for r in fx], format="%d/%m/%Y")
    fx = pd.DataFrame({"year": d.year, "month": d.month,
                       "brl_usd": [float(r["valor"]) for r in fx]})
    df = anp_qav().merge(jet, on=["year", "month"], how="left")
    df = df.merge(fx, on=["year", "month"], how="left")
    df.to_csv(path, index=False)
    return df


def fuel(path: Path = CACHE, refresh: bool = False,
         base: tuple[int, int] | None = None) -> pd.DataFrame:
    """QAV (R$/l) and USGC proxy (R$/gal), nominal and real (base-month BRL)."""
    df = fetch(path) if refresh or not path.exists() else pd.read_csv(path)
    df["jet_brl_gal"] = df["jet_usd_gal"] * df["brl_usd"]
    df = df.merge(deflator(base), on=["year", "month"], how="left")
    df["qav_real"] = df["qav_brl_l"] * df["factor"]
    df["jet_brl_real"] = df["jet_brl_gal"] * df.pop("factor")
    return df


if __name__ == "__main__":
    df = fuel(refresh=True)
    print(f"Saved {len(df)} months ({df['year'].iloc[0]}-{df['month'].iloc[0]:02d}"
          f" to {df['year'].iloc[-1]}-{df['month'].iloc[-1]:02d}) to {CACHE}")
