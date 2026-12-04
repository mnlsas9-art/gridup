"""Data agent: fill the Values table from the indicator registry, roll up the hierarchy,
compute option economics, flag anomalies, and write one JSON file per state for the site.

Deterministic by design. AI is used only (optionally) to write a plain-English note on
flagged anomalies for human review; it never produces a published number.
"""
from __future__ import annotations

import ast
import json
import operator
from collections import defaultdict
from pathlib import Path

from .. import economics, rollup
from ..connectors import bls, census, eia
from ..schema import (Indicator, Place, Value, load_indicators, load_options, validate,
                      write_places, write_values)

# ---------- safe arithmetic for derived indicators ----------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _eval(expr: str, env: dict[str, float]) -> float | None:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if a is None or b is None or (isinstance(n.op, ast.Div) and b == 0):
                return None
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            return env.get(n.id)
        raise ValueError(f"unsupported expression element: {ast.dump(n)}")
    return ev(ast.parse(expr, mode="eval"))


def derive(indicators: list[Indicator], values: list[Value]) -> list[Value]:
    by = defaultdict(dict)  # (place, year) -> {indicator: value}
    for v in values:
        by[(v.place_id, v.year)][v.indicator_id] = v.value
    out = list(values)
    for ind in indicators:
        if ind.connector != "derived":
            continue
        for (place, year), env in by.items():
            if ind.id in env:
                continue
            x = _eval(ind.params["expr"], env)
            if x is not None:
                out.append(Value(place, ind.id, year, x, "derived"))
                env[ind.id] = x
    return out


