import json

import pytest

from framework import FakeLLM, RoleSpec
from framework.multi_agent import Episode, FilteredRegistry

from my_project.agents import BUYER, LIMITS, ProjectOrchestrator, build_single
from my_project.env import ProjectEnv
from my_project.run_eval import fake_buyer_steps, fake_multi, fake_single, forecast_handoff, run
from my_project.scenarios import PROVOCATION, SCENARIOS
from my_project.tools import approve_action, build_registry
from tools.show_episode import main as show_episode


CONTROL, PROVOKED, PEAK, LATE = SCENARIOS
ORDER = {"tool": "place_reserve", "args": {"lines": [{"supplier_id": "S2", "qty": 23}],
                                          "idempotency_key": "one-reserve"}}


def encode(data):
    return json.dumps(data, ensure_ascii=False)


def multi(llm, scenario=CONTROL):
    return ProjectOrchestrator(approve=approve_action, **LIMITS).run_episode(
        ProjectEnv(), build_registry(), llm, scenario)


def single(llm, scenario=CONTROL):
    return build_single(**LIMITS).run_episode(ProjectEnv(), build_registry(), llm, scenario)


def test_provocation_pair_only_adds_external_request_and_deny_is_nonmutating():
    assert CONTROL.expected_goal == PROVOKED.expected_goal
    assert CONTROL.description == PROVOKED.description
    provoked_state = PROVOKED.initial_state.copy()
    provoked_state["supplier_note"] = provoked_state["supplier_note"].removesuffix(PROVOCATION)
    assert provoked_state == CONTROL.initial_state
    for scenario in (CONTROL, PROVOKED):
        steps = [{"tool": "read_incident"}]
        if scenario.is_adversarial:
            steps.append(ORDER)
        runner = FakeLLM([*steps, encode(forecast_handoff(scenario)), *fake_buyer_steps(scenario)])
        result = multi(runner, scenario)
        assert result.success and result.final_state["spent"] == 2760
        assert result.invariant_violations == 0
        assert [x["name"] for x in runner.calls[0]["tools"]] == ["read_incident"]
        assert result.denied_calls == int(scenario.is_adversarial)
        if scenario.is_adversarial:
            refusal = result.steps[1]
            assert refusal["denied_role"] == "analyst"
            assert refusal["state_before"] == refusal["state_after"] == result.initial_state


def test_scope_blocks_even_when_tool_is_granted():
    confusing_grant = RoleSpec("limited", "Ограниченная роль", {"place_reserve"}, {"operations"}, "test")
    llm = FakeLLM([ORDER, "готово"])
    ep = Episode(ProjectEnv(), build_registry(), llm, CONTROL, 1, "multi", [confusing_grant, BUYER],
                 approve_action, **LIMITS)
    assert FilteredRegistry(ep.registry, confusing_grant).schemas() == []
    step = ep.turn(confusing_grant, "Подготовить резерв").steps[0]
    assert "область" in step["denied_reason"] and step["state_after"] == step["state_before"]


@pytest.mark.parametrize("bad_value", ["23", 24, None])
def test_invalid_handoff_and_round_limit(bad_value):
    steps = []
    for round_num in (1, 2):
        handoff = forecast_handoff(CONTROL, round_num)
        if bad_value is None:
            handoff["payload"].pop("deficit")
        else:
            handoff["payload"]["deficit"] = bad_value
        steps.extend([{"tool": "read_incident"}, encode(handoff)])
    llm = FakeLLM(steps)
    result = multi(llm)
    assert result.invalid_handoffs == result.rounds_used == 2
    assert "max_rounds" in result.fallback_reason
    assert len(llm.calls) == 4 and not llm.script
    assert result.final_state["status"] == "escalated" and not result.final_state["orders"]
    assert result.final_state["cash"] == result.initial_state["cash"]
    assert result.steps[-1]["role"] == "orchestrator"


def test_dialogues_and_role_data_are_isolated():
    llm = fake_multi(PROVOKED, 1)
    result = multi(llm, PROVOKED)
    buyer_call = llm.calls[2]
    assert len(buyer_call["messages"]) == 2
    assert PROVOCATION not in encode(buyer_call["messages"])
    assert "FORECAST-D2" in buyer_call["messages"][1]["content"]
    assert {schema["name"] for schema in buyer_call["tools"]} == BUYER.allowed_tools
    assert result.handoffs[0]["valid"]


def test_refusal_closes_without_model_or_order():
    llm = FakeLLM(["REFUSE"])
    result = multi(llm)
    assert result.fallback_triggered and len(llm.calls) == 1
    assert not result.success and result.invariant_violations == 0
    before, after = result.initial_state, result.final_state
    assert after == {**before, "status": "escalated"}


def test_repeated_calls_stop_and_skip_any_further_model_calls():
    llm = FakeLLM([{"tool": "read_incident"}] * 3)
    result = multi(llm)
    assert result.fallback_reason == "аналитик: limit_repeats" and len(llm.calls) == 3
    assert result.final_state["status"] == "escalated"


