"""BLS Public Data API v2 - https://www.bls.gov/developers/ (free key: BLS_API_KEY)."""
from __future__ import annotations

import os

import requests

from ..schema import Indicator, Value


def cpi(indicator: Indicator, start: int, end: int) -> list[Value]:
    """params: {"series": "CUUR0000SA0"}  CPI-U, all items, US city average -> annual average, place US."""
    series = indicator.params.get("series", "CUUR0000SA0")
    out = []
    for a in range(start, end + 1, 20):                 # API allows 20 years per request with a key
        body = {"seriesid": [series], "startyear": str(a), "endyear": str(min(a + 19, end)),
                "annualaverage": True}
        if os.environ.get("BLS_API_KEY"):
            body["registrationkey"] = os.environ["BLS_API_KEY"]
        r = requests.post("https://api.bls.gov/publicAPI/v2/timeseries/data/", json=body, timeout=120)
        r.raise_for_status()
        j = r.json()
        if j.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS: {j.get('message')}")
        for d in j["Results"]["series"][0]["data"]:
            if d["period"] == "M13":                    # M13 = annual average
                out.append(Value("US", indicator.id, int(d["year"]), float(d["value"])))
    return out
