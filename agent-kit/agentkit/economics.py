"""Option economics for any place: annual savings, investment size, jobs, payback.

Every figure is a plain formula over registry parameters and place indicators, so the
same inputs always give the same answer and every number can be traced.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

from .schema import Option


@dataclass
class OptionResult:
    option_id: str
    place_id: str
    units: float
    investment_usd: float
    annual_savings_usd: float
    build_jobs: float          # job-years during build-out
    permanent_jobs: float      # ongoing local jobs
    payback_years: float | None
    lifetime_net_usd: float | None
    formula: str

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate(option: Option, place_id: str, eligible_units: float) -> OptionResult | None:
    """Return None when the option lacks the parameters needed (status needs_research)."""
    need = (option.adoption_rate, option.unit_cost_usd, option.savings_per_unit_usd_yr)
    if any(x is None for x in need) or eligible_units is None:
        return None
    units = eligible_units * option.adoption_rate
    invest = units * option.unit_cost_usd
    savings = units * option.savings_per_unit_usd_yr
    build_jobs = invest / 1e6 * (option.jobs_build_per_musd or 0.0)
    perm_jobs = units / 1000 * (option.jobs_permanent_per_1000_units or 0.0)
    payback = invest / savings if savings > 0 else None
    lifetime = savings * option.life_years - invest if option.life_years else None
    formula = (f"units = {eligible_units:,.0f} eligible x {option.adoption_rate:.0%} adoption; "
               f"investment = units x ${option.unit_cost_usd:,.0f}; "
               f"savings = units x ${option.savings_per_unit_usd_yr:,.0f}/yr")
    return OptionResult(option.id, place_id, units, invest, savings, build_jobs, perm_jobs,
                        payback, lifetime, formula)


def rank(results: list[OptionResult], by: str = "annual_savings_usd") -> list[OptionResult]:
    """Biggest first for savings/jobs; smallest first for investment/payback. Missing values last."""
    ascending = by in ("payback_years", "investment_usd")
    present = [r for r in results if getattr(r, by) is not None]
    missing = [r for r in results if getattr(r, by) is None]
    return sorted(present, key=lambda r: getattr(r, by), reverse=not ascending) + missing
