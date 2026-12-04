"""Roll values up (and down) the place hierarchy using each indicator's rule."""
from __future__ import annotations

from collections import defaultdict

from .schema import Indicator, Place, Value


def rollup(places: list[Place], indicators: list[Indicator], values: list[Value]) -> list[Value]:
    """Fill missing parent-level values from children.

    sum            parent = sum of children
    wmean:<w>      parent = children weighted by indicator <w>
    none           not rolled up
    A value already published natively at a level is never overwritten.
    """
    children: dict[str, list[str]] = defaultdict(list)
    for p in places:
        if p.parent_id:
            children[p.parent_id].append(p.id)
    have = {(v.place_id, v.indicator_id, v.year): v for v in values}

    out = list(values)
    # tract -> county -> state -> nation, deepest first
    for parent_level in ("county", "state", "nation"):
        parents = [p.id for p in places if p.level == parent_level]
        for ind in indicators:
            if ind.rollup == "none":
                continue
            years = {v.year for v in values if v.indicator_id == ind.id}
            for parent in parents:
                for year in years:
                    if (parent, ind.id, year) in have:
                        continue
                    kids = [have.get((c, ind.id, year)) for c in children[parent]]
                    kids = [k for k in kids if k is not None]
                    if not kids or len(kids) < len(children[parent]):
                        continue  # never roll up from incomplete children
                    if ind.rollup == "sum":
                        val = sum(k.value for k in kids)
                    else:
                        w_id = ind.rollup.split(":", 1)[1]
                        ws = [have.get((k.place_id, w_id, year)) for k in kids]
                        if any(w is None for w in ws) or sum(w.value for w in ws) == 0:
                            continue
                        val = sum(k.value * w.value for k, w in zip(kids, ws)) / sum(w.value for w in ws)
                    nv = Value(parent, ind.id, year, val, "rollup")
                    have[(parent, ind.id, year)] = nv
                    out.append(nv)
    return out


def inherit_down(places: list[Place], indicator_ids: list[str], values: list[Value]) -> list[Value]:
    """Give counties their state's value for indicators only published at a higher level (e.g.
    state average retail price in v0.1). Marked origin='inherited' so the app can say so.
    Tracts are not filled (that would multiply storage); the app reads the county value."""
    wanted = set(indicator_ids)
    series: dict[tuple[str, str], dict[int, Value]] = defaultdict(dict)
    for v in values:
        if v.indicator_id in wanted:
            series[(v.place_id, v.indicator_id)][v.year] = v
    out = list(values)
    order = {"county": 0}
    for p in sorted((p for p in places if p.level in order), key=lambda p: order[p.level]):
        for iid in wanted:
            parent = series.get((p.parent_id, iid))
            if not parent:
                continue
            mine = series[(p.id, iid)]
            for yr, v in parent.items():
                if yr not in mine:
                    nv = Value(p.id, iid, yr, v.value, "inherited")
                    mine[yr] = nv
                    out.append(nv)
    return out
