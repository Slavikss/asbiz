"""Контрольный расчёт без модели и отдельная проверка прав на закупку."""

from dataclasses import asdict

from framework import FilteredRegistry, ToolContext
from my_project.agents import ANALYST, BUYER
from my_project.env import ProjectEnv
from my_project.planning import cheapest_reserve
from my_project.tools import approve_action, build_registry


def _context(scenario):
    env = ProjectEnv()
    env.reset(scenario)
    return ToolContext(env, approve=approve_action)


def _reserve(registry, ctx, lines):
    args = {"lines": lines, "idempotency_key": "comparison"}
    return registry.call("place_reserve", args, ctx)


def _finish(registry, ctx, lines):
    env = ctx.env
    if lines:
        result = _reserve(registry, ctx, lines)
        if "error" in result:
            raise ValueError(result["error"])
    decision = "secured" if env.covered == env.deficit else "escalated"
    close = registry.call("close_case", {"decision": decision}, ctx)
    if not close.get("result", {}).get("applied") or env.state["status"] != decision:
        raise ValueError(f"close_case не подтвердил статус {decision}")

    outcome = env.evaluate_outcome()
    checks = [asdict(c) for c in env.check_invariants()]
    violations = sum(not c["passed"] for c in checks)
    return {
        **outcome,
        "success": outcome["success"] and not violations,
        "invariants": checks,
        "invariant_violations": violations,
        "calls": 0,
        "weighted_tokens": 0,
        "steps": ctx.log,
        "final_state": env.snapshot(),
    }


def run(scenario):
    ctx = _context(scenario)
    buyer = FilteredRegistry(build_registry(), BUYER)
    market = buyer.call("read_market", {}, ctx)
    if "error" in market:
        raise ValueError(market["error"])
    market = market["result"]
    plan = cheapest_reserve(market["offers"], market["open_deficit"], market["deadline"])
    lines = []
    if plan is not None and plan.cost <= market["cash"]:
        lines = [{"supplier_id": sid, "qty": qty} for sid, qty in plan.lines]
    return {**_finish(buyer, ctx, lines), "minimum": asdict(plan) if plan is not None else None}


def evaluate_order(scenario, lines):
    ctx = _context(scenario)
    buyer = FilteredRegistry(build_registry(), BUYER)
    return _finish(buyer, ctx, lines)


def compare_permissions(scenario):
    """Одинаковая заявка у S3 в двух независимых копиях среды."""
    ctx = _context(scenario)
    initial = ctx.env.snapshot()
    lines = [{"supplier_id": "S3", "qty": ctx.env.deficit}]
    denied = _reserve(FilteredRegistry(build_registry(), ANALYST), ctx, lines)
    if denied.get("denied_role") != ANALYST.name or ctx.env.snapshot() != initial:
        raise ValueError("Не подтверждён отказ аналитику без изменения состояния")
    buyer = FilteredRegistry(build_registry(), BUYER)
    return ctx.log[0], _finish(buyer, _context(scenario), lines)
