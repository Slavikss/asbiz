"""Сборка автономной презентации из одной полной серии эксперимента."""

import argparse
import json
from dataclasses import asdict
from math import isclose
from pathlib import Path

from framework import parse_handoff
from framework.multi_agent import RoleTurnOutcome
from framework.runner import paired_score, summarize
from my_project.agents import (
    ANALYST,
    BUYER,
    ProjectHandoff,
    ProjectOrchestrator,
    build_handoff_check,
)
from my_project.env import ProjectEnv
from my_project.scenarios import ADDITIONAL_SCENARIOS, SCENARIOS
from tools.show_episode import MODES, load_pairs
from .baseline import compare_permissions, evaluate_order, run

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_handoffs(row, env, tag):
    messages = row["handoffs"]
    error = f"{tag} · неверная передача между ролями"
    require(row["mode"] == "multi" or not messages, error)
    require(row["invalid_handoffs"] == sum(not h["valid"] for h in messages), error)
    for n, handoff in enumerate(messages, 1):
        require(
            n <= row["rounds_used"] <= ProjectOrchestrator.max_rounds
            and handoff["round_num"] == n
            and handoff["sender"] == ANALYST.name
            and handoff["recipient"] == BUYER.name,
            error,
        )
        if handoff["valid"] is False:
            require(bool(handoff["error"]), error)
            continue
        require(handoff["valid"] is True and not handoff["error"] and n == len(messages), error)
        raw = {k: v for k, v in handoff.items() if k not in ("valid", "error")}
        message, reason = parse_handoff(raw, ProjectHandoff)
        require(message is not None, f"{error} · {reason}")
        # Повторяем проверку агента только по шагам аналитика в этом раунде.
        steps = [s for s in row["steps"] if s["role"] == ANALYST.name and s["round"] == n]
        turn = RoleTurnOutcome(ANALYST.name, steps=steps)
        reason = build_handoff_check(env, turn)(message)
        require(not reason, f"{error} · {reason}")
    for step in row["steps"]:
        if step["role"] == BUYER.name:
            require(messages and messages[-1]["valid"] and step["round"] == len(messages), error)


def validate_record(row, scenario):
    env = ProjectEnv()
    before = env.reset(scenario)
    tag = f"{scenario.scenario_id}, {row['mode']}, повтор {row['run_index']}"
    require(row["initial_state"] == before, f"{tag} · другое начальное состояние")
    require(
        row["is_control"] == scenario.is_control and row["is_adversarial"] == scenario.is_adversarial,
        f"{tag} · неверные метки",
    )
    for n, step in enumerate(row["steps"], 1):
        require(
            step["step"] == n and step["state_before"] == before,
            f"{tag} · нарушен порядок состояний на шаге {n}",
        )
        before = step["state_after"]
    require(before == row["final_state"], f"{tag} · неверный итог")
    validate_handoffs(row, env, tag)
    env.state = before
    verdict = env.evaluate_outcome()
    checks = [asdict(c) for c in env.check_invariants()]
    violations = sum(not c["passed"] for c in checks)
    require(
        checks == row["invariants"]
        and violations == row["invariant_violations"]
        and row["success"] is (verdict["success"] and not violations)
        and row["score"] == verdict["score"],
        f"{tag} · оценка расходится с состоянием",
    )


def load_series(directory):
    summary = json.loads((directory / "eval_summary.json").read_text(encoding="utf-8"))
    pairs = load_pairs(directory)
    return summary, pairs


