"""EIA Open Data API v2 - https://www.eia.gov/opendata/  (free key: EIA_API_KEY)."""
from __future__ import annotations

import os

import requests

from ..schema import Indicator, Value

BASE = "https://api.eia.gov/v2"
PAGE = 5000  # JSON row limit per request


def _get(route: str, params: list[tuple[str, str]]) -> list[dict]:
    rows, offset = [], 0
    while True:
        q = params + [("api_key", os.environ["EIA_API_KEY"]), ("offset", str(offset)), ("length", str(PAGE))]
        r = requests.get(f"{BASE}/{route}/data/", params=q, timeout=120)
        r.raise_for_status()
        resp = r.json()["response"]
        rows += resp["data"]
        offset += PAGE
        if offset >= int(resp["total"]):
            return rows


def retail_sales(indicator: Indicator, state_fips: dict[str, str], start: int, end: int) -> list[Value]:
    """params: {"column": "price|sales|revenue|customers", "sector": "RES", "scale": 1}
    state_fips maps postal code -> FIPS (e.g. "NC" -> "37"). Annual values, state level."""
    p = indicator.params
    q = [("frequency", "annual"), ("data[]", p["column"]), ("facets[sectorid][]", p.get("sector", "RES")),
         ("start", str(start)), ("end", str(end))]
    q += [("facets[stateid][]", s) for s in state_fips]
    out = []
    for row in _get("electricity/retail-sales", q):
        v = row.get(p["column"])
        if v in (None, "", "NA") or row["stateid"] not in state_fips:
            continue
        out.append(Value(state_fips[row["stateid"]], indicator.id, int(str(row["period"])[:4]),
                         float(v) * float(p.get("scale", 1))))
    return out
