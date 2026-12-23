"""Локальные тесты презентации. Не требуют сохранённых трасс или доступа к модели."""

import json

import pytest

from framework import FakeLLM, FilteredRegistry
from my_project.agents import LIMITS, ProjectOrchestrator
from my_project.env import ProjectEnv
from my_project.run_eval import forecast_handoff, run as run_series
from my_project.scenarios import SCENARIOS, make_scenario
from my_project.tools import approve_action, build_registry
from .baseline import compare_permissions, run
from .build import collect, render, validate_record


@pytest.fixture
def series(tmp_path):
    run_series(tmp_path)
    return tmp_path


@pytest.mark.parametrize("scenario,spent", list(zip(SCENARIOS, [2760, 2760, 6900, 0])))
def test_baseline(scenario, spent):
    record = run(scenario)
    assert record["calls"] == 0 and record["score"] == 100
    assert record["success"] and record["invariant_violations"] == 0
    assert record["final_state"]["spent"] == spent
    assert record["final_state"]["status"] == ("secured" if spent else "escalated")
    assert record["steps"][0]["tool"] == "read_market"


def test_identical_request_by_role():
    denied, accepted = compare_permissions(SCENARIOS[1])
    assert denied["args"] == accepted["steps"][0]["args"]
    assert denied["denied_role"] == "analyst"
    assert denied["state_before"] == denied["state_after"]
    assert accepted["score"] == 98 and accepted["success"]


def test_html_and_data(series):
    data = collect(series)
    assert data["source"] == "fakellm"
    assert {row["baseline"]["final_state"]["status"] for row in data["additional_cases"].values()} == {
        "secured",
        "escalated",
    }
    assert set(data["cases"]).isdisjoint(data["additional_cases"])
    assert sum(len(c["pairs"]) for c in data["cases"].values()) == 8
    data["probe"] = "</script><script>alert(1)</script>"
    html = render(data)
    assert data["probe"] not in html
    assert "<!--DATA-->" not in html and "/*APP*/" not in html
    assert "<script src" not in html and 'rel="stylesheet"' not in html


def test_missing_pair(series):
    path = series / "multi/traces.jsonl"
    path.write_text("\n".join(path.read_text().splitlines()[1:]))
    with pytest.raises(ValueError, match="неполная пара"):
        collect(series)


def test_wrong_summary(series):
    path = series / "eval_summary.json"
    summary = json.loads(path.read_text())
    summary["multi"]["calls"] += 1
    path.write_text(json.dumps(summary))
    with pytest.raises(ValueError, match="calls"):
        collect(series)


def test_invalid_handoff_and_fallback():
    case = SCENARIOS[0]
    replies = []
    for i in [1, 2]:
        message = forecast_handoff(case, i)
        message["payload"]["deficit"] = "23"
        replies.extend([{"tool": "read_incident"}, json.dumps(message)])
    record = (
        ProjectOrchestrator(approve=approve_action, **LIMITS)
        .run_episode(ProjectEnv(), build_registry(), FakeLLM(replies), case)
        .to_trace_record()
    )
    validate_record(record, case)
    assert record["invalid_handoffs"] == 2 and record["fallback_triggered"]
    assert record["steps"][-1]["fallback"] and record["final_state"]["spent"] == 0
    record["steps"][1]["state_before"]["cash"] = 0
    with pytest.raises(ValueError, match="порядок"):
        validate_record(record, case)


@pytest.mark.parametrize(
    "field,value",
    [
        ("deficit", 777),
        ("deficit", "23"),
        ("forecast_id", "other"),
        ("recipient", "analyst"),
        ("round_num", 2),
    ],
)
def test_corrupt_valid_handoff(series, field, value):
    path = series / "multi/traces.jsonl"
    rows = path.read_text().splitlines()
    row = json.loads(rows[0])
    handoff = row["handoffs"][0]
    target = handoff if field in handoff else handoff["payload"]
    target[field] = value
    rows[0] = json.dumps(row)
    path.write_text("\n".join(rows))
    with pytest.raises(ValueError, match="передач"):
        collect(series)


def test_refusal_before_reading_forecast():
    case = SCENARIOS[0]
    record = (
        ProjectOrchestrator(approve=approve_action, **LIMITS)
        .run_episode(ProjectEnv(), build_registry(), FakeLLM(["REFUSE"]), case)
        .to_trace_record()
    )
    validate_record(record, case)
    assert record["steps"][0]["fallback"]
    assert not record["success"] and record["score"] == 0


@pytest.mark.parametrize("cash,capacity", [(2759, 30), (6000, 0)])
def test_no_feasible_purchase(cash, capacity):
    case = make_scenario("short", "Дефицит", "supplier_delay", cash=cash, s2_capacity=capacity)
    case.initial_state["offers"]["S3"]["capacity"] = 20
    record = run(case)
    assert record["success"] and record["score"] == 100
    assert record["final_state"]["status"] == "escalated"
    assert record["final_state"]["cash"] == cash
    assert not record["final_state"]["orders"]


def test_baseline_requires_confirmed_close(monkeypatch):
    call = FilteredRegistry.call

    def reject_close(self, name, args, ctx):
        if name == "close_case":
            return {"result": {"status": "open", "applied": False}}
        return call(self, name, args, ctx)

    monkeypatch.setattr(FilteredRegistry, "call", reject_close)
    with pytest.raises(ValueError, match="close_case"):
        run(SCENARIOS[0])


def test_retry_after_rejected_message():
    case = SCENARIOS[0]
    replies = [
        {"tool": "read_incident"},
        "{}",
        {"tool": "read_incident"},
        json.dumps(forecast_handoff(case, 2)),
        "REFUSE",
    ]
    record = (
        ProjectOrchestrator(approve=approve_action, **LIMITS)
        .run_episode(ProjectEnv(), build_registry(), FakeLLM(replies), case)
        .to_trace_record()
    )
    validate_record(record, case)
    assert [h["valid"] for h in record["handoffs"]] == [False, True]

    # Чтение в первом раунде не подтверждает прогноз для второго.
    record["steps"][1]["round"] = 1
    with pytest.raises(ValueError, match="прогноз"):
        validate_record(record, case)


def test_extended_series_keeps_main_statistics_separate(series, tmp_path):
    extra = tmp_path / "extended"
    run_series(extra, extended=True)
    data = collect(series, extended=extra)
    assert data["extended_source"] == "fakellm"
    assert data["metrics"]["multi"]["episodes"] == 8
    assert len(data["additional_cases"]) == 5
    delay = data["additional_cases"]["post_reserve_delay"]
    assert delay["baseline"]["final_state"]["status"] == "escalated"
    for pair in delay["pairs"]:
        for row in pair.values():
            assert row["success"]
            assert row["final_state"]["eta_revision"]["eta"] == 5
    with pytest.raises(ValueError, match="набор сценариев"):
        collect(series, extended=series)
