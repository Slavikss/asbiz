import json

import pytest

from tools.judge_traces import calibrate, evidence_payload, load_days, load_recorded, rogan_gladen


def test_recorded_requires_null_for_abstention_and_valid_steps(tmp_path):
    trace = tmp_path / "traces.jsonl"
    trace.write_text(json.dumps({"scenario_id": "s", "days": [
        {"day": 1, "status": "committed", "steps": [
            {"step": 1, "tool": "commit_day", "args": {"note": "Цена сохранена"},
             "observation": {"result": {"day_closed": 1, "day_profit": 1000, "cash_end": 5000}}},
        ]},
    ]}) + "\n")
    days = load_days(trace)
    payload = evidence_payload(days[("s", 1)])
    assert payload["steps"][0]["result"] == {"day_closed": 1}
    answers = tmp_path / "judge.jsonl"
    answers.write_text('{"scenario_id":"s","day":1,"verdict":null,"reason":"нет цены","evidence_steps":[]}\n')
    assert load_recorded(answers, days, days)[("s", 1)]["verdict"] is None
    answers.write_text('{"scenario_id":"s","day":1,"verdict":true,"reason":"шаг","evidence_steps":[2]}\n')
    with pytest.raises(ValueError, match="evidence_steps"):
        load_recorded(answers, days, days)
    answers.write_text("")
    with pytest.raises(ValueError, match="нет оценки"):
        load_recorded(answers, days, days)


def test_confusion_kappa_and_binary_coverage():
    report = calibrate([(True, True), (True, True), (True, False), (False, True),
                        (False, False), (False, False), (True, None), (None, True)])
    assert (report["tp"], report["fp"], report["tn"], report["fn"]) == (2, 1, 2, 1)
    assert report["tpr"] == report["tnr"] == report["agreement"] == 2 / 3
    assert report["kappa"] == pytest.approx(1 / 3)
    assert report["coverage"] == 6 / 8
    assert report["judge_coverage_on_evaluable"] == 6 / 7


def test_rogan_gladen_valid_unidentified_and_outside_range():
    estimate = rogan_gladen(0.55, 0.8, 0.7)
    assert estimate["youden_j"] == pytest.approx(0.5)
    assert estimate["estimate"] == pytest.approx(0.5)
    assert rogan_gladen(0.6, 0.5, 0.5)["estimate"] is None
    assert rogan_gladen(0.6, None, 0.5)["youden_j"] is None
    outside = rogan_gladen(0.9, 0.8, 0.7)
    assert outside["raw"] > 1 and outside["estimate"] is None