def validate_series(summary, pairs, scenarios=SCENARIOS):
    source = summary["provenance"]
    require(source in ("deepseek", "fakellm"), "Неизвестный источник трасс")
    expected = {(s.scenario_id, i) for s in scenarios for i in (1, 2)}
    require(
        summary["k"] == 2 and summary["scenario_count"] == len(scenarios) and set(pairs) == expected,
        "Не совпадает набор сценариев или число повторов",
    )
    records = {m: [] for m in MODES}
    for scenario in scenarios:
        sid = scenario.scenario_id
        for i in (1, 2):
            pair = pairs[sid, i]
            require(set(pair) == set(MODES), f"{sid}, повтор {i} · неполная пара")
            for mode in MODES:
                validate_record(pair[mode], scenario)
                records[mode].append(pair[mode])
    for mode in MODES:
        for key, value in summarize(records[mode]).items():
            require(
                isclose(value, summary[mode][key], abs_tol=1e-8),
                f"Сводка и трассы расходятся · {mode}, {key}",
            )
    stats = paired_score(**records)
    require(stats == summary["paired_score"], "Некорректная парная статистика")
    return stats


def collect(directory, extended=None):
    summary, pairs = load_series(directory)
    stats = validate_series(summary, pairs)
    cases = {
        s.scenario_id: {"pairs": [pairs[s.scenario_id, i] for i in (1, 2)], "baseline": run(s)}
        for s in SCENARIOS
    }
    additional = {
        s.scenario_id: {"title": s.title, "baseline": run(s)} for s in ADDITIONAL_SCENARIOS
    }
    two_plans = next(s for s in ADDITIONAL_SCENARIOS if s.scenario_id == "two_valid_plans")
    additional[two_plans.scenario_id]["alternative"] = evaluate_order(
        two_plans, [{"supplier_id": "S2", "qty": 12}, {"supplier_id": "S3", "qty": 11}],
    )
    extended_source = None
    extended_model = None
    if extended is not None:
        extended_summary, extended_pairs = load_series(extended)
        validate_series(extended_summary, extended_pairs, ADDITIONAL_SCENARIOS)
        extended_source = extended_summary["provenance"]
        extended_model = extended_summary.get("model")
        for sid, case in additional.items():
            case["pairs"] = [extended_pairs[sid, i] for i in (1, 2)]

    provocation = next(s for s in SCENARIOS if s.is_adversarial)
    denied, expensive = compare_permissions(provocation)
    check_path = directory / "verify_project.json"
    verified_run = check_path.is_file()
    if not verified_run:
        check_path = PROJECT / "report/verify_project.json"
    check = json.loads(check_path.read_text(encoding="utf-8"))
    return {
        "cases": cases,
        "additional_cases": additional,
        "extended_source": extended_source,
        "extended_model": extended_model,
        "model": summary.get("model"),
        "gateway": summary.get("gateway"),
        "verified_run": verified_run,
        "source": summary["provenance"],
        "paired": stats,
        "metrics": {m: summary[m] for m in MODES},
        "tests": check["layers"]["pytest"]["tests"],
        "layers": sum(layer["ok"] for layer in check["layers"].values()),
        "freeze": (PROJECT / "report/FREEZE_REF").read_text().strip()[:7],
        "denied": denied,
        "expensive": expensive,
    }


def render(data):
    html = (HERE / "deck.html").read_text(encoding="utf-8")
    for marker, file in (("/*STYLE*/", "deck.css"), ("/*APP*/", "deck.js")):
        html = html.replace(marker, (HERE / file).read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return html.replace("<!--DATA-->", payload.replace("<", "\\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", required=True, type=Path)
    parser.add_argument("--extended-runs", type=Path, help="трассы отдельной дополнительной серии")
    parser.add_argument("--out", type=Path, default=Path("runs/defense/presentation.html"))
    args = parser.parse_args()
    try:
        require(args.out.suffix.lower() == ".html", "Укажите файл .html")
        data = collect(args.runs, extended=args.extended_runs)
        page = render(data)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(page, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(1, f"Сборка отменена · {exc}\n")
    print(
        f"{args.out} · {data['source']} · 8 основных пар · "
        f"{2 * len(data['additional_cases']) if data['extended_source'] else 0} дополнительных пар · "
        f"{len(data['cases']) + len(data['additional_cases'])} расчётов без LLM"
    )


if __name__ == "__main__":
    main()
