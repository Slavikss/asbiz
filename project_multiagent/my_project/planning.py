"""Минимальная стоимость полного резерва при линейных ценах."""

from dataclasses import dataclass
from itertools import combinations

MAX_RESERVE_LINES = 2


@dataclass(frozen=True)
class ReservePlan:
    cost: int
    lines: tuple[tuple[str, int], ...]


def cheapest_reserve(offers, deficit, deadline):
    """Вернуть минимальную заявку до проверки бюджета или None, если не хватает товара."""
    if deficit == 0:
        return ReservePlan(0, ())
    eligible = sorted(
        (sid for sid, offer in offers.items() if offer["eta"] <= deadline and offer["capacity"] > 0),
        key=lambda sid: (offers[sid]["unit_price"], sid),
    )

    best = None
    for size in range(1, MAX_RESERVE_LINES + 1):
        for suppliers in combinations(eligible, size):
            remaining = deficit
            cost = 0
            lines = []
            # Внутри фиксированного набора дешевле сначала исчерпать предложение с меньшей ценой.
            for sid in suppliers:
                offer = offers[sid]
                qty = min(remaining, offer["capacity"])
                lines.append((sid, qty))
                cost += qty * offer["unit_price"]
                remaining -= qty
                if remaining == 0:
                    break
            if remaining:
                continue
            ordered_lines = tuple(sorted(lines))
            key = (cost, len(ordered_lines), ordered_lines)
            if best is None or key < best:
                best = key
    return ReservePlan(best[0], best[2]) if best is not None else None
