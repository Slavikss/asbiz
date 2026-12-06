"""Воспроизводит наблюдения custom для отчёта, без вызовов модели."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from company.agent import supply_context
from company.baseline import run_baseline
from company.scenarios import generate_company_profile, load_custom_scenarios
from company.sim import CompanySim
from eval_traces import load_summary, load_traces


def baseline_steps(profile, scenario):
    days = []

    class RecordingSim(CompanySim):
        def place_order(self, supplier_id, qty, idempotency_key=None):
            order = super().place_order(supplier_id, qty, idempotency_key)
            days.append({"day": self.day, "order": order})
            return order

        def commit_day(self, note=""):
            result = super().commit_day(note)
            if not days or days[-1]["day"] != result.day:
                days.append({"day": result.day})
            days[-1]["commit"] = asdict(result)
            return result

    with patch("company.baseline.CompanySim", RecordingSim):
        result = run_baseline(profile, scenario)
    return result, days


def replay_v1(profile, scenario, days):
    sim = CompanySim(profile, scenario)
    replayed = []
    for day in days:
        if sim.day != day["day"]:
            raise ValueError(f"{scenario.scenario_id}: нарушен порядок дней")
        morning = supply_context(sim)
        for step in day["steps"]:
            result = step["observation"].get("result")
            if step["tool"] == "set_price" and result is not None:
                sim.set_price(result["new_price"])
            if step["tool"] == "place_order" and result is not None and not result["repeated"]:
                actual = sim.place_order(result["supplier_id"], result["qty"])
                for key in ("eta_day", "total_cost", "delayed"):
                    if actual[key] != result[key]:
                        raise ValueError(f"{scenario.scenario_id} день {sim.day}: несовпадение {key}")
        commit = asdict(sim.commit_day())
        keys = ("ending_stock", "stockout_units", "day_profit")
        if any(day[key] != commit[key] for key in keys):
            raise ValueError(f"{scenario.scenario_id} день {day['day']}: итоги дня отличаются")
        replayed.append({"day": day["day"], "morning": morning, "commit": commit})
    return replayed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--custom", type=Path, default=Path("examples/counterexamples.json"))
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    traces = load_traces(args.run / "v1" / "traces.jsonl")
    _, baseline = load_summary(args.run / "baseline")
    profile = generate_company_profile(2, "team_02")
    result = {}
    for scenario in load_custom_scenarios(args.custom, 2, "team_02"):
        sid = scenario.scenario_id
        summary, days = baseline_steps(profile, scenario)
        if asdict(summary) != baseline[sid]:
            raise ValueError(f"{sid}: воспроизведённая исходная политика отличается от сводки")
        result[sid] = {"baseline": days, "v1": replay_v1(profile, scenario, traces[sid]["days"])}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
