"""Generic four-table data model shared by every agent-kit project.

Places      - hierarchy of geographies (nation > state > county ...), each linked to a parent
Indicators  - registry of measures: unit, source, how it rolls up the hierarchy
Values      - long table: place x indicator x year -> value
Options     - registry of solutions with unit economics and eligibility rules

Adding a measure or an option is adding a row. No code change is needed.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

LEVELS = ("nation", "state", "county", "tract")
TIERS = ("mature", "in_process", "future")
# validation gate: idea -> evidence -> validated -> published
VALIDATION = ("idea", "evidence", "validated", "published")
ECON_STATUS = ("works_today", "works_some_places", "not_yet_economic", "watch", "local_study")
BILL_LINES = ("generation", "transmission", "distribution", "other")


@dataclass
class Place:
    id: str            # FIPS: "US", "37" (state), "37183" (county)
    level: str
    parent_id: str
    name: str
    abbr: str = ""


@dataclass
class Indicator:
    id: str
    name: str
    unit: str
    group: str                 # problem | context | economics
    connector: str             # e.g. eia.retail_sales, census.acs5, bls.cpi, derived, manual
    params: dict               # connector-specific parameters (JSON in the CSV)
    native_levels: list[str]   # levels the source publishes directly
    rollup: str                # sum | wmean:<weight_indicator_id> | none
    source: str                # human-readable source + URL
    method: str                # one-line method note shown in the app
    version_added: str


@dataclass
class Value:
    place_id: str
    indicator_id: str
    year: int
    value: float
    origin: str = "source"     # source | rollup | derived


@dataclass
class Option:
    """A community-scale project type. County figures are computed only when validation is
    'validated' or 'published' AND capex and savings inputs exist; otherwise the app shows the
    precedent, reference figures and break-even condition."""
    id: str
    name: str
    tier: str
    economic_status: str
    validation: str
    bill_lines: list[str]
    project_unit: str                       # e.g. "shared solar garden", "geothermal network"
    households_per_project: float | None
    capex_per_household_usd: float | None
    capex_per_project_usd: float | None
    savings_pct_of_bill: float | None       # household saving as share of the area's average bill
    savings_per_household_usd_yr: float | None
    jobs_build_per_musd: float | None       # job-years per $1M invested
    default_adoption: float | None          # scenario setting, user-adjustable in the app
    channels: list[str]                     # ids from channels.csv
    precedent: str
    reference_figures: str
    works_locally_if: str
    sources: str
    version_added: str


@dataclass
class Channel:
    id: str
    name: str
    who_funds: str
    how_repaid: str
    utility_role: str
    needs_government: str                   # no | optional | yes
    caution: str
    sources: str


def _split(s: str) -> list[str]:
    return [x.strip() for x in s.split("|") if x.strip()] if s else []


def _num(s: str) -> float | None:
    s = (s or "").strip()
    return float(s) if s else None


def load_places(path: Path) -> list[Place]:
    with open(path, newline="") as f:
        return [Place(**{k: (v or "") for k, v in r.items()}) for r in csv.DictReader(f)]


def load_indicators(path: Path) -> list[Indicator]:
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append(Indicator(
                id=r["id"], name=r["name"], unit=r["unit"], group=r["group"],
                connector=r["connector"], params=json.loads(r["params"] or "{}"),
                native_levels=_split(r["native_levels"]), rollup=r["rollup"],
                source=r["source"], method=r["method"], version_added=r["version_added"],
            ))
    return out


def load_options(path: Path) -> list[Option]:
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append(Option(
                id=r["id"], name=r["name"], tier=r["tier"], economic_status=r["economic_status"],
                validation=r["validation"], bill_lines=_split(r["bill_lines"]), project_unit=r["project_unit"],
                households_per_project=_num(r["households_per_project"]),
                capex_per_household_usd=_num(r["capex_per_household_usd"]),
                capex_per_project_usd=_num(r["capex_per_project_usd"]),
                savings_pct_of_bill=_num(r["savings_pct_of_bill"]),
                savings_per_household_usd_yr=_num(r["savings_per_household_usd_yr"]),
                jobs_build_per_musd=_num(r["jobs_build_per_musd"]),
                default_adoption=_num(r["default_adoption"]), channels=_split(r["channels"]),
                precedent=r["precedent"], reference_figures=r["reference_figures"],
                works_locally_if=r["works_locally_if"], sources=r["sources"], version_added=r["version_added"],
            ))
    return out


def load_channels(path: Path) -> list[Channel]:
    with open(path, newline="") as f:
        return [Channel(**r) for r in csv.DictReader(f)]


def load_values(path: Path) -> list[Value]:
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return [Value(r["place_id"], r["indicator_id"], int(r["year"]), float(r["value"]), r.get("origin", "source"))
                for r in csv.DictReader(f)]


def write_values(path: Path, values: list[Value]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["place_id", "indicator_id", "year", "value", "origin"])
        w.writeheader()
        for v in sorted(values, key=lambda v: (v.place_id, v.indicator_id, v.year)):
            w.writerow(asdict(v))


def write_places(path: Path, places: list[Place]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "level", "parent_id", "name", "abbr"])
        w.writeheader()
        for p in places:
            w.writerow(asdict(p))


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate(places: list[Place], indicators: list[Indicator], options: list[Option],
             values: list[Value] | None = None, channel_ids: set[str] | None = None) -> ValidationReport:
    rep = ValidationReport()
    pid = {p.id for p in places}
    for p in places:
        if p.level not in LEVELS:
            rep.errors.append(f"place {p.id}: unknown level {p.level}")
        if p.level != "nation" and p.parent_id not in pid:
            rep.errors.append(f"place {p.id}: parent {p.parent_id} missing")
    if len(pid) != len(places):
        rep.errors.append("duplicate place ids")

    iid = [i.id for i in indicators]
    if len(set(iid)) != len(iid):
        rep.errors.append("duplicate indicator ids")
    for i in indicators:
        if i.rollup.startswith("wmean:") and i.rollup.split(":", 1)[1] not in iid:
            rep.errors.append(f"indicator {i.id}: weight {i.rollup} not in registry")
        elif i.rollup not in ("sum", "none") and not i.rollup.startswith("wmean:"):
            rep.errors.append(f"indicator {i.id}: bad rollup {i.rollup}")
        if not i.source:
            rep.errors.append(f"indicator {i.id}: missing source")

    for o in options:
        if o.tier not in TIERS:
            rep.errors.append(f"option {o.id}: bad tier {o.tier}")
        if o.economic_status not in ECON_STATUS:
            rep.errors.append(f"option {o.id}: bad economic_status {o.economic_status}")
        if o.validation not in VALIDATION:
            rep.errors.append(f"option {o.id}: bad validation {o.validation}")
        for b in o.bill_lines:
            if b not in BILL_LINES:
                rep.errors.append(f"option {o.id}: bad bill line {b}")
        if o.validation in ("validated", "published") and not o.sources:
            rep.errors.append(f"option {o.id}: {o.validation} but no sources")
        if o.economic_status != "watch" and not o.works_locally_if:
            rep.warnings.append(f"option {o.id}: no break-even condition stated")
        if channel_ids is not None:
            for c in o.channels:
                if c not in channel_ids:
                    rep.errors.append(f"option {o.id}: unknown channel {c}")

    if values:
        for v in values:
            if v.place_id not in pid:
                rep.errors.append(f"value for unknown place {v.place_id}")
                break
        unknown = {v.indicator_id for v in values} - set(iid)
        if unknown:
            rep.errors.append(f"values for unknown indicators {sorted(unknown)}")
    return rep
