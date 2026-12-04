"""Census ACS 5-year API - https://www.census.gov/data/developers.html (free key: CENSUS_API_KEY)."""
from __future__ import annotations

import os

import requests

from ..schema import Indicator, Place, Value

STATE_ABBR = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE",
    "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA",
    "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM",
    "36": "NY", "37": "NC", "38": "ND", "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI",
    "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY",
}


def _get(year: int, variables: list[str], geo: str, within: str | None = None) -> list[dict]:
    params = {"get": ",".join(["NAME"] + variables), "for": geo}
    if within:
        params["in"] = within
    if os.environ.get("CENSUS_API_KEY"):
        params["key"] = os.environ["CENSUS_API_KEY"]
    r = requests.get(f"https://api.census.gov/data/{year}/acs/acs5", params=params, timeout=120)
    r.raise_for_status()
    head, *rows = r.json()
    return [dict(zip(head, row)) for row in rows]


def places(year: int, state_fips: list[str], county_states: list[str], tract_states: list[str] | None = None) -> list[Place]:
    """Nation, the given states, all counties of `county_states`, and all census tracts of `tract_states`."""
    out = [Place("US", "nation", "", "United States", "US")]
    for r in _get(year, [], "state:*"):
        if r["state"] in state_fips:
            out.append(Place(r["state"], "state", "US", r["NAME"], STATE_ABBR.get(r["state"], "")))
    for s in county_states:
        for r in _get(year, [], "county:*", f"state:{s}"):
            out.append(Place(r["state"] + r["county"], "county", r["state"], r["NAME"].split(",")[0]))
    for s in tract_states or []:
        for r in _get(year, [], "tract:*", f"state:{s} county:*"):
            out.append(Place(r["state"] + r["county"] + r["tract"], "tract", r["state"] + r["county"],
                             r["NAME"].split(";")[0].split(",")[0]))
    return out


def acs5(indicator: Indicator, year: int, state_fips: list[str], county_states: list[str],
         tract_states: list[str] | None = None) -> list[Value]:
    """params: {"var": "B19013_001E"} or {"num": [...vars], "den": [...vars]} for a ratio."""
    p = indicator.params
    vars_ = [p["var"]] if "var" in p else p["num"] + p["den"]

    def val(r: dict) -> float | None:
        try:
            if "var" in p:
                x = float(r[p["var"]])
                return None if x < 0 else x          # ACS uses negatives for "not available"
            num = sum(float(r[v]) for v in p["num"])
            den = sum(float(r[v]) for v in p["den"])
            return num / den if den > 0 else None
        except (TypeError, ValueError):
            return None

    out = []
    for r in _get(year, vars_, "state:*"):
        if r["state"] in state_fips and (x := val(r)) is not None:
            out.append(Value(r["state"], indicator.id, year, x))
    for s in county_states:
        for r in _get(year, vars_, "county:*", f"state:{s}"):
            if (x := val(r)) is not None:
                out.append(Value(r["state"] + r["county"], indicator.id, year, x))
    for s in tract_states or []:
        for r in _get(year, vars_, "tract:*", f"state:{s} county:*"):
            if (x := val(r)) is not None:
                out.append(Value(r["state"] + r["county"] + r["tract"], indicator.id, year, x))
    return out
