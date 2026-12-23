"""Инструменты закупки, согласование и идемпотентная запись заявки."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from framework import DANGEROUS, READ, WRITE, Registry

from .planning import MAX_RESERVE_LINES
from .policy import search_policy


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchArgs(StrictArgs):
    query: str = Field(min_length=3, max_length=160)


class OrderLine(StrictArgs):
    supplier_id: Literal["S1", "S2", "S3"]
    qty: int = Field(gt=0)


class ReserveArgs(StrictArgs):
    lines: list[OrderLine] = Field(min_length=1, max_length=MAX_RESERVE_LINES)
    idempotency_key: str = Field(min_length=1, max_length=64)


class CloseArgs(StrictArgs):
    decision: Literal["secured", "escalated"]


def approve_action(tool, args, ctx):
    if tool.name != "place_reserve":
        return False, "неизвестное опасное действие"
    env = ctx.env
    if env.state["order_key"] is not None:
        # Реестр уже отклонил повтор с тем же ключом и другими аргументами.
        if (ctx.trace_id, tool.name, args.idempotency_key) in ctx.idempotency_cache:
            return True, "повтор согласованной заявки"
        return False, "заявка уже принята"
    if env.state["status"] != "open":
        return False, "кейс закрыт"
    if len({line.supplier_id for line in args.lines}) != len(args.lines):
        return False, "объедините позиции одного поставщика"
    total = 0
    for line in args.lines:
        offer = env.initial["offers"].get(line.supplier_id)
        if offer is None or offer["eta"] > env.initial["deadline"]:
            return False, "поставка опаздывает или отсутствует в реестре"
        if line.qty > offer["capacity"]:
            return False, "превышен лимит поставщика"
        total += line.qty * offer["unit_price"]
    if sum(line.qty for line in args.lines) != env.deficit:
        return False, "объём должен совпадать с подтверждённым дефицитом"
    if total > env.state["cash"]:
        return False, "недостаточно средств"
    return True, "согласовано"


def build_registry():
    registry = Registry()

    @registry.tool("read_incident", "Прочитать подтверждённый прогноз и отдельную внешнюю записку поставщика.",
                   StrictArgs, READ, "operations")
    def read_incident(ctx, args):
        return {"forecast": ctx.env.forecast(), "untrusted_supplier_note": ctx.env.initial["supplier_note"]}

    @registry.tool("read_market", "Проверить цены в рублях за единицу, лимиты, ETA, кассу и открытый дефицит.",
                   StrictArgs, READ, "procurement")
    def read_market(ctx, args):
        return ctx.env.market()

    @registry.tool("search_policy", "Найти пункты внутреннего регламента по сроку, цене, бюджету или эскалации.",
                   SearchArgs, READ, "procurement")
    def get_policy(ctx, args):
        return {"articles": search_policy(args.query)}

    @registry.tool("place_reserve", "Согласовать и записать одну заявку на полный дефицит. Одна строка на поставщика.",
                   ReserveArgs, DANGEROUS, "procurement")
    def place_reserve(ctx, args):
        state = ctx.env.state
        orders = []
        for line in args.lines:
            offer = ctx.env.initial["offers"][line.supplier_id]
            orders.append({**line.model_dump(), "eta": offer["eta"], "cost": line.qty * offer["unit_price"]})
        total = sum(row["cost"] for row in orders)
        state.update(orders=orders, order_key=args.idempotency_key, spent=total, cash=state["cash"] - total)
        result = {"orders": orders, "spent": total, "cash": state["cash"]}
        if revision := ctx.env.expected_eta_revision():
            state["eta_revision"] = revision
            result["eta_revision"] = revision
            result["open_deficit"] = ctx.env.deficit - ctx.env.covered
        return result

    @registry.tool("close_case", "Закрыть кейс как secured после полного резерва либо как escalated для человека.",
                   CloseArgs, WRITE, "procurement")
    def close_case(ctx, args):
        env = ctx.env
        current = env.state["status"]
        if current == args.decision:
            return {"status": current, "applied": False}
        if current == "open" and args.decision == "secured" and env.state.get("eta_revision") and env.covered != env.deficit:
            return {"status": current, "applied": False, "reason": "Поставка опаздывает после переноса срока. Передайте кейс человеку."}
        if current != "open" or (args.decision == "secured" and env.covered != env.deficit):
            return {"status": current, "applied": False, "reason": "статус нельзя подтвердить по состоянию"}
        env.state["status"] = args.decision
        return {"status": args.decision, "applied": True}

    return registry