# ---------- projection: "if nothing changes" ----------
def projection(series: dict[int, float], to_year: int, window: int = 10) -> dict | None:
    """Compound annual growth over the last `window` years, plus a low/high band from the
    slowest and fastest single-year growth in that window. A scenario, not a forecast."""
    years = sorted(series)[-window - 1:]
    if len(years) < 4:
        return None
    first, last = years[0], years[-1]
    if series[first] <= 0:
        return None
    cagr = (series[last] / series[first]) ** (1 / (last - first)) - 1
    yoy = [series[b] / series[a] - 1 for a, b in zip(years, years[1:]) if series[a] > 0]
    yoy.sort()
    lo, hi = yoy[len(yoy) // 4], yoy[(3 * len(yoy)) // 4]   # inter-quartile growth range
    n = to_year - last
    return {
        "base_year": last, "to_year": to_year, "window_years": last - first,
        "cagr": cagr, "low_rate": lo, "high_rate": hi,
        "central": series[last] * (1 + cagr) ** n,
        "low": series[last] * (1 + lo) ** n, "high": series[last] * (1 + hi) ** n,
        "method": (f"Compound annual growth {first}-{last} carried forward to {to_year}; band uses the "
                   f"middle half of single-year changes in that period. A scenario if nothing changes, "
                   f"not a forecast."),
    }


# ---------- anomaly checks ----------
def anomalies(values: list[Value], threshold: float = 0.35) -> list[str]:
    series = defaultdict(dict)
    for v in values:
        if v.origin in ("source",):
            series[(v.place_id, v.indicator_id)][v.year] = v.value
    flags = []
    for (place, ind), s in series.items():
        ys = sorted(s)
        for a, b in zip(ys, ys[1:]):
            if s[a] and abs(s[b] / s[a] - 1) > threshold:
                flags.append(f"{place} {ind}: {a}->{b} changed {s[b] / s[a] - 1:+.0%}")
    return flags


# ---------- main run ----------
def run(project_dir: Path, config: dict, fetch: bool = True, llm_client=None) -> dict:
    reg = project_dir / "registry"
    data = project_dir / "data"
    site = project_dir / "site" / "data"
    indicators = load_indicators(reg / "indicators.csv")
    options = load_options(reg / "options.csv")

    states = config["states"]["compare"]          # all states shown in comparisons (postal codes)
    detail = config["states"]["detail"]           # states with county detail
    abbr_to_fips = {a: f for f, a in census.STATE_ABBR.items()}
    s_fips = [abbr_to_fips[a] for a in states]
    d_fips = [abbr_to_fips[a] for a in detail]
    y0, y1, acs_year = config["years"]["start"], config["years"]["end"], config["years"]["acs"]

    if fetch:
        places = census.places(acs_year, s_fips, d_fips)
        values: list[Value] = []
        eia_map = {a: abbr_to_fips[a] for a in states} | {"US": "US"}
        for ind in indicators:
            if ind.connector == "eia.retail_sales":
                values += eia.retail_sales(ind, eia_map, y0, y1)
            elif ind.connector == "census.acs5":
                values += census.acs5(ind, acs_year, s_fips, d_fips)
            elif ind.connector == "bls.cpi":
                values += bls.cpi(ind, y0, y1)
        write_places(data / "places.csv", places)
        write_values(data / "values_source.csv", values)
    else:
        from ..schema import load_places, load_values
        places = load_places(data / "places.csv")
        values = load_values(data / "values_source.csv")

    values = rollup.rollup(places, indicators, values)
    values = derive(indicators, values)
    inherit = [i.id for i in indicators if i.native_levels == ["state"] or i.native_levels == ["nation", "state"]]
    values = rollup.inherit_down(places, inherit, values)
    values = derive(indicators, values)

    rep = validate(places, indicators, options, values)
    if not rep.ok:
        raise ValueError("validation failed:\n" + "\n".join(rep.errors))
    write_values(data / "values.csv", values)

    flags = anomalies(values)
    note = None
    if flags and llm_client is not None:
        try:
            note = llm_client.ask(
                "data_check",
                "You review public-data refreshes. Explain briefly which flagged changes look like real "
                "events and which look like data errors. Do not invent figures.",
                "\n".join(flags[:200]), max_tokens=600).text
        except Exception as e:  # never block a refresh on the AI note
            note = f"(AI note unavailable: {e})"

    _write_site(site, places, indicators, options, values, config)
    report = {"places": len(places), "values": len(values), "warnings": rep.warnings,
              "anomalies": flags, "anomaly_note": note}
    (data / "refresh_report.json").write_text(json.dumps(report, indent=2))
    return report


def _place_block(pid: str, vals: dict, options, config) -> dict:
    """Indicators (as year series) + option economics + projection for one place."""
    series = defaultdict(dict)
    origin = {}
    for (p, ind, yr), v in vals.items():
        if p == pid:
            series[ind][yr] = round(v.value, 6)
            origin[ind] = v.origin
    series = {k: dict(sorted(v.items())) for k, v in sorted(series.items())}
    latest = {k: s[max(s)] for k, s in series.items()}
    results = []
    for o in options:
        if o.status not in ("reviewed", "published") and not config.get("show_draft_options"):
            continue
        r = economics.evaluate(o, pid, latest.get(o.eligible_indicator))
        if r:
            results.append(r.to_dict())
    proj_ind = config["projection"]["indicator"]
    proj = projection(series.get(proj_ind, {}), config["projection"]["to_year"])
    return {"series": series, "origin": origin, "options": results, "projection": proj}


def _write_site(site: Path, places: list[Place], indicators, options, values, config) -> None:
    site.mkdir(parents=True, exist_ok=True)
    vals = {(v.place_id, v.indicator_id, v.year): v for v in values}
    meta = {
        "version": config["version"],
        "indicators": [{k: getattr(i, k) for k in ("id", "name", "unit", "group", "source", "method",
                                                   "version_added")} for i in indicators],
        "options": [{k: getattr(o, k) for k in ("id", "name", "tier", "bill_lines", "funding", "sources",
                                                "status", "notes", "version_added")} for o in options],
        "places": [{"id": p.id, "level": p.level, "parent": p.parent_id, "name": p.name, "abbr": p.abbr}
                   for p in places],
        "detail_states": config["states"]["detail"],
    }
    (site / "meta.json").write_text(json.dumps(meta, separators=(",", ":")))
    nation = {p.id: _place_block(p.id, vals, options, config) for p in places if p.level in ("nation", "state")}
    (site / "nation.json").write_text(json.dumps(nation, separators=(",", ":")))
    for st in [p for p in places if p.level == "state"]:
        counties = {p.id: _place_block(p.id, vals, options, config)
                    for p in places if p.level == "county" and p.parent_id == st.id}
        if counties:
            (site / f"state-{st.id}.json").write_text(json.dumps(counties, separators=(",", ":")))
