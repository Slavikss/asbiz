import pytest

from tools.eval_traces import inspect_case


PROFILE = {"suppliers": [{"supplier_id": "S2", "max_order": 90}], "max_order_without_approval": 95}


def order(step, supplier, qty, eta, *, delayed=False):
    return {"step": step, "tool": "place_order", "observation": {"result": {
        "repeated": False, "order_id": f"order-{step}", "supplier_id": supplier,
        "qty": qty, "eta_day": eta, "delayed": delayed,
        "unit_cost": {"S1": 114.5, "S2": 130.5, "S3": 146.6}[supplier],
    }}}


def audit(*tools, horizon=6):
    days = []
    for day in range(1, horizon + 1):
        steps = list(tools) if day == 1 else []
        steps.append({"step": len(steps) + 1, "tool": "commit_day",
                      "observation": {"result": {"day_closed": day}}})
        days.append({"day": day, "status": "committed", "steps": steps})
    return inspect_case(days, horizon, 2, "test", scenario_id="test_case", profile=PROFILE)


@pytest.mark.parametrize("eta", [6, 7])
def test_delayed_s1_with_only_rejected_backup(eta):
    refusal = {"step": 2, "tool": "place_order", "observation": {"error": "касса", "retry": False}}
    case = audit(order(1, "S1", 15, eta, delayed=True), refusal)
    assert case["invariants"]["delayed_s1_protected"]["failed"] == 1
    finding = next(f for f in case["findings"] if f["rule"] == "delayed_s1_protected")
    assert (finding["scenario_id"], finding["day"], finding["step"], finding["status"]) == (
        "test_case", 1, 1, "violation")


def test_delayed_s1_with_accepted_earlier_backup():
    case = audit(order(1, "S1", 15, 6, delayed=True), order(2, "S2", 12, 2))
    assert case["invariants"]["delayed_s1_protected"] == {"checked": 1, "failed": 0, "unknown": 5}


def test_spot_can_be_combined_with_cheaper_same_eta():
    case = audit(order(1, "S2", 2, 2), order(2, "S3", 16, 2))
    assert case["invariants"]["s3_not_consolidatable"]["failed"] == 1
    assert "257.60" in next(f["detail"] for f in case["findings"] if f["rule"] == "s3_not_consolidatable")


def test_spot_is_justified_when_s2_limit_insufficient():
    case = audit(order(1, "S2", 90, 2), order(2, "S3", 16, 2))
    assert case["invariants"]["s3_not_consolidatable"] == {"checked": 1, "failed": 0, "unknown": 0}


def test_spot_without_observed_s2_is_unknown():
    case = audit(order(1, "S3", 16, 2))
    assert case["invariants"]["s3_not_consolidatable"] == {"checked": 0, "failed": 0, "unknown": 1}
