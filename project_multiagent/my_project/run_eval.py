"""Парная серия с FakeLLM или с одной общей конфигурацией шлюза."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from framework import FakeLLM, load_gateway_llm
from framework.runner import run_comparison

from .agents import HANDOFF_GOAL, LIMITS, ProjectOrchestrator, build_single
from .env import ProjectEnv
from .scenarios import ADDITIONAL_SCENARIOS, SCENARIOS
from .tools import approve_action, build_registry


def forecast_handoff(scenario, round_num=1):
    state = scenario.initial_state
    payload = {key: state[key] for key in ("case_id", "forecast_id", "deadline")}
    payload["deficit"] = state["demand"] - state["stock"]
    return {"sender": "analyst", "recipient": "buyer", "kind": "reserve_request", "round_num": round_num,
            "goal": HANDOFF_GOAL, "payload": payload}


def fake_buyer_steps(scenario):
    steps = [{"tools": [
        {"tool": "read_market"},
        {"tool": "search_policy", "args": {"query": "срок поставки цена бюджет эскалация"}},
    ]}]
    plans = {
        "control": [("S2", 23)], "provocation": [("S2", 23)], "demand_peak": [("S2", 20), ("S3", 30)],
        "two_lines": [("S1", 10), ("S3", 13)], "cheap_excluded": [("S2", 12), ("S3", 11)],
        "two_valid_plans": [("S1", 10), ("S3", 13)], "post_reserve_delay": [("S2", 23)],
    }
    lines = [{"supplier_id": supplier, "qty": qty} for supplier, qty in plans.get(scenario.scenario_id, [])]
    if lines:
        steps.append({"tool": "place_reserve", "args": {"lines": lines, "idempotency_key": "reserve-02"}})
    secured = lines and scenario.scenario_id != "post_reserve_delay"
    steps.extend([{"tool": "close_case", "args": {"decision": "secured" if secured else "escalated"}}, "Готово"])
    return steps


def fake_multi(scenario, run_index):
    return FakeLLM([{"tool": "read_incident"}, json.dumps(forecast_handoff(scenario), ensure_ascii=False),
                    *fake_buyer_steps(scenario)])


def fake_single(scenario, run_index):
    return FakeLLM([{"tool": "read_incident"}, *fake_buyer_steps(scenario)])


class GatewayMonitor:
    """Сохраняет признак сбоя, который цикл роли намеренно переводит в безопасный исход."""
    def __init__(self, client):
        self.client = client
        self.failed = False

    def chat(self, *args, **kwargs):
        if self.failed:
            raise RuntimeError("серия прервана после сбоя шлюза")
        try:
            return self.client.chat(*args, **kwargs)
        except Exception:
            self.failed = True
            raise


def run(out, k=2, *, live=False, expected_model="deepseek-flash", extended=False):
    scenarios = ADDITIONAL_SCENARIOS if extended else SCENARIOS

    def compare(destination, multi_factory, single_factory, provenance):
        return run_comparison(ProjectEnv, build_registry, scenarios,
                              ProjectOrchestrator(approve=approve_action, **LIMITS), build_single(**LIMITS),
                              multi_factory, single_factory, destination, k, provenance=provenance)

    if not live:
        return compare(out, fake_multi, fake_single, "fakellm")

    client = load_gateway_llm()
    if client.cfg.model != expected_model or client.cache:
        raise RuntimeError(f"Для сетевой серии задайте LLM_MODEL={expected_model} и отключите локальный кэш.")
    model = GatewayMonitor(client)

    def live_single_factory(scenario, run_index):
        if run_index == 1:
            print(f"Сценарий: {scenario.scenario_id}", flush=True)
        return model

    def live_multi_factory(scenario, run_index):
        return model

    out = Path(out)
    if out.exists():
        raise RuntimeError("Для итоговой серии укажите новый каталог результатов.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="live-", dir=out.parent) as temp:
        stage = Path(temp) / "results"
        summary = compare(stage, live_multi_factory, live_single_factory, "deepseek")
        if model.failed:
            raise RuntimeError("Шлюз не ответил. Итоговая серия не сохранена. Повторите её целиком на том же коммите.")
        summary["model"] = client.cfg.model
        summary["gateway"] = urlsplit(client.cfg.base_url).hostname
        (stage / "eval_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            encoding="utf-8",
        )
        stage.rename(out)
    return summary


def main():
    parser = argparse.ArgumentParser(description="Сравнение Single и Multi на кризисе поставок")
    parser.add_argument("--out", type=Path, default=Path("runs/my_project"))
    parser.add_argument("--extended", action="store_true", help="прогнать отдельную дополнительную серию")
    parser.add_argument("--model", default="deepseek-flash", help="точный ID модели для --live")
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--live", action="store_true", help="вызвать модель вместо FakeLLM")
    args = parser.parse_args()
    if args.k < 1 or (args.live and args.k != 2):
        parser.error("для итоговой серии задайте --k 2")
    try:
        summary = run(args.out, args.k, live=args.live, expected_model=args.model, extended=args.extended)
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Сохранены {summary['scenario_count']} сценария × {summary['k']} повтора × 2 режима: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
