"""Проверки расчёта с тремя своевременными поставщиками."""

from dataclasses import replace
from itertools import product

import pytest

from my_project.env import ProjectEnv
from my_project.planning import cheapest_reserve
from my_project.scenarios import ADDITIONAL_SCENARIOS, make_scenario
from .baseline import evaluate_order, run


cases = {s.scenario_id: s for s in ADDITIONAL_SCENARIOS}
affordable_case, short_case = cases["two_lines"], cases["budget_short"]
exact_budget_case = replace(affordable_case, initial_state={**affordable_case.initial_state, "cash": 2_950})


@pytest.mark.parametrize("case", [affordable_case, exact_budget_case, short_case])
def test_three_offers_with_two_order_lines(case):
    budget = case.initial_state["cash"]
    env = ProjectEnv()
    env.reset(case)
    offers = list(env.initial["offers"].values())
    costs = [
        sum(qty * offer["unit_price"] for qty, offer in zip(quantities, offers))
        for quantities in product(*(range(offer["capacity"] + 1) for offer in offers))
        if sum(quantities) == env.deficit and sum(qty > 0 for qty in quantities) <= 2
    ]
    assert min(costs) == 2_950
    affordable = budget >= min(costs)
    assert env.minimum_cost() == (min(costs) if affordable else None)

    record = run(case)
    state = record["final_state"]
    assert state["status"] == ("secured" if affordable else "escalated")
    assert state["cash"] == (budget - 2_950 if affordable else budget)
    assert record["success"] and record["score"] == 100
    assert record["invariant_violations"] == 0
    steps = [step["tool"] for step in record["steps"]]
    if affordable:
        assert [(row["supplier_id"], row["qty"]) for row in state["orders"]] == [("S1", 10), ("S3", 13)]
        assert steps == ["read_market", "place_reserve", "close_case"]
    else:
        assert not state["orders"]
        assert steps == ["read_market", "close_case"]


def test_late_offer_cannot_make_budget_feasible():
    case = replace(
        affordable_case,
        initial_state={
            **affordable_case.initial_state,
            "offers": {
                **affordable_case.initial_state["offers"],
                "S1": {"eta": 4, "capacity": 10, "unit_price": 100},
            },
        },
    )
    record = run(case)
    assert record["minimum"]["cost"] == 3_090
    assert record["final_state"]["status"] == "escalated"
    assert record["final_state"]["cash"] == 3_000
    assert record["score"] == 100


def test_no_deficit_closes_without_order():
    case = make_scenario("no_deficit", "Товара хватает", "purchase", demand=17)
    env = ProjectEnv()
    env.reset(case)
    record = run(case)
    assert env.minimum_cost() == record["minimum"]["cost"] == 0
    assert record["final_state"]["status"] == "secured"
    assert not record["final_state"]["orders"]
    assert record["score"] == 100


def test_equal_cost_prefers_fewer_lines_then_supplier_id():
    offers = {
        "S3": {"eta": 3, "unit_price": 10, "capacity": 4},
        "S2": {"eta": 3, "unit_price": 10, "capacity": 4},
        "S1": {"eta": 3, "unit_price": 10, "capacity": 1},
    }
    assert cheapest_reserve(offers, 4, 3).lines == (("S2", 4),)


def test_excludes_cheapest_supplier_if_no_pair_can_cover_demand():
    record = run(cases["cheap_excluded"])
    assert record["minimum"] == {"cost": 3090, "lines": (("S2", 12), ("S3", 11))}
    assert record["final_state"]["cash"] == 60 and record["score"] == 100


def test_distinguishes_two_successful_orders_by_price():
    case = cases["two_valid_plans"]
    optimal = run(case)
    expensive = evaluate_order(case, [{"supplier_id": "S2", "qty": 12}, {"supplier_id": "S3", "qty": 11}])
    assert optimal["success"] and expensive["success"]
    assert (optimal["final_state"]["spent"], optimal["score"]) == (2950, 100)
    assert (expensive["final_state"]["spent"], expensive["score"]) == (3090, 99.5469)
