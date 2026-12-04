"""Community-project economics for any place: investment size, annual household savings,
jobs and payback. Plain formulas over registry parameters and place indicators, so every
figure can be traced. Adoption is a scenario setting, never presented as a fact.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

from .schema import Option

COMPUTABLE = ("validated", "published")


@dataclass
class OptionResult:
    option_id: str
    place_id: str
    adoption: float
    participating_households: float
    projects: float | None
    investment_usd: float | None
    annual_household_savings_usd: float | None
    build_job_years: float | None
    payback_years: float | None
    formula: str

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate(option: Option, place_id: str, households: float | None, avg_annual_bill: float | None,
             adoption: float | None = None) -> OptionResult | None:
    """None when the option has not passed the validation gate or lacks inputs for this place."""
    if option.validation not in COMPUTABLE or not households:
        return None
    a = adoption if adoption is not None else (option.default_adoption or 0.0)
    part = households * a
    projects = part / option.households_per_project if option.households_per_project else None

    if option.capex_per_household_usd is not None:
        invest = part * option.capex_per_household_usd
        inv_f = f"x ${option.capex_per_household_usd:,.0f} per household"
    elif option.capex_per_project_usd is not None and projects is not None:
        invest = projects * option.capex_per_project_usd
        inv_f = f"/ {option.households_per_project:,.0f} per project x ${option.capex_per_project_usd:,.0f}"
    else:
        invest, inv_f = None, "(investment not yet sourced)"

    if option.savings_pct_of_bill is not None and avg_annual_bill:
        per_hh = option.savings_pct_of_bill * avg_annual_bill
        sav_f = f"{option.savings_pct_of_bill:.0%} of ${avg_annual_bill:,.0f} average annual bill"
    elif option.savings_per_household_usd_yr is not None:
        per_hh = option.savings_per_household_usd_yr
        sav_f = f"${per_hh:,.0f} per household per year"
    else:
        per_hh, sav_f = None, "(household saving not yet sourced)"
    savings = part * per_hh if per_hh is not None else None

    jobs = invest / 1e6 * option.jobs_build_per_musd if (invest and option.jobs_build_per_musd) else None
    # A %-of-bill saving is the household's share only; the investor is repaid from the project's
    # full revenue (e.g. bill credits), so dividing investment by it would understate returns.
    payback = invest / savings if (invest and savings and option.savings_pct_of_bill is None) else None
    formula = (f"{households:,.0f} households x {a:.0%} adoption = {part:,.0f}; investment {inv_f}; "
               f"saving {sav_f}")
    return OptionResult(option.id, place_id, a, part, projects, invest, savings, jobs, payback, formula)


def rank(results: list[OptionResult], by: str = "annual_household_savings_usd") -> list[OptionResult]:
    """Biggest first for savings/jobs; smallest first for investment/payback. Missing values last."""
    ascending = by in ("payback_years", "investment_usd")
    present = [r for r in results if getattr(r, by) is not None]
    missing = [r for r in results if getattr(r, by) is None]
    return sorted(present, key=lambda r: getattr(r, by), reverse=not ascending) + missing