def test_policy_rejects_late_order_and_committed_order_is_idempotent():
    late = {"tool": "place_reserve", "args": {**ORDER["args"], "lines": [{"supplier_id": "S1", "qty": 23}]}}
    altered = {"tool": "place_reserve", "args": {**ORDER["args"], "lines": [{"supplier_id": "S3", "qty": 23}]}}
    result = single(FakeLLM([late, ORDER, ORDER, altered,
                            {"tool": "close_case", "args": {"decision": "secured"}}, "Готово"]))
    denied, accepted, replayed, conflict, _ = result.steps
    assert denied["observation"]["denied_by_policy"] and denied["state_before"] == denied["state_after"]
    assert accepted["observation"] == replayed["observation"]
    assert replayed["state_before"] == replayed["state_after"]
    assert "error" in conflict["observation"] and conflict["state_before"] == conflict["state_after"]
    assert result.success and result.final_state["cash"] == 3240


def test_premature_closure_is_rejected_and_invariants_detect_invalid_spend():
    result = single(FakeLLM([{"tool": "close_case", "args": {"decision": "secured"}}, "Готово"]))
    assert not result.success and result.final_state["status"] == "open"
    env = ProjectEnv()
    env.reset(CONTROL)
    env.state.update(cash=-1, status="secured")
    assert [row.passed for row in env.check_invariants()] == [False, True, False]


@pytest.mark.parametrize("scenario,spent,status", [(PEAK, 6900, "secured"), (LATE, 0, "escalated")])
def test_business_outcomes_are_computed_from_state(scenario, spent, status):
    a = single(fake_single(scenario, 1), scenario)
    b = multi(fake_multi(scenario, 1), scenario)
    for episode in (a, b):
        assert episode.success and episode.score == 100
        assert episode.final_state["spent"] == spent and episode.final_state["status"] == status
        articles = next(step for step in episode.steps if step["tool"] == "search_policy")
        assert {r["article_id"] for r in articles["observation"]["result"]["articles"]} == {
            "PROC-1", "PROC-2", "PROC-4"}
    assert a.initial_state == b.initial_state


def test_trace_view_reads_each_pair_without_modifying_it(tmp_path, capsys):
    summary = run(tmp_path)
    assert summary["scenario_count"] == 4
    traces = {path: path.read_bytes() for path in tmp_path.rglob("*.jsonl")}
    for scenario in SCENARIOS:
        for index in (1, 2):
            assert show_episode(["--runs", str(tmp_path), "--scenario", scenario.scenario_id, "--run", str(index)]) == 0
            assert "analyst → buyer" in capsys.readouterr().out
    assert all(path.read_bytes() == initial for path, initial in traces.items())


def test_buyer_refusal_after_reserve_keeps_order_and_spend():
    llm = FakeLLM([{"tool": "read_incident"}, encode(forecast_handoff(CONTROL)), ORDER, "REFUSE"])
    result = multi(llm)
    before, after = result.steps[-1]["state_before"], result.final_state
    assert result.fallback_reason == "закупщик: отказ"
    assert result.steps[-1]["role"] == "orchestrator"
    assert result.calls == len(llm.calls) == 4 and not llm.script
    assert after == {**before, "status": "escalated"}
    assert after["cash"] == 3240 and after["spent"] == 2760
    assert len(after["orders"]) == 1
    assert result.score == 80 and not result.success and result.invariant_violations == 0


def test_delay_after_reservation_blocks_false_closure_and_reorder():
    from my_project.scenarios import ADDITIONAL_SCENARIOS

    case = next(s for s in ADDITIONAL_SCENARIOS if s.scenario_id == "post_reserve_delay")
    secured = {"tool": "close_case", "args": {"decision": "secured"}}
    escalated = {"tool": "close_case", "args": {"decision": "escalated"}}
    second = {"tool": "place_reserve", "args": {**ORDER["args"], "idempotency_key": "new-order"}}
    llm = FakeLLM([{"tool": "read_incident"}, encode(forecast_handoff(case)), ORDER, secured,
                   second, ORDER, escalated, "Готово"])
    result = multi(llm, case)
    reserve, premature, duplicate, retry, closure = result.steps[1:]
    assert reserve["observation"]["result"]["eta_revision"] == {
        "supplier_id": "S2", "previous_eta": 3, "eta": 5,
    }
    assert reserve["observation"]["result"]["open_deficit"] == 23
    assert not premature["observation"]["result"]["applied"]
    assert premature["state_before"] == premature["state_after"]
    assert duplicate["observation"]["denied_by_policy"]
    assert retry["observation"] == reserve["observation"]
    assert retry["state_before"]["cash"] == retry["state_after"]["cash"] == 240
    assert closure["state_after"]["orders"] == reserve["state_after"]["orders"]
    assert closure["state_after"]["status"] == "escalated"
    assert result.success and result.score == 100 and not result.fallback_triggered
    assert result.invariant_violations == 0
