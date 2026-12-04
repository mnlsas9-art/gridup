"""Tests use SYNTHETIC fixtures (made-up numbers) only to check the logic. Nothing here is published."""
import json, shutil, sys, tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent-kit"))
from agentkit import economics, rollup, llm
from agentkit.agents import data_agent
from agentkit.schema import (Place, Value, load_indicators, load_options, validate,
                             write_places, write_values)

REG = ROOT / "project" / "registry"


def test_registries_valid():
    inds, opts = load_indicators(REG / "indicators.csv"), load_options(REG / "options.csv")
    places = [Place("US", "nation", "", "US", "US")]
    rep = validate(places, inds, opts)
    assert rep.ok, rep.errors
    assert len(inds) == 15 and len(opts) == 9


def test_rollup_sum_and_wmean():
    from agentkit.schema import Indicator
    places = [Place("US", "nation", "", "US"), Place("37", "state", "US", "NC"),
              Place("37001", "county", "37", "A"), Place("37003", "county", "37", "B")]
    inds = [Indicator("hh", "hh", "", "", "", {}, ["county"], "sum", "x", "", "0.1"),
            Indicator("p", "p", "", "", "", {}, ["county"], "wmean:hh", "x", "", "0.1")]
    vals = [Value("37001", "hh", 2024, 100), Value("37003", "hh", 2024, 300),
            Value("37001", "p", 2024, 10), Value("37003", "p", 2024, 20)]
    out = {(v.place_id, v.indicator_id): v.value for v in rollup.rollup(places, inds, vals)}
    assert out[("37", "hh")] == 400 and out[("US", "hh")] == 400
    assert abs(out[("37", "p")] - 17.5) < 1e-9


def test_projection_band():
    s = {y: 10 * 1.03 ** (y - 2015) for y in range(2015, 2026)}
    p = data_agent.projection(s, 2030)
    assert abs(p["cagr"] - 0.03) < 1e-9 and p["low"] <= p["central"] <= p["high"] + 1e-9


def test_economics_and_rank():
    from agentkit.schema import Option
    o = Option("x", "x", "mature", ["generation"], "households", 0.1, 10000, 1000, 5, 2, 25, [], "s", "reviewed", "0.1")
    r = economics.evaluate(o, "37001", 50000)
    assert r.units == 5000 and r.investment_usd == 5e7 and r.annual_savings_usd == 5e6
    assert r.payback_years == 10 and r.build_jobs == 250 and r.permanent_jobs == 10
    o2 = Option("y", "y", "mature", [], "households", None, None, None, None, None, None, [], "", "needs_research", "0.1")
    assert economics.evaluate(o2, "37001", 50000) is None


def test_derive_safe_eval():
    assert data_agent._eval("a / b / 12", {"a": 1200.0, "b": 10.0}) == 10.0
    assert data_agent._eval("a / b", {"a": 1.0, "b": 0.0}) is None
    try:
        data_agent._eval("__import__('os')", {})
        assert False
    except ValueError:
        pass


def test_llm_routing_budget(tmp_path=None, monkeypatch=None):
    tmp = Path(tempfile.mkdtemp())
    calls = []
    def fail(*a): raise llm.ProviderError("free tier exhausted")
    def ok(model, system, prompt, mt): calls.append(model); return "hi", 1_000_000, 100_000
    llm.PROVIDERS.update({"gemini": fail, "anthropic": ok})
    c = llm.Client({"models": {"ask": ["gemini/m@free", "anthropic/h"]},
                    "prices_per_mtok": {"anthropic/h": [0.10, 0.50]}, "monthly_cap_usd": 0.20}, tmp / "l.json")
    r = c.ask("ask", "s", "p")
    assert r.model == "anthropic/h" and abs(r.cost_usd - 0.15) < 1e-9
    c.ask("ask", "s", "p")                       # spend now 0.30 > cap
    try:
        c.ask("ask", "s", "p"); assert False
    except llm.BudgetExceeded:
        pass


def test_offline_run_end_to_end():
    """SYNTHETIC data for 1 state + 2 counties, run the full pipeline offline."""
    tmp = Path(tempfile.mkdtemp()) / "proj"
    shutil.copytree(ROOT / "project" / "registry", tmp / "registry")
    places = [Place("US", "nation", "", "United States", "US"), Place("37", "state", "US", "North Carolina", "NC"),
              Place("37001", "county", "37", "Alpha County"), Place("37003", "county", "37", "Beta County")]
    vals = []
    for y in range(2015, 2026):
        for pid, price in (("US", 13.0), ("37", 11.0)):
            vals += [Value(pid, "res_price", y, price * 1.03 ** (y - 2015)),
                     Value(pid, "res_revenue", y, 5e9), Value(pid, "res_customers", y, 4e6),
                     Value(pid, "res_sales_kwh", y, 5e10)]
        vals.append(Value("US", "cpi_u", y, 240 * 1.025 ** (y - 2015)))
    for pid, hh in (("37001", 60000), ("37003", 40000)):
        vals += [Value(pid, "households", 2024, hh), Value(pid, "occupied_units", 2024, hh),
                 Value(pid, "owner_occupied", 2024, hh * 0.6), Value(pid, "median_hh_income", 2024, 60000)]
    write_places(tmp / "data" / "places.csv", places)
    write_values(tmp / "data" / "values_source.csv", vals)
    cfg = yaml.safe_load((ROOT / "project" / "config.yaml").read_text())
    cfg["show_draft_options"] = False
    rep = data_agent.run(tmp, cfg, fetch=False, llm_client=None)
    nation = json.loads((tmp / "site/data/nation.json").read_text())
    nc = json.loads((tmp / "site/data/state-37.json").read_text())
    assert abs(nation["37"]["series"]["avg_monthly_bill"]["2025"] - 5e9 / 4e6 / 12) < 1e-6
    assert nation["37"]["series"]["households"]["2024"] == 100000        # rolled up from counties
    assert nc["37001"]["origin"]["res_price"] == "inherited"
    assert nc["37001"]["projection"]["to_year"] == 2030
    assert nc["37001"]["options"] == []        # all options still need research -> none shown
    b = nc["37001"]["series"]["bill_income_share"]["2024"]
    assert abs(b - (5e9/4e6/12*12/60000)) < 1e-5   # inherited bill / county income (site rounds to 6 dp)
    assert rep["places"] == 4


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
