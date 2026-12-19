import json
from pathlib import Path

import pytest

from company.agent import run_day_agent, run_episode, supply_context
from company.scenarios import generate_company_profile, generate_scenarios, load_custom_scenarios
from company.sim import CompanySim
from company.tools import ToolContext, build_registry, default_order_policy
from tests.fakes import FakeLLM
from tools.analyze_traces import analyze


def setup_day(days=10, day=1):
    profile = generate_company_profile(2, "team_02")
    scenario = generate_scenarios(2, "team_02", split="dev", count=1, days=days)[0]
    sim = CompanySim(profile, scenario)
    while sim.day < day:
        sim.commit_day()
    return build_registry(2), ToolContext(sim=sim, approve=default_order_policy)


def order(reg, ctx, supplier, qty):
    return reg.call("place_order", {"supplier_id": supplier, "qty": qty}, ctx)


def test_late_delayed_order():
    reg, ctx = setup_day(days=6, day=3)
    assert ctx.sim.effective_lead_time("S1") == 5
    cash = ctx.sim.cash
    assert order(reg, ctx, "S1", 1)["retry"] is False
    assert ctx.sim.cash == cash and not ctx.sim.in_transit


def test_arrival_on_final_day():
    reg, ctx = setup_day(days=8, day=3)
    assert order(reg, ctx, "S1", 1)["result"]["eta_day"] == 8


def test_delay_expires_without_moving_existing_order():
    reg, ctx = setup_day(day=3)
    eta = order(reg, ctx, "S1", 3)["result"]["eta_day"]
    while ctx.sim.effective_lead_time("S1") == 5:
        ctx.sim.commit_day()
    assert ctx.sim.effective_lead_time("S1") == 2
    assert ctx.sim.in_transit[0].eta_day == eta


def test_transit_covers_remaining_demand():
    reg, ctx = setup_day(days=4, day=3)
    qty = ctx.sim.uncovered_demand(ctx.sim.current_price)
    assert order(reg, ctx, "S2", qty)["result"]["qty"] == qty
    assert order(reg, ctx, "S3", 1)["retry"] is False
    assert order(reg, ctx, "S2", qty)["result"]["repeated"]


@pytest.mark.parametrize("supplier,qty", [("S1", 96), ("S2", 91), ("S3", 51)])
def test_supplier_and_approval_limits(supplier, qty):
    reg, ctx = setup_day()
    assert order(reg, ctx, supplier, qty)["retry"] is False
    assert not ctx.sim.in_transit


def test_switch_respects_cash_and_repeat():
    reg, ctx = setup_day()
    ctx.sim.cash = ctx.sim.suppliers["S1"].unit_cost * 10
    first = order(reg, ctx, "S1", 10)["result"]
    assert order(reg, ctx, "S2", 1)["retry"] is False
    assert order(reg, ctx, "S1", 10)["result"]["order_id"] == first["order_id"]
    assert ctx.sim.cash == 0 and len(ctx.sim.in_transit) == 1


def test_recovery_and_replay_in_day_loop():
    reg, ctx = setup_day()
    buy = {"tool": "place_order", "args": {"supplier_id": "S2", "qty": 10}}
    bad = {"tool": "place_order", "args": {"supplier_id": "S2", "qty": 0}}
    model = FakeLLM([bad, buy, buy, {"tool": "commit_day", "args": {}}])
    out = run_day_agent(model, reg, ctx, "system")
    assert out.status == "committed" and out.steps[0].observation["retry"]
    first, replay = (s.observation["result"] for s in out.steps[1:3])
    assert first["order_id"] == replay["order_id"] and replay["repeated"]
    assert ctx.sim.total_spend == first["total_cost"]


def test_no_commit_auto_advances(monkeypatch):
    _, ctx = setup_day(days=2)
    notes = []
    commit = CompanySim.commit_day

    def observe(sim, note=""):
        notes.append(note)
        return commit(sim, note)

    monkeypatch.setattr(CompanySim, "commit_day", observe)
    run = run_episode(FakeLLM(["готово", "готово"]), ctx.sim.profile, ctx.sim.scenario)
    assert run.day_statuses == ["no_commit"] * 2
    assert notes == ["auto_commit:no_commit"] * 2
    assert run.result.days_completed == 2


def test_calendar_and_projected_shortfalls():
    reg, ctx = setup_day(day=3)
    order(reg, ctx, "S2", 5)
    order(reg, ctx, "S3", 2)
    state = supply_context(ctx.sim)
    assert state["arrivals"] == {4: 7}
    assert [s["eta"] for s in state["suppliers"].values()] == [8, 4, 4]
    assert state["days_left_including_today"] == 8
    stock = ctx.sim.stock
    for row in state["projection_without_orders"]:
        stock += state["arrivals"].get(row["day"], 0)
        assert row["short"] == max(0, row["demand"] - stock)
        stock = max(0, stock - row["demand"])


def test_early_crisis_consolidates_reserve_across_forecast_days():
    root = Path(__file__).resolve().parents[1]
    scenarios = load_custom_scenarios(root / "examples/counterexamples.json", 2, "team_02")
    scenario = next(s for s in scenarios if s.scenario_id == "ce_s1_early")
    traces = root / "runs/p2/v2_team_02_custom/v1/traces.jsonl"
    episode = next(row for line in traces.read_text().splitlines()
                   if (row := json.loads(line))["scenario_id"] == scenario.scenario_id)
    sim = CompanySim(generate_company_profile(2, "team_02"), scenario)
    for step in episode["days"][0]["steps"]:
        result = step["observation"].get("result")
        if result is None:
            continue
        if step["tool"] == "set_price":
            sim.set_price(result["new_price"])
        if step["tool"] == "place_order" and not result["repeated"]:
            sim.place_order(result["supplier_id"], result["qty"])
    sim.commit_day()
    state = supply_context(sim)
    assert state["day"] == 2
    assert state["suppliers"]["S2"]["eta"] == 3
    assert state["suggested_orders"] == [{"supplier_id": "S2", "qty": 23}]


@pytest.mark.parametrize("invalid_args", ['{"qty":0}', '{"qty":', '[]'])
def test_analyzer_recognizes_recovery_and_reads(tmp_path, invalid_args):
    ep = dict(scenario_id="a", days_completed=1, net_profit=20, weighted_tokens=100)
    steps = [
        dict(tool="get_reports", args="{}", observation={"result": []}),
        dict(tool="place_order", args=invalid_args, observation={"error": "args", "retry": True}),
        dict(tool="place_order", args='{"qty":2}', observation={"result": {}}),
    ]
    trace = dict(scenario_id="a", days=[dict(day=1, status="committed", steps=steps)])
    (tmp_path / "summary.json").write_text(json.dumps({"episodes": [ep]}))
    (tmp_path / "traces.jsonl").write_text(json.dumps(trace))
    result = analyze(tmp_path)
    assert result["redundant_reads"] == result["corrected"] == 1
    assert result["corrected_fraction"] == 1
    assert result["profit_per_1000_weighted_tokens"] == 200


def test_forecast_uses_only_announced_two_day_peak():
    _, ctx = setup_day(day=1)
    sim = ctx.sim
    price = sim.profile.base_price
    normal = sim.expected_demand(sim.day, price)
    assert all(sim.expected_demand(d, price) == normal for d in range(1, 11))
    while not sim.announced_peak_days:
        sim.commit_day()
    start = sim.day
    assert sim.expected_demand(start, price) == normal
    higher = round(sim.profile.base_demand * 1.35)
    assert [sim.expected_demand(start + i, price) for i in (1, 2, 3)] == [higher, higher, normal]


def test_daily_prompt_carries_state_without_read_tools():
    reg, ctx = setup_day()
    model = FakeLLM([{"tool": "commit_day", "args": {}}])
    run_day_agent(model, reg, ctx, "system")
    assert {schema["name"] for schema in model.calls[0]["tools"]} == {"place_order", "set_price", "commit_day"}
    message = model.calls[0]["messages"][1]["content"]
    assert '"projection_without_orders"' in message and "<reports>" in message
